"""Ce qui change le prix d'une action sans changer sa valeur : division, regroupement, dividende."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

# Une division courante commence à trois actions pour deux : le prix perd alors un tiers.
SMALLEST_JUMP = 1.4


class Verdict(StrEnum):
    """Ce qui explique un saut de prix."""

    SPLIT = "split"
    MARKET_MOVE = "market_move"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class PriceJump:
    """Saut de prix entre deux jours qui se suivent dans une série, et son explication.

    Attributes:
        last_old_day: Dernier jour connu à l'ancien prix.
        first_new_day: Premier jour connu au nouveau prix.
        verdict: Division, vrai mouvement du marché, ou pas encore de preuve.
        ratio: Nombre d'actions reçues pour une ancienne : 10 pour une division par dix, 0,1
            pour un regroupement. 1 si ce n'est pas une division.
        evidence: Preuves trouvées, séparées par un `+`.
    """

    last_old_day: date
    first_new_day: date
    verdict: Verdict
    ratio: float = 1.0
    evidence: str = ""


@dataclass(frozen=True)
class CashDividend:
    """Dividende en argent. `ex_day` est le premier jour où l'action s'échange sans lui."""

    ex_day: date
    amount: float


def is_jump(before: float, after: float) -> bool:
    """Vrai si l'écart entre deux prix est assez grand pour cacher une division.

    Args:
        before: Premier prix, positif.
        after: Prix suivant, positif.
    """
    return max(before / after, after / before) >= SMALLEST_JUMP
