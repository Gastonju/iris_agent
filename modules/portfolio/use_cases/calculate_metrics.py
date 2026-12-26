"""Calcul d'un indicateur, d'après sa définition dans le catalogue.

Une seule façon de diviser et une seule façon de comparer deux périodes, pour tous les indicateurs :
une règle corrigée ici l'est partout.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.metric import (
    STATUS_OF_REASON,
    Acceleration,
    Growth,
    Level,
    Metric,
    MetricDefinition,
    QuarterlyGrowth,
    Ratio,
    RatioChange,
    Status,
    Unit,
)
from modules.portfolio.entities.statement import (
    APPROXIMATE,
    Amount,
    Caveat,
    Gap,
    Quantity,
    Reason,
    Statement,
    StatementKind,
)
from modules.portfolio.use_cases.derive_amounts import (
    AVERAGE,
    contents,
    find_amount,
    first_gap,
    tags_of,
)
from modules.portfolio.use_cases.fiscal_years import follows
from modules.portfolio.use_cases.prepare_statements import is_full_year

_DAYS_IN_A_YEAR = 365.25
# Une société qui compte en semaines ne ferme pas toujours le même jour.
_SAME_DAY_MARGIN = 10
# Au-delà d'une semaine d'écart, deux périodes ne se comparent plus.
_LONGEST_DIFFERENCE_DAYS = 8
_EXTRA_WEEK_DAYS = 5
# Multiplié par plus de onze : le point de départ était presque nul.
_HUGE_GROWTH = 10


@dataclass(frozen=True)
class _Result:
    """Réponse d'un calcul, avant d'y joindre la définition et la période."""

    value: Decimal | None = None
    formula: str = ""
    inputs: tuple[Amount, ...] = ()
    reason: Reason | None = None
    missing: tuple[Quantity, ...] = ()
    caveats: frozenset[Caveat] = frozenset()


def calculate_metric(
    definition: MetricDefinition,
    statement: Statement,
    others: Sequence[Statement] = (),
    business: BusinessType = BusinessType.UNKNOWN,
) -> Metric:
    """Calcule un indicateur pour une période.

    Args:
        definition: Ce qu'il faut mesurer.
        statement: Période mesurée.
        others: Relevés de même durée de la société, pour les comparaisons dans le temps.
        business: Son métier. Inconnu, il n'écarte aucun indicateur général.

    Returns:
        L'indicateur, avec sa valeur et sa preuve, ou avec la raison de son absence.
    """
    if business in definition.businesses:
        result = _calculate(definition, statement, others)
    else:
        result = _Result(reason=Reason.OTHER_BUSINESS)
    caveats = result.caveats.union(*(amount.caveats for amount in result.inputs))
    if result.reason is not None:
        status = STATUS_OF_REASON[result.reason]
    else:
        status = Status.ESTIMATED if caveats & APPROXIMATE else Status.CALCULATED
    return Metric(
        definition,
        status,
        statement.start,
        statement.end,
        result.value,
        statement.currency if definition.unit is Unit.MONEY else "",
        result.formula,
        result.inputs,
        result.reason,
        result.missing,
        caveats,
    )


def _calculate(
    definition: MetricDefinition, statement: Statement, others: Sequence[Statement]
) -> _Result:
    if StatementKind.QUARTER not in definition.kinds and not is_full_year(statement):
        return _Result(reason=Reason.IRREGULAR_YEAR)
    match definition.rule:
        case Ratio() as rule:
            return _ratio(rule, statement)
        case Level(quantity):
            found = find_amount(statement, quantity)
            if isinstance(found, Gap):
                return _nothing(found)
            return _Result(found.value, "{0}", (found,))
        case Growth(quantity, years):
            return _growth(quantity, years, statement, others)
        case QuarterlyGrowth(quantity):
            before = _just_before(statement, others)
            return _change(quantity, statement, before) if before else _too_short()
        case Acceleration(quantity):
            return _acceleration(quantity, statement, others)
        case RatioChange(ratio):
            return _ratio_change(ratio, statement, others)


def _nothing(gap: Gap) -> _Result:
    return _Result(reason=gap.reason, missing=gap.missing)


def _too_short() -> _Result:
    return _Result(reason=Reason.NO_EARLIER_PERIOD)


def _ratio(rule: Ratio, statement: Statement) -> _Result:
    top = find_amount(statement, rule.numerator)
    bottom = find_amount(statement, rule.denominator)
    if isinstance(top, Gap) or isinstance(bottom, Gap):
        return _nothing(first_gap([top, bottom]) or Gap(Reason.MISSING_FIGURE))
    if top.unit != bottom.unit:
        return _Result(reason=Reason.MIXED_UNITS, missing=(top.quantity, bottom.quantity))
    # Une moyenne entre un bilan négatif et un positif, presque nulle, donnerait n'importe quoi.
    ends = bottom.parts if bottom.formula == AVERAGE else (bottom,)
    if (lowest := min(end.value for end in ends)) <= 0:
        # Diviser par une perte donnerait un nombre, mais il se lirait à l'envers.
        why = Reason.NEGATIVE_DENOMINATOR if lowest else Reason.ZERO_DENOMINATOR
        return _Result(inputs=(top, bottom), reason=why, missing=(bottom.quantity,))
    if rule.positive and top.value <= 0:
        why = Reason.NEGATIVE_NUMERATOR
        return _Result(inputs=(top, bottom), reason=why, missing=(top.quantity,))
    return _Result(top.value / bottom.value, "{0} / {1}", (top, bottom))


def _growth(
    quantity: Quantity, years: int, statement: Statement, others: Sequence[Statement]
) -> _Result:
    before = _years_before(statement, others, years)
    if before is None:
        # Le chiffre d'aujourd'hui manque peut-être aussi : c'est alors la première raison.
        found = find_amount(statement, quantity)
        return _nothing(found) if isinstance(found, Gap) else _too_short()
    return _change(quantity, statement, before, years)


def _change(quantity: Quantity, statement: Statement, before: Statement, years: int = 1) -> _Result:
    """Variation entre deux périodes de même durée, ramenée à un an s'il y en a plusieurs."""
    now, base = find_amount(statement, quantity), find_amount(before, quantity)
    if isinstance(now, Gap):
        return _nothing(now)
    if isinstance(base, Gap):
        return _nothing(base)
    inputs = (now, base)
    difference = abs(statement.days - before.days)
    if now.start is not None and difference > _LONGEST_DIFFERENCE_DAYS:
        return _Result(inputs=inputs, reason=Reason.DIFFERENT_LENGTHS)
    if contents(now) != contents(base):
        return _Result(inputs=inputs, reason=Reason.DIFFERENT_CONTENTS)
    if reason := _unreadable_change(now.value, base.value):
        return _Result(inputs=inputs, reason=reason)
    factor = now.value / base.value
    formula = "{0} / {1} - 1"
    if years > 1:
        factor **= Decimal(1) / years
        formula = f"({{0}} / {{1}}) ** (1 / {years}) - 1"
    signs = {
        Caveat.EXTRA_WEEK: now.start is not None and difference >= _EXTRA_WEEK_DAYS,
        Caveat.OTHER_TAG: tags_of(now) != tags_of(base),
        Caveat.TINY_BASE: factor - 1 > _HUGE_GROWTH,
    }
    caveats = frozenset(caveat for caveat, present in signs.items() if present)
    return _Result(factor - 1, formula, inputs, caveats=caveats)


