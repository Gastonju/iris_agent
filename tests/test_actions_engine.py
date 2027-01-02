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
from shared.action_texts import (
    ALREADY_NOTED,
    NOT_UNDERSTOOD,
    NOTHING_TO_CHANGE,
    PARTLY_READ,
    TELL_THE_PLACE,
)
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
from shared.ask_ai import PROBLEM_MESSAGES, AiError, AiProblem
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
BY_MAIL = replace(TABLE, way=Way.EMAIL, email="ada@example.com")
FILM_BY_PHONE = replace(CINEMA, way=Way.PHONE, phone="+33476000000")
COURT = replace(FILM_BY_PHONE, kind=BookingKind.OTHER, what="court de tennis · 2 h")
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
    # Un retour à la ligne sépare un numéro du nombre qui le suit : il reste.
    bench.actions.ask("  Appelle le 06\u200b12345678 \n 2   personnes ")
    assert bench.actions.is_thinking
    let_ai_finish()
    assert bench.ai.asked == [("Appelle le 0612345678\n2 personnes", (), NOW)]
    assert bench.ai.languages == ["en"]
    assert bench.actions.request == "Appelle le 0612345678\n2 personnes"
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
    assert bench.actions.request == "demande"
    bench.ask()
    assert not bench.actions.is_not_understood


@pytest.mark.parametrize(
    ("answer", "request_left"), [((), ""), (Reading((), (COPY,), is_partial=True), "demande")]
)
def test_filling_a_card_by_hand_ends_what_iris_said(
    make_bench: MakeBench, answer: Answer, request_left: str
) -> None:
    """« Je n'ai rien trouvé » resterait au-dessus de la fiche que la personne remplit."""
    bench = make_bench(answer)
    bench.ask()
    assert bench.actions.is_not_understood or bench.actions.is_partly_read
    bench.actions.add(TASK)
    assert not bench.actions.is_not_understood and not bench.actions.is_partly_read
    assert bench.actions.request == request_left


@pytest.mark.parametrize(
    ("empty", "asked", "is_filled"),
    [
        (Message(way=Way.PHONE), Message("Thomas", way=Way.PHONE), True),
        (Booking(BookingKind.CINEMA), CINEMA, True),
        (NewTask(), TASK, True),
        # Autre chose : la personne voulait peut-être les deux.
        (Message(), Message("Thomas", way=Way.PHONE), False),
        (Booking(BookingKind.TABLE), CINEMA, False),
        # Déjà commencée.
        (Message("Ada", way=Way.PHONE), Message("Thomas", way=Way.PHONE), False),
    ],
)
def test_a_request_fills_the_empty_card_that_was_waiting(
    make_bench: MakeBench, empty: Action, asked: Action, is_filled: bool
) -> None:
    """« Appel », puis « appelle Thomas » : deux fiches d'appel, dont une vide, trompaient."""
    bench = make_bench((asked,))
    bench.actions.add(empty)
    bench.ask()
    assert bench.shown == ((asked,) if is_filled else (empty, asked))
    assert bench.actions.dropped == ()


def test_one_empty_card_is_filled_once(make_bench: MakeBench) -> None:
    ada, thomas = (Message(name, way=Way.PHONE) for name in ("Ada", "Thomas"))
    bench = make_bench((ada, thomas))
    bench.actions.add(Message(way=Way.PHONE))
    bench.ask()
    assert bench.shown == (ada, thomas)


@pytest.mark.parametrize("is_address_lost", [False, True])
def test_a_request_without_any_card_is_not_read_in_part(
    make_bench: MakeBench, is_address_lost: bool
) -> None:
    """« C'est à qui, le 06… ? » : « relis tes fiches » n'en montrerait aucune."""
    nothing = Reading((TABLE,), (), is_partial=True, is_address_lost=is_address_lost)
    bench, heard = make_bench(nothing), list[str]()
    bench.actions.add(TABLE)
    bench.actions.replied.connect(heard.append)
    bench.ask("c'est à qui, le 06 12 34 56 78 ?")
    assert bench.actions.is_not_understood and not bench.actions.is_partly_read
    assert heard == [NOTHING_TO_CHANGE]
    # Dite à voix haute, elle ne serait plus nulle part.
    assert bench.actions.request == "c'est à qui, le 06 12 34 56 78 ?"


@pytest.mark.parametrize(
    "answer",
    [Reading((replace(TABLE, people=4),), (), True), Reading((TABLE,), (TASK,), True)],
)
def test_iris_says_when_something_may_be_missing(make_bench: MakeBench, answer: Reading) -> None:
    """« C'est prêt » cacherait une action, ou une heure, que l'IA a mal écrite."""
    bench, heard = make_bench(answer, (EVENT,)), list[str]()
    bench.actions.add(TABLE)
    bench.actions.replied.connect(heard.append)
    bench.ask()
    assert bench.actions.is_partly_read and not bench.actions.is_not_understood
    assert heard == [PARTLY_READ]
    # Dès la demande suivante : si elle échoue, l'écran ne parle que d'elle.
    bench.ai.hold()
    bench.actions.ask("la suivante")
    assert not bench.actions.is_partly_read
    bench.ai.may_answer.set()
    let_ai_finish()
    assert not bench.actions.is_partly_read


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


def test_withdrawing_the_consent_stops_the_wait_at_once(make_bench: MakeBench) -> None:
    """Rendu avant la réponse, il ne la fait pas revenir : la demande est oubliée."""
    bench = make_bench((TASK,))
    bench.ai.hold()
    bench.actions.ask("demande")
    bench.actions.set_ai_consent(False)
    assert not bench.actions.is_thinking and bench.actions.request == ""
    bench.actions.set_ai_consent(True)
    bench.ai.may_answer.set()
    let_ai_finish()
    assert bench.shown == ()


