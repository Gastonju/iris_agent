"""Moteur d'Autonomous Actions : demander, confirmer, finir. Rien n'agit sans le clic."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from functools import partial
from pathlib import Path
from urllib.parse import unquote

import pytest
from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QApplication

from modules.autonomous_actions import autonomous_actions as engine
from modules.autonomous_actions.use_cases.ports import Reading
from shared.actions import (
    MAX_REQUEST_CHARS,
    MAX_SHORT_CHARS,
    Action,
    Booking,
    BookingKind,
    Contact,
    Message,
    NewEvent,
    NewTask,
    PastAction,
    StepProblem,
    StepStatus,
    Way,
)
from shared.agenda import Event, Saved
from shared.ask_ai import AiError, AiProblem
from shared.i18n import translator
from shared.iris_memory.entities.consent import ConsentFeature
from shared.launcher.actions_controls import VoiceState
from shared.module_status import ModuleStatus
from shared.task_kind import TaskKind
from tests._actions import NOW, ActionsBench, Answer, let_ai_finish
from tests._writing_coach_scene import wait_for

FRIDAY = date(2027, 1, 1)
TABLE = Booking(
    BookingKind.TABLE,
    place="Chez Ada",
    city="Grenoble",
    day=FRIDAY,
    time=time(20),
    people=2,
)
CINEMA = Booking(BookingKind.CINEMA, "Dune", "Pathé", day=FRIDAY, time=time(18), people=2)
MESSAGE = Message("Thomas", "On se voit à 20 h ?", way=Way.WHATSAPP, phone="+33612345678")
COPY = Message("Thomas", "On se voit à 20 h ?", way=Way.COPY)
EVENT = NewEvent("Dentiste", "Rue Hoche", FRIDAY, time(9), 45)
TASK = NewTask("Rendre le devoir", TaskKind.HOMEWORK, FRIDAY)
THOMAS = Contact("Thomas Durand", "+33612345678", "thomas@example.com")
WORDS = "réserve pour Zorglub au 0612345678"

MakeBench = Callable[..., ActionsBench]


class FakeVoice:
    """Demande à la voix, dont le module ne ferme que le micro."""

    def __init__(self, state: VoiceState = VoiceState.READY) -> None:
        self.state = state
        self.cancelled = 0

    def cancel(self) -> None:
        self.cancelled += 1


@pytest.fixture
def make_bench(qt_app: QApplication, tmp_path: Path) -> Iterator[MakeBench]:
    """Construit des modules qui partagent leurs réglages, comme deux lancements d'Iris."""
    del qt_app
    made: list[ActionsBench] = []

    def _make(*answers: Answer, **options: object) -> ActionsBench:
        made.append(ActionsBench(tmp_path, *answers, **options))  # type: ignore[arg-type]
        return made[-1]

    yield _make
    for bench in made:
        bench.actions.stop()
        bench.ai.may_answer.set()
    let_ai_finish()
    translator.set_language("fr")


# ─── Demander ─────────────────────────────────────────────────────────────────


def test_a_request_becomes_cards(make_bench: MakeBench) -> None:
    """Le texte part nettoyé, avec l'heure et la langue ; les fiches attendent un clic."""
    bench = make_bench((TABLE, COPY))
    translator.set_language("en")
    bench.actions.ask("  Réserve\n une   table ")
    assert bench.actions.is_thinking
    let_ai_finish()
    assert bench.ai.asked == [("Réserve une table", (), NOW)]
    assert bench.ai.languages == ["en"]
    assert bench.actions.request == "Réserve une table"
    assert bench.shown == (TABLE, COPY)
    assert {step.status for step in bench.actions.steps} == {StepStatus.DRAFT}
    assert not bench.actions.is_thinking and bench.actions.problem is None
    assert bench.desktop.opened == bench.desktop.copied == bench.diary.events == []


def test_a_long_request_is_cut(make_bench: MakeBench) -> None:
    """Un texte collé par erreur ne part pas en entier."""
    bench = make_bench((TABLE,))
    bench.ask("mot " * 1_000)
    assert 0 < len(bench.ai.asked[0][0]) < 2 * MAX_REQUEST_CHARS
    assert 0 < len(bench.actions.request) <= MAX_REQUEST_CHARS


def test_a_number_on_the_cut_is_still_whole(make_bench: MakeBench) -> None:
    """Coupé, il passerait pour un vrai numéro : `read` doit le voir en entier."""
    bench = make_bench((TABLE,))
    request = "a" * (MAX_REQUEST_CHARS - 8) + " 0612345678"
    bench.ask(request)
    assert bench.ai.asked[0][0] == request


@pytest.mark.parametrize("text", ["", " \n\t "])
def test_an_empty_request_does_nothing(make_bench: MakeBench, text: str) -> None:
    """Pas même effacer la demande précédente."""
    bench = make_bench()
    bench.ask(text)
    assert bench.ai.asked == [] and not bench.actions.is_thinking


@pytest.mark.parametrize(
    ("state", "cancelled"),
    [
        (VoiceState.LISTENING, 1),
        (VoiceState.WRITING, 1),
        # Une demande écrite n'arrête pas un téléchargement.
        (VoiceState.DOWNLOADING, 0),
        (VoiceState.READY, 0),
    ],
)
def test_a_typed_request_closes_the_microphone(
    make_bench: MakeBench, state: VoiceState, cancelled: int
) -> None:
    """Ce qu'il entendrait encore prendrait la place de la demande."""
    voice = FakeVoice(state)
    bench = make_bench((TABLE,), voice=voice)
    bench.ask("réserve")
    assert voice.cancelled == cancelled and bench.shown == (TABLE,)