def _unreadable_change(now: Decimal, base: Decimal) -> Reason | None:
    """Raison de ne pas donner de pourcentage, ou `None`.

    Partir d'une perte, ou y arriver, donne des pourcentages qui se lisent à l'envers : une perte
    divisée par deux ferait « −50 % », comme un bénéfice qui s'effondre.
    """
    if base == 0:
        return Reason.ZERO_BASE
    if base < 0:
        return Reason.LOSS_TO_PROFIT if now > 0 else Reason.STILL_LOSS
    return Reason.PROFIT_TO_LOSS if now < 0 else None


def _acceleration(quantity: Quantity, statement: Statement, others: Sequence[Statement]) -> _Result:
    latest = _growth(quantity, 1, statement, others)
    if latest.value is None:
        return latest
    if statement.kind in (StatementKind.QUARTER, StatementKind.HALF_YEAR):
        before = _just_before(statement, others)
    else:
        before = _years_before(statement, others, 1)
    if before is None:
        return _too_short()
    previous = _growth(quantity, 1, before, others)
    if previous.value is None:
        return previous
    return _Result(
        latest.value - previous.value,
        "({0} / {1} - 1) - ({2} / {3} - 1)",
        latest.inputs + previous.inputs,
        caveats=latest.caveats | previous.caveats,
    )


def _ratio_change(ratio: Ratio, statement: Statement, others: Sequence[Statement]) -> _Result:
    latest = _ratio(ratio, statement)
    if latest.value is None:
        return latest
    before = _years_before(statement, others, 1)
    if before is None:
        return _too_short()
    previous = _ratio(ratio, before)
    if previous.value is None:
        return previous
    inputs = latest.inputs + previous.inputs
    if not same_contents(latest.inputs, previous.inputs):
        return _Result(inputs=inputs, reason=Reason.DIFFERENT_CONTENTS)
    other_tag = any(
        tags_of(now) != tags_of(base)
        for now, base in zip(latest.inputs, previous.inputs, strict=True)
    )
    return _Result(
        latest.value - previous.value,
        "{0} / {1} - {2} / {3}",
        inputs,
        caveats=frozenset({Caveat.OTHER_TAG} if other_tag else ()),
    )


def yearly_growth(
    quantity: Quantity, statement: Statement, others: Sequence[Statement]
) -> Decimal | None:
    """Variation d'un montant sur un an, `None` si elle n'est pas calculable.

    Args:
        quantity: Montant suivi, même s'il n'a pas d'indicateur à son nom.
        statement: Relevé récent.
        others: Relevés de même durée de la société.
    """
    return _growth(quantity, 1, statement, others).value


def same_contents(first: Sequence[Amount], second: Sequence[Amount]) -> bool:
    """Vrai si deux calculs sont faits des mêmes chiffres, à des dates différentes.

    Une dette publiée avec une ligne de plus que l'année d'avant semblerait avoir bondi.

    Args:
        first: Montants d'un indicateur.
        second: Montants du même indicateur, pour une autre période.
    """
    return list(map(contents, first)) == list(map(contents, second))


def year_before(statement: Statement, others: Sequence[Statement]) -> Statement | None:
    """Relevé auquel une croissance sur un an compare celui-ci.

    Args:
        statement: Relevé récent.
        others: Relevés de même durée de la société.
    """
    return _years_before(statement, others, 1)


def _years_before(
    statement: Statement, others: Sequence[Statement], years: int
) -> Statement | None:
    """Relevé qui se termine le même jour de l'année, tant d'années plus tôt."""
    distance = years * _DAYS_IN_A_YEAR
    return next(
        (
            other
            for other in others
            if abs((statement.end - other.end).days - distance) <= _SAME_DAY_MARGIN
        ),
        None,
    )


def _just_before(statement: Statement, others: Sequence[Statement]) -> Statement | None:
    return next((other for other in others if follows(other.end, statement.start)), None)
