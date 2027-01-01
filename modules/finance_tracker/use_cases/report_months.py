"""Fait le bilan d'un mois, et l'historique des douze derniers.

Une devise à la fois : rien n'est converti ni mélangé. Tout ce qui n'est pas entre les comptes de la
personne est compté une seule fois, ce qui n'est pas classé compris.

Un mois à moitié connu est donné pour ce qu'il est : sinon, il passerait pour un mois où l'on a peu
dépensé.
"""

from __future__ import annotations

from calendar import monthrange
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import groupby, pairwise

from modules.finance_tracker.entities.category import SPENDING, Category
from modules.finance_tracker.entities.ledger import Budget, Ledger
from modules.finance_tracker.entities.operation import Account, Operation, Period
from modules.finance_tracker.entities.report import CategoryTotal, MonthReport, MonthTotal
from modules.finance_tracker.use_cases.known_days import is_surely_missing
from modules.finance_tracker.use_cases.name_merchant import merchant_of

_MONTHS_IN_YEAR = 12
_LONGEST_MONTH = 31
_MONTHS_SHOWN = 12
# Opérations par mois. Un compte qui sert moins, comme un livret, peut rester muet des semaines :
# son silence ne dit pas qu'un relevé manque.
_OFTEN = 3
# Un relevé qui commence le 2, ou le 4 après un week-end, est sans doute entier.
_LATEST_START = 4
# Après, un compte dont plus rien n'arrive est tenu pour fermé. Il l'est rarement s'il y restait de
# l'argent.
_MONTHS_AWAITED = 3
_MONTHS_AWAITED_WITH_MONEY = 12
# Entre deux relevés, un silence plus long est suspect s'il aurait dû contenir cinq opérations :
# ses jours, multipliés par celles du mois voisin le plus actif, atteignent alors cinq fois trente.
_USUAL_SILENCE = 7
_TOO_SILENT = 150

# Ce qui est reçu dans un mois, et ce qui est dépensé par catégorie.
_Share = tuple[Decimal, Mapping[Category, Decimal]]
_NOTHING: _Share = (Decimal(0), {})


@dataclass(frozen=True)
class _Use:
    """Ce qu'Iris connaît d'un compte.

    Attributes:
        account: Le compte.
        periods: Ses jours connus (voir `known_periods`).
        holes: Entre deux périodes, là où il manque un relevé : le dernier jour connu avant, et le
            premier après.
        counts: Combien d'opérations, par numéro de mois.
    """

    account: Account
    periods: tuple[Period, ...]
    holes: tuple[tuple[date, date], ...]
    counts: Counter[int]

    @property
    def first(self) -> date:
        return self.periods[0].first

    @property
    def last(self) -> date:
        return self.periods[-1].last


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


def known_periods(account: Account, days: Iterable[date], today: date) -> tuple[Period, ...]:
    """Les jours dont Iris connaît les opérations d'un compte, du plus ancien au plus récent.

    Ceux de ses relevés. Sans relevé, ou autour d'eux, ce que la banque a donné : du jour de la
    première opération à celui de la dernière, ou du solde.

    Args:
        account: Le compte.
        days: Les jours de ses opérations.
        today: La date du jour : rien n'est connu des suivants.
    """
    seen = sorted({day for day in days if day <= today})
    if seen and not account.known and account.balance_day:
        seen.append(max(seen[-1], min(account.balance_day, today)))
    others = [
        day for day in seen if not any(each.first <= day <= each.last for each in account.known)
    ]
    found = list(account.known)
    for _rank, group in groupby(
        others, key=lambda day: sum(day > each.last for each in account.known)
    ):
        stretch = list(group)
        found.append(Period(stretch[0], stretch[-1]))
    return tuple(sorted(found, key=lambda period: period.first))