def test_nothing_leaves_without_consent_or_when_paused(make_bench: MakeBench) -> None:
    """Ni sans l'accord, ni quand le module est éteint."""
    refused = make_bench(ai_allowed=False)
    refused.ask()
    paused = make_bench()
    paused.actions.set_enabled(False)
    paused.ask()
    assert refused.ai.asked == paused.ai.asked == []
    assert not refused.actions.is_thinking and refused.actions.request == ""


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (AiError(AiProblem.LIMIT_REACHED, retry_after_s=0.01), AiProblem.LIMIT_REACHED),
        (AiError(AiProblem.OFFLINE), AiProblem.OFFLINE),
        (RuntimeError(WORDS), AiProblem.FAILED),
    ],
)
def test_a_failure_is_said_and_never_retried(
    make_bench: MakeBench, error: Exception, problem: AiProblem
) -> None:
    """Le quota est partagé par tous : un seul envoi, même quand l'IA dit d'attendre un instant."""
    bench = make_bench(error, (TASK,))
    bench.actions.add(TABLE)
    bench.ask()
    assert bench.actions.problem is problem and not bench.actions.is_thinking
    assert len(bench.ai.asked) == 1 and bench.shown == (TABLE,)
    bench.ask()
    assert bench.actions.problem is None and bench.shown == (TABLE, TASK)


def test_an_answer_that_changes_nothing_is_not_understood(make_bench: MakeBench) -> None:
    """L'IA n'a rien trouvé qu'Iris sache faire : les fiches restent, et Iris le dit."""
    bench = make_bench((), (TASK,))
    bench.actions.add(TABLE)
    bench.ask()
    assert bench.actions.is_not_understood and bench.shown == (TABLE,)
    bench.ask()
    assert not bench.actions.is_not_understood


@pytest.mark.parametrize(
    "give_up",
    [
        lambda bench: bench.actions.stop_asking(),
        lambda bench: bench.actions.set_ai_consent(False),
        lambda bench: bench.actions.set_enabled(False),
        lambda bench: bench.actions.stop(),
        # Depuis la page Consentements, sans passer par le module.
        lambda bench: bench.consents.set_consent(ConsentFeature.CLOUD_ACTIONS, granted=False),
    ],
)
def test_a_late_answer_is_ignored(
    make_bench: MakeBench, give_up: Callable[[ActionsBench], None]
) -> None:
    """La personne n'attend plus : rien ne change sous ses yeux."""
    bench = make_bench((TASK,))
    bench.actions.add(TABLE)
    bench.ai.hold()
    bench.actions.ask("demande")
    give_up(bench)
    bench.ai.may_answer.set()
    let_ai_finish()
    assert bench.shown == (TABLE,) and not bench.actions.is_thinking
    assert bench.actions.problem is None and not bench.actions.is_not_understood
    # Aucune fiche ne vient d'elle.
    assert bench.actions.request == ""


