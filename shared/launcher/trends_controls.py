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


class LinkCheckItem(Protocol):
    """Un lien qu'on lit partout, mesuré de plusieurs façons.

    Toutes les forces vont de -1 (toujours à l'opposé) à 1 (toujours ensemble).
    """

    @property
    def link(self) -> str:
        """Lequel, parmi `links_card.LINK_REASONS`."""
        ...

    @property
    def first(self) -> str:
        """Un sujet, parmi `trends_page.TOPIC_LABELS`."""
        ...

    @property
    def second(self) -> str:
        """L'autre."""
        ...

    @property
    def state(self) -> str:
        """Ce qu'il faut en retenir, parmi `links_card.VERDICTS`."""
        ...

    @property
    def strength(self) -> float:
        """Sa force sur un an."""
        ...

    @property
    def low(self) -> float:
        """Le plus bas que la vraie force pourrait être, dans 95 cas sur 100."""
        ...

    @property
    def high(self) -> float:
        """Le plus haut."""
        ...

    @property
    def by_rank(self) -> float:
        """La même force, sans que quelques journées extrêmes puissent la fausser."""
        ...

    @property
    def half_year(self) -> float:
        """Sur les six derniers mois."""
        ...

    @property
    def quarter(self) -> float:
        """Sur les trois derniers mois."""
        ...

    @property
    def before(self) -> float:
        """Dans la première moitié de l'année."""
        ...

    @property
    def elsewhere(self) -> float | None:
        """Sur un an, dans l'autre devise, `None` si un des deux sujets y manque."""
        ...

    @property
    def steps(self) -> int:
        """Nombre de périodes de trois jours comparées."""
        ...

    @property
    def ahead(self) -> str | None:
        """Le sujet dont les mouvements ont annoncé ceux de l'autre, `None` presque toujours."""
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
    def caveats(self) -> Sequence[str]:
        """Ce qui le contredit, parmi `trends_page.CAVEAT_TEXTS`. Jamais vide."""
        ...

    @property
    def products(self) -> Sequence[ProductItem]:
        """Ce qui permet de l'acheter en bourse, le moins cher en premier."""
        ...


class ContractCaseItem(Protocol):
    """Un an avec le même écart entre un contrat à terme et le suivant."""

    @property
    def gap(self) -> float:
        """Ce que le contrat suivant coûte de plus : 0,01 pour 1 % de plus."""
        ...

    @property
    def results(self) -> Sequence[float]:
        """Gain du produit, pour chaque évolution du prix."""
        ...


class ContractStudyItem(Protocol):
    """Cas imaginés pour un produit qui suit des contrats à terme."""

    @property
    def interest(self) -> float | None:
        """Ce que rapporte en un an l'argent qui attend, `None` s'il n'est pas compté."""
        ...

    @property
    def fee(self) -> float | None:
        """Frais d'un an, `None` s'ils ne sont pas comptés."""
        ...

    @property
    def price_changes(self) -> Sequence[float]:
        """Évolutions du prix imaginées."""
        ...

    @property
    def cases(self) -> Sequence[ContractCaseItem]:
        """Les cas."""
        ...


class TrendBookItem(Protocol):
    """Tous les sujets, dans la devise choisie."""

    @property
    def prices_until(self) -> date:
        """Dernier jour de cours connu."""
        ...

    @property
    def month_start(self) -> date:
        """Premier jour du mois mesuré."""
        ...

    @property
    def world(self) -> GainsItem:
        """Évolution du fonds Monde, qui sert de comparaison."""
        ...

    @property
    def unrest(self) -> float:
        """Agitation de la bourse mondiale depuis trois mois : 1 si elle est comme d'habitude."""
        ...

    @property
    def trends(self) -> Sequence[TrendItem]:
        """Les sujets."""
        ...

    @property
    def checks(self) -> Sequence[LinkCheckItem]:
        """Les liens qu'on lit partout, vérifiés."""
        ...

    @property
    def other_currency(self) -> str:
        """Devise où ces liens sont mesurés une deuxième fois."""
        ...
