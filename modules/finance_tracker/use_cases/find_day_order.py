"""« 03/04/2026 » : le 3 avril, ou le 4 mars ? C'est l'ensemble du relevé qui le dit."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, timedelta

from modules.finance_tracker.use_cases.statement_cells import read_day
from shared.table_cells import Cell, Habits, find_habits

# Des cartes écrivent un achat au jour où il sera débité, un mois et demi plus tard.
_LATEST = timedelta(days=45)


def find_day_order(
    days: Sequence[Cell],
    sums: Iterable[Cell],
    today: date,
    known: bool | None = None,
    answer: bool | None = None,
) -> tuple[bool | None, bool]:
    """Cherche une preuve : un nombre plus grand que 12, un pays, ou un jour bien trop lointain.

    Des lignes bien rangées n'en sont pas une : elles le sont parfois par hasard dans l'autre sens.

    Args:
        days: Colonne du jour.
        sums: Des montants : là où la virgule précède les centimes, le jour précède le mois.
        today: Date du jour.
        known: Ce qui a été retenu d'un relevé d'avant, `None` si rien ne l'a été. Deux banques ont
            parfois les mêmes intitulés : ce relevé peut dire le contraire.
        answer: Ce que la personne vient de répondre, `None` si elle ne l'a pas encore fait.

    Returns:
        Vrai si le mois est écrit avant le jour, `None` si rien ne le dit. Puis vrai si la question
        se pose, même quand elle a déjà sa réponse.
    """
    written = find_habits(set(days))
    if written.is_order_sure:
        # « 28/12/2026 » ne se lit que d'une façon : aucune réponse n'y peut rien.
        return written.month_first, False
    if not any(map(written.has_two_days, days)):
        return known, False
    habits = find_habits({*days, *sums})
    if habits.is_order_sure:
        return habits.month_first, False
    ways = [way for way in (False, True) if _is_possible(days, way, today)]
    if len(ways) == 1:
        return ways[0], False
    return known if answer is None else answer, True


def _is_possible(cells: Iterable[Cell], month_first: bool, today: date) -> bool:
    """Faux si une opération serait trop loin dans l'avenir."""
    habits = Habits(month_first=month_first)
    days = (day for cell in cells if (day := read_day(cell, habits)) is not None)
    return max(days, default=today) <= today + _LATEST
