"""Un relevé qui en recouvre un autre : ce qui est déjà enregistré, ce qui est nouveau, le doute."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

import pytest

from modules.finance_tracker.entities.bank_statement import (
    FoundOperation,
    Known,
    LineDoubt,
    Match,
)
from modules.finance_tracker.entities.operation import Operation
from modules.finance_tracker.use_cases.match_operations import match_operations
from tests._finance import operation

_NEW, _SAVED, _MAYBE = Known.NEW, Known.SAVED, Known.MAYBE


def _on(day: int) -> date:
    return date(2026, 12, day)


def _found(day: int, label: str, amount: str, **changes: object) -> FoundOperation:
    return FoundOperation(_on(day), label, Decimal(amount), **changes)  # type: ignore[arg-type]


def _known(saved: Sequence[Operation], *found: FoundOperation) -> list[Known]:
    return [match.known for match in match_operations(saved, found)]


# ─── Déjà enregistrée ─────────────────────────────────────────────────────────


def test_the_same_statement_twice_adds_nothing() -> None:
    saved = [
        operation(_on(3), "SALAIRE", "100.00", key="1"),
        operation(_on(4), "CAFE", "-4.10", key="2"),
    ]
    found = [_found(3, "SALAIRE", "100.00"), _found(4, "CAFE", "-4.10")]
    assert match_operations(saved, found) == (Match(_SAVED, "1"), Match(_SAVED, "2"))


@pytest.mark.parametrize(
    "label", ["Café  du Port", "CAFE DU PORT", "café du port ", "CAFÉ DU\u00a0PORT"]
)
def test_accents_capitals_and_spaces_do_not_count(label: str) -> None:
    assert _known([operation(_on(4), "Café du port", "-4.10")], _found(4, label, "-4.1")) == [
        _SAVED
    ]


def test_two_coffees_stay_two_coffees_and_the_third_is_new() -> None:
    coffee = _found(4, "CAFE", "-4.10")
    saved = [operation(_on(4), "CAFE", "-4.10", key=key) for key in ("1", "2")]
    assert match_operations(saved, [coffee] * 3) == (
        Match(_SAVED, "1"),
        Match(_SAVED, "2"),
        Match(_NEW),
    )
    assert _known(saved[:1], coffee, coffee) == [_SAVED, _NEW]


def test_labels_in_another_alphabet_are_not_confused() -> None:
    saved = [operation(_on(4), "КАФЕ 12", "-4.10")]
    assert _known(saved, _found(4, "кафе 12", "-4.10")) == [_SAVED]
    # Le même jour, le même montant et le même numéro, mais le métro n'est pas un café.
    assert _known(saved, _found(4, "МЕТРО 12", "-4.10")) == [_MAYBE]


# ─── Par sa référence ─────────────────────────────────────────────────────────


def test_the_same_reference_is_enough_when_the_label_and_the_day_moved() -> None:
    saved = [operation(_on(1), "CB PORT", "-4.10", key="1", reference="AB0001")]
    found = [_found(6, "PAIEMENT CARTE CAFE DU PORT", "-4.10", reference="AB0001")]
    assert match_operations(saved, found) == (Match(_SAVED, "1"),)


def test_a_reference_is_looked_for_before_the_labels() -> None:
    saved = [
        operation(_on(4), "CAFE", "-4.10", key="1", reference="AB0001"),
        operation(_on(4), "CAFE", "-4.10", key="2", reference="AB0002"),
    ]
    found = [
        _found(4, "CAFE", "-4.10", reference="AB0002"),
        _found(4, "CAFE", "-4.10", reference="AB0001"),
        _found(4, "CAFE", "-4.10", reference="AB0003"),
    ]
    assert match_operations(saved, found) == (Match(_SAVED, "2"), Match(_SAVED, "1"), Match(_NEW))


def test_empty_references_are_not_the_same_one() -> None:
    assert _known([operation(_on(4), "CAFE", "-4.10")], _found(20, "LOYER", "-4.10")) == [_NEW]


@pytest.mark.parametrize(
    ("day", "amount"),
    [
        # Le même mandat, un autre mois ou un autre montant.
        (31, "-19.99"),
        (4, "-24.99"),
    ],
)
def test_a_reference_used_again_does_not_hide_a_new_operation(day: int, amount: str) -> None:
    saved = [operation(_on(1), "ABONNEMENT", "-19.99", reference="MANDAT0001")]
    assert _known(saved, _found(day, "ABONNEMENT", amount, reference="MANDAT0001")) == [_NEW]


def test_a_reference_repeated_in_one_file_counts_for_nothing() -> None:
    saved = [operation(_on(4), "CAFE", "-4.10", key="1", reference="LOT0001")]
    found = [
        _found(5, "MARCHE", "-4.10", reference="LOT0001"),
        _found(4, "CAFE", "-4.10", reference="LOT0001"),
    ]
    assert match_operations(saved, found) == (Match(_NEW), Match(_SAVED, "1"))


# ─── Peut-être ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("day", "label", "known"),
    [
        (10, "CARTE 0000 CAFE", _MAYBE),
        (11, "CAFE", _MAYBE),
        (13, "CAFE", _MAYBE),
        (13, "CARTE 0000 CAFE", _MAYBE),
        (7, "CAFE", _MAYBE),
        # Quatre jours : c'est une autre fois.
        (14, "CAFE", _NEW),
        (6, "CAFE", _NEW),
    ],
)
def test_the_same_amount_a_few_days_apart_is_asked(day: int, label: str, known: Known) -> None:
    (match,) = match_operations(
        [operation(_on(10), "CAFE", "-4.10", key="1")], [_found(day, label, "-4.10")]
    )
    assert match == Match(known, "1" if known is _MAYBE else "")


@pytest.mark.parametrize("amount", ["-4.11", "4.10", "-41.0"])
def test_another_amount_is_another_operation(amount: str) -> None:
    assert _known([operation(_on(4), "CAFE", "-4.10")], _found(4, "CAFE", amount)) == [_NEW]


def test_exact_matches_come_before_the_others() -> None:
    saved = [operation(_on(4), "CAFE", "-4.10", key="1")]
    # La première ressemble à celle qui est enregistrée, mais la seconde est la même.
    found = [_found(5, "CAFE", "-4.10"), _found(4, "CAFE", "-4.10")]
    assert match_operations(saved, found) == (Match(_NEW), Match(_SAVED, "1"))


def test_the_closest_match_wins() -> None:
    saved = [
        operation(_on(4), "LOYER", "-4.10", key="other label"),
        operation(_on(7), "CAFE", "-4.10", key="three days"),
        operation(_on(5), "CAFE", "-4.10", key="one day"),
    ]
    found = [_found(4, "CAFE", "-4.10")] * 4
    # Le même libellé d'abord, au plus près, puis n'importe lequel.
    assert [match.operation for match in match_operations(saved, found)] == [
        *("one day", "three days", "other label", ""),
    ]


# ─── Le reste ─────────────────────────────────────────────────────────────────


def test_a_statement_without_signs_recognises_what_the_person_corrected() -> None:
    saved = [
        operation(_on(4), "CAFE", "-4.10", key="1"),
        operation(_on(3), "SALAIRE", "100.00", key="2"),
    ]
    doubts = (LineDoubt.NO_SIGN,)
    found = [
        _found(4, "CAFE", "4.10", doubts=doubts),
        _found(3, "SALAIRE", "100.00", doubts=doubts),
    ]
    assert match_operations(saved, found) == (Match(_SAVED, "1"), Match(_SAVED, "2"))


def test_a_refund_is_not_the_purchase() -> None:
    saved = [operation(_on(4), "BOUTIQUE", "-20.00")]
    assert _known(saved, _found(4, "BOUTIQUE", "20.00")) == [_NEW]


def test_a_line_that_cannot_be_read_is_new() -> None:
    saved = [operation(_on(4), "CAFE", "-4.10", reference="AB0001")]
    unreadable = [
        FoundOperation(None, "CAFE", Decimal("-4.10"), reference="AB0001"),
        FoundOperation(_on(4), "CAFE", None, reference="AB0002"),
    ]
    assert _known(saved, *unreadable) == [_NEW, _NEW]


def test_nothing_to_compare() -> None:
    assert match_operations([], []) == ()
    assert match_operations([operation(_on(4), "CAFE", "-4.10")], []) == ()
    assert _known([], _found(4, "CAFE", "-4.10")) == [_NEW]


def test_dates_at_the_ends_of_the_calendar_break_nothing() -> None:
    found = [FoundOperation(day, "CAFE", Decimal(-1)) for day in (date.min, date.max)]
    assert _known([operation(date.max, "THE", "-1")], *found) == [_NEW, _MAYBE]
