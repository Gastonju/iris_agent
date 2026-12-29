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
_CHANGED, _REFUSED = Known.CHANGED, Known.REFUSED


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
    found = [_found(4, "PAIEMENT CARTE CAFE DU PORT", "-4.10", reference="AB0001")]
    assert match_operations(saved, found) == (Match(_SAVED, "1"),)


@pytest.mark.parametrize(
    ("day", "known"), [(7, _SAVED), (1, _SAVED), (8, _MAYBE), (24, _MAYBE), (25, _NEW)]
)
def test_the_same_reference_days_later_is_asked(day: int, known: Known) -> None:
    """Deux virements de 50 €, le 20 novembre puis le 4 décembre, ont parfois la même référence."""
    saved = [operation(_on(4), "VIREMENT", "-50.00", key="1", reference="VIR0001")]
    (match,) = match_operations(saved, [_found(day, "VIR LEA", "-50.00", reference="VIR0001")])
    assert match == Match(known, "" if known is _NEW else "1")


def test_the_same_reference_is_asked_even_next_to_a_line_of_the_same_name() -> None:
    saved = [operation(_on(4), "VIREMENT", "-50.00", reference="VIR0001")]
    found = [
        _found(5, "VIREMENT", "-50.00"),
        _found(14, "VIREMENT", "-50.00", reference="VIR0001"),
    ]
    assert _known(saved, *found) == [_MAYBE, _MAYBE]
    # L'une d'elles est exactement la même : l'autre est donc nouvelle.
    assert _known(saved, _found(4, "VIREMENT", "-50.00"), found[1]) == [_SAVED, _NEW]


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


@pytest.mark.parametrize("amount", ["-19.99", "-24.99"])
def test_a_reference_used_again_does_not_hide_a_new_operation(amount: str) -> None:
    """Le même mandat, le mois suivant."""
    saved = [operation(_on(1), "ABONNEMENT", "-19.99", reference="MANDAT0001")]
    assert _known(saved, _found(31, "ABONNEMENT", amount, reference="MANDAT0001")) == [_NEW]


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
        # Acheté la veille de Noël, débité le mardi : cinq jours. Au-delà, c'est une autre fois.
        (15, "CAFE", _MAYBE),
        (5, "CARTE 0000 CAFE", _MAYBE),
        (16, "CAFE", _NEW),
        (4, "CAFE", _NEW),
    ],
)
def test_the_same_amount_a_few_days_apart_is_asked(day: int, label: str, known: Known) -> None:
    (match,) = match_operations(
        [operation(_on(10), "CAFE", "-4.10", key="1")], [_found(day, label, "-4.10")]
    )
    assert match == Match(known, "1" if known is _MAYBE else "")


def test_a_line_beside_a_doubtful_one_is_asked_too() -> None:
    """La banque a réécrit un libellé, et le même achat est refait trois jours après."""
    saved = [operation(_on(4), "CB CAFE", "-4.10", key="1")]
    found = [
        _found(4, "CAFE DU PORT", "-4.10"),
        _found(7, "CB CAFE", "-4.10"),
        _found(10, "CB CAFE", "-4.10"),
    ]
    # La deuxième lui ressemble plus, mais c'est la première qui est déjà enregistrée.
    assert match_operations(saved, found) == (Match(_MAYBE, "1"), Match(_MAYBE, "1"), Match(_NEW))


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
    # Le même libellé d'abord, au plus près, puis n'importe lequel. La dernière est de trop, mais
    # rien ne dit laquelle des quatre.
    assert [match.operation for match in match_operations(saved, found)] == [
        *("one day", "three days", "other label", "other label"),
    ]


# ─── Deux dates : l'achat et le débit ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("saved", "found"),
    [
        # Chacune des deux sources en donne une seule, ou les deux.
        ((28, None), (24, 28)),
        ((24, None), (28, 24)),
        ((28, 24), (24, None)),
        ((24, 28), (28, None)),
        ((28, 24), (24, 28)),
        ((28, 24), (28, 25)),
    ],
)
def test_a_purchase_is_recognised_by_either_of_its_two_dates(
    saved: tuple[int, int | None], found: tuple[int, int | None]
) -> None:
    """Le relevé donne le jour de l'achat, la banque connectée celui du débit."""
    (day, other), (read, read_too) = saved, found
    known = [operation(_on(day), "MARCHE", "-162.30", key="1", other_day=other and _on(other))]
    line = _found(read, "MARCHE", "-162.30", other_day=read_too and _on(read_too))
    assert match_operations(known, [line]) == (Match(_SAVED, "1"),)


