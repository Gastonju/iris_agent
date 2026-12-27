"""Un prix qui saute : division d'actions, ou vrai mouvement du marché ?

Le prix seul ne le dit pas : −50 % peut être une division par deux ou une catastrophe. La preuve
vient des rapports de la société : le rapport de division qu'elle déclare, son nombre d'actions, et
ses anciens nombres d'actions. Après une division, la règle comptable l'oblige à les réécrire à la
nouvelle échelle ; après une émission massive d'actions, elle n'y touche pas. Sans preuve, ou si les
rapports se contredisent, le saut reste inexpliqué, et les prix d'avant ne se comparent plus à ceux
d'après.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date

from modules.portfolio.entities.corporate_action import (
    SMALLEST_JUMP,
    PriceJump,
    Verdict,
    is_jump,
)

# Le prix bouge aussi pour de vrai ce jour-là. Deux preuves d'accord tolèrent un plus grand écart.
_ONE_PROOF, _TWO_PROOFS = math.log(1.10), math.log(1.25)
# Un ancien nombre réécrit l'est exactement : seuls les arrondis de la société l'en éloignent.
_REWRITTEN_TOLERANCE = math.log(1.015)
# Aucune division dans cet intervalle : quelques actions émises ou rachetées, rien de plus.
_SAME_SHARES = (0.75, 1.33)
# Une seule preuve ne suffit pas pour une petite division : un krach de moitié tombe souvent, par
# hasard, en face d'une vieille division par deux encore citée, ou d'une grosse émission d'actions.
_SMALLEST_WITH_ONE_PROOF = 2.9


class _Contradiction(Exception):
    """Des rapports ne donnent pas le même nombre d'actions pour le même jour."""


@dataclass(frozen=True)
class ShareCount:
    """Nombre d'actions écrit dans un rapport.

    Attributes:
        filing: Numéro du rapport.
        filed: Jour où il est sorti.
        counted: Jour auquel ce nombre se rapporte.
        number: Nombre d'actions, positif.
        amended: Vrai si ce rapport en corrige un autre.
    """

    filing: str
    filed: date
    counted: date
    number: float
    amended: bool = False


@dataclass(frozen=True)
class SplitEvidence:
    """Ce qu'une société a déclaré.

    Attributes:
        ratios: Rapport de division déclaré, par date de publication. 10 ou 0,1 selon le sens,
            que les sociétés n'écrivent pas toutes pareil.
        shares: Mesures du nombre d'actions, de la meilleure à la moins bonne. Chacune ne se
            compare qu'à elle-même.
        periods: Pour chaque période passée, son nombre d'actions d'après chaque rapport qui en a
            parlé.
    """

    ratios: Collection[tuple[date, float]] = ()
    shares: Sequence[Collection[ShareCount]] = ()
    periods: Sequence[Collection[ShareCount]] = ()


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


def confirmed_by_main_security(
    jumps: Iterable[PriceJump], main: Collection[PriceJump]
) -> list[PriceJump]:
    """Garde les verdicts d'un titre secondaire que le titre principal confirme.

    Les rapports parlent de l'action ordinaire. Un bon de souscription, une action de préférence ou
    une autre catégorie d'actions ne suit pas forcément ses divisions : sans le même saut, au même
    moment et de la même taille, sur le titre principal, rien n'est prouvé.

    Args:
        jumps: Sauts du titre secondaire.
        main: Sauts du titre principal de la même société.
    """
    return [
        jump
        if any(_same_event(jump, other) for other in main)
        else replace(jump, verdict=Verdict.UNKNOWN, ratio=1.0, evidence="")
        for jump in jumps
    ]


def _same_event(first: PriceJump, second: PriceJump) -> bool:
    return (
        (first.verdict, first.ratio) == (second.verdict, second.ratio)
        and first.last_old_day < second.first_new_day
        and second.last_old_day < first.first_new_day
    )