def test_nothing_leaves_once_the_consent_is_withdrawn(
    make_bench: MakeBench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le fil démarre parfois après que la personne a changé d'avis."""
    bench = make_bench((TASK,))
    waiting: list[Callable[[], None]] = []

    class LateThread:
        def __init__(self, target: Callable[..., None], args: tuple[object, ...], **_: object):
            waiting.append(partial(target, *args))

        def start(self) -> None:
            """Démarre quand le test le veut."""

    with monkeypatch.context() as patch:
        patch.setattr(threading, "Thread", LateThread)
        bench.actions.ask("demande")
    bench.consents.set_consent(ConsentFeature.CLOUD_ACTIONS, granted=False)
    waiting[0]()
    let_ai_finish()
    assert bench.ai.asked == [] and not bench.actions.is_thinking


def test_only_the_last_request_counts(qt_app: QApplication, make_bench: MakeBench) -> None:
    """La réponse à la première arrive en même temps : elle est écartée."""
    bench = make_bench((TASK,), (TABLE,))
    bench.ai.hold()
    bench.actions.ask("la première")
    wait_for(qt_app, lambda: len(bench.ai.asked) == 1)
    bench.actions.ask("la seconde")
    bench.ai.may_answer.set()
    let_ai_finish()
    assert bench.shown == (TABLE,) and bench.actions.request == "la seconde"


def test_an_answer_touches_only_what_the_request_changes(make_bench: MakeBench) -> None:
    """Une fiche corrigée garde sa place et son numéro. Une nouvelle n'en prend jamais un vieux."""
    later = replace(TABLE, time=time(21))
    bench = make_bench(Reading((later, TASK, None), (CINEMA,)))
    done = bench.confirm(COPY)
    table, task, event = (bench.actions.add(action) for action in (TABLE, TASK, EVENT))
    bench.ask("plutôt à 21 h, sans le dentiste, et un ciné")
    assert bench.ai.asked[0][1] == (TABLE, TASK, EVENT)
    assert bench.shown == (COPY, later, TASK, CINEMA)
    *kept, new = [step.id for step in bench.actions.steps]
    assert kept == [done, table, task] and new not in {done, table, task, event}
    assert not bench.actions.is_not_understood


def test_a_request_can_drop_every_card(make_bench: MakeBench) -> None:
    """« Annule tout » a été compris, même s'il ne reste rien à montrer."""
    bench = make_bench(Reading((None, None)))
    bench.actions.add(TABLE)
    bench.actions.add(TASK)
    bench.ask("annule tout")
    assert bench.actions.steps == () and not bench.actions.is_not_understood


def test_a_card_the_ai_dropped_can_come_back(make_bench: MakeBench) -> None:
    """À sa place, sans refaire la demande : l'IA a pu mal comprendre."""
    bench = make_bench(Reading((None, TASK, None)), (EVENT,))
    for action in (TABLE, TASK, COPY):
        bench.actions.add(action)
    said = list[str]()
    bench.actions.replied.connect(said.append)
    bench.ask("annule la table et le message")
    assert bench.shown == (TASK,) and bench.actions.dropped == (TABLE, COPY)
    assert said == ["C'est retiré."] and not bench.actions.is_not_understood
    bench.actions.take_back()
    assert bench.shown == (TABLE, TASK, COPY) and bench.actions.dropped == ()
    bench.actions.take_back()
    bench.ask("note le dentiste")
    assert bench.shown == (TABLE, TASK, COPY, EVENT) and bench.actions.dropped == ()


def test_a_new_request_forgets_what_the_last_one_dropped(make_bench: MakeBench) -> None:
    """« Remettre » ne parle que de la dernière demande."""
    bench = make_bench(Reading((None,)), (EVENT,))
    bench.actions.add(TABLE)
    bench.ask("annule la table")
    bench.ask("note le dentiste")
    bench.actions.take_back()
    assert bench.shown == (EVENT,)


def test_a_card_removed_by_a_click_can_come_back(make_bench: MakeBench) -> None:
    """La dernière, telle qu'elle était, jusqu'à la fiche ou à la demande suivante."""
    bench = make_bench((EVENT,))
    opened, draft = bench.confirm(TABLE), bench.actions.add(TASK)
    bench.actions.drop(opened)
    assert bench.shown == (TASK,) and bench.actions.dropped == (TABLE,)
    bench.actions.take_back()
    assert bench.shown == (TABLE, TASK) and bench.step(opened).status is StepStatus.OPENED
    bench.actions.drop(opened)
    bench.actions.drop(draft)
    assert bench.actions.dropped == (TASK,)
    # Terminée, elle est dans l'historique : la ranger ne se regrette pas.
    bench.actions.drop(bench.confirm(COPY))
    assert bench.actions.dropped == ()
    for turn_the_page in (lambda: bench.actions.add(MESSAGE), bench.ask):
        bench.actions.drop(bench.actions.add(CINEMA))
        assert bench.actions.dropped == (CINEMA,)
        turn_the_page()
        assert bench.actions.dropped == ()


def test_a_failure_does_not_speak_of_a_card_removed_meanwhile(make_bench: MakeBench) -> None:
    """« C'est retiré. » répondrait à une demande que l'IA n'a pas lue."""
    bench, heard = make_bench(AiError(AiProblem.OFFLINE)), list[str]()
    opened = bench.confirm(TABLE)
    bench.actions.replied.connect(heard.append)
    bench.ai.hold()
    bench.actions.ask("demande")
    bench.actions.drop(opened)
    bench.ai.may_answer.set()
    let_ai_finish()
    assert bench.actions.problem is AiProblem.OFFLINE and heard == []
    assert bench.actions.dropped == (TABLE,)


def test_a_click_on_a_card_the_ai_just_changed_does_nothing(make_bench: MakeBench) -> None:
    """La personne confirme ce qu'elle a lu, pas ce qui vient d'arriver à la même place."""
    bench = make_bench(Reading((replace(TABLE, people=20),)))
    step_id = bench.actions.add(TABLE)
    bench.ask()
    assert not bench.actions.confirm(step_id, TABLE)
    assert bench.desktop.opened == []


def test_a_corrected_card_forgets_its_problem(make_bench: MakeBench) -> None:
    """« Lien pas ouvert » parlait de l'ancienne. Une fiche qui ne change pas le garde."""
    later = replace(TABLE, time=time(21))
    bench = make_bench(Reading((later, CINEMA)))
    bench.desktop.can_open = False
    table, cinema = bench.confirm(TABLE), bench.confirm(CINEMA)
    bench.ask()
    assert bench.step(table).problem is None
    assert bench.step(cinema).problem is StepProblem.NOT_OPENED


def test_the_drafts_are_frozen_while_the_ai_thinks(make_bench: MakeBench) -> None:
    """Ses corrections porteraient sur une fiche qui n'est plus la même."""
    bench = make_bench((TASK,))
    opened = bench.confirm(MESSAGE)
    draft = bench.actions.add(TABLE)
    bench.ai.hold()
    bench.actions.ask("demande")
    bench.actions.change(draft, CINEMA)
    bench.actions.drop(draft)
    assert not bench.actions.confirm(draft, TABLE)
    assert bench.shown == (MESSAGE, TABLE)
    # Une fiche déjà confirmée n'attend rien de l'IA.
    bench.actions.finish(opened)
    assert bench.step(opened).status is StepStatus.DONE
    bench.actions.stop_asking()
    assert bench.actions.confirm(draft, TABLE)


def test_a_card_back_to_confirm_meanwhile_is_not_lost(make_bench: MakeBench) -> None:
    """L'agenda échoue pendant que l'IA réfléchit : elle ignore cette fiche, qui doit rester."""
    bench = make_bench(Reading((None,), (TASK,)))
    bench.diary.saves = None
    event = bench.confirm(EVENT)
    bench.actions.add(TABLE)
    bench.ai.hold()
    bench.actions.ask("demande")
    bench.diary.waiting[0](Saved.NOWHERE)
    bench.ai.may_answer.set()
    let_ai_finish()
    assert bench.shown == (EVENT, TASK)
    assert bench.step(event).problem is StepProblem.NOT_SAVED


def test_adding_a_card_stops_the_wait(make_bench: MakeBench) -> None:
    """La personne a préféré remplir elle-même."""
    bench = make_bench((TASK,))
    bench.ai.hold()
    bench.actions.ask("demande")
    bench.actions.add(TABLE)
    assert not bench.actions.is_thinking
    bench.ai.may_answer.set()
    let_ai_finish()
    assert bench.shown == (TABLE,)


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        # Ce qui manque à la première fiche incomplète, avec son nom : il peut y en avoir trois.
        (
            (TASK, replace(TABLE, time=None, people=None), Message()),
            ["Table : Chez Ada. Il me manque l'heure et le nombre de personnes."],
        ),
        ((TASK, COPY), ["C'est prêt. Relis, puis confirme."]),
        # Rien à lire ni à confirmer : la fiche a disparu, et cela s'entend.
        (Reading((None,)), ["C'est retiré."]),
        ((), []),
        (AiError(AiProblem.OFFLINE), []),
    ],
)
def test_what_iris_says_aloud(make_bench: MakeBench, answer: Answer, said: list[str]) -> None:
    """Une phrase au plus par demande."""
    bench, heard = make_bench(answer), list[str]()
    # Incomplète elle aussi, mais la demande n'en parle pas.
    bench.actions.add(replace(CINEMA, people=None))
    bench.actions.replied.connect(heard.append)
    bench.ask()
    assert heard == said


