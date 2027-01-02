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
from modules.finance_tracker.entities.operation import Account, Operation, Period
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


def _daily(first: str, last: str, account: str = "main", every: int = 1) -> list[Operation]:
    """Un achat de 10 € par jour, ou tous les `every` jours, de l'un à l'autre."""
    start, end = date.fromisoformat(first), date.fromisoformat(last)
    days = range(0, (end - start).days + 1, every)
    return [operation(start + timedelta(n), "Courses", "-10", account=account) for n in days]


def _known(account: Account, *periods: tuple[str, str]) -> Account:
    """Ce compte, dont les relevés couvrent ces jours et n'écrivent aucun solde."""
    days = [Period(date.fromisoformat(first), date.fromisoformat(last)) for first, last in periods]
    return replace(account, balance=None, balance_day=None, known=tuple(days))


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


@pytest.mark.parametrize(
    ("amounts", "income", "spent"),
    [
        (("-80", "80"), "0", "0"),
        (("-80", "30"), "0", "50"),
        # Rendu plus que payé : la différence est de l'argent reçu.
        (("-80", "100"), "20", "0"),
    ],
)
def test_a_refund_from_a_merchant_to_sort_is_deducted(
    amounts: tuple[str, str], income: str, spent: str
) -> None:
    labels = ("CARTE 03/12 ZORGLUB SARL", "AVOIR CARTE 10/12 ZORGLUB SARL")
    lines = [operation(TODAY, *line) for line in zip(labels, amounts, strict=True)]
    report = _report(ledger(*lines))
    assert (report.income, report.spent) == (Decimal(income), Decimal(spent))
    assert report.totals == ((_total(Category.TO_SORT, spent),) if report.spent else ())
    assert report.unsorted == 2


@pytest.mark.parametrize(
    ("amounts", "found"),
    [
        # Rendu le mois d'après : ce n'est pas un revenu.
        (("-80", "80", "0"), [("0", "80"), ("0", "-80"), ("0", "0")]),
        # En deux fois.
        (("-80", "30", "50"), [("0", "80"), ("0", "-30"), ("0", "-50")]),
        # Deux mois plus tard.
        (("-80", "0", "80"), [("0", "80"), ("0", "0"), ("0", "-80")]),
        # Tout est déjà rendu : la suite est de l'argent reçu.
        (("-80", "100", "50"), [("0", "80"), ("20", "-80"), ("50", "0")]),
        # Un client remboursé une fois, qui paie ensuite.
        (("-50", "2000", "900"), [("0", "50"), ("1950", "-50"), ("900", "0")]),
        # Reçu avant le premier achat : ce n'est pas un remboursement.
        (("50", "-80", "80"), [("50", "0"), ("0", "80"), ("0", "-80")]),
    ],
)
def test_a_refund_from_a_merchant_to_sort_may_come_months_later(
    amounts: tuple[str, ...], found: list[tuple[str, str]]
) -> None:
    months = (date(2026, 10, 1), _NOVEMBER, _DECEMBER)
    book = ledger(
        *[
            operation(month.replace(day=20), f"CARTE 19/{month:%m} ZORGLUB SARL", amount)
            for month, amount in zip(months, amounts, strict=True)
        ]
    )
    expected = [(Decimal(income), Decimal(spent)) for income, spent in found]
    # Un vieux relevé s'importe parfois après un plus récent.
    for each in (book, replace(book, operations=book.operations[::-1])):
        reports = [_report(each, month=month) for month in months]
        assert [(report.income, report.spent) for report in reports] == expected
        history = total_months(each, {}, "EUR", TODAY, TODAY)
        assert [(month.income, month.spent) for month in history] == expected


def test_unknown_money_from_someone_else_is_received() -> None:
    book = ledger(
        operation(date(2026, 12, 4), "CARTE 04/12 QUINCAILLERIE BONVIS", "-80"),
        operation(date(2026, 12, 5), "VIR DURAND ANNE", "80"),
        # Deux libellés qui ne nomment personne ne se ressemblent pas.
        operation(date(2026, 12, 6), "CARTE 06/12", "-9"),
        operation(date(2026, 12, 7), "VIREMENT", "9"),
    )
    report = _report(book)
    assert (report.income, report.spent) == (Decimal(89), Decimal(89))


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


