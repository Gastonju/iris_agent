"""De quels jours Iris connaît toutes les opérations : ce qui se rejoint, et ce qui manque."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from modules.finance_tracker.entities.operation import Period
from modules.finance_tracker.use_cases.known_days import add_known_days, is_surely_missing
from tests._finance import MAIN


def _period(
    first: str, last: str, opening: str | None = None, closing: str | None = None
) -> Period:
    """Une période de 2026, dont les jours s'écrivent « 12-01 »."""
    return Period(
        date.fromisoformat(f"2026-{first}"),
        date.fromisoformat(f"2026-{last}"),
        None if opening is None else Decimal(opening),
        None if closing is None else Decimal(closing),
    )


def _known(*periods: Period) -> tuple[Period, ...]:
    account = MAIN
    for period in periods:
        account = add_known_days(account, period)
    return account.known


_NOVEMBER, _DECEMBER = _period("11-01", "11-30", "10", "20"), _period("12-01", "12-29", "20", "35")


@pytest.mark.parametrize(
    ("first", "second", "joined"),
    [
        # L'un juste après l'autre, avec ou sans solde.
        (_NOVEMBER, _DECEMBER, _period("11-01", "12-29", "10", "35")),
        (_period("11-01", "11-30"), _period("12-01", "12-29"), _period("11-01", "12-29")),
        # Des jours en commun : le solde de départ du premier, celui d'arrivée du dernier.
        (
            _period("11-01", "12-10", "10", "15"),
            _period("12-05", "12-29", "12", "35"),
            _period("11-01", "12-29", "10", "35"),
        ),
        # L'un dans l'autre.
        (_period("11-01", "12-29", "10", "35"), _NOVEMBER, _period("11-01", "12-29", "10", "35")),
        # Le même, dont un seul dit ses soldes.
        (_period("11-01", "11-30"), _NOVEMBER, _NOVEMBER),
        # Un trou, mais le même solde des deux côtés : il ne s'est rien passé.
        (
            _period("11-03", "11-20", "10", "20"),
            _period("12-08", "12-29", "20", "35"),
            _period("11-03", "12-29", "10", "35"),
        ),
    ],
)
def test_two_periods_that_follow_each_other_are_one(
    first: Period, second: Period, joined: Period
) -> None:
    assert _known(first, second) == (joined,)
    # Un vieux relevé donné après coup dit la même chose.
    assert _known(second, first) == (joined,)


def test_the_same_balance_proves_nothing_after_three_weeks() -> None:
    before = _period("11-01", "11-20", "10", "20")
    near, far = _period("12-11", "12-29", "20", "35"), _period("12-12", "12-29", "20", "35")
    assert _known(before, near) == (_period("11-01", "12-29", "10", "35"),)
    # Un mois oublié où il est rentré autant qu'il est sorti.
    assert _known(before, far) == (before, far)
    assert not is_surely_missing(before, far)


@pytest.mark.parametrize(
    ("closing", "opening", "is_sure"),
    [
        (None, None, False),
        ("20", None, False),
        (None, "20", False),
        # Les soldes ne se suivent pas : une opération manque, c'est certain.
        ("20", "19.99", True),
        ("0", "19.99", True),
        # Beaucoup de comptes passent par zéro : ce n'est la preuve de rien.
        ("0", "0", False),
    ],
)
def test_a_hole_stays_until_its_statement_comes(
    closing: str | None, opening: str | None, is_sure: bool
) -> None:
    before = _period("11-01", "11-20", None, closing)
    after = _period("12-08", "12-29", opening)
    assert _known(before, after) == (before, after)
    assert is_surely_missing(before, after) is is_sure
    assert len(_known(before, after, _period("11-21", "12-07"))) == 1
