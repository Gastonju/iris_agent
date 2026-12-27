"""Le dossier vérifié d'une société : ses comptes, ses semblables et sa vie en bourse.

Le même pour l'écran d'Iris et pour l'assistant que la personne y a relié.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from modules.portfolio.adapters.company_feed import CompanyFeed, gather_company
from modules.portfolio.adapters.holdings_feeds import Market
from modules.portfolio.adapters.market_export import export_market
from modules.portfolio.adapters.profile_export import export_profile
from modules.portfolio.adapters.shared_feeds import Edition
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.listed_company import CompanyDirectory, ListedCompany
from modules.portfolio.entities.price_story import MarketView
from modules.portfolio.entities.profile import FinancialProfile
from modules.portfolio.entities.quote import Quote
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.use_cases.build_financial_profile import build_financial_profile
from modules.portfolio.use_cases.explain_price import explain_price
from modules.portfolio.use_cases.read_prices import read_prices

_MARKET, _TICKERS = "market", "tickers"


@dataclass(frozen=True)
class Dossier:
    """Tout ce qu'Iris sait d'une société.

    Attributes:
        document: En données simples, voir `profile_export`. Y sont joints ses codes en bourse, et
            sa vie en bourse quand les cours sont là, voir `market_export`.
        notices: Mentions à montrer avec lui.
    """

    document: Mapping[str, Any]
    notices: tuple[str, ...]


def build_dossier(
    feed: CompanyFeed,
    company: ListedCompany,
    code: str,
    known: Edition[CompanyDirectory],
    today: date,
    market: Market | None,
    basis: tuple[Currency, float | None],
) -> Dossier | None:
    """Calcule le dossier d'une société. Bloquant : jamais sur le fil Qt.

    Args:
        feed: Où lire les comptes.
        company: La société.
        code: Titre qui intéresse la personne, ou numéro de la société.
        known: Répertoire de toutes les sociétés.
        today: Date du jour.
        market: Les cours, `None` s'ils ne sont pas là.
        basis: Devise de la personne, et ce que l'argent sans risque y rapporte.

    Returns:
        `None` si ses comptes ne sont pas arrivés, ou s'ils n'ont aucun exercice complet.

    Raises:
        UnreadableCompany: Ses comptes sont abîmés.
    """
    source = feed.accounts(company.group)
    accounts = source.refresh(today) or source.saved(today)
    if accounts is None:
        return None
    found = gather_company(company, code, accounts.content, known.content, today)
    profile = build_financial_profile(found.record, today, found.others)
    if profile is None:
        return None
    document, notices = export_profile(profile), (*accounts.notices, *known.notices)
    document[_TICKERS] = list(found.record.tickers)
    if market is not None:
        isin = code if code in company.quotes else next(iter(company.quotes), code)
        view = _look_at_market(profile, found.record.quote, isin, market, basis)
        document[_MARKET] = export_market(view)
        notices = (*notices, *market.prices.notices, *market.rates.notices)
    return Dossier(document, tuple(dict.fromkeys(notices)))


def _look_at_market(
    profile: FinancialProfile,
    quote: Quote | None,
    isin: str,
    market: Market,
    basis: tuple[Currency, float | None],
) -> MarketView:
    """Ce que les cours disent de l'action, et ce qu'ils disent face aux comptes."""
    prices, rates = market.prices.content, market.rates.content
    currency, risk_free = basis
    sheet = None
    if prices.is_alive(isin):
        name = profile.company.name
        sheet = read_prices(isin, name, SecurityKind.SHARE, prices, rates, currency, risk_free)
    metrics = {metric.definition.id: metric for metric in profile.metrics}
    moves, usual = explain_price(metrics, profile.history, quote, isin, prices, rates, currency)
    return MarketView(sheet, moves, usual, currency)
