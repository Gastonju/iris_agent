"""Lit les nombres, les dates et les devises d'un tableau écrit par n'importe quel logiciel.

« 1,234 » vaut mille deux cent trente-quatre à New York, et un peu plus de un à Paris. Une cellule
seule ne le dit pas : c'est l'ensemble du fichier qui le montre.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime

Cell = str | float | date

# Des espaces ne sont lus qu'après un signe : acceptés devant tout chiffre, une longue suite serait
# relue depuis chacun d'eux.
_NUMBER = re.compile(r"(?:[-+−(]\s*)?\d[\d\s.,'’\u00a0\u202f]*\)?")
# « 1,5E-05 » : l'écriture des tableurs pour les nombres très petits ou très grands.
_EXPONENT = re.compile(r"(?<=\d)[eE][-+]?\d+")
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
_MONTHS_IN_YEAR = 12
_LETTER = re.compile(r"[^\W\d_]")
# « 12,50 EUR » : pas plus de lettres qu'une devise.
_CURRENCY_LETTERS = 3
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
        is_decimal_sure: Faux si rien dans le fichier ne le prouve.
        is_order_sure: Faux si rien dans le fichier ne dit si le jour vient avant le mois.
    """

    decimal: str = "."
    month_first: bool = False
    is_decimal_sure: bool = True
    is_order_sure: bool = True

    def has_two_readings(self, cell: Cell) -> bool:
        """Vrai pour « 1,234 » dans un fichier où rien ne dit si la virgule sépare des milliers.

        Args:
            cell: Un nombre.
        """
        if self.is_decimal_sure or not isinstance(cell, str):
            return False
        digits = _digits(cell)
        return digits is not None and "." in digits.replace(",", ".") and not _sure_decimal(digits)

    def has_two_days(self, cell: Cell) -> bool:
        """Vrai pour « 03/05/2026 » dans un fichier où rien ne dit lequel des deux est le jour.

        Args:
            cell: Une date.
        """
        if self.is_order_sure or not isinstance(cell, str) or _ISO_DATE.search(cell):
            return False
        found = _NUMERIC_DATE.search(cell)
        return found is not None and int(found[1]) != int(found[2])

    def for_numbers(self, written: Iterable[str]) -> Habits:
        """Habitudes avec lesquelles lire les nombres d'un texte sans colonnes.

        `find_habits` ne regarde que le premier nombre de chaque ligne, souvent le code du titre, et
        colle ceux qui se suivent : un prix pouvait être lu cent fois trop grand.

        Args:
            written: Tous les nombres du texte, un par un.

        Returns:
            Le signe des décimales que montrent la plupart d'entre eux, et celui du fichier s'ils
            se partagent ou n'en montrent aucun.
        """
        # Seul un nombre qui contient ses décimales en montre le signe : « 24.12.2026 » ou un
        # numéro de téléphone ne prouvent pas que la virgule les précède.
        marks = Counter(
            mark
            for number in written
            if (digits := _digits(number)) and (mark := _sure_decimal(digits)) and mark in digits
        )
        if marks[","] == marks["."]:
            return self
        return replace(self, decimal="," if marks[","] > marks["."] else ".")

    def number(self, cell: Cell) -> float | None:
        """Nombre d'une cellule, avec son signe.

        Args:
            cell: La cellule. Une devise peut suivre ou précéder le nombre.

        Returns:
            Le nombre, `None` s'il n'y en a pas ou s'il est infini.
        """
        if isinstance(cell, date):
            return None
        if isinstance(cell, int | float):
            return float(cell) if math.isfinite(cell) else None
        found = _NUMBER.search(cell)
        if found is None:
            return None
        digits = _NOT_DIGITS.sub("", found[0]).replace("−", "-")
        is_negative = digits.startswith(("-", "("))
        digits = digits.strip("-+().,")
        thousands = "." if self.decimal == "," else ","
        digits = digits.replace(thousands, "").replace(self.decimal, ".")
        exponent = _EXPONENT.match(cell, found.end())
        try:
            value = float(digits + (exponent[0] if exponent else ""))
        except ValueError:
            return None
        if not math.isfinite(value):
            return None
        return -value if is_negative else value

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
    # Un nombre seul dans sa cellule prouve quelque chose ; le « 1.5 » d'un nom de fonds, non.
    alone: Counter[str] = Counter()
    in_words: Counter[str] = Counter()
    firsts, seconds, has_dotted_day = [0], [0], False
    for text in cells:
        if not isinstance(text, str):
            continue
        if numeric_date := _NUMERIC_DATE.search(text):
            firsts.append(int(numeric_date[1]))
            seconds.append(int(numeric_date[2]))
            # Personne n'écrit « 03.05.2026 » en commençant par le mois.
            has_dotted_day = has_dotted_day or "." in numeric_date[0]
        elif (digits := _digits(text)) and (mark := _sure_decimal(digits)):
            is_alone = len(_LETTER.findall(text)) <= _CURRENCY_LETTERS
            (alone if is_alone else in_words)[mark] += 1
    votes = alone or in_words
    decimal = "," if votes[","] > votes["."] else "."
    month_first = max(seconds) > _MONTHS_IN_YEAR >= max(firsts)
    # Là où la virgule précède les décimales, le jour précède toujours le mois.
    day_first = max(firsts) > _MONTHS_IN_YEAR or has_dotted_day or bool(alone) and decimal == ","
    return Habits(decimal, month_first, bool(alone), month_first or day_first)


def _digits(text: str) -> str | None:
    """Chiffres, points et virgules du premier nombre d'un texte."""
    found = _NUMBER.search(text)
    return None if found is None else _NOT_DIGITS.sub("", found[0]).strip("-+−().,")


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
