"""Courbe d'un titre à côté de celle d'un fonds Monde, toutes deux parties de zéro."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from shared.i18n import long_date, tr
from shared.launcher.charts import LineChart, Series
from shared.launcher.ideas_page import percent
from shared.ui_theme.theme import Theme


class PriceChart(LineChart):
    """Deux courbes. Celle du titre est en couleur, l'autre en gris : elle sert de repère."""

    def __init__(
        self, theme: Theme, days: Sequence[date], own: Sequence[float], world: Sequence[float]
    ) -> None:
        """Prépare le dessin.

        Args:
            theme: Thème actif.
            days: Jour de chaque point, du plus ancien au plus récent. Deux au moins.
            own: Évolution du titre depuis le premier jour.
            world: Celle du fonds Monde.
        """

        def text_at(index: int) -> str:
            text = tr("{day} : {own}, fonds Monde {world}")
            return text.format(
                day=long_date(days[index]),
                own=percent(own[index], signed=True, decimals=1),
                world=percent(world[index], signed=True, decimals=1),
            )

        super().__init__(
            theme,
            days,
            (
                Series("", world, theme.slate_400, is_dashed=True),
                Series("", own, theme.chart[0], is_filled=True),
            ),
            lambda mark: percent(mark, signed=True),
            text_at,
        )
