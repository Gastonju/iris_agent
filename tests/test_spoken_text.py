"""Tests des textes préparés pour la voix : nombres, formules, phrases."""

from __future__ import annotations

import pytest

from modules.article_reader.read_aloud import spoken_lines
from modules.article_reader.reading import PointKind, Reading, ReadingPoint
from shared.voice.french_numbers import in_words, ordinal_in_words, with_numbers_in_words
from shared.voice.spoken_formula import spoken_formula


def _said(reading: Reading) -> tuple[str, ...]:
    return tuple(line.text for line in spoken_lines(reading))


@pytest.mark.parametrize(
    ("number", "words"),
    [
        (0, "zéro"),
        (17, "dix-sept"),
        (21, "vingt et un"),
        (70, "soixante-dix"),
        (71, "soixante et onze"),
        (80, "quatre-vingt"),
        (81, "quatre-vingt-un"),
        (99, "quatre-vingt-dix-neuf"),
        (101, "cent un"),
        (1000, "mille"),
        (2026, "deux mille vingt-six"),
        (200_000, "deux cent mille"),
        (1_000_001, "un million un"),
        (3 * 10**9, "trois milliards"),
        (10**12, "un" + " zéro" * 12),
    ],
)
def test_a_number_is_written_in_words(number: int, words: str) -> None:
    assert in_words(number) == words


@pytest.mark.parametrize(
    ("number", "words"),
    [
        (2, "deuxième"),
        (4, "quatrième"),
        (5, "cinquième"),
        (9, "neuvième"),
        (21, "vingt et unième"),
    ],
)
def test_a_rank_is_written_in_words(number: int, words: str) -> None:
    assert ordinal_in_words(number) == words


@pytest.mark.parametrize(
    ("written", "spoken"),
    [
        ("une baisse de −4,2 %", "une baisse de moins quatre virgule deux pour cent"),
        ("7,05 et 0,125", "sept virgule zéro cinq et zéro virgule cent vingt-cinq"),
        ("3,14159", "trois virgule un quatre un cinq neuf"),
        ("12 M€ et 1,8 Md$", "douze millions d'euros et un virgule huit milliards de dollars"),
        ("5 k€ et 12 500 £", "cinq mille euros et douze mille cinq cent livres"),
        ("14h30 et 9 h", "quatorze heures trente et neuf heures"),
        ("10-15 ans", "dix à quinze ans"),
        ("le 1er mai, la 1re fois", "le premier mai, la première fois"),
        (
            "au XXIe siècle, le Ve et le 3e",
            "au vingt et unième siècle, le cinquième et le troisième",
        ),
        ("COVID-19 et le T1", "COVID dix-neuf et le T un"),
        ("+3 points à 20 °C", "plus trois points à vingt degrés"),
        # Ces lettres ne sont pas des chiffres romains.
        ("Le taux, Ce plan, Me voici", "Le taux, Ce plan, Me voici"),
    ],
)
def test_french_figures_are_said_with_words(written: str, spoken: str) -> None:
    assert " ".join(with_numbers_in_words(written).split()).replace(" ,", ",") == spoken


@pytest.mark.parametrize(
    ("formula", "french", "english"),
    [
        (r"x^2 + y_t", "x au carré plus i grec t", "x squared plus y t"),
        (r"K(t)^{\alpha}", "K de t puissance alpha", "K of t to the power alpha"),
        ("αβ", "alpha bêta", "alpha beta"),
        (r"\dot{K}", "K point", "K dot"),
        (r"f'(x)", "f prime de x", "f prime of x"),
        (r"\frac{Y}{K}", "i grec sur K", "y over K"),
        (r"\frac{a+b}{c}", "a plus b, le tout sur c", "a plus b, all over c"),
        (r"\sqrt[3]{x}", "racine d'ordre 3 de x", "root of order 3 of x"),
        (
            r"\sum_{t=0}^{\infty} c_t",
            "somme de t égale 0 à l'infini, de c t",
            "sum from t equals 0 to infinity, of c t",
        ),
        (
            r"\lim_{h \to 0} f(h)",
            "limite quand h tend vers 0, de f de h",
            "limit as h tends to 0, of f of h",
        ),
        (
            r"(1+r)^n",
            "ouvrez la parenthèse, 1 plus r, fermez la parenthèse, puissance n",
            "open bracket, 1 plus r, close bracket, to the power n",
        ),
        (r"P(A \mid B)", "P de A sachant B", "P of A given B"),
        (r"\text{Taux} = 3\%", "Taux égale 3 pour cent", "Taux equals 3 percent"),
        # Mise en page ou commande inconnue : rien à dire.
        (r"\left( x \right)", "x", "x"),
        (r"\inconnu x", "x", "x"),
    ],
)
def test_a_formula_is_said_with_words(formula: str, french: str, english: str) -> None:
    assert (spoken_formula(formula, "fr"), spoken_formula(formula, "en")) == (french, english)


@pytest.mark.parametrize(
    "broken", ["{", "}", "^", "_", r"\frac{a}", r"\sqrt[", r"\text{a", "(x", ""]
)
def test_a_badly_written_formula_never_fails(broken: str) -> None:
    spoken_formula(broken, "fr")


def _reading(*texts: str, language: str = "fr") -> Reading:
    points = tuple(ReadingPoint(PointKind.FACT, text, "phrase d'origine") for text in texts[1:])
    return Reading(texts[0], points, language=language)


def test_the_main_idea_is_said_first_then_each_point() -> None:
    reading = _reading(
        "ACME (hors Asie) baisse : c'est rare", r"Le « taux » vaut $x^2$.", "**Fin** !"
    )
    assert _said(reading) == (
        "ACME, hors Asie, baisse, c'est rare.",
        "Le taux vaut x au carré.",
        "Fin !",
    )


def test_english_keeps_its_figures() -> None:
    assert _said(_reading("Sales rise by 3% in 2026", language="en")) == (
        "Sales rise by 3% in 2026.",
    )


def test_a_text_without_words_is_skipped() -> None:
    assert _said(_reading("", "« »", "( )")) == ()
