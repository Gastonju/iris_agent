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
from modules.finance_tracker.entities.operation import Account, Operation, Period
from modules.finance_tracker.entities.report import SilentAccount, UpcomingDue
from modules.finance_tracker.use_cases.classify import classify
from modules.finance_tracker.use_cases.find_dues import find_silent_accounts, find_upcoming
from modules.finance_tracker.use_cases.report_months import day_in_month, month_number
from tests._finance import MAIN, SAVINGS, TODAY, ledger, operation

_MAGAZINE = "CARTE MAGAZINE DU PORT"
# Le compte a servi hier : ce qui n'a pas été prélevé avant ne le sera plus.
_YESTERDAY = operation(date(2026, 12, 28), "CARTE BOULANGERIE DU PORT", "-2.10")
# Sans solde, seules ses opérations disent jusqu'où il est connu.
_NO_BALANCE = (replace(MAIN, balance=None, balance_day=None), SAVINGS)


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
        # Rien ne le montre encore : attendu, quatre jours au plus.
        (date(2026, 12, 25), Repeat.ONCE, TODAY, date(2026, 12, 25)),
        (date(2026, 12, 24), Repeat.ONCE, TODAY, None),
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
        (date(2020, 12, 25), Repeat.YEARLY, TODAY, date(2026, 12, 25)),
        (date(2020, 12, 24), Repeat.YEARLY, TODAY, None),
        # Le 31 devient le dernier jour d'un mois court, puis redevient le 31.
        (date(2026, 10, 31), Repeat.MONTHLY, date(2026, 11, 5), date(2026, 11, 30)),
        (date(2026, 10, 31), Repeat.MONTHLY, date(2026, 12, 5), date(2026, 12, 31)),
        (date(2026, 10, 31), Repeat.MONTHLY, date(2027, 2, 5), date(2027, 2, 28)),
        (date(2026, 10, 31), Repeat.MONTHLY, date(2027, 3, 5), date(2027, 3, 31)),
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
            key="magazine du port|7|main",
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
        # Attendu le 5 décembre, jamais venu, et le compte a servi depuis : c'est fini.
        (_months(5, 9, 10, 11), date(2026, 12, 28), None),
        # Le relevé s'arrête en novembre : on n'en sait rien, la date est reportée.
        (_months(5, 9, 10, 11), date(2026, 11, 20), date(2027, 1, 5)),
        # Il s'arrête quatre jours après la date attendue : un long week-end peut l'expliquer.
        (_months(5, 9, 10, 11), date(2026, 12, 9), date(2027, 1, 5)),
        (_months(5, 9, 10, 11), date(2026, 12, 10), None),
        # Attendu le 19 décembre, il a dix jours de retard ; attendu le 18, onze.
        (_months(19, 9, 10, 11), date(2026, 12, 28), date(2027, 1, 19)),
        (_months(18, 9, 10, 11), date(2026, 12, 28), None),
        # Plus rien de ce compte depuis 62 jours, puis 63 : Iris n'en sait plus rien.
        (_months(5, 8, 9, 10), date(2026, 10, 28), date(2027, 1, 5)),
        (_months(5, 8, 9, 10), date(2026, 10, 27), None),
    ],
)
def test_a_cancelled_subscription_is_forgotten(
    days: list[date], last_known: date, expected: date | None
) -> None:
    payments = _paid(_MAGAZINE, days)
    other = operation(last_known, "CARTE BOULANGERIE DU PORT", "-2.10")
    # Une opération le dit, ou le dernier jour d'un relevé, ou celui du solde.
    period = Period(date(2026, 8, 1), last_known, None, None)
    by_statement = replace(_NO_BALANCE[0], known=(period,))
    by_balance = replace(MAIN, balance_day=last_known)
    for found in (
        _upcoming(*payments, other, accounts=_NO_BALANCE),
        _upcoming(*payments, accounts=(by_statement,)),
        _upcoming(*payments, accounts=(by_balance,)),
    ):
        assert [due.day for due in found] == ([] if expected is None else [expected])