@pytest.mark.parametrize(
    ("first", "since"),
    [
        ("2026-11-01", None),
        ("2026-11-02", date(2026, 11, 2)),
        ("2026-11-18", date(2026, 11, 18)),
    ],
)
@pytest.mark.parametrize("has_period", [True, False])
def test_a_first_month_says_since_when_it_is_known(
    first: str, since: date | None, has_period: bool
) -> None:
    account = _known(MAIN, (first, "2026-12-29")) if has_period else MAIN
    book = ledger(*_daily(first, "2026-12-29"), accounts=(account,))
    november = _report(book, month=_NOVEMBER)
    assert (november.since, november.until, november.missing) == (since, None, ())
    assert november.is_complete is (since is None)
    assert _report(book, month=_DECEMBER).since is None


def test_a_statement_that_says_its_first_day_is_believed() -> None:
    account = _known(MAIN, ("2026-11-01", "2026-12-29"))
    book = ledger(*_daily("2026-11-18", "2026-12-29"), accounts=(account,))
    assert _report(book, month=_NOVEMBER).is_complete


@pytest.mark.parametrize(
    ("first", "opening", "every", "missing_until"),
    [
        ("2026-11-18", None, 1, _NOVEMBER),
        ("2026-11-18", "350", 1, _NOVEMBER),
        ("2026-11-18", "-20", 1, _NOVEMBER),
        # Il vient d'être ouvert : il n'y avait rien avant.
        ("2026-11-18", "0", 1, None),
        # Son relevé de novembre est sans doute entier, mais pas celui d'octobre.
        ("2026-11-04", None, 1, date(2026, 10, 1)),
        ("2026-11-05", None, 1, _NOVEMBER),
        # Il sert trop peu pour empêcher un mois d'être complet.
        ("2026-11-18", None, 20, None),
    ],
)
def test_an_account_that_starts_after_the_others_is_missing(
    first: str, opening: str | None, every: int, missing_until: date | None
) -> None:
    period = Period(date.fromisoformat(first), TODAY, None if opening is None else Decimal(opening))
    lines = [
        *_daily("2026-09-01", "2026-12-29"),
        *_daily(first, "2026-12-29", "savings", every),
    ]
    book = ledger(*lines, accounts=(MAIN, replace(SAVINGS, known=(period,))))
    for month in (date(2026, 9, 1), date(2026, 10, 1), _NOVEMBER, _DECEMBER):
        is_missing = missing_until is not None and month <= missing_until
        report = _report(book, month=month)
        assert (report.since, report.missing) == (None, ("Livret",) if is_missing else ())


@pytest.mark.parametrize(
    ("balance", "months"),
    # Vide, ou sans solde connu, il est tenu pour fermé après trois mois ; sinon, après un an.
    [(None, 3), ("0", 3), ("1200", 12), ("-35", 12)],
)
def test_an_account_whose_statements_stop_is_missing_for_a_while(
    balance: str | None, months: int
) -> None:
    left = None if balance is None else Decimal(balance)
    main = replace(MAIN, balance=left, balance_day=None)
    lines = [
        *_daily("2026-08-01", "2026-09-15"),
        *_daily("2026-08-01", "2027-11-30", "savings"),
    ]
    book, today = ledger(*lines, accounts=(main, SAVINGS)), date(2027, 12, 9)
    found = [
        _report(book, month=day_in_month(month_number(date(2026, 8, 1)) + rank, 1), today=today)
        for rank in range(16)
    ]
    assert [report.until for report in found] == [None, date(2026, 9, 15), *[None] * 14]
    # D'octobre 2026 à novembre 2027.
    expected = [("Compte courant",)] * months + [()] * (14 - months)
    assert [report.missing for report in found] == [(), (), *expected]


def test_the_last_known_day_is_always_in_the_month() -> None:
    main = operation(date(2027, 1, 4), "Courses", "-10")
    for day, until, missing in (
        (date(2026, 12, 11), date(2026, 12, 11), ()),
        # Son relevé de décembre manque.
        (date(2026, 11, 11), None, ("Livret",)),
        # Il ne sert plus depuis quatre mois : il n'empêche rien.
        (date(2026, 8, 11), None, ()),
    ):
        book = ledger(main, operation(day, "Livret", "5", account="savings"))
        report = _report(book, today=date(2027, 1, 9))
        assert (report.until, report.missing) == (until, missing)
    # Un compte dans une autre devise non plus.
    dollars = operation(date(2026, 12, 2), "Livre", "-5", account="usd")
    book = ledger(main, dollars, accounts=_ACCOUNTS)
    assert _report(book, today=date(2027, 1, 9)).until is None


