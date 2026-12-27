"""Fiche d'un titre d'après ses seuls cours, qu'il s'agisse d'un ETF ou d'une action."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

from modules.portfolio.entities.fund_contents import Inside
from modules.portfolio.entities.holding import Exposure
from modules.portfolio.entities.index_fund import IndexPrice, Peers
from modules.portfolio.entities.risk import Risk
from modules.portfolio.entities.security import SecurityKind


@dataclass(frozen=True)
class Stretch:
    """Évolution sur une durée, sans les dividendes : 0,1 pour une hausse de 10 %.

    Attributes:
        weeks: Cette durée, en semaines finies.
        own: Celle du titre, `None` s'il est trop récent.
        world: Celle d'un fonds Monde.
    """

    weeks: int
    own: float | None
    world: float | None


@dataclass(frozen=True)
class PriceSheet:
    """Ce que les cours disent d'un titre.

    Attributes:
        isin: Son code.
        name: Son nom.
        kind: Sa nature.
        currency: Devise des prix et des évolutions.
        price: Dernier cours.
        price_day: Jour de ce cours.
        exposure: De quoi dépend sa valeur.
        stretches: Son évolution, de la durée la plus courte à la plus longue.
        weeks: Vendredis où il peut être comparé à un fonds Monde.
        own_path: Son évolution depuis le premier d'entre eux, à chacun d'eux.
        world_path: Celle du fonds Monde.
        shake: Ampleur de ses mouvements comparée à celle du fonds Monde : 2 s'il bouge deux fois
            plus. `None` s'il y a moins d'un an de cours.
        risk: Son risque, comme s'il était seul dans un portefeuille. `None` pour la même raison.
        broken_on: Jour d'un saut de prix que rien n'explique.
        is_world: Vrai si c'est lui, le fonds Monde.
        inside: Ce qu'il contient, si c'est un fonds dont Iris connaît l'indice.
        index_price: Prix de ce contenu face aux bénéfices, `None` si trop de sociétés manquent.
        priced_index: Nom de l'indice de ce prix. Ce n'est qu'un voisin du sien si Iris ne connaît
            pas le contenu exact.
        other_multiples: Années de bénéfices que coûtent les autres indices, par nom.
        peers: Les ETF qui suivent le même indice.
    """

    isin: str
    name: str
    kind: SecurityKind
    currency: str
    price: float
    price_day: date
    exposure: Exposure
    stretches: tuple[Stretch, ...]
    weeks: tuple[date, ...]
    own_path: tuple[float, ...]
    world_path: tuple[float, ...]
    shake: float | None
    risk: Risk | None
    broken_on: date | None
    is_world: bool
    inside: Inside | None = None
    index_price: IndexPrice | None = None
    priced_index: str = ""
    other_multiples: Mapping[str, float] = field(default_factory=dict)
    peers: Peers | None = None
