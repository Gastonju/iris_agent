"""Ce qui contredit une idée, le plus fort en premier.

Ces faits n'écartent pas la société : ils n'expliquent pas à eux seuls sa chute. Ils sont montrés
d'office, à côté de ce qui la soutient.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Sequence
from decimal import Decimal

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.idea import (
    OWN_FALL,
    Argument,
    ChangeRange,
    CompanyEvent,
    Doubt,
    EventKind,
    Market,
    SalesForecast,
)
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
_MARGIN = next(definition for definition in CATALOG if definition.id == "operating_margin")
_REBOUND = Decimal("1.1")
_FASTER_THAN_SALES = Decimal("0.25")
# Un cinquième des ventes du trimestre : en dessous, ce poste ne pèse pas assez pour inquiéter.
_LEAST_WEIGHT = Decimal("0.2")
_SECTOR_FALL = -0.25
_HEAVY_DEBT = Decimal(3)
_HALVES_IN_A_YEAR = 2
# À moins de deux points d'écart, un simple arrondi passerait pour un ralentissement.
_SLOWDOWN = 0.02
# Codes SIC : mines et puits, raffinage, acier et autres métaux, redevances pétrolières.
_COMMODITY_CODES = (range(1000, 1500), range(2900, 3000), range(3310, 3400), range(6792, 6793))
_PEAK = Decimal("1.5")
# Avec moins d'exercices, le milieu ne résume rien.
_FEWEST_YEARS = 3
_HEAVY_PAY = Decimal("0.25")


def find_doubts(
    history: StatementHistory,
    business: BusinessType,
    sector_fall: float | None,
    market: Market = Market.AMERICAN,
    *,
    sic: str = "",
    neighbours: ChangeRange | None = None,
    own_fall: float | None = None,
    profile: FinancialProfile | None = None,
    forecast: SalesForecast | None = None,
    year_change: float | None = None,
    events: Iterable[CompanyEvent] = (),
) -> tuple[Argument, ...]:
    """Réunit les arguments contre une société en forte croissance.

    Args:
        history: Ses comptes. Elle a au moins un trimestre et celui d'un an plus tôt.
        business: Son métier.
        sector_fall: Chute du milieu des actions du même métier, `None` si elles sont trop peu. Ne
            sert que si ses voisines sont inconnues.
        market: Où ses comptes sont lus.
        sic: Code de son métier à la SEC, vide s'il est inconnu.
        neighbours: Évolution des actions qui bougeaient comme la sienne.
        own_fall: Ce que l'action a perdu de plus qu'elles, au moins. `None` si c'est inconnu.
        profile: Sa fiche sur douze mois, avec ce que suppose son prix.
        forecast: Ventes que sa direction prévoit pour le prochain trimestre.
        year_change: Variation de l'action sur un an.
        events: Ce qu'elle a déclaré à la SEC depuis son plus haut.

    Returns:
        Au moins un argument : personne ne sait pourquoi l'action a baissé.
    """
    quarters = history.quarters
    cause = Doubt.UNREAD_NEWS if market is Market.WORLD else Doubt.UNKNOWN_CAUSE
    fell_alone = own_fall is not None and own_fall < OWN_FALL
    found = (
        _demanding_price(profile),
        _guided_slowdown(forecast, quarters),
        # Un départ ou une arrivée parmi ses dirigeants est un simple fait.
        Argument(Doubt.DECLARED_EVENT)
        if any(event.kind is not EventKind.LEADERSHIP for event in events)
        else None,
        Argument(Doubt.COMMODITY_PRICE) if _follows_a_commodity(sic) else None,
        _peak_margin(profile),
        _rebound(quarters),
        _outgrowing(Figure.RECEIVABLES, Doubt.UNPAID_SALES, quarters),
        _outgrowing(Figure.INVENTORY, Doubt.PILING_STOCKS, quarters),
        _shared_fall(sector_fall, neighbours),
        # Une chute à part a sans doute une raison : c'est alors plus grave que ce qui suit.
        Argument(cause, own_fall) if fell_alone else None,
        _heavy_debt(history.trailing_years or history.years, business),
        Argument(Doubt.MAYBE_BOUGHT)
        if market is Market.WORLD and len(purchases(quarters)) < _HALVES_IN_A_YEAR
        else None,
        None if fell_alone else Argument(cause),
        _paid_in_shares(profile),
        Argument(Doubt.STILL_HIGH, year_change)
        if year_change is not None and year_change > 0
        else None,
    )
    return tuple(argument for argument in found if argument)


def _shared_fall(sector_fall: float | None, neighbours: ChangeRange | None) -> Argument | None:
    """D'autres actions ont-elles chuté aussi : ses voisines, ou à défaut celles de son métier ?"""
    fall = sector_fall if neighbours is None else neighbours.high
    if fall is None or fall > _SECTOR_FALL:
        return None
    return Argument(Doubt.WHOLE_SECTOR if neighbours is None else Doubt.NEIGHBOURS_FELL, fall)


def _demanding_price(profile: FinancialProfile | None) -> Argument | None:
    """Son prix suppose-t-il une croissance plus forte que celle qu'elle a eue ?"""
    if profile is None or profile.expectation is None:
        return None
    needed, actual = profile.expectation.needed, profile.expectation.actual
    if needed is None or actual is None or needed <= actual:
        return None
    return Argument(Doubt.DEMANDING_PRICE, needed)


def _guided_slowdown(
    forecast: SalesForecast | None, quarters: Sequence[Statement]
) -> Argument | None:
    """Même le haut de la prévision est-il nettement sous la dernière hausse des ventes ?"""
    growth = yearly_growth(Figure.REVENUE, quarters[0], quarters)
    if forecast is None or growth is None or forecast.most_growth >= float(growth) - _SLOWDOWN:
        return None
    return Argument(Doubt.GUIDED_SLOWDOWN, forecast.most_growth)


def _follows_a_commodity(sic: str) -> bool:
    """Ses ventes suivent-elles le prix d'une matière première, d'après le code de son métier ?"""
    return sic.isdecimal() and any(int(sic) in codes for codes in _COMMODITY_CODES)


def _peak_margin(profile: FinancialProfile | None) -> Argument | None:
    """Sa marge des douze derniers mois est-elle bien plus haute que d'habitude ?"""
    if profile is None:
        return None
    now = next((m.value for m in profile.metrics if m.definition.id == _MARGIN.id), None)
    years, business = profile.history.years, profile.company.business
    found = (calculate_metric(_MARGIN, year, years, business).value for year in years)
    known = [margin for margin in found if margin is not None]
    if now is None or len(known) < _FEWEST_YEARS:
        return None
    usual = statistics.median(known)
    if usual <= 0 or now <= usual * _PEAK:
        return None
    return Argument(Doubt.PEAK_MARGIN, float(now / usual))


def _paid_in_shares(profile: FinancialProfile | None) -> Argument | None:
    """Les salaires payés en actions prennent-ils plus du quart de l'argent de l'activité ?"""
    if profile is None:
        return None
    pay = find_amount(profile.statement, Figure.STOCK_COMPENSATION)
    cash = find_amount(profile.statement, Figure.OPERATING_CASH_FLOW)
    if not isinstance(pay, Amount) or not isinstance(cash, Amount) or cash.value <= 0:
        return None
    share = pay.value / cash.value
    return Argument(Doubt.PAID_IN_SHARES, float(share)) if share > _HEAVY_PAY else None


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
