"""Chiffres d'une société entrée en bourse il y a peu, tirés de ses comptes officiels.

Elle n'a souvent que quelques trimestres publiés : tout part du plus récent, comparé au même un an
plus tôt. Un chiffre introuvable reste absent.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.idea import Theme
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.profile import CompanyRecord, FinancialProfile
from modules.portfolio.entities.statement import Amount, Measure, Quantity, Statement
from modules.portfolio.entities.young_company import Arrival, Field
from modules.portfolio.use_cases.build_financial_profile import build_financial_profile
from modules.portfolio.use_cases.calculate_metrics import yearly_growth
from modules.portfolio.use_cases.derive_amounts import find_amount
from modules.portfolio.use_cases.identify_theme import identify_theme

_PRICE_TO_SALES = "price_to_sales"
_MONTH_DAYS = Decimal("30.4375")
# Un trimestre, et le temps que la loi laisse pour publier le suivant, avec de la marge.
_OLDEST_ACCOUNTS = timedelta(days=490)
# Un titre échangé bien avant son prospectus était déjà coté ailleurs.
_EARLY_TRADES = timedelta(days=14)

_FIELD_OF_THEME: Mapping[Theme, Field] = {
    Theme.ELECTRONICS: Field.TECHNOLOGY,
    Theme.SOFTWARE: Field.TECHNOLOGY,
    Theme.MEDIA: Field.TECHNOLOGY,
    Theme.HEALTH: Field.HEALTH,
    Theme.ENERGY: Field.ENERGY,
    Theme.INDUSTRY: Field.INDUSTRY,
    Theme.MATERIALS: Field.INDUSTRY,
    Theme.TRANSPORT: Field.INDUSTRY,
    Theme.CONSUMER: Field.CONSUMER,
    Theme.OTHER: Field.OTHER,
}


@dataclass(frozen=True)
class Debut:
    """Entrée en bourse d'une société : son prospectus, déposé ce jour-là, et sa page officielle."""

    company: str
    day: date
    page: str


def measure_arrival(
    debut: Debut, record: CompanyRecord, isin: str, histories: HistoryBook | None, today: date
) -> Arrival | None:
    """Résume une société fraîchement cotée.

    Args:
        debut: Son entrée en bourse.
        record: Ses comptes, son métier et son dernier cours.
        isin: Titre dont vient ce cours.
        histories: Cours de chaque semaine, `None` s'ils manquent cette nuit.
        today: Jour du calcul.

    Returns:
        `None` sans cours, sans comptes assez récents, ou si le titre s'échangeait déjà avant.
    """
    history, quote = record.history, record.quote
    known = (*history.quarters, *history.trailing_years, *history.years)
    if not known or quote is None or today - max(s.end for s in known) > _OLDEST_ACCOUNTS:
        return None
    start = _first_week(isin, histories)
    if start and start[0] < debut.day - _EARLY_TRADES:
        return None
    # Des comptes sans ventes lisibles laissent la place à une durée plus longue qui en a.
    latest = next((s for s in known if _amount(s, Figure.REVENUE) is not None), known[0])
    others = history.of_kind(latest.kind)
    profile = build_financial_profile(record, today)
    return Arrival(
        company=debut.company,
        name=record.name,
        isin=isin,
        field=_FIELD_OF_THEME[identify_theme(record.sic)],
        day=debut.day,
        page=debut.page,
        currency=latest.currency,
        accounts_end=latest.end,
        months=round(latest.days / _MONTH_DAYS),
        sales=_number(_amount(latest, Figure.REVENUE)),
        growth=_number(yearly_growth(Figure.REVENUE, latest, others)),
        profit=_number(_amount(latest, Measure.COMMON_INCOME)),
        cash_months=_cash_months(record),
        price=float(quote.price),
        price_day=quote.day,
        price_to_sales=_price_to_sales(profile),
        change=start[1] if start else None,
        change_since=start[0] if start else None,
        has_sheet=profile is not None,
    )


def _amount(statement: Statement, quantity: Quantity) -> Decimal | None:
    found = find_amount(statement, quantity)
    return found.value if isinstance(found, Amount) else None


def _number(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _cash_months(record: CompanyRecord) -> float | None:
    """Mois que sa trésorerie tient, au rythme de la plus longue période récente connue."""
    history = record.history
    recent = [found[0] for found in (history.trailing_years, history.quarters) if found]
    if not recent:
        return None
    newest = max(statement.end for statement in recent)
    for statement in recent:
        spent = _amount(statement, Figure.OPERATING_CASH_FLOW)
        cash = _amount(statement, Measure.LIQUID_FUNDS)
        if statement.end == newest and spent is not None and cash is not None:
            return float(cash / (-spent / statement.days * _MONTH_DAYS)) if spent < 0 else None
    return None


def _price_to_sales(profile: FinancialProfile | None) -> float | None:
    """Le même chiffre que dans sa fiche. Il faut douze mois de comptes."""
    metrics = profile.metrics if profile else ()
    return next((_number(m.value) for m in metrics if m.definition.id == _PRICE_TO_SALES), None)


def _first_week(isin: str, histories: HistoryBook | None) -> tuple[date, float] | None:
    """Première semaine cotée, et évolution du cours depuis."""
    known = histories.histories.get(isin) if histories else None
    if histories is None or known is None or known.broken_on is not None:
        return None
    first = next(
        (
            (week, close)
            for week, close in zip(histories.weeks, known.closes, strict=True)
            if close is not None
        ),
        None,
    )
    return None if first is None else (first[0], known.price / first[1] - 1)
