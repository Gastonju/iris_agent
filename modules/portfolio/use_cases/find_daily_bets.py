"""Reconnaît les fonds qui multiplient les mouvements de la bourse, ou qui parient sur sa baisse.

Leur calcul repart de zéro chaque matin : gardés des semaines, ils peuvent perdre même quand la
bourse est revenue à son point de départ. Seul leur nom le dit, et souvent coupé à trente lettres.
Le mot « short » a deux sens : un pari sur la baisse, ou des dettes à courte échéance.
"""

from __future__ import annotations

import re

from modules.portfolio.entities.security import SecurityKind

# « 2x », « x2 », « 200 % », « LevDAX », « Bear »… « Bear. » est l'abréviation allemande de
# « au porteur ».
_MULTIPLE = (
    r"-\s?1x|\b1x short\b|\b-?[2-9]x\b|\bx[2-9]\b|\b[23]00 ?%|\blev(?:erag\w*|er|dax)?\b|lev\b"
    r"|\binverse\b|\bbull\b|\bbear\b(?!\.)|\bdouble short\b"
)
# « Short » suivi d'une échéance ou d'une sorte de dette : des emprunts bientôt remboursés.
_SHORT = (
    r"(?<!long[/-])(?<!ultra[ -])\bshort(?:dax\b|(?![\w/])"
    r"(?![- ]*(?:d(?:ur\w*|ated)?|t(?:e|erm?)?|m(?:at\w*)?|income|bond|high yield|muni\w*"
    r"|treasur\w*|corp\w*|credit|gilts?|swap)\b))"
)
# Ces émetteurs ne vendent, sous ces noms, que des fonds de cette sorte.
_ISSUERS = (
    r"\bprosh\w*\W+(?:tr\W+)?(?:ult\w*|short|long)\b|\bdirexion daily\b"
    r"|\bgraniteshares\b.*\bdaily\b"
)
_DAILY_BET = re.compile(f"{_MULTIPLE}|{_SHORT}|{_ISSUERS}", re.IGNORECASE)


def is_daily_bet(name: str, kind: SecurityKind) -> bool:
    """Vrai pour un fonds dont le nom dit qu'il multiplie les mouvements ou parie sur la baisse.

    Args:
        name: Son nom.
        kind: Sa nature. Une société peut s'appeler « Bull » sans rien multiplier.
    """
    return kind is SecurityKind.FUND and _DAILY_BET.search(name) is not None
