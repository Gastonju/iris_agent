"""Tests de la comparaison des textes : chaque application les rend à sa façon."""

from __future__ import annotations

import pytest

from modules.writing_coach import app_text
from modules.writing_coach.faults import Fault

_FAULT = Fault(8, "envoi", "envoie", "", "")
_TEXT = "je vous envoi ça"


@pytest.fixture(autouse=True)
def _fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_text, "_CONFIRM_DELAY_S", 0)
    monkeypatch.setattr(app_text, "_TYPE_TIMEOUT_S", 0)
    monkeypatch.setattr(app_text, "_TYPE_TIMEOUT_PER_CHAR_S", 0)


@pytest.mark.parametrize(
    "given",
    [
        "un\r\ndeux",
        "un\rdeux",
        "un\ndeux",
        "un\x0bdeux",
        "un\x0cdeux",
        "un\x07deux",
        "un\ufffcdeux",
    ],
    ids=["navigateur", "word", "simple", "maj-entrée", "page", "case", "image"],
)
def test_every_line_end_becomes_the_same(given: str) -> None:
    assert app_text.unified(given) == "un\ndeux"


def test_special_characters_of_word_are_readable() -> None:
    assert app_text.unified("peut\x1eêtre") == "peut-être"
    assert app_text.unified(None) == ""


def test_automatic_changes_are_not_differences() -> None:
    assert app_text.same("s’il y a\xa0: oui", "s'il y a : oui")
    assert not app_text.same("s'il y a", "s'il y avait")
    assert not app_text.same(None, "")


def test_letters_ignore_spaces_and_line_breaks() -> None:
    assert app_text.letters("Il y\xa0a\r\nun  mot") == "Ilyaunmot"
    assert app_text.letters(None) == ""


@pytest.mark.parametrize(("rank", "expected"), [(0, 0), (1, 1), (2, 2), (3, 4), (5, 7)])
def test_the_place_after_a_letter(rank: int, expected: int) -> None:
    assert app_text.end_of_letter("ab c\nde", rank) == expected


def test_a_correction_is_seen_even_if_the_app_retouches_it() -> None:
    assert app_text.was_typed(lambda: "je vous envoie\xa0ça", _TEXT, _FAULT)


@pytest.mark.parametrize("read", [_TEXT, "je vous envo", "", None])
def test_a_correction_that_does_not_arrive_is_reported(read: str | None) -> None:
    assert not app_text.was_typed(lambda: read, _TEXT, _FAULT)


def test_a_slow_app_is_waited_for(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_text, "_TYPE_TIMEOUT_S", 5)
    monkeypatch.setattr(app_text, "_POLL_DELAY_S", 0)
    steps = iter([_TEXT, "je vous ", "je vous env ça", *["je vous envoie ça"] * 5])
    assert app_text.was_typed(lambda: next(steps), _TEXT, _FAULT)
