"""Ce que la fenêtre d'Iris peut lire de la recherche d'actions et d'ETF."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any, Protocol

from shared.launcher.company_controls import CompaniesControls
from shared.launcher.economy_controls import EconomyBookItem
from shared.launcher.holdings_controls import HoldingsControls
from shared.launcher.ideas_controls import IdeasControls
from shared.launcher.news_controls import NewsBookItem
from shared.launcher.plugins_controls import PluginsControls
from shared.launcher.price_controls import PriceSheetsControls
from shared.launcher.trends_controls import ContractStudyItem, TrendBookItem
from shared.launcher.young_controls import YoungBookItem
from shared.module_status import ModuleStatus


class SecurityItem(Protocol):
    """Ce que la page montre d'un titre."""

    @property
    def isin(self) -> str:
        """Son code, unique au monde."""
        ...

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def kind(self) -> str:
        """Sa nature, parmi `securities_page.KIND_LABELS`."""
        ...

    @property
    def income(self) -> str | None:
        """Ce qu'un ETF fait des dividendes, parmi `securities_page.INCOME_LABELS`."""
        ...


class SearchResultItem(Protocol):
    """Ce que la recherche a trouvé."""

    @property
    def securities(self) -> Sequence[SecurityItem]:
        """Les meilleurs titres, le plus probable en premier."""
        ...

    @property
    def total(self) -> int:
        """Nombre de titres trouvés, y compris ceux qui ne sont pas montrés."""
        ...

    @property
    def is_guess(self) -> bool:
        """Rien ne correspond exactement : ces noms y ressemblent."""
        ...

    @property
    def is_mistyped_isin(self) -> bool:
        """Le texte est un code ISIN qui contient une erreur."""
        ...

    @property
    def is_unknown_isin(self) -> bool:
        """C'est un code ISIN correct, d'un titre absent de la liste."""
        ...


class SecuritiesControls(Protocol):
    """La liste des titres échangés en Europe."""

    @property
    def changed(self) -> Any:
        """Signal Qt sans argument."""
        ...

    @property
    def status(self) -> ModuleStatus:
        """Prête, en préparation, ou absente."""
        ...

    @property
    def count(self) -> int:
        """Nombre de titres."""
        ...

    @property
    def listed_on(self) -> date | None:
        """Jour de la liste."""
        ...

    @property
    def notice(self) -> str:
        """Mention demandée par son fournisseur."""
        ...

    def open(self) -> None:
        """Prépare la liste, et en cherche une plus récente."""
        ...

    def find(self, text: str) -> SearchResultItem:
        """Cherche un titre par son nom ou son code."""
        ...

    def is_daily_bet(self, name: str, kind: str) -> bool:
        """Vrai pour un fonds qui multiplie les mouvements, ou qui parie sur la baisse."""
        ...


class PortfolioControls(IdeasControls, Protocol):
    """Tout ce que la fenêtre d'Iris peut lire et changer du Portfolio."""

    @property
    def needs_update(self) -> bool:
        """Les nouvelles données sont écrites pour un Iris plus récent que celui-ci."""
        ...

    @property
    def securities(self) -> SecuritiesControls:
        """Recherche d'une action ou d'un ETF."""
        ...

    @property
    def companies(self) -> CompaniesControls:
        """Fiche d'une société."""
        ...

    @property
    def price_sheets(self) -> PriceSheetsControls:
        """Fiche d'un titre d'après ses cours."""
        ...

    @property
    def holdings(self) -> HoldingsControls:
        """Portefeuille de la personne."""
        ...

    @property
    def plugins(self) -> PluginsControls:
        """Ce que la personne a branché : Claude, des méthodes, des sources de données."""
        ...

    @property
    def trends(self) -> TrendBookItem | None:
        """Tendances dans la devise choisie, `None` si rien n'est encore arrivé."""
        ...

    @property
    def are_trends_outdated(self) -> bool:
        """Leurs cours sont trop vieux pour être montrés."""
        ...

    @property
    def trend_notices(self) -> Sequence[str]:
        """Mentions demandées par les fournisseurs de ces données."""
        ...

    @property
    def news(self) -> NewsBookItem | None:
        """Ce dont parle la presse, `None` si rien n'est arrivé ou si c'est trop vieux."""
        ...

    @property
    def news_notices(self) -> Sequence[str]:
        """Mentions demandées par les fournisseurs de ces données."""
        ...

    @property
    def economy(self) -> EconomyBookItem | None:
        """Chiffres officiels de l'économie, `None` si rien n'est encore arrivé."""
        ...

    def contract_study(self, topic: str) -> ContractStudyItem | None:
        """Cas imaginés pour les produits d'un sujet qui suivent des contrats à terme.

        Args:
            topic: Sujet, parmi `trends_page.TOPIC_LABELS`.

        Returns:
            `None` si ses produits n'en suivent pas.
        """
        ...

    @property
    def economy_notices(self) -> Sequence[str]:
        """Mentions demandées par les fournisseurs de ces données."""
        ...

    @property
    def young(self) -> YoungBookItem | None:
        """Jeunes sociétés à surveiller, `None` si rien n'est encore arrivé."""
        ...

    @property
    def young_notices(self) -> Sequence[str]:
        """Mentions demandées par les fournisseurs de ces données."""
        ...