@pytest.mark.parametrize(
    "change_mind",
    [
        lambda bench: bench.consents.set_consent(ConsentFeature.CLOUD_ACTIONS, granted=False),
        lambda bench: bench.actions.stop_asking(),
        lambda bench: bench.actions.set_enabled(False),
    ],
)
def test_nothing_leaves_once_the_person_changed_their_mind(
    make_bench: MakeBench,
    monkeypatch: pytest.MonkeyPatch,
    change_mind: Callable[[ActionsBench], None],
) -> None:
    """Le fil démarre parfois après."""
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
    change_mind(bench)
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
    assert bench.shown == (TASK,) and bench.gone == (TABLE, COPY)
    assert said == ["C'est retiré."] and not bench.actions.is_not_understood
    bench.actions.take_back()
    assert bench.shown == (TABLE, TASK, COPY) and bench.gone == ()
    bench.actions.take_back()
    bench.ask("note le dentiste")
    assert bench.shown == (TABLE, TASK, COPY, EVENT) and bench.gone == ()


def test_a_new_request_forgets_what_the_last_one_dropped(make_bench: MakeBench) -> None:
    """« Remettre » ne parle que de la dernière demande."""
    bench = make_bench(Reading((None,)), (EVENT,), Reading((None,)))
    bench.actions.add(TABLE)
    bench.ask("annule la table")
    bench.ask("note le dentiste")
    bench.actions.take_back()
    assert bench.shown == (EVENT,)
    bench.actions.drop(bench.actions.add(TASK))
    assert bench.gone == (TASK,)
    bench.ask("annule le dentiste")
    assert bench.gone == (EVENT,)


@pytest.mark.parametrize("answer", [(), AiError(AiProblem.OFFLINE), Reading((), is_partial=True)])
def test_a_request_that_changes_nothing_lets_the_last_card_come_back(
    make_bench: MakeBench, answer: Answer
) -> None:
    """« Non, remets-la » : l'IA ne sait plus rien de cette fiche, et le bouton disparaissait."""
    bench = make_bench(Reading((None,)), answer)
    bench.actions.add(TABLE)
    bench.ask("annule la table")
    bench.ask("non, remets-la")
    assert bench.gone == (TABLE,)
    bench.actions.take_back()
    assert bench.shown == (TABLE,)


def test_a_card_removed_by_a_click_can_come_back(make_bench: MakeBench) -> None:
    """La dernière, telle qu'elle était, jusqu'à la fiche ou à la demande suivante."""
    bench = make_bench((EVENT,))
    opened, draft = bench.confirm(TABLE), bench.actions.add(TASK)
    bench.actions.drop(opened)
    assert bench.shown == (TASK,) and bench.gone == (TABLE,)
    bench.actions.take_back()
    assert bench.shown == (TABLE, TASK) and bench.step(opened).status is StepStatus.OPENED
    bench.actions.drop(opened)
    bench.actions.drop(draft)
    assert bench.gone == (TASK,)
    # Terminée, elle est dans l'historique : la ranger ne se regrette pas.
    bench.actions.drop(bench.confirm(COPY))
    assert bench.gone == ()
    # Et ranger ce qui est fini n'empêche pas de reprendre la fiche retirée juste avant.
    done, draft = bench.confirm(COPY), bench.actions.add(CINEMA)
    bench.actions.drop(draft)
    bench.actions.drop(done)
    assert bench.gone == (CINEMA,)
    for turn_the_page in (lambda: bench.actions.add(MESSAGE), bench.ask):
        bench.actions.drop(bench.actions.add(CINEMA))
        assert bench.gone == (CINEMA,)
        turn_the_page()
        assert bench.gone == ()


def test_a_card_that_a_request_replaced_outlives_the_next_click(make_bench: MakeBench) -> None:
    """« On sera quatre », et il n'y a plus de place : la table pour deux est peut-être réservée."""
    four = replace(TABLE, people=4)
    bench = make_bench(Reading((TASK, four)), (EVENT,))
    task = bench.actions.add(TASK)
    table = bench.confirm(TABLE)
    bench.ask("finalement on sera quatre")
    assert bench.shown == (TASK, four) and bench.gone == (TABLE,)
    bench.actions.drop(bench.actions.steps[-1].id)
    assert bench.gone == (TABLE, four)
    # D'un clic, seule la dernière revient.
    bench.actions.drop(task)
    assert bench.gone == (TABLE, TASK)
    bench.actions.take_back()
    assert bench.shown == (TASK, TABLE) and bench.step(table).status is StepStatus.OPENED
    bench.actions.drop(bench.actions.add(COPY))
    assert bench.gone == (COPY,)


@pytest.mark.parametrize(
    ("answer", "said", "dropped"),
    [
        (AiError(AiProblem.OFFLINE), PROBLEM_MESSAGES[AiProblem.OFFLINE], (MESSAGE,)),
        (Reading((MESSAGE, TASK), (EVENT,)), "C'est prêt. Relis, puis confirme.", (MESSAGE,)),
        # Les deux peuvent revenir.
        (Reading((MESSAGE, None)), "C'est retiré.", (MESSAGE, TASK)),
    ],
)
def test_a_card_removed_by_a_click_while_the_ai_thinks(
    make_bench: MakeBench, answer: Answer, said: str, dropped: tuple[Action, ...]
) -> None:
    """La réponse ne parle pas d'elle, et elle peut toujours revenir."""
    bench, heard = make_bench(answer), list[str]()
    opened = bench.confirm(MESSAGE)
    bench.actions.add(TASK)
    bench.actions.replied.connect(heard.append)
    bench.ai.hold()
    bench.actions.ask("demande")
    bench.actions.drop(opened)
    bench.ai.may_answer.set()
    let_ai_finish()
    assert heard == [said] and bench.gone == dropped