def test_iris_says_when_everything_is_ready(make_bench: MakeBench) -> None:
    """Une seule fois, à la dernière fiche terminée."""
    bench, heard = make_bench(), list[str]()
    bench.actions.replied.connect(heard.append)
    table, copy = bench.actions.add(TABLE), bench.actions.add(COPY)
    bench.confirm(TASK)
    bench.actions.confirm(copy, COPY)
    bench.actions.finish(copy)
    assert heard == []
    bench.actions.confirm(table, TABLE)
    bench.actions.finish(table)
    bench.actions.finish(table)
    assert heard == ["Tout est prêt"]


# ─── Destinataire et numéros ──────────────────────────────────────────────────

NEW = Message("Thomas", "Salut")


@pytest.mark.parametrize(
    ("message", "contacts", "filled"),
    [
        (NEW, (THOMAS,), replace(NEW, phone=THOMAS.phone, email=THOMAS.email, way=Way.WHATSAPP)),
        # Majuscules, accents et espaces oubliés.
        (
            replace(NEW, recipient=" helene  DURAND"),
            (THOMAS, Contact("Hélène Durand", email="h@example.com")),
            replace(NEW, recipient=" helene  DURAND", email="h@example.com", way=Way.EMAIL),
        ),
        # Le moyen choisi par la personne reste.
        (
            replace(NEW, way=Way.COPY),
            (THOMAS,),
            replace(NEW, phone=THOMAS.phone, email=THOMAS.email, way=Way.COPY),
        ),
        # Un numéro sans indicatif ne marche pas dans WhatsApp.
        (
            NEW,
            (Contact("Thomas", "0470123456", "t@example.com"),),
            replace(NEW, phone="0470123456", email="t@example.com", way=Way.EMAIL),
        ),
        (NEW, (Contact("Thomas", "0470123456"),), replace(NEW, phone="0470123456")),
        # Deux Thomas : ne pas choisir, même si l'un n'a pas de nom de famille.
        (NEW, (THOMAS, Contact("Thomas Petit", "+33600000000")), NEW),
        (NEW, (THOMAS, Contact("thomas", "+33600000000")), NEW),
        # Le nom complet lève le doute.
        (
            replace(NEW, recipient="Thomas Petit"),
            (THOMAS, Contact("Thomas Petit", "+33600000000")),
            replace(NEW, recipient="Thomas Petit", phone="+33600000000", way=Way.WHATSAPP),
        ),
        # Ni un nom de famille seul, ni un morceau de prénom, ni personne.
        (replace(NEW, recipient="Durand"), (THOMAS,), replace(NEW, recipient="Durand")),
        (replace(NEW, recipient="Tho"), (THOMAS,), replace(NEW, recipient="Tho")),
        (replace(NEW, recipient=""), (THOMAS,), replace(NEW, recipient="")),
        # L'adresse écrite dans la demande l'emporte sur le carnet.
        (
            replace(NEW, email="autre@example.com"),
            (THOMAS,),
            replace(NEW, email="autre@example.com"),
        ),
    ],
)
def test_the_recipient_is_found_on_this_pc(
    make_bench: MakeBench, message: Message, contacts: tuple[Contact, ...], filled: Message
) -> None:
    """Dans le doute, aucun contact n'est choisi : le message irait à quelqu'un d'autre."""
    bench = make_bench((message,), contacts=contacts)
    bench.ask()
    assert bench.shown == (filled,)
    # L'IA n'a rien su des contacts.
    assert bench.ai.asked == [("demande", (), NOW)]


def test_a_message_sent_to_someone_else_changes_number(make_bench: MakeBench) -> None:
    """« Plutôt à Léa » : l'interprète retire le numéro de Thomas, le carnet donne celui de Léa."""
    lea = Contact("Léa", "+33600000000")
    bench = make_bench(Reading((replace(NEW, recipient="Léa"),)), contacts=(THOMAS, lea))
    bench.actions.add(MESSAGE)
    bench.ask("plutôt à Léa")
    assert bench.shown == (replace(NEW, recipient="Léa", phone=lea.phone, way=Way.WHATSAPP),)