def test_another_account_says_nothing_of_a_subscription() -> None:
    elsewhere = operation(date(2026, 12, 28), "VERSEMENT", "50", account="savings")
    payments = _paid(_MAGAZINE, _months(5, 9, 10, 11))
    (due,) = _upcoming(*payments, elsewhere, accounts=_NO_BALANCE)
    assert due.day == date(2027, 1, 5)


# Prévu le 26 : en septembre et en décembre 2026, c'est un samedi, payé le lundi 28.
_SATURDAY = [date(2026, 9, 28), date(2026, 10, 26), date(2026, 11, 26)]


@pytest.mark.parametrize(
    ("today", "is_awaited"),
    [(date(2026, 12, day), day <= 30) for day in (26, 27, 28, 29, 30, 31)],
)
def test_a_late_payment_is_awaited_until_it_is_seen(today: date, is_awaited: bool) -> None:
    following = date(2027, 1, 26)
    payments = _paid(_MAGAZINE, _SATURDAY)
    entered = _due(date(2026, 9, 26), Repeat.MONTHLY, amount="5.90")
    for asked in ({}, {"dues": (entered,)}):
        operations = [] if asked else payments
        (due,) = _upcoming(*operations, today=today, **asked)
        assert due.day == (date(2026, 12, 26) if is_awaited else following)
        # Le lundi, le relevé le montre.
        if today >= date(2026, 12, 28):
            paid = operation(date(2026, 12, 28), _MAGAZINE, "-5.90")
            (due,) = _upcoming(*operations, paid, today=today, **asked)
            assert due.day == following


@pytest.mark.parametrize(
    ("label", "amount", "day", "account", "is_shown"),
    [
        # Le même montant, ou le même nom si le prix a changé.
        ("VIR AGENCE DU PORT", "-40", 28, "main", True),
        ("PRLV SEPA CANTINE", "-55", 28, "main", True),
        ("PRLV SEPA CANTINE", "-40", 21, "main", True),
        ("PRLV SEPA CANTINE", "-40", 20, "main", False),
        ("VIR AGENCE DU PORT", "-41", 28, "main", False),
        ("VIR AGENCE DU PORT", "40", 28, "main", False),
        ("PRLV SEPA CANTINE", "-40", 28, "usd", False),
    ],
)
def test_what_shows_that_a_due_entered_by_hand_is_paid(
    label: str, amount: str, day: int, account: str, is_shown: bool
) -> None:
    paid = operation(date(2026, 12, day), label, amount, account)
    accounts = (MAIN, Account("usd", "Compte en dollars", "USD"))
    once = _due(date(2026, 12, 26), Repeat.ONCE, "Cantine", "40")
    assert len(_upcoming(paid, dues=(once,), accounts=accounts)) == (not is_shown)


def test_what_does_not_show_that_a_due_entered_by_hand_is_paid() -> None:
    # Une opération à venir, plus de cinq jours après.
    canteen = _due(date(2026, 12, 26), Repeat.ONCE, "Cantine", "40")
    for day, is_shown in ((date(2026, 12, 31), True), (date(2027, 1, 1), False)):
        to_come = operation(day, "PRLV SEPA CANTINE", "-40")
        assert len(_upcoming(to_come, dues=(canteen,))) == (not is_shown)
    # Deux libellés qui ne nomment personne ne nomment pas la même.
    nameless = operation(date(2026, 12, 28), "VIREMENT", "-12")
    assert len(_upcoming(nameless, dues=(replace(canteen, name="Virement"),))) == 1


