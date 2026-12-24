"""Tests de la lecture des réponses du correcteur, sans correcteur réel."""

from __future__ import annotations

from typing import Any

import pytest

from modules.writing_coach.faults import (
    Fault,
    Severity,
    corrected,
    find_faults,
    own_text,
    parse_answer,
    with_ai_faults,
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
        {"rule_id": "BARBARISME_TU", "category": "CAT_TOURS_CRITIQUES"},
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


@pytest.mark.parametrize(
    ("text", "wrong", "fix", "category", "expected"),
    [
        ("les clients était là", "était", "étaient", "CAT_GRAMMAIRE", Severity.SERIOUS),
        ("il a manger hier", "manger", "mangé", "CAT_HOMONYMES_PARONYMES", Severity.SERIOUS),
        # Un seul accent, mais un autre mot.
        ("des trucs a changer", "a changer", "à changer", "CAT_HOMONYMES_PARONYMES", 3),
        ("il ma dit oui", "ma dit", "m'a dit", "AGREEMENT", Severity.SERIOUS),
        ("mon raport est là", "raport", "rapport", "TYPOS", Severity.MEDIUM),
        ("une reunion demain", "reunion", "réunion", "TYPOS", Severity.LIGHT),
        ("Dites moi tout", "Dites moi", "Dites-moi", "CAT_GRAMMAIRE", Severity.LIGHT),
        ("je me rappelle de tout", "rappelle de", "rappelle", "CAT_TOURS_CRITIQUES", 1),
    ],
)
def test_the_severity_of_a_fault(
    text: str, wrong: str, fix: str, category: str, expected: Severity
) -> None:
    (fault,) = parse_answer(text, _answer(_match(text, wrong, fix, category=category)))
    assert fault.severity == expected


@pytest.mark.parametrize(
    ("word", "fixes", "expected"),
    [
        ("jespere", ("espère", "espéré"), "j'espère"),
        ("lhistoire", ("l'histoire", "histoire"), "l'histoire"),
        ("Lamie", ("Ramie", "amie"), "L'amie"),
        ("raport", ("rapport", "ra port"), "rapport"),
        ("clavié", ("clavier", "laviez"), "clavier"),
    ],
)
def test_a_letter_stuck_to_an_unknown_word_is_kept(
    word: str, fixes: tuple[str, ...], expected: str
) -> None:
    text = f"{word} encore une fois"
    answer = _answer(_match(text, word, *fixes, rule_id="FR_SPELLING_RULE", category="TYPOS"))
    assert _pairs(parse_answer(text, answer)) == [(word, expected)]


@pytest.mark.parametrize(
    ("text", "wrong", "fixes", "expected"),
    [
        ("sa ma plu hier", "ma plu", ("me plaire", "m'a (plu)"), [("ma plu", "m'a plu")]),
        ("ça ma fait rire", "ça ma", ("c'est ma", "ça me", "ça m'a"), [("ça ma", "ça m'a")]),
        ("possible de candidaté", "candidaté", ("(candidaté)",), []),
        ("quelque soit la date", "quelque soit", ("Quelle que soit",), None),
    ],
)
def test_the_first_suggestion_is_not_always_the_best(
    text: str, wrong: str, fixes: tuple[str, ...], expected: list[tuple[str, str]] | None
) -> None:
    faults = parse_answer(text, _answer(_match(text, wrong, *fixes)))
    assert _pairs(faults) == (expected if expected is not None else [(wrong, "quelle que soit")])


def test_the_second_reading_can_make_a_fault_more_serious() -> None:
    first, second = "et ca ma fait rire", "et ça ma fait rire"
    answers = {
        first: _answer(_match(first, "ca", "ça", category="TYPOS")),
        second: _answer(_match(second, "ça ma", "ça m'a", category="CAT_HOMONYMES_PARONYMES")),
    }
    (fault,) = find_faults(first, answers.__getitem__)
    assert (fault.wrong, fault.fix, fault.severity) == ("ca ma", "ça m'a", Severity.SERIOUS)


def test_a_forgotten_apostrophe_is_a_fault() -> None:
    text = "oui cest bien"
    layout = {"issue_type": "typographical", "category": "CAT_TYPOGRAPHIE"}
    match = _match(text, "cest", "c'est", **layout)
    faults = parse_answer(text, _answer(match))
    assert _pairs(faults) == [("cest", "c'est")]
    assert faults[0].severity is Severity.LIGHT
    assert parse_answer(text, _answer(_match(text, "oui", "Oui", **layout))) == ()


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


def test_the_ai_wins_only_where_it_corrects_differently() -> None:
    text = "les autre vienne mangé, si sa vous va"
    vient = Fault(10, "vienne", "vient", "Indicatif.", "R:vienne")
    manger = Fault(17, "mangé", "manger", "Infinitif.", "R:mangé")
    ca = Fault(27, "sa", "ça", "Pronom.", "R:sa")
    viennent = Fault(10, "vienne", "viennent", "Pluriel.", "IA:vienne")
    vienne_manger = Fault(17, "mangé", "manger", "Faux.", "IA:mangé")
    autres = Fault(4, "autre", "autres", "Pluriel.", "IA:autre")
    cela = Fault(24, "si sa", "si cela", "", "IA:si sa")
    joined = with_ai_faults(
        text, (vient, manger, ca), (viennent, vienne_manger, autres, cela), ignored={"R:sa"}
    )
    assert joined == (autres, viennent, manger, ca)


def test_the_ai_does_not_break_a_wider_correction() -> None:
    text = "dites-moi si ya un souci"
    local = Fault(10, "si ya", "s'il y a", "Règle.", "YA:ya")
    assert with_ai_faults(text, (local,), (Fault(13, "ya", "y a", "", "IA:ya"),), ()) == (local,)


def test_an_explanation_without_its_word_stays_readable() -> None:
    text = "on peut mangé ici"
    match = _match(text, "mangé", "manger", message="Le verbe «  » devrait être à l’infinitif.")
    (fault,) = parse_answer(text, _answer(match))
    assert fault.rule == "Le verbe devrait être à l’infinitif."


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
