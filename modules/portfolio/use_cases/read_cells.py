"""Lit les nombres, les dates et les devises d'un tableau écrit par n'importe quel logiciel.

« 1,234 » vaut mille deux cent trente-quatre à New York, et un peu plus de un à Paris. Une cellule
seule ne le dit pas : c'est l'ensemble du fichier qui le montre.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

Cell = str | float | date

_NUMBER = re.compile(r"[-+−(]?\s*\d[\d\s.,'’\u00a0\u202f]*\)?")
_NOT_DIGITS = re.compile(r"[\s'’\u00a0\u202f]")
_NUMERIC_DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})\b")
_ISO_DATE = re.compile(r"\b(\d{4})[-/]?(\d{2})[-/]?(\d{2})(?!\d)")
_WRITTEN_DATE = re.compile(r"\b(\d{1,2})\.?\s+([a-z]{3,})\.?,?\s+(\d{4})\b")
_WRITTEN_DATE_US = re.compile(r"\b([a-z]{3,})\.?\s+(\d{1,2}),?\s+(\d{4})\b")
# Assez de lettres pour séparer juin de juillet, en français, en anglais et en allemand.
_MONTHS = {
    **{"jan": 1, "feb": 2, "fev": 2, "mar": 3, "apr": 4, "avr": 4, "may": 5, "mai": 5},
    **{"juin": 6, "jun": 6, "juil": 7, "jul": 7, "aug": 8, "aou": 8, "sep": 9, "oct": 10},
    **{"okt": 10, "nov": 11, "dec": 12, "dez": 12},
}
_CODE = re.compile(r"(?<![A-Za-z])([A-Z]{3}|GBp|GBx)(?![A-Za-z])")
_SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP"}


def simple_text(text: str) -> str:
    """Texte en minuscules, sans accent ni ponctuation, pour comparer des intitulés.

    Args:
        text: Le texte. « buyingPrice » devient « buying price ».
    """
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])|’", " ", text)
    plain = unicodedata.normalize("NFKD", spaced).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", plain))


@dataclass(frozen=True)
class Habits:
    """Comment ce fichier écrit ses nombres et ses dates.

    Attributes:
        decimal: Signe placé avant les décimales.
        month_first: Vrai si le mois est écrit avant le jour, comme aux États-Unis.
    """

    decimal: str = "."
    month_first: bool = False

    def number(self, cell: Cell) -> float | None:
        """Nombre d'une cellule, avec son signe.

        Args:
            cell: La cellule. Une devise peut suivre ou précéder le nombre.
        """
        if isinstance(cell, date):
            return None
        if isinstance(cell, int | float):
            return float(cell)
        found = _NUMBER.search(cell)
        if found is None:
            return None
        digits = _NOT_DIGITS.sub("", found[0]).replace("−", "-")
        is_negative = digits.startswith(("-", "("))
        digits = digits.strip("-+().,")
        thousands = "." if self.decimal == "," else ","
        digits = digits.replace(thousands, "").replace(self.decimal, ".")
        try:
            return -float(digits) if is_negative else float(digits)
        except ValueError:
            return None

    def day(self, cell: Cell) -> date | None:
        """Date d'une cellule.

        Args:
            cell: La cellule. Une heure peut suivre.
        """
        if isinstance(cell, date):
            return cell.date() if isinstance(cell, datetime) else cell
        if not isinstance(cell, str):
            return None
        for found in _day_candidates(cell, self.month_first):
            try:
                return date(*found)
            except ValueError:
                continue
        return None


def find_habits(cells: Iterable[Cell]) -> Habits:
    """Déduit les habitudes d'un fichier de tout ce qu'il contient.

    Args:
        cells: Toutes ses cellules.
    """
    texts = [cell for cell in cells if isinstance(cell, str)]
    votes = {".": 0, ",": 0}
    firsts, seconds = [0], [0]
    for text in texts:
        numeric_date = _NUMERIC_DATE.search(text)
        if numeric_date:
            firsts.append(int(numeric_date[1]))
            seconds.append(int(numeric_date[2]))
        elif found := _NUMBER.search(text):
            if mark := _sure_decimal(_NOT_DIGITS.sub("", found[0]).strip("-+−().,")):
                votes[mark] += 1
    return Habits(
        decimal="," if votes[","] > votes["."] else ".",
        month_first=max(seconds) > 12 >= max(firsts),
    )


def _sure_decimal(digits: str) -> str | None:
    """Signe des décimales d'un nombre, `None` s'il se lit de deux façons."""
    marks = [char for char in digits if char in ".,"]
    if not marks:
        return None
    if len(set(marks)) == 2:
        return marks[-1]
    if len(marks) > 1:
        return "," if marks[0] == "." else "."
    whole, decimals = re.split(r"[.,]", digits)
    # « 1,234 » se lit de deux façons ; « 0,234 », « 1234,567 » et « 12,5 » d'une seule.
    is_ambiguous = len(decimals) == 3 and len(whole) <= 3 and not whole.startswith("0")
    return None if is_ambiguous else marks[0]


def _day_candidates(text: str, month_first: bool) -> Iterable[tuple[int, int, int]]:
    if found := _ISO_DATE.search(text):
        yield int(found[1]), int(found[2]), int(found[3])
    if found := _NUMERIC_DATE.search(text):
        year = int(found[3]) + (2000 if len(found[3]) == 2 else 0)
        first, second = int(found[1]), int(found[2])
        day, month = (second, first) if month_first else (first, second)
        yield year, month, day
        yield year, day, month
    plain = simple_text(text)
    for pattern, day_at, month_at in ((_WRITTEN_DATE, 1, 2), (_WRITTEN_DATE_US, 2, 1)):
        if found := pattern.search(plain):
            known = (month for name, month in _MONTHS.items() if found[month_at].startswith(name))
            if month_number := next(known, None):
                yield int(found[3]), month_number, int(found[day_at])


def find_currency(cell: Cell, known: Iterable[str]) -> tuple[str, float] | None:
    """Devise écrite dans une cellule, et le nombre de ses unités dans ce que la cellule compte.

    Args:
        cell: La cellule, comme « USD », « 12,50 € » ou « GBX ».
        known: Devises qu'Iris sait convertir.

    Returns:
        La devise et 1, ou « GBP » et 0,01 pour des pence. `None` si aucune n'est reconnue.
    """
    if not isinstance(cell, str):
        return None
    codes = set(known)
    for found in _CODE.findall(cell):
        # La bourse de Londres cote en pence.
        if found in ("GBX", "GBp", "GBx"):
            return "GBP", 0.01
        if found in codes:
            return found, 1.0
    return next(((code, 1.0) for symbol, code in _SYMBOLS.items() if symbol in cell), None)