def test_a_quiet_account_does_not_hold_the_month_back() -> None:
    main = _daily("2026-10-01", "2026-12-27", every=8)
    savings = [
        operation(date(2026, month, 15), "Livret", "5", account="savings") for month in (11, 12)
    ]
    assert MAIN.balance_day == date(2026, 12, 28)
    december = _report(ledger(*main, *savings))
    assert (december.until, december.missing) == (MAIN.balance_day, ())
    # Il n'a rien reçu avant le 15 novembre, et c'est normal.
    assert _report(ledger(*main, *savings), month=_NOVEMBER).is_complete
    # Un deuxième compte de tous les jours, lui, doit donner son relevé.
    joint = _daily("2026-10-01", "2026-11-20", "savings", every=8)
    december = _report(ledger(*main, *joint))
    assert (december.until, december.missing) == (MAIN.balance_day, ("Livret",))


@pytest.mark.parametrize(
    ("hole", "every", "missing"),
    [
        # 14 jours sans rien, sur un compte qui sert tous les jours.
        (("2026-11-10", "2026-11-25"), 1, True),
        # 8 jours sur un compte à une trentaine d'opérations, puis 7 : c'est encore possible.
        (("2026-11-10", "2026-11-19"), 1, True),
        (("2026-11-10", "2026-11-18"), 1, False),
        # 29 jours sur un compte à six ou sept opérations par mois, puis à deux ou trois.
        (("2026-11-05", "2026-12-05"), 5, True),
        (("2026-11-05", "2026-12-05"), 15, False),
    ],
)
def test_a_long_silence_between_two_statements_is_a_missing_one(
    hole: tuple[str, str], every: int, missing: bool
) -> None:
    before, after = hole
    account = _known(MAIN, ("2026-10-01", before), (after, "2026-12-29"))
    lines = [
        *_daily("2026-10-01", before, every=every),
        *_daily(after, "2026-12-29", every=every),
    ]
    report = _report(ledger(*lines, accounts=(account,)), month=_NOVEMBER)
    assert report.missing == (("Compte courant",) if missing else ())
    assert _report(ledger(*lines, accounts=(account,)), month=date(2026, 10, 1)).is_complete


def test_a_long_hole_is_seen_in_each_of_its_months() -> None:
    account = _known(MAIN, ("2026-07-01", "2026-08-10"), ("2026-11-20", "2026-12-29"))
    lines = [*_daily("2026-07-01", "2026-08-10"), *_daily("2026-11-20", "2026-12-29")]
    book = ledger(*lines, accounts=(account,))
    found = [_report(book, month=date(2026, month, 1)).missing for month in range(7, 13)]
    assert found == [(), *[("Compte courant",)] * 4, ()]


def test_two_balances_prove_a_hole_however_short() -> None:
    before = Period(date(2026, 11, 1), date(2026, 11, 28), closing=Decimal(500))
    lines = [operation(date(2026, 11, 5), "Loyer", "-10"), operation(TODAY, "Loyer", "-10")]
    for opening, missing in ((Decimal(470), ("Compte courant",)), (None, ())):
        after = Period(date(2026, 12, 2), TODAY, opening=opening)
        book = ledger(*lines, accounts=(replace(MAIN, known=(before, after)),))
        # Il touche les deux mois : on ne sait pas dans lequel tombe ce qui manque.
        assert _report(book, month=_NOVEMBER).missing == missing
        assert _report(book, month=_DECEMBER).missing == missing


def test_what_a_bank_gives_around_a_statement_is_known_too() -> None:
    account = _known(MAIN, ("2026-11-01", "2026-11-30"))
    book = ledger(*_daily("2026-10-01", "2026-12-20"), accounts=(account,))
    assert [_report(book, month=date(2026, month, 1)).is_complete for month in (10, 11)] == [
        True,
        True,
    ]
    december = _report(book)
    assert (december.until, december.missing) == (date(2026, 12, 20), ())


def test_an_operation_still_to_come_opens_no_month_and_makes_nothing_known() -> None:
    lines = [
        operation(date(2026, 12, 20), "Courses", "-10"),
        operation(date(2026, 12, 31), "Courses", "-10"),
        operation(date(2027, 2, 1), "Courses", "-12"),
    ]
    book = ledger(*lines, accounts=(replace(MAIN, balance_day=None),))
    assert list_months(book, "EUR", TODAY) == (_DECEMBER,)
    report = _report(book)
    assert (report.spent, report.until) == (Decimal(20), date(2026, 12, 20))
    # Rien que des dates à venir : aucun mois à montrer.
    assert list_months(ledger(lines[-1]), "EUR", TODAY) == ()