def list_months(ledger: Ledger, currency: str, today: date) -> tuple[date, ...]:
    """Liste les mois à montrer, du premier au dernier qui a une opération, sans trou.

    Args:
        ledger: Le livre de la personne.
        currency: Devise des comptes à regarder.
        today: La date du jour. Une opération datée de plus tard n'ouvre pas un mois à venir.

    Returns:
        Le premier jour de chacun.
    """
    numbers = [number for number in _by_month(ledger, currency) if number <= month_number(today)]
    if not numbers:
        return ()
    return tuple(day_in_month(number, 1) for number in range(min(numbers), max(numbers) + 1))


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
    number, months = month_number(month), _by_month(ledger, currency)
    income, spent = _share_out(months, categories).get(number, _NOTHING)
    unsorted = [
        each for each in months.get(number, ()) if _category(each, categories) is Category.TO_SORT
    ]
    since, until, missing = _find_gaps(_list_uses(ledger, currency, today), number, today)
    return MonthReport(
        month=day_in_month(number, 1),
        currency=currency,
        income=income,
        spent=_sum(spent.values()),
        totals=_totals(spent, ledger.budgets, currency),
        unsorted=len(unsorted),
        since=since,
        until=until,
        missing=missing,
    )


def total_months(
    ledger: Ledger,
    categories: Mapping[str, Category],
    currency: str,
    until: date,
    today: date,
) -> tuple[MonthTotal, ...]:
    """Fait l'historique : au plus douze mois, sans ceux d'avant la première opération.

    Args:
        ledger: Le livre de la personne.
        categories: La catégorie de chaque opération, par numéro.
        currency: Devise des comptes à regarder.
        until: Un jour du dernier mois.
        today: La date du jour.
    """
    months = _by_month(ledger, currency)
    if not months:
        return ()
    last, uses = month_number(until), _list_uses(ledger, currency, today)
    shares = _share_out(months, categories)
    history = []
    for number in range(max(min(months), last - _MONTHS_SHOWN + 1), last + 1):
        income, spent = shares.get(number, _NOTHING)
        history.append(
            MonthTotal(
                month=day_in_month(number, 1),
                income=income,
                spent=_sum(spent.values()),
                is_complete=not any(_find_gaps(uses, number, today)),
                totals=_totals(spent, ledger.budgets, currency),
            )
        )
    return tuple(history)


def _by_month(ledger: Ledger, currency: str) -> dict[int, list[Operation]]:
    accounts = {account.key for account in ledger.accounts if account.currency == currency}
    months: defaultdict[int, list[Operation]] = defaultdict(list)
    for operation in ledger.operations:
        if operation.account in accounts:
            months[month_number(operation.day)].append(operation)
    return dict(months)


def _share_out(
    months: Mapping[int, Iterable[Operation]], categories: Mapping[str, Category]
) -> dict[int, _Share]:
    """Range chaque opération une seule fois : dans les revenus, ou dans une dépense de son mois."""
    shares: dict[int, _Share] = {}
    # Avant même d'être classé, un marchand qui rend de l'argent ne donne pas un revenu, même des
    # mois plus tard : tant qu'il n'a pas tout rendu, c'est un remboursement.
    kept_by: defaultdict[str, Decimal] = defaultdict(Decimal)
    for number in sorted(months):
        income = Decimal(0)
        spent: defaultdict[Category, Decimal] = defaultdict(Decimal)
        unsorted: defaultdict[str, Decimal] = defaultdict(Decimal)
        for operation in months[number]:
            category = _category(operation, categories)
            if category is Category.TO_SORT:
                unsorted[merchant_of(operation.label) or operation.key] += operation.amount
            elif category is Category.INCOME:
                income += operation.amount
            elif category is not Category.INTERNAL:
                spent[category] -= operation.amount
        for merchant, amount in unsorted.items():
            # Négatif quand c'est lui que l'on paie.
            given_back = min(amount, kept_by[merchant])
            kept_by[merchant] -= given_back
            income += amount - given_back
            if given_back:
                spent[Category.TO_SORT] -= given_back
        shares[number] = income, spent
    return shares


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


