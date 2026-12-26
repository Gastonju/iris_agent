"""Une anomalie : deux indicateurs qui ne racontent pas la même histoire, ou un seul qui dure."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from modules.portfolio.entities.metric import FULL_YEARS, Confidence, Metric
from modules.portfolio.entities.statement import Quantity, Reason, StatementKind


@dataclass(frozen=True)
class MovesApart:
    """Un indicateur monte pendant que l'autre baisse. L'écart est la taille de la baisse."""

    rising: str
    falling: str
    least_rise: Decimal


@dataclass(frozen=True)
class GrowsFaster:
    """Une croissance positive dépasse l'autre. L'écart est leur différence.

    `least_weight` écarte ce qui ne pèse rien : des stocks qui doublent mais ne représentent qu'un
    millième des ventes ne disent rien.
    """

    fast: str
    slow: str
    least_weight: Decimal


@dataclass(frozen=True)
class Differs:
    """Deux croissances qui devraient aller ensemble. L'écart est leur différence, sans signe."""

    first: str
    second: str


@dataclass(frozen=True)
class KeepsBelow:
    """Un indicateur reste sous un niveau. L'écart est le nombre de périodes qui se suivent."""

    metric: str
    level: Decimal


Condition = MovesApart | GrowsFaster | Differs | KeepsBelow


class Severity(StrEnum):
    """Taille de l'écart. Elle ne dit pas si c'est grave pour la société."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True)
class AnomalyRule:
    """Ce qui mérite d'être signalé, une fois pour toutes.

    Attributes:
        id: Identifiant stable.
        name: Constat, en une phrase.
        metric: Identifiant de l'indicateur principal.
        condition: Comparaison à faire.
        levels: Écarts à partir desquels la gravité est faible, moyenne puis forte.
        rule: La même règle, en français.
        explanation: Ce que cela peut indiquer. Jamais une cause affirmée.
        limits: Raisons banales qui donnent le même constat.
        kinds: Durées sur lesquelles la règle s'applique.
    """

    id: str
    name: str
    metric: str
    condition: Condition
    levels: tuple[Decimal, Decimal, Decimal]
    rule: str
    explanation: str
    limits: str
    kinds: frozenset[StatementKind] = FULL_YEARS


class Outcome(StrEnum):
    """Résultat d'une vérification. Ne pas pouvoir vérifier n'est pas ne rien trouver."""

    FOUND = "found"
    CLEAR = "clear"
    NOT_CHECKED = "not_checked"


@dataclass(frozen=True)
class AnomalyCheck:
    """Une règle appliquée à une société et une période.

    Attributes:
        rule: Règle appliquée.
        outcome: Constat fait, rien à signaler, ou vérification impossible.
        start: Premier jour de la période.
        end: Dernier jour.
        compared_to: Dernier jour de la période de comparaison, ou de la première de la série.
        gap: Taille de l'écart, `None` sans constat.
        severity: Gravité, `None` sans constat.
        evidence: Indicateurs comparés, chacun avec sa propre preuve.
        reason: Pourquoi la vérification est impossible.
        missing: Chiffres en cause.
    """

    rule: AnomalyRule
    outcome: Outcome
    start: date
    end: date
    compared_to: date | None = None
    gap: Decimal | None = None
    severity: Severity | None = None
    evidence: tuple[Metric, ...] = ()
    reason: Reason | None = None
    missing: tuple[Quantity, ...] = ()

    @property
    def confidence(self) -> Confidence | None:
        """Celle du moins solide des indicateurs comparés."""
        found = {metric.confidence for metric in self.evidence}
        weakest_first = (Confidence.LOW, Confidence.MEDIUM, Confidence.HIGH)
        return next((level for level in weakest_first if level in found), None)