# ─── Corriger une réservation déjà ouverte ────────────────────────────────────


def test_a_request_moves_an_opened_booking(make_bench: MakeBench) -> None:
    """« Plutôt à 21 h » : la page ouverte sert encore, et l'agenda reçoit la bonne heure."""
    later = replace(TABLE, time=time(21))
    bench, heard = make_bench(Reading((later,))), list[str]()
    step_id = bench.confirm(TABLE)
    bench.actions.replied.connect(heard.append)
    bench.ask("plutôt à 21 h")
    # Ni un message déjà ouvert, ni une fiche terminée : seule une réservation peut encore bouger.
    assert bench.ai.asked[0][1] == (TABLE,)
    step = bench.step(step_id)
    assert (step.action, step.status, step.is_corrected) == (later, StepStatus.OPENED, True)
    assert heard == ["C'est corrigé."]
    bench.actions.finish(step_id)
    assert [event.starts for event in bench.diary.events] == [datetime(2027, 1, 1, 21)]
    assert not bench.step(step_id).is_corrected


@pytest.mark.parametrize(
    ("opened", "corrected", "status"),
    [
        (TABLE, replace(TABLE, day=date(2027, 1, 2), time=time(21)), StepStatus.OPENED),
        # Choisis sur la page, ou dits au téléphone.
        (replace(CINEMA, what="", place="", time=None), CINEMA, StepStatus.OPENED),
        (TABLE, replace(TABLE, what="en terrasse"), StepStatus.OPENED),
        (CINEMA, replace(CINEMA, time=time(21)), StepStatus.OPENED),
        # La page ouverte, ou la demande partie, parle d'autre chose.
        (TABLE, replace(TABLE, place="Chez Lina"), StepStatus.DRAFT),
        (CINEMA, replace(CINEMA, what="Alien"), StepStatus.DRAFT),
        (TABLE, replace(TABLE, people=4), StepStatus.DRAFT),
        (TABLE, replace(TABLE, city="Lyon"), StepStatus.DRAFT),
        (TABLE, replace(TABLE, way=Way.PHONE, phone="+33476000000"), StepStatus.DRAFT),
        # Elle montre les séances de l'autre jour. Au téléphone, il n'y a pas de page.
        (CINEMA, replace(CINEMA, day=date(2027, 1, 2)), StepStatus.DRAFT),
        (FILM_BY_PHONE, replace(FILM_BY_PHONE, day=date(2027, 1, 2)), StepStatus.OPENED),
        (COURT, replace(COURT, what="court de tennis · 1 h"), StepStatus.OPENED),
        (COURT, replace(COURT, what="terrain de squash · 2 h"), StepStatus.DRAFT),
        # Envoyé tel quel, l'e-mail dirait 20 h, et l'agenda 21 h.
        (BY_MAIL, replace(BY_MAIL, time=time(21)), StepStatus.DRAFT),
        (BY_MAIL, replace(BY_MAIL, what="allergie aux noix"), StepStatus.DRAFT),
        # Illisible dans la réponse de l'IA : à redemander, au lieu d'être noté sans.
        (TABLE, replace(TABLE, time=None), StepStatus.DRAFT),
        (TABLE, replace(TABLE, day=None), StepStatus.DRAFT),
    ],
)
def test_an_opened_booking_is_confirmed_again_if_its_page_no_longer_fits(
    make_bench: MakeBench, opened: Booking, corrected: Booking, status: StepStatus
) -> None:
    """Rien ne s'ouvre tout seul, et l'ancienne était peut-être déjà réservée."""
    bench, heard = make_bench(Reading((corrected,))), list[str]()
    step_id, before = bench.confirm(opened), list(bench.desktop.opened)
    bench.actions.replied.connect(heard.append)
    bench.ask()
    is_another = status is StepStatus.DRAFT
    (step,) = bench.actions.steps
    assert (step.action, step.status, step.is_corrected) == (corrected, status, not is_another)
    assert bench.desktop.opened == before
    assert bench.gone == ((opened,) if is_another else ())
    assert (TELL_THE_PLACE in heard[0]) is is_another and "retiré" not in heard[0]
    bench.actions.take_back()
    assert bench.step(step_id).status is StepStatus.OPENED


def test_only_what_is_not_over_leaves_with_a_request(make_bench: MakeBench) -> None:
    """Une fiche ouverte bouge encore. Copié, noté ou réservé, c'est fini."""
    bench = make_bench((TASK,))
    for action in (MESSAGE, COPY, CINEMA):
        bench.confirm(action)
    bench.actions.finish(bench.confirm(TABLE))
    bench.actions.add(EVENT)
    bench.ask()
    assert bench.ai.asked[0][1] == (MESSAGE, CINEMA, EVENT)


def test_an_opened_message_follows_the_new_hour(make_bench: MakeBench) -> None:
    """« Il n'y a plus que 21 h » : WhatsApp montre 20 h, et c'est peut-être déjà parti."""
    later, told = replace(TABLE, time=time(21)), replace(MESSAGE, text="Plutôt à 21 h ?")
    bench, heard = make_bench(Reading((later, told))), list[str]()
    table, message = bench.confirm(TABLE), bench.confirm(MESSAGE)
    bench.actions.replied.connect(heard.append)
    bench.ask("il n'y a plus que 21 h")
    assert bench.shown == (later, told) and bench.gone == (MESSAGE,)
    assert bench.step(table).status is StepStatus.OPENED
    # À confirmer comme un autre : rien ne s'ouvre tout seul.
    assert bench.actions.steps[-1].status is StepStatus.DRAFT and len(bench.desktop.opened) == 2
    assert heard == ["C'est prêt. Relis, puis confirme."]
    bench.actions.take_back()
    assert bench.step(message).status is StepStatus.OPENED


