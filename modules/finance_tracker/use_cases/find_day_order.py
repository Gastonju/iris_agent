"""« 03/04/2026 » : le 3 avril, ou le 4 mars ? C'est l'ensemble du relevé qui le dit."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date
from itertools import pairwise

from modules.finance_tracker.use_cases.statement_cells import read_day
from shared.table_cells import Cell, Habits, find_habits


def find_day_order(
    days: Sequence[Cell], sums: Iterable[Cell], today: date, known: bool | None = None
) -> tuple[bool | None, bool]:
    """Cherche une preuve : un nombre plus grand que 12, un pays, le futur, ou l'ordre des lignes.

    Args:
        days: Colonne du jour, dans l'ordre du relevé.
        sums: Des montants : là où la virgule précède les centimes, le jour précède le mois.
        today: Date du jour.
        known: Ce qui a été retenu pour cette banque, `None` si la question ne s'est pas posée.

    Returns:
        Vrai si le mois est écrit avant le jour, `None` si rien ne le prouve ou si la question ne se
        pose pas. Puis vrai s'il faut la poser à la personne.
    """
    written = find_habits(set(days))
    if written.is_order_sure:
        # « 28/12/2026 » ne se lit que d'une façon : même une réponse plus ancienne n'y peut rien.
        return written.month_first, False
    if known is not None or not any(map(written.has_two_days, days)):
        return known, False
    habits = find_habits({*days, *sums})
    if habits.is_order_sure:
        return habits.month_first, False
    readings = {way: _read_all(days, way) for way in (False, True)}
    ways = [way for way, read in readings.items() if max(read, default=today) <= today]
    if len(ways) != 1:
        ways = [way for way in ways or readings if _are_in_order(readings[way])]
    return (ways[0], False) if len(ways) == 1 else (None, True)


def _read_all(cells: Iterable[Cell], month_first: bool) -> list[date]:
    habits = Habits(month_first=month_first)
    return [day for cell in cells if (day := read_day(cell, habits)) is not None]


def _are_in_order(days: Sequence[date]) -> bool:
    steps = list(pairwise(days))
    return all(day <= after for day, after in steps) or all(day >= after for day, after in steps)
