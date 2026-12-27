"""Résume les cours de chaque jour en un cours par semaine, comparables d'un bout à l'autre.

Mesurer un risque demande des variations entre les mêmes dates pour tous les titres. Chaque jour
serait trop fin : en Europe, beaucoup d'actions étrangères ne s'échangent pas tous les jours.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import date
from itertools import pairwise

from modules.portfolio.entities.corporate_action import PriceJump, Verdict, is_jump
from modules.portfolio.entities.price_history import PriceHistory, Split, friday_of
from modules.portfolio.use_cases.adjust_prices import is_real_move, shares_for_one

# Un cours sert à calculer des variations : cinq chiffres suffisent largement.
_DIGITS = 5


def keep_weeks(
    prices: Mapping[date, float], jumps: Collection[PriceJump], weeks: Sequence[date]
) -> PriceHistory:
    """Garde le dernier cours de chaque semaine.

    Args:
        prices: Cours de clôture bruts en euros, par jour. Au moins un.
        jumps: Sauts de prix déjà expliqués.
        weeks: Vendredi de chaque semaine voulue, dans l'ordre.
    """
    last = max(prices)
    # Ce qui se passe au milieu d'une division n'a pas d'échelle sûre : ces jours sont retirés.
    known = [
        (day, prices[day] / shares)
        for day in sorted(prices)
        if (shares := shares_for_one(day, jumps)) is not None
    ]
    broken_on = max(
        (
            after
            for (before, old), (after, new) in pairwise(known)
            if is_jump(old, new) and not is_real_move(before, after, jumps)
        ),
        default=None,
    )
    by_week = {
        friday_of(day): float(f"{price:.{_DIGITS}g}")
        for day, price in known
        if broken_on is None or day >= broken_on
    }
    splits = tuple(
        Split(jump.first_new_day, jump.ratio)
        for jump in sorted(jumps, key=lambda jump: jump.first_new_day)
        if jump.verdict is Verdict.SPLIT and jump.first_new_day <= last
    )
    return PriceHistory(last, prices[last], tuple(map(by_week.get, weeks)), splits, broken_on)
