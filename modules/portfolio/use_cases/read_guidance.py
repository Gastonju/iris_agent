"""Ce qu'une direction dit de ses propres prévisions, dans son annonce de résultats.

Les hausses sont annoncées en toutes lettres. Les baisses se cachent : « révisées », « vers le bas
de la fourchette », ou deux montants que le lecteur doit comparer lui-même. Dans le doute, une
prévision est donc lue comme abaissée : une idée de moins vaut mieux qu'une raison manquée.

Essai du 27 décembre 2026 sur 3 822 annonces : 511 hausses et 209 baisses. Toutes les tournures
inhabituelles ont été relues, et celles qui parlaient d'autre chose ont servi d'exemples. Restent
hors de portée les anciennes et nouvelles prévisions données dans un tableau.
"""

from __future__ import annotations

import re
import statistics
from collections.abc import Iterable, Iterator
from enum import StrEnum

_FORECAST = r"(?:guidance|outlook|forecast)"
# Une phrase s'arrête à un point, sauf à l'intérieur d'un nombre.
_SAME_SENTENCE = r"(?:[^.;\n]|\.\d)"
_RAISED = re.compile(
    r"\b(?:rais(?:es|ed|ing)|increas(?:es|ed|ing)|strengthens|boosts?)\b"
    rf"([^.;\n]{{0,60}}?)\b{_FORECAST}\b",
    re.I,
)
# Ce qui bouge n'est pas la prévision, ou c'est une prévision de dépenses.
_OTHER_SUBJECT = re.compile(
    r"\b(?:capital|capex|opex|costs?|expens\w+|expenditures?|spending|investments?|tax|dividends?"
    r"|repurchases?|acquisitions?|dispositions?|dilution|demand|loss(?:es)?|leverage|debt|interest"
    r"|ETR|tariffs?|confidence|risks?|support\w*|exceed\w*)\b",
    re.I,
)
_LOWERED = re.compile(
    r"\b(?:lower(?:s|ed|ing)|reduc(?:es|ed|ing)|cut(?:s|ting)?|withdraw\w*|suspend\w*"
    r"|trim(?:s|med|ming)|slash(?:es|ed|ing)|moderat(?:es?|ed|ing)|paus(?:es?|ed|ing)"
    r"|temper(?:s|ing|ed (?:its|our|the))|downgrad(?:es?|ed|ing)|rescind(?:s|ed|ing)?"
    r"|soften(?:s|ed|ing)"
    r"|(?:pull|scal|dial|walk)(?:es|s|ed|ing) back|(?:brings?|bringing|brought|tak(?:es?|ing)|took)"
    r" down|more (?:cautious|conservative))\b"
    rf"[^.\n]{{0,60}}\b{_FORECAST}\b"
    # « En dessous de nos prévisions », pour un trimestre passé ou à venir.
    rf"|\b(?:f(?:a|e)ll(?:s|ing)?|came|com(?:es?|ing)) (?:in |\w+ly )?short of\b"
    rf"[^.\n]{{0,40}}\b{_FORECAST}\b"
    rf"|\bmiss(?:es|ed|ing)?\b[^.;\n]{{0,25}}\b{_FORECAST}\b"
    rf"|(?<!table )\b(?:below|lower than)\b[^.\n]{{0,40}}\b{_FORECAST}\b"
    rf"|\b{_FORECAST}\b[^.;\n]{{0,30}}\b(?:lowered|reduced|cut|withdrawn|suspended|downwards?"
    r"|downgraded|tempered|paused|rescinded|on hold)\b"
    rf"|\bno longer (?:expects?|anticipates?)\b[^.;\n]{{0,30}}\b(?:achieve|meet|reach)\b"
    # « Mises à jour pour tenir compte d'une demande plus faible. »
    rf"|\b(?:updat|adjust)(?:es?|ed|ing)\b[^.;\n]{{0,40}}\b{_FORECAST}\b[^.;\n]{{0,15}}"
    r"\bto (?:reflect|account for)\b[^.;\n]{0,80}"
    r"\b(?:headwinds?|soft(?:er|ness)|weak(?:er|ness)|pressures?)\b"
    # « Désormais à peine positive, contre plus de 50 millions prévus auparavant. »
    r"|\b(?:slightly positive|break-?\s?even|negative)\b[^.;\n]{0,15}"
    r"\b(?:compared (?:to|with)|versus|vs\.?|from)\b[^.;\n]{0,15}"
    rf"\b(?:prior|previous|original|initial)\b[^.;\n]{{0,30}}\b(?:{_FORECAST}|range|estimate)\b"
    r"(?! of (?:a )?(?:loss|negative))",
    re.I,
)
# « Revues pour tenir compte de ventes plus faibles. » Des impôts ou des intérêts plus faibles, eux,
# sont une bonne nouvelle.
_REFLECTS_LOWER = re.compile(
    rf"\b(?:updat|adjust|refin|revis)(?:es?|ed|ing)\b[^.;\n]{{0,80}}\b{_FORECAST}\b[^.;\n]{{0,15}}"
    r"\bto (?:\w+ly )?(?:reflect|account for) (?:a )?(?:lower|reduced|slower)\b([^.;\n]{0,60}?)"
    r"\b(?:revenues?|sales|volumes?|orders|bookings|shipments|prices|pricing|margins?|growth)\b",
    re.I,
)
# « Nous attendons le bas de la fourchette ». Relever ce bas est une bonne nouvelle, et « même au
# bas de la fourchette » ne dit pas que l'on y sera.
_LOW_END = re.compile(
    r"\b(?:expect(?:s|ed)?|anticipate[sd]?|project(?:s|ed)?|target(?:s|ing)?|likely|track)\b"
    rf"({_SAME_SENTENCE}{{0,100}}?)(?<!even )\b(?:at|near|towards?|around|closer to|in|meet|below) "
    r"the (?:low|lower|bottom)[ -](?:end|half)\b(?! or)",
    re.I,
)
# « Nous resserrons nos prévisions vers la moitié basse. »
_NARROWED = re.compile(
    rf"\bnarrow(?:s|ed|ing)\b({_SAME_SENTENCE}{{0,100}}?)\b(?:to|towards?|into) "
    r"the (?:low|lower|bottom)[ -](?:end|half)\b",
    re.I,
)
# Une direction qui relève ses prévisions le dit. Relues une par une, les annonces de prévisions
# « révisées » sans autre précision étaient des baisses environ trois fois sur quatre.
_REVISED = re.compile(
    r"(?<!\bor )(?<!\bto )\brevis(?:es?|ed|ing|ion)\b"
    rf"{_SAME_SENTENCE}{{0,60}}\b(?:{_FORECAST}|expectations)\b{_SAME_SENTENCE}{{0,60}}"
    rf"|\b{_FORECAST}\b[^.;\n]{{0,30}}\b(?<!or )(?<!to )revis(?:ed|ion)\b{_SAME_SENTENCE}{{0,60}}",
    re.I,
)
_NOT_LOWER = re.compile(
    r"\b(?:upwards?|up|rais\w+|increas\w+|higher|stronger\w*|reiterat\w+|reaffirm\w+|stable"
    r"|definition)\b",
    re.I,
)

