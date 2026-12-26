"""Tests de la recherche d'une action ou d'un ETF : le bon titre, sans connaître son nom exact."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from modules.portfolio.entities.security import Security
from modules.portfolio.use_cases.search_securities import (
    MOST_RESULTS,
    SearchResult,
    SecuritySearch,
    name_words,
)
from tests._securities import (
    ALL,
    APPLE,
    BMW,
    BP,
    BPER,
    EMU,
    JPMORGAN,
    LOREAL,
    MAERSK,
    NVIDIA,
    ORSTED,
    SP500,
    SP500_DOUBLE,
    SP500_GLUED,
    SP500_PAID,
    STAPLES,
    TOTAL,
    TOTAL_CANADA,
    TOTAL_GABON,
    WORLD,
    WORLD_UNSURE,
    share,
)

_SEARCH = SecuritySearch(ALL)


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        # Le plus connu d'abord, même si un autre s'appelle exactement ainsi.
        ("total", (TOTAL, TOTAL_GABON, TOTAL_CANADA)),
        ("TOTAL ENERGIES", (TOTAL, TOTAL_CANADA)),
        ("  energies   total ", (TOTAL, TOTAL_CANADA)),
        ("tot gab", (TOTAL_GABON,)),
        # Sans accent, sans apostrophe, sans point.
        ("loreal", (LOREAL,)),
        ("L’Oréal", (LOREAL,)),
        ("l oreal", (LOREAL,)),
        ("oreal", (LOREAL,)),
        ("orsted", (ORSTED,)),
        ("ap moller", (MAERSK,)),
        ("jp morgan", (JPMORGAN,)),
        ("jpmorgan chase", (JPMORGAN,)),
        # Un autre nom, que la liste officielle ne met pas en avant.
        ("bmw", (BMW,)),
        ("bayer mot", (BMW,)),
        # Un nom très court est sans doute complet.
        ("bp", (BP, BPER)),
        # « S&P 500 » s'écrit de quatre façons.
        ("sp500", (SP500, SP500_PAID, SP500_DOUBLE, SP500_GLUED)),
        ("s&p500", (SP500, SP500_PAID, SP500_DOUBLE, SP500_GLUED)),
        ("s&p 500", (SP500, SP500_PAID, SP500_DOUBLE, SP500_GLUED)),
        ("sp 500", (SP500, SP500_PAID, SP500_DOUBLE, SP500_GLUED)),
        # Ce que l'ETF fait des dividendes se cherche aussi, même si son nom ne le dit pas.
        ("sp500 dist", (SP500_PAID,)),
        ("sp500 distribuant", (SP500_PAID,)),
        ("ishares sp500 acc", (SP500,)),
        ("world capitalisant", (WORLD,)),
        ("etf world", (WORLD, WORLD_UNSURE)),
        ("msciworld", (WORLD, WORLD_UNSURE)),
        # Une seule bourse a mis « EMU » dans le nom de l'ETF Monde : le vrai passe devant.
        ("msci emu", (EMU, WORLD)),
        ("us staples", (STAPLES,)),
    ],
)
def test_part_of_the_name_is_enough(typed: str, found: tuple[Security, ...]) -> None:
    assert _SEARCH.find(typed) == SearchResult(found, len(found))


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("FR0000120271", (TOTAL,)),
        ("fr0000120271", (TOTAL,)),
        (" FR00 0012 0271 ", (TOTAL,)),
        # Le début du code, pendant la frappe.
        ("fr000012", (TOTAL, LOREAL)),
        ("DK006", (ORSTED,)),
    ],
)
def test_isin_code(typed: str, found: tuple[Security, ...]) -> None:
    assert _SEARCH.find(typed) == SearchResult(found, len(found))


def test_a_mistake_in_a_code_is_said() -> None:
    assert _SEARCH.find("FR0000120272") == SearchResult(is_mistyped_isin=True)
    # Zéro remplacé par la lettre O.
    assert _SEARCH.find("FRO000120271").is_mistyped_isin


def test_a_right_code_of_an_unknown_security_is_said() -> None:
    assert _SEARCH.find("FR0000131906") == SearchResult(is_unknown_isin=True)


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("nvdia", NVIDIA),
        ("nvidai corp", NVIDIA),
        # « aple » est au milieu de « staples », par hasard.
        ("aple", APPLE),
        ("bayerishe", BMW),
        ("totl energies", TOTAL),
    ],
)
def test_a_typing_mistake_is_guessed(typed: str, found: Security) -> None:
    result = _SEARCH.find(typed)
    assert result.is_guess
    assert result.securities[0] == found


@pytest.mark.parametrize(
    "typed", ["", " ", "a", "é", "&", "...", "zzzz", "bpx", "total zzzz", "\0"]
)
def test_nothing_is_invented(typed: str) -> None:
    assert _SEARCH.find(typed) == SearchResult()


def test_only_the_first_results_are_given_with_their_total() -> None:
    many = [share(f"XX{number:010}", f"Société {number}") for number in range(MOST_RESULTS + 5)]
    result = SecuritySearch(many).find("societe")
    assert (len(result.securities), result.total) == (MOST_RESULTS, MOST_RESULTS + 5)


def test_an_empty_list_finds_nothing() -> None:
    assert SecuritySearch(()).find("total") == SearchResult()


def test_a_name_without_letter_does_not_break_the_search() -> None:
    search = SecuritySearch([share("FR0000120271", "***"), LOREAL])
    assert search.find("loreal").securities == (LOREAL,)


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("L'Oréal S.A.", ("loreal", "sa")),
        ("A.P. Moller - Maersk A/S", ("ap", "moller", "maersk", "a", "s")),
        ("iShares Core S&P 500 UCITS ETF", ("ishares", "core", "sp", "500", "ucits", "etf")),
        ("Straße Æon Łódź", ("strasse", "aeon", "lodz")),
    ],
)
def test_words_of_a_name(name: str, words: tuple[str, ...]) -> None:
    assert name_words(name) == words


@given(st.text(max_size=80))
def test_any_text_can_be_searched(typed: str) -> None:
    result = _SEARCH.find(typed)
    assert len(result.securities) <= result.total <= len(ALL)
    assert not (result.is_guess and not result.securities)


@given(st.sampled_from(ALL))
def test_every_security_is_found_by_its_own_name_and_code(security: Security) -> None:
    assert security in _SEARCH.find(security.name).securities
    assert _SEARCH.find(security.isin).securities == (security,)