@pytest.mark.parametrize(
    ("label", "amount", "day", "typed", "is_shown"),
    [
        # Prévu le 2 janvier, payé le 28 décembre : cinq jours plus tôt.
        ("VIR AGENCE DU PORT", "-40", 28, "40", True),
        ("PRLV SEPA CANTINE DU PORT", "-43", 28, "40", True),
        ("CARTE 28/12 CANTINE DU PORT", "-43", 28, None, True),
        ("PRLV SEPA CANTINE DU PORT", "-40", 27, "40", False),
        # Avant ce jour, un achat du même montant ne prouve rien. Ni un tout autre montant.
        ("CARTE 28/12 AGENCE DU PORT", "-40", 28, "40", False),
        ("PRLV SEPA CANTINE", "-45", 28, "40", False),
    ],
)
def test_what_shows_that_a_due_entered_by_hand_is_paid_in_advance(
    label: str, amount: str, day: int, typed: str | None, is_shown: bool
) -> None:
    paid = operation(date(2026, 12, day), label, amount)
    entered = _due(date(2026, 10, 2), Repeat.MONTHLY, "Cantine", typed)
    (due,) = _upcoming(paid, dues=(entered,))
    assert due.day == (date(2027, 2, 2) if is_shown else date(2027, 1, 2))
    once = _due(date(2027, 1, 2), Repeat.ONCE, "Cantine", typed)
    assert len(_upcoming(paid, dues=(once,))) == (not is_shown)


def test_a_new_price_shows_that_one_of_two_contracts_is_paid() -> None:
    home = _paid("PRLV SEPA MAIF", dict.fromkeys(_months(5, 9, 10, 11, 12), "-25"))
    car = _paid("PRLV SEPA MAIF", dict.fromkeys(_months(14, 9, 10, 11), "-40"))
    dearer = operation(date(2026, 12, 14), "PRLV SEPA MAIF", "-42")
    found = _upcoming(*home, *car, dearer, today=date(2026, 12, 16))
    assert [due.day for due in found] == [date(2027, 1, 5), date(2027, 1, 14)]


def test_paying_one_contract_does_not_pay_the_other() -> None:
    home = _paid("PRLV SEPA MAIF", dict.fromkeys(_months(8, 9, 10, 11, 12), "-25"))
    car = _paid("PRLV SEPA MAIF", dict.fromkeys(_months(10, 9, 10, 11), "-40"))
    for hidden in ((), ("maif|8|main",)):
        first, *others = _upcoming(*home, *car, today=date(2026, 12, 11), hidden_dues=hidden)
        # Le 11, celui du 10 n'est pas encore passé.
        assert (first.day, first.amount) == (date(2026, 12, 10), Decimal(40))
        assert [due.day for due in others] == ([] if hidden else [date(2027, 1, 8)])


def test_a_purchase_at_the_same_place_does_not_pay_a_debit_in_advance() -> None:
    debits = _paid("PRLV SEPA FITNESS PARK", dict.fromkeys(_months(5, 9, 10, 11), "-25"))
    bought = {date(2026, 11, 20): "-12", date(2026, 12, 2): "-9"}
    (due,) = _upcoming(*debits, *_paid("CARTE FITNESS PARK", bought), today=date(2026, 12, 4))
    assert (due.day, due.amount) == (date(2026, 12, 5), Decimal(25))


def test_two_contracts_a_day_apart_may_be_paid_on_the_same_monday() -> None:
    # Prévus le 5 et le 6 : le week-end des 5 et 6 septembre, les deux passent le lundi 7.
    home = [*_months(5, 5, 6, 8), date(2026, 7, 6), date(2026, 9, 7)]
    car = [*_months(6, 5, 7, 8), date(2026, 6, 8), date(2026, 9, 7)]
    found = _upcoming(
        *_paid("PRLV SEPA MAIF", dict.fromkeys(home, "-25")),
        *_paid("PRLV SEPA MAIF", dict.fromkeys(car, "-40")),
        today=date(2026, 9, 10),
    )
    assert [(due.day, due.amount, due.seen) for due in found] == [
        (date(2026, 10, 5), Decimal(25), 5),
        (date(2026, 10, 6), Decimal(40), 5),
    ]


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
        ("maif|5|main", date(2027, 1, 5), Decimal(25), 3),
        ("maif|12|main", date(2027, 1, 12), Decimal(40), 3),
    ]
    # Cacher l'un laisse l'autre.
    for hidden, left in zip(found, reversed(found), strict=True):
        assert _upcoming(*home, *car, _YESTERDAY, hidden_dues=(hidden.key,)) == (left,)


