"""Prix comparables d'un bout à l'autre d'une série, malgré les divisions et les dividendes.

Trois séries, jamais mélangées : le prix vu en bourse ce jour-là, le prix corrigé des divisions,
et le prix corrigé des divisions et des dividendes, qui mesure ce qu'un actionnaire a gagné. Une
correction incertaine n'est pas faite : le prix corrigé est alors absent, jamais approximatif.
"""

from __future__ import annotations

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
    for day in sorted(prices, reverse=True):
        raw = prices[day]
        ratio = shares_for_one(day, jumps)
        adjusted = raw / ratio if ratio is not None else None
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


def shares_for_one(day: date, jumps: Collection[PriceJump]) -> float | None:
    """Actions d'aujourd'hui pour une action de ce jour-là, `None` au milieu d'une division.

    Args:
        day: Jour passé.
        jumps: Sauts de prix du titre.
    """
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
