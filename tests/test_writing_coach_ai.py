"""Tests de l'IA de Writing Coach : lecture de sa réponse, accord, et ce qui part ou non."""

from __future__ import annotations

import logging
import threading
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

from modules.writing_coach import ai_review, writing_coach
from modules.writing_coach.ai_review import AiReview, AiStatus, parse_ai_answer
from modules.writing_coach.faults import Fault, Severity, corrected
from modules.writing_coach.watcher import Review
from modules.writing_coach.writing_coach import WritingCoach
from shared.ask_ai import AiError, AiProblem
from shared.iris_memory.entities.consent import ConsentFeature
from shared.mail_advice import MailAdvice
from tests._holdings import FakeVault
from tests._writing_coach_scene import (
    CLEAN,
    FAULT,
    REVIEW,
    TEXT,
    FakeSession,
    MakeCoach,
    SpyWatcher,
    button,
    buttons,
    click_badge,
    never_ask,
    nothing_was_sent,  # noqa: F401
    run_commands,
    show,
    texts,
    wait_for,
)

_REWRITE = Fault(0, TEXT, "Je vous envoie ce document.", "", "")
_MISSED = Fault(14, "ça", "cela", "Registre.", "IA:ça")
_LONG_TEXT = "Merci beaucoup pour votre réponse, je reviens vers vous demain."
_LONG_CLEAN = Review(_LONG_TEXT, (0, len(_LONG_TEXT)), (), (), REVIEW.area)


def _mistake(
    line: object, wrong: object, right: object, rule: object = "", severity: object = "serious"
) -> dict[str, object]:
    return {"line": line, "wrong": wrong, "right": right, "rule": rule, "severity": severity}


def _faults(text: str, *mistakes: object) -> list[tuple[str, str]]:
    found = parse_ai_answer(text, {"mistakes": list(mistakes), "lines": []}).faults
    for fault in found:
        assert text[fault.start : fault.end] == fault.wrong
    return [(fault.wrong, fault.fix) for fault in found]


def _rewritten(text: str, *lines: object) -> str:
    return corrected(text, parse_ai_answer(text, {"mistakes": [], "lines": list(lines)}).rewrites)


# ─── Réponse de l'IA ──────────────────────────────────────────────────────────


def test_a_mistake_is_found_on_its_own_line() -> None:
    text = "Bonjour,\n\nles rapport sont prêt"
    found = parse_ai_answer(
        text, {"mistakes": [_mistake(3, "les rapport", "les rapports", "Pluriel.")], "lines": []}
    ).faults
    assert found == (Fault(10, "les rapport", "les rapports", "Pluriel.", "IA:les rapport"),)


@pytest.mark.parametrize(
    "mistake",
    [
        _mistake(1, "absent", "présent"),
        _mistake(9, "vous", "tu"),
        _mistake("1", "vous", "tu"),
        _mistake(1, None, "tu"),
        _mistake(1, "vous", ""),
        _mistake(1, "vous", "Vous"),
        # À deux endroits : lequel corriger ?
        _mistake(1, "je", "j'ai"),
        # Un bout de mot (« envoi » dans « envoie »).
        _mistake(1, "envoi", "envois"),
        _mistake(1, "vous", "vous " * 100),
        "vous",
        None,
    ],
)
def test_a_mistake_that_does_not_fit_the_text_is_dropped(mistake: object) -> None:
    assert _faults("je vous envoie ce que je sais", mistake) == []


@pytest.mark.parametrize(
    ("answered", "expected"),
    [
        ("serious", Severity.SERIOUS),
        ("medium", Severity.MEDIUM),
        ("light", Severity.LIGHT),
        ("terrible", Severity.MEDIUM),
        (None, Severity.MEDIUM),
    ],
)
def test_the_ai_says_how_serious_a_mistake_is(answered: object, expected: Severity) -> None:
    answer = {"mistakes": [_mistake(1, "envoi", "envoie", severity=answered)]}
    assert [fault.severity for fault in parse_ai_answer(TEXT, answer).faults] == [expected]


