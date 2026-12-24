"""Tests de la lecture des réponses du correcteur, sans correcteur réel."""

from __future__ import annotations

from typing import Any

import pytest

from modules.writing_coach.faults import (
    Fault,
    corrected,
    find_faults,
    own_text,
    parse_answer,
)


def _match(text: str, wrong: str, *fixes: str, **rule: str) -> dict[str, Any]:
    return {
        "offset": text.index(wrong),
        "length": len(wrong),
        "message": rule.get("message", "Une règle."),
        "replacements": [{"value": fix} for fix in fixes],
        "rule": {
            "id": rule.get("rule_id", "ACCORD"),
            "issueType": rule.get("issue_type", "grammar"),
            "category": {"id": rule.get("category", "CAT_GRAMMAIRE")},
        },
    }


def _answer(*matches: dict[str, Any], code: str = "fr", confidence: float = 0.99) -> dict[str, Any]:
    return {
        "language": {"detectedLanguage": {"code": code, "confidence": confidence}},
        "matches": list(matches),
    }


def _pairs(faults: tuple[Fault, ...]) -> list[tuple[str, str]]:
    return [(fault.wrong, fault.fix) for fault in faults]


def test_a_grammar_fault_keeps_its_place_fix_and_rule() -> None:
    text = "je vous envoi mon rapport"
    faults = parse_answer(text, _answer(_match(text, "envoi", "envoie", message="Accord.")))
    assert _pairs(faults) == [("envoi", "envoie")]
    assert (faults[0].start, faults[0].end, faults[0].rule) == (8, 13, "Accord.")
    assert corrected(text, faults) == "je vous envoie mon rapport"


def test_emojis_count_for_two_in_the_corrector() -> None:
    text = "ok 😂👍 je vous envoi ça"
    match = _match(text, "envoi", "envoie")
    match["offset"] += 2
    assert _pairs(parse_answer(text, _answer(match))) == [("envoi", "envoie")]


@pytest.mark.parametrize(
    "rule",
    [
        {"issue_type": "typographical"},
        {"issue_type": "whitespace"},
        {"issue_type": "style"},
        {"category": "CASING"},
        {"category": "PONCTUATION_VIRGULE"},
        {"rule_id": "FRENCH_WHITESPACE"},
        {"rule_id": "P_V_PAS"},
    ],
)
def test_layout_style_and_spoken_language_are_not_faults(rule: dict[str, str]) -> None:
    text = "j'ai pas compris"
    assert parse_answer(text, _answer(_match(text, "j'ai", "je n'ai", **rule))) == ()


@pytest.mark.parametrize(
    ("text", "word", "fix", "kept"),
    [
        ("mon raport est prêt", "raport", "rapport", True),
        ("un juor de plus", "juor", "jour", True),
        ("un evenement prévu", "evenement", "événement", True),
        ("le backtest est prêt", "backtest", "baquettent", False),
        ("avec Kowalczyk demain", "Kowalczyk", "Kowalski", False),
        ("Bonjou à tous", "Bonjou", "Bonjour", True),
        ("la doc PySide est là", "PySide", "Pyside", False),
        ("le lot b12x est là", "b12x", "b12", False),
        ("merci stp voilà", "stp", "step", False),
    ],
)
def test_unknown_words_need_a_close_suggestion(text: str, word: str, fix: str, kept: bool) -> None:
    answer = _answer(_match(text, word, fix, rule_id="FR_SPELLING_RULE", issue_type="misspelling"))
    assert bool(parse_answer(text, answer)) is kept


def test_a_forgotten_plural_is_preferred() -> None:
    text = "les client attendent"
    answer = _answer(_match(text, "les client", "le client", "les clients"))
    assert _pairs(parse_answer(text, answer)) == [("les client", "les clients")]


def test_text_in_another_language_is_left_alone() -> None:
    text = "Hello John, please find attached the report."
    match = _match(text, "John", "Jean")
    assert parse_answer(text, _answer(match, code="en", confidence=0.999)) == ()
    assert parse_answer(text, _answer(match, code="en", confidence=0.6)) != ()


@pytest.mark.parametrize(
    "answer",
    [
        None,
        [],
        "texte",
        {"matches": "non"},
        {"matches": [None, 3, {}, {"offset": 0, "length": 2}]},
        _answer({**_match("un mot", "mot", "mots"), "offset": 4000}),
        _answer({**_match("un mot", "mot", "mots"), "offset": -1}),
        _answer(_match("un mot", "mot")),
        _answer(_match("un mot", "mot", "")),
        _answer(_match("un mot", "mot", "mo\nt")),
    ],
)
def test_malformed_answers_give_no_fault(answer: object) -> None:
    assert parse_answer("un mot", answer) == ()


def test_the_second_reading_completes_the_first() -> None:
    first, second = "Dites moi si ya des trucs", "Dites-moi si il y a des trucs"
    answers = {
        first: _answer(
            _match(first, "Dites moi", "Dites-moi"),
            _match(first, "ya", "il y a", rule_id="YA"),
        ),
        second: _answer(_match(second, "si il", "s'il")),
    }
    faults = find_faults(first, answers.__getitem__)
    assert _pairs(faults) == [("Dites moi", "Dites-moi"), ("si ya", "s'il y a")]
    assert corrected(first, faults) == "Dites-moi s'il y a des trucs"


def test_no_second_reading_without_fault() -> None:
    asked: list[str] = []

    def ask(text: str) -> object:
        asked.append(text)
        return _answer()

    assert find_faults("Tout va bien", ask) == ()
    assert asked == ["Tout va bien"]


@pytest.mark.parametrize(
    "quote",
    [
        "Le mar. 3 mars 2026 à 10:00, Paul <p@x.fr> a écrit :\nJe vous envoi",
        "On Tue, Mar 3, 2026 at 10:00 AM Paul <p@x.fr> wrote:\nhello",
        "-----Message d'origine-----\nDe : Paul",
        "________________________________\nDe : Paul",
        "\nDe : Paul Martin\nEnvoyé : mardi 3 mars 2026\nJe vous envoi",
        "\n> je vous envoi",
    ],
)
def test_the_quoted_mail_is_not_ours(quote: str) -> None:
    assert own_text(f"Bonjour, merci.\n{quote}").strip() == "Bonjour, merci."


def test_ordinary_text_is_kept_whole() -> None:
    text = "Le mardi je travaille.\nIl a écrit : bonjour.\nDe : rien"
    assert own_text(text) == text


def test_a_fault_never_shows_its_text_in_logs() -> None:
    assert "secret" not in repr(Fault(0, "secret", "secrets", "secret", "R:secret"))
