"""Taux de change officiels, jour par jour."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

from modules.portfolio.entities.currency import Currency

# Un week-end de Pâques dure quatre jours. Au-delà, le taux n'est plus celui de ce jour-là.
_OLDEST_NEIGHBOUR = timedelta(days=7)


@dataclass(frozen=True)
class RateBook:
    """Taux de la Banque centrale européenne.

    Attributes:
        days: Jours connus, du plus ancien au plus récent.
        rates: Pour chaque devise, ses unités pour un euro, jour par jour. `None` si elle n'était
            pas encore suivie. L'euro n'y est pas.
    """

    days: tuple[date, ...]
    rates: Mapping[str, tuple[float | None, ...]]

    @property
    def currencies(self) -> tuple[str, ...]:
        """Devises connues, l'euro en premier."""
        return (Currency.EURO, *self.rates)

    def change(self, source: str, target: str, day: date) -> float | None:
        """Valeur d'une unité de `source` en `target`, ce jour-là.

        Args:
            source: Devise de départ, en trois lettres.
            target: Devise voulue.
            day: Le jour. Un jour férié prend le taux de la veille.

        Returns:
            `None` si l'une des deux n'est pas connue à cette date.
        """
        if source == target:
            return 1.0
        before, after = (self._units(currency, day) for currency in (source, target))
        return None if before is None or after is None else after / before

    def published_on(self, day: date) -> date | None:
        """Jour des taux qui servent pour un jour donné, `None` s'il n'y en a pas d'assez proche.

        Args:
            day: Le jour. Un jour férié prend les taux de la veille.
        """
        index = bisect_right(self.days, day) - 1
        if index < 0 or day - self.days[index] > _OLDEST_NEIGHBOUR:
            return None
        return self.days[index]

    def _units(self, currency: str, day: date) -> float | None:
        if currency == Currency.EURO:
            return 1.0
        known = self.published_on(day)
        if known is None or currency not in self.rates:
            return None
        return self.rates[currency][bisect_right(self.days, known) - 1]
