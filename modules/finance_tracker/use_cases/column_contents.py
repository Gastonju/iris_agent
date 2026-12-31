"""Regarde ce que contient chaque colonne d'un relevé : des jours, des sommes, des mots, un sens."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import cached_property

from modules.finance_tracker.entities.bank_statement import ColumnRole
from modules.finance_tracker.use_cases.column_titles import OWN_ACCOUNT
from modules.finance_tracker.use_cases.operation_states import is_a_state
from modules.finance_tracker.use_cases.statement_cells import (
    is_blank,
    read_day,
    read_side,
    read_sum,
)
from modules.finance_tracker.use_cases.statement_currency import currency_in_column
from shared.table_cells import Cell, Habits

Row = Sequence[Cell]

DAYS = (ColumnRole.DAY, ColumnRole.OTHER_DAY)
MONEY = (ColumnRole.AMOUNT, ColumnRole.DEBIT, ColumnRole.CREDIT)
SUMS = (*MONEY, ColumnRole.FEE, ColumnRole.BALANCE)
_HABITS = Habits()
_MOST_ROWS_SEEN = 300
_MOST = 0.8
_HALF = 0.5
# Plus de comptes que cela dans une colonne : ce sont ceux des autres.
_MOST_ACCOUNTS = 20
# Moins de lignes que cela peuvent se ressembler par hasard.
_LEAST_TO_REPEAT = 3
# Un solde de départ et un solde d'arrivée, sur leur propre ligne, ne répètent pas le compte.
_MOST_ROWS_WITHOUT_ACCOUNT = 2
_SHORTEST_REFERENCE = 6
# Une banque allemande y écrit « Umsatz gebucht » ; ailleurs, c'est une remarque.
_MAYBE_A_NOTE = "info"
_WORD = re.compile(r"[^\W\d_]{2}")


@dataclass(frozen=True)
class Contents:
    """Ce qu'il y a dans une colonne.

    Attributes:
        cells: Ses cellules remplies.
        rows: Nombre de lignes regardées.
    """

    cells: Row = field(repr=False)
    rows: int

    def are_mostly(self, test: Callable[[Cell], bool], least: float = _MOST) -> bool:
        """Vrai si assez de cellules passent ce test, ou si la colonne est vide.

        Args:
            test: Le test.
            least: Part qui doit le passer.
        """
        return sum(map(test, self.cells)) >= least * len(self.cells)

    @cached_property
    def has_days(self) -> bool:
        """Vrai si la moitié au moins sont des jours."""
        return bool(self.cells) and self.are_mostly(
            lambda cell: read_day(cell, _HABITS) is not None, _HALF
        )

    @cached_property
    def has_sums(self) -> bool:
        """Vrai si presque toutes sont des sommes."""
        return self.are_mostly(_may_be_a_sum)

    @cached_property
    def has_a_negative_sum(self) -> bool:
        """Vrai si l'une d'elles a un signe moins."""
        return any((read_sum(cell, _HABITS) or 0) < 0 for cell in self.cells)

    @cached_property
    def has_sides(self) -> bool:
        """Vrai si la moitié au moins disent « Débit » ou « Crédit »."""
        return bool(self.cells) and self.are_mostly(_is_a_side, _HALF)

    @cached_property
    def has_only_sides(self) -> bool:
        """Vrai si toutes disent « Débit » ou « Crédit »."""
        return bool(self.cells) and all(map(_is_a_side, self.cells))

    @cached_property
    def has_currencies(self) -> bool:
        """Vrai si la moitié au moins nomment une devise. « $ » n'en nomme aucune."""
        return self.are_mostly(lambda cell: currency_in_column(cell) is not None, _HALF)

    @cached_property
    def may_be_a_label(self) -> bool:
        """Vrai si la moitié au moins contiennent des mots qui ne sont ni un jour ni un sens."""
        has_words = self.are_mostly(
            lambda cell: isinstance(cell, str) and _WORD.search(cell) is not None, _HALF
        )
        return bool(self.cells) and has_words and not (self.has_days or self.has_sides)

    @cached_property
    def always_says_the_same(self) -> bool:
        """Vrai si toutes les lignes répètent un seul texte, comme le nom du titulaire."""
        is_everywhere = len(self.cells) >= max(_LEAST_TO_REPEAT, _MOST * self.rows)
        return is_everywhere and len(set(self.cells)) == 1

    @property
    def variety(self) -> tuple[int, int]:
        """Un libellé change plus souvent qu'un genre d'opération, et il est plus long."""
        return len(set(self.cells)), sum(len(str(cell)) for cell in self.cells)

    def suit(self, role: ColumnRole, title: str) -> bool:
        """Vrai si une colonne qui contient cela peut avoir ce rôle.

        Args:
            role: Le rôle.
            title: L'intitulé de la colonne, simplifié.
        """
        is_filled = len(self.cells) >= _HALF * self.rows
        if role in SUMS:
            # L'intitulé le dit déjà : une somme illisible ne suffit pas pour en douter. Mais sous
            # « Valeur », « 04.05.26 » est un jour, pas 40 526.
            has_sums = self.are_mostly(_may_be_a_sum, _HALF) and not self.has_days
            return has_sums and (is_filled or role is not ColumnRole.AMOUNT)
        if role is ColumnRole.CURRENCY:
            # Écrite une ligne sur trois, c'est celle d'un achat à l'étranger, pas celle du compte.
            return self.has_currencies and len(self.cells) >= _MOST * self.rows
        if role is ColumnRole.ACCOUNT:
            return is_filled and self._name_the_account(title)
        if role is ColumnRole.REFERENCE:
            return self._are_references
        if not self.rows:
            return True
        if role in DAYS:
            return self.has_days
        if role is ColumnRole.SIDE:
            return self.has_sides
        if role is ColumnRole.STATUS and title == _MAYBE_A_NOTE:
            return self.are_mostly(lambda cell: is_a_state(str(cell)), _HALF)
        # Un libellé dit parfois seulement « Dépôt » ou « Retrait », sur un livret.
        return not self.has_days and (bool(self.cells) or role is not ColumnRole.LABEL)

    def _name_the_account(self, title: str) -> bool:
        """Faux pour le compte de l'autre : il change à chaque ligne, ou manque souvent."""
        missing, accounts = self.rows - len(self.cells), len(set(self.cells))
        if title not in OWN_ACCOUNT:
            return not missing and accounts <= 1
        is_everywhere = missing <= _MOST_ROWS_WITHOUT_ACCOUNT
        return is_everywhere and accounts <= _MOST_ACCOUNTS and not self.has_days

    @property
    def _are_references(self) -> bool:
        """Vrai si chacune ne sert qu'une fois. « 1 », « 2 » recommencent à chaque relevé."""
        texts = [str(cell) for cell in self.cells]
        return len(set(texts)) == len(texts) and all(
            len(text) >= _SHORTEST_REFERENCE
            and any(char.isdigit() for char in text)
            and " " not in text
            for text in texts
        )


def contents_of(width: int, rows: Sequence[Row]) -> list[Contents]:
    """Ce que contient chaque colonne, sur quelques centaines de lignes au plus.

    Args:
        width: Nombre de colonnes.
        rows: Les lignes du tableau.
    """
    # Une ligne d'une seule cellule est un commentaire, pas une opération.
    lines = [row for row in rows if sum(cell != "" for cell in row) > 1]
    seen = lines[:: 1 + len(lines) // _MOST_ROWS_SEEN]
    # Dans un petit relevé, les totaux et les soldes seraient plus nombreux que les opérations.
    seen = [row for row in seen if any(read_day(cell, _HABITS) for cell in row)] or seen
    return [
        Contents([row[at] for row in seen if at < len(row) and row[at] != ""], len(seen))
        for at in range(width)
    ]


def _may_be_a_sum(cell: Cell) -> bool:
    return is_blank(cell) or read_sum(cell, _HABITS) is not None


def _is_a_side(cell: Cell) -> bool:
    return read_side(cell) is not None
