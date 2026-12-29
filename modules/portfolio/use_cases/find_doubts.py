"""Ce qui contredit une idée, le plus fort en premier.

Ces faits n'écartent pas la société : ils n'expliquent pas à eux seuls sa chute. Ils sont montrés
d'office, à côté de ce qui la soutient.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.idea import Argument, Doubt, Market, SalesForecast
from modules.portfolio.entities.profile import FinancialProfile
from modules.portfolio.entities.statement import (
    Amount,
    Measure,
    Statement,
    StatementHistory,
)
from modules.portfolio.use_cases.calculate_metrics import (
    calculate_metric,
    year_before,
    yearly_growth,
)
from modules.portfolio.use_cases.derive_amounts import find_amount
from modules.portfolio.use_cases.find_obstacles import purchases
from modules.portfolio.use_cases.metric_catalog import CATALOG

_DEBT = next(definition for definition in CATALOG if definition.id == "net_debt_to_ebitda")
_REBOUND = Decimal("1.1")
_FASTER_THAN_SALES = Decimal("0.25")
# Un cinquième des ventes du trimestre : en dessous, ce poste ne pèse pas assez pour inquiéter.
_LEAST_WEIGHT = Decimal("0.2")
_SECTOR_FALL = -0.25
_HEAVY_DEBT = Decimal(3)
_HALVES_IN_A_YEAR = 2


def find_doubts(
    history: StatementHistory,
    business: BusinessType,
    sector_fall: float | None,
    market: Market = Market.AMERICAN,
    *,
    sic: str = "",
    profile: FinancialProfile | None = None,
    forecast: SalesForecast | None = None,
    year_change: float | None = None,
) -> tuple[Argument, ...]:
    """Réunit les arguments contre une société en forte croissance.

    Args:
        history: Ses comptes. Elle a au moins un trimestre et celui d'un an plus tôt.
        business: Son métier.
        sector_fall: Chute habituelle des actions du même métier, `None` si elles sont trop peu.
        market: Où ses comptes sont lus.
        sic: Code de son métier à la SEC, vide s'il est inconnu.
        profile: Sa fiche sur douze mois, avec ce que suppose son prix.
        forecast: Ventes que sa direction prévoit pour le prochain trimestre.
        year_change: Variation de l'action sur un an.

    Returns:
        Au moins un argument : personne ne sait pourquoi l'action a baissé.
    """
    quarters = history.quarters
    found = (
        _rebound(quarters),
        _outgrowing(Figure.RECEIVABLES, Doubt.UNPAID_SALES, quarters),
        _outgrowing(Figure.INVENTORY, Doubt.PILING_STOCKS, quarters),
        Argument(Doubt.WHOLE_SECTOR, sector_fall)
        if sector_fall is not None and sector_fall <= _SECTOR_FALL
        else None,
        _heavy_debt(history.trailing_years or history.years, business),
        Argument(Doubt.MAYBE_BOUGHT)
        if market is Market.WORLD and len(purchases(quarters)) < _HALVES_IN_A_YEAR
        else None,
    )
    always = Doubt.UNREAD_NEWS if market is Market.WORLD else Doubt.UNKNOWN_CAUSE
    return (*(argument for argument in found if argument), Argument(always))


def _rebound(quarters: Sequence[Statement]) -> Argument | None:
    """Les ventes retrouvent-elles seulement leur niveau d'il y a deux ans ?"""
    last_year = year_before(quarters[0], quarters)
    two_years_ago = year_before(last_year, quarters) if last_year else None
    if two_years_ago is None:
        return None
    now, then = (find_amount(q, Figure.REVENUE) for q in (quarters[0], two_years_ago))
    if not isinstance(now, Amount) or not isinstance(then, Amount) or then.value <= 0:
        return None
    if now.value > then.value * _REBOUND:
        return None
    return Argument(Doubt.REBOUND, float(now.value / then.value - 1))


def _outgrowing(figure: Figure, doubt: Doubt, quarters: Sequence[Statement]) -> Argument | None:
    """Ce poste grandit-il nettement plus vite que les ventes ?"""
    latest = quarters[0]
    growth, sales_growth = (
        yearly_growth(quantity, latest, quarters) for quantity in (figure, Figure.REVENUE)
    )
    if growth is None or sales_growth is None or growth < sales_growth + _FASTER_THAN_SALES:
        return None
    if latest.amounts[figure].value < latest.amounts[Figure.REVENUE].value * _LEAST_WEIGHT:
        return None
    return Argument(doubt, float(growth))


def _heavy_debt(full_years: Sequence[Statement], business: BusinessType) -> Argument | None:
    """Faut-il plus de trois ans de résultats pour rembourser la dette ?"""
    if not full_years:
        return None
    ratio = calculate_metric(_DEBT, full_years[0], full_years, business).value
    if ratio is not None and ratio > _HEAVY_DEBT:
        return Argument(Doubt.HEAVY_DEBT, float(ratio))
    debt = find_amount(full_years[0], Measure.NET_DEBT)
    profit = find_amount(full_years[0], Measure.EBITDA)
    # Une dette sans aucun résultat pour la rembourser est plus lourde encore, mais sans chiffre.
    owed = isinstance(debt, Amount) and debt.value > 0
    if owed and isinstance(profit, Amount) and profit.value <= 0:
        return Argument(Doubt.HEAVY_DEBT)
    return None
