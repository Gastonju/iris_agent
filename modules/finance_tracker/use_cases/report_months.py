"""Fait le bilan d'un mois, et l'historique des douze derniers.

Une devise à la fois : rien n'est converti ni mélangé. Tout ce qui n'est pas entre les comptes de la
personne est compté une seule fois, ce qui n'est pas classé compris.
"""

from __future__ import annotations

from calendar import monthrange
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal

from modules.finance_tracker.entities.category import SPENDING, Category
from modules.finance_tracker.entities.ledger import Budget, Ledger
from modules.finance_tracker.entities.operation import Account, Operation
from modules.finance_tracker.entities.report import CategoryTotal, MonthReport, MonthTotal

# Les opérations d'une devise, par numéro de mois.
_Months = Mapping[int, Sequence[Operation]]

_MONTHS_IN_YEAR = 12
_LONGEST_MONTH = 31
_MONTHS_SHOWN = 12
# Opérations par mois. Un compte qui sert moins, comme un livret, peut rester muet des semaines :
# son silence ne dit pas qu'un relevé manque.
_OFTEN = 3


def month_number(day: date) -> int:
    """Numérote les mois à la suite, sans repartir de zéro en janvier.

    Args:
        day: Un jour de ce mois.
    """
    return day.year * _MONTHS_IN_YEAR + day.month - 1


def day_in_month(number: int, day: int) -> date:
    """Ce jour d'un mois, ou son dernier jour s'il est plus court.

    Args:
        number: Numéro du mois (voir `month_number`).
        day: Le jour voulu : 31 donne le dernier jour de n'importe quel mois.
    """
    # Une date absurde dans un relevé ne doit rien faire tomber.
    number = max(month_number(date.min), min(number, month_number(date.max)))
    year, month = divmod(number, _MONTHS_IN_YEAR)
    return date(year, month + 1, min(day, monthrange(year, month + 1)[1]))


def list_months(ledger: Ledger, currency: str) -> tuple[date, ...]:
    """Liste les mois à montrer, du premier au dernier qui a une opération, sans trou.

    Args:
        ledger: Le livre de la personne.
        currency: Devise des comptes à regarder.

    Returns:
        Le premier jour de chacun.
    """
    months = _by_month(ledger, currency)
    if not months:
        return ()
    return tuple(day_in_month(number, 1) for number in range(min(months), max(months) + 1))


def report_month(
    ledger: Ledger,
    categories: Mapping[str, Category],
    month: date,
    currency: str,
    today: date,
) -> MonthReport:
    """Fait le bilan d'un mois.

    Args:
        ledger: Le livre de la personne.
        categories: La catégorie de chaque opération, par numéro.
        month: Un jour de ce mois.
        currency: Devise des comptes à regarder.
        today: La date du jour.
    """
    number = month_number(month)
    months = _by_month(ledger, currency)
    operations = months.get(number, ())
    accounts = [account for account in ledger.accounts if account.currency == currency]
    income, spent = _share_out(operations, categories)
    unsorted = [each for each in operations if _category(each, categories) is Category.TO_SORT]
    return MonthReport(
        month=day_in_month(number, 1),
        currency=currency,
        income=income,
        spent=_sum(spent.values()),
        totals=_totals(spent, ledger.budgets, currency),
        unsorted=len(unsorted),
        until=_known_until(accounts, months, number, today),
        missing=_missing(accounts, months, number),
    )


def total_months(
    ledger: Ledger, categories: Mapping[str, Category], currency: str, until: date
) -> tuple[MonthTotal, ...]:
    """Fait l'historique : au plus douze mois, sans ceux d'avant la première opération.

    Args:
        ledger: Le livre de la personne.
        categories: La catégorie de chaque opération, par numéro.
        currency: Devise des comptes à regarder.
        until: Un jour du dernier mois.
    """
    months = _by_month(ledger, currency)
    if not months:
        return ()
    last = month_number(until)
    history = []
    for number in range(max(min(months), last - _MONTHS_SHOWN + 1), last + 1):
        income, spent = _share_out(months.get(number, ()), categories)
        history.append(MonthTotal(day_in_month(number, 1), income, _sum(spent.values())))
    return tuple(history)


def _by_month(ledger: Ledger, currency: str) -> dict[int, list[Operation]]:
    accounts = {account.key for account in ledger.accounts if account.currency == currency}
    months: defaultdict[int, list[Operation]] = defaultdict(list)
    for operation in ledger.operations:
        if operation.account in accounts:
            months[month_number(operation.day)].append(operation)
    return dict(months)


def _share_out(
    operations: Iterable[Operation], categories: Mapping[str, Category]
) -> tuple[Decimal, dict[Category, Decimal]]:
    """Range chaque opération une seule fois : dans les revenus, ou dans une dépense."""
    income = Decimal(0)
    spent: defaultdict[Category, Decimal] = defaultdict(Decimal)
    for operation in operations:
        category = _category(operation, categories)
        if category is Category.INTERNAL:
            continue
        is_unsorted_income = category is Category.TO_SORT and operation.amount >= 0
        if category is Category.INCOME or is_unsorted_income:
            income += operation.amount
        else:
            spent[category] -= operation.amount
    return income, dict(spent)


def _totals(
    spent: Mapping[Category, Decimal], plans: Iterable[Budget], currency: str
) -> tuple[CategoryTotal, ...]:
    """Les dépenses et les budgets, du plus grand au plus petit ; à égalité, l'ordre du module."""
    budgets: dict[Category, Decimal] = {
        plan.category: plan.amount
        for plan in plans
        if plan.currency == currency and plan.category in SPENDING
    }
    totals = [
        CategoryTotal(category, spent.get(category, Decimal(0)), budgets.get(category))
        for category in Category
        if category in spent or category in budgets
    ]
    return tuple(sorted(totals, key=lambda total: -total.spent))


def _known_until(
    accounts: Iterable[Account], months: _Months, number: int, today: date
) -> date | None:
    """Dernier jour où tout est connu, `None` si le mois est complet.

    Seuls comptent les comptes qui ont servi ce mois-ci ou le mois d'avant : un compte fermé depuis
    un an n'empêche aucun mois d'être complet. Ceux qui servent peu ne comptent que s'ils sont
    seuls.
    """
    last_days: dict[str, date] = {}
    for operation in (each for operations in months.values() for each in operations):
        last_days[operation.account] = max(
            last_days.get(operation.account, date.min), operation.day
        )
    uses = [Counter(each.account for each in months.get(near, ())) for near in (number - 1, number)]
    used = {key for count in uses for key in count}
    often = {key for count in uses for key, times in count.items() if times >= _OFTEN}
    known = [
        max(last_days[account.key], account.balance_day or date.min)
        for account in accounts
        if account.key in (often or used)
    ]
    end = day_in_month(number, _LONGEST_MONTH)
    if today > end and all(day >= end for day in known):
        return None
    return min(today, end, *known)


def _missing(accounts: Iterable[Account], months: _Months, number: int) -> tuple[str, ...]:
    """Noms des comptes vides ce mois-là, alors qu'ils servent juste avant et juste après."""
    before, during, after = (
        Counter(operation.account for operation in months.get(near, ()))
        for near in (number - 1, number, number + 1)
    )
    return tuple(
        account.name
        for account in accounts
        if not during[account.key] and min(before[account.key], after[account.key]) >= _OFTEN
    )


def _category(operation: Operation, categories: Mapping[str, Category]) -> Category:
    return categories.get(operation.key, Category.TO_SORT)


def _sum(amounts: Iterable[Decimal]) -> Decimal:
    return sum(amounts, Decimal(0))
