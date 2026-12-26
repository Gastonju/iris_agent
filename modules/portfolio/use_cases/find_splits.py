"""Un prix qui saute : division d'actions, ou vrai mouvement du marché ?

Le prix seul ne le dit pas : −50 % peut être une division par deux ou une catastrophe. La preuve
vient des rapports de la société : le rapport de division qu'elle déclare, et son nombre d'actions.
Sans preuve, le saut reste inexpliqué, et les prix d'avant ne se comparent plus à ceux d'après.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from modules.portfolio.entities.corporate_action import PriceJump, Verdict, is_jump

# Le prix bouge aussi pour de vrai ce jour-là. Deux preuves d'accord tolèrent un plus grand écart.
_ONE_PROOF, _TWO_PROOFS = math.log(1.10), math.log(1.25)
# Écart admis entre le nombre d'actions et une division, car la société en émet et en rachète.
_SHARES_TOLERANCE = math.log(1.05)
# Aucune division dans cet intervalle : quelques actions émises ou rachetées, rien de plus.
_SAME_SHARES = (0.75, 1.33)
# Une seule preuve ne suffit pas pour une petite division : un krach de moitié tombe souvent, par
# hasard, en face d'une vieille division par deux encore citée, ou d'une grosse émission d'actions.
_SMALLEST_WITH_ONE_PROOF = 2.9
# Assez éloignés les uns des autres pour que quelques actions émises n'y changent rien.
_USUAL_RATIOS = (3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 75, 100)


@dataclass(frozen=True)
class SplitEvidence:
    """Ce qu'une société a déclaré.

    Attributes:
        ratios: Rapport de division déclaré, par date de publication. 10 ou 0,1 selon le sens,
            que les sociétés n'écrivent pas toutes pareil.
        shares: Mesures du nombre d'actions, de la meilleure à la moins bonne. Chacune donne sa
            valeur par date, et ne se compare qu'à elle-même.
    """

    ratios: Collection[tuple[date, float]] = ()
    shares: Sequence[Collection[tuple[date, float]]] = ()


def explain_jumps(prices: Mapping[date, float], evidence: SplitEvidence) -> list[PriceJump]:
    """Cherche les sauts d'une série de prix et ce qui les explique.

    Args:
        prices: Prix bruts, par jour de bourse.
        evidence: Déclarations de la société.

    Returns:
        Un verdict par saut, du plus ancien au plus récent.
    """
    days = sorted(prices)
    return [
        _explain(before, after, prices[before] / prices[after], evidence)
        for before, after in zip(days, days[1:], strict=False)
        if is_jump(prices[before], prices[after])
    ]


def _explain(before: date, after: date, drop: float, evidence: SplitEvidence) -> PriceJump:
    """Verdict pour un prix divisé par `drop` entre deux jours."""
    declared = _closest(
        drop,
        (
            ratio
            for published, value in evidence.ratios
            if published >= before and value > 0 and value != 1
            for ratio in (value, 1 / value)
        ),
    )
    changes = (_shares_change(shares, after) for shares in evidence.shares)
    change = next((change for change in changes if change is not None), None)
    if change is not None and _SAME_SHARES[0] < change < _SAME_SHARES[1]:
        if declared and _gap(drop, declared) <= _ONE_PROOF:
            return PriceJump(before, after, Verdict.UNKNOWN)  # Deux preuves contraires.
        return PriceJump(before, after, Verdict.MARKET_MOVE, evidence="share_count")
    if declared and change and _gap(declared, change) <= _TWO_PROOFS:
        if _gap(drop, declared) > _TWO_PROOFS:
            return PriceJump(before, after, Verdict.UNKNOWN)
        return PriceJump(before, after, Verdict.SPLIT, declared, "declared_ratio+share_count")
    # Une moyenne d'actions peut bouger pour d'autres raisons : ici, seul son sens compte.
    same_way = change is None or (declared is not None and (change > 1) == (declared > 1))
    if declared and same_way and _is_sure_alone(drop, declared):
        return PriceJump(before, after, Verdict.SPLIT, declared, "declared_ratio")
    if change:
        counted = _closest(change, (way for n in _USUAL_RATIOS for way in (n, 1 / n)))
        if counted and _gap(change, counted) <= _SHARES_TOLERANCE and _is_sure_alone(drop, counted):
            return PriceJump(before, after, Verdict.SPLIT, counted, "share_count")
    return PriceJump(before, after, Verdict.UNKNOWN)


def _is_sure_alone(drop: float, ratio: float) -> bool:
    """Vrai si une seule preuve suffit : une grosse division, et un prix qui la suit de près."""
    return max(ratio, 1 / ratio) >= _SMALLEST_WITH_ONE_PROOF and _gap(drop, ratio) <= _ONE_PROOF


def _shares_change(shares: Iterable[tuple[date, float]], day: date) -> float | None:
    """Nombre d'actions juste après ce jour, divisé par celui d'avant. `None` s'il en manque un."""
    known = sorted((counted, number) for counted, number in shares if number > 0)
    before = [number for counted, number in known if counted < day]
    after = [number for counted, number in known if counted >= day]
    return after[0] / before[-1] if before and after else None


def _closest(value: float, ratios: Iterable[float]) -> float | None:
    return min(ratios, key=lambda ratio: _gap(value, ratio), default=None)


def _gap(first: float, second: float) -> float:
    """Écart entre deux rapports : le même entre 2 et 1 qu'entre 1 et 2."""
    return abs(math.log(first / second))
