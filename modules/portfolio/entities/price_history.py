"""Cours d'un titre semaine après semaine, en euros."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

# Une bourse ferme quatre jours de suite au plus, et un petit titre ne s'échange pas chaque jour.
_OLDEST_PRICE = timedelta(days=14)


@dataclass(frozen=True)
class Split:
    """Division prouvée : `ratio` nouvelles actions pour une ancienne, à partir de `day`."""

    day: date
    ratio: float


@dataclass(frozen=True)
class PriceHistory:
    """Cours d'un titre.

    Attributes:
        day: Jour de son dernier cours.
        price: Ce cours, en euros.
        closes: Dernier cours de chaque semaine de la liste, en euros et à l'échelle du dernier.
            `None` : pas d'échange cette semaine-là, ou trop ancien pour être comparé.
        splits: Divisions prouvées, déjà corrigées dans `closes`.
        broken_on: Jour d'un saut de prix que rien n'explique. Les cours d'avant sont retirés : ils
            ne seraient peut-être pas comparables.
    """

    day: date
    price: float
    closes: tuple[float | None, ...]
    splits: tuple[Split, ...] = ()
    broken_on: date | None = None


@dataclass(frozen=True)
class HistoryBook:
    """Cours de tous les titres suivis.

    Attributes:
        until: Dernière séance lue.
        weeks: Vendredi de chaque semaine, du plus ancien au plus récent.
        histories: Cours de chaque titre, par code ISIN.
    """

    until: date
    weeks: tuple[date, ...]
    histories: Mapping[str, PriceHistory]

    @property
    def full_weeks(self) -> int:
        """Nombre de semaines finies : celle en cours ne se compare pas aux autres."""
        return len(self.weeks) - (self.weeks[-1] > self.until)

    def is_alive(self, isin: str) -> bool:
        """Vrai si ce titre a un cours assez récent pour valoir quelque chose.

        Args:
            isin: Son code.
        """
        known = self.histories.get(isin)
        return known is not None and self.until - known.day <= _OLDEST_PRICE


def friday_of(day: date) -> date:
    """Vendredi de la semaine d'un jour.

    Args:
        day: Un jour de bourse.
    """
    return day + timedelta(days=4 - day.weekday())