@pytest.mark.parametrize(
    ("text", "wrong", "right"),
    [
        ("j'ai pas eu le temps", "j'ai pas", "je n'ai pas"),
        ("je sais pas du tout", "je sais pas", "je ne sais pas"),
        ("dis-moi si t'es là", "t'es", "tu es"),
    ],
)
def test_spoken_language_is_not_a_mistake(text: str, wrong: str, right: str) -> None:
    """L'IA le signale parfois, malgré ses consignes."""
    assert _faults(text, _mistake(1, wrong, right)) == []


def test_tu_and_vous_are_not_mistakes() -> None:
    """« Tu → Vous » seul donnait « Vous trouveras »."""
    text = "Tu trouveras ton cv"
    assert _faults(text, _mistake(1, "Tu", "Vous"), _mistake(1, "ton", "votre")) == []
    both = _mistake(1, "tu m'a", "tu m'as")
    assert _faults("tu m'a dit", both) == [("tu m'a", "tu m'as")]


def test_two_mistakes_on_the_same_words_keep_the_first() -> None:
    first, second = _mistake(1, "les rapport", "les rapports"), _mistake(1, "rapport", "raport")
    assert _faults("voici les rapport demain", first, second) == [("les rapport", "les rapports")]


def test_typographic_signs_do_not_hide_a_mistake() -> None:
    text = "je pense qu’il\xa0est venus hier"
    assert _faults(text, _mistake(1, "qu'il est venus", "qu'il est venu")) == [
        ("qu’il\xa0est venus", "qu'il est venu")
    ]


@pytest.mark.parametrize(
    "answer",
    [{}, {"mistakes": None, "lines": 3}, {"mistakes": {"line": 1}, "lines": [[], 1, None]}],
)
def test_a_strange_answer_gives_nothing(answer: dict[str, Any]) -> None:
    assert parse_ai_answer("je vous envoi ça", answer) == AiReview()


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("je vous envoi ça vite fait", "Je vous envoie ce document."),
        ("je te dis merci pour hier", "je te dis merci pour hier soir"),
        ("je te dis vraiment merci pour hier", "je te dis merci pour hier"),
        ("merci pour hier", "encore merci pour hier"),
        ("vraiment merci pour hier", "merci pour hier"),
        ("a a a a", "a a a"),
        ("ok", "D'accord"),
        ("Tu viens demain ?", "Viens-tu demain ?"),
    ],
)
def test_a_rewritten_line_replaces_only_that_line(old: str, new: str) -> None:
    text = f"  {old} \nPaul"
    assert _rewritten(text, {"line": 1, "text": new}) == f"  {new} \nPaul"


def test_only_the_words_that_change_are_typed_again() -> None:
    text = "Bonjour Paul, je vous envoi le rapport demain matin."
    line = {"line": 1, "text": "Bonjour Paul, je vous envoie le rapport demain matin."}
    (change,) = parse_ai_answer(text, {"mistakes": [], "lines": [line]}).rewrites
    assert (change.wrong, change.fix) == ("envoi", "envoie")


@pytest.mark.parametrize(
    "line",
    [
        {"line": 1, "text": "je vous écris"},
        {"line": 2, "text": "Une ligne vide ne se remplit pas."},
        {"line": 7, "text": "Cette ligne n'existe pas."},
        {"line": 1, "text": "Bien sûr ! Voici une réponse complète. " * 20},
        {"line": 1, "text": " "},
        {"line": 1},
    ],
)
def test_a_line_that_is_not_a_rewriting_is_dropped(line: dict[str, object]) -> None:
    assert _rewritten("je vous écris\n", line) == "je vous écris\n"


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("Paul Martin", "Paul", "Paul Martin"),
        ("Merci Madame Laurent", "Merci", "Merci Madame Laurent"),
        ("Ok merci", "Merci", "Merci"),
        ("Paul Martin, etudiant", "Paul Martin, étudiant", "Paul Martin, étudiant"),
    ],
)
def test_a_rewriting_never_shortens_a_name(old: str, new: str, expected: str) -> None:
    assert _rewritten(old, {"line": 1, "text": new}) == expected