@pytest.mark.parametrize("are_both_saved", [False, True])
def test_the_same_meal_every_day_is_counted_once_a_day(are_both_saved: bool) -> None:
    """Débité le lendemain, le lundi pour le vendredi : ce jour est celui d'un autre repas."""
    days = [(9, 10), (10, 11), (11, 12), (12, 13), (13, 16)]
    both = [(_on(bought), _on(paid)) for bought, paid in days]
    once = [(paid, None) for _, paid in both]
    before, now = (both, once) if are_both_saved else (once, both)
    saved = [
        operation(day, "CANTINE", "-8.50", key=str(day), other_day=other) for day, other in before
    ]
    found = [
        FoundOperation(day, "CANTINE", Decimal("-8.50"), other_day=other) for day, other in now
    ]
    expected = tuple(Match(_SAVED, line.key) for line in saved)
    assert match_operations(saved, found) == expected
    # L'ordre du relevé n'y change rien.
    assert match_operations(saved, found[::-1]) == expected[::-1]


def test_the_meal_of_the_next_day_is_not_the_one_of_the_day_before() -> None:
    """Deux relevés qui se suivent : le jour de l'un est le débit de l'autre."""
    monday = operation(_on(7), "CANTINE", "-8.50", key="1", other_day=_on(8))
    tuesday = _found(8, "CANTINE", "-8.50", other_day=_on(9))
    assert match_operations([monday], [tuesday]) == (Match(_MAYBE, "1"),)
    # Ni dans l'autre sens.
    sunday = _found(6, "CANTINE", "-8.50", other_day=_on(7))
    assert match_operations([monday], [sunday]) == (Match(_MAYBE, "1"),)
    # Celui de lundi est là aussi : l'autre est donc nouveau.
    again = _found(7, "CANTINE", "-8.50", other_day=_on(8))
    assert _known([monday], tuesday, again) == [_NEW, _SAVED]


def test_all_the_purchases_debited_on_one_day_are_not_the_same_one() -> None:
    """Une carte à débit différé : tous les achats du mois sont débités le dernier jour."""
    saved = [operation(_on(3), "MARCHE", "-20.00", other_day=_on(31), reference="CARTE1")]
    assert _known(saved, _found(17, "MARCHE", "-20.00", other_day=_on(31))) == [_NEW]
    same = _found(17, "MARCHE", "-20.00", other_day=_on(31), reference="CARTE1")
    assert _known(saved, same) == [_MAYBE]


@pytest.mark.parametrize(
    ("label", "amount", "known"),
    [("CB MARCHE 24/12", "-162.30", _MAYBE), ("MARCHE", "-150.00", _CHANGED)],
)
def test_the_other_date_counts_for_a_question_too(label: str, amount: str, known: Known) -> None:
    saved = [operation(_on(30), "MARCHE", "-162.30", key="1")]
    line = _found(24, label, amount, other_day=_on(30))
    assert match_operations(saved, [line]) == (Match(known, "1"),)
    # À côté d'elle, une ligne du même montant est peut-être la bonne.
    if known is _MAYBE:
        beside = _found(22, "AUTRE", "-162.30", other_day=_on(28))
        assert _known(saved, line, beside) == [_MAYBE, _MAYBE]


# ─── Corrigée par la banque ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("day", "label", "amount", "reference"),
    [
        (4, "STATION", "-62.30", ""),
        (4, "Station ", "-150.01", "AB0002"),
        # Le reste peut avoir changé aussi.
        (4, "STATION", "-62.30", "AB0001"),
        (6, "CARTE 0000 STATION", "-62.30", "AB0001"),
        (24, "STATION", "-62.30", "AB0001"),
    ],
)
def test_another_amount_for_the_same_operation_is_asked(
    day: int, label: str, amount: str, reference: str
) -> None:
    saved = [operation(_on(4), "STATION", "-150.00", key="1", reference="AB0001")]
    found = [_found(day, label, amount, reference=reference)]
    assert match_operations(saved, found) == (Match(_CHANGED, "1"),)


@pytest.mark.parametrize(
    ("day", "label", "amount"),
    [(5, "CAFE", "-4.11"), (4, "THE", "-4.11"), (4, "CAFE", "4.10"), (4, "CAFE", "5.00")],
)
def test_another_amount_is_another_operation(day: int, label: str, amount: str) -> None:
    assert _known([operation(_on(4), "CAFE", "-4.10")], _found(day, label, amount)) == [_NEW]


