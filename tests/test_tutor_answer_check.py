"""Tests de la vérification des réponses chiffrées."""

from __future__ import annotations

import pytest

from modules.tutor.answer_check import calculate, is_right, read_answer, reveals
from tests._tutor_scene import EXPECTED, STATEMENT


@pytest.mark.parametrize(
    "written",
    ["101,89", "101.89", "101,89 €", "€101.89", "x = 101,9", "102", "101,8861", "101,88"],
)
def test_a_rounded_or_decorated_answer_is_right(written: str) -> None:
    number = read_answer(written)
    assert number is not None
    assert is_right(number, EXPECTED)


@pytest.mark.parametrize("written", ["110", "100", "101", "101,5", "1018,9", "-101,89"])
def test_another_number_is_wrong(written: str) -> None:
    number = read_answer(written)
    assert number is not None
    assert not is_right(number, EXPECTED)


@pytest.mark.parametrize("written", ["", "je ne sais pas", "il baisse", "5 et 105"])
def test_words_are_not_a_number(written: str) -> None:
    assert read_answer(written) is None


def test_a_percentage_matches_the_same_rate_written_as_a_decimal() -> None:
    number = read_answer("5 %")
    assert number is not None
    assert is_right(number, 0.05)
    assert is_right(number, 5)


def test_a_fraction_is_calculated() -> None:
    number = read_answer("2/3")
    assert number is not None
    assert is_right(number, 2 / 3)


def test_a_tiny_result_is_not_rounded_to_zero() -> None:
    number = read_answer("0")
    assert number is not None
    assert not is_right(number, 0.4)


@pytest.mark.parametrize("written", ["1 234 567", "1.234.567", "1,234,567", "1\u202f234\u202f567"])
def test_thousands_separators_are_understood(written: str) -> None:
    number = read_answer(written)
    assert number is not None
    assert number.value == 1_234_567


def test_a_formula_is_calculated() -> None:
    assert calculate("5/1.04 + 105/1.04^2") == pytest.approx(EXPECTED)
    assert calculate("sqrt(16) + normal_cdf(0) * 2") == pytest.approx(5)


@pytest.mark.parametrize(
    "formula",
    [
        "",
        "__import__('os').system('calc')",
        "open('x')",
        "(1).__class__",
        "[1][0]",
        "9**9**9",
        "1/0",
        "factorial(5000)",
        "comb(100000, 2)",
        "(-8)**0.5",
        "sqrt(-1)",
        "sqrt(1, 2)",
        "True",
        "prix * 2",
        "1 +",
        "(" * 5000,
    ],
)
def test_anything_else_than_a_calculation_is_refused(formula: str) -> None:
    assert calculate(formula) is None


def test_a_hint_that_contains_the_result_gives_it_away() -> None:
    assert reveals("Le prix vaut 101,89 €.", EXPECTED, STATEMENT)
    assert reveals("Tu dois trouver environ 102.", EXPECTED, STATEMENT)
    assert not reveals("Divise 105 par 1,04².", EXPECTED, STATEMENT)
    # La division toute prête donne le résultat autant que le résultat lui-même.
    assert reveals("Il reste 11 trèfles sur 50 cartes.", 11 / 50, "Un jeu de 52 cartes.")
    assert not reveals("Il y a 13 trèfles sur 52 cartes.", 1 / 4, "13 trèfles, 52 cartes.")


def test_a_number_already_in_the_statement_gives_nothing_away() -> None:
    assert not reveals("Pars du nominal de 100 €.", 100, STATEMENT)


def test_a_small_round_result_is_too_common_to_betray_anything() -> None:
    assert not reveals("Procède en 2 étapes.", 2, STATEMENT)
