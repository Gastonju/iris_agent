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
from decimal import Decimal, InvalidOperation

Cell = str | float | date

# Des espaces ne sont lus qu'après un signe : acceptés devant tout chiffre, une longue suite serait
# relue depuis chacun d'eux.
_NUMBER = re.compile(r"(?:[-+−(]\s*)?\d[\d\s.,'’\u00a0\u202f]*\)?")
# « 1,5E-05 » : l'écriture des tableurs pour les nombres très petits ou très grands.
_EXPONENT = re.compile(r"(?<=\d)[eE][-+]?\d+")
_NOT_DIGITS = re.compile(r"[\s'’\u00a0\u202f]")
_NUMERIC_DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})\b")
_ISO_DATE = re.compile(r"\b(\d{4})[-/]?(\d{2})[-/]?(\d{2})(?!\d)")
# « 2026.12.28. » en Hongrie, « 2026/1/5 » au Japon.
_YEAR_FIRST_DATE = re.compile(r"\b(\d{4})([-/.])\s?(\d{1,2})\2\s?(\d{1,2})\b")
# « 28-Dec-26 » : ce qu'Excel écrit en anglais.
_WRITTEN_DATE = re.compile(
    r"\b(\d{1,2})(?:er|st|nd|rd|th|\.)?\s+([a-z]{3,})\.?,?\s+(\d{4}|\d{2})\b"
)
_WRITTEN_DATE_US = re.compile(r"\b([a-z]{3,})\.?\s+(\d{1,2}),?\s+(\d{4})\b")
# « 03 Dec 14:30 » n'est pas en 2014.
_HOUR = re.compile(r"\b\d{1,2}(?:(?:[:.]\d{2})+|\s?h(?:\s?\d{2})?)\b", re.IGNORECASE)
# Assez de lettres pour séparer juin de juillet, en français, en anglais et en allemand, puis dans
# les autres langues où un mois commence autrement.
_MONTHS = {
    **{"jan": 1, "feb": 2, "fev": 2, "mar": 3, "apr": 4, "avr": 4, "may": 5, "mai": 5},
    **{"juin": 6, "jun": 6, "juil": 7, "jul": 7, "aug": 8, "aou": 8, "sep": 9, "oct": 10},
    **{"okt": 10, "nov": 11, "dec": 12, "dez": 12},
    **{"ene": 1, "gen": 1, "jaa": 1, "vee": 2, "mrt": 3, "maa": 3, "mae": 3, "abr": 4, "mei": 5},
    **{"mag": 5, "maj": 5, "giu": 6, "juun": 6, "lug": 7, "juul": 7, "ago": 8, "set": 9},
    **{"ott": 10, "out": 10, "dic": 12, "des": 12, "det": 12},
    **{"tammi": 1, "helmi": 2, "huhti": 4, "touko": 5, "kesa": 6, "heina": 7, "elo": 8},
    **{"syys": 9, "loka": 10, "marras": 11, "joulu": 12},
}
_MONTHS_IN_YEAR = 12
# Lettres latines que la norme Unicode ne ramène pas à une lettre simple : « Beløb », « Opłata ».
_LATIN_LETTERS = str.maketrans(
    {"ø": "o", "æ": "ae", "œ": "oe", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "ß": "ss", "ı": "i"}
)
_LETTER = re.compile(r"[^\W\d_]")
# « 12,50 EUR » : pas plus de lettres qu'une devise.
_CURRENCY_LETTERS = 3
_CODE = re.compile(r"(?<![A-Za-z])([A-Z]{3}|GBp|GBx)(?![A-Za-z])")
_SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP"}
# Codes de la norme ISO 4217. « VIR 3.50 » n'est pas un montant, « EUR 3.50 » en est un.
CURRENCY_CODES = frozenset(
    (
        "AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN "
        "BWP BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD "
        "FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY "
        "KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP "
        "MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR "
        "RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT "
        "TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VED VES VND VUV WST XAF XCD XCG XOF XPF YER "
        "ZAR ZMW ZWG"
    ).split()
)
# Une somme peut commencer par ses décimales : « -.50 ». Le point de « Rs.12 » n'en est pas un.
_SUM = re.compile(r"(?:(?<![^\W\d_])[.,])?\d[\d\s.,'’]*")
# Le trait d'union insécable d'un traitement de texte, ou le signe large d'un clavier japonais.
_MINUS = re.compile(r"[-−–‐‑－﹣]")
# « 12,50 euros » : une devise écrite en entier, mais pas une phrase.
_MOST_LETTERS_BY_A_SUM = 5
_MOST_DECIMALS = 8
_TOO_LARGE = Decimal(10) ** 15