# Un montant, ou une fourchette. Un montant négatif s'écrit entre parenthèses : il est laissé de
# côté, parce que « plus petit » y veut dire « meilleur ».
_UNIT = r"billion|million|thousand|percent|basis points|%|[BMK]\b"
_AMOUNT = rf"(?<![($\d.,])\$?\d[\d,]*(?:\.\d+)?(?:\s?(?:{_UNIT}))?"
# « Augmentée de 37 à 1 855 millions » n'est pas une fourchette.
_RANGE = rf"(?<!\bby ){_AMOUNT}(?:\s?(?:to|and|-|–|—)\s?(?:approximately )?{_AMOUNT})?"
_RANGES = re.compile(_RANGE, re.I)
_NUMBER_AND_UNIT = re.compile(rf"(\d[\d,]*(?:\.\d+)?)\s?({_UNIT})?", re.I)
_OLD_FORECAST = re.compile(
    r"\b(?:prior|previous(?:ly)?|original|initial)\b(?! to\b)"
    rf"(?P<said>[^\d$.;\n]{{0,70}})(?P<old>{_RANGE})",
    re.I,
)
# « Désormais attendu entre 400 et 420, contre 450 à 470. » Suivi d'une période, le second montant
# serait celui d'un trimestre passé.
_NOW_DOWN = re.compile(
    r"\bnow (?:\w+ly )?(?:expect|anticipat|project|estimat|forecast|target)\w*\b"
    rf"{_SAME_SENTENCE}{{0,150}}?\bdown from (?:between |a range of |approximately )?{_RANGE}"
    r"(?=\s*(?:[;)\n]|[,.](?!\d)|$|previously\b|before\b))",
    re.I,
)
_SENTENCE_END = re.compile(r"[;\n]|\.(?!\d)")
_LONGEST_SENTENCE = 300
_ABOUT_FORECAST = re.compile(
    rf"\b(?:{_FORECAST}|expect\w*|range|estimat\w+|project\w+|target\w*)\b", re.I
)
# Comparé au trimestre ou à l'an dernier : ce n'est plus une prévision.
_PAST = re.compile(r"\b(?:year|quarter|month|period)\b", re.I)
# Ici, le plus petit des deux montants n'est pas le moins bon.
_OTHER_WAY = re.compile(
    r"\b(?:flat|negative|(?:down|declin\w+|decreas\w+)(?! from))\b"
    r"|\b(?:above|ahead of|up from|increase from)\b\D{0,60}$",
    re.I,
)
_SCALES = {"billion": 1e9, "b": 1e9, "million": 1e6, "m": 1e6, "thousand": 1e3, "k": 1e3}
_SHARES = {"%": "%", "percent": "%", "basis points": "basis points"}
# Resserrer une fourchette déplace un peu son milieu. À l'inverse, deux montants trop éloignés ne
# parlent pas de la même chose.
_SAME, _UNRELATED = 0.995, 0.3


