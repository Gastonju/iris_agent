"""Ce que l'onglet « Économie » lit du Portfolio, sans connaître le module."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Protocol


class LevelItem(Protocol):
    """Un taux à une date : 0,02 pour 2 %."""

    @property
    def day(self) -> date:
        """Sa date."""
        ...

    @property
    def value(self) -> float:
        """Sa valeur."""
        ...

    @property
    def year_ago(self) -> float | None:
        """Sa valeur un an plus tôt, `None` si elle manque."""
        ...

    @property
    def direction(self) -> str:
        """Ce qu'il a fait en un an, parmi `economy_page.RATE_TEXTS`."""
        ...


class RatesItem(Protocol):
    """Ce que rapporte l'argent prêté à un État."""

    @property
    def zone(self) -> str:
        """Où, parmi `economy_page.ZONE_LABELS`."""
        ...

    @property
    def policy(self) -> LevelItem | None:
        """Taux décidé par la banque centrale, `None` s'il n'est pas suivi."""
        ...

    @property
    def short(self) -> LevelItem:
        """À trois mois."""
        ...

    @property
    def two_years(self) -> LevelItem:
        """À deux ans."""
        ...

    @property
    def ten_years(self) -> LevelItem:
        """À dix ans."""
        ...

    @property
    def real(self) -> LevelItem | None:
        """À dix ans, sans l'inflation attendue. `None` s'il n'est pas suivi."""
        ...

    @property
    def is_inverted(self) -> bool:
        """Prêter deux ans rapporte plus que prêter dix ans."""
        ...


class InflationItem(Protocol):
    """Hausse des prix sur un an."""

    @property
    def place(self) -> str:
        """Pays, parmi `economy_page.PLACE_LABELS`."""
        ...

    @property
    def level(self) -> LevelItem:
        """La hausse."""
        ...


class CountryItem(Protocol):
    """Dernière année connue d'un pays."""

    @property
    def code(self) -> str:
        """Pays, parmi `economy_page.PLACE_LABELS`."""
        ...

    @property
    def growth_year(self) -> int:
        """Année de sa croissance."""
        ...

    @property
    def growth(self) -> float:
        """Sa croissance."""
        ...

    @property
    def inflation_year(self) -> int | None:
        """Année de sa hausse des prix."""
        ...

    @property
    def inflation(self) -> float | None:
        """Sa hausse des prix."""
        ...


class PositionItem(Protocol):
    """Où sont les fonds spéculatifs sur un sujet."""

    @property
    def topic(self) -> str:
        """Lequel, parmi `trends_page.TOPIC_LABELS`."""
        ...

    @property
    def day(self) -> date:
        """Jour du relevé."""
        ...

    @property
    def net(self) -> float:
        """Contrats achetés moins vendus, en part de tous les contrats."""
        ...

    @property
    def rank(self) -> float:
        """Part des semaines depuis trois ans où ils étaient moins acheteurs."""
        ...

    @property
    def crowd(self) -> str:
        """Leur camp, parmi `economy_page.CROWD_LABELS`."""
        ...


class StorageItem(Protocol):
    """Une réserve américaine, de gaz ou de pétrole."""

    @property
    def day(self) -> date:
        """Jour du relevé."""
        ...

    @property
    def from_usual(self) -> float:
        """Écart avec la moyenne des cinq années d'avant."""
        ...

    @property
    def fullness(self) -> str:
        """Où elle en est, parmi `economy_page.STORAGE_TEXTS`."""
        ...


class EconomyBookItem(Protocol):
    """Tous les chiffres. Une partie est vide si sa source n'a pas répondu."""

    @property
    def rates(self) -> Sequence[RatesItem]:
        """Taux de chaque zone."""
        ...

    @property
    def inflation(self) -> Sequence[InflationItem]:
        """Hausse des prix, le mois dernier."""
        ...

    @property
    def countries(self) -> Sequence[CountryItem]:
        """Croissance de quelques pays."""
        ...

    @property
    def positions(self) -> Sequence[PositionItem]:
        """Paris des fonds."""
        ...

    @property
    def gas(self) -> StorageItem | None:
        """Réserves de gaz américaines."""
        ...

    @property
    def oil(self) -> StorageItem | None:
        """Pétrole brut des sociétés américaines."""
        ...

    @property
    def oil_emergency(self) -> StorageItem | None:
        """Pétrole brut que l'État américain garde pour les urgences."""
        ...
