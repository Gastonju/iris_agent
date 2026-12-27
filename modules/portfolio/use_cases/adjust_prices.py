"""Prix comparables d'un bout à l'autre d'une série, malgré les divisions et les dividendes.

Trois séries, jamais mélangées : le prix vu en bourse ce jour-là, le prix corrigé des divisions,
et le prix corrigé des divisions et des dividendes, qui mesure ce qu'un actionnaire a gagné. Une
correction incertaine n'est pas faite : le prix corrigé est alors absent, jamais approximatif.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date

from modules.portfolio.entities.corporate_action import (
    CashDividend,
    PriceJump,
    Verdict,
    is_jump,
)


@dataclass(frozen=True)
class ComparablePrice:
    """Prix d'un jour. `None` : la correction n'est pas sûre, donc pas disponible."""

    day: date
    close_raw: float
    close_split_adjusted: float | None
    total_return_adjusted: float | None


def adjust_prices(
    prices: Mapping[date, float],
    jumps: Collection[PriceJump],
    dividends: Collection[CashDividend] | None,
) -> list[ComparablePrice]:
    """Ramène les prix passés à l'échelle du plus récent.

    Args:
        prices: Prix bruts, par jour de bourse.
        jumps: Sauts déjà expliqués, voir `find_splits`.
        dividends: Tous les dividendes de la période, ou `None` s'ils ne sont pas connus : une
            liste vide affirme qu'il n'y en a pas eu.

    Returns:
        Les prix, du plus ancien au plus récent.
    """
    found: list[ComparablePrice] = []
    paid_after = 1.0  # Part du prix qui reste une fois ôtés les dividendes versés depuis.
    split_known, dividends_known = True, dividends is not None
    newer: tuple[date, float] | None = None
    for day, adjusted in reversed(put_on_one_scale(prices, jumps).items()):
        raw = prices[day]
        if adjusted is not None:
            if newer and is_jump(adjusted, newer[1]) and not is_real_move(day, newer[0], jumps):
                split_known = False
            if newer:
                for dividend in dividends or ():
                    if day < dividend.ex_day <= newer[0]:
                        paid_after *= 1 - dividend.amount / raw
                        dividends_known = dividends_known and 0 < dividend.amount < raw
            newer = day, adjusted
        usable = adjusted if split_known else None
        total = usable * paid_after if usable is not None and dividends_known else None
        found.append(ComparablePrice(day, raw, usable, total))
    return found[::-1]


def put_on_one_scale(
    prices: Mapping[date, float], jumps: Collection[PriceJump]
) -> dict[date, float | None]:
    """Corrige chaque prix des divisions d'actions qui l'ont suivi.

    Args:
        prices: Prix bruts, par jour de bourse.
        jumps: Sauts de prix du titre.

    Returns:
        Les prix, du plus ancien au plus récent. `None` : ce jour-là n'a pas d'échelle sûre. C'est
        le cas au milieu d'une division, et la veille si le prix est déjà divisé : la bourse de
        Milan le publie souvent ainsi.
    """
    found: dict[date, float | None] = {}
    for day in sorted(prices):
        shares = _shares_for_one(day, jumps)
        found[day] = prices[day] / shares if shares is not None else None
    for jump in jumps:
        if jump.verdict is Verdict.SPLIT and _is_split_too_early(prices, jump):
            found[jump.last_old_day] = None
    return found


def _is_split_too_early(prices: Mapping[date, float], split: PriceJump) -> bool:
    """Vrai si le prix de la veille ressemble plus au nouveau prix qu'à l'ancien."""
    eve = prices.get(split.last_old_day)
    first = min((day for day in prices if day >= split.first_new_day), default=None)
    if eve is None or first is None:
        return False
    change = math.log(prices[first] / eve)
    return abs(change) < abs(change + math.log(split.ratio))


def _shares_for_one(day: date, jumps: Collection[PriceJump]) -> float | None:
    """Actions d'aujourd'hui pour une action de ce jour-là, `None` au milieu d'une division."""
    ratio = 1.0
    for jump in jumps:
        if jump.verdict is not Verdict.SPLIT or day >= jump.first_new_day:
            continue
        if day > jump.last_old_day:
            return None
        ratio *= jump.ratio
    return ratio


def is_real_move(day: date, newer: date, jumps: Collection[PriceJump]) -> bool:
    """Vrai si le marché explique le saut entre ces deux jours.

    Args:
        day: Jour d'avant le saut.
        newer: Jour d'après.
        jumps: Sauts de prix du titre.
    """
    return any(
        jump.verdict is Verdict.MARKET_MOVE
        and jump.last_old_day < newer
        and day < jump.first_new_day
        for jump in jumps
    )
