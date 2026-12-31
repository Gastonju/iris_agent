"""Retient de quels jours Iris connaît toutes les opérations d'un compte.

Sans cela, un mois à moitié importé passerait pour un mois où l'on a peu dépensé.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from modules.finance_tracker.entities.operation import Account, Period

# Une banque ajoute ou corrige parfois une opération quelques jours après.
OVERLAP = timedelta(days=10)
_NEXT_DAY = timedelta(days=1)
# Un relevé oublié couvre presque toujours un mois. Sur un compte où il rentre ce qui en sort, le
# solde est alors le même avant et après : il ne prouve plus rien.
_SHORT_SILENCE = timedelta(days=21)


def add_known_days(account: Account, period: Period) -> Account:
    """Le compte, dont ces jours sont connus aussi.

    Deux périodes n'en font qu'une si elles se touchent, ou si la seconde part peu après du solde
    où la première s'arrête : rien ne s'est alors passé entre les deux.

    Args:
        account: Le compte.
        period: Les jours couverts par un relevé, ou par une lecture chez la banque.
    """
    known: list[Period] = []
    for each in sorted((*account.known, period), key=lambda one: (one.first, one.last)):
        if known and _follows(known[-1], each):
            known[-1] = _join(known[-1], each)
        else:
            known.append(each)
    return replace(account, known=tuple(known))


def forget_unsure_days(account: Account, reading: Period) -> Account:
    """Le compte, sans les derniers jours lus chez sa banque si elle ne les redonne pas.

    Elle les a peut-être complétés après coup : sans les relire, ils ne sont pas sûrs.

    Args:
        account: Le compte.
        reading: Les jours qu'elle vient de donner.
    """
    last = account.bank_day
    if last is None or reading.first <= (first := last - OVERLAP):
        return account
    known: list[Period] = []
    for period in account.known:
        # Ceux d'un relevé, qui finit par un solde, ne changent plus.
        if period.closing is not None or period.last < first or last < period.first:
            known.append(period)
            continue
        if period.first < first:
            known.append(replace(period, last=first - _NEXT_DAY))
        if last < period.last:
            known.append(replace(period, first=last + _NEXT_DAY, opening=None))
    return replace(account, known=tuple(known))


def is_surely_missing(before: Period, after: Period) -> bool:
    """Vrai si leurs soldes prouvent qu'il s'est passé quelque chose entre ces deux périodes.

    Args:
        before: La première.
        after: La suivante.
    """
    return None not in (before.closing, after.opening) and before.closing != after.opening


def _follows(before: Period, after: Period) -> bool:
    # Deux soldes nuls ne prouveraient rien : beaucoup de comptes passent par zéro.
    is_same = bool(before.closing) and before.closing == after.opening
    return after.first - before.last <= (_SHORT_SILENCE if is_same else _NEXT_DAY)


def _join(before: Period, after: Period) -> Period:
    """Une seule période, à partir de deux qui se suivent ou se recouvrent."""
    last, both = max(before.last, after.last), (before, after)
    openings = [each.opening for each in both if each.first == before.first]
    closings = [each.closing for each in both if each.last == last]
    return Period(
        before.first,
        last,
        opening=next((amount for amount in openings if amount is not None), None),
        closing=next((amount for amount in closings if amount is not None), None),
    )
