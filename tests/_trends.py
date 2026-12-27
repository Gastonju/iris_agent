"""Cours inventés pour mesurer des tendances, et tendances toutes prêtes pour la page."""

from __future__ import annotations

import math
import random
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, timedelta

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.trend import (
    Caveat,
    Gains,
    KnownLink,
    Link,
    LinkCheck,
    LinkState,
    Product,
    Topic,
    Trend,
    TrendBook,
    TrendKind,
)
from modules.portfolio.use_cases.trend_recipes import RECIPES
from tests._ideas import LAST_DAY

BRENT = "JE00B78CGV99"
_CODES = {recipe.currency for recipe in RECIPES.values() if recipe.currency}


def days(count: int = 380, last: date = LAST_DAY) -> list[date]:
    """Jours de bourse, du plus ancien au dernier."""
    every = (last - timedelta(back) for back in range(count, -1, -1))
    return [day for day in every if day.weekday() < 5]


def walk(
    seed: int,
    size: float = 0.01,
    drift: float = 0.0,
    follows: Mapping[date, float] | None = None,
    share: float = 1.0,
    last: date = LAST_DAY,
) -> dict[date, float]:
    """Prix qui bouge au hasard, toujours le même hasard, en suivant parfois un autre prix.

    Args:
        seed: Choisit le hasard.
        size: Taille des mouvements d'un jour.
        drift: Hausse de chaque jour.
        follows: Autre prix, dont chaque mouvement est repris.
        share: Part reprise, négative pour bouger à l'envers.
        last: Dernier jour.
    """
    noise, price, found = random.Random(seed), 100.0, {}  # noqa: S311
    before: date | None = None
    for day in days(last=last):
        move = noise.gauss(drift, size)
        if follows is not None and before is not None:
            move += share * math.log(follows[day] / follows[before])
        price *= math.exp(move)
        found[day], before = price, day
    return found


def rates(**changes: Mapping[date, float]) -> dict[date, dict[str, float]]:
    """Taux de change tranquilles de toutes les devises suivies, sauf celles données."""
    series = {
        code: changes.get(code) or walk(1_000 + rank, 0.003)
        for rank, code in enumerate(sorted(_CODES - {Currency.EURO}))
    }
    return {
        day: {"EUR": 1.0, **{code: known[day] for code, known in series.items()}} for day in days()
    }


def trend(topic: Topic = Topic.OIL, **changes: object) -> Trend:
    """Tendance complète, telle que la nuit la donne."""
    base = Trend(
        topic=topic,
        kind=TrendKind.RAW_MATERIAL,
        price_day=LAST_DAY,
        measured_with=BRENT,
        gains=Gains(0.06, 0.46, 1.22),
        fall=-0.14,
        shake=3.5,
        links=(Link(Topic.ENERGY, 0.65), Link(Topic.INDIA, -0.62)),
        caveats=(Caveat.ALREADY_UP, Caveat.SHAKY, Caveat.CONTRACTS),
        products=(
            Product(BRENT, "WisdomTree Brent Crude Oil", 0.0049),
            Product("GB00B15KXV33", "WisdomTree WTI Crude Oil", None),
        ),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def currency_trend(topic: Topic = Topic.CANADIAN_DOLLAR, **changes: object) -> Trend:
    """Tendance d'une devise : elle n'a aucun produit."""
    base = trend(
        topic,
        kind=TrendKind.CURRENCY,
        measured_with="",
        gains=Gains(0.02, 0.05, 0.05),
        fall=0.0,
        shake=0.3,
        links=(Link(Topic.OIL, 0.54),),
        caveats=(Caveat.NOT_A_PLACEMENT,),
        products=(),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def link_check(**changes: object) -> LinkCheck:
    """Le lien entre le pétrole et le dollar canadien, vu en euros et presque plus en dollars."""
    base = LinkCheck(
        link=KnownLink.OIL_AND_CANADIAN_DOLLAR,
        first=Topic.OIL,
        second=Topic.CANADIAN_DOLLAR,
        is_same_way=True,
        state=LinkState.ONE_CURRENCY,
        strength=0.54,
        low=0.37,
        high=0.68,
        by_rank=0.44,
        half_year=0.57,
        quarter=0.64,
        before=0.51,
        elsewhere=0.22,
        steps=86,
        ahead=None,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def trend_book(*trends: Trend, **changes: object) -> TrendBook:
    """Le pétrole et le dollar canadien, sauf pour ce qui est changé."""
    base = TrendBook(
        prices_until=LAST_DAY,
        world=Gains(0.05, 0.07, 0.18),
        unrest=1.1,
        trends=trends or (trend(), currency_trend()),
        checks=(link_check(),),
        other_currency=Currency.DOLLAR,
    )
    return replace(base, **changes)  # type: ignore[arg-type]
