"""Ce qu'une direction dit de ses propres prévisions, dans son annonce de résultats.

Essai du 26 décembre 2026 sur 3 822 annonces : 518 sont comprises comme une hausse. Toutes les
tournures inhabituelles ont été relues, et celles qui parlaient d'autre chose ont servi d'exemples.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from enum import StrEnum

_FORECAST = r"(?:guidance|outlook|forecast)"
_RAISED = re.compile(
    r"\b(?:rais(?:es|ed|ing)|increas(?:es|ed|ing)|strengthens|boosts?)\b"
    rf"([^.;\n]{{0,60}}?)\b{_FORECAST}\b",
    re.I,
)
# Ce qui monte n'est pas la prévision, ou c'est une prévision de dépenses.
_OTHER_SUBJECT = re.compile(
    r"\b(?:capital|capex|costs?|expens\w+|expenditures?|spending|investments?|tax|dividends?"
    r"|repurchases?|acquisitions?|dispositions?|demand"
    r"|confidence|risks?|support\w*|exceed\w*)\b",
    re.I,
)
_LOWERED = re.compile(
    r"\b(?:lower(?:s|ed|ing)|reduc(?:es|ed|ing)|cut(?:s|ting)?|withdraw\w*|suspend\w*)\b"
    rf"[^.\n]{{0,60}}\b{_FORECAST}\b"
    rf"|(?<!table )\bbelow\b[^.\n]{{0,40}}\b{_FORECAST}\b"
    rf"|\b{_FORECAST}\b[^.;\n]{{0,30}}\b(?:lowered|reduced|cut|withdrawn|suspended)\b",
    re.I,
)


class Guidance(StrEnum):
    """Sens dans lequel les prévisions ont bougé."""

    RAISED = "raised"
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
    if any(_LOWERED.search(text) for text in announced):
        return Guidance.LOWERED
    raised = (found for text in announced for found in _RAISED.finditer(text))
    if any(not _OTHER_SUBJECT.search(found[1]) for found in raised):
        return Guidance.RAISED
    return Guidance.UNSAID
