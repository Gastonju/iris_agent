"""Vérifie ce qu'une IA a écrit d'une fiche : aucun nombre qui n'y soit pas, aucun conseil.

Une phrase est gardée ou retirée en entier. Ce contrôle ne voit pas tout : un chiffre exact peut
servir un raisonnement faux, et « en hausse » peut être écrit à la place de « en baisse ».
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from modules.portfolio.entities.method import Refusal

_MONTHS = (
    ("janvier", "january"),
    ("fevrier", "february"),
    ("mars", "march"),
    ("avril", "april"),
    ("mai", "may"),
    ("juin", "june"),
    ("juillet", "july"),
    ("aout", "august"),
    ("septembre", "september"),
    ("octobre", "october"),
    ("novembre", "november"),
    ("decembre", "december"),
)
_MONTH_NUMBERS = {name: number for number, names in enumerate(_MONTHS, 1) for name in names}
_MONTH = "|".join(_MONTH_NUMBERS)
_DAY_FIRST = re.compile(rf"\b(\d{{1,2}})(?:er)?\s+({_MONTH})\s+(\d{{4}})\b")
_MONTH_FIRST = re.compile(rf"\b({_MONTH})\s+(\d{{1,2}}),?\s+(\d{{4}})\b")
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")

_SPACES = " \u00a0\u202f"
_SCALES = {
    1e12: r"trillions?",
    1e9: r"milliards?|mds?|billions?|bn",
    1e6: r"millions?|mn|m",
    1e3: r"mille|thousands?|k",
}
_PERCENT = r"%|pour\s?cent|percent|pts?|points?"
_NUMBER = re.compile(
    # Un nombre collé à une lettre est un nom : « T3 », « CAC40 ».
    rf"(?<![a-z\d.,])(?P<digits>\d{{1,3}}(?:[{_SPACES}]\d{{3}})+(?:[.,]\d+)?(?!\d)|\d+(?:[.,]\d+)*)"
    rf"[{_SPACES}]?(?:(?P<percent>{_PERCENT})"
    + "".join(rf"|(?P<s{index}>{words})" for index, words in enumerate(_SCALES.values()))
    + r")?(?![a-z])"
)
_ACCESS = re.compile(
    r"mots? de passe|passwords?|passcode|code (?:secret|pin)|pin code|identifiants?|credentials?"
)
_LINK = re.compile(r"https?:|www\.|\]\(")
_ADVICE = re.compile(
    r"\b(?:achetez|vendez|achete[- ]la|vends[- ]la|conservez|strong (?:buy|sell)|"
    r"(?:buy|sell|hold) (?:rating|recommendation|signal|now|the (?:stock|shares?))|"
    r"(?:a|l'?) ?(?:achat|vente) (?:est )?(?:conseille|recommande)|"
    r"recommand\w* (?:d'|de |l'|a )?(?:achat|acheter|vendre|vente|conserver|renforcer|alleger)|"
    r"recommend\w* (?:to )?(?:buy|sell|hold|buying|selling|holding)|"
    r"(?:il faut|tu devrais|vous devriez|you should|should) "
    r"(?:l'|la )?(?:acheter|vendre|conserver|investir|buy|sell|invest)|"
    r"objectif de (?:cours|prix)|prix cible|(?:target price|price target)|"
    r"surponder\w*|sous-ponder\w*|overweight|underweight|outperform)\b"
)
_ACCENTS = str.maketrans("àâäéèêëîïôöùûüçÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ’", "aaaeeeeiioouuucaaaeeeeiioouuuc'")


@dataclass(frozen=True)
class _Number:
    """Un nombre lu dans un texte.

    Attributes:
        values: Ce qu'il peut valoir : « 1,234 » s'écrit pour deux nombres selon la langue.
        step: Son dernier chiffre écrit, ce qui dit à combien près il est donné.
        scale: Mille, un million ou un milliard s'il est suivi du mot, 1 sinon.
        is_share: Vrai s'il est en pour cent ou en points.
    """

    values: tuple[float, ...]
    step: float
    scale: float
    is_share: bool


class FactCheck:
    """Compare des phrases à la fiche dont elles parlent."""

    def __init__(self, reference: str) -> None:
        """Relève les nombres et les dates de la fiche.

        Args:
            reference: Son texte.
        """
        text = _plain(reference)
        self._dates, rest = _take_dates(text)
        self._numbers = tuple(_numbers(rest))

    def refuse(self, sentence: str) -> Refusal | None:
        """Raison de ne pas montrer une phrase, `None` si elle peut l'être.

        Args:
            sentence: La phrase.
        """
        text = _plain(sentence)
        if _LINK.search(text):
            return Refusal.LINK
        if _ACCESS.search(text):
            return Refusal.ACCESS
        if _ADVICE.search(text):
            return Refusal.ADVICE
        dates, rest = _take_dates(text)
        if dates <= self._dates and all(map(self._is_known, _numbers(rest))):
            return None
        return Refusal.UNKNOWN_NUMBER

    def _is_known(self, written: _Number) -> bool:
        return any(_is_same(written, known) for known in self._numbers)


def _is_same(written: _Number, known: _Number) -> bool:
    """Vrai si l'un est l'autre, arrondi comme l'IA l'a écrit. Le signe se dit souvent en mots."""
    if written.is_share and not known.is_share:
        return False
    # « de 14,8 à 13,5 milliards » : le premier nombre n'a pas son mot.
    scales = {written.scale, known.scale if written.scale == 1 else written.scale}
    room = written.step / 2 + 1e-9
    return any(
        abs(mine - theirs * known.scale / scale) <= room
        for mine in written.values
        for theirs in known.values
        for scale in scales
    )


def _plain(text: str) -> str:
    return text.translate(_ACCENTS).lower()


def _take_dates(text: str) -> tuple[set[tuple[int, int, int]], str]:
    """Met les dates à part : sinon le jour d'une date passerait pour un ratio connu."""
    found = {(int(y), int(m), int(d)) for y, m, d in _ISO.findall(text)}
    found |= {(int(y), _MONTH_NUMBERS[m], int(d)) for d, m, y in _DAY_FIRST.findall(text)}
    found |= {(int(y), _MONTH_NUMBERS[m], int(d)) for m, d, y in _MONTH_FIRST.findall(text)}
    for pattern in (_ISO, _DAY_FIRST, _MONTH_FIRST):
        text = pattern.sub(" ", text)
    # L'année d'une date connue peut être citée seule.
    return found, " ".join((text, *sorted({str(year) for year, _, _ in found})))


def _numbers(text: str) -> Iterable[_Number]:
    for match in _NUMBER.finditer(text):
        scale = next((s for i, s in enumerate(_SCALES) if match[f"s{i}"]), 1.0)
        values, decimals = _read(re.sub(rf"[{_SPACES}]", "", match["digits"]))
        yield _Number(values, 10.0**-decimals, scale, match["percent"] is not None)


def _read(digits: str) -> tuple[tuple[float, ...], int]:
    """Valeurs possibles d'un nombre écrit à la française ou à l'anglaise, et ses décimales."""
    marks = [mark for mark in digits if mark in ".,"]
    if not marks:
        return (float(digits),), 0
    whole, _, end = digits.rpartition(marks[-1])
    as_group = float(re.sub(r"[.,]", "", digits))
    if len(set(marks)) == 1 and len(marks) > 1:
        return (as_group,), 0
    as_decimal = float(f"{re.sub(r'[.,]', '', whole)}.{end}")
    is_unclear = len(marks) == 1 and len(end) == 3 and whole != "0"
    return (as_decimal, as_group) if is_unclear else (as_decimal,), len(end)