@pytest.mark.parametrize(
    "copied",
    [
        replace(MESSAGE, recipient="thomas"),
        replace(MESSAGE, text="On se voit à 20h ?"),
        replace(MESSAGE, text="on se voit a 20 h  ?"),
    ],
)
def test_an_opened_message_copied_loosely_is_not_sent_twice(
    make_bench: MakeBench, copied: Message
) -> None:
    """L'IA rend toutes les fiches, et oublie une majuscule, un accent ou une espace."""
    bench = make_bench(Reading((copied,), (EVENT,)), Reading((copied,)))
    message = bench.confirm(MESSAGE)
    before = bench.step(message)
    bench.ask("et note le dentiste vendredi à 9 h")
    assert bench.actions.steps[0] == before and bench.shown == (MESSAGE, EVENT)
    assert bench.gone == () and not bench.actions.is_not_understood
    bench.actions.drop(bench.actions.steps[-1].id)
    bench.ask("merci")
    assert bench.shown == (MESSAGE,) and bench.actions.is_not_understood


def test_an_opened_message_asks_its_way_again(make_bench: MakeBench) -> None:
    """« Envoie-le plutôt par SMS » : Iris n'en envoie pas, et la voie revient vide."""
    bench, heard = make_bench(Reading((replace(MESSAGE, way=None),))), list[str]()
    message = bench.confirm(MESSAGE)
    bench.actions.replied.connect(heard.append)
    bench.ask("envoie-le plutôt par SMS")
    assert bench.shown == (replace(MESSAGE, way=None),) and bench.gone == (MESSAGE,)
    assert len(heard) == 1 and "le moyen d'envoi" in heard[0]
    bench.actions.take_back()
    assert bench.step(message).status is StepStatus.OPENED


def test_an_opened_booking_copied_loosely_keeps_its_page(make_bench: MakeBench) -> None:
    """« Plutôt à 21 h » : le nom du restaurant reste comme la personne l'a écrit."""
    later = replace(TABLE, time=time(21))
    bench = make_bench(Reading((replace(later, place="chez ada", city="GRENOBLE"),)))
    table = bench.confirm(TABLE)
    bench.ask("plutôt à 21 h")
    assert bench.shown == (later,) and bench.step(table).status is StepStatus.OPENED


def test_cancelling_an_opened_booking_does_not_cancel_it_there(make_bench: MakeBench) -> None:
    """Iris ne sait pas si c'était réservé : il le dit, et la fiche peut revenir telle quelle."""
    bench, heard = make_bench(Reading((None,), (COPY,))), list[str]()
    step_id = bench.confirm(TABLE)
    bench.actions.replied.connect(heard.append)
    bench.ask("laisse tomber le resto, et préviens Thomas")
    assert heard == [f"{TELL_THE_PLACE} C'est prêt. Relis, puis confirme."]
    bench.actions.take_back()
    assert bench.shown == (TABLE, COPY) and bench.step(step_id).status is StepStatus.OPENED


@pytest.mark.parametrize("answer", [replace(TABLE, time=time(21)), None])
@pytest.mark.parametrize(
    "meanwhile",
    [
        lambda actions, step_id: actions.change(step_id, replace(TABLE, time=time(22))),
        lambda actions, step_id: actions.finish(step_id),
        lambda actions, step_id: actions.drop(step_id),
    ],
    ids=["changed", "finished", "dropped"],
)
def test_an_answer_comes_after_what_the_person_did_meanwhile(
    make_bench: MakeBench,
    meanwhile: Callable[[engine.AutonomousActions, int], None],
    answer: Booking | None,
) -> None:
    """Elle parle d'une fiche qui n'est plus la même. Ce n'est pas « rien compris » non plus."""
    bench, heard = make_bench(Reading((answer,))), list[str]()
    step_id = bench.confirm(TABLE)
    bench.ai.hold()
    bench.actions.ask("demande")
    meanwhile(bench.actions, step_id)
    before, dropped = bench.actions.steps, bench.actions.dropped
    bench.actions.replied.connect(heard.append)
    bench.ai.may_answer.set()
    let_ai_finish()
    assert (bench.actions.steps, bench.actions.dropped) == (before, dropped)
    assert not bench.actions.is_not_understood and heard == []


def test_a_corrected_card_says_so_until_the_person_acts(make_bench: MakeBench) -> None:
    """Relue avant la correction, elle serait confirmée sans que la nouvelle heure soit vue."""
    later, latest = (replace(TABLE, time=time(hour)) for hour in (21, 22))
    bench = make_bench(
        Reading((later, TASK), (EVENT,)), Reading((later, TASK, EVENT), (COPY,)), Reading((latest,))
    )
    step_id = bench.actions.add(TABLE)
    bench.actions.add(TASK)
    bench.ask()
    assert [step.is_corrected for step in bench.actions.steps] == [True, False, False]
    # La demande suivante n'en parle pas.
    bench.ask()
    assert not any(step.is_corrected for step in bench.actions.steps)
    for step in bench.actions.steps[1:]:
        bench.actions.drop(step.id)
    bench.ask()
    assert bench.step(step_id).is_corrected
    bench.actions.confirm(step_id, latest)
    assert not bench.step(step_id).is_corrected


