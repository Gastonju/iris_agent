"""Annonce les paiements à venir : ceux que la personne a entrés, et ceux qui reviennent toujours.

Un prélèvement n'est annoncé que s'il est vraiment régulier. Mieux vaut en taire un qu'annoncer les
courses de samedi prochain.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.ledger import Due, Ledger, Repeat
from modules.finance_tracker.entities.operation import Operation
from modules.finance_tracker.entities.report import UpcomingDue
from modules.finance_tracker.use_cases.name_merchant import (
    Means,
    merchant_of,
    read_label,
    readable_name,
)
from modules.finance_tracker.use_cases.report_months import day_in_month, month_number

_DAYS_AHEAD = 60
_MONTHS_BETWEEN = {Repeat.MONTHLY: 1, Repeat.QUARTERLY: 3, Repeat.YEARLY: 12}
_YEAR = _MONTHS_BETWEEN[Repeat.YEARLY]

# Nombre de paiements à voir avant d'en annoncer un autre, selon l'intervalle, en mois.
_TIMES_NEEDED = {1: 3, 3: 3, _YEAR: 2}
# Un week-end, un jour férié, un mois court : le jour du paiement bouge.
_DRIFT = timedelta(days=7)
# Ce qui est prévu un samedi ou un dimanche passe le lundi.
_TO_MONDAY = {5: timedelta(days=2), 6: timedelta(days=1)}
# Un an plus tard, deux paiements ne se ressemblent que par leur montant.
_SAME_YEARLY_AMOUNT = Decimal("0.10")

# Ces dépenses reviennent, même quand leur montant change.
_BILLS = frozenset(
    {
        Category.HOUSING,
        Category.SUBSCRIPTIONS,
        Category.INSURANCE,
        Category.TAXES,
        Category.EDUCATION,
    }
)
# Un abonnement change de prix une fois de temps en temps. À trois achats, un prix qui change ne se
# distingue pas d'achats ordinaires.
_LATEST = 12
_TIMES_TO_CHANGE_PRICE = 4

_LATE = timedelta(days=10)
# Un relevé qui s'arrête juste après la date attendue ne prouve rien : prévu un samedi, un
# prélèvement passe le lundi, ou le mardi de Pâques.
_LONGEST_WEEKEND = timedelta(days=4)
_ANNOUNCED = 3
_SAME_AMOUNT = Decimal("0.05")


@dataclass(frozen=True, slots=True)
class _Payment:
    """Ce qui a été payé au même marchand le même jour, positif."""

    day: date
    amount: Decimal
    label: str
    is_bill: bool


def find_upcoming(
    ledger: Ledger,
    categories: Mapping[str, Category],
    today: date,
    days: int = _DAYS_AHEAD,
) -> tuple[UpcomingDue, ...]:
    """Annonce les paiements attendus.

    Args:
        ledger: Le livre de la personne.
        categories: La catégorie de chaque opération, par numéro.
        today: La date du jour, comprise.
        days: Jusqu'à combien de jours plus tard, compris.

    Returns:
        Le prochain paiement de chaque échéance, le plus proche en premier. Une échéance entrée à la
        main et un prélèvement du même nom restent deux lignes : rien ne dit que c'est le même.
    """
    last = today + timedelta(days=days)
    dues = [*_entered(ledger.dues, today), *_guessed(ledger, categories, today)]
    return tuple(sorted((due for due in dues if due.day <= last), key=lambda due: due.day))


def _entered(dues: Sequence[Due], today: date) -> Iterator[UpcomingDue]:
    """Les échéances de la personne, à leur prochaine date."""
    for due in dues:
        day = due.day
        if due.repeat is not Repeat.ONCE:
            step = _MONTHS_BETWEEN[due.repeat]
            day = _from_today(month_number(due.day), due.day.day, step, today)
        if day >= today:
            yield UpcomingDue(due.key, due.name, day, due.amount, due.currency, is_guessed=False)


def _guessed(
    ledger: Ledger, categories: Mapping[str, Category], today: date
) -> Iterator[UpcomingDue]:
    """Les prélèvements qui reviennent, à leur prochaine date."""
    currencies = {account.key: account.currency for account in ledger.accounts}
    last_days: dict[str, date] = {}
    merchants: defaultdict[tuple[str, str], list[Operation]] = defaultdict(list)
    for operation in ledger.operations:
        account = operation.account
        last_days[account] = max(last_days.get(account, date.min), operation.day)
        category = categories.get(operation.key, Category.TO_SORT)
        if operation.amount < 0 and category not in (Category.INTERNAL, Category.CASH):
            merchants[account, merchant_of(operation.label)].append(operation)

    for (account, merchant), operations in merchants.items():
        if account not in currencies or not merchant or merchant in ledger.hidden_dues:
            continue
        for step, payments in _series(operations, categories):
            day = _next_day(step, payments, last_days[account], today)
            if day:
                yield UpcomingDue(
                    key=merchant,
                    name=readable_name(payments[-1].label),
                    day=day,
                    amount=_expected_amount(payments),
                    currency=currencies[account],
                    is_guessed=True,
                    seen=len(payments),
                )


def _series(
    operations: Sequence[Operation], categories: Mapping[str, Category]
) -> Iterator[tuple[int, list[_Payment]]]:
    """Les suites de paiements réguliers à un marchand, et leur intervalle en mois."""
    payments = _by_day(operations, categories)
    step, latest = _regular(payments)
    if step:
        if all(payment.is_bill for payment in latest) or _is_steady(latest):
            yield step, latest
        return
    # Deux contrats chez le même assureur : chacun a son montant.
    amounts: defaultdict[Decimal, list[_Payment]] = defaultdict(list)
    for payment in payments:
        if payment.is_bill:
            amounts[payment.amount].append(payment)
    for same in amounts.values():
        step, latest = _regular(same)
        if step and step != _YEAR:
            yield step, latest


def _by_day(operations: Sequence[Operation], categories: Mapping[str, Category]) -> list[_Payment]:
    """Un paiement par jour, du plus ancien au plus récent."""
    days: defaultdict[date, list[Operation]] = defaultdict(list)
    for operation in operations:
        days[operation.day].append(operation)
    return [
        _Payment(
            day,
            amount=-sum((each.amount for each in days[day]), Decimal(0)),
            label=days[day][-1].label,
            is_bill=all(_is_bill(each, categories) for each in days[day]),
        )
        for day in sorted(days)
    ]


def _is_bill(operation: Operation, categories: Mapping[str, Category]) -> bool:
    if categories.get(operation.key) in _BILLS:
        return True
    return Means.DEBIT in read_label(operation.label).means


def _regular(payments: Sequence[_Payment]) -> tuple[int, list[_Payment]]:
    """Les derniers paiements qui se suivent au même intervalle, et cet intervalle en mois.

    Returns:
        Zéro, et aucun paiement, s'ils ne sont pas réguliers.
    """
    for step, needed in _TIMES_NEEDED.items():
        found = [payments[-1]]
        for payment in reversed(payments[:-1]):
            if not _follows(payment, found[-1], step):
                break
            found.append(payment)
        if len(found) >= needed:
            return step, found[::-1]
    return 0, []


def _follows(first: _Payment, second: _Payment, step: int) -> bool:
    """Vrai si le second paiement vient `step` mois après le premier."""
    expected = day_in_month(month_number(first.day) + step, first.day.day)
    if abs(second.day - expected) > _DRIFT:
        return False
    return step != _YEAR or _is_close([first.amount, second.amount], _SAME_YEARLY_AMOUNT)


def _is_steady(payments: Sequence[_Payment]) -> bool:
    """Vrai si le montant est toujours le même, ou n'a changé qu'une fois."""
    latest = payments[-_LATEST:]
    changes = sum(first.amount != second.amount for first, second in pairwise(latest))
    return not changes or (changes == 1 and len(latest) >= _TIMES_TO_CHANGE_PRICE)


def _next_day(
    step: int, payments: Sequence[_Payment], last_known: date, today: date
) -> date | None:
    """La prochaine date, à partir d'aujourd'hui, `None` si ces paiements ont cessé."""
    last = payments[-1].day
    usual = _usual_day(payments[-_LATEST:])
    number = month_number(last) + step
    # Le 31 janvier, un samedi, passe le 2 février : la date suivante est le 28 février.
    months = (number - 1, number, number + 1)
    around = day_in_month(number, last.day)
    number = min(months, key=lambda month: abs(day_in_month(month, usual) - around))
    expected = day_in_month(number, usual)
    if today - expected > _LATE and last_known - expected > _LONGEST_WEEKEND:
        return None
    return _from_today(number, usual, step, today)


def _usual_day(payments: Sequence[_Payment]) -> int:
    """Le jour prévu : celui qui explique le plus de paiements, week-ends et mois courts compris."""
    days = [payment.day for payment in payments]

    def explained(planned: int) -> int:
        return sum(day in _possible_days(month_number(day), planned) for day in days)

    # À égalité, `max` garde le premier : le plus récent.
    return max((day.day for day in reversed(days)), key=explained)


def _possible_days(number: int, planned: int) -> set[date]:
    """Les jours de ce mois où passe un paiement prévu ce jour-là."""
    here, before = (day_in_month(month, planned) for month in (number, number - 1))
    moved = (day + _TO_MONDAY.get(day.weekday(), timedelta()) for day in (here, before))
    return {here, *moved}


def _from_today(number: int, day: int, step: int, today: date) -> date:
    """La première échéance à partir d'aujourd'hui, quand elle revient tous les `step` mois.

    Le jour voulu est gardé : le 31 passe au 28 en février, puis redevient le 31.
    """
    late = max(month_number(today) - number, 0)
    number += -(-late // step) * step
    due = day_in_month(number, day)
    return due if due >= today else day_in_month(number + step, day)


def _expected_amount(payments: Sequence[_Payment]) -> Decimal | None:
    """Le dernier montant, `None` si les derniers sont trop différents."""
    latest = [payment.amount for payment in payments[-_ANNOUNCED:]]
    return latest[-1] if _is_close(latest, _SAME_AMOUNT) else None


def _is_close(amounts: Sequence[Decimal], share: Decimal) -> bool:
    return max(amounts) - min(amounts) <= share * min(amounts)