def test_a_rewriting_never_contains_a_line_break() -> None:
    """« Entrée » enverrait le message dans beaucoup d'applications."""
    line = {"line": 1, "text": "Bonjour,\nje vous\r\nécris"}
    assert _rewritten("je vous écris vite", line) == "Bonjour, je vous écris"


def test_the_request_holds_the_numbered_lines_and_the_language(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[tuple[str, str, int]] = []

    def ask(rules: str, text: str, _schema: object, *, max_tokens: int) -> dict[str, Any]:
        asked.append((rules, text, max_tokens))
        return {}

    monkeypatch.setattr(ai_review, "ask_ai", ask)
    ai_review.improve("Salut,\n\nça va ?", "en")
    ai_review.improve("mot " * 700, "xx")
    assert asked[0][1] == "1 Salut,\n3 ça va ?"
    assert "en anglais" in asked[0][0]
    assert "en français" in asked[1][0]
    assert asked[1][2] > asked[0][2]


def test_a_mail_too_casual_is_rewritten_politely_without_naming_the_recipient(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[str] = []

    def ask(rules: str, text: str, _schema: object, *, max_tokens: int) -> dict[str, Any]:
        del max_tokens
        asked.append(rules + text)
        lines = [{"line": 1, "text": "Bonjour,"}, {"line": 2, "text": "Je vous écris."}]
        return {"mistakes": [], "lines": lines}

    monkeypatch.setattr(ai_review, "ask_ai", ask)
    text = "Salut,\nje t'écris"
    review = ai_review.improve(text, "fr", "Bonjour Madame Laurent")
    assert corrected(text, review.rewrites) == "Bonjour Madame Laurent,\nJe vous écris."
    assert "Laurent" not in asked[0]
    assert "vouvoie toujours" in asked[0]

    ai_review.improve(text, "fr")
    assert "vouvoie toujours" not in asked[1]


@pytest.mark.parametrize(
    ("rewritten", "expected"),
    [
        ("Bonjour, je vous écris.", "Bonjour Madame Laurent, je vous écris."),
        ("Bonjour", "Bonjour Madame Laurent"),
        ("Bonjour Madame,", "Bonjour Madame,"),
        ("Dites bonjour, merci.", "Dites bonjour, merci."),
    ],
)
def test_only_a_bare_greeting_receives_the_name(rewritten: str, expected: str) -> None:
    text = "Salut, je t'écris"
    answer: dict[str, Any] = {"lines": [{"line": 1, "text": rewritten}]}
    rewrites = parse_ai_answer(text, answer, "Bonjour Madame Laurent").rewrites
    assert corrected(text, rewrites) == expected


@pytest.mark.parametrize("hello", ["Bonjour Madame", "Bonjour M. Petit", "Bonjour Monsieur"])
def test_a_greeting_already_polite_is_kept(hello: str) -> None:
    text = f"{hello}, voici les trucs."
    answer: dict[str, Any] = {"lines": [{"line": 1, "text": "Bonjour, voici les éléments."}]}
    rewrites = parse_ai_answer(text, answer, "Bonjour Madame Laurent").rewrites
    assert corrected(text, rewrites) == f"{hello}, voici les éléments."


def test_the_tone_is_not_a_severity_the_ai_can_choose() -> None:
    severities = ai_review._SCHEMA["properties"]["mistakes"]["items"]["properties"]["severity"]
    assert severities["enum"] == ["light", "medium", "serious"]


# ─── Accord et envoi ──────────────────────────────────────────────────────────


class FakeAi:
    """IA qui note ce qu'on lui envoie, et répond quand le test le veut."""

    def __init__(self, answer: AiReview | Exception | None = None) -> None:
        self.answer = answer or AiReview((_MISSED,), (_REWRITE,))
        self.received: list[tuple[str, str]] = []
        self.greetings: list[str] = []
        self.may_answer = threading.Event()
        self.may_answer.set()

    def __call__(self, text: str, language: str, polite_greeting: str) -> AiReview:
        self.received.append((text, language))
        self.greetings.append(polite_greeting)
        assert self.may_answer.wait(5)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def _open(coach: WritingCoach, review: Review = REVIEW) -> None:
    show(coach, review)
    click_badge(coach)


@pytest.mark.parametrize("ai_allowed", [None, False])
def test_without_a_yes_nothing_is_sent_and_the_panel_asks_nothing(
    qt_app: QApplication, make_coach: MakeCoach, ai_allowed: bool | None
) -> None:
    """L'accord se donne dans la présentation ou les réglages, jamais dans le panneau."""
    coach = make_coach(ai_allowed=ai_allowed)
    _open(coach)
    qt_app.processEvents()
    assert set(buttons(coach)) == {"Ignorer", "Appliquer", "Copier"}
    assert coach.panel.window._footer.text().startswith("Relu sur ton ordinateur")


def test_a_yes_given_elsewhere_counts_at_the_next_click(
    qt_app: QApplication, make_coach: MakeCoach
) -> None:
    ai = FakeAi()
    coach = make_coach(ai_allowed=None, improve_text=ai)
    _open(coach)
    click_badge(coach)
    coach._consents.set_consent(ConsentFeature.CLOUD_WRITING, granted=True)
    click_badge(coach)
    wait_for(qt_app, lambda: "Relu aussi par l'IA." in texts(coach))
    assert ai.received == [(TEXT, "fr")]
    assert coach.panel.window._footer.text().startswith("Ton texte est envoyé à l'IA")


def test_typing_never_sends_anything(qt_app: QApplication, make_coach: MakeCoach) -> None:
    coach = make_coach(ai_allowed=True)
    for review in (REVIEW, _LONG_CLEAN, None, REVIEW):
        show(coach, review)
    qt_app.processEvents()


def test_a_text_sent_by_mistake_is_noticed(make_coach: MakeCoach) -> None:
    """Le module attrape l'erreur de l'IA : sans ce compte, aucun test ne la verrait."""
    _open(make_coach(ai_allowed=True))
    with pytest.raises(AssertionError, match="un texte est parti"):
        never_ask.check()


def test_one_text_is_sent_only_once(qt_app: QApplication, make_coach: MakeCoach) -> None:
    ai = FakeAi()
    coach = make_coach(ai_allowed=True, improve_text=ai)
    _open(coach)
    assert "L'IA cherche d'autres fautes…" in texts(coach)
    wait_for(qt_app, lambda: "Relu aussi par l'IA." in texts(coach))
    click_badge(coach)
    click_badge(coach)
    button(coach, "Reformulée").click()
    assert "Je vous envoie ce document." in texts(coach)
    assert ai.received == [(TEXT, "fr")]


def test_only_the_passage_is_sent_and_the_answer_is_put_back_in_place(
    qt_app: QApplication, make_coach: MakeCoach
) -> None:
    """Ni le mail cité, ni le début d'un long document ne partent."""
    ai = FakeAi()
    coach = make_coach(ai_allowed=True, improve_text=ai)
    before, quote = "Un long début.\n", "\nLe mar. 3 mars, Paul a écrit :\nsecret"
    fault = FAULT.shifted(len(before))
    passage = (len(before), len(before) + len(TEXT))
    _open(coach, Review(before + TEXT + quote, passage, (fault,), (), REVIEW.area))
    wait_for(qt_app, lambda: "Relu aussi par l'IA." in texts(coach))
    assert ai.received == [(TEXT, "fr")]
    watcher = SpyWatcher()
    run_commands(coach, watcher)
    assert watcher.added == [(before + TEXT + quote, (_MISSED.shifted(len(before)),))]

    button(coach, "Reformulée").click()
    assert "Je vous envoie ce document." in texts(coach)
    button(coach, "Appliquer").click()
    run_commands(coach, watcher)
    assert watcher.applied == [(before + TEXT + quote, (_REWRITE.shifted(len(before)),))]


def test_an_answer_about_an_older_text_changes_nothing(
    qt_app: QApplication, make_coach: MakeCoach
) -> None:
    ai = FakeAi()
    ai.may_answer.clear()
    coach = make_coach(ai_allowed=True, improve_text=ai)
    _open(coach)
    show(coach, _LONG_CLEAN)
    ai.may_answer.set()
    wait_for(qt_app, lambda: coach._ai.rewrites != ())
    assert "Relu aussi par l'IA." not in texts(coach)
    assert "Reformuler avec l'IA" in buttons(coach)


def _apply_before_the_answer(coach: WritingCoach, watcher: SpyWatcher | None = None) -> None:
    _open(coach)
    button(coach, "Appliquer").click()
    run_commands(coach, watcher or SpyWatcher())
    show(coach, None)


def test_the_ai_reads_what_is_left_when_apply_is_faster_than_its_answer(
    qt_app: QApplication, make_coach: MakeCoach
) -> None:
    """Retour de Gaston : « Appliquer » cliqué trop vite laissait des fautes."""
    ai = FakeAi()
    ai.may_answer.clear()
    coach = make_coach(ai_allowed=True, improve_text=ai)
    _apply_before_the_answer(coach)
    show(coach, CLEAN)
    assert "Texte remplacé dans ton brouillon." in texts(coach)
    assert "L'IA cherche d'autres fautes…" in texts(coach)
    ai.may_answer.set()
    wait_for(qt_app, lambda: "Relu aussi par l'IA." in texts(coach))
    assert ai.received == [(TEXT, "fr"), (CLEAN.text, "fr")]
    assert "Texte remplacé dans ton brouillon." in texts(coach)
    assert coach.panel.window._footer.text().startswith("Ton texte est envoyé à l'IA")
    # Les fautes qu'elle trouve reviennent dans le panneau.
    show(coach, replace(CLEAN, faults=(FAULT,)))
    assert "1 faute" in texts(coach)


def test_another_text_is_not_sent_after_apply(qt_app: QApplication, make_coach: MakeCoach) -> None:
    """Changer de fenêtre juste après « Appliquer » n'envoie pas l'autre texte."""
    ai = FakeAi()
    coach = make_coach(ai_allowed=True, improve_text=ai)
    _apply_before_the_answer(coach)
    show(coach, _LONG_CLEAN)
    show(coach, CLEAN)
    qt_app.processEvents()
    assert ai.received == [(TEXT, "fr")]


def test_a_text_already_read_or_not_replaced_is_not_sent_again(
    qt_app: QApplication, make_coach: MakeCoach
) -> None:
    ai = FakeAi()
    coach = make_coach(ai_allowed=True, improve_text=ai)
    _apply_before_the_answer(coach, SpyWatcher(done=False))
    show(coach, REVIEW)
    wait_for(qt_app, lambda: "Relu aussi par l'IA." in texts(coach))
    button(coach, "Appliquer").click()
    run_commands(coach, SpyWatcher())
    show(coach, CLEAN)
    qt_app.processEvents()
    assert ai.received == [(TEXT, "fr")]
    assert coach.panel.window._footer.text().startswith("Ton texte est envoyé à l'IA")


def test_withdrawing_the_consent_drops_the_answer_on_its_way(
    qt_app: QApplication, make_coach: MakeCoach
) -> None:
    ai = FakeAi()
    ai.may_answer.clear()
    coach = make_coach(ai_allowed=True, improve_text=ai)
    _open(coach)
    coach.set_ai_consent(False)
    ai.may_answer.set()
    for thread in threading.enumerate():
        if thread.name == "writing-ai":
            thread.join(5)
    qt_app.processEvents()
    assert set(buttons(coach)) == {"Ignorer", "Appliquer", "Copier"}
    session = coach._session
    assert isinstance(session, FakeSession)
    assert session.commands == []


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (AiError(AiProblem.OFFLINE), "Vérifie ta connexion"),
        (AiError(AiProblem.LIMIT_REACHED), "limite d'utilisation"),
        (ValueError(TEXT), "réponse utilisable"),
    ],
)
def test_a_failure_is_explained_and_can_be_retried(
    qt_app: QApplication,
    make_coach: MakeCoach,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
    message: str,
) -> None:
    caplog.set_level(logging.DEBUG)
    ai = FakeAi(error)
    coach = make_coach(ai_allowed=True, improve_text=ai)
    _open(coach)
    wait_for(qt_app, lambda: "L'IA n'a pas pu relire ton texte." in texts(coach))
    # Les corrections locales restent utilisables.
    assert button(coach, "Appliquer").isEnabled()
    button(coach, "Reformulée").click()
    assert any(message in text for text in texts(coach))
    ai.answer = AiReview()
    button(coach, "Réessayer").click()
    wait_for(qt_app, lambda: "L'IA ne changerait rien à ton texte." in texts(coach))
    assert len(ai.received) == 2
    assert TEXT not in caplog.text