@pytest.mark.parametrize("is_opened", [False, True])
def test_a_card_corrected_by_hand_too_no_longer_says_so(
    make_bench: MakeBench, is_opened: bool
) -> None:
    """La personne l'a sous les yeux."""
    later = replace(TABLE, time=time(21))
    bench = make_bench(Reading((later,)))
    step_id = bench.confirm(TABLE) if is_opened else bench.actions.add(TABLE)
    bench.ask()
    bench.actions.change(step_id, replace(later, time=time(21, 30)))
    assert not bench.step(step_id).is_corrected


def test_the_request_goes_away_with_its_cards(make_bench: MakeBench) -> None:
    """« Ta demande : … » au-dessus d'une fiche ajoutée à la main ne parlerait pas d'elle."""
    bench = make_bench((COPY,), (COPY,))
    bench.actions.add(TASK)
    bench.ask()
    bench.actions.drop(bench.actions.steps[-1].id)
    # Elle peut encore revenir.
    assert bench.actions.request == "demande"
    bench.actions.add(EVENT)
    assert bench.actions.request == ""
    bench.ask()
    bench.actions.drop(bench.actions.steps[0].id)
    assert bench.actions.request == "demande"


def test_a_request_that_only_takes_a_card_away_is_shown_too(make_bench: MakeBench) -> None:
    """Elle explique « Retiré », tant que la fiche peut revenir."""
    bench = make_bench(Reading((None,)))
    bench.actions.add(TABLE)
    bench.ask("laisse tomber la table")
    assert bench.gone == (TABLE,)
    assert bench.actions.request == "laisse tomber la table"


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
        # Une fiche plus ancienne attend toujours : « C'est prêt » serait faux.
        ((TASK, COPY), ["Cinéma : Dune. Il me manque le nombre de personnes."]),
        (Reading((replace(CINEMA, time=time(19)),)), ["C'est prêt. Relis, puis confirme."]),
        # Rien à lire ni à confirmer : la fiche a disparu, et cela s'entend.
        (Reading((None,)), ["C'est retiré."]),
        # « Oui, confirme » : seul un clic le fait.
        ((), [NOTHING_TO_CHANGE]),
        (AiError(AiProblem.OFFLINE), [PROBLEM_MESSAGES[AiProblem.OFFLINE]]),
    ],
)
def test_what_iris_says_aloud(make_bench: MakeBench, answer: Answer, said: list[str]) -> None:
    """Une réponse par demande, même quand l'IA n'a rien pu en faire."""
    bench, heard = make_bench(answer), list[str]()
    bench.actions.add(replace(CINEMA, people=None))
    bench.actions.replied.connect(heard.append)
    bench.ask()
    assert heard == said


def test_iris_says_what_it_can_do_when_nothing_waits(make_bench: MakeBench) -> None:
    """Une fiche terminée ne se confirme plus, et ne se change plus ici."""
    bench, heard = make_bench((), ()), list[str]()
    bench.actions.replied.connect(heard.append)
    bench.ask("t'es qui, toi ?")
    assert heard == [NOT_UNDERSTOOD]
    bench.confirm(TASK)
    heard.clear()
    bench.ask("annule la tâche")
    assert heard == [f"{NOT_UNDERSTOOD} {ALREADY_NOTED}"]


def test_iris_speaks_in_the_language_of_the_window(make_bench: MakeBench) -> None:
    """Chaque phrase passe par la traduction."""
    in_part = Reading((), (EVENT,), is_partial=True)
    bench, heard = make_bench((), AiError(AiProblem.OFFLINE), in_part), list[str]()
    translator.set_language("en")
    bench.actions.replied.connect(heard.append)
    for _ in range(3):
        bench.ask()
    french = (NOT_UNDERSTOOD, PROBLEM_MESSAGES[AiProblem.OFFLINE], PARTLY_READ)
    assert heard == [translator.translate(text) for text in french]
    assert not set(heard) & set(french)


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


def test_nothing_is_ready_when_a_part_was_not_noted(make_bench: MakeBench) -> None:
    """Iris vient de dire qu'il manque peut-être une fiche."""
    bench, heard = make_bench(Reading((), (COPY,), True)), list[str]()
    bench.ask("copie le message, et réserve deux places")
    bench.actions.replied.connect(heard.append)
    (step,) = bench.actions.steps
    assert bench.actions.confirm(step.id, COPY) and heard == []
    # Elle a rempli elle-même ce qui manquait.
    bench.confirm(TASK)
    assert heard == ["Tout est prêt"]


@pytest.mark.parametrize("last", [(), AiError(AiProblem.OFFLINE), None])
@pytest.mark.parametrize("first", [(TABLE,), Reading((), (TABLE,), is_partial=True)])
def test_nothing_is_ready_when_the_last_request_gave_nothing(
    make_bench: MakeBench, first: Answer, last: Answer | None
) -> None:
    """« Et préviens Thomas » a échoué : la table réservée, Thomas ne sait toujours rien."""
    bench, heard = make_bench(first, last if last is not None else (), (TASK,)), list[str]()
    bench.ask("une table")
    bench.actions.ask("et préviens Thomas")
    if last is None:
        bench.actions.stop_asking()
    let_ai_finish()
    bench.actions.replied.connect(heard.append)
    (table,) = bench.actions.steps
    assert bench.actions.confirm(table.id, TABLE)
    bench.actions.finish(table.id)
    assert heard == [] and not bench.actions.is_all_noted
    bench.ask("note le devoir")
    assert bench.actions.is_all_noted
    heard.clear()
    bench.actions.confirm(bench.actions.steps[-1].id, TASK)
    assert heard == ["Tout est prêt"]


