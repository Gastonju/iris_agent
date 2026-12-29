"""Les paiements à venir : entrés à la main, ou repérés dans les opérations.

`TODAY` est le mardi 29 décembre 2026. Les dates attendues sont lues sur un calendrier.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.ledger import Due, Ledger, Repeat
from modules.finance_tracker.entities.operation import Account, Operation
from modules.finance_tracker.entities.report import UpcomingDue
from modules.finance_tracker.use_cases.classify import classify
from modules.finance_tracker.use_cases.find_dues import find_upcoming
from modules.finance_tracker.use_cases.report_months import day_in_month, month_number
from tests._finance import MAIN, SAVINGS, TODAY, ledger, operation

_MAGAZINE = "CARTE MAGAZINE DU PORT"
# Le compte a servi hier : ce qui n'a pas été prélevé avant ne le sera plus.
_YESTERDAY = operation(date(2026, 12, 28), "CARTE BOULANGERIE DU PORT", "-2.10")


def _paid(
    label: str, payments: Mapping[date, str] | Iterable[date], account: str = "main"
) -> list[Operation]:
    """Des paiements à un marchand, de 5,90 € sans autre précision."""
    amounts = payments if isinstance(payments, Mapping) else dict.fromkeys(payments, "-5.90")
    return [operation(day, label, amount, account) for day, amount in amounts.items()]


def _months(day: int, *months: int) -> list[date]:
    """Ce jour, dans ces mois de 2026."""
    return [date(2026, month, day) for month in months]


def _upcoming(
    *operations: Operation, today: date = TODAY, days: int = 60, **changes: object
) -> tuple[UpcomingDue, ...]:
    book = ledger(*operations, **changes)
    return find_upcoming(book, classify(book), today, days)


def _due(day: date, repeat: Repeat, name: str = "Impôt", amount: str | None = "812.50") -> Due:
    return Due("d1", name, day, repeat, "EUR", None if amount is None else Decimal(amount))


@pytest.mark.parametrize(
    ("first", "repeat", "today", "expected"),
    [
        (date(2026, 12, 29), Repeat.ONCE, TODAY, date(2026, 12, 29)),
        (date(2026, 12, 28), Repeat.ONCE, TODAY, None),
        # 60 jours après le 29 décembre, c'est le 27 février.
        (date(2027, 2, 27), Repeat.ONCE, TODAY, date(2027, 2, 27)),
        (date(2027, 2, 28), Repeat.ONCE, TODAY, None),
        (date(2026, 9, 5), Repeat.MONTHLY, TODAY, date(2027, 1, 5)),
        (date(2026, 9, 29), Repeat.MONTHLY, TODAY, date(2026, 12, 29)),
        (date(2026, 9, 30), Repeat.MONTHLY, TODAY, date(2026, 12, 30)),
        (date(2027, 1, 20), Repeat.MONTHLY, TODAY, date(2027, 1, 20)),
        (date(2019, 3, 5), Repeat.MONTHLY, TODAY, date(2027, 1, 5)),
        (date(2026, 10, 15), Repeat.QUARTERLY, TODAY, date(2027, 1, 15)),
        (date(2026, 9, 15), Repeat.QUARTERLY, TODAY, None),
        (date(2020, 1, 15), Repeat.YEARLY, TODAY, date(2027, 1, 15)),
        (date(2020, 12, 28), Repeat.YEARLY, TODAY, None),
        # Le 31 devient le dernier jour d'un mois court, puis redevient le 31.
        (date(2026, 10, 31), Repeat.MONTHLY, date(2026, 11, 1), date(2026, 11, 30)),
        (date(2026, 10, 31), Repeat.MONTHLY, date(2026, 12, 1), date(2026, 12, 31)),
        (date(2026, 10, 31), Repeat.MONTHLY, date(2027, 2, 1), date(2027, 2, 28)),
        (date(2026, 10, 31), Repeat.MONTHLY, date(2027, 3, 1), date(2027, 3, 31)),
        (date(2026, 8, 31), Repeat.QUARTERLY, date(2026, 11, 1), date(2026, 11, 30)),
        (date(2026, 8, 31), Repeat.QUARTERLY, date(2027, 4, 5), date(2027, 5, 31)),
        # Le 29 février n'existe qu'une année sur quatre.
        (date(2024, 2, 29), Repeat.YEARLY, date(2027, 1, 15), date(2027, 2, 28)),
        (date(2024, 2, 29), Repeat.YEARLY, date(2028, 1, 15), date(2028, 2, 29)),
        (date(2024, 2, 29), Repeat.YEARLY, date(2028, 2, 29), date(2028, 2, 29)),
    ],
)
def test_a_due_entered_by_hand_comes_back(
    first: date, repeat: Repeat, today: date, expected: date | None
) -> None:
    found = _upcoming(today=today, dues=(_due(first, repeat),))
    if expected is None:
        assert found == ()
        return
    amount = Decimal("812.50")
    assert found == (UpcomingDue("d1", "Impôt", expected, amount, "EUR", is_guessed=False),)


def test_an_unknown_amount_stays_unknown() -> None:
    (due,) = _upcoming(dues=(_due(TODAY, Repeat.ONCE, amount=None),))
    assert due.amount is None


def test_nothing_known_announces_nothing() -> None:
    assert find_upcoming(Ledger(), {}, TODAY) == ()


def test_a_subscription_is_announced_after_three_payments() -> None:
    payments = _paid(_MAGAZINE, _months(7, 10, 11, 12))
    assert _upcoming(*payments[1:], _YESTERDAY) == ()
    assert _upcoming(*payments, _YESTERDAY) == (
        UpcomingDue(
            key="magazine du port",
            name="MAGAZINE DU PORT",
            day=date(2027, 1, 7),
            amount=Decimal("5.90"),
            currency="EUR",
            is_guessed=True,
            seen=3,
        ),
    )


@pytest.mark.parametrize(
    ("days", "today", "expected"),
    [
        # Tous les trois mois.
        (_months(15, 4, 7, 10), TODAY, date(2027, 1, 15)),
        # Prévu le 5 : le dimanche 5 juillet et le samedi 5 septembre passent le lundi.
        ([*_months(6, 7), *_months(5, 8), *_months(7, 9)], date(2026, 9, 20), date(2026, 10, 5)),
        # Prévu le 31 : le 28 février est un samedi, payé le lundi 2 mars.
        (
            [date(2026, 1, 31), date(2026, 3, 2), date(2026, 3, 31), date(2026, 4, 30)],
            date(2026, 5, 2),
            date(2026, 5, 31),
        ),
        ([date(2026, 9, 30), date(2026, 10, 31), date(2026, 11, 30)], TODAY, date(2026, 12, 31)),
        # Avant des paiements réguliers, un essai qui ne l'était pas.
        ([*_months(2, 8), *_months(20, 8), *_months(7, 10, 11, 12)], TODAY, date(2027, 1, 7)),
    ],
)
def test_the_day_may_move_a_little(days: list[date], today: date, expected: date) -> None:
    (due,) = _upcoming(*_paid(_MAGAZINE, days), today=today)
    assert due.day == expected


@pytest.mark.parametrize("step", [1, 3])
def test_a_debit_is_announced_whatever_its_day(step: int) -> None:
    start = month_number(date(2025, 1, 1))
    for planned in range(1, 32):
        days = [day_in_month(number, planned) for number in range(start, start + 30, step)]
        # Une banque ne prélève pas le week-end : le samedi et le dimanche passent au lundi.
        paid = {day: day + timedelta(days={5: 2, 6: 1}.get(day.weekday(), 0)) for day in days}
        known = [day for day in paid.values() if day < TODAY]
        (due,) = _upcoming(*_paid(_MAGAZINE, known), _YESTERDAY, days=100)
        assert due.day == next(day for day in days if paid[day] >= TODAY)


@pytest.mark.parametrize(
    "days",
    [
        _months(7, 9, 10),
        # Chaque semaine, tous les quinze jours, tous les deux mois, ou sans régularité.
        [date(2026, 12, 1) + timedelta(days=7 * n) for n in range(4)],
        [date(2026, 11, 3) + timedelta(days=14 * n) for n in range(4)],
        _months(7, 4, 6, 8, 10, 12),
        [date(2026, 10, 3), date(2026, 11, 19), date(2026, 12, 6)],
    ],
)
def test_what_is_not_regular_is_not_announced(days: list[date]) -> None:
    assert _upcoming(*_paid(_MAGAZINE, days), _YESTERDAY) == ()


@pytest.mark.parametrize(
    ("last_year", "this_year", "amount"),
    [
        # 5 % de 100 : le montant est annoncé ; 10 % : seulement la date.
        ("-100", "-105", Decimal(105)),
        ("-100", "-110", None),
        ("-110", "-100", None),
    ],
)
def test_two_yearly_payments_are_enough_when_they_look_alike(
    last_year: str, this_year: str, amount: Decimal | None
) -> None:
    # Prévu le 19 : c'était un dimanche en 2025, payé le lundi 20.
    payments = {date(2025, 1, 20): last_year, date(2026, 1, 19): this_year}
    (due,) = _upcoming(*_paid("PRLV SEPA MAIF", payments), _YESTERDAY)
    assert (due.day, due.amount, due.seen) == (date(2027, 1, 19), amount, 2)


def test_two_different_yearly_payments_are_a_coincidence() -> None:
    payments = {date(2025, 1, 20): "-100", date(2026, 1, 19): "-110.01"}
    assert _upcoming(*_paid("PRLV SEPA MAIF", payments), _YESTERDAY) == ()


_CHANGING = dict(zip(_months(3, 10, 11, 12), ("-40", "-55.20", "-47"), strict=True))


@pytest.mark.parametrize(
    ("label", "is_announced"),
    [
        # Les courses du début du mois ne sont pas un prélèvement.
        ("CARTE LIDL LYON", False),
        ("CARTE CHEZ LULU", False),
        ("VIR MARTIN PAUL", False),
        # Un prélèvement se nomme, et certaines dépenses reviennent toujours.
        ("PRLV SEPA CHEZ LULU", True),
        ("Lastschrift Chez Lulu", True),
        ("DIRECT DEBIT CHEZ LULU", True),
        ("Otsekorraldus Chez Lulu", True),
        ("VIR LOYER", True),
        ("CARTE SPOTIFY", True),
        ("VIR MAIF", True),
        ("VIR IMPOTS", True),
        ("CARTE CANTINE SCOLAIRE", True),
    ],
)
def test_a_changing_amount_is_only_announced_for_a_bill(label: str, is_announced: bool) -> None:
    found = _upcoming(*_paid(label, _CHANGING), _YESTERDAY)
    assert [(due.day, due.amount) for due in found] == [(date(2027, 1, 3), None)] * is_announced


def test_one_line_sorted_by_hand_does_not_make_a_bill() -> None:
    *others, last = _paid("CARTE CHEZ LULU", _CHANGING)
    assert _upcoming(*others, replace(last, choice=Category.SUBSCRIPTIONS), _YESTERDAY) == ()


def test_money_coming_in_is_not_a_due() -> None:
    salary = dict.fromkeys(_months(5, 10, 11, 12), "1800")
    assert _upcoming(*_paid("VIR SALAIRE ACME", salary), _YESTERDAY) == ()


@pytest.mark.parametrize("category", [Category.INTERNAL, Category.CASH])
def test_savings_and_cash_are_never_announced(category: Category) -> None:
    book = ledger(*_paid("PRLV SEPA CHEZ LULU", _months(7, 10, 11, 12)), _YESTERDAY)
    assert len(find_upcoming(book, classify(book), TODAY)) == 1
    assert find_upcoming(book, {each.key: category for each in book.operations}, TODAY) == ()


@pytest.mark.parametrize(
    ("amounts", "announced"),
    [
        # Le prix a changé une fois : c'est le même abonnement. Trois paiements le confirment.
        (("-9.99", "-9.99", "-9.99", "-11.99"), [None]),
        (("-9.99", "-11.99", "-11.99", "-11.99"), [Decimal("11.99")]),
        # À trois achats, un prix qui change est un achat ordinaire. Et deux changements aussi.
        (("-9.99", "-9.99", "-11.99"), []),
        (("-9.99", "-11.99", "-10.49", "-12.99"), []),
    ],
)
def test_a_price_may_change_once(amounts: tuple[str, ...], announced: list[Decimal | None]) -> None:
    days = _months(7, 9, 10, 11, 12)[-len(amounts) :]
    found = _upcoming(*_paid(_MAGAZINE, dict(zip(days, amounts, strict=True))), _YESTERDAY)
    assert [due.amount for due in found] == announced


@pytest.mark.parametrize(("last", "amount"), [("-105", Decimal(105)), ("-105.01", None)])
def test_the_amount_is_announced_when_the_last_three_agree(
    last: str, amount: Decimal | None
) -> None:
    days = _months(7, 9, 10, 11, 12)
    # Celui de septembre est trop ancien pour compter.
    payments = dict(zip(days, ("-60", "-100", "-103", last), strict=True))
    (due,) = _upcoming(*_paid("PRLV SEPA EDF", payments), _YESTERDAY)
    assert due.amount == amount


@pytest.mark.parametrize(
    ("days", "last_known", "expected"),
    [
        # Attendu le 5 novembre, jamais venu, et le compte a servi depuis : c'est fini.
        (_months(5, 8, 9, 10), date(2026, 12, 28), None),
        # Le relevé s'arrête en octobre : on n'en sait rien, la date est reportée.
        (_months(5, 8, 9, 10), date(2026, 10, 20), date(2027, 1, 5)),
        # Il s'arrête quatre jours après la date attendue : un long week-end peut l'expliquer.
        (_months(5, 8, 9, 10), date(2026, 11, 9), date(2027, 1, 5)),
        (_months(5, 8, 9, 10), date(2026, 11, 10), None),
        # Attendu le 19 décembre, il a dix jours de retard ; attendu le 18, onze.
        (_months(19, 9, 10, 11), date(2026, 12, 28), date(2027, 1, 19)),
        (_months(18, 9, 10, 11), date(2026, 12, 28), None),
    ],
)
def test_a_cancelled_subscription_is_forgotten(
    days: list[date], last_known: date, expected: date | None
) -> None:
    other = operation(last_known, "CARTE BOULANGERIE DU PORT", "-2.10")
    found = _upcoming(*_paid(_MAGAZINE, days), other)
    assert [due.day for due in found] == ([] if expected is None else [expected])


def test_another_account_says_nothing_of_a_subscription() -> None:
    elsewhere = operation(date(2026, 12, 28), "VERSEMENT", "50", account="savings")
    (due,) = _upcoming(*_paid(_MAGAZINE, _months(5, 8, 9, 10)), elsewhere)
    assert due.day == date(2027, 1, 5)


def test_a_hidden_due_and_a_nameless_one_stay_silent() -> None:
    payments = _paid(_MAGAZINE, _months(7, 10, 11, 12))
    assert _upcoming(*payments, hidden_dues=("magazine du port",)) == ()
    assert _upcoming(*_paid("PRLV SEPA 1234", _months(7, 10, 11, 12))) == ()
    assert _upcoming(*_paid(_MAGAZINE, _months(7, 10, 11, 12), account="inconnu")) == ()


def test_each_account_has_its_own_payments() -> None:
    dollars = Account("usd", "Compte en dollars", "USD")
    one_in_two = _paid(_MAGAZINE, _months(7, 10, 12))
    others = _paid(_MAGAZINE, _months(7, 9, 11), account="savings")
    assert _upcoming(*one_in_two, *others) == ()
    payments = _paid(_MAGAZINE, _months(7, 10, 11, 12), account="usd")
    (due,) = _upcoming(*payments, accounts=(MAIN, SAVINGS, dollars))
    assert due.currency == "USD"


def test_two_contracts_with_one_company_are_two_dues() -> None:
    home = _paid("PRLV SEPA MAIF 1234", dict.fromkeys(_months(5, 10, 11, 12), "-25"))
    car = _paid("PRLV SEPA MAIF 9876", dict.fromkeys(_months(12, 10, 11, 12), "-40"))
    found = _upcoming(*home, *car, _YESTERDAY)
    assert [(due.key, due.day, due.amount, due.seen) for due in found] == [
        ("maif", date(2027, 1, 5), Decimal(25), 3),
        ("maif", date(2027, 1, 12), Decimal(40), 3),
    ]


def test_the_nearest_comes_first_and_nothing_is_guessed_to_be_the_same() -> None:
    payments = _paid("PRLV SEPA SALLE DE SPORT", _months(7, 10, 11, 12))
    late = _due(date(2027, 1, 20), Repeat.ONCE, "Impôt")
    same = _due(date(2026, 1, 7), Repeat.MONTHLY, "Salle de sport", "5.90")
    found = _upcoming(*payments, _YESTERDAY, dues=(late, same))
    assert [(due.name, due.day, due.is_guessed) for due in found] == [
        ("Salle de sport", date(2027, 1, 7), False),
        ("SALLE DE SPORT", date(2027, 1, 7), True),
        ("Impôt", date(2027, 1, 20), False),
    ]
    assert _upcoming(*payments, days=8) == ()
    assert len(_upcoming(*payments, days=9)) == 1


def test_absurd_dates_do_not_break_anything() -> None:
    last_months = [date(9999, month, 5) for month in (10, 11, 12)]
    assert _upcoming(*_paid(_MAGAZINE, last_months)) == ()
    assert _upcoming(*_paid(_MAGAZINE, [date.min, date(1, 2, 1), date(1, 3, 1)]), _YESTERDAY) == ()
    assert _upcoming(dues=(_due(date.max, Repeat.YEARLY), _due(date.min, Repeat.ONCE))) == ()
    (due,) = _upcoming(dues=(_due(date.min, Repeat.MONTHLY),))
    assert due.day == date(2027, 1, 1)


_ANY_DAY = st.one_of(
    st.dates(), st.integers(min_value=0, max_value=900).map(lambda n: TODAY - timedelta(days=n))
)
_ANY_PAYMENT = st.builds(
    operation,
    _ANY_DAY,
    st.sampled_from(
        ["PRLV SEPA EDF", "PRLV SEPA MAIF", _MAGAZINE, "VIR LIVRET A", "CHEQUE 12", ""]
    ),
    st.sampled_from(["-10", "-10.40", "-25", "0", "25"]),
    st.sampled_from(["main", "savings", "inconnu"]),
)
_ANY_DUE = st.builds(_due, _ANY_DAY, st.sampled_from(Repeat))


@given(
    st.lists(_ANY_PAYMENT, max_size=30),
    st.lists(_ANY_DUE, max_size=4),
    st.integers(min_value=0, max_value=400),
)
@settings(max_examples=200, deadline=None)
def test_whatever_is_known_a_due_is_never_past(
    payments: list[Operation], dues: list[Due], days: int
) -> None:
    found = _upcoming(*payments, days=days, dues=tuple(dues))
    limit = TODAY + timedelta(days=days)
    assert all(TODAY <= due.day <= limit for due in found)
    assert [due.day for due in found] == sorted(due.day for due in found)
    assert all(due.seen >= 2 and due.key for due in found if due.is_guessed)
