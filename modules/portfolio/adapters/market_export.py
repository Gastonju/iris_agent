"""La vie en bourse d'une société en données simples, à joindre à sa fiche.

Séparée des comptes : elle change chaque semaine, dépend de la devise de la personne, et manque
quand Iris n'a pas de cours.
"""

from __future__ import annotations

from typing import Any

from modules.portfolio.adapters.profile_export import write_share
from modules.portfolio.entities.price_sheet import PriceSheet
from modules.portfolio.entities.price_story import MarketView, MultipleRange, PriceMove

Row = dict[str, Any]


def export_market(view: MarketView) -> Row:
    """Range ce que disent les cours.

    Args:
        view: La vie en bourse d'une société.

    Returns:
        Un dictionnaire que `json.dumps` écrit tel quel.
    """
    return {
        "currency": view.reader_currency,
        "behaviour": view.sheet and _behaviour(view.sheet),
        "moves": [_move(move) for move in view.moves],
        "usual_multiple": view.usual_multiple and _range(view.usual_multiple),
    }


def _behaviour(sheet: PriceSheet) -> Row:
    risk = sheet.risk
    fall = risk.fall if risk else None
    return {
        "until": sheet.price_day.isoformat(),
        "stretches": [
            {
                "weeks": stretch.weeks,
                "own": write_share(stretch.own),
                "world": write_share(stretch.world),
            }
            for stretch in sheet.stretches
        ],
        "shake": write_share(sheet.shake),
        "since": risk and risk.since.isoformat(),
        "worst_fall": fall
        and {
            "share": write_share(fall.share),
            "start": fall.start.isoformat(),
            "end": fall.end.isoformat(),
            "recovered_on": fall.recovered_on and fall.recovered_on.isoformat(),
        },
    }


def _move(move: PriceMove) -> Row:
    return {
        "since": move.since.isoformat(),
        "until": move.until.isoformat(),
        "is_from_peak": move.is_from_peak,
        "base": move.base.value,
        "change": write_share(move.change),
        "results_change": write_share(move.results_change),
        "multiple_before": write_share(move.multiple_before),
        "multiple_now": write_share(move.multiple_now),
        "multiple_change": write_share(move.multiple_change),
        "currency_change": write_share(move.currency_change),
        "total_change": write_share(move.total_change),
        "cause": move.cause.value,
    }


def _range(found: MultipleRange) -> Row:
    return {
        "base": found.base.value,
        "low": write_share(found.low),
        "middle": write_share(found.middle),
        "high": write_share(found.high),
        "now": write_share(found.now),
        "weeks": found.weeks,
    }
