"""Ce que l'onglet « Tendances » lit du Portfolio, sans connaître le module."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Protocol


class GainsItem(Protocol):
    """Évolution d'un prix : 0,1 pour une hausse de 10 %, `None` si elle n'est pas connue."""

    @property
    def month(self) -> float | None:
        """En un mois."""
        ...

    @property
    def half_year(self) -> float | None:
        """En six mois."""
        ...

    @property
    def year(self) -> float | None:
        """En un an."""
        ...


class LinkItem(Protocol):
    """Un autre sujet qui bouge avec celui-ci."""

    @property
    def topic(self) -> str:
        """L'autre sujet, parmi `trends_page.TOPIC_LABELS`."""
        ...

    @property
    def strength(self) -> float:
        """1 s'ils montent toujours ensemble, -1 s'ils s'opposent toujours, 0 sans lien."""
        ...


class ProductItem(Protocol):
    """Un ETF, ou un produit coté qui suit une matière première."""

    @property
    def isin(self) -> str:
        """Son code."""
        ...

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def fee(self) -> float | None:
        """Ses frais par an, en part du montant, `None` s'ils ne sont pas connus."""
        ...


class TrendItem(Protocol):
    """Un sujet, mesuré dans la devise choisie."""

    @property
    def topic(self) -> str:
        """Lequel, parmi `trends_page.TOPIC_LABELS`."""
        ...

    @property
    def kind(self) -> str:
        """Sa famille, parmi `trends_page.KIND_LABELS`."""
        ...

    @property
    def price_day(self) -> date:
        """Jour du dernier prix."""
        ...

    @property
    def measured_with(self) -> str:
        """Code du produit dont le prix est suivi, vide pour une devise."""
        ...

    @property
    def gains(self) -> GainsItem:
        """Évolution de ce prix."""
        ...

    @property
    def fall(self) -> float:
        """Écart avec son plus haut des six derniers mois."""
        ...

    @property
    def shake(self) -> float:
        """Taille de ses mouvements, comparée à celle du fonds Monde."""
        ...

    @property
    def links(self) -> Sequence[LinkItem]:
        """Ce qui bouge vraiment avec lui, le lien le plus fort en premier."""
        ...

    @property
    def absent_links(self) -> Sequence[LinkItem]:
        """Liens dont on parle souvent, mais que l'année écoulée ne montre pas."""
        ...

    @property
    def caveats(self) -> Sequence[str]:
        """Ce qui le contredit, parmi `trends_page.CAVEAT_TEXTS`. Jamais vide."""
        ...

    @property
    def products(self) -> Sequence[ProductItem]:
        """Ce qui permet de l'acheter en bourse, le moins cher en premier."""
        ...


class TrendBookItem(Protocol):
    """Tous les sujets, dans la devise choisie."""

    @property
    def prices_until(self) -> date:
        """Dernier jour de cours connu."""
        ...

    @property
    def world(self) -> GainsItem:
        """Évolution du fonds Monde, qui sert de comparaison."""
        ...

    @property
    def trends(self) -> Sequence[TrendItem]:
        """Les sujets."""
        ...
