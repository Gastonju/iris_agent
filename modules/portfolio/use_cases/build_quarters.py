"""Des chiffres publiés au fil des mois aux comptes trimestre par trimestre.

Une société publie rarement son dernier trimestre seul : il se calcule, l'année moins les
neuf premiers mois. Ce calcul est faux dès que les deux chiffres ne parlent pas du même
périmètre (activité vendue, comptes corrigés). Dans le doute, le trimestre est laissé vide.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TypeVar

from modules.portfolio.entities.accounting_standard import AccountingStandard
from modules.portfolio.entities.company_accounts import (
    AVERAGES,
    COUNTED_IN_SHARES,
    SHARES,
    CompanyAccounts,
    Figure,
    FiscalPeriod,
    Origin,
    Period,
    Rejection,
)
from modules.portfolio.use_cases.build_accounts import (
    TaggedAmount,
    has_impossible_sign,
    without_partial_revenue,
)

# Des sociétés comptent en semaines : leurs trimestres en font de douze à dix-sept.
SHORTEST_QUARTER_DAYS = 75
LONGEST_QUARTER_DAYS = 120
_LONGEST_YEAR_DAYS = 380
# Trois ans et un trimestre : de quoi comparer deux années de croissance.
_QUARTERS = 13
_SAME_START_DAYS = 7
# Écart au-delà duquel deux chiffres ne parlent plus de la même chose.
_ROUNDING = 0.005
# Au-delà, un des deux est une erreur ; en dessous, les comptes ont pu être corrigés entre-temps.
_CONTRADICTION = 0.5
# Un dernier trimestre dix fois plus gros que les autres trahit une faute de frappe.
_UNLIKELY_RATIO = 10


@dataclass(frozen=True, slots=True)
class DatedAmount:
    """Un chiffre et le jour où il a été publié : un rapport suivant peut le corriger."""

    amount: TaggedAmount
    published: date


_Versions = dict[date, float]  # Valeur du même chiffre, par jour de publication.
_Flows = Mapping[Period, _Versions]
_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class _Value:
    """Chiffre d'un trimestre, avec sa provenance."""

    amount: float
    origin: Origin


@dataclass
class _Series:
    """Un même chiffre au fil des trimestres, sous une seule étiquette."""

    values: dict[Period, _Value] = field(default_factory=dict)
    rejected: dict[Period, Rejection] = field(default_factory=dict)


def build_quarters(
    amounts: Iterable[DatedAmount], standard: AccountingStandard
) -> CompanyAccounts | None:
    """Range les chiffres d'une société par trimestre, dans leur dernière version publiée.

    Args:
        amounts: Chiffres de tous ses rapports, dans n'importe quel ordre.
        standard: Étiquettes à lire.

    Returns:
        Les trimestres, du plus récent au plus ancien, ou `None` si aucun n'est reconnaissable.
    """
    flows: dict[tuple[str, str], dict[Period, _Versions]] = defaultdict(lambda: defaultdict(dict))
    balances: dict[tuple[str, str], dict[date, _Versions]] = defaultdict(lambda: defaultdict(dict))
    amounts = list(amounts)
    misleading = standard.misleading({item.amount.tag for item in amounts})
    for item in amounts:
        found = item.amount
        if found.tag in misleading:
            continue
        key = found.tag, found.currency
        if found.start is None:
            balances[key][found.end][item.published] = found.amount
        else:
            flows[key][found.start, found.end][item.published] = found.amount
    profits = {
        key: quarters
        for key, periods in flows.items()
        if key[0] in standard.profit_tags and (quarters := _quarters(periods, None, key[0]).values)
    }
    if not profits:
        return None
    # Le bénéfice le plus à jour, puis le plus suivi, donne la devise et les dates. À égalité,
    # l'ordre des étiquettes tranche : le même fichier donne toujours le même résultat.
    ranked = sorted(profits, key=lambda key: (standard.profit_tags.index(key[0]), key[1]))
    tag, currency = max(ranked, key=lambda key: (max(profits[key])[1], len(profits[key])))
    periods = _latest_quarters(profits[tag, currency])
    series: dict[Figure, _Series] = {}
    for figure, tags in standard.flows.items():
        unit = _unit(figure, currency)
        known = [
            _quarters(flows[name, unit], figure, name) for name in tags if (name, unit) in flows
        ]
        aligned = [_Series(_at(periods, s.values), _at(periods, s.rejected)) for s in known]
        series[figure] = _most_current(aligned, periods, figure, standard)
    for figure, tags in standard.balances.items():
        unit = _unit(figure, currency)
        closings = [
            _closings(balances[name, unit], periods, figure, name)
            for name in tags
            if (name, unit) in balances
        ]
        series[figure] = _most_current(closings, periods, figure, standard)
    rows = (_fiscal_period(period, series) for period in periods)
    filled = tuple(row for row in rows if row.figures)
    return CompanyAccounts(currency, filled, standard.name) if filled else None


