"""Retient de quels jours Iris connaît toutes les opérations d'un compte.

Sans cela, un mois à moitié importé passerait pour un mois où l'on a peu dépensé.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from modules.finance_tracker.entities.operation import Account, Period

_NEXT_DAY = timedelta(days=1)


def add_known_days(account: Account, period: Period) -> Account:
    """Le compte, dont ces jours sont connus aussi.

    Deux périodes n'en font qu'une si elles se touchent, ou si la seconde part du solde où la
    première s'arrête : rien ne s'est alors passé entre les deux.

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
    return is_same or after.first <= before.last + _NEXT_DAY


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
