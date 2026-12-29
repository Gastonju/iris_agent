"""Lit, dans les annonces d'une société, les ventes qu'elle prévoit pour le prochain trimestre."""

from __future__ import annotations

from collections.abc import Iterable

from modules.portfolio.entities.idea import Announcement, SalesForecast
from modules.portfolio.entities.statement import StatementHistory


def read_sales_forecast(
    announcements: Iterable[Announcement], history: StatementHistory
) -> SalesForecast | None:
    """Ventes prévues pour le trimestre qui suit le dernier publié : lues juste, ou pas du tout.

    Args:
        announcements: Ses annonces de résultats, dans n'importe quel ordre.
        history: Ses comptes. Elle a au moins un trimestre.
    """
    return None
