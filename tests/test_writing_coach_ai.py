"""Tests de l'IA de Writing Coach : lecture de sa réponse, accord, et ce qui part ou non."""

from __future__ import annotations

import logging
import threading
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

from modules.writing_coach import ai_review
from modules.writing_coach.ai_review import AiReview, parse_ai_answer
from modules.writing_coach.faults import Fault, Severity, corrected
from modules.writing_coach.watcher import Review
from modules.writing_coach.writing_coach import WritingCoach
from shared.ask_ai import AiError, AiProblem
from tests._writing_coach_scene import (
    FAULT,
    REVIEW,
    TEXT,
    FakeSession,
    MakeCoach,
    SpyWatcher,
    button,
    buttons,
    click_badge,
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


# ─── Accord et envoi ──────────────────────────────────────────────────────────


class FakeAi:
    """IA qui note ce qu'on lui envoie, et répond quand le test le veut."""

    def __init__(self, answer: AiReview | Exception | None = None) -> None:
        self.answer = answer or AiReview((_MISSED,), (_REWRITE,))
        self.received: list[tuple[str, str]] = []
        self.may_answer = threading.Event()
        self.may_answer.set()

    def __call__(self, text: str, language: str) -> AiReview:
        self.received.append((text, language))
        assert self.may_answer.wait(5)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def _open(coach: WritingCoach, review: Review = REVIEW) -> None:
    show(coach, review)
    click_badge(coach)


def test_nothing_is_sent_before_yes(qt_app: QApplication, make_coach: MakeCoach) -> None:
    ai = FakeAi()
    coach = make_coach(ai_allowed=None, improve_text=ai)
    _open(coach)
    assert "Aller plus loin avec l'IA ?" in texts(coach)
    assert "Reformulée" not in buttons(coach)
    assert coach.panel.window._footer.text().startswith("Relu sur ton ordinateur")
    qt_app.processEvents()
    assert ai.received == []

    button(coach, "Oui, utiliser l'IA").click()
    wait_for(qt_app, lambda: "Relu aussi par l'IA." in texts(coach))
    assert ai.received == [(TEXT, "fr")]
    assert coach.ai_consent_granted
    assert "Aller plus loin avec l'IA ?" not in texts(coach)
    assert coach.panel.window._footer.text().startswith("Ton texte est envoyé à l'IA")


def test_no_is_final_and_sends_nothing(qt_app: QApplication, make_coach: MakeCoach) -> None:
    coach = make_coach(ai_allowed=None)
    _open(coach)
    button(coach, "Non merci").click()
    assert set(buttons(coach)) == {"Ignorer", "Appliquer", "Copier"}
    assert not coach.ai_consent_granted

    restarted = make_coach(ai_allowed=None)
    _open(restarted)
    qt_app.processEvents()
    assert set(buttons(restarted)) == {"Ignorer", "Appliquer", "Copier"}


def test_typing_never_sends_anything(qt_app: QApplication, make_coach: MakeCoach) -> None:
    coach = make_coach(ai_allowed=True)
    for review in (REVIEW, _LONG_CLEAN, None, REVIEW):
        show(coach, review)
    qt_app.processEvents()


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


@pytest.mark.parametrize("saved", [None, "texte", {"a": 1}, [1, None]])
def test_a_damaged_list_of_ignored_faults_is_empty(make_coach: MakeCoach, saved: object) -> None:
    make_coach(ai_allowed=None)._settings.set("writing_coach_ignored", saved)
    assert make_coach(ai_allowed=None).ignored_faults == ()
