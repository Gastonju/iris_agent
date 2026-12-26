"""Reconnaissance des exercices parmi toutes les périodes citées dans un rapport."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

# Un changement de date de clôture donne un exercice plus court ou plus long.
SHORTEST_YEAR_DAYS = 150
LONGEST_YEAR_DAYS = 550
_USUAL_YEAR_DAYS = 365
# Des sociétés ferment leurs comptes un samedi : la date écrite varie de quelques jours.
_GAP_DAYS = 7


def consecutive_years(periods: Iterable[tuple[date, date]]) -> list[tuple[date, date]]:
    """Garde les exercices qui se suivent, du plus récent au plus ancien.

    Un rapport cite aussi des semestres, des trimestres et des totaux depuis la création de
    la société. Un exercice commence juste après la fin du précédent : ce qui ne s'enchaîne
    pas est laissé de côté.

    Args:
        periods: Début et fin de chaque période pour laquelle un bénéfice est donné.
    """
    starts: dict[date, date] = {}
    for start, end in periods:
        days = (end - start).days
        if not SHORTEST_YEAR_DAYS <= days <= LONGEST_YEAR_DAYS:
            continue
        # Neuf mois et douze mois finissent parfois le même jour : l'année entière gagne.
        known = (end - starts[end]).days if end in starts else LONGEST_YEAR_DAYS * 2
        if abs(days - _USUAL_YEAR_DAYS) < abs(known - _USUAL_YEAR_DAYS):
            starts[end] = start
    years: list[tuple[date, date]] = []
    for end in sorted(starts, reverse=True):
        if not years or follows(end, years[-1][0]):
            years.append((starts[end], end))
    return years


def follows(end: date, next_start: date) -> bool:
    """Vrai si une période commence juste après la fin d'une autre, à quelques jours près.

    Args:
        end: Dernier jour de la plus ancienne.
        next_start: Premier jour de la suivante.
    """
    return abs((next_start - end).days - 1) <= _GAP_DAYS