def test_a_clean_text_can_be_rewritten_when_the_ai_is_allowed(
    qt_app: QApplication, make_coach: MakeCoach
) -> None:
    change = Fault(0, "Merci beaucoup", "Un grand merci", "", "")
    coach = make_coach(ai_allowed=True, improve_text=FakeAi(AiReview((), (change,))))
    show(coach, _LONG_CLEAN)
    assert coach.badge.isVisible()
    assert coach.badge.accessibleName() == "Aucune faute dans ton texte."
    assert not coach.underlines.isVisible()
    click_badge(coach)
    wait_for(qt_app, lambda: "Appliquer" in buttons(coach))
    assert any(text.startswith("Un grand merci pour votre") for text in texts(coach))
    coach.set_ai_consent(False)
    assert not coach.badge.isVisible()


# ─── Fautes ignorées ──────────────────────────────────────────────────────────


def test_an_ignored_fault_is_remembered_and_can_come_back(make_coach: MakeCoach) -> None:
    coach = make_coach(ai_allowed=False)
    seen: list[bool] = []
    coach.changed.connect(lambda: seen.append(True))
    _open(coach)
    button(coach, "Ignorer").click()
    watcher = SpyWatcher()
    run_commands(coach, watcher)
    assert watcher.ignored == ["R:envoi"]
    assert seen

    restarted = make_coach(ai_allowed=None)
    assert restarted.ignored_faults == ("R:envoi",)
    restarted.stop_ignoring("R:envoi")
    run_commands(restarted, watcher)
    assert watcher.brought_back == ["R:envoi"]
    assert make_coach(ai_allowed=None).ignored_faults == ()