@pytest.mark.parametrize(
    ("contracts", "left"),
    [
        # Un autre prix, ou un jour qui bouge un peu : c'est le même contrat.
        ({12: "-42"}, []),
        ({15: "-40"}, []),
        ({9: "-40"}, []),
        ({16: "-40"}, [16]),
        # Le plus proche seulement.
        ({10: "-25", 12: "-40"}, [10]),
        ({11: "-25", 14: "-40"}, [14]),
    ],
)
def test_a_hidden_contract_stays_hidden_and_no_other(
    contracts: Mapping[int, str], left: list[int]
) -> None:
    payments = [
        each
        for day, amount in contracts.items()
        for each in _paid("PRLV SEPA MAIF", dict.fromkeys(_months(day, 9, 10, 11, 12), amount))
    ]
    found = _upcoming(*payments, _YESTERDAY, hidden_dues=("maif|12|main",))
    assert [due.day.day for due in found] == left
    # Le même marchand, le même jour, sur un autre compte : un autre contrat.
    assert len(_upcoming(*payments, hidden_dues=("maif|12|savings",))) == len(contracts)


def test_a_contract_hidden_then_cancelled_does_not_hide_its_neighbour() -> None:
    ended = _paid("PRLV SEPA MAIF", dict.fromkeys(_months(5, 5, 6, 7, 8), "-25"))
    goes_on = _paid("PRLV SEPA MAIF", dict.fromkeys(_months(8, 8, 9, 10, 11, 12), "-40"))
    (due,) = _upcoming(*ended, *goes_on, _YESTERDAY, hidden_dues=("maif|5|main",))
    assert (due.key, due.day) == ("maif|8|main", date(2027, 1, 8))
    # Jamais payés le même mois : c'est un seul contrat, dont le jour a changé.
    moved = goes_on[1:]
    assert _upcoming(*ended, *moved, _YESTERDAY, hidden_dues=("maif|5|main",)) == ()


def test_a_hidden_contract_may_fall_at_the_end_of_the_month() -> None:
    payments = _paid(_MAGAZINE, _months(1, 9, 10, 11, 12))
    assert len(_upcoming(*payments, _YESTERDAY)) == 1
    assert _upcoming(*payments, _YESTERDAY, hidden_dues=("magazine du port|30|main",)) == ()


_GYM = _paid("PRLV SEPA SALLE DE SPORT", dict.fromkeys(_months(7, 10, 11, 12), "-29.90"))
_POWER = _paid(
    "PRLV SEPA EDF", dict(zip(_months(7, 10, 11, 12), ("-40", "-55", "-47"), strict=True))
)
_HEALTH = _paid("PRLV SEPA MUTUELLE D ASSURANCE", dict.fromkeys(_months(7, 10, 11, 12), "-40"))


