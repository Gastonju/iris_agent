"""Ce que la fenêtre d'Iris peut lire du contenu des fonds."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Protocol


class HeldCompanyItem(Protocol):
    """Une société dans un fonds."""

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def weight(self) -> float:
        """Sa part du fonds."""
        ...


class ContentsItem(Protocol):
    """Contenu d'un indice, lu dans le rapport d'un fonds américain."""

    @property
    def fund(self) -> str:
        """Nom de ce fonds."""
        ...

    @property
    def day(self) -> date:
        """Jour de l'inventaire."""
        ...

    @property
    def page(self) -> str:
        """Page de ce rapport."""
        ...

    @property
    def companies(self) -> int:
        """Nombre de sociétés."""
        ...

    @property
    def largest(self) -> Sequence[HeldCompanyItem]:
        """Les plus grosses, dans l'ordre."""
        ...

    @property
    def countries(self) -> Mapping[str, float]:
        """Part de chaque pays, en deux lettres. Vide : inconnu."""
        ...

    @property
    def currencies(self) -> Mapping[str, float]:
        """Part de chaque monnaie, en trois lettres."""
        ...


class IndexItem(Protocol):
    """Indice que suit un fonds."""

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def is_same(self) -> bool:
        """Faux si Iris ne connaît que le contenu d'un indice voisin."""
        ...


class InsideItem(Protocol):
    """Ce qu'il y a dans un fonds."""

    @property
    def index(self) -> IndexItem:
        """L'indice qu'il suit."""
        ...

    @property
    def contents(self) -> ContentsItem:
        """Son contenu."""
        ...

    @property
    def is_by_contract(self) -> bool:
        """Vrai s'il reçoit sans doute le résultat de l'indice par contrat."""
        ...


class IndexPriceItem(Protocol):
    """Prix des sociétés d'un indice, face à leurs bénéfices."""

    @property
    def earnings_multiple(self) -> float:
        """Années de bénéfices déjà faits que ce prix représente."""
        ...

    @property
    def covered(self) -> float:
        """Part du fonds dont Iris connaît le prix et les bénéfices."""
        ...


class IndexFundItem(Protocol):
    """Un ETF comparé à ceux du même indice."""

    @property
    def isin(self) -> str:
        """Son code."""
        ...

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def index(self) -> str:
        """Nom de l'indice."""
        ...

    @property
    def income(self) -> str:
        """Ce qu'il fait des dividendes, parmi `securities_page.INCOME_LABELS`."""
        ...

    @property
    def places(self) -> int:
        """Nombre de lieux d'Europe où il s'échange."""
        ...

    @property
    def likeness(self) -> str:
        """Ce que ses cours montrent : `alike`, `hedged`, `apart` ou `unknown`."""
        ...

    @property
    def gap(self) -> float | None:
        """Ce qu'il fait de plus que le milieu des autres, par an."""
        ...

    @property
    def margin(self) -> float | None:
        """Erreur possible sur cet écart."""
        ...


class PeersItem(Protocol):
    """Un ETF parmi ceux qui font la même promesse."""

    @property
    def own(self) -> IndexFundItem:
        """Lui."""
        ...

    @property
    def others(self) -> Sequence[IndexFundItem]:
        """Les autres, les plus échangés d'abord."""
        ...


class OwnedCompanyItem(Protocol):
    """Une société possédée, en direct ou à travers des fonds."""

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def share(self) -> float:
        """Sa part de tout l'argent."""
        ...

    @property
    def direct(self) -> float:
        """Ce qui, dans cette part, vient d'actions achetées en direct."""
        ...

    @property
    def funds(self) -> int:
        """Nombre de fonds qui la contiennent."""
        ...


class OverlapItem(Protocol):
    """Ce que deux fonds ont en commun."""

    @property
    def first(self) -> str:
        """Nom du premier."""
        ...

    @property
    def second(self) -> str:
        """Nom du second."""
        ...

    @property
    def share(self) -> float:
        """Part identique dans les deux, au moins."""
        ...

    @property
    def is_same_index(self) -> bool:
        """Vrai s'ils suivent le même indice."""
        ...

    @property
    def is_rough(self) -> bool:
        """Vrai si la part n'est qu'un ordre de grandeur."""
        ...


class OwnershipItem(Protocol):
    """Ce que la personne possède vraiment."""

    @property
    def covered(self) -> float:
        """Part de l'argent dont le contenu est connu."""
        ...

    @property
    def unknown(self) -> Sequence[str]:
        """Noms des fonds dont il ne l'est pas."""
        ...

    @property
    def largest(self) -> Sequence[OwnedCompanyItem]:
        """Les plus grosses sociétés, dans l'ordre."""
        ...

    @property
    def overlaps(self) -> Sequence[OverlapItem]:
        """Fonds qui se ressemblent, les plus proches en premier."""
        ...