def test_ignoring_after_a_vault_failure_keeps_the_older_faults(
    make_coach: MakeCoach, sealing_vault: FakeVault
) -> None:
    coach = make_coach(ai_allowed=False)
    coach._ignore("IA:si ya")
    sealing_vault.is_answering = False
    restarted = make_coach(ai_allowed=False)
    assert restarted.ignored_faults == ()
    sealing_vault.is_answering = True
    restarted._ignore("R:envoi")
    assert make_coach(ai_allowed=None).ignored_faults == ("IA:si ya", "R:envoi")


@pytest.mark.parametrize("saved", [None, "texte", {"a": 1}, [1, None]])
def test_a_damaged_list_of_ignored_faults_is_empty(make_coach: MakeCoach, saved: object) -> None:
    make_coach(ai_allowed=None)._settings.set("writing_coach_ignored", saved)
    assert make_coach(ai_allowed=None).ignored_faults == ()


def test_casual_words_forgotten_by_the_ai_are_replaced_anyway(
    qt_app: QApplication, make_coach: MakeCoach
) -> None:
    text = "Salut,\nje vous envoi ça\nA+"
    hello = Fault(0, "Salut", "Bonjour Madame Laurent", "", "TON:", Severity.TONE)
    bye = Fault(24, "A+", "Bien cordialement", "", "TON:", Severity.TONE)
    change = Fault(7, "je vous envoi ça", "Je vous envoie ce document.", "", "")
    ai = FakeAi(AiReview((), (change,)))
    coach = make_coach(ai_allowed=True, improve_text=ai)
    mail = MailAdvice(greeting="Bonjour Madame Laurent")
    _open(coach, Review(text, (0, len(text)), (hello, bye), (), REVIEW.area, mail))
    wait_for(qt_app, lambda: coach._ai.rewrites != ())
    assert ai.greetings == ["Bonjour Madame Laurent"]
    assert corrected(text, coach._ai.rewrites) == (
        "Bonjour Madame Laurent,\nJe vous envoie ce document.\nBien cordialement"
    )


