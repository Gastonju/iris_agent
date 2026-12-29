"""Annonce les paiements à venir : ceux que la personne a entrés, et ceux qui reviennent toujours.

Un prélèvement n'est annoncé que s'il est vraiment régulier. Mieux vaut en taire un qu'annoncer les
courses de samedi prochain.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise, product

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
from modules.finance_tracker.use_cases.report_months import (
    day_in_month,
    known_periods,
    month_number,
)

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
# Sans nouvelles d'un compte depuis deux mois, Iris ne sait plus rien de ses prélèvements.
_LONGEST_SILENCE = timedelta(days=62)
_ANNOUNCED = 3
_SAME_AMOUNT = Decimal("0.05")

# Entrée à la main et repérée, une échéance n'a pas toujours tout à fait la même date.
_SAME_TIME = timedelta(days=5)
# Le jour habituel d'un contrat bouge un peu quand un paiement s'ajoute. Le plus proche d'abord.
_DAYS_MOVED = (0, 1, -1, 2, -2, 3, -3)
_LONGEST_MONTH = 31


@dataclass(frozen=True, slots=True)
class _Dates:
    """Les dates prévues d'une échéance.

    Attributes:
        number: Mois de la première (voir `month_number`).
        day: Jour voulu. Il est gardé : le 31 passe au 28 en février, puis redevient le 31.
        step: Mois entre deux dates, 0 s'il n'y en a qu'une.
    """

    number: int
    day: int
    step: int

    def first_from(self, start: date) -> date | None:
        """La première à partir d'un jour, `None` s'il n'y en a plus."""
        if not self.step:
            only = day_in_month(self.number, self.day)
            return only if only >= start else None
        late = max(month_number(start) - self.number, 0)
        number = self.number + -(-late // self.step) * self.step
        due = day_in_month(number, self.day)
        return due if due >= start else day_in_month(number + self.step, self.day)


@dataclass(frozen=True, slots=True)
class _Payment:
    """Ce qui a été payé au même marchand le même jour, positif."""

    day: date
    amount: Decimal
    label: str
    is_bill: bool


@dataclass(frozen=True, slots=True)
class _Contract:
    """Des paiements réguliers à un marchand, du plus ancien au plus récent.

    Attributes:
        step: Mois entre deux paiements.
        day: Jour du mois où ils sont prévus.
        payments: Ces paiements.
    """

    step: int
    day: int
    payments: Sequence[_Payment]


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
        Le prochain paiement de chaque échéance, le plus proche en premier. Prévu il y a quatre
        jours au plus, il en est encore tant qu'aucune opération ne le montre. Un prélèvement que la
        personne a aussi entré à la main n'a qu'une ligne : la sienne.
    """
    last = today + timedelta(days=days)
    found = list(_guessed(ledger, categories, today))
    currencies = {account.key: account.currency for account in ledger.accounts}
    oldest = today - _LONGEST_WEEKEND - _SAME_TIME
    recent = [line for line in ledger.operations if line.amount < 0 and line.day >= oldest]
    for due in ledger.dues:
        paid = [line for line in recent if currencies.get(line.account) == due.currency]
        dates = _Dates(month_number(due.day), due.day.day, _MONTHS_BETWEEN.get(due.repeat, 0))
        day = _next_day(dates, _days_paid(due, paid), today)
        if day is None or day > last:
            continue
        amount = due.amount
        if twin := _find_twin(due, dates, found):
            its_day, guessed = twin
            found.remove(guessed)
            day, amount = max(day, its_day), guessed.amount if amount is None else amount
        found.append(UpcomingDue(due.key, due.name, day, amount, due.currency, is_guessed=False))
    return tuple(sorted((due for due in found if due.day <= last), key=lambda due: due.day))


def _next_day(dates: _Dates, paid: Iterable[date], today: date) -> date | None:
    """La prochaine date, `None` s'il n'y en a plus.

    Prévu un samedi, un paiement passe le lundi : d'ici là, il est encore attendu.

    Args:
        dates: Les dates prévues.
        paid: Les jours où il a peut-être été payé.
        today: La date du jour.
    """
    day = dates.first_from(today - _LONGEST_WEEKEND)
    if day is None or day >= today or all(each < day - _SAME_TIME for each in paid):
        return day
    return dates.first_from(today)


def _days_paid(due: Due, operations: Iterable[Operation]) -> list[date]:
    """Les jours où une opération a le montant de cette échéance, ou son nom."""
    name = merchant_of(due.name)
    return [
        line.day
        for line in operations
        if -line.amount == due.amount or (name and merchant_of(line.label) == name)
    ]


def _find_twin(
    due: Due, dates: _Dates, found: Iterable[UpcomingDue]
) -> tuple[date, UpcomingDue] | None:
    """Le prélèvement repéré qui est sans doute cette échéance, et la date où elle l'attend."""
    twins = []
    for guessed in found:
        if not guessed.is_guessed or guessed.currency != due.currency:
            continue
        day = dates.first_from(guessed.day - _SAME_TIME)
        if day is None or day - guessed.day > _SAME_TIME:
            continue
        if due.amount is None or guessed.amount is None:
            is_same = merchant_of(due.name) == merchant_of(guessed.name)
        else:
            is_same = due.amount == guessed.amount
        if is_same:
            twins.append((day, guessed))
    return min(twins, key=lambda twin: abs(twin[0] - twin[1].day), default=None)


def _guessed(
    ledger: Ledger, categories: Mapping[str, Category], today: date
) -> Iterator[UpcomingDue]:
    """Les prélèvements qui reviennent, à leur prochaine date."""
    days: defaultdict[str, list[date]] = defaultdict(list)
    merchants: defaultdict[tuple[str, str], list[Operation]] = defaultdict(list)
    for operation in ledger.operations:
        days[operation.account].append(operation.day)
        category = categories.get(operation.key, Category.TO_SORT)
        if operation.amount < 0 and category not in (Category.INTERNAL, Category.CASH):
            merchants[operation.account, merchant_of(operation.label)].append(operation)
    known = {}
    for account in ledger.accounts:
        periods = known_periods(account, days[account.key], today)
        if periods and today - periods[-1].last <= _LONGEST_SILENCE:
            known[account.key] = (account.currency, periods[-1].last)

    hidden = set(ledger.hidden_dues)
    for (key, merchant), operations in merchants.items():
        if key not in known or not merchant or merchant in hidden:
            continue
        currency, last_known = known[key]
        contracts = [
            _Contract(step, _usual_day(payments[-_LATEST:]), payments)
            for step, payments in _series(operations, categories)
        ]
        _leave_out(contracts, merchant, key, hidden)
        for contract in contracts:
            dates = _following(contract, last_known, today)
            paid = (each.day for each in operations)
            if dates and (day := _next_day(dates, paid, today)):
                yield UpcomingDue(
                    key=_contract_key(merchant, contract.day, key),
                    name=readable_name(contract.payments[-1].label),
                    day=day,
                    amount=_expected_amount(contract.payments),
                    currency=currency,
                    is_guessed=True,
                    seen=len(contract.payments),
                )


def _contract_key(merchant: str, day: int, account: str) -> str:
    """Ce qui désigne un contrat. Pas son montant : un changement de prix n'en fait pas un autre."""
    return f"{merchant}|{day}|{account}"


def _leave_out(contracts: list[_Contract], merchant: str, account: str, hidden: set[str]) -> None:
    """Retire les contrats que la personne a cachés : chaque refus n'en cache qu'un."""
    for moved, contract in product(_DAYS_MOVED, contracts.copy()):
        key = _contract_key(merchant, (contract.day + moved - 1) % _LONGEST_MONTH + 1, account)
        if key in hidden and contract in contracts:
            hidden.remove(key)
            contracts.remove(contract)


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


def _following(contract: _Contract, last_known: date, today: date) -> _Dates | None:
    """Les dates qui suivent le dernier paiement, `None` si ces paiements ont cessé."""
    last, usual = contract.payments[-1].day, contract.day
    number = month_number(last) + contract.step
    # Le 31 janvier, un samedi, passe le 2 février : la date suivante est le 28 février.
    months = (number - 1, number, number + 1)
    around = day_in_month(number, last.day)
    number = min(months, key=lambda month: abs(day_in_month(month, usual) - around))
    expected = day_in_month(number, usual)
    if today - expected > _LATE and last_known - expected > _LONGEST_WEEKEND:
        return None
    return _Dates(number, usual, contract.step)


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


def _expected_amount(payments: Sequence[_Payment]) -> Decimal | None:
    """Le dernier montant, `None` si les derniers sont trop différents."""
    latest = [payment.amount for payment in payments[-_ANNOUNCED:]]
    return latest[-1] if _is_close(latest, _SAME_AMOUNT) else None


def _is_close(amounts: Sequence[Decimal], share: Decimal) -> bool:
    return max(amounts) - min(amounts) <= share * min(amounts)
