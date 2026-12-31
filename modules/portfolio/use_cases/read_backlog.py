"""Lit, dans les annonces d'une société, ce que ses commandes à livrer sont devenues.

Beaucoup de sociétés en parlent sans les étiqueter dans leurs comptes. Un carnet qui baisse écarte
la société : il est lu juste, ou pas du tout. Seule est comprise la phrase qui donne le montant
d'aujourd'hui, puis un ou plusieurs montants plus anciens, chacun avec sa date. Tout mot inconnu
avant « backlog » fait taire, comme un titre juste au-dessus : ce serait peut-être le carnet d'un
seul métier.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from modules.portfolio.entities.idea import Announcement
from modules.portfolio.use_cases.english_amounts import MONTHS, NUMBER, SIGN, UNIT, read_amount

_YEAR_DAYS = 365
_SAME_DAY_MARGIN = 10
# Neuf mois, depuis la fin du dernier exercice. Plus près, une simple saison creuse passerait pour
# une baisse ; plus loin, c'est une autre époque.
_SHORTEST = timedelta(days=260)
_LONGEST = timedelta(days=_YEAR_DAYS + _SAME_DAY_MARGIN)

_DATE = rf"(?:as of|at|on)\s+(?:{'|'.join(MONTHS)})\s+\d{{1,2}},?\s+20\d\d"
_AMOUNT = rf"(?:approximately\s+|about\s+)?{SIGN}{NUMBER}\s?(?:{UNIT})"
_QUALIFIER = r"(?:our|its|the|company[’']s|consolidated|total|record|ending|project|sales|order)"
_SENTENCE = re.compile(
    rf"\W*(?:(?P<opening>{_DATE}),?\s+)?(?:{_QUALIFIER}\s+)*backlog(?:\s?\(?\d\)?)?\s+"
    rf"(?:(?P<beside>{_DATE}),?\s+)?"
    r"(?:(?:was|is|of|totaled|stood at|(?:increased|decreased|declined|grew|rose|fell)"
    r"(?:\s+(?:by\s+)?\d+(?:\.\d+)?\s?%)?\s+to)\s+)?"
    rf"(?P<now>{_AMOUNT})(?:\s+(?P<after>{_DATE}))?,?\s+"
    r"(?:(?:as\s+)?compared\s+(?:to|with)|versus|(?:(?:up|down)\s+(?:\d+(?:\.\d+)?\s?%\s+)?)?from)"
    rf"\s+(?P<before>{_AMOUNT}\s+{_DATE}(?:,?\s+and\s+{_AMOUNT}\s+{_DATE})*)",
    re.I,
)
_BEFORE = re.compile(rf"(?P<amount>{_AMOUNT})\s+(?P<day>{_DATE})", re.I)
_PARTS = re.compile(rf"(?P<number>{NUMBER})\s?(?P<unit>{UNIT})", re.I)
_DAY = re.compile(rf"(?P<month>{'|'.join(MONTHS)})\s+(?P<day>\d{{1,2}}),?\s+(?P<year>20\d\d)", re.I)
# Un point après une majuscule est celui d'une abréviation : « U.S. Backlog ».
_SENTENCE_START = re.compile(r"(?<=[^A-Z]\.)\s+(?=\W?[A-Z])")
# Une ligne qui ne finit pas par une phrase est peut-être un titre, ou le début de la suivante.
_IS_FINISHED = re.compile(r"[.!?]\W*$|^(?!.*\bsegment).*\d", re.I)
_MONEY = re.compile(rf"{SIGN}{NUMBER}", re.I)
_RISES = re.compile(
    r"\bbacklog\s+(?:has\s+|have\s+)?(?:increased|grew|grown|rose|growth|up)\b"
    r"|\bbacklog\b[^.\n]*\b(?:record|up\s+\d)"
    r"|\b(?:record|higher|growing|growth|grew|increased?|rise)\s+(?:[\w’'-]+\s+){0,3}backlog\b",
    re.I,
)


@dataclass(frozen=True)
class BacklogChange:
    """Évolution des commandes à livrer : -0,24 si elles ont baissé de 24 % en `days` jours."""

    value: float
    days: int

    @property
    def is_yearly(self) -> bool:
        """Vrai si la comparaison porte sur un an, comme celle des comptes."""
        return abs(self.days - _YEAR_DAYS) <= _SAME_DAY_MARGIN


def read_backlog(announcements: Iterable[Announcement], end: date) -> BacklogChange | None:
    """Évolution des commandes jusqu'à la fin d'un trimestre : la plus proche d'un an.

    Args:
        announcements: Les annonces de la société sorties depuis cette fin.
        end: Dernier jour du trimestre.

    Returns:
        L'évolution, `None` si aucune phrase n'est sûre, ou si l'annonce se contredit.
    """
    texts = [said.text for said in announcements]
    found = {
        change
        for text in texts
        for sentence in _sentences(text)
        if (known := _SENTENCE.match(sentence)) and not _MONEY.search(sentence, known.end())
        for change in _changes(known, end)
    }
    if not found:
        return None
    days = min((change.days for change in found), key=lambda known: abs(known - _YEAR_DAYS))
    nearest = [change for change in found if change.days == days]
    if len({change.value < 0 for change in nearest}) > 1:
        return None
    change = min(nearest, key=lambda change: change.value)
    # Un carnet qui monte à un endroit et baisse à un autre : ce n'est pas le même.
    return None if change.value < 0 and any(map(_RISES.search, texts)) else change


def _sentences(text: str) -> Iterable[str]:
    """Les phrases dont le sens ne dépend pas de la ligne d'avant."""
    before = "."
    for line in filter(str.strip, text.split("\n")):
        first, *others = _SENTENCE_START.split(line)
        if _IS_FINISHED.search(before):
            yield first
        yield from others
        before = line


def _changes(sentence: re.Match[str], end: date) -> Iterable[BacklogChange]:
    """Une évolution pour chaque ancien montant de la phrase, si elle parle de ce trimestre."""
    stated = (sentence[name] for name in ("opening", "beside", "after"))
    days = [_day(text) for text in stated if text]
    if any(day is None or abs((day - end).days) > _SAME_DAY_MARGIN for day in days):
        return
    now = _value(sentence["now"])
    for old in _BEFORE.finditer(sentence["before"]):
        day, before = _day(old["day"]), _value(old["amount"])
        if day is not None and before > 0 and _SHORTEST <= end - day <= _LONGEST:
            yield BacklogChange(now / before - 1, (end - day).days)


def _value(amount: str) -> float:
    parts = _PARTS.search(amount)
    return float(read_amount(parts["number"], parts["unit"])) if parts else 0.0


def _day(text: str) -> date | None:
    found = _DAY.search(text)
    if found is None:
        return None
    try:
        return date(int(found["year"]), MONTHS.index(found["month"].lower()) + 1, int(found["day"]))
    except ValueError:
        return None
