"""Tests de la langue d'un texte, d'après ses petits mots."""

from __future__ import annotations

import pytest

from modules.writing_coach.text_language import Language, is_english_word, written_language


@pytest.mark.parametrize(
    "text",
    [
        "Dear Sir",
        "Hi, how are you",
        "Thank you for you're email",
        "He dont like it",
        "Best regards, Lucas",
        "Dear Mr Dupont, I am",
        "Hello team, the meeting is tommorow",
    ],
)
def test_a_short_english_text_is_recognised(text: str) -> None:
    assert written_language(text) is Language.ENGLISH


@pytest.mark.parametrize(
    "text",
    [
        "Salut ca va ?",
        "je vous envoi",
        "Hello, tu vas bien ?",
        "Hello John, je t'envoi le fichier",
        "Hi Paul, tu es dispo",
        "Dear Paul, voici le dossier",
        "Le meeting est a 14h",
        "tu peux me send le file",
        "Bonjour Mr Smith,",
    ],
)
def test_a_french_text_with_english_words_stays_french(text: str) -> None:
    assert written_language(text) is Language.FRENCH


@pytest.mark.parametrize("text", ["", "Hello Mr Smith,", "RDV 10h", "12 + 30 = 42", "on me"])
def test_words_of_both_languages_say_nothing(text: str) -> None:
    assert written_language(text) is None


def test_common_english_words() -> None:
    assert is_english_word("Dear")
    assert not is_english_word("projet")
