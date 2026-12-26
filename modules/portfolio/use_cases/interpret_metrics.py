"""Constats en français, tirés de règles fixes : mêmes comptes, mêmes phrases, sans aucune IA.

Une IA pourra plus tard reformuler ces constats. Elle ne pourra ni en créer, ni changer un chiffre :
elle ne reçoit que ce qui sort d'ici.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.insight import Direction, Insight
from modules.portfolio.entities.metric import Metric, Unit
from modules.portfolio.entities.statement import Statement
from modules.portfolio.entities.wording import CAVEATS, READINGS
from modules.portfolio.use_cases.calculate_metrics import (
    calculate_metric,
    same_contents,
    year_before,
)
from modules.portfolio.use_cases.find_trends import direction_between
from modules.portfolio.use_cases.metric_catalog import CATALOG

_FIRST_PLURAL = 2
_FRENCH = str.maketrans({",": "\u202f", ".": ",", "-": "\u2212"})
_VERBS = {Direction.RISING: "augmente", Direction.FALLING: "baisse"}
# Moins de dette rassure. Investir plus ou moins, en revanche, ne dit rien tout seul.
_BETTER_WHEN_LOWER = frozenset({"debt_to_assets", "net_debt_to_ebitda"})
_NEITHER_GOOD_NOR_BAD = frozenset({"capex_intensity"})
_READABLE = tuple(definition for definition in CATALOG if definition.id in READINGS)


def interpret(
    statements: Sequence[Statement], business: BusinessType = BusinessType.UNKNOWN
) -> tuple[Insight, ...]:
    """Constats sur la période la plus récente, comparée à la même un an plus tôt.

    Args:
        statements: Relevés de même durée d'une société, du plus récent au plus ancien.
        business: Son métier.

    Returns:
        Un constat par indicateur qui a vraiment bougé. Un indicateur stable, absent, ou fait de
        lignes différentes d'une année à l'autre n'en a pas.
    """
    if not statements or (before := year_before(statements[0], statements)) is None:
        return ()
    found = []
    for definition in _READABLE:
        if statements[0].kind not in definition.kinds:
            continue
        current = calculate_metric(definition, statements[0], statements, business)
        previous = calculate_metric(definition, before, statements, business)
        if insight := _insight(current, previous):
            found.append(insight)
    return tuple(found)


def _insight(current: Metric, previous: Metric) -> Insight | None:
    if current.value is None or previous.value is None:
        return None
    direction = direction_between(current, previous)
    if direction not in _VERBS or not same_contents(current.inputs, previous.inputs):
        return None
    rises, falls = READINGS[current.definition.id]
    caveats = sorted(current.caveats | previous.caveats)
    return Insight(
        current,
        previous,
        direction,
        _observation(
            current.definition.name, current.definition.unit, direction, current, previous
        ),
        rises if direction is Direction.RISING else falls,
        current.inputs + previous.inputs,
        (current.definition.limits, *(CAVEATS[caveat] for caveat in caveats)),
        _is_better(current.definition.id, direction),
    )


def _is_better(metric: str, direction: Direction) -> bool | None:
    if metric in _NEITHER_GOOD_NOR_BAD:
        return None
    return (direction is Direction.FALLING) is (metric in _BETTER_WHEN_LOWER)


def _observation(
    name: str, unit: Unit, direction: Direction, current: Metric, previous: Metric
) -> str:
    now, before = current.value or Decimal(0), previous.value or Decimal(0)
    size = abs(now - before)
    if unit is Unit.PERCENT:
        points = _number(size * 100)
        # En français, le pluriel commence à deux : « 1,9 point ».
        plural = "s" * (size * 100 >= _FIRST_PLURAL)
        values = (f"{points} point{plural}", _percent(before), _percent(now))
    else:
        values = (_number(size, 2), f"{_number(before, 2)} fois", f"{_number(now, 2)} fois")
    change, old, new = values
    return f"{name} : {_VERBS[direction]} de {change}, de {old} à {new}."


def _percent(value: Decimal) -> str:
    return f"{_number(value * 100)} %"


def _number(value: Decimal, digits: int = 1) -> str:
    """Nombre écrit à la française, avec une espace entre les milliers."""
    return f"{value:,.{digits}f}".translate(_FRENCH)