def _explain(before: date, after: date, drop: float, evidence: SplitEvidence) -> PriceJump:
    """Verdict pour un prix divisé par `drop` entre deux jours."""
    ratios = [
        max(value, 1 / value)
        for published, value in evidence.ratios
        if published >= before and value > 0 and value != 1
    ]
    declared = _closest(drop, (way for ratio in ratios for way in (ratio, 1 / ratio)))
    # Une société qui en cite plusieurs en a toujours un près du prix : cela ne prouve plus rien.
    one_ratio = bool(ratios) and _gap(max(ratios), min(ratios)) <= _ONE_PROOF
    try:
        changes = [_shares_change(counts, before, after) for counts in evidence.shares]
    except _Contradiction:
        return PriceJump(before, after, Verdict.UNKNOWN)
    change = next((change for change in changes if change is not None), None)
    rewritten = _rewritten_ratio(drop, evidence.periods, before, after)
    if change is not None and _SAME_SHARES[0] < change < _SAME_SHARES[1]:
        if rewritten or (declared and _gap(drop, declared) <= _ONE_PROOF):
            return PriceJump(before, after, Verdict.UNKNOWN)  # Deux preuves contraires.
        return PriceJump(before, after, Verdict.MARKET_MOVE, evidence="share_count")
    if declared and change and _gap(declared, change) <= _TWO_PROOFS:
        if _gap(drop, declared) > _TWO_PROOFS:
            return PriceJump(before, after, Verdict.UNKNOWN)
        return PriceJump(before, after, Verdict.SPLIT, declared, "declared_ratio+share_count")
    if rewritten:
        return PriceJump(before, after, Verdict.SPLIT, rewritten, "share_count")
    # Une moyenne d'actions peut bouger pour d'autres raisons : ici, seul son sens compte.
    same_way = change is None or (declared is not None and (change > 1) == (declared > 1))
    if declared and one_ratio and same_way and _is_sure_alone(drop, declared):
        return PriceJump(before, after, Verdict.SPLIT, declared, "declared_ratio")
    # Seul, un nombre d'actions trois fois plus grand ne prouve rien : une société au bord de la
    # faillite en émet autant pendant que son prix s'effondre.
    return PriceJump(before, after, Verdict.UNKNOWN)


def _rewritten_ratio(
    drop: float, periods: Iterable[Collection[ShareCount]], before: date, after: date
) -> float | None:
    """Division que la société a appliquée à ses anciens nombres d'actions, si le prix la suit.

    Args:
        drop: De combien le prix a été divisé.
        periods: Nombre d'actions de chaque période passée, rapport par rapport.
        before: Dernier jour connu à l'ancien prix.
        after: Premier jour connu au nouveau prix.
    """
    changes = []
    for counts in periods:
        old = [count for count in counts if count.filed <= before]
        new = [count for count in counts if count.filed >= after]
        if old and new:
            last = max(old, key=lambda count: (count.filed, count.filing))
            first = min(new, key=lambda count: (count.filed, count.filing))
            changes.append(first.number / last.number)
    # Un rapport plus lointain peut compter en plus une autre division : le prix ne la suit pas.
    near = [change for change in changes if _gap(drop, change) <= _TWO_PROOFS]
    if not near:
        return None
    # Une division est entière ou en demies, comme 25 pour 1 ou 3 pour 2.
    size = round(2 * max(near[0], 1 / near[0])) / 2
    ratio = size if near[0] > 1 else 1 / size
    is_agreed = all(_gap(change, ratio) <= _REWRITTEN_TOLERANCE for change in near)
    return ratio if is_agreed and size >= SMALLEST_JUMP else None


def _is_sure_alone(drop: float, ratio: float) -> bool:
    """Vrai si une seule preuve suffit : une grosse division, et un prix qui la suit de près."""
    return max(ratio, 1 / ratio) >= _SMALLEST_WITH_ONE_PROOF and _gap(drop, ratio) <= _ONE_PROOF


def _shares_change(counts: Collection[ShareCount], before: date, after: date) -> float | None:
    """Nombre d'actions après un saut, divisé par celui d'avant. `None` s'il en manque un.

    Un rapport sorti après le saut peut redonner un ancien nombre à la nouvelle échelle : pour
    « avant », seuls comptent les rapports déjà sortis.

    Args:
        counts: Une même mesure, rapport par rapport.
        before: Dernier jour connu à l'ancien prix.
        after: Premier jour connu au nouveau prix.

    Raises:
        _Contradiction: Un des deux nombres dépend du rapport que l'on croit.
    """
    old = [count for count in counts if count.filed <= before]
    new = [count for count in counts if count.counted >= after]
    if not old or not new:
        return None
    last, first = max(count.counted for count in old), min(count.counted for count in new)
    return _agreed_number([count for count in new if count.counted == first]) / _agreed_number(
        [count for count in old if count.counted == last]
    )


def _agreed_number(counts: Collection[ShareCount]) -> float:
    """Nombre d'actions d'un jour donné, d'après tous les rapports qui en parlent.

    Un rapport qui en corrige un autre a le dernier mot. Sinon, deux nombres différents peuvent
    être deux catégories d'actions, ou une erreur : aucun n'est choisi.

    Raises:
        _Contradiction: Les rapports ne s'accordent pas.
    """
    numbers = {count.number for count in counts}
    if len(numbers) > 1:
        filed = max(count.filed for count in counts)
        latest = [count for count in counts if count.filed == filed]
        numbers = {count.number for count in latest}
        if len(numbers) > 1 or not all(count.amended for count in latest):
            raise _Contradiction
    return numbers.pop()


def _closest(value: float, ratios: Iterable[float]) -> float | None:
    return min(ratios, key=lambda ratio: _gap(value, ratio), default=None)


def _gap(first: float, second: float) -> float:
    """Écart entre deux rapports : le même entre 2 et 1 qu'entre 1 et 2."""
    return abs(math.log(first / second))
