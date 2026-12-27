"""Ce que les dirigeants d'une société ont acheté et vendu, en quelques nombres."""

from __future__ import annotations

from collections.abc import Sequence

from modules.portfolio.entities.insider_trade import (
    InsiderBook,
    InsiderSide,
    InsiderSummary,
    InsiderTrade,
    TradeKind,
)


def sum_up_insiders(book: InsiderBook, company: str) -> InsiderSummary | None:
    """Compte leurs opérations sur toute la période lue.

    Args:
        book: Opérations de toutes les sociétés.
        company: Numéro de la société à la SEC.

    Returns:
        `None` si elle n'est pas suivie, ou si ses dirigeants ne déclarent peut-être rien à la SEC.
    """
    known = book.companies.get(company)
    if known is None or not known.has_filed:
        return None
    # Avant ce jour, seules les déclarations en retard sont connues : le total serait faux.
    trades = [trade for trade in known.trades if trade.day >= known.since]
    return InsiderSummary(
        known.since,
        book.until,
        _side([trade for trade in trades if trade.kind is TradeKind.BUY]),
        _side([trade for trade in trades if trade.kind is TradeKind.SELL]),
    )


def _side(trades: Sequence[InsiderTrade]) -> InsiderSide | None:
    if not trades:
        return None
    # Trois administrateurs du même fonds déclarent chacun la même vente de ce fonds. Deux ventes
    # directes du même montant sont, elles, bien deux ventes : le même jour de paie, souvent.
    counted = [trade for trade in trades if not trade.is_indirect]
    counted += {(trade.day, trade.value): trade for trade in trades if trade.is_indirect}.values()
    value = sum(trade.value for trade in counted)
    planned = sum(trade.value for trade in counted if trade.is_planned)
    return InsiderSide(len({trade.who for trade in trades}), value, planned / value)
