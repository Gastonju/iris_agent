"""Des chiffres publiés au fil des mois aux comptes trimestre par trimestre.

Une société publie rarement son dernier trimestre seul : il se calcule, l'année moins les
neuf premiers mois. Ce calcul est faux dès que les deux chiffres ne parlent pas du même
périmètre (activité vendue, comptes corrigés). Dans le doute, le trimestre est laissé vide.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta

from modules.portfolio.entities.accounting_standard import AccountingStandard, is_contradicted
from modules.portfolio.entities.company_accounts import CompanyAccounts, Figure, FiscalPeriod
from modules.portfolio.use_cases.build_accounts import TaggedAmount

# Des sociétés comptent en semaines : leurs trimestres en font de douze à dix-sept.
_SHORTEST_QUARTER_DAYS = 75
_LONGEST_QUARTER_DAYS = 120
_LONGEST_YEAR_DAYS = 380
# Trois ans et un trimestre : de quoi comparer deux années de croissance.
_QUARTERS = 13
_SAME_QUARTER_DAYS = 45
_SAME_START_DAYS = 7
# Écart au-delà duquel deux chiffres ne parlent plus de la même chose.
_ROUNDING = 0.005
# Au-delà, un des deux est une erreur ; en dessous, les comptes ont pu être corrigés entre-temps.
_CONTRADICTION = 0.5
# Un dernier trimestre dix fois plus gros que les autres trahit une faute de frappe.
_UNLIKELY_RATIO = 10
# Une moyenne ne s'obtient pas par soustraction.
_AVERAGES = {Figure.DILUTED_SHARES}
_NEVER_NEGATIVE = {Figure.REVENUE}
_SHARES = "shares"


@dataclass(frozen=True, slots=True)
class DatedAmount:
    """Un chiffre et le jour où il a été publié : un rapport suivant peut le corriger."""

    amount: TaggedAmount
    published: date


_Period = tuple[date, date]
_Versions = dict[date, float]  # Valeur du même chiffre, par jour de publication.
_Flows = Mapping[_Period, _Versions]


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
    flows: dict[tuple[str, str], dict[_Period, _Versions]] = defaultdict(lambda: defaultdict(dict))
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
        if key[0] in standard.profit_tags and (quarters := _quarters(periods, None))
    }
    if not profits:
        return None
    # Le bénéfice le plus à jour, puis le plus suivi, donne la devise et les dates. À égalité,
    # l'ordre des étiquettes tranche : le même fichier donne toujours le même résultat.
    ranked = sorted(profits, key=lambda key: (standard.profit_tags.index(key[0]), key[1]))
    tag, currency = max(ranked, key=lambda key: (max(profits[key])[1], len(profits[key])))
    periods = _latest_quarters(profits[tag, currency])
    series: dict[Figure, dict[_Period, float]] = {}
    for figure, tags in standard.flows.items():
        unit = _SHARES if figure is Figure.DILUTED_SHARES else currency
        known = [_quarters(flows[name, unit], figure) for name in tags if (name, unit) in flows]
        if chosen := _most_current([_at(periods, quarters) for quarters in known], periods, figure):
            series[figure] = chosen
    for figure, tags in standard.balances.items():
        closings = [balances[name, currency] for name in tags if (name, currency) in balances]
        at_end = [
            {period: _latest(days[period[1]]) for period in periods if period[1] in days}
            for days in closings
        ]
        if chosen := _most_current(at_end, periods, figure):
            series[figure] = chosen
    return CompanyAccounts(
        currency,
        tuple(
            FiscalPeriod(
                *period,
                {figure: found[period] for figure, found in series.items() if period in found},
            )
            for period in periods
        ),
    )


def _latest_quarters(quarters: Iterable[_Period]) -> list[_Period]:
    """Derniers trimestres, sans garder deux fois celui dont la date a bougé de quelques jours."""
    kept: list[_Period] = []
    for period in sorted(quarters, key=lambda period: period[1], reverse=True):
        if not kept or (kept[-1][1] - period[1]).days > _SAME_QUARTER_DAYS:
            kept.append(period)
    return kept[:_QUARTERS]


def _at(periods: list[_Period], quarters: Mapping[_Period, float]) -> dict[_Period, float]:
    """Chiffres placés sur les trimestres de la société, reconnus à leur date de fin."""
    by_end = {end: (start, value) for (start, end), value in quarters.items()}
    return {
        (start, end): by_end[end][1]
        for start, end in periods
        if end in by_end and abs((by_end[end][0] - start).days) <= _SAME_START_DAYS
    }


def _most_current(
    candidates: list[dict[_Period, float]], periods: list[_Period], figure: Figure
) -> dict[_Period, float]:
    """Une seule étiquette pour toute la société : celle du trimestre le plus récent.

    Mélanger deux étiquettes comparerait des choux et des carottes d'un trimestre à l'autre.
    """
    for period in periods:
        for candidate in candidates:
            if period in candidate:
                return {
                    when: value
                    for when, value in candidate.items()
                    if not is_contradicted(
                        figure, value, (other[when] for other in candidates if when in other)
                    )
                }
    return {}


def _quarters(flows: _Flows, figure: Figure | None) -> dict[_Period, float]:
    """Chaque trimestre : tel que publié s'il l'est, calculé par soustraction sinon.

    Des sociétés étiquettent par erreur l'année entière comme un trimestre : un chiffre publié
    que la soustraction contredit franchement est laissé de côté, et le calcul aussi.
    """
    published = {
        period: _latest(versions)
        for period, versions in flows.items()
        if _SHORTEST_QUARTER_DAYS <= _days(period) <= _LONGEST_QUARTER_DAYS
    }
    if figure in _AVERAGES:
        return published
    computed = {
        (part[1] + timedelta(1), whole[1]): value
        for whole in flows
        if _LONGEST_QUARTER_DAYS < _days(whole) <= _LONGEST_YEAR_DAYS
        for part in flows
        if part[0] == whole[0]
        and _SHORTEST_QUARTER_DAYS < (whole[1] - part[1]).days <= _LONGEST_QUARTER_DAYS
        and (value := _difference(flows, whole, part, published)) is not None
        and not (figure in _NEVER_NEGATIVE and value < 0)
    }
    by_end = {end: value for (_, end), value in computed.items()}
    quarters = {
        period: value
        for period, value in published.items()
        if period[1] not in by_end or not _contradict(value, by_end[period[1]])
    }
    ends = {end for _, end in published}
    return quarters | {period: value for period, value in computed.items() if period[1] not in ends}


def _contradict(published: float, computed: float) -> bool:
    return abs(published - computed) > _CONTRADICTION * max(abs(published), abs(computed))


def _difference(
    flows: _Flows, whole: _Period, part: _Period, published: Mapping[_Period, float]
) -> float | None:
    """Ce qui sépare deux cumuls partis du même jour, ou `None` s'ils ne se comparent pas."""
    day = max(flows[whole])
    before = _known_on(day, flows[part])
    if before is None or _changed_scope(flows, whole, part, day):
        return None
    pieces = [
        value for (start, end), value in published.items() if start >= part[0] and end <= part[1]
    ]
    count = round(_days(part) / (_days(whole) - _days(part)))
    if len(pieces) == count and abs(sum(pieces) - before) > _ROUNDING * abs(before):
        return None
    value = flows[whole][day] - before
    usual = max((abs(piece) for piece in pieces), default=abs(before) / max(count, 1))
    return None if abs(value) > _UNLIKELY_RATIO * usual else value


def _changed_scope(flows: _Flows, whole: _Period, part: _Period, day: date) -> bool:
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


def _known_on(day: date, versions: _Versions) -> float | None:
    """Dernière valeur publiée ce jour-là ou avant."""
    known = [published for published in versions if published <= day]
    return versions[max(known)] if known else None


def _latest(versions: _Versions) -> float:
    return versions[max(versions)]


def _days(period: _Period) -> int:
    return (period[1] - period[0]).days