def test_nothing_is_ready_while_a_request_is_on_its_way(make_bench: MakeBench) -> None:
    """L'agenda répond pendant ce temps : d'autres fiches arrivent."""
    bench, heard = make_bench((COPY,)), list[str]()
    bench.diary.saves = None
    bench.confirm(EVENT)
    bench.actions.replied.connect(heard.append)
    bench.ai.hold()
    bench.actions.ask("et préviens Thomas")
    bench.diary.waiting[0](Saved.EVERYWHERE)
    bench.ai.may_answer.set()
    let_ai_finish()
    assert heard == ["C'est prêt. Relis, puis confirme."]


def test_a_paused_module_says_nothing(make_bench: MakeBench) -> None:
    """L'agenda répond après la mise en pause : la fiche se termine, sans un mot."""
    bench, heard = make_bench(), list[str]()
    bench.diary.saves = None
    step_id = bench.confirm(EVENT)
    bench.actions.replied.connect(heard.append)
    bench.actions.set_enabled(False)
    bench.diary.waiting[0](Saved.EVERYWHERE)
    assert bench.step(step_id).status is StepStatus.DONE and heard == []


def test_only_the_last_finished_cards_stay(make_bench: MakeBench) -> None:
    """Après une journée d'actions, la page reste légère. L'historique, lui, les a toutes."""
    bench, heard = make_bench(), list[str]()
    bench.actions.replied.connect(heard.append)
    oldest, draft = bench.confirm(TABLE), bench.actions.add(CINEMA)
    done = [bench.confirm(replace(TASK, title=f"Tâche {n}")) for n in range(12)]
    kept = [step.id for step in bench.actions.steps]
    assert kept == [oldest, draft, *done[-engine.MAX_DONE :]]
    # La plus ancienne se termine en dernier : la personne vient de cliquer dessus.
    bench.actions.finish(oldest)
    kept = [step.id for step in bench.actions.steps]
    assert kept == [oldest, draft, *done[1 - engine.MAX_DONE :]]
    assert len(bench.actions.history) == 13
    # Il reste le cinéma.
    assert heard == []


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
        # « Appelle Thomas » : c'est son numéro qu'il faut.
        (
            Message("Thomas", way=Way.PHONE),
            (THOMAS,),
            Message("Thomas", way=Way.PHONE, phone=THOMAS.phone, email=THOMAS.email),
        ),
        # Un numéro sans indicatif ne marche pas dans WhatsApp.
        (
            NEW,
            (Contact("Thomas", "0470123456", "t@example.com"),),
            replace(NEW, phone="0470123456", email="t@example.com", way=Way.EMAIL),
        ),
        (NEW, (Contact("Thomas", "0470123456"),), replace(NEW, phone="0470123456")),
        # Une lettre accentuée s'écrit de deux façons.
        (
            replace(NEW, recipient="He\u0301le\u0300ne"),
            (Contact("Hélène", email="h@example.com"),),
            replace(NEW, recipient="He\u0301le\u0300ne", email="h@example.com", way=Way.EMAIL),
        ),
        # Ce ne sont pas des accents oubliés, mais d'autres prénoms.
        *(
            (replace(NEW, recipient=name), (Contact(other, "+33600000000"),), None)
            for name, other in (("たいき", "だいき"), ("Hà", "Hạ"), ("Алексеи", "Алексей"))
        ),
        # Deux Thomas : ne pas choisir, même si l'un n'a pas de nom de famille.
        (NEW, (THOMAS, Contact("Thomas Petit", "+33600000000")), NEW),
        (NEW, (THOMAS, Contact("thomas", "+33600000000")), NEW),
        # Le nom complet lève le doute.
        (
            replace(NEW, recipient="Thomas Petit"),
            (THOMAS, Contact("Thomas Petit", "+33600000000")),
            replace(NEW, recipient="Thomas Petit", phone="+33600000000", way=Way.WHATSAPP),
        ),
        # « Thomas », dans le carnet, peut en être un autre.
        (
            replace(NEW, recipient="Thomas Petit"),
            (Contact("Thomas", "+33600000000"),),
            replace(NEW, recipient="Thomas Petit"),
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
    make_bench: MakeBench, message: Message, contacts: tuple[Contact, ...], filled: Message | None
) -> None:
    """Dans le doute, aucun contact n'est choisi : le message irait à quelqu'un d'autre."""
    bench = make_bench((message,), contacts=contacts)
    bench.ask()
    assert bench.shown == (filled or message,)
    # L'IA n'a rien su des contacts.
    assert bench.ai.asked == [("demande", (), NOW)]


def test_a_message_sent_to_someone_else_changes_number(make_bench: MakeBench) -> None:
    """« Plutôt à Léa » : l'interprète retire le numéro de Thomas, le carnet donne celui de Léa."""
    lea = Contact("Léa", "+33600000000")
    bench = make_bench(Reading((replace(NEW, recipient="Léa"),)), contacts=(THOMAS, lea))
    bench.actions.add(MESSAGE)
    bench.ask("plutôt à Léa")
    to_lea = replace(NEW, recipient="Léa", phone=lea.phone, way=Way.WHATSAPP)
    assert bench.shown == (to_lea,)
    # C'était « préviens aussi Léa », mal compris : le message de Thomas n'est pas perdu.
    bench.actions.take_back()
    assert bench.shown == (MESSAGE, to_lea)


