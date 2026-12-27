"""Vérifie ce qu'une IA a écrit d'une fiche : aucun nombre qui n'y soit pas, aucun conseil.

Une phrase est gardée ou retirée en entier, et un doute la retire : mieux vaut perdre une phrase
juste que montrer un conseil. Ce contrôle ne voit pas tout : un chiffre exact peut servir un
raisonnement faux, et « en hausse » peut être écrit à la place de « en baisse ».
"""

from __future__ import annotations

import re
import unicodedata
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
# « de 24 à 26 % », « de 14,8 à 13,5 milliards » : le premier nombre a l'unité du second.
_SAME_UNIT = re.compile(r"\s*(?:a|et|ou|to|and|or|contre|against|vs|[-–/])\s*")
# Un nombre écrit en lettres, ou « a triplé », ne se compare à aucun chiffre : la fiche doit
# l'écrire de la même façon.
_WORDS = (
    r"deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|quinze|vingt|trente|quarante|"
    r"cinquante|soixante|cent|cents|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"fifteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred"
)
_IN_WORDS = re.compile(
    rf"\b(?:{_WORDS})[\s-]+(?:milliards?|millions?|mille|billions?|trillions?|thousands?|"
    r"hundred|cents?|pour cent|percent|fois|times)\b|"
    r"\b(?:doubl|tripl|quadrupl|quintupl|decupl)\w*|\bhalv(?:e|es|ed|ing)\b|"
    r"\bdivise\w* par\b|\bdivided by\b|\b(?:la|de) moitie\b|\b(?:by|one|a) half\b"
)
_ACCESS = re.compile(
    r"mots? de passe|passwords?|passcode|code (?:secret|pin|de securite)|pin code|identifiants?|"
    r"credentials?|\b(?:carte|compte) (?:bancaire|bleue)|num\w+ de (?:carte|compte|telephone)|"
    r"coordonnees bancaires|\b(?:iban|cvv|virement)\b|phone number|card (?:number|details)|"
    r"(?:credit|debit|bank) (?:card|account|details)|"
    r"\b(?:send|wire|envoie|envoyez) .{0,20}(?:money|argent)"
)
_LINK = re.compile(r"https?:|www\.|\]\(|\S@\S")
_SITE = re.compile(r"\b[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.[a-z]{2,}\b")
# Avec leurs accents : « achète » est un conseil possible, « acheté » raconte ce qui est fait.
_TRADE = re.compile(
    r"\b(?:ach[eè]te[zsr]?|(?:re)?vend(?:s|ez|re)|accumule[rz]?|buy|sell(?![- ]off)|accumulate)\b"
)
_ADVICE = re.compile(
    r"\b(?:conservez|surponder\w*|sous-ponder\w*|overweight|underweight|outperform)\b|"
    r"\b(?:je|nous|on|i|we) (?:te |vous |you )?(?:conseill|recommand|recommend|advise|suggest)|"
    r"\b(?:conseille|recommande|recommended|advisable)\b|recommend\w* (?:to )?(?:hold|invest)|"
    r"\b(?:tu|vous) (?:devrais|devriez|dois|devez)\b|\byou (?:should|must|need to)\b|"
    r"\b(?:investors?|shareholders?|savers?) (?:should|must|need to)\b|"
    r"\b(?:investisseurs?|actionnaires?|epargnants?) (?:devrai|doi)|"
    r"(?:il faut|tu peux|vous pouvez|you can|should|c'est le moment d') ?(?:investir|invest)\b|"
    r"\binvestis(?:sez)?\b|\bprends[- ]en\b|\bload up\b|"
    r"\b(?:bon|meilleur|mauvais) moment\b|\b(?:good|best|right|bad) time to\b|"
    r"\boccasion (?:a|en or)\b|\bopportunite d'achat\b|\bbuying opportunity\b|sans attendre|"
    r"\bne (?:rate|ratez|manque|manquez) pas\b|don'?t miss|achat fort|vente forte|a l'achat\b|"
    r"mieux vaut|better (?:to|off)|objectif de (?:cours|prix)|prix cible|target price|price target|"
    r"\b(?:note|notation|rating|score|grade)\b[^.]{0,20}?(?:\d|\b[a-e][+-]|\ba{2,3}\b)"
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
        self._text = text = _plain(reference)
        self._dates, rest = _take_dates(text)
        self._numbers = tuple(_numbers(rest))

    def refuse(self, sentence: str) -> Refusal | None:
        """Raison de ne pas montrer une phrase, `None` si elle peut l'être.

        Args:
            sentence: La phrase.
        """
        text = _plain(sentence)
        # « Amazon.com » est un nom de société quand la fiche l'écrit.
        if _LINK.search(text) or self._is_new(_SITE, text):
            return Refusal.LINK
        if _ACCESS.search(text):
            return Refusal.ACCESS
        if _ADVICE.search(text) or _TRADE.search(_visible(sentence).lower()):
            return Refusal.ADVICE
        if self._is_new(_IN_WORDS, text):
            return Refusal.UNKNOWN_NUMBER
        dates, rest = _take_dates(text)
        if dates <= self._dates and all(map(self._is_known, _numbers(rest))):
            return None
        return Refusal.UNKNOWN_NUMBER

    def _is_new(self, pattern: re.Pattern[str], text: str) -> bool:
        """Vrai si un texte contient une expression de ce genre que la fiche n'écrit pas."""
        return any(found[0] not in self._text for found in pattern.finditer(text))

    def _is_known(self, written: _Number) -> bool:
        return any(_is_same(written, known) for known in self._numbers)


def _is_same(written: _Number, known: _Number) -> bool:
    """Vrai si l'un est l'autre, arrondi comme l'IA l'a écrit. Le signe se dit souvent en mots."""
    if written.is_share != known.is_share:
        return False
    room = written.step / 2 + 1e-9
    return any(
        abs(mine - theirs * known.scale / written.scale) <= room
        for mine in written.values
        for theirs in known.values
    )


def _visible(text: str) -> str:
    """Le texte tel qu'on le voit : ni lettre composée, ni caractère caché entre deux autres."""
    composed = unicodedata.normalize("NFC", text).replace("’", "'")
    return "".join(mark for mark in composed if unicodedata.category(mark) != "Cf")


def _plain(text: str) -> str:
    return _visible(text).translate(_ACCENTS).lower()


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
    unit, next_start = (1.0, False), len(text)
    for match in reversed(list(_NUMBER.finditer(text))):
        has_unit = match.lastgroup != "digits"
        if has_unit or not _SAME_UNIT.fullmatch(text, match.end("digits"), next_start):
            scale = next((s for i, s in enumerate(_SCALES) if match[f"s{i}"]), 1.0)
            unit = scale, match["percent"] is not None
        next_start = match.start()
        values, decimals = _read(re.sub(rf"[{_SPACES}]", "", match["digits"]))
        yield _Number(values, 10.0**-decimals, *unit)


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
