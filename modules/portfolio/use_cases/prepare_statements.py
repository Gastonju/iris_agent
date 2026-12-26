"""Des comptes publiés aux relevés sur lesquels le moteur calcule.

Un relevé ne contient que ce qui était connu à la date demandée : sans cette règle, un calcul rejoué
dans le passé profiterait de comptes sortis plus tard.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal

from modules.portfolio.entities.accounting_standard import (
    BALANCES,
    CUSTOMER_SALES,
    DEBT_WITH_LEASES,
    DEPRECIATION_WITH_IMPAIRMENT,
    FINANCE_COSTS,
    NONPRODUCTION_DEPRECIATION,
)
from modules.portfolio.entities.company_accounts import (
    AVERAGES,
    COUNTED_IN_SHARES,
    PER_SHARE,
    SHARES,
    Figure,
    FiledAccounts,
    FiscalPeriod,
)
from modules.portfolio.entities.statement import (
    Amount,
    Caveat,
    Statement,
    StatementHistory,
    StatementKind,
)
from modules.portfolio.use_cases.fiscal_years import follows

# Un exercice ordinaire, de 52 ou 53 semaines, à quelques jours près.
SHORTEST_FULL_YEAR_DAYS = 350
LONGEST_FULL_YEAR_DAYS = 380
_QUARTERS_IN_A_YEAR = 4
# En dessous, des loyers encaissés sont négligeables devant les ventes.
_NOTABLE_SHARE_OF_SALES = 0.05

_CAVEAT_OF_TAG = {
    NONPRODUCTION_DEPRECIATION: Caveat.PARTIAL_DEPRECIATION,
    FINANCE_COSTS: Caveat.WIDER_INTEREST,
    **dict.fromkeys(DEPRECIATION_WITH_IMPAIRMENT, Caveat.IMPAIRMENT_INCLUDED),
    **dict.fromkeys(DEBT_WITH_LEASES, Caveat.LEASES_IN_DEBT),
}


def prepare_history(
    years: FiledAccounts | None, quarters: FiledAccounts | None, today: date
) -> StatementHistory:
    """Range les comptes d'une société en relevés, chacun relié au bilan qui l'ouvre.

    Args:
        years: Comptes annuels.
        quarters: Comptes trimestriels. Leurs fichiers ne gardent que la date du dernier rapport :
            s'il est trop récent, aucun trimestre n'est utilisé.
        today: Jour où l'on se place. Un rapport sorti après n'existe pas encore.
    """
    kept = _statements(quarters, StatementKind.QUARTER, today)
    return StatementHistory(
        _statements(years, StatementKind.YEAR, today), kept, _trailing_years(kept)
    )


def is_full_year(statement: Statement) -> bool:
    """Vrai pour douze mois. Un exercice écourté ne se compare pas à un bilan."""
    return SHORTEST_FULL_YEAR_DAYS <= statement.days <= LONGEST_FULL_YEAR_DAYS


def _statements(
    filed: FiledAccounts | None, kind: StatementKind, today: date
) -> tuple[Statement, ...]:
    if filed is None:
        return ()
    accounts = filed.accounts
    built: list[Statement] = []
    for period in reversed(accounts.periods):
        filing = period.filing or filed.filing
        if filing.published > today:
            continue
        before = built[-1] if built else None
        built.append(
            Statement(
                kind,
                period.start,
                period.end,
                accounts.currency,
                accounts.standard,
                filing,
                _published(period, FiledAccounts(accounts, filing)),
                period.rejected,
                before if before and follows(before.end, period.start) else None,
            )
        )
    return tuple(reversed(built))


def _published(period: FiscalPeriod, filed: FiledAccounts) -> dict[Figure, Amount]:
    return {
        figure: Amount(
            figure,
            # Le texte du nombre, et non sa valeur binaire : 0,1 doit rester 0,1.
            Decimal(repr(value)),
            _unit(figure, filed.accounts.currency),
            None if figure in BALANCES else period.start,
            period.end,
            period.origins.get(figure),
            filed.filing,
            caveats=_caveats(figure, period),
        )
        for figure, value in period.figures.items()
        if math.isfinite(value)
    }


def _unit(figure: Figure, currency: str) -> str:
    if figure in COUNTED_IN_SHARES:
        return SHARES
    return f"{currency}/{SHARES}" if figure in PER_SHARE else currency


def _caveats(figure: Figure, period: FiscalPeriod) -> frozenset[Caveat]:
    origin = period.origins.get(figure)
    if origin is None:
        return frozenset()
    figures = period.figures
    revenue = figures.get(Figure.REVENUE, math.inf)
    found = {
        Caveat.RESTATED: origin.restated,
        Caveat.SUBTRACTED: origin.derived and not origin.verified,
        Caveat.RENTS_OUTSIDE_SALES: figure is Figure.REVENUE
        and origin.tag in CUSTOMER_SALES
        and figures.get(Figure.LEASE_INCOME, 0) > _NOTABLE_SHARE_OF_SALES * revenue,
        Caveat.PROFIT_ABOVE_SALES: figure is Figure.OPERATING_PROFIT and figures[figure] > revenue,
    }
    caveats = {caveat for caveat, present in found.items() if present}
    if origin.tag in _CAVEAT_OF_TAG:
        caveats.add(_CAVEAT_OF_TAG[origin.tag])
    return frozenset(caveats)


def _trailing_years(quarters: Sequence[Statement]) -> tuple[Statement, ...]:
    """Douze derniers mois à la fin de chaque trimestre, quand les quatre se suivent."""
    groups = (
        quarters[index : index + _QUARTERS_IN_A_YEAR]
        for index in range(len(quarters) - _QUARTERS_IN_A_YEAR + 1)
    )
    years = (_trailing_year(group) for group in groups)
    return tuple(year for year in years if year is not None)


def _trailing_year(quarters: Sequence[Statement]) -> Statement | None:
    latest, oldest = quarters[0], quarters[-1]
    # Un trimestre relié à son ouverture suit bien celui d'avant.
    if any(quarter.opening is None for quarter in quarters[:-1]):
        return None
    # Une moyenne ne s'additionne pas : celle du dernier trimestre reste, avec ses propres dates.
    kept = BALANCES | AVERAGES
    amounts = {figure: a for figure, a in latest.amounts.items() if figure in kept}
    rejected = {figure: why for figure, why in latest.rejected.items() if figure in BALANCES}
    for figure in _flows(quarters):
        parts = tuple(q.amounts[figure] for q in quarters if figure in q.amounts)
        if len(parts) == len(quarters):
            amounts[figure] = _sum(figure, parts, oldest.start, latest.end)
        elif why := next((q.rejected[figure] for q in quarters if figure in q.rejected), None):
            rejected[figure] = why
    year = Statement(
        StatementKind.TRAILING_YEAR,
        oldest.start,
        latest.end,
        latest.currency,
        latest.standard,
        latest.filing,
        amounts,
        rejected,
        oldest.opening,
    )
    return year if is_full_year(year) else None


def _flows(quarters: Iterable[Statement]) -> set[Figure]:
    """Chiffres qui s'additionnent d'un trimestre à l'autre."""
    found = {figure for q in quarters for figure in (*q.amounts, *q.rejected)}
    return found - BALANCES - AVERAGES - PER_SHARE


def _sum(figure: Figure, parts: tuple[Amount, ...], start: date, end: date) -> Amount:
    return Amount(
        figure,
        sum((part.value for part in parts), Decimal(0)),
        parts[0].unit,
        start,
        end,
        formula=" + ".join(f"{{{index}}}" for index in range(len(parts))),
        parts=parts,
        caveats=frozenset().union(*(part.caveats for part in parts)),
    )
