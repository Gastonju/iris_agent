"""Trouve les tableaux d'opérations d'un relevé, et le texte écrit autour de chacun."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from modules.finance_tracker.entities.bank_statement import ColumnRole
from modules.finance_tracker.use_cases.account_titles import title_in, titles_in
from modules.finance_tracker.use_cases.column_contents import MONEY, Row
from modules.finance_tracker.use_cases.column_titles import TITLES, VALUE_DAY
from modules.finance_tracker.use_cases.find_columns import find_roles, is_understood
from modules.finance_tracker.use_cases.read_surroundings import balance_by_a_number, name_in
from modules.finance_tracker.use_cases.statement_cells import read_day, read_sum, read_text
from shared.table_cells import Habits, simple_text

_HABITS = Habits()
_DATA = re.compile(r"\W*\d")
_DIGIT = re.compile(r"\d")
# Un intitulé court : une phrase n'en est pas un.
_LONGEST_TITLE = 60
# Assez pour voir ce que contient une colonne.
_FEW_ROWS = 20
# Au-delà, ce n'est plus l'en-tête du relevé.
_MOST_ROWS_AROUND = 100
# Assez pour trouver la colonne des jours d'un tableau sans intitulés.
_MOST_ROWS_SEEN = 1000
_COLUMNS = frozenset(word for role in ColumnRole for word in TITLES.get(role, ()))
_DAYS = "|".join(TITLES[ColumnRole.DAY])
_SUMS = "|".join(word for role in MONEY for word in TITLES[role])
_NAMES_A_DAY = re.compile(rf"\b(?:{_DAYS})\b|{VALUE_DAY.pattern}")
_NAMES_A_SUM = re.compile(rf"\b(?:{_SUMS})\b")


@dataclass(frozen=True)
class Table:
    """Un tableau d'opérations.

    Attributes:
        titles: Ses intitulés, vides s'il n'en a pas.
        rows: Les lignes en dessous.
        before: Le texte écrit avant lui, et après le tableau précédent.
        heading: La ligne juste au-dessus de ses intitulés, si elle n'a qu'un texte.
    """

    titles: Row
    rows: Sequence[Row] = field(repr=False)
    before: Sequence[Row] = field(repr=False)
    heading: str = field(default="", repr=False)

    @property
    def width(self) -> int:
        """Nombre de colonnes."""
        return len(self.titles) or max((len(row) for row in self.rows), default=0)


def find_tables(rows: Sequence[Row]) -> list[Table]:
    """Trouve les tableaux d'un relevé, dans l'ordre.

    Args:
        rows: Lignes et cellules du fichier.

    Returns:
        Un tableau par ligne d'intitulés reconnue. Sans elle, celui que ses dates et ses sommes
        trahissent. Aucun s'il n'y en a pas.
    """
    heads = [
        at for at, row in enumerate(rows) if _is_a_head(row, rows[at + 1 : at + 1 + _FEW_ROWS])
    ]
    if not heads:
        return _find_unknown_table(rows)
    tables, start = [], 0
    for at, following in zip(heads, [*heads[1:], len(rows)], strict=True):
        before = rows[max(start, at - _MOST_ROWS_AROUND) : at]
        end = _end_of_table(rows, at + 1, following, titles_in(before))
        above = next((row for one in rows[:at][::-1] if (row := _filled(one))), [])
        heading = read_text(above[0]) if len(above) == 1 else ""
        tables.append(Table(rows[at], rows[at + 1 : end], before, heading))
        start = end
    return tables


def _is_a_head(row: Row, below: Sequence[Row]) -> bool:
    """Vrai pour la ligne d'intitulés d'un tableau d'opérations."""
    filled = _filled(row)
    if len(filled) < 2 or not all(isinstance(cell, str) for cell in filled):
        return False
    if any(_DATA.match(str(cell)) or len(str(cell)) > _LONGEST_TITLE for cell in filled):
        return False
    # Un fichier plein de phrases ne doit pas prendre des secondes.
    words = simple_text(" ".join(map(str, filled)))
    if not (_NAMES_A_DAY.search(words) and _NAMES_A_SUM.search(words)):
        return False
    # « Valuta » est une devise ou un jour : les lignes du dessous le disent.
    return is_understood(find_roles(row, ())) or is_understood(find_roles(row, below))


