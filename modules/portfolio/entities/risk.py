"""Risque d'un portefeuille : ce qu'aurait donné sa composition d'aujourd'hui ces derniers mois."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from modules.portfolio.entities.fund_contents import Ownership
from modules.portfolio.entities.holding import Valuation, ValuePath


class Light(StrEnum):
    """Voyant d'un risque."""

    GREEN = "green"
    AMBER = "amber"
    RED = "red"


@dataclass(frozen=True)
class RiskLine:
    """Ce qu'une ligne apporte au risque.

    Attributes:
        isin: Code du titre.
        name: Son nom.
        weight: Sa part dans l'argent mesuré.
        share: Sa part dans les mouvements. Négative si elle calme le reste.
    """

    isin: str
    name: str
    weight: float
    share: float


@dataclass(frozen=True)
class Fall:
    """Pire baisse, du plus haut au plus bas.

    Attributes:
        share: Sa taille, 0,1 pour 10 %.
        start: Vendredi du plus haut.
        end: Vendredi du plus bas.
        recovered_on: Vendredi où le plus haut a été retrouvé, `None` si ce n'est pas encore fait.
    """

    share: float
    start: date
    end: date
    recovered_on: date | None


@dataclass(frozen=True)
class Reward:
    """Ce qui a été gagné pour chaque unité de risque, sur un an (ratio de Sharpe).

    Attributes:
        value: Le ratio.
        low: Bas de la fourchette où se trouve sa vraie valeur 95 fois sur 100.
        high: Haut de cette fourchette.
        world: Celui d'un fonds Monde sur les mêmes semaines.
        is_clear: L'écart entre les deux est trop grand pour n'être que du hasard, 95 fois sur 100.
    """

    value: float
    low: float
    high: float
    world: float
    is_clear: bool


@dataclass(frozen=True)
class Risk:
    """Mesures d'un portefeuille.

    Attributes:
        since: Vendredi de départ des mesures.
        until: Vendredi de fin.
        weeks: Nombre de variations mesurées.
        covered: Part de l'argent qui a pu être mesurée.
        left_out: Noms des lignes trop récentes, trop peu échangées ou dont un cours est douteux.
        lines: Lignes mesurées, celle qui apporte le plus de risque en premier.
        bets: Nombre de paris vraiment différents.
        volatility: Ampleur habituelle des mouvements sur un an.
        bad_week: Perte dépassée une semaine sur vingt, en part de l'argent.
        awful_week: Perte moyenne de ces semaines-là.
        bad_weeks: Nombre de semaines d'où viennent ces deux pertes.
        fall: Pire baisse, `None` s'il n'y en a pas eu.
        beta: Mouvement quand un fonds Monde bouge de 1.
        world_share: Part des mouvements expliquée par ceux de ce fonds.
        reward: Rendement comparé au risque, `None` si le taux sans risque n'est pas connu.
        concentration: Une seule société porte-t-elle trop de risque ?
        diversification: Les lignes sont-elles de vrais paris différents ?
        movement: Le portefeuille bouge-t-il plus qu'un fonds Monde ?
    """

    since: date
    until: date
    weeks: int
    covered: float
    left_out: tuple[str, ...]
    lines: tuple[RiskLine, ...]
    bets: float
    volatility: float
    bad_week: float
    awful_week: float
    bad_weeks: int
    fall: Fall | None
    beta: float
    world_share: float
    reward: Reward | None
    concentration: Light
    diversification: Light
    movement: Light


class ShockKind(StrEnum):
    """Mauvaise nouvelle imaginée."""

    WORLD = "world"
    CURRENCY = "currency"
    LINE = "line"


@dataclass(frozen=True)
class Shock:
    """Ce que coûterait une mauvaise nouvelle.

    Attributes:
        kind: Laquelle.
        fall: Baisse imaginée, 0,2 pour 20 %.
        about: Devise ou société qui baisse, vide pour les bourses du monde.
        loss: Perte, dans la devise du portefeuille.
    """

    kind: ShockKind
    fall: float
    about: str
    loss: float


@dataclass(frozen=True)
class Review:
    """Un portefeuille vu sous tous ses angles.

    Attributes:
        valuation: Ce qu'il vaut, et de quoi il dépend.
        risk: Son risque, `None` s'il y a trop peu de recul.
        shocks: Ce que coûteraient de mauvaises nouvelles.
        ownership: Ce que la personne possède vraiment à travers ses fonds, `None` si aucun n'a pu
            être ouvert.
        path: Sa valeur semaine après semaine, `None` si une courbe ne montrerait rien.
        trails: Valeur d'un titre chaque semaine depuis un an, par code ISIN.
    """

    valuation: Valuation
    risk: Risk | None
    shocks: tuple[Shock, ...]
    ownership: Ownership | None = None
    path: ValuePath | None = None
    trails: Mapping[str, tuple[float, ...]] = field(default_factory=dict)
