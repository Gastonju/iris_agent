"""Recherche des anomalies : applique chaque règle du catalogue, et dit quand c'est impossible."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from modules.portfolio.entities.anomaly import (
    AnomalyCheck,
    AnomalyRule,
    Differs,
    GrowsFaster,
    KeepsBelow,
    MovesApart,
    Outcome,
    Severity,
)
from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.metric import Metric
from modules.portfolio.entities.statement import Reason, Statement
from modules.portfolio.use_cases.anomaly_catalog import ANOMALIES
from modules.portfolio.use_cases.calculate_metrics import calculate_metric, year_before
from modules.portfolio.use_cases.fiscal_years import follows
from modules.portfolio.use_cases.metric_catalog import CATALOG

_DEFINITIONS = {definition.id: definition for definition in CATALOG}


def detect_anomalies(
    statements: Sequence[Statement], business: BusinessType = BusinessType.UNKNOWN
) -> tuple[AnomalyCheck, ...]:
    """Applique à la période la plus récente toutes les règles qui conviennent à sa durée.

    Args:
        statements: Relevés de même durée d'une société, du plus récent au plus ancien.
        business: Son métier.

    Returns:
        Une vérification par règle, y compris celles qui n'ont rien trouvé ou n'ont pas pu être
        faites : un silence ne doit pas passer pour une bonne nouvelle.
    """
    if not statements:
        return ()
    return tuple(
        _check(rule, statements, business) for rule in ANOMALIES if statements[0].kind in rule.kinds
    )


def _check(
    rule: AnomalyRule, statements: Sequence[Statement], business: BusinessType
) -> AnomalyCheck:
    if isinstance(rule.condition, KeepsBelow):
        return _check_streak(rule, rule.condition, statements, business)
    first, second = _names(rule.condition)
    latest = statements[0]
    evidence = tuple(
        calculate_metric(_DEFINITIONS[name], latest, statements, business)
        for name in (first, second)
    )
    if blocked := next((metric for metric in evidence if metric.value is None), None):
        return _not_checked(rule, latest, blocked)
    gap = _gap(rule.condition, *evidence)
    before = year_before(latest, statements)
    severity = _severity(rule, gap)
    if severity is None or before is None:
        return AnomalyCheck(rule, Outcome.CLEAR, latest.start, latest.end, evidence=evidence)
    return AnomalyCheck(
        rule, Outcome.FOUND, latest.start, latest.end, before.end, gap, severity, evidence
    )


def _names(condition: MovesApart | GrowsFaster | Differs) -> tuple[str, str]:
    match condition:
        case MovesApart(rising, falling):
            return rising, falling
        case GrowsFaster(fast, slow):
            return fast, slow
        case Differs(first, second):
            return first, second


def _gap(condition: MovesApart | GrowsFaster | Differs, first: Metric, second: Metric) -> Decimal:
    """Taille de l'écart, zéro si la condition n'est pas remplie."""
    left, right = first.value or Decimal(0), second.value or Decimal(0)
    match condition:
        case MovesApart(least_rise=least_rise):
            return -right if left >= least_rise and right < 0 else Decimal(0)
        case GrowsFaster(least_weight=least_weight):
            # Le premier montant d'une croissance est celui de la période récente.
            heavy = first.inputs[0].value >= second.inputs[0].value * least_weight
            return left - right if left > 0 and heavy else Decimal(0)
        case Differs():
            return abs(left - right)


def _check_streak(
    rule: AnomalyRule,
    condition: KeepsBelow,
    statements: Sequence[Statement],
    business: BusinessType,
) -> AnomalyCheck:
    """Compte les périodes qui se suivent sous le niveau, en partant de la plus récente."""
    latest = statements[0]
    evidence: list[Metric] = []
    stopped_by: Metric | None = None
    for index, statement in enumerate(statements):
        if index and not follows(statement.end, statements[index - 1].start):
            break
        metric = calculate_metric(_DEFINITIONS[condition.metric], statement, statements, business)
        if metric.value is None or metric.value >= condition.level:
            stopped_by = metric
            break
        evidence.append(metric)
    count = Decimal(len(evidence))
    severity = _severity(rule, count)
    if severity is not None:
        first = evidence[-1].end
        found, period = tuple(evidence), (latest.start, latest.end)
        return AnomalyCheck(rule, Outcome.FOUND, *period, first, count, severity, found)
    if stopped_by is None:
        # Sous le niveau partout, mais sur trop peu de périodes connues pour conclure.
        return AnomalyCheck(
            rule,
            Outcome.NOT_CHECKED,
            latest.start,
            latest.end,
            evidence=tuple(evidence),
            reason=Reason.NO_EARLIER_PERIOD,
        )
    if stopped_by.value is None:
        return _not_checked(rule, latest, stopped_by)
    return AnomalyCheck(rule, Outcome.CLEAR, latest.start, latest.end, evidence=tuple(evidence))


def _severity(rule: AnomalyRule, gap: Decimal) -> Severity | None:
    reached = [level for level, least in zip(Severity, rule.levels, strict=True) if gap >= least]
    return reached[-1] if reached else None


def _not_checked(rule: AnomalyRule, latest: Statement, metric: Metric) -> AnomalyCheck:
    return AnomalyCheck(
        rule,
        Outcome.NOT_CHECKED,
        latest.start,
        latest.end,
        reason=metric.reason,
        missing=metric.missing,
    )
