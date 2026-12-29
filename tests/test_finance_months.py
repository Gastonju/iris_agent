"""Le bilan d'un mois et l'historique. Chaque total attendu est calculé à la main, à côté."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from modules.finance_tracker.entities.category import CHOICES, Category
from modules.finance_tracker.entities.ledger import Budget, Ledger
from modules.finance_tracker.entities.operation import Account, Operation
from modules.finance_tracker.entities.report import CategoryTotal, MonthReport, MonthTotal
from modules.finance_tracker.use_cases.classify import classify
from modules.finance_tracker.use_cases.report_months import (
    day_in_month,
    list_months,
    month_number,
    report_month,
    total_months,
)
from tests._finance import MAIN, SAVINGS, TODAY, ledger, operation

_DECEMBER = date(2026, 12, 1)
_NOVEMBER = date(2026, 11, 1)
_DOLLARS = Account("usd", "Compte en dollars", "USD")
_ACCOUNTS = (MAIN, SAVINGS, _DOLLARS)


def _euros(category: Category, amount: str) -> Budget:
    return Budget(category, "EUR", Decimal(amount))


def _total(category: Category, spent: str, budget: str | None = None) -> CategoryTotal:
    return CategoryTotal(category, Decimal(spent), None if budget is None else Decimal(budget))


def _report(
    book: Ledger,
    categories: Mapping[str, Category] | None = None,
    month: date = _DECEMBER,
    currency: str = "EUR",
    today: date = TODAY,
) -> MonthReport:
    return report_month(book, categories or {}, month, currency, today)


def test_a_month_is_added_up_by_hand() -> None:
    book = ledger(
        operation(date(2026, 11, 30), "Novembre", "-999", key="before"),
        operation(date(2026, 12, 1), "Salaire", "1800", key="salary"),
        operation(date(2026, 12, 2), "Loyer", "-650", key="rent"),
        operation(date(2026, 12, 3), "Courses", "-45.30", key="food1"),
        operation(date(2026, 12, 10), "Courses", "-54.70", key="food2"),
        operation(date(2026, 12, 12), "Pull", "-25", key="jumper"),
        operation(date(2026, 12, 14), "Manteau de novembre rendu", "80", key="coat"),
        operation(date(2026, 12, 15), "Chez Lulu", "-12.40", key="unknown"),
        operation(date(2026, 12, 16), "Paul", "20", key="friend"),
        operation(date(2026, 12, 18), "Vers le livret", "-200", key="out"),
        operation(date(2026, 12, 18), "Du compte", "200", account="savings", key="back"),
        operation(date(2026, 12, 31), "Train", "-19.90", key="train"),
        operation(date(2027, 1, 1), "Janvier", "-999", key="after"),
        budgets=(_euros(Category.GROCERIES, "99.99"), _euros(Category.OUTINGS, "50")),
    )
    categories = {
        "before": Category.HOUSING,
        "salary": Category.INCOME,
        "rent": Category.HOUSING,
        "food1": Category.GROCERIES,
        "food2": Category.GROCERIES,
        "jumper": Category.SHOPPING,
        "coat": Category.SHOPPING,
        "unknown": Category.TO_SORT,
        "friend": Category.TO_SORT,
        "out": Category.INTERNAL,
        "back": Category.INTERNAL,
        "train": Category.TRANSPORT,
        "after": Category.HOUSING,
    }
    report = _report(book, categories)
    assert report.month == _DECEMBER
    # 1 800 + 20 reçus de Paul.
    assert report.income == Decimal("1820.00")
    # 650 + 45,30 + 54,70 + 25 - 80 + 12,40 + 19,90.
    assert report.spent == Decimal("727.30")
    assert report.totals == (
        _total(Category.HOUSING, "650"),
        _total(Category.GROCERIES, "100.00", "99.99"),
        _total(Category.TRANSPORT, "19.90"),
        _total(Category.TO_SORT, "12.40"),
        # Un budget sans dépense est montré quand même.
        _total(Category.OUTINGS, "0", "50"),
        # 25 - 80 : le remboursement est plus grand que la dépense.
        _total(Category.SHOPPING, "-55"),
    )
    # Le budget des courses est dépassé d'un centime, et lui seul.
    excesses = {total.category: total.excess for total in report.totals if total.excess}
    assert excesses == {Category.GROCERIES: Decimal("0.01")}
    # Chez Lulu et Paul : ce qui est reçu est à classer aussi.
    assert report.unsorted == 2


def test_an_empty_month_only_shows_its_budgets() -> None:
    budgets = (
        _euros(Category.GROCERIES, "250"),
        Budget(Category.TRAVEL, "USD", Decimal(90)),
        # On ne dépense ni un revenu, ni ce qui reste à classer.
        _euros(Category.INCOME, "10"),
        _euros(Category.TO_SORT, "10"),
    )
    report = _report(ledger(budgets=budgets))
    assert (report.income, report.spent, report.unsorted) == (0, 0, 0)
    assert report.totals == (_total(Category.GROCERIES, "0", "250"),)
    assert _report(Ledger()).totals == ()


def test_equal_totals_always_come_in_the_same_order() -> None:
    spent = {"a": Category.TAXES, "b": Category.TRANSPORT, "c": Category.GROCERIES}
    book = ledger(*[operation(TODAY, "Une dépense", "-10", key=key) for key in spent])
    shown = [total.category for total in _report(book, spent).totals]
    assert shown == [Category.GROCERIES, Category.TRANSPORT, Category.TAXES]


def test_a_card_checked_for_nothing_spends_nothing() -> None:
    report = _report(ledger(operation(TODAY, "CARTE CHEZ LULU", "0.00")))
    assert (report.income, report.spent, report.totals, report.unsorted) == (0, 0, (), 1)


def test_a_negative_income_is_not_a_spending() -> None:
    # Un trop-perçu de salaire rendu : la personne l'a classé en revenu.
    book = ledger(
        operation(TODAY, "Salaire", "1800", key="salary"),
        operation(TODAY, "Trop-perçu", "-150", key="back"),
    )
    report = _report(book, {"salary": Category.INCOME, "back": Category.INCOME})
    assert (report.income, report.spent, report.totals) == (Decimal(1650), 0, ())


def test_currencies_never_mix() -> None:
    book = ledger(
        operation(TODAY, "Courses", "-10", key="euros"),
        operation(TODAY, "Courses", "-7.5", account="usd", key="dollars"),
        operation(TODAY, "Courses", "-3", account="inconnu", key="nowhere"),
        accounts=_ACCOUNTS,
        budgets=(_euros(Category.GROCERIES, "20"), Budget(Category.GROCERIES, "USD", Decimal(5))),
    )
    categories = dict.fromkeys(("euros", "dollars", "nowhere"), Category.GROCERIES)
    assert _report(book, categories).totals == (_total(Category.GROCERIES, "10", "20"),)
    dollars = _report(book, categories, currency="USD")
    assert dollars.totals == (_total(Category.GROCERIES, "7.5", "5"),)
    assert dollars.totals[0].excess == Decimal("2.5")
    assert _report(book, categories, currency="GBP").totals == ()


def test_any_day_names_its_month() -> None:
    book = ledger(operation(date(2026, 12, 31), "Dernier jour", "-10"))
    assert _report(book, month=date(2026, 12, 17)) == _report(book, month=_DECEMBER)
    assert _report(book, month=date(2027, 1, 1)).spent == 0


@pytest.mark.parametrize(
    ("today", "last", "balance_day", "until"),
    [
        # Le mois n'est pas fini.
        (date(2026, 12, 29), date(2026, 12, 20), None, date(2026, 12, 20)),
        (date(2026, 12, 29), date(2026, 12, 20), date(2026, 12, 28), date(2026, 12, 28)),
        (date(2026, 12, 31), date(2026, 12, 31), None, date(2026, 12, 31)),
        # Il est fini, mais le relevé s'arrête avant.
        (date(2027, 1, 9), date(2026, 12, 20), None, date(2026, 12, 20)),
        (date(2027, 1, 9), date(2026, 12, 20), date(2026, 12, 30), date(2026, 12, 30)),
        # Il est complet : une opération plus tard, ou un solde, le prouve.
        (date(2027, 1, 9), date(2026, 12, 31), None, None),
        (date(2027, 1, 9), date(2027, 1, 4), None, None),
        (date(2027, 1, 9), date(2026, 12, 20), date(2026, 12, 31), None),
    ],
)
def test_a_month_says_until_when_it_is_known(
    today: date, last: date, balance_day: date | None, until: date | None
) -> None:
    account = replace(MAIN, balance_day=balance_day)
    lines = [operation(day, "Courses", "-10") for day in (date(2026, 12, 2), last)]
    assert _report(ledger(*lines, accounts=(account,)), today=today).until == until


def test_every_account_in_use_must_reach_the_end_of_the_month() -> None:
    later = date(2027, 1, 9)
    main = operation(date(2027, 1, 4), "Courses", "-10")
    this_month = operation(date(2026, 12, 11), "Livret", "5", account="savings")
    last_month = operation(date(2026, 11, 11), "Livret", "5", account="savings")
    long_ago = operation(date(2026, 10, 11), "Livret", "5", account="savings")
    assert _report(ledger(main, this_month), today=later).until == date(2026, 12, 11)
    # Son relevé de décembre manque : tout n'est connu que jusqu'à sa dernière opération.
    assert _report(ledger(main, last_month), today=later).until == date(2026, 11, 11)
    # Il ne sert plus depuis deux mois : il n'empêche rien.
    assert _report(ledger(main, long_ago), today=later).until is None
    # Un compte dans une autre devise non plus.
    dollars = operation(date(2026, 12, 2), "Livre", "-5", account="usd")
    assert _report(ledger(main, dollars, accounts=_ACCOUNTS), today=later).until is None


def test_a_quiet_account_does_not_hold_the_month_back() -> None:
    today = date(2026, 12, 29)
    main = [operation(date(2026, 12, day), "Courses", "-10") for day in (3, 12, 27)]
    savings = [
        operation(date(2026, month, 15), "Livret", "5", account="savings") for month in (11, 12)
    ]
    assert MAIN.balance_day == date(2026, 12, 28)
    assert _report(ledger(*main, *savings), today=today).until == MAIN.balance_day
    # Un deuxième compte de tous les jours, lui, doit donner son relevé.
    joint = [
        operation(date(2026, 11, day), "Courses", "-5", account="savings") for day in (3, 9, 20)
    ]
    assert _report(ledger(*main, *joint), today=today).until == date(2026, 11, 20)


@pytest.mark.parametrize(
    ("before", "during", "after", "missing"),
    [(3, 0, 3, ("Livret",)), (2, 0, 3, ()), (3, 0, 2, ()), (3, 1, 3, ()), (0, 0, 3, ())],
)
def test_a_missing_statement_is_noticed(
    before: int, during: int, after: int, missing: tuple[str, ...]
) -> None:
    lines = [
        operation(date(year, month, 10 + n), "Livret", "5", account="savings")
        for (year, month), count in (((2026, 11), before), ((2026, 12), during), ((2027, 1), after))
        for n in range(count)
    ]
    book = ledger(operation(TODAY, "Courses", "-10"), *lines, accounts=_ACCOUNTS)
    assert _report(book, today=date(2027, 2, 1)).missing == missing
    assert _report(book, currency="USD", today=date(2027, 2, 1)).missing == ()


def test_months_follow_each_other_without_a_gap() -> None:
    book = ledger(
        operation(date(2027, 2, 28), "Courses", "-10"),
        operation(date(2026, 11, 30), "Courses", "-10"),
        operation(date(2020, 5, 5), "Livre", "-5", account="usd"),
        accounts=_ACCOUNTS,
    )
    months = (_NOVEMBER, _DECEMBER, date(2027, 1, 1), date(2027, 2, 1))
    assert list_months(book, "EUR") == months
    assert list_months(book, "USD") == (date(2020, 5, 1),)
    assert list_months(book, "GBP") == list_months(Ledger(), "EUR") == ()


def test_history_holds_twelve_months_at_most_and_ends_with_the_one_asked() -> None:
    # 1 € en octobre 2025, 2 € en novembre… 15 € en décembre 2026.
    lines = [
        operation(day_in_month(month_number(date(2025, 10, 1)) + n, 31), "Courses", str(-1 - n))
        for n in range(15)
    ]
    book = ledger(*lines, operation(date(2026, 12, 3), "Paul", "40"))
    history = total_months(book, {}, "EUR", TODAY)
    assert [month.month for month in history] == [date(2026, number, 1) for number in range(1, 13)]
    assert [month.spent for month in history] == [Decimal(n) for n in range(4, 16)]
    assert history[-1] == MonthTotal(_DECEMBER, Decimal(40), Decimal(15))
    assert history[-2].income == 0

    early = total_months(book, {}, "EUR", date(2025, 12, 5))
    assert [month.spent for month in early] == [Decimal(1), Decimal(2), Decimal(3)]
    assert total_months(book, {}, "EUR", date(2025, 9, 30)) == ()
    assert total_months(Ledger(), {}, "EUR", TODAY) == ()


def test_history_shows_months_without_any_operation() -> None:
    book = ledger(operation(date(2026, 10, 5), "Courses", "-10"))
    history = total_months(book, {}, "EUR", TODAY)
    assert [month.spent for month in history] == [Decimal(10), Decimal(0), Decimal(0)]


def test_a_day_too_late_for_its_month_is_the_last() -> None:
    january = month_number(date(2027, 1, 1))
    assert january == month_number(date(2026, 12, 31)) + 1
    assert day_in_month(january, 31) == date(2027, 1, 31)
    assert day_in_month(january + 1, 31) == date(2027, 2, 28)
    assert day_in_month(month_number(date(2028, 2, 1)), 30) == date(2028, 2, 29)
    # Une date absurde dans un relevé ne fait rien tomber.
    assert day_in_month(month_number(date.max) + 5, 31) == date.max
    assert day_in_month(month_number(date.min) - 5, 1) == date.min
    assert _report(ledger(operation(date.max, "Erreur", "-1")), month=date.max).spent == 1
    assert _report(ledger(operation(date.min, "Erreur", "-1")), month=date.min).spent == 1


_LINE = st.tuples(
    st.integers(min_value=0, max_value=150),
    st.integers(min_value=-(10**11), max_value=10**11).map(lambda cents: Decimal(cents).scaleb(-2)),
    st.sampled_from(["main", "savings", "usd", "inconnu"]),
    st.sampled_from(["CARTE LIDL", "VIR DURAND ANNE", "CHEZ LULU", "VIR SALAIRE", "CHEQUE 12"]),
    st.sampled_from([None, None, None, *CHOICES]),
)
_PLAN = st.builds(
    Budget,
    st.sampled_from(Category),
    st.sampled_from(["EUR", "USD"]),
    st.integers(min_value=0, max_value=10**6).map(Decimal),
)


@given(st.lists(_LINE, max_size=40), st.lists(_PLAN, max_size=6))
@settings(max_examples=150, deadline=None)
def test_every_operation_counts_exactly_once(
    lines: list[tuple[int, Decimal, str, str, Category | None]], plans: list[Budget]
) -> None:
    operations = [
        Operation(str(n), account, date(2026, 9, 14) + timedelta(days), label, amount, choice)
        for n, (days, amount, account, label, choice) in enumerate(lines)
    ]
    book = ledger(*operations, accounts=_ACCOUNTS, budgets=tuple(plans))
    categories = classify(book)
    assert categories.keys() == {each.key for each in operations}
    for currency, accounts in (("EUR", {"main", "savings"}), ("USD", {"usd"})):
        counted = [
            each
            for each in operations
            if each.account in accounts and categories[each.key] is not Category.INTERNAL
        ]
        months = list_months(book, currency)
        for month in months:
            report = _report(book, categories, month, currency)
            here = [each for each in counted if each.day.replace(day=1) == month]
            assert report.income - report.spent == sum(each.amount for each in here)
            assert report.spent == sum(total.spent for total in report.totals)
            spent = [total.spent for total in report.totals]
            assert spent == sorted(spent, reverse=True)
            assert len({total.category for total in report.totals}) == len(spent)
            unsorted = [each for each in here if categories[each.key] is Category.TO_SORT]
            assert report.unsorted == len(unsorted)
            last = total_months(book, categories, currency, month)[-1]
            assert last == MonthTotal(month, report.income, report.spent)
        history = total_months(book, categories, currency, date(2027, 2, 28))
        balance = sum(month.income - month.spent for month in history)
        assert balance == sum(each.amount for each in counted)