def _unit(figure: Figure, currency: str) -> str:
    return SHARES if figure in COUNTED_IN_SHARES else currency


def _closings(
    versions: Mapping[date, _Versions], periods: list[Period], figure: Figure, tag: str
) -> _Series:
    """Situation à la fin de chaque trimestre."""
    found = {
        period: _published(versions[period[1]], tag) for period in periods if period[1] in versions
    }
    return _without_impossible_signs(found, figure)


def _without_impossible_signs(found: Mapping[Period, _Value], figure: Figure) -> _Series:
    wrong = {p: v for p, v in found.items() if has_impossible_sign(figure, v.amount)}
    return _Series(
        {period: value for period, value in found.items() if period not in wrong},
        dict.fromkeys(wrong, Rejection.UNEXPECTED_SIGN),
    )


def _fiscal_period(period: Period, series: Mapping[Figure, _Series]) -> FiscalPeriod:
    values = {figure: s.values[period] for figure, s in series.items() if period in s.values}
    return without_partial_revenue(
        FiscalPeriod(
            *period,
            {figure: value.amount for figure, value in values.items()},
            {figure: value.origin for figure, value in values.items()},
            {figure: s.rejected[period] for figure, s in series.items() if period in s.rejected},
        )
    )


def _latest_quarters(quarters: Iterable[Period]) -> list[Period]:
    """Derniers trimestres, sans jamais compter deux fois les mêmes jours.

    Un rapport cite parfois une période de quatre mois, ou les trimestres d'une société rachetée,
    décalés d'un mois : ce qui empiète sur un trimestre plus récent est laissé de côté.
    """
    kept: list[Period] = []
    for period in sorted(quarters, key=lambda period: period[1], reverse=True):
        if not kept or (period[1] - kept[-1][0]).days <= _SAME_START_DAYS:
            kept.append(period)
    return kept[:_QUARTERS]


def _at(periods: list[Period], quarters: Mapping[Period, _T]) -> dict[Period, _T]:
    """Chiffres placés sur les trimestres de la société, reconnus à leur date de fin."""
    by_end = {end: (start, value) for (start, end), value in quarters.items()}
    return {
        (start, end): by_end[end][1]
        for start, end in periods
        if end in by_end and abs((by_end[end][0] - start).days) <= _SAME_START_DAYS
    }


def _most_current(
    candidates: list[_Series], periods: list[Period], figure: Figure, standard: AccountingStandard
) -> _Series:
    """Une seule étiquette pour toute la société : celle du trimestre le plus récent.

    Mélanger deux étiquettes comparerait des choux et des carottes d'un trimestre à l'autre.
    """
    chosen = next((c for period in periods for c in candidates if period in c.values), None)
    if chosen is None:
        # Aucun chiffre sûr, sous aucune étiquette : reste à dire pourquoi.
        return _Series(rejected=candidates[0].rejected if candidates else {})
    below = {
        period: Rejection.BELOW_PART
        for period, value in chosen.values.items()
        if standard.is_contradicted(
            figure,
            value.amount,
            (other.values[period].amount for other in candidates if period in other.values),
        )
    }
    kept = {period: value for period, value in chosen.values.items() if period not in below}
    return _Series(kept, chosen.rejected | below)