def test_the_ai_is_asked_again_when_the_recipient_changes(
    qt_app: QApplication, make_coach: MakeCoach
) -> None:
    """Le texte est écrit avant de choisir le destinataire : la première version ne va plus."""
    ai = FakeAi(AiReview())
    coach = make_coach(ai_allowed=True, improve_text=ai)
    show(coach, REVIEW)
    click_badge(coach)
    wait_for(qt_app, lambda: coach._ai.status is AiStatus.READY)

    casual = Fault(0, "je", "Je", "", "TON", Severity.TONE)
    mail = MailAdvice(recipient="Madame Laurent", greeting="Bonjour Madame Laurent")
    formal = replace(REVIEW, faults=(casual, FAULT), mail=mail)
    show(coach, formal)
    assert coach._ai_state(formal).status is AiStatus.IDLE
    click_badge(coach)
    click_badge(coach)
    wait_for(qt_app, lambda: coach._ai.status is AiStatus.READY)
    assert ai.greetings == ["", "Bonjour Madame Laurent"]


class BusyAi:
    """IA qui demande une pause la première fois."""

    def __init__(self, pause_s: float) -> None:
        self.pause_s, self.calls = pause_s, 0

    def __call__(self, _text: str, _language: str, _polite_greeting: str) -> AiReview:
        self.calls += 1
        if self.calls == 1:
            raise AiError(AiProblem.LIMIT_REACHED, self.pause_s)
        return AiReview((), (_REWRITE,))


