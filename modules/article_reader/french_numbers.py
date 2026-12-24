"""Nombres écrits en lettres : la voix française ne sait pas lire les chiffres."""

from __future__ import annotations

import re
from collections.abc import Callable

_SMALL = (
    "zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize"
).split()
_TENS = {20: "vingt", 30: "trente", 40: "quarante", 50: "cinquante", 60: "soixante"}
_SCALES = ((10**9, "milliard"), (10**6, "million"))
_TOO_LARGE = 10**12
_MAX_DECIMALS_AS_NUMBER = 3
_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10}

_SPACE = "[ \u00a0\u202f]"
_AMOUNTS = {
    "k": "mille",
    "M": "millions d'",
    "Md": "milliards d'",
    "Mds": "milliards d'",
}
_CURRENCIES = {"€": "euros", "$": "dollars", "£": "livres"}
_CURRENCY_RE = re.compile(rf"(?<=\d){_SPACE}?(k|Mds?|M)?{_SPACE}?([€$£])")
_NUMBER = rf"\d{{1,3}}(?:{_SPACE}\d{{3}})+(?!\d)|\d+"

# Dans l'ordre : chaque règle suppose que les précédentes sont passées.
_RULES: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], str]], ...] = (
    (_CURRENCY_RE, lambda match: _amount(match[1], match[2])),
    (re.compile(rf"(?<=\d){_SPACE}?%"), lambda _match: " pour cent"),
    (re.compile(rf"(?<=\d){_SPACE}?°C\b"), lambda _match: " degrés"),
    (re.compile(rf"(?<=\d){_SPACE}?h(?={_SPACE}?\d|\b)"), lambda _match: " heures "),
    (re.compile(rf"(?<=\d){_SPACE}?[-–]{_SPACE}?(?=\d)"), lambda _match: " à "),
    (re.compile(rf"(?<!\w)[-−–]{_SPACE}?(?=\d)"), lambda _match: "moins "),
    (re.compile(r"(?<=[^\W\d])-(?=\d)"), lambda _match: " "),
    (re.compile(rf"(?<!\w)\+{_SPACE}?(?=\d)"), lambda _match: "plus "),
    (re.compile(r"\b1(er|re|ère)\b"), lambda match: "premier" if match[1] == "er" else "première"),
    (re.compile(r"\b(\d+)(?:e|è|ème)\b"), lambda match: ordinal_in_words(int(match[1]))),
    (
        re.compile(r"\b([IVX]{2,}|V|X)(?:e|ème)\b"),
        lambda match: ordinal_in_words(_roman_value(match[1])),
    ),
    (re.compile(rf"({_NUMBER})(?:[.,](\d+))?"), lambda match: _number(match[1], match[2])),
)


def with_numbers_in_words(text: str) -> str:
    """Remplace nombres, pourcentages et montants par des mots : « 4,2 % », « 12 M€ »."""
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    return text


def in_words(number: int) -> str:
    """Écrit un entier positif en lettres."""
    if number >= _TOO_LARGE:
        return _digit_by_digit(str(number))
    for value, name in _SCALES:
        if number >= value:
            count = number // value
            return _joined(f"{in_words(count)} {name}{'s' if count > 1 else ''}", number % value)
    if number >= 1000:
        thousands = number // 1000
        return _joined("mille" if thousands == 1 else f"{in_words(thousands)} mille", number % 1000)
    if number >= 100:
        hundreds = number // 100
        return _joined("cent" if hundreds == 1 else f"{_SMALL[hundreds]} cent", number % 100)
    return _below_hundred(number)


def ordinal_in_words(number: int) -> str:
    """Écrit un rang en lettres : 21 donne « vingt et unième »."""
    words = in_words(number)
    if words.endswith("cinq"):
        words += "u"
    elif words.endswith("neuf"):
        words = f"{words[:-1]}v"
    return f"{words.removesuffix('e')}ième"


def _below_hundred(number: int) -> str:
    if number < len(_SMALL):
        return _SMALL[number]
    if number < 20:
        return f"dix-{_SMALL[number - 10]}"
    if number >= 80:
        return f"quatre-vingt{f'-{_below_hundred(number - 80)}' if number > 80 else ''}"
    tens = min(number // 10 * 10, 60)
    rest = number - tens
    if rest == 0:
        return _TENS[tens]
    return f"{_TENS[tens]}{' et ' if rest in (1, 11) else '-'}{_below_hundred(rest)}"


def _joined(start: str, rest: int) -> str:
    return f"{start} {in_words(rest)}" if rest else start


def _digit_by_digit(digits: str) -> str:
    return " ".join(_SMALL[int(digit)] for digit in digits)


def _number(whole: str, decimals: str | None) -> str:
    words = in_words(int(re.sub(_SPACE, "", whole)))
    if decimals:
        zeros = len(decimals) - len(decimals.lstrip("0"))
        if len(decimals) > _MAX_DECIMALS_AS_NUMBER or zeros == len(decimals):
            words += f" virgule {_digit_by_digit(decimals)}"
        else:
            words += f" virgule {'zéro ' * zeros}{in_words(int(decimals))}"
    # « T1 » ou « 12m² » : sans espace, le mot collerait à la lettre voisine.
    return f" {words} "


def _amount(scale: str | None, currency: str) -> str:
    name = _CURRENCIES[currency]
    if scale is None:
        return f" {name}"
    words = _AMOUNTS[scale]
    if not words.endswith("'"):
        return f" {words} {name}"
    return f" {words}{name}" if name[0] in "aeiou" else f" {words[:-1]}e {name}"


def _roman_value(digits: str) -> int:
    values = [_ROMAN_VALUES[digit] for digit in digits]
    following = [*values[1:], 0]
    return sum(
        -value if value < after else value for value, after in zip(values, following, strict=True)
    )