@pytest.mark.parametrize(
    ("before", "after"),
    [("", "Léa"), ("Thomas", "thomas"), ("Thomas", "Thomas Durand"), ("Hélène D.", "helene")],
)
def test_the_same_person_named_better_keeps_the_card(
    make_bench: MakeBench, before: str, after: str
) -> None:
    bench = make_bench(Reading((replace(NEW, recipient=after),)))
    step_id = bench.actions.add(replace(NEW, recipient=before))
    bench.ask()
    assert bench.shown == (replace(NEW, recipient=after),) and bench.gone == ()
    assert bench.step(step_id).is_corrected


@pytest.mark.parametrize(
    ("before", "after"),
    [
        *(("Paul", "Pauline"), ("Jean", "Jeanne"), ("Emmanuel", "Emma"), ("Jean", "Jean-Paul")),
        *(("Marie", "Anne-Marie"), ("Thomas", "la mère de Thomas"), ("Hà", "Hạ")),
    ],
)
def test_someone_else_with_a_name_alike_gets_another_card(
    make_bench: MakeBench, before: str, after: str
) -> None:
    """« Préviens aussi Pauline », mal compris : le message déjà écrit à Paul serait perdu."""
    first, second = replace(NEW, recipient=before), replace(NEW, recipient=after, text="Coucou")
    bench = make_bench(Reading((second,)))
    bench.actions.add(first)
    bench.ask()
    assert bench.shown == (second,) and bench.gone == (first,)


@pytest.mark.parametrize("left", ["", "+33 6 12 34 5A 78"], ids=["erased", "misspelled"])
@pytest.mark.parametrize(("name", "copied"), [("Thomas", "thomas"), ("Chloé", "Chloe")])
def test_a_request_leaves_the_number_as_the_person_left_it(
    make_bench: MakeBench, left: str, name: str, copied: str
) -> None:
    """Effacé exprès, il ne revient pas du carnet : c'est peut-être un autre Thomas."""
    draft = replace(MESSAGE, recipient=name, phone=left)
    # L'IA recopie parfois un nom sans sa majuscule : ce n'est pas quelqu'un d'autre.
    later = replace(draft, recipient=copied, text="On se voit à 21 h ?")
    bench = make_bench(Reading((later,)), contacts=(Contact(name, "+33612345678"),))
    bench.actions.add(draft)
    bench.ask("plutôt à 21 h")
    assert bench.shown == (later,)


def test_the_notebook_never_replaces_the_number_the_person_gave(make_bench: MakeBench) -> None:
    """L'IA l'a oublié, ou mal recopié : mieux vaut aucun numéro que celui du carnet."""
    lea = replace(NEW, recipient="Léa")
    bench = make_bench(
        Reading((lea,), (NEW,), is_partial=True, is_address_lost=True),
        contacts=(THOMAS, Contact("Léa", "+33600000000")),
    )
    bench.actions.add(MESSAGE)
    bench.ask("plutôt à Léa au 06 99 88 77 66, et écris aussi à Thomas")
    assert bench.shown == (lea, NEW)


def test_a_card_filled_by_hand_keeps_its_recipient(make_bench: MakeBench) -> None:
    """Seule l'IA laisse un nom sans numéro : la personne, elle, a pu le vouloir."""
    bench = make_bench(contacts=(THOMAS,))
    bench.actions.add(NEW)
    assert bench.shown == (NEW,)


def test_the_number_of_a_message_gets_its_country(make_bench: MakeBench) -> None:
    """Celui que l'IA a relevé dans la demande : WhatsApp ne lit que la forme internationale."""
    given = replace(MESSAGE, phone="0612345678")
    bench = make_bench(Reading((given,), (given,)))
    bench.actions.add(replace(MESSAGE, phone=""))
    bench.ask()
    assert bench.shown == (MESSAGE, MESSAGE)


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
        (
            CINEMA,
            "https://www.google.com/search?q=Dune Pathé séances vendredi 1er janvier",
            "opened",
        ),
        (replace(TABLE, way=Way.PHONE, phone="+33476000000"), None, "opened"),
        (MESSAGE, "https://wa.me/33612345678?text=On se voit à 20 h ?", "opened"),
        (
            replace(MESSAGE, way=Way.EMAIL, email="t@example.com", subject="Ce soir"),
            "mailto:t@example.com?subject=Ce soir&body=On se voit à 20 h ?",
            "opened",
        ),
        (Message("Thomas", way=Way.PHONE, phone="+33612345678"), "tel:+33612345678", "opened"),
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


def test_a_booking_by_phone_is_called_on_another_click(make_bench: MakeBench) -> None:
    """Le premier clic montre quoi dire. Appeler tout de suite prendrait la personne de court."""
    bench = make_bench()
    step_id = bench.confirm(replace(TABLE, way=Way.PHONE, phone="04 76 00 00 00"))
    assert bench.desktop.opened == []
    bench.actions.open_again(step_id)
    assert bench.desktop.opened == ["tel:0476000000"]
    assert bench.step(step_id).status is StepStatus.OPENED
    # Deux numéros : Iris n'en choisit pas un.
    two = bench.confirm(replace(TABLE, way=Way.PHONE, phone="04 76 00 00 00 / 06 12 34 56 78"))
    bench.actions.open_again(two)
    assert len(bench.desktop.opened) == 1


def test_a_call_without_any_app_can_still_be_dialed(make_bench: MakeBench) -> None:
    bench = make_bench()
    bench.desktop.can_open = False
    step_id = bench.confirm(Message("Thomas", way=Way.PHONE, phone="+33612345678"))
    step = bench.step(step_id)
    assert (step.status, step.problem) == (StepStatus.DRAFT, StepProblem.NOT_OPENED)


