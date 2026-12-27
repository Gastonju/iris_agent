"""Ce que la fenêtre d'Iris peut lire de la fiche d'un titre d'après ses cours."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, Protocol

from shared.launcher.fund_controls import IndexPriceItem, InsideItem, PeersItem
from shared.launcher.holdings_controls import RiskItem
from shared.module_status import ModuleStatus


class StretchItem(Protocol):
    """Évolution sur une durée."""

    @property
    def weeks(self) -> int:
        """Cette durée, parmi `price_page.STRETCH_LABELS`."""
        ...

    @property
    def own(self) -> float | None:
        """Celle du titre, `None` s'il est trop récent."""
        ...

    @property
    def world(self) -> float | None:
        """Celle d'un fonds Monde."""
        ...


class TitleExposureItem(Protocol):
    """De quoi dépend un titre."""

    @property
    def place(self) -> str:
        """Endroit, parmi `holdings_page.PLACE_LABELS`."""
        ...

    @property
    def currency(self) -> str | None:
        """Monnaie, `None` s'il y en a plusieurs ou si Iris ne sait pas."""
        ...

    @property
    def is_hedged(self) -> bool:
        """Le fonds annule les mouvements des autres monnaies."""
        ...


class PriceSheetItem(Protocol):
    """Ce que les cours disent d'un titre."""

    @property
    def currency(self) -> str:
        """Devise des prix et des évolutions."""
        ...

    @property
    def price(self) -> float:
        """Dernier cours."""
        ...

    @property
    def price_day(self) -> date:
        """Jour de ce cours."""
        ...

    @property
    def exposure(self) -> TitleExposureItem:
        """De quoi dépend sa valeur."""
        ...

    @property
    def stretches(self) -> Sequence[StretchItem]:
        """Son évolution, de la durée la plus courte à la plus longue."""
        ...

    @property
    def weeks(self) -> Sequence[date]:
        """Vendredis de la courbe."""
        ...

    @property
    def own_path(self) -> Sequence[float]:
        """Évolution du titre depuis le premier."""
        ...

    @property
    def world_path(self) -> Sequence[float]:
        """Celle d'un fonds Monde."""
        ...

    @property
    def shake(self) -> float | None:
        """Ampleur de ses mouvements comparée à celle du fonds Monde."""
        ...

    @property
    def risk(self) -> RiskItem | None:
        """Son risque, `None` avec moins d'un an de cours."""
        ...

    @property
    def broken_on(self) -> date | None:
        """Jour d'un saut de prix inexpliqué."""
        ...

    @property
    def is_world(self) -> bool:
        """C'est lui, le fonds Monde."""
        ...

    @property
    def inside(self) -> InsideItem | None:
        """Ce qu'il contient, si c'est un fonds dont Iris connaît l'indice."""
        ...

    @property
    def index_price(self) -> IndexPriceItem | None:
        """Prix de ce contenu face aux bénéfices, `None` si trop de sociétés manquent."""
        ...

    @property
    def priced_index(self) -> str:
        """Nom de l'indice de ce prix : le sien, ou un voisin."""
        ...

    @property
    def other_multiples(self) -> Mapping[str, float]:
        """Années de bénéfices que coûtent les autres indices, par nom."""
        ...

    @property
    def peers(self) -> PeersItem | None:
        """Les ETF qui suivent le même indice."""
        ...


class PriceSheetsControls(Protocol):
    """Les titres dont Iris suit le cours."""

    @property
    def changed(self) -> Any:
        """Signal Qt sans argument."""
        ...

    @property
    def status(self) -> ModuleStatus:
        """Cours prêts, en préparation, ou absents."""
        ...

    @property
    def notices(self) -> Sequence[str]:
        """Mentions demandées par les fournisseurs des données."""
        ...

    def open(self) -> None:
        """Va chercher les cours du jour s'il le faut."""
        ...

    def knows(self, isin: str) -> bool:
        """Vrai si la fiche de ce titre existe."""
        ...

    def read(self, isin: str, name: str, kind: str) -> PriceSheetItem | None:
        """Fiche d'un titre, `None` sans cours récent."""
        ...