def test_a_card_filled_by_hand_keeps_its_recipient(make_bench: MakeBench) -> None:
    """Seule l'IA laisse un nom sans numéro : la personne, elle, a pu le vouloir."""
    bench = make_bench(contacts=(THOMAS,))
    bench.actions.add(NEW)
    assert bench.shown == (NEW,)


def test_the_number_of_a_message_gets_its_country(make_bench: MakeBench) -> None:
    """Celui que l'IA a relevé dans la demande : WhatsApp ne lit que la forme internationale."""
    bench = make_bench((replace(MESSAGE, phone="0612345678"),))
    bench.ask()
    assert bench.shown == (MESSAGE,)


@pytest.mark.parametrize("change", [False, True], ids=["added", "changed"])
def test_what_the_person_typed_is_kept_as_it_is(make_bench: MakeBench, change: bool) -> None:
    """Retouché, le numéro ne serait plus celui affiché, et la fiche ne se confirmerait jamais."""
    bench = make_bench()
    typed = replace(TABLE, way=Way.PHONE, phone="04 76 00 00 00")
    step_id = bench.actions.add(TABLE if change else typed)
    if change:
        bench.actions.change(step_id, typed)
    assert bench.shown == (typed,)
    assert bench.actions.confirm(step_id, typed)


def test_the_country_is_the_one_of_the_system(
    make_bench: MakeBench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deux lettres, et rien quand le système ne le dit pas."""
    for name, country, phone in (
        ("fr_FR", "FR", "+33612345678"),
        ("fr_BE", "BE", "0612345678"),
        ("C", "", "0612345678"),
    ):
        monkeypatch.setattr(QLocale, "system", lambda name=name: QLocale(name))
        assert engine._system_country() == country
        bench = make_bench((replace(MESSAGE, phone="0612345678"),), country=None)
        bench.ask()
        assert bench.shown == (replace(MESSAGE, phone=phone),)


# ─── Confirmer ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("action", "opened", "status"),
    [
        (TABLE, "https://www.google.com/maps/search/?api=1&query=Chez Ada Grenoble", "opened"),
        (CINEMA, "https://www.google.com/search?q=Dune Pathé séances", "opened"),
        (replace(TABLE, way=Way.PHONE, phone="+33476000000"), None, "opened"),
        (MESSAGE, "https://wa.me/33612345678?text=On se voit à 20 h ?", "opened"),
        (
            replace(MESSAGE, way=Way.EMAIL, email="t@example.com", subject="Ce soir"),
            "mailto:t@example.com?subject=Ce soir&body=On se voit à 20 h ?",
            "opened",
        ),
        (COPY, None, "done"),
        (EVENT, None, "done"),
        (TASK, None, "done"),
    ],
)
def test_what_one_click_does(
    make_bench: MakeBench, action: Action, opened: str | None, status: str
) -> None:
    """Une page, une appli, une copie ou une note : une seule chose, et une seule fois."""
    bench = make_bench()
    changes: list[tuple[StepStatus, ...]] = []
    step_id = bench.actions.add(action)
    bench.actions.changed.connect(
        lambda: changes.append(tuple(step.status for step in bench.actions.steps))
    )
    assert bench.actions.confirm(step_id, action)
    assert changes and changes[-1] == (StepStatus(status),)
    assert not bench.actions.confirm(step_id, action)
    assert [unquote(address) for address in bench.desktop.opened] == ([opened] if opened else [])
    assert bench.desktop.copied == ([COPY.text] if action == COPY else [])
    assert len(bench.diary.events) == (action == EVENT)
    assert bench.diary.tasks == ([(TASK.title, TASK.kind, TASK.due)] if action == TASK else [])
    # Seul ce qui est fini va dans l'historique.
    assert len(bench.actions.history) == (status == "done")


def test_a_booking_by_mail_says_everything(make_bench: MakeBench) -> None:
    """Objet et texte de `shared/action_texts.py`, au nom choisi."""
    bench = make_bench()
    bench.actions.set_booking_name("  Ada \n Martin ")
    bench.confirm(replace(TABLE, way=Way.EMAIL, email="ada@example.com"))
    (address,) = bench.desktop.opened
    assert address.startswith("mailto:ada@example.com?subject=R%C3%A9servation%2C%20vendredi")
    assert "au nom de Ada Martin.\r\n" in unquote(address)
    assert "une table pour 2 personnes" in unquote(address)


@pytest.mark.parametrize(
    "prepare",
    [
        lambda bench, step_id: bench.actions.change(step_id, replace(TABLE, people=8)),
        lambda bench, step_id: bench.actions.drop(step_id),
        lambda bench, step_id: bench.actions.set_enabled(False),
        lambda bench, step_id: bench.actions.confirm(step_id, TABLE),
        # L'heure est passée depuis que la fiche est affichée.
        lambda bench, step_id: setattr(bench, "now", NOW + timedelta(days=30)),
    ],
)
def test_a_click_that_does_nothing(
    make_bench: MakeBench, prepare: Callable[[ActionsBench, int], object]
) -> None:
    """Fiche changée, retirée ou déjà confirmée, module en pause, ou trop tard."""
    bench = make_bench()
    step_id = bench.actions.add(TABLE)
    prepare(bench, step_id)
    before, opened = bench.actions.steps, list(bench.desktop.opened)
    assert not bench.actions.confirm(step_id, TABLE)
    assert bench.actions.steps == before and bench.desktop.opened == opened


def test_an_incomplete_card_does_nothing(make_bench: MakeBench) -> None:
    """Il manque le nombre de personnes."""
    bench = make_bench()
    incomplete = replace(TABLE, people=None)
    assert not bench.actions.confirm(bench.actions.add(incomplete), incomplete)
    assert not bench.actions.confirm(99, TABLE)
    assert bench.desktop.opened == []


def test_a_second_click_during_the_opening_does_nothing(make_bench: MakeBench) -> None:
    """Windows peut traiter le clic suivant pendant qu'il ouvre le navigateur."""
    bench = make_bench()
    step_id = bench.actions.add(TABLE)
    again: list[bool] = []
    bench.desktop.while_opening = lambda: again.append(bench.actions.confirm(step_id, TABLE))
    assert bench.actions.confirm(step_id, TABLE)
    assert again == [False] and len(bench.desktop.opened) == 1


def test_a_card_dropped_during_the_opening_stays_dropped(make_bench: MakeBench) -> None:
    """Au premier clic comme en rouvrant."""
    bench = make_bench()
    step_id = bench.actions.add(TABLE)
    bench.desktop.while_opening = lambda: bench.actions.drop(step_id)
    bench.actions.confirm(step_id, TABLE)
    assert bench.actions.steps == ()
    bench.desktop.while_opening = None
    step_id = bench.confirm(MESSAGE)
    bench.desktop.while_opening = lambda: bench.actions.finish(step_id)
    bench.actions.open_again(step_id)
    assert bench.step(step_id).status is StepStatus.DONE


@pytest.mark.parametrize("action", [TABLE, MESSAGE])
def test_nothing_opens(make_bench: MakeBench, action: Action) -> None:
    """La fiche redevient à confirmer, et le second essai efface le problème."""
    bench = make_bench()
    bench.desktop.can_open = False
    step_id = bench.confirm(action)
    step = bench.step(step_id)
    assert (step.status, step.problem) == (StepStatus.DRAFT, StepProblem.NOT_OPENED)
    assert bench.actions.history == () and bench.desktop.copied == []
    bench.desktop.can_open = True
    assert bench.actions.confirm(step_id, action)
    step = bench.step(step_id)
    assert (step.status, step.problem) == (StepStatus.OPENED, None)


def test_correcting_a_card_forgets_its_problem(make_bench: MakeBench) -> None:
    """« Rien ne s'ouvre » ne parle plus de la nouvelle fiche."""
    bench = make_bench()
    bench.desktop.can_open = False
    step_id = bench.confirm(TABLE)
    bench.actions.change(step_id, CINEMA)
    assert bench.step(step_id).problem is None


@pytest.mark.parametrize("way", [Way.WHATSAPP, Way.EMAIL])
def test_a_text_too_long_for_a_link_is_copied(make_bench: MakeBench, way: Way) -> None:
    """L'appli s'ouvre sans le texte, et la fiche dit de le coller."""
    bench = make_bench()
    text = "é" * 1_000
    message = replace(MESSAGE, text=text, way=way, email="t@example.com")
    # Dit avant le clic : la personne sait qu'elle aura à coller.
    assert bench.actions.leaves_text_out(message)
    assert not bench.actions.leaves_text_out(replace(message, text="Salut"))
    assert not bench.actions.leaves_text_out(replace(message, way=Way.COPY))
    step_id = bench.confirm(message)
    assert bench.step(step_id).is_text_copied and bench.desktop.copied == [text]
    assert len(bench.desktop.opened) == 1 and "%C3%A9" not in bench.desktop.opened[0]
    assert not bench.step(bench.confirm(MESSAGE)).is_text_copied


# ─── L'agenda et les tâches ───────────────────────────────────────────────────


def test_an_event_goes_into_the_diary(make_bench: MakeBench) -> None:
    """Avec son lieu et sa durée."""
    bench = make_bench()
    step_id = bench.confirm(EVENT)
    starts = datetime(2027, 1, 1, 9)
    assert bench.diary.events == [
        Event("Dentiste", "Rue Hoche", starts, starts + timedelta(minutes=45), False)
    ]
    assert bench.actions.history == (PastAction(NOW, "Dentiste", starts),)
    assert not bench.step(step_id).is_only_on_this_pc


def test_the_diary_answers_later_and_only_once(make_bench: MakeBench) -> None:
    """L'agenda en ligne prend son temps : la fiche attend, puis ne bouge plus."""
    bench = make_bench()
    bench.diary.saves = None
    step_id = bench.confirm(EVENT)
    assert bench.step(step_id).status is StepStatus.WORKING
    (answer,) = bench.diary.waiting
    answer(Saved.ONLY_HERE)
    answer(Saved.NOWHERE)
    answer(Saved.EVERYWHERE)
    step = bench.step(step_id)
    assert (step.status, step.problem) == (StepStatus.DONE, None) and step.is_only_on_this_pc
    assert len(bench.actions.history) == 1


def test_an_old_answer_does_not_settle_a_new_attempt(make_bench: MakeBench) -> None:
    """Le premier essai a échoué et se répète : le second attend toujours sa réponse."""
    bench = make_bench()
    bench.diary.saves = None
    step_id = bench.confirm(EVENT)
    bench.diary.waiting[0](Saved.NOWHERE)
    assert bench.step(step_id).problem is StepProblem.NOT_SAVED
    assert bench.actions.confirm(step_id, EVENT)
    bench.diary.waiting[0](Saved.EVERYWHERE)
    assert bench.step(step_id).status is StepStatus.WORKING
    bench.diary.waiting[1](Saved.EVERYWHERE)
    assert bench.step(step_id).status is StepStatus.DONE


def test_a_card_dropped_before_the_diary_answers(make_bench: MakeBench) -> None:
    """Elle ne revient pas, et rien n'échoue."""
    bench = make_bench()
    bench.diary.saves = None
    bench.actions.drop(bench.confirm(EVENT))
    bench.diary.waiting[0](Saved.EVERYWHERE)
    assert bench.actions.steps == () == bench.actions.history


def test_nothing_is_saved(make_bench: MakeBench) -> None:
    """L'évènement et la tâche redeviennent à confirmer."""
    bench = make_bench()
    bench.diary.saves, bench.diary.keeps_tasks = Saved.NOWHERE, False
    for action in (EVENT, TASK):
        step = bench.step(bench.confirm(action))
        assert (step.status, step.problem) == (StepStatus.DRAFT, StepProblem.NOT_SAVED)
    assert bench.actions.history == ()


# ─── Finir, rouvrir, retirer ──────────────────────────────────────────────────


def test_a_finished_booking_goes_into_the_diary(make_bench: MakeBench) -> None:
    """« C'est réservé » : la date est notée, avec le lieu et la ville."""
    bench = make_bench()
    step_id = bench.confirm(TABLE)
    assert bench.diary.events == []
    bench.actions.finish(step_id)
    starts = datetime(2027, 1, 1, 20)
    assert bench.diary.events == [
        Event("Table : Chez Ada", "Chez Ada, Grenoble", starts, starts + timedelta(hours=2), False)
    ]
    assert bench.step(step_id).status is StepStatus.DONE
    assert bench.actions.history == (PastAction(NOW, "Table : Chez Ada", starts),)
    bench.actions.finish(step_id)
    assert len(bench.diary.events) == 1


def test_what_was_agreed_on_an_opened_booking_can_still_change(make_bench: MakeBench) -> None:
    """Plus de place à 20 h, ni là : l'agenda reçoit ce qui a vraiment été réservé."""
    bench = make_bench()
    step_id = bench.confirm(TABLE)
    moved = replace(TABLE, place="Chez Lina", day=date(2027, 1, 2), time=time(21, 30))
    # Le reste a déjà servi à ouvrir la page.
    bench.actions.change(step_id, replace(moved, city="Lyon", people=9, way=Way.PHONE))
    assert bench.step(step_id).action == moved
    assert bench.step(step_id).status is StepStatus.OPENED
    bench.actions.finish(step_id)
    (event,) = bench.diary.events
    assert (event.title, event.starts) == ("Table : Chez Lina", datetime(2027, 1, 2, 21, 30))
    bench.actions.change(step_id, TABLE)
    assert bench.step(step_id).action == moved


@pytest.mark.parametrize(
    ("action", "other"),
    [(MESSAGE, replace(MESSAGE, text="Non")), (TASK, NewTask("Autre")), (TABLE, MESSAGE)],
)
def test_nothing_else_changes_once_confirmed(
    make_bench: MakeBench, action: Action, other: Action
) -> None:
    """La carte montrerait autre chose que ce qui est parti."""
    bench = make_bench()
    step_id = bench.confirm(action)
    bench.actions.change(step_id, other)
    bench.actions.change(99, other)
    assert bench.shown == (action,)


def test_a_finished_booking_the_diary_refuses(make_bench: MakeBench) -> None:
    """Elle reste à finir : la personne peut réessayer."""
    bench = make_bench()
    bench.diary.saves = Saved.NOWHERE
    step_id = bench.confirm(TABLE)
    bench.actions.finish(step_id)
    step = bench.step(step_id)
    assert (step.status, step.problem) == (StepStatus.OPENED, StepProblem.NOT_SAVED)
    bench.diary.saves = Saved.EVERYWHERE
    bench.actions.finish(step_id)
    step = bench.step(step_id)
    assert (step.status, step.problem) == (StepStatus.DONE, None)


def test_a_sent_message_leaves_only_its_title(make_bench: MakeBench) -> None:
    """Le texte d'un message n'est jamais gardé."""
    bench = make_bench()
    bench.actions.finish(bench.confirm(MESSAGE))
    assert bench.actions.history == (PastAction(NOW, "Message à Thomas"),)
    assert bench.diary.events == []


def test_only_an_opened_card_can_be_finished(make_bench: MakeBench) -> None:
    """Ni une fiche à confirmer, ni un numéro inconnu."""
    bench = make_bench()
    step_id = bench.actions.add(TABLE)
    bench.actions.finish(step_id)
    bench.actions.finish(99)
    assert bench.step(step_id).status is StepStatus.DRAFT and bench.diary.events == []


def test_opening_again_changes_nothing_else(make_bench: MakeBench) -> None:
    """La même page ou la même copie, sans nouvelle ligne dans l'historique."""
    bench = make_bench()
    opened, copied = bench.confirm(TABLE), bench.confirm(COPY)
    draft = bench.actions.add(CINEMA)
    before, history = bench.actions.steps, bench.actions.history
    for step_id in (opened, copied, draft, 99):
        bench.actions.open_again(step_id)
    assert len(bench.desktop.opened) == 2 and len(set(bench.desktop.opened)) == 1
    assert bench.desktop.copied == [COPY.text] * 2
    assert (bench.actions.steps, bench.actions.history) == (before, history)


def test_opening_again_can_fail(make_bench: MakeBench) -> None:
    """La fiche le dit, et reste à finir."""
    bench = make_bench()
    step_id = bench.confirm(TABLE)
    bench.desktop.can_open = False
    bench.actions.open_again(step_id)
    step = bench.step(step_id)
    assert (step.status, step.problem) == (StepStatus.OPENED, StepProblem.NOT_OPENED)


def test_a_paused_module_does_not_act(make_bench: MakeBench) -> None:
    """Ni ouvrir de nouveau, ni noter dans l'agenda."""
    bench = make_bench()
    step_id = bench.confirm(TABLE)
    bench.actions.set_enabled(False)
    bench.actions.open_again(step_id)
    bench.actions.finish(step_id)
    assert len(bench.desktop.opened) == 1 and bench.diary.events == []


# ─── Réglages ─────────────────────────────────────────────────────────────────


def test_the_switch_is_remembered(make_bench: MakeBench) -> None:
    """Allumé au premier départ. Éteindre ferme le micro et garde les fiches."""
    voice = FakeVoice()
    bench = make_bench(voice=voice)
    assert bench.actions.status is ModuleStatus.RUNNING and bench.actions.voice is voice
    bench.actions.add(TABLE)
    bench.actions.set_enabled(False)
    assert bench.actions.status is ModuleStatus.PAUSED and voice.cancelled == 1
    assert bench.shown == (TABLE,)
    assert make_bench().actions.status is ModuleStatus.PAUSED
    bench.actions.set_enabled(True)
    assert make_bench().actions.status is ModuleStatus.RUNNING


def test_closing_iris_keeps_the_switch(make_bench: MakeBench) -> None:
    """`stop` ferme le micro, sans éteindre le module pour la prochaine fois."""
    voice = FakeVoice()
    make_bench(voice=voice).actions.stop()
    assert voice.cancelled == 1
    assert make_bench().actions.status is ModuleStatus.RUNNING


def test_the_consent_is_the_one_of_the_actions(make_bench: MakeBench) -> None:
    """Accordé et retiré ici, lu partout."""
    bench = make_bench(ai_allowed=False)
    assert not bench.actions.ai_consent_granted
    bench.actions.set_ai_consent(True)
    assert bench.consents.is_granted(ConsentFeature.CLOUD_ACTIONS)


def test_contacts_are_tidied(make_bench: MakeBench) -> None:
    """Sans nom, rien n'est gardé."""
    bench = make_bench()
    bench.actions.keep_contact(Contact("  Thomas \n Durand ", "06 12 34 56 78", " t@example.com "))
    bench.actions.keep_contact(Contact("  ", "0612345678"))
    assert bench.actions.contacts == (Contact("Thomas Durand", "+33612345678", "t@example.com"),)
    assert bench.actions.keep_contact(Contact("Tom", "0612345678"), "Thomas Durand")
    assert bench.actions.contacts == (Contact("Tom", "+33612345678"),)
    assert bench.actions.forget_contact("Tom")
    assert bench.actions.contacts == ()
    bench.actions.set_booking_name("a" * 1_000)
    assert len(bench.actions.booking_name) == MAX_SHORT_CHARS


def test_a_broken_notebook_stops_nothing(make_bench: MakeBench) -> None:
    """Rien n'est retenu, l'écran peut le dire, et l'action se fait quand même."""
    bench = make_bench()
    bench.confirm(COPY)
    bench.actions.clear_history()
    assert bench.actions.history == () and not bench.actions.is_memory_broken
    bench.notebook.is_broken = True
    assert bench.step(bench.confirm(TASK)).status is StepStatus.DONE
    assert bench.actions.is_memory_broken and bench.actions.history == ()
    kept = (
        bench.actions.keep_contact(THOMAS),
        bench.actions.forget_contact(THOMAS.name),
        bench.actions.set_booking_name("Martin"),
        bench.actions.clear_history(),
    )
    assert not any(kept)


def test_a_broken_notebook_can_start_over(make_bench: MakeBench) -> None:
    """Et l'écran l'apprend, même si rien n'a changé."""
    bench, changes = make_bench(contacts=(THOMAS,)), list[bool]()
    bench.actions.changed.connect(lambda: changes.append(bench.actions.is_memory_broken))
    assert not bench.actions.start_memory_over() and bench.actions.contacts == (THOMAS,)
    bench.notebook.is_broken = True
    assert bench.actions.start_memory_over() and bench.actions.contacts == ()
    assert changes == [False, False]


def test_the_log_says_only_the_kind_and_the_state(
    make_bench: MakeBench,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Ni nom, ni texte, ni numéro, ni lien, ni demande, même quand un fil échoue."""
    caplog.set_level(logging.DEBUG)
    bench = make_bench(RuntimeError(WORDS))
    bench.ask(WORDS)
    for action in (TABLE, MESSAGE, COPY, EVENT, TASK):
        step_id = bench.confirm(action)
        bench.actions.open_again(step_id)
        bench.actions.finish(step_id)
    bench.desktop.can_open = False
    bench.confirm(MESSAGE)
    written = caplog.text + "".join(capfd.readouterr())
    assert "RuntimeError" in written and "Message : not_opened" in written
    for private in (
        "Zorglub",
        "061234",
        "336",
        "Thomas",
        "20 h",
        "Ada",
        "Dentiste",
        "http",
        "Rendre",
    ):
        assert private not in written