def test_two_operations_without_a_label_have_nothing_in_common() -> None:
    assert _known([operation(_on(4), "", "-4.10")], _found(4, " ", "-4.11")) == [_NEW]


def test_a_second_coffee_is_not_the_correction_of_the_first() -> None:
    saved = [operation(_on(4), "CAFE", "-4.10", key="1")]
    first, second = _found(4, "CAFE", "-4.10"), _found(4, "CAFE", "-5.00")
    assert match_operations(saved, [second, first]) == (Match(_NEW), Match(_SAVED, "1"))
    # Le premier n'est reconnu qu'à moitié : le second est peut-être lui, corrigé.
    renamed = _found(5, "CB CAFE", "-4.10")
    assert _known(saved, second, renamed) == [_CHANGED, _MAYBE]


def test_a_correction_is_only_asked_once_about_the_old_amount() -> None:
    """La personne a gardé la nouvelle, puis effacé l'ancienne."""
    old = operation(_on(4), "STATION", "-150.00", reference="AB0001")
    new = operation(_on(4), "STATION", "-62.30", reference="AB0001")
    line = _found(4, "STATION", "-62.30", reference="AB0001")
    for saved, refused in (([new], [old]), ([old, new], []), ([old], [new])):
        (match,) = match_operations(saved, [line], refused)
        assert match == Match(_SAVED if new in saved else _REFUSED, new.key)


# ─── Écartée ──────────────────────────────────────────────────────────────────


def test_what_the_person_left_out_is_recognised_as_such() -> None:
    refused = [operation(_on(4), "CAFE", "-4.10", key="1")]
    assert match_operations([], [_found(4, "CAFE", "-4.10")], refused) == (Match(_REFUSED, "1"),)
    # Une seule des deux a été écartée.
    saved = [operation(_on(4), "CAFE", "-4.10", key="2")]
    assert match_operations(saved, [_found(4, "CAFE", "-4.10")] * 2, refused) == (
        Match(_SAVED, "2"),
        Match(_REFUSED, "1"),
    )


def test_another_amount_than_one_left_out_is_new() -> None:
    """Rien n'est enregistré : il n'y a pas d'ancienne à effacer, et rien à compter deux fois."""
    refused = [operation(_on(4), "STATION", "-150.00", reference="AB0001")]
    line = _found(4, "STATION", "-62.30", reference="AB0001")
    assert match_operations([], [line], refused) == (Match(_NEW),)
    # Ce qui ressemble à une opération enregistrée reste à vérifier.
    saved = [operation(_on(5), "CB STATION", "-62.30", key="1")]
    assert match_operations(saved, [line], refused) == (Match(_MAYBE, "1"),)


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


@pytest.mark.parametrize("kept", ["-1234", "-1.234"])
@pytest.mark.parametrize(
    "line",
    [
        _found(4, "LOYER", "-1234", other=Decimal("-1.234"), doubts=(LineDoubt.TWO_READINGS,)),
        _found(
            4,
            "LOYER",
            "1.234",
            other=Decimal("1234"),
            doubts=(LineDoubt.TWO_READINGS, LineDoubt.NO_SIGN),
        ),
    ],
    ids=["avec son signe", "sans signe"],
)
def test_an_amount_read_in_two_ways_is_recognised_whichever_was_kept(
    line: FoundOperation, kept: str
) -> None:
    saved = [operation(_on(4), "LOYER", kept, key="1")]
    assert match_operations(saved, [line]) == (Match(_SAVED, "1"),)


@pytest.mark.parametrize(
    "unsure",
    [
        _found(4, "CAFE", "4.10", doubts=(LineDoubt.NO_SIGN,)),
        _found(4, "CAFE", "-4.10", doubts=(LineDoubt.NO_CURRENCY,)),
    ],
)
def test_a_doubtful_line_never_takes_the_place_of_a_sure_one(unsure: FoundOperation) -> None:
    """Sinon la ligne sûre, déjà enregistrée, serait proposée une deuxième fois."""
    saved, sure = [operation(_on(4), "CAFE", "-4.10")], _found(4, "CAFE", "-4.10")
    assert _known(saved, unsure, sure) == [_NEW, _SAVED]
    assert _known(saved, sure, unsure) == [_SAVED, _NEW]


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