@pytest.mark.parametrize(
    ("pause_s", "calls", "status"),
    [(0.01, 2, AiStatus.READY), (860, 1, AiStatus.FAILED)],
)
def test_a_short_pause_is_waited_but_not_the_limit_of_the_day(
    qt_app: QApplication, make_coach: MakeCoach, pause_s: float, calls: int, status: AiStatus
) -> None:
    ai = BusyAi(pause_s)
    coach = make_coach(ai_allowed=True, improve_text=ai)
    _open(coach)
    wait_for(qt_app, lambda: coach._ai.status is not AiStatus.WAITING)
    assert (ai.calls, coach._ai.status) == (calls, status)


def test_nothing_is_sent_after_a_pause_if_the_consent_is_withdrawn(
    qt_app: QApplication, make_coach: MakeCoach, monkeypatch: pytest.MonkeyPatch
) -> None:
    ai = BusyAi(1)
    coach = make_coach(ai_allowed=True, improve_text=ai)
    pausing, done = threading.Event(), threading.Event()

    def sleep(_seconds: float) -> None:
        pausing.set()
        assert done.wait(5)

    # Seulement pour ce module : sous Linux, `subprocess` attend aussi avec `time.sleep`.
    monkeypatch.setattr(writing_coach, "time", SimpleNamespace(sleep=sleep))
    _open(coach)
    assert pausing.wait(5)
    coach.set_ai_consent(False)
    done.set()
    thread = next(thread for thread in threading.enumerate() if thread.name == "writing-ai")
    thread.join(5)
    assert ai.calls == 1