def simple_text(text: str) -> str:
    """Texte en minuscules, sans accent ni ponctuation, pour comparer des intitulés.

    Args:
        text: Le texte. « buyingPrice » devient « buying price ».
    """
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])|’", " ", text)
    letters = unicodedata.normalize("NFKD", spaced).lower().translate(_LATIN_LETTERS)
    plain = letters.encode("ascii", "ignore").decode()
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

    def exact(self, cell: Cell) -> Decimal | None:
        """Somme d'argent, exacte, avec son signe.

        Args:
            cell: La cellule. « 12,50 » ne se lit que d'une façon, et ne dépend donc pas du reste
                du fichier. Le signe peut être loin du nombre : « -€12.50 », « 12,50- », « (12) ».

        Returns:
            La somme, `None` si la cellule contient autre chose qu'elle et sa devise.
        """
        if isinstance(cell, date):
            return None
        if isinstance(cell, int | float):
            # Un tableur écrit « 12.340000000000002 » : quinze chiffres seulement sont sûrs.
            return _without_noise(Decimal(f"{cell:.15g}")) if math.isfinite(cell) else None
        found = _SUM.search(cell)
        if found is None:
            return None
        before, after = cell[: found.start()], cell[found.end() :]
        if len(_LETTER.findall(before + after)) > _MOST_LETTERS_BY_A_SUM or re.search(r"\d", after):
            return None
        digits = _NOT_DIGITS.sub("", found[0])
        # « 12,- » veut dire « sans centimes ».
        has_minus_after = _MINUS.search(after) and not digits.endswith((".", ","))
        is_negative = _MINUS.search(before) or has_minus_after or ("(" in before and ")" in after)
        digits = f"0{digits}".rstrip(".,") if digits[0] in ".," else digits.rstrip(".,")
        decimal = _sure_decimal(digits) or self.decimal
        thousands = "." if decimal == "," else ","
        try:
            value = Decimal(digits.replace(thousands, "").replace(decimal, "."))
        except InvalidOperation:
            return None
        exact = _without_noise(value)
        return -exact if exact is not None and is_negative else exact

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
        # Toutes : dans « du 10/01/2026 au 10/31/2026 », seule la deuxième prouve quelque chose.
        if numeric_dates := list(_NUMERIC_DATE.finditer(text)):
            firsts += (int(found[1]) for found in numeric_dates)
            seconds += (int(found[2]) for found in numeric_dates)
            # Personne n'écrit « 03.05.2026 » en commençant par le mois.
            has_dotted_day = has_dotted_day or any("." in found[0] for found in numeric_dates)
        elif (digits := _digits(text)) and (mark := _sure_decimal(digits)):
            is_alone = len(_LETTER.findall(text)) <= _CURRENCY_LETTERS
            (alone if is_alone else in_words)[mark] += 1
    votes = alone or in_words
    decimal = "," if votes[","] > votes["."] else "."
    month_first = max(seconds) > _MONTHS_IN_YEAR >= max(firsts)
    # Là où la virgule précède les décimales, le jour précède toujours le mois.
    day_first = max(firsts) > _MONTHS_IN_YEAR or has_dotted_day or bool(alone) and decimal == ","
    return Habits(decimal, month_first, bool(alone), month_first or day_first)


def _without_noise(value: Decimal) -> Decimal | None:
    """La même somme sans ses décimales impossibles, `None` si elle est absurde."""
    if abs(value) >= _TOO_LARGE:
        return None
    rounded = round(value, _MOST_DECIMALS)
    if value != rounded:
        value = Decimal(f"{rounded.normalize():f}")
    return value or abs(value)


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
    if found := _YEAR_FIRST_DATE.search(text):
        yield int(found[1]), int(found[3]), int(found[4])
    if found := _NUMERIC_DATE.search(text):
        year = _full_year(found[3])
        first, second = int(found[1]), int(found[2])
        day, month = (second, first) if month_first else (first, second)
        yield year, month, day
        yield year, day, month
    plain = simple_text(_HOUR.sub(" ", text))
    for pattern, day_at, month_at in ((_WRITTEN_DATE, 1, 2), (_WRITTEN_DATE_US, 2, 1)):
        if found := pattern.search(plain):
            if (written := month_number(found[month_at])) is not None:
                yield _full_year(found[3]), written, int(found[day_at])


def _full_year(written: str) -> int:
    return int(written) + (2000 if len(written) == 2 else 0)


def month_number(name: str) -> int | None:
    """Numéro d'un mois écrit en toutes lettres ou abrégé, dans l'une des langues de `_MONTHS`.

    Args:
        name: Le mois, en minuscules et sans accent (`simple_text`).
    """
    # Le plus long l'emporte : « marraskuu » est novembre en Finlande, et « mars » est mars.
    starts = [start for start in _MONTHS if name.startswith(start)]
    return _MONTHS[max(starts, key=len)] if starts else None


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