def test_a_finished_call_is_remembered_without_its_number(make_bench: MakeBench) -> None:
    bench = make_bench()
    bench.actions.finish(bench.confirm(Message("Thomas", way=Way.PHONE, phone="+33612345678")))
    (past,) = bench.actions.history
    assert past.title == "Appel à Thomas" and past.starts is None


def test_what_iris_added_to_a_title_is_said_with_commas_elsewhere(make_bench: MakeBench) -> None:
    """« · » se lit dans la fiche. L'agenda, la liste et la recherche ont des mots."""
    bench = make_bench()
    bench.confirm(NewTask("Maths · salle B12 · 14:00", TaskKind.EXAM, FRIDAY))
    assert bench.diary.tasks == [("Maths, salle B12, 14:00", TaskKind.EXAM, FRIDAY)]
    bench.confirm(NewEvent("Appeler Ada · +33612345678", "Zénith · Lyon", FRIDAY, time(9)))
    (event,) = bench.diary.events
    assert (event.title, event.place) == ("Appeler Ada, +33612345678", "Zénith, Lyon")
    court = replace(COURT, way=Way.ONLINE, phone="")
    bench.actions.finish(bench.confirm(court))
    assert unquote(bench.desktop.opened[0]).endswith("q=court de tennis Pathé")
    assert bench.diary.events[-1].title == "court de tennis, 2 h"
    titles = [past.title for past in bench.actions.history]
    assert not any("·" in title for title in titles)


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


@pytest.mark.parametrize("action", [TABLE, MESSAGE, replace(MESSAGE, text="é" * 1_000)])
def test_nothing_opens(make_bench: MakeBench, action: Action) -> None:
    """La fiche redevient à confirmer, et le second essai efface le problème.

    Le presse-papiers ne change pas : rien n'attend d'y être collé.
    """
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
    """Avec son lieu et sa durée. Sans heure, il prend la journée, là-bas comme ici."""
    bench = make_bench()
    step_id = bench.confirm(EVENT)
    bench.confirm(NewEvent("Fête", day=FRIDAY))
    starts, midnight = datetime(2027, 1, 1, 9), datetime(2027, 1, 1)
    assert bench.diary.events == [
        Event("Dentiste", "Rue Hoche", starts, starts + timedelta(minutes=45), False),
        Event("Fête", "", midnight, midnight + timedelta(days=1), True),
    ]
    assert bench.actions.history == (
        PastAction(NOW, "Fête", midnight, is_all_day=True),
        PastAction(NOW, "Dentiste", starts),
    )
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
    """Elle ne revient pas, et rien n'échoue. Remise, elle attendrait une réponse déjà passée."""
    bench = make_bench()
    bench.diary.saves = None
    bench.actions.drop(bench.confirm(EVENT))
    assert bench.gone == ()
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


def test_a_booking_is_noted_once_even_if_the_diary_is_slow(make_bench: MakeBench) -> None:
    """Le second clic arrive avant la réponse du compte en ligne."""
    bench = make_bench()
    bench.diary.saves = None
    step_id = bench.confirm(TABLE)
    for _ in range(2):
        bench.actions.finish(step_id)
        assert bench.step(step_id).status is StepStatus.WORKING
    assert len(bench.diary.events) == 1
    bench.diary.waiting[0](Saved.EVERYWHERE)
    assert bench.step(step_id).status is StepStatus.DONE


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
    # Copiés d'une page, un nom et une adresse gardent parfois un signe que personne ne voit.
    bench.actions.keep_contact(
        Contact(" Thomas\u200b \n Durand ", "06 12 34 56 78", " t@example.com\u200b ")
    )
    bench.actions.keep_contact(Contact(" \u200b ", "0612345678"))
    assert bench.actions.contacts == (Contact("Thomas Durand", "+33612345678", "t@example.com"),)
    # Une adresse coupée serait celle de quelqu'un d'autre.
    long_email = f"{'a' * MAX_SHORT_CHARS}@example.com"
    bench.actions.keep_contact(Contact("Zoé", email=long_email))
    assert bench.actions.contacts[-1].email == long_email
    bench.actions.forget_contact("Zoé")
    assert bench.actions.keep_contact(Contact("Tom", "0612345678"), "Thomas Durand")
    assert bench.actions.contacts == (Contact("Tom", "+33612345678"),)
    assert bench.actions.forget_contact("Tom")
    assert bench.actions.contacts == ()
    bench.actions.set_booking_name("a" * 1_000)
    assert len(bench.actions.booking_name) == MAX_SHORT_CHARS


@pytest.mark.parametrize(
    ("name", "found"),
    [
        # Le prénom seul en désigne plusieurs, à un accent ou une majuscule près.
        ("zoe", ["Zoé", "Zoé", "Zoé Petit"]),
        ("Zoé Petit", ["Zoé Petit"]),
        ("Zo", []),
        ("Petit", []),
        ("", []),
        (" ", []),
    ],
)
def test_who_a_name_can_be(make_bench: MakeBench, name: str, found: list[str]) -> None:
    """Deux Zoé d'un compte restent deux : l'écran les propose, le module n'en choisit pas."""
    one, two = (Contact("Zoé", f"+3360000000{n}", source="google") for n in (1, 2))
    contacts = (one, two, Contact("Zoé Petit", "+33600000003"), THOMAS)
    bench = make_bench((replace(NEW, recipient="Zoé"),), contacts=contacts)
    assert [contact.name for contact in bench.actions.contacts_named(name)] == found
    bench.ask()
    assert bench.shown == (replace(NEW, recipient="Zoé"),)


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