@pytest.mark.parametrize(
    ("before", "during", "after", "missing"),
    [
        (3, 0, 3, ("Livret",)),
        (2, 0, 3, ()),
        (3, 0, 2, ()),
        (3, 1, 3, ()),
        # Connu à partir de janvier seulement.
        (0, 0, 3, ("Livret",)),
    ],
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
    assert _report(book, today=date(2027, 1, 31)).missing == missing
    assert _report(book, currency="USD", today=date(2027, 1, 31)).missing == ()
    # Un seul relevé couvre ces trois mois : décembre est vraiment vide.
    covered = _known(SAVINGS, ("2026-11-01", "2027-01-31"))
    book = replace(book, accounts=(MAIN, covered, _DOLLARS))
    assert _report(book, today=date(2027, 1, 31)).missing == ()


def test_months_follow_each_other_without_a_gap() -> None:
    book = ledger(
        operation(date(2027, 2, 28), "Courses", "-10"),
        operation(date(2026, 11, 30), "Courses", "-10"),
        operation(date(2020, 5, 5), "Livre", "-5", account="usd"),
        accounts=_ACCOUNTS,
    )
    months, later = (_NOVEMBER, _DECEMBER, date(2027, 1, 1), date(2027, 2, 1)), date(2027, 3, 1)
    assert list_months(book, "EUR", later) == months
    assert list_months(book, "USD", later) == (date(2020, 5, 1),)
    assert list_months(book, "GBP", later) == list_months(Ledger(), "EUR", later) == ()


def test_history_holds_twelve_months_at_most_and_ends_with_the_one_asked() -> None:
    # 1 € en octobre 2025, 2 € en novembre… 15 € en décembre 2026.
    lines = [
        operation(day_in_month(month_number(date(2025, 10, 1)) + n, 31), "Courses", str(-1 - n))
        for n in range(15)
    ]
    book = ledger(*lines, operation(date(2026, 12, 3), "Paul", "40"))
    history = total_months(book, {}, "EUR", TODAY, TODAY)
    assert [month.month for month in history] == [date(2026, number, 1) for number in range(1, 13)]
    assert [month.spent for month in history] == [Decimal(n) for n in range(4, 16)]
    # Décembre n'est pas fini, et octobre 2025 a commencé le 31.
    december, november = (
        (CategoryTotal(Category.TO_SORT, Decimal(amount)),) for amount in (15, 14)
    )
    assert history[-1] == MonthTotal(_DECEMBER, Decimal(40), Decimal(15), False, december)
    assert history[-2] == MonthTotal(_NOVEMBER, Decimal(0), Decimal(14), True, november)

    early = total_months(book, {}, "EUR", date(2025, 12, 5), TODAY)
    assert [month.spent for month in early] == [Decimal(1), Decimal(2), Decimal(3)]
    assert [month.is_complete for month in early] == [False, True, True]
    assert total_months(book, {}, "EUR", date(2025, 9, 30), TODAY) == ()
    assert total_months(Ledger(), {}, "EUR", TODAY, TODAY) == ()


def test_history_shows_months_without_any_operation() -> None:
    book = ledger(operation(date(2026, 10, 5), "Courses", "-10"))
    history = total_months(book, {}, "EUR", TODAY, TODAY)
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
    categories, later = classify(book), date(2027, 2, 28)
    assert categories.keys() == {each.key for each in operations}
    for currency, accounts in (("EUR", {"main", "savings"}), ("USD", {"usd"})):
        counted = [
            each
            for each in operations
            if each.account in accounts and categories[each.key] is not Category.INTERNAL
        ]
        months = list_months(book, currency, later)
        for month in months:
            report = _report(book, categories, month, currency, later)
            here = [each for each in counted if each.day.replace(day=1) == month]
            assert report.income - report.spent == sum(each.amount for each in here)
            assert report.spent == sum(total.spent for total in report.totals)
            spent = [total.spent for total in report.totals]
            assert spent == sorted(spent, reverse=True)
            assert len({total.category for total in report.totals}) == len(spent)
            unsorted = [each for each in here if categories[each.key] is Category.TO_SORT]
            assert report.unsorted == len(unsorted)
            last = total_months(book, categories, currency, month, later)[-1]
            assert last == MonthTotal(
                month, report.income, report.spent, report.is_complete, report.totals
            )
            for day in (report.since, report.until):
                assert day is None or day.replace(day=1) == month
        history = total_months(book, categories, currency, later, later)
        balance = sum(month.income - month.spent for month in history)
        assert balance == sum(each.amount for each in counted)