def _end_of_table(rows: Sequence[Row], start: int, following: int, titles: Sequence[str]) -> int:
    """Où finit un tableau : à un autre tableau, ou au nom d'un autre compte.

    Jamais avant la dernière ligne qui a un jour et une somme : une opération perdue ne se verrait
    pas, alors qu'une ligne de trop se voit.

    Args:
        rows: Toutes les lignes du fichier.
        start: Rang de sa première ligne.
        following: Rang des intitulés du suivant, ou nombre de lignes s'il est le dernier.
        titles: Noms de comptes écrits au-dessus de lui.
    """
    lines = range(following - 1, start - 1, -1)
    last = next((at for at in lines if _day_column_of(rows[at]) is not None), start - 1)
    is_after_a_gap = False
    for at in range(last + 1, following):
        filled = _filled(rows[at])
        if not filled:
            is_after_a_gap = True
            continue
        is_last = following == len(rows)
        names_the_next = not is_last and len(filled) <= 2 and name_in(filled, _HABITS)
        # Sous une opération, « Livret A » dans la colonne du libellé en est la suite.
        title = title_in(filled) if is_after_a_gap or rows[at][0] != "" else ""
        # « Livret A », puis son seul solde : le compte du dessus n'a pas cet argent.
        is_the_same = is_last and simple_text(title) in map(simple_text, titles)
        names_another = title and not is_the_same
        if names_the_next or names_another or _are_other_titles(filled, is_after_a_gap):
            return at
        is_after_a_gap = False
    return following


def _are_other_titles(filled: Row, is_after_a_gap: bool) -> bool:
    """Vrai pour les intitulés d'un tableau qui ne contient pas d'opérations."""
    texts = [cell for cell in filled if isinstance(cell, str) and not _DIGIT.search(cell)]
    if len(texts) < 2 or len(texts) < len(filled):
        return False
    return is_after_a_gap or any(simple_text(text) in _COLUMNS for text in texts)


def _find_unknown_table(rows: Sequence[Row]) -> list[Table]:
    """Le tableau dont les intitulés manquent, ou sont dans une langue inconnue."""
    days = [_day_column_of(row) for row in rows[:_MOST_ROWS_SEEN]]
    columns = Counter(at for at in days if at is not None)
    if not columns:
        return []
    column = columns.most_common(1)[0][0]
    first = days.index(column)
    above = next((at for at in range(first - 1, -1, -1) if _filled(rows[at])), None)
    head = above if above is not None and _may_be_titles(rows[above], rows[first]) else None
    start = first if head is None else head
    before = rows[max(0, start - _MOST_ROWS_AROUND) : start]
    last = max(at for at, row in enumerate(rows) if _filled(row))
    if last > first and balance_by_a_number(_filled(rows[last]), _HABITS):
        # Rien ne le dit mieux dans un tableau sans intitulés : ce n'est pas une opération.
        return [Table((), rows[first:last], [*before, rows[last]])]
    return [Table(() if head is None else rows[head], rows[first:], before)]


def _filled(row: Row) -> Row:
    return [cell for cell in row if cell != ""]


def _day_column_of(row: Row) -> int | None:
    """Colonne du premier jour d'une ligne qui contient aussi une somme, `None` sinon."""
    if len(row) < 2:
        return None
    day = next((at for at, cell in enumerate(row) if read_day(cell, _HABITS)), None)
    if day is None:
        return None
    sums = (at for at, cell in enumerate(row) if at != day and read_sum(cell, _HABITS) is not None)
    return day if next(sums, None) is not None else None


def _may_be_titles(row: Row, below: Row) -> bool:
    filled = _filled(row)
    is_as_wide = len(filled) >= len(_filled(below))
    return len(filled) > 1 and is_as_wide and not any(_DATA.match(str(cell)) for cell in filled)