class Guidance(StrEnum):
    """Sens dans lequel les prévisions ont bougé."""

    RAISED = "raised"
    # Abaissées, ou revues sans dire qu'elles montent.
    LOWERED = "lowered"
    # Tenues, absentes, ou dites autrement : rien à en conclure.
    UNSAID = "unsaid"


def read_guidance(texts: Iterable[str]) -> Guidance:
    """Cherche si la société relève ou baisse ses prévisions.

    Une seule baisse l'emporte sur toutes les hausses : une société met les bonnes nouvelles devant.

    Args:
        texts: Ses annonces, en anglais.
    """
    announced = list(texts)
    changes = [change for text in announced for change in _changes(text)]
    if any(_says_lower(text) for text in announced) or any(change < _SAME for change in changes):
        return Guidance.LOWERED
    raised = (found for text in announced for found in _RAISED.finditer(text))
    if any(not _OTHER_SUBJECT.search(found[1]) for found in raised):
        return Guidance.RAISED
    revised = (found[0] for text in announced for found in _REVISED.finditer(text))
    if not changes and any(
        not (_NOT_LOWER.search(said) or _OTHER_SUBJECT.search(said)) for said in revised
    ):
        return Guidance.LOWERED
    return Guidance.UNSAID


def _says_lower(text: str) -> bool:
    rules = (_LOW_END, _NARROWED, _REFLECTS_LOWER)
    others = [found[1] for rule in rules for found in rule.finditer(text)]
    lower = (_sentence_until(text, found) + found[0] for found in _NOW_DOWN.finditer(text))
    others += [said for said in lower if not _OTHER_WAY.search(said)]
    return bool(_LOWERED.search(text)) or any(not _OTHER_SUBJECT.search(said) for said in others)


def _sentence_until(text: str, found: re.Match[str]) -> str:
    """Début de la phrase, jusqu'à ce qui a été trouvé."""
    start = max(0, found.start() - _LONGEST_SENTENCE)
    return _SENTENCE_END.split(text[start : found.start()])[-1]


def _changes(text: str) -> Iterator[float]:
    """Nouvelles prévisions divisées par les anciennes, quand l'annonce donne les deux montants."""
    for found in _OLD_FORECAST.finditer(text):
        before = _sentence_until(text, found)
        said = before + found["said"]
        if _PAST.search(found["said"]) or _OTHER_SUBJECT.search(said) or _OTHER_WAY.search(said):
            continue
        old = _middle(found["old"])
        if old is None or not _ABOUT_FORECAST.search(said):
            continue
        # Le nouveau montant est le plus proche, dans la même unité.
        candidates = (_middle(amounts) for amounts in reversed(_RANGES.findall(before)))
        new = next((middle for middle in candidates if middle and middle[0] == old[0]), None)
        if new and old[1] and new[1] / old[1] > _UNRELATED:
            yield new[1] / old[1]


def _middle(amounts: str) -> tuple[str, float] | None:
    """Unité et milieu d'une fourchette. `None` sans unité : ce peut être une date ou un renvoi."""
    found = [(number, unit.lower()) for number, unit in _NUMBER_AND_UNIT.findall(amounts)]
    last = found[-1][1]
    kind = _SHARES.get(last) or ("$" if "$" in amounts else None)
    if kind is None:
        return None
    # « De 1,1 à 1,2 milliard » : l'unité du second montant vaut aussi pour le premier.
    values = [
        float(number.replace(",", "")) * _SCALES.get(unit or last, 1.0) for number, unit in found
    ]
    return kind, statistics.fmean(values)
