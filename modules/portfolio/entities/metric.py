"""Un indicateur : sa définition, son statut, et sa valeur ou la raison de son absence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from modules.portfolio.entities.business import EVERY_BUSINESS, BusinessType
from modules.portfolio.entities.statement import Amount, Caveat, Quantity, Reason, StatementKind

# À augmenter dès qu'une formule ou une règle change : deux versions ne se comparent pas.
ENGINE_VERSION = 1

FISCAL_YEARS = frozenset({StatementKind.YEAR})
FULL_YEARS = FISCAL_YEARS | {StatementKind.TRAILING_YEAR}
QUARTERS = frozenset({StatementKind.QUARTER})
EVERY_KIND = FULL_YEARS | QUARTERS


class Category(StrEnum):
    """Famille d'indicateurs, une par partie du profil."""

    PROFITABILITY = "profitability"
    GROWTH = "growth"
    LIQUIDITY = "liquidity"
    SOLVENCY = "solvency"
    CASH_FLOW = "cash_flow"
    VALUATION = "valuation"


class Unit(StrEnum):
    """Façon de lire la valeur."""

    PERCENT = "percent"  # 0,25 se lit 25 %.
    POINTS = "points"  # Écart entre deux pourcentages : 0,02 se lit 2 points.
    TIMES = "times"
    MONEY = "money"


class Status(StrEnum):
    """Ce qu'on peut faire de l'indicateur."""

    CALCULATED = "calculated"
    ESTIMATED = "estimated"
    UNAVAILABLE = "unavailable"
    INVALID = "invalid"
    INSUFFICIENT_HISTORY = "insufficient_history"
    NOT_APPLICABLE = "not_applicable"


STATUS_OF_REASON = {
    Reason.MISSING_FIGURE: Status.UNAVAILABLE,
    Reason.REJECTED_FIGURE: Status.UNAVAILABLE,
    Reason.MIXED_UNITS: Status.UNAVAILABLE,
    Reason.PARTS_ABOVE_TOTAL: Status.UNAVAILABLE,
    Reason.TAX_RATE_UNUSABLE: Status.UNAVAILABLE,
    Reason.ZERO_DENOMINATOR: Status.INVALID,
    Reason.NEGATIVE_DENOMINATOR: Status.INVALID,
    Reason.NEGATIVE_NUMERATOR: Status.INVALID,
    Reason.ZERO_BASE: Status.INVALID,
    Reason.LOSS_TO_PROFIT: Status.INVALID,
    Reason.PROFIT_TO_LOSS: Status.INVALID,
    Reason.STILL_LOSS: Status.INVALID,
    Reason.DIFFERENT_LENGTHS: Status.INVALID,
    Reason.DIFFERENT_CONTENTS: Status.INVALID,
    Reason.IRREGULAR_YEAR: Status.INVALID,
    Reason.NO_EARLIER_PERIOD: Status.INSUFFICIENT_HISTORY,
    Reason.OTHER_BUSINESS: Status.NOT_APPLICABLE,
    Reason.NO_PRICE: Status.UNAVAILABLE,
    Reason.PRICE_BEFORE_ACCOUNTS: Status.UNAVAILABLE,
    Reason.NO_EXCHANGE_RATE: Status.UNAVAILABLE,
    Reason.UNEXPLAINED_PRICE_JUMP: Status.UNAVAILABLE,
    Reason.UNKNOWN_SHARE_RATIO: Status.UNAVAILABLE,
    Reason.UNCONFIRMED_SHARE_COUNT: Status.UNAVAILABLE,
    Reason.UNCONFIRMED_PER_SHARE: Status.UNAVAILABLE,
}


class Confidence(StrEnum):
    """Solidité d'un résultat, déduite de ses réserves et jamais d'une impression."""

    HIGH = "high"  # Chiffres publiés, aucune réserve.
    MEDIUM = "medium"  # Exact, mais une réserve change la façon de le lire.
    LOW = "low"  # Approché.


@dataclass(frozen=True)
class Average:
    """Moyenne entre l'ouverture et la clôture : un bénéfice s'étale sur l'année, pas un bilan."""

    quantity: Quantity


@dataclass(frozen=True)
class Ratio:
    """Un montant divisé par un autre. Le diviseur doit être strictement positif.

    `positive` exige la même chose de l'autre montant : un multiple négatif passerait pour une
    bonne affaire.
    """

    numerator: Quantity | Average
    denominator: Quantity | Average
    positive: bool = False


@dataclass(frozen=True)
class Level:
    """Un montant, tel quel."""

    quantity: Quantity


@dataclass(frozen=True)
class Growth:
    """Variation d'un montant depuis la même période, un ou plusieurs ans plus tôt.

    Au-delà d'un an, c'est un rythme annuel moyen.
    """

    quantity: Quantity
    years: int = 1


@dataclass(frozen=True)
class QuarterlyGrowth:
    """Variation d'un montant depuis le trimestre précédent."""

    quantity: Quantity


@dataclass(frozen=True)
class Acceleration:
    """Écart entre la croissance sur un an d'une période et celle de la période d'avant."""

    quantity: Quantity


@dataclass(frozen=True)
class RatioChange:
    """Écart entre un rapport et le même, un an plus tôt."""

    ratio: Ratio


Rule = Ratio | Level | Growth | QuarterlyGrowth | Acceleration | RatioChange


@dataclass(frozen=True)
class MetricDefinition:
    """Ce qu'est un indicateur, une fois pour toutes.

    Attributes:
        id: Identifiant stable, utilisé par les fichiers et l'écran.
        name: Nom affiché.
        category: Famille.
        unit: Façon de lire la valeur.
        rule: Calcul à faire.
        formula: Le même calcul, en français.
        meaning: Ce que l'indicateur dit.
        limits: Ce qu'il ne dit pas, et les choix discutables.
        kinds: Durées sur lesquelles il a un sens. Comparer un trimestre de ventes à un bilan entier
            n'en a pas.
        businesses: Métiers où il a un sens.
    """

    id: str
    name: str
    category: Category
    unit: Unit
    rule: Rule
    formula: str
    meaning: str
    limits: str
    kinds: frozenset[StatementKind] = FULL_YEARS
    businesses: frozenset[BusinessType] = EVERY_BUSINESS


@dataclass(frozen=True)
class Metric:
    """Un indicateur pour une société et une période.

    Attributes:
        definition: Ce qui est mesuré.
        status: Ce qu'on peut en faire.
        start: Premier jour de la période.
        end: Dernier jour.
        value: Résultat exact, `None` s'il n'y en a pas : jamais zéro à la place.
        currency: Devise d'un montant, vide pour un ratio.
        formula: Opération faite, où `{0}` est le premier des `inputs`.
        inputs: Montants utilisés, avec leur propre preuve. Aussi donnés sans résultat, quand ils
            existent : une perte devenue bénéfice se lit sur les deux montants.
        reason: Pourquoi il n'y a pas de résultat.
        missing: Chiffres en cause.
        caveats: Réserves.
    """

    definition: MetricDefinition
    status: Status
    start: date
    end: date
    value: Decimal | None = None
    currency: str = ""
    formula: str = ""
    inputs: tuple[Amount, ...] = ()
    reason: Reason | None = None
    missing: tuple[Quantity, ...] = ()
    caveats: frozenset[Caveat] = frozenset()

    @property
    def confidence(self) -> Confidence | None:
        """Solidité du résultat, `None` s'il n'y en a pas."""
        if self.value is None:
            return None
        if self.status is Status.ESTIMATED:
            return Confidence.LOW
        return Confidence.MEDIUM if self.caveats else Confidence.HIGH
