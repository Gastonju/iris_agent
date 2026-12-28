"""Complète les chiffres d'hier par ceux de cette nuit, et laisse tomber ce qui a trop vieilli.

Une source en panne n'efface pas ce qu'elle avait donné : chaque chiffre est montré avec sa date.
Trop vieux, il disparaît, plutôt que de passer pour un chiffre du jour.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date, timedelta
from typing import TypeVar

from modules.portfolio.entities.economy import EconomyBook, Storage

_T = TypeVar("_T")
_OLDEST_RATES = timedelta(days=20)
# Un indice de prix sort un mois après, et une grève peut en faire sauter un.
_OLDEST_INFLATION = timedelta(days=120)
_OLDEST_WEEKLY = timedelta(days=30)
# La Banque mondiale publie une année au milieu de la suivante, parfois plus tard.
_OLDEST_YEAR = 3


def update_economy(known: EconomyBook, fresh: EconomyBook, today: date) -> EconomyBook:
    """Assemble les deux.

    Args:
        known: Ce qui est publié.
        fresh: Ce qui a été lu cette nuit. Une partie vide n'a pas répondu.
        today: Jour en cours.
    """
    return EconomyBook(
        rates=_latest(
            (*known.rates, *fresh.rates),
            lambda rates: rates.zone,
            lambda rates: today - rates.ten_years.day <= _OLDEST_RATES,
        ),
        inflation=_latest(
            (*known.inflation, *fresh.inflation),
            lambda found: found.place,
            lambda found: today - found.level.day <= _OLDEST_INFLATION,
        ),
        countries=_latest(
            fresh.countries or known.countries,
            lambda country: country.code,
            lambda country: today.year - country.growth_year <= _OLDEST_YEAR,
        ),
        positions=_latest(
            (*known.positions, *fresh.positions),
            lambda position: position.topic,
            lambda position: today - position.day <= _OLDEST_WEEKLY,
        ),
        gas=_recent(fresh.gas or known.gas, today),
        oil=_recent(fresh.oil or known.oil, today),
        oil_emergency=_recent(fresh.oil_emergency or known.oil_emergency, today),
    )


def _recent(storage: Storage | None, today: date) -> Storage | None:
    """La réserve, `None` si son relevé a trop vieilli."""
    return storage if storage and today - storage.day <= _OLDEST_WEEKLY else None


def _latest(
    items: Iterable[_T], key: Callable[[_T], str], is_recent: Callable[[_T], bool]
) -> tuple[_T, ...]:
    """Garde le dernier de chaque sorte, dans l'ordre où elles sont apparues."""
    return tuple(item for item in {key(item): item for item in items}.values() if is_recent(item))