@pytest.mark.parametrize(
    ("payments", "day", "name", "amount", "currency", "is_one"),
    [
        (_GYM, 7, "Fitness", "29.90", "EUR", True),
        # Cinq jours au plus, avant ou après.
        (_GYM, 2, "Fitness", "29.90", "EUR", True),
        (_GYM, 1, "Fitness", "29.90", "EUR", False),
        (_GYM, 12, "Fitness", "29.90", "EUR", True),
        (_GYM, 13, "Fitness", "29.90", "EUR", False),
        (_GYM, 7, "Salle de sport", "29.90", "USD", False),
        # À 10 % près, il faut un mot en commun, et qui dise quelque chose.
        (_GYM, 7, "Mon sport", "30", "EUR", True),
        (_GYM, 7, "Mon sport", "32.89", "EUR", True),
        (_GYM, 7, "Mon sport", "32.90", "EUR", False),
        (_GYM, 7, "Mon sport", "27.19", "EUR", True),
        (_GYM, 7, "Mon sport", "27.18", "EUR", False),
        (_GYM, 7, "Fitness", "30", "EUR", False),
        (_GYM, 7, "Maison de vacances", "30", "EUR", False),
        # Sans montant d'un côté, il faut tous les mots de l'autre.
        (_GYM, 7, "Salle de sport", None, "EUR", True),
        (_GYM, 7, "Sport", None, "EUR", True),
        (_GYM, 7, "Mon sport", None, "EUR", False),
        (_GYM, 7, "Fitness", None, "EUR", False),
        (_GYM, 7, "Prélèvement", None, "EUR", False),
        (_POWER, 7, "Edf", "50", "EUR", True),
        (_POWER, 7, "Compteur EDF", "50", "EUR", True),
        (_POWER, 7, "Électricité", "50", "EUR", False),
        # Deux montants inconnus ne sont pas le même. Une lettre seule n'est pas un mot.
        (_POWER, 7, "Cantine", None, "EUR", False),
        (_HEALTH, 7, "Facture d'eau", "42", "EUR", False),
        (_HEALTH, 7, "Mutuelle", "42", "EUR", True),
    ],
)
def test_a_payment_entered_and_seen_is_counted_once(
    payments: list[Operation],
    day: int,
    name: str,
    amount: str | None,
    currency: str,
    is_one: bool,
) -> None:
    entered = replace(_due(date(2026, 3, day), Repeat.MONTHLY, name, amount), currency=currency)
    found = _upcoming(*payments, _YESTERDAY, dues=(entered,))
    assert len(found) == (1 if is_one else 2)
    (due,) = (due for due in found if not due.is_guessed)
    assert (due.name, due.day) == (name, date(2027, 1, day))


def test_the_amount_seen_completes_the_one_not_typed() -> None:
    entered = _due(date(2026, 3, 7), Repeat.MONTHLY, "Salle de sport", None)
    (due,) = _upcoming(*_GYM, _YESTERDAY, dues=(entered,))
    assert (due.key, due.amount) == ("d1", Decimal("29.90"))


def test_a_payment_seen_a_little_earlier_answers_the_due_of_this_month() -> None:
    # Prélevé le 1er janvier, noté pour le 3 : le 2, seul celui de février reste à payer.
    rent = _paid("VIR LOYER", dict.fromkeys([*_months(1, 10, 12), date(2027, 1, 1)], "-690"))
    rent.append(operation(date(2026, 11, 2), "VIR LOYER", "-690"))
    entered = _due(date(2026, 3, 3), Repeat.MONTHLY, "Loyer", "690")
    (due,) = _upcoming(*rent, today=date(2027, 1, 2), dues=(entered,))
    assert (due.is_guessed, due.day) == (False, date(2027, 2, 3))


def test_a_due_entered_by_hand_answers_for_one_payment_the_closest() -> None:
    first = _paid("PRLV SEPA MAIF", dict.fromkeys(_months(3, 10, 11, 12), "-25"))
    second = _paid("PRLV SEPA MACIF", dict.fromkeys(_months(7, 10, 11, 12), "-25"))
    entered = _due(date(2026, 3, 6), Repeat.MONTHLY, "Assurance", "25")
    found = _upcoming(*first, *second, _YESTERDAY, dues=(entered,))
    assert [due.name for due in found] == ["MAIF", "Assurance"]
    both = (entered, replace(entered, key="d2", name="Auto"))
    assert len(_upcoming(*first, *second, _YESTERDAY, dues=both)) == 2


def test_a_due_entered_by_hand_answers_first_for_the_very_same_amount() -> None:
    near = _paid("PRLV SEPA MAIF", dict.fromkeys(_months(5, 10, 11, 12), "-38"))
    same = _paid("PRLV SEPA MAIF", dict.fromkeys(_months(8, 10, 11, 12), "-40"))
    entered = _due(date(2026, 3, 6), Repeat.MONTHLY, "Maif auto", "40")
    found = _upcoming(*near, *same, _YESTERDAY, dues=(entered,))
    assert [(due.name, due.amount) for due in found] == [
        ("MAIF", Decimal(38)),
        ("Maif auto", Decimal(40)),
    ]