def _list_uses(ledger: Ledger, currency: str, today: date) -> list[_Use]:
    """Les comptes de cette devise dont Iris connaît au moins un jour."""
    days: defaultdict[str, list[date]] = defaultdict(list)
    for operation in ledger.operations:
        days[operation.account].append(operation.day)
    uses = []
    for account in ledger.accounts:
        periods = known_periods(account, days[account.key], today)
        if account.currency == currency and periods:
            counts = Counter(month_number(day) for day in days[account.key])
            holes = tuple(
                (before.last, after.first)
                for before, after in pairwise(periods)
                if _is_statement_missing(before, after, counts)
            )
            uses.append(_Use(account, periods, holes, counts))
    return uses


def _is_statement_missing(before: Period, after: Period, counts: Counter[int]) -> bool:
    """Vrai si ces deux périodes d'un compte ne se suivent pas : c'est prouvé, ou très probable."""
    if is_surely_missing(before, after):
        return True
    silence = (after.first - before.last).days - 1
    near = range(month_number(before.last) - 1, month_number(after.first) + 2)
    return silence > _USUAL_SILENCE and silence * max(counts[each] for each in near) >= _TOO_SILENT


def _find_gaps(
    uses: Sequence[_Use], number: int, today: date
) -> tuple[date | None, date | None, tuple[str, ...]]:
    """Ce qu'Iris ne sait pas d'un mois.

    Returns:
        Son premier jour connu et le dernier, s'ils ne sont pas ceux du mois, et les comptes où il
        manque sans doute un relevé.
    """
    begin, end = day_in_month(number, 1), day_in_month(number, _LONGEST_MONTH)
    first = min((use.first for use in uses), default=begin)
    latest_start = day_in_month(number, _LATEST_START)
    awaited = _list_awaited(uses, number)
    last_days = [use.last for use in awaited if begin <= use.last < end]
    if today <= end:
        last_days.append(today)
    missing = {use.account.key for use in awaited if use.last < begin}
    # Un compte qui n'existait pas encore part de zéro : il ne lui manque rien.
    missing |= {
        use.account.key
        for use in awaited
        if use.first > max(first, latest_start) and use.periods[0].opening != 0
    }
    missing |= {
        use.account.key
        for use in uses
        if any(before < end and after > begin for before, after in use.holes)
        or _is_oddly_empty(use, number)
    }
    return (
        first if begin < first <= end else None,
        min(last_days, default=None),
        tuple(use.account.name for use in uses if use.account.key in missing),
    )


def _list_awaited(uses: Iterable[_Use], number: int) -> list[_Use]:
    """Les comptes dont on attend un relevé ce mois-là.

    Un compte fermé depuis un an n'empêche aucun mois d'être complet. Ceux qui servent peu ne
    comptent que s'ils sont seuls, et une fois commencés.
    """
    alive, often = [], []
    for use in uses:
        begun, ended = month_number(use.first), month_number(use.last)
        patience = _MONTHS_AWAITED_WITH_MONEY if use.account.balance else _MONTHS_AWAITED
        if number - ended > patience:
            continue
        near = max(begun, min(number, ended))
        if max(use.counts[month] for month in (near - 1, near, near + 1)) >= _OFTEN:
            often.append(use)
        elif begun <= number:
            alive.append(use)
    return often or alive


def _is_oddly_empty(use: _Use, number: int) -> bool:
    """Vrai si ce compte est vide ce mois-là, alors qu'il sert juste avant et juste après."""
    begin, end = day_in_month(number, 1), day_in_month(number, _LONGEST_MONTH)
    if any(period.first <= begin and end <= period.last for period in use.account.known):
        return False
    around = min(use.counts[number - 1], use.counts[number + 1])
    return not use.counts[number] and around >= _OFTEN


def _category(operation: Operation, categories: Mapping[str, Category]) -> Category:
    return categories.get(operation.key, Category.TO_SORT)


def _sum(amounts: Iterable[Decimal]) -> Decimal:
    return sum(amounts, Decimal(0))