def _quarters(flows: _Flows, figure: Figure | None, tag: str) -> _Series:
    """Chaque trimestre : tel que publié s'il l'est, calculé par soustraction sinon.

    Des sociétés étiquettent par erreur l'année entière comme un trimestre : un chiffre publié
    que la soustraction contredit franchement est laissé de côté, et le calcul aussi.
    """
    published = {
        period: _published(versions, tag)
        for period, versions in flows.items()
        if SHORTEST_QUARTER_DAYS <= _days(period) <= LONGEST_QUARTER_DAYS
    }
    if figure in AVERAGES:
        return _Series(published)
    computed: dict[Period, _Value] = {}
    rejected: dict[Period, Rejection] = {}
    for whole in flows:
        if not LONGEST_QUARTER_DAYS < _days(whole) <= _LONGEST_YEAR_DAYS:
            continue
        for part in flows:
            rest = (whole[1] - part[1]).days
            if part[0] != whole[0] or not SHORTEST_QUARTER_DAYS < rest <= LONGEST_QUARTER_DAYS:
                continue
            quarter = part[1] + timedelta(1), whole[1]
            found = _difference(flows, whole, part, published, tag)
            if isinstance(found, _Value) and figure is Figure.REVENUE and found.amount < 0:
                found = Rejection.NEGATIVE_SALES
            if isinstance(found, _Value):
                computed[quarter] = found
            elif found is not None:
                rejected[quarter] = found
    by_end = {end: value.amount for (_, end), value in computed.items()}
    values: dict[Period, _Value] = {}
    for period, value in published.items():
        if period[1] in by_end and _contradict(value.amount, by_end[period[1]]):
            rejected[period] = Rejection.YEAR_MISMATCH
        else:
            values[period] = value
    ends = {end for _, end in published}
    values |= {period: value for period, value in computed.items() if period[1] not in ends}
    known_ends = {end for _, end in values}
    rejected = {period: why for period, why in rejected.items() if period[1] not in known_ends}
    if figure is None:
        return _Series(values, rejected)
    signed = _without_impossible_signs(values, figure)
    return _Series(signed.values, rejected | signed.rejected)


def _contradict(published: float, computed: float) -> bool:
    return abs(published - computed) > _CONTRADICTION * max(abs(published), abs(computed))


def _difference(
    flows: _Flows, whole: Period, part: Period, published: Mapping[Period, _Value], tag: str
) -> _Value | Rejection | None:
    """Ce qui sépare deux cumuls partis du même jour.

    Returns:
        Le trimestre calculé, la raison de ne pas le croire, ou `None` si le premier cumul
        n'était pas encore publié.
    """
    day = max(flows[whole])
    before = _known_on(day, flows[part])
    if before is None:
        return None
    if _changed_scope(flows, whole, part, day):
        return Rejection.SCOPE_CHANGED
    pieces = [
        value.amount
        for (start, end), value in published.items()
        if start >= part[0] and end <= part[1]
    ]
    count = round(_days(part) / (_days(whole) - _days(part)))
    complete = len(pieces) == count
    if complete and abs(sum(pieces) - before) > _ROUNDING * abs(before):
        return Rejection.PARTS_MISMATCH
    amount = flows[whole][day] - before
    usual = max((abs(piece) for piece in pieces), default=abs(before) / max(count, 1))
    if abs(amount) > _UNLIKELY_RATIO * usual:
        return Rejection.UNLIKELY_SIZE
    restated = _restated(flows[whole]) or _restated(flows[part])
    return _Value(amount, Origin(tag, whole, part, verified=complete, restated=restated))


def _changed_scope(flows: _Flows, whole: Period, part: Period, day: date) -> bool:
    """Vrai si le rapport a redonné l'année d'avant autrement, sans que le cumul ait suivi.

    C'est la trace d'une activité vendue ou d'une correction entre les deux rapports.
    """
    changes = []
    for start, end in (whole, part):
        versions = next(
            (
                versions
                for (first, last), versions in flows.items()
                if abs((start - first).days - 365) <= _SAME_START_DAYS
                and abs((end - last).days - 365) <= _SAME_START_DAYS
            ),
            {},
        )
        latest = _known_on(day, versions)
        first = versions[min(versions)] if versions else None
        changes.append(latest / first - 1 if latest is not None and first else 0.0)
    return abs(changes[0] - changes[1]) > _ROUNDING


def _published(versions: _Versions, tag: str) -> _Value:
    """Dernière version publiée d'un chiffre."""
    return _Value(_latest(versions), Origin(tag, restated=_restated(versions)))


def _restated(versions: _Versions) -> bool:
    """Vrai si la dernière version s'écarte de la première au-delà d'un arrondi."""
    first = versions[min(versions)]
    return abs(_latest(versions) - first) > _ROUNDING * abs(first)


def _known_on(day: date, versions: _Versions) -> float | None:
    """Dernière valeur publiée ce jour-là ou avant."""
    known = [published for published in versions if published <= day]
    return versions[max(known)] if known else None


def _latest(versions: _Versions) -> float:
    return versions[max(versions)]


def _days(period: Period) -> int:
    return (period[1] - period[0]).days