def test_a_due_too_far_to_be_shown_hides_nothing() -> None:
    # Vu pour le 7 janvier, noté pour le 10 : à neuf jours, seul le premier se montre.
    entered = _due(date(2026, 3, 10), Repeat.MONTHLY, "Fitness", "29.90")
    (due,) = _upcoming(*_GYM, _YESTERDAY, dues=(entered,), days=9)
    assert (due.is_guessed, due.day) == (True, date(2027, 1, 7))


def test_the_nearest_comes_first() -> None:
    late = _due(date(2027, 1, 20), Repeat.ONCE, "Impôt")
    early = _due(date(2026, 1, 2), Repeat.MONTHLY, "Cantine", "40")
    found = _upcoming(*_GYM, _YESTERDAY, dues=(late, early))
    assert [due.name for due in found] == ["Cantine", "SALLE DE SPORT", "Impôt"]
    assert _upcoming(*_GYM, days=8) == ()
    assert len(_upcoming(*_GYM, days=9)) == 1


_RENT = _paid("VIR LOYER", dict.fromkeys(_months(5, 8, 9, 10), "-650"))


def _silent(
    last: date, *operations: Operation, balance: str | None = "310", **changes: object
) -> tuple[SilentAccount, ...]:
    """Ce qu'Iris en dit, si l'on ne sait plus rien du compte courant après ce jour."""
    known = Period(date(2025, 1, 1), last, None, None)
    amount = None if balance is None else Decimal(balance)
    account = replace(MAIN, balance=amount, balance_day=None, known=(known,))
    book = ledger(*operations, accounts=(account, SAVINGS), **changes)
    return find_silent_accounts(book, classify(book), TODAY)


@pytest.mark.parametrize(
    ("last", "is_told"),
    # 62 jours avant le 29 décembre, puis 63.
    [(date(2026, 10, 28), False), (date(2026, 10, 27), True), (date(2026, 10, 9), True)],
)
def test_an_account_without_news_is_named_instead_of_its_debits(last: date, is_told: bool) -> None:
    told = (SilentAccount("Compte courant", last),) if is_told else ()
    power = _paid("PRLV SEPA EDF", _months(8, 8, 9, 10))
    assert _silent(last, *_RENT, *power) == told
    assert _silent(last, *_RENT, balance=None) == told
    # À zéro, il est sans doute fermé ; et rien ne revenait, ou la personne l'a caché.
    assert _silent(last, *_RENT, balance="0") == ()
    assert _silent(last, *_RENT[1:]) == ()
    assert _silent(last, *_RENT, hidden_dues=("loyer|5|main",)) == ()


@pytest.mark.parametrize(("last", "is_told"), [(29, True), (28, False)])
def test_an_account_without_news_for_a_year_is_closed(last: int, is_told: bool) -> None:
    rent = _paid("VIR LOYER", [date(2025, month, 5) for month in (10, 11, 12)])
    assert len(_silent(date(2025, 12, last), *rent)) == is_told


@pytest.mark.parametrize(("last", "is_told"), [(15, True), (16, False)])
def test_a_debit_that_had_stopped_before_is_not_missing(last: int, is_told: bool) -> None:
    # Attendu le 5 octobre : dix jours plus tard, il l'était encore.
    rent = _paid("VIR LOYER", _months(5, 7, 8, 9))
    assert len(_silent(date(2026, 10, last), *rent)) == is_told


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
def test_whatever_is_known_a_due_is_never_long_past(
    payments: list[Operation], dues: list[Due], days: int
) -> None:
    found = _upcoming(*payments, days=days, dues=tuple(dues))
    limit = TODAY + timedelta(days=days)
    assert all(TODAY - timedelta(days=4) <= due.day <= limit for due in found)
    assert [due.day for due in found] == sorted(due.day for due in found)
    assert all(due.seen >= 2 and due.key for due in found if due.is_guessed)
