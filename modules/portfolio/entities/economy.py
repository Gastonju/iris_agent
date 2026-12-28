"""L'économie en quelques chiffres officiels : taux, prix, croissance, et paris des fonds.

Tous les taux et toutes les parts s'écrivent ainsi : 0,02 pour 2 %.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from modules.portfolio.entities.trend import Topic

# Un tel écart change le prix des emprunts déjà émis ; plus petit, c'est le bruit de l'année.
_CLEAR_MOVE = 0.0025
# Neuf semaines sur dix des trois dernières années étaient moins extrêmes.
_CROWDED = 0.9
# Un écart plus petit ne dit rien : celui du pétrole bouge d'autant en une semaine ordinaire.
_CLEAR_GAP = 0.01


class Zone(StrEnum):
    """Zone dont Iris suit les taux."""

    EURO_AREA = "euro_area"
    UNITED_STATES = "united_states"


class Direction(StrEnum):
    """Ce qu'un taux a fait en un an."""

    UP = "up"
    DOWN = "down"
    STABLE = "stable"
    UNKNOWN = "unknown"


class Crowd(StrEnum):
    """De quel côté penchent les fonds qui parient, comparé à leurs trois dernières années.

    Bien moins acheteurs que d'habitude ne veut pas dire vendeurs : seul `Position.net` le dit.
    """

    MORE_BUYING = "more_buying"
    LESS_BUYING = "less_buying"
    USUAL = "usual"


class Fullness(StrEnum):
    """Où en est une réserve, comparée à d'habitude à la même date."""

    MORE = "more"
    LESS = "less"
    USUAL = "usual"


@dataclass(frozen=True)
class Level:
    """Un taux à une date, et sa valeur un an plus tôt, `None` si elle manque."""

    day: date
    value: float
    year_ago: float | None = None

    @property
    def direction(self) -> Direction:
        """Hausse ou baisse sur un an."""
        if self.year_ago is None:
            return Direction.UNKNOWN
        change = self.value - self.year_ago
        if abs(change) < _CLEAR_MOVE:
            return Direction.STABLE
        return Direction.UP if change > 0 else Direction.DOWN


@dataclass(frozen=True)
class Rates:
    """Ce que rapporte l'argent prêté dans une zone.

    Attributes:
        zone: Laquelle.
        policy: Taux décidé par la banque centrale, `None` s'il n'est pas suivi.
        short: Emprunts d'État à trois mois. C'est ce que rapporte l'argent sans prendre de risque.
        two_years: Emprunts d'État à deux ans.
        ten_years: Emprunts d'État à dix ans.
        real: Ce que rapportent dix ans une fois l'inflation attendue retirée. `None` s'il n'est pas
            suivi.
    """

    zone: Zone
    policy: Level | None
    short: Level
    two_years: Level
    ten_years: Level
    real: Level | None

    @property
    def is_inverted(self) -> bool:
        """Vrai si prêter deux ans rapporte plus que prêter dix ans."""
        return self.ten_years.value < self.two_years.value


@dataclass(frozen=True)
class Inflation:
    """Hausse des prix sur un an dans un pays, ou dans la zone euro (`EA`)."""

    place: str
    level: Level


@dataclass(frozen=True)
class Country:
    """Dernière année connue d'un pays. `growth` est celle de sa production, prix constants."""

    code: str
    growth_year: int
    growth: float
    inflation_year: int | None
    inflation: float | None


@dataclass(frozen=True)
class Position:
    """Paris des fonds spéculatifs sur les contrats à terme américains d'un sujet.

    Attributes:
        topic: Le sujet.
        day: Jour du relevé.
        net: Contrats achetés moins contrats vendus, en part de tous les contrats ouverts.
        rank: Part des semaines des trois dernières années où ils étaient moins acheteurs.
    """

    topic: Topic
    day: date
    net: float
    rank: float

    @property
    def crowd(self) -> Crowd:
        """Bien plus acheteurs, bien moins, ou comme d'habitude."""
        if self.rank >= _CROWDED:
            return Crowd.MORE_BUYING
        return Crowd.LESS_BUYING if self.rank <= 1 - _CROWDED else Crowd.USUAL


@dataclass(frozen=True)
class Storage:
    """Une réserve américaine, comparée à la moyenne des cinq années d'avant à cette date."""

    day: date
    from_usual: float

    @property
    def fullness(self) -> Fullness:
        """Plus pleine, moins pleine, ou comme d'habitude."""
        if abs(self.from_usual) < _CLEAR_GAP:
            return Fullness.USUAL
        return Fullness.MORE if self.from_usual > 0 else Fullness.LESS


@dataclass(frozen=True)
class EconomyBook:
    """Tout ce qu'Iris sait de l'économie. Une partie est vide si sa source n'a jamais répondu.

    Attributes:
        rates: Taux de chaque zone.
        inflation: Hausse des prix de chaque pays suivi.
        countries: Croissance de chaque pays suivi.
        positions: Paris des fonds sur chaque sujet.
        gas: Gaz en réserve.
        oil: Pétrole brut en réserve chez les sociétés.
        oil_emergency: Pétrole brut que l'État garde pour les urgences.
    """

    rates: tuple[Rates, ...] = ()
    inflation: tuple[Inflation, ...] = ()
    countries: tuple[Country, ...] = ()
    positions: tuple[Position, ...] = ()
    gas: Storage | None = None
    oil: Storage | None = None
    oil_emergency: Storage | None = None

    @property
    def is_empty(self) -> bool:
        """Vrai si rien n'est connu."""
        return self == EconomyBook()
