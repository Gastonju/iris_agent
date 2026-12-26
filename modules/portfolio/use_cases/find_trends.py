"""Suite d'un indicateur dans le temps : son sens, et depuis combien de périodes il dure."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from itertools import pairwise

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.insight import Direction, Trend
from modules.portfolio.entities.metric import Metric, MetricDefinition, Unit
from modules.portfolio.entities.statement import Statement
from modules.portfolio.use_cases.calculate_metrics import calculate_metric, same_contents
from modules.portfolio.use_cases.fiscal_years import follows

_FEWEST_POINTS = 3
# En dessous, une variation n'est que du bruit : un demi-point, ou deux pour cent d'un montant.
_NOISE_POINTS = Decimal("0.005")
_NOISE_SHARE = Decimal("0.02")


def direction_between(now: Metric, before: Metric) -> Direction:
    """Sens de la variation entre deux valeurs du même indicateur.

    Args:
        now: Valeur récente. Les deux indicateurs doivent avoir une valeur.
        before: Valeur plus ancienne.
    """
    latest, base = now.value or Decimal(0), before.value or Decimal(0)
    change = latest - base
    in_points = now.definition.unit in {Unit.PERCENT, Unit.POINTS}
    noise = _NOISE_POINTS if in_points else _NOISE_SHARE * max(abs(latest), abs(base))
    if abs(change) <= noise:
        return Direction.STABLE
    return Direction.RISING if change > 0 else Direction.FALLING


def find_trend(
    definition: MetricDefinition,
    statements: Sequence[Statement],
    business: BusinessType = BusinessType.UNKNOWN,
) -> Trend | None:
    """Tendance d'un indicateur, `None` s'il n'est pas connu sur trois périodes qui se suivent.

    Args:
        definition: Indicateur suivi.
        statements: Relevés de même durée, du plus récent au plus ancien.
        business: Métier de la société.
    """
    points: list[Metric] = []
    for index, statement in enumerate(statements):
        if index and not follows(statement.end, statements[index - 1].start):
            break
        metric = calculate_metric(definition, statement, statements, business)
        if metric.value is None or (points and not same_contents(metric.inputs, points[-1].inputs)):
            break
        points.append(metric)
    if len(points) < _FEWEST_POINTS:
        return None
    moves = [direction_between(now, before) for now, before in pairwise(points)]
    streak = next((n for n, move in enumerate(moves) if move is not moves[0]), len(moves))
    direction = moves[0] if streak == len(moves) else Direction.MIXED
    return Trend(tuple(points), direction, streak)
