"""Le dossier vérifié d'une société : ses comptes, ses semblables et sa vie en bourse.

Le même pour l'écran d'Iris et pour l'assistant que la personne y a relié.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

from modules.portfolio.adapters.company_feed import CompanyFeed, Voices, gather_company
from modules.portfolio.adapters.holdings_feeds import Market
from modules.portfolio.adapters.market_export import export_market
from modules.portfolio.adapters.profile_export import (
    export_holders,
    export_insiders,
    export_profile,
)
from modules.portfolio.adapters.shared_feeds import Edition
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.listed_company import CompanyDirectory, ListedCompany
from modules.portfolio.entities.own_report import OwnAccounts, is_outdated
from modules.portfolio.entities.price_story import MarketView
from modules.portfolio.entities.profile import CompanyRecord, FinancialProfile
from modules.portfolio.entities.quote import Quote
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.use_cases.add_report import file_reports
from modules.portfolio.use_cases.build_financial_profile import build_financial_profile
from modules.portfolio.use_cases.explain_price import explain_price
from modules.portfolio.use_cases.prepare_statements import prepare_history
from modules.portfolio.use_cases.quote_company import quote_from_history, with_quote
from modules.portfolio.use_cases.read_prices import read_prices
from modules.portfolio.use_cases.sum_up_insiders import sum_up_insiders

_MARKET, _TICKERS, _OWN_REPORT = "market", "tickers", "own_report"
_INSIDERS, _HOLDERS = "insiders", "holders"

# Devise de la personne, et ce que l'argent sans risque y rapporte.
Basis = tuple[Currency, float | None]


@dataclass(frozen=True)
class Dossier:
    """Tout ce qu'Iris sait d'une société.

    Attributes:
        document: En données simples, voir `profile_export`. Y sont joints ses codes en bourse, sa
            vie en bourse quand les cours sont là, voir `market_export`, ce que ses dirigeants et
            les grands fonds font de ses actions s'ils le déclarent, et ce qu'Iris a pu vérifier
            quand les comptes viennent d'un rapport ouvert par la personne.
        notices: Mentions à montrer avec lui.
        profile: La fiche dont vient ce document, pour la comparer à un jour passé.
    """

    document: Mapping[str, Any]
    notices: tuple[str, ...]
    profile: FinancialProfile = field(repr=False)


def build_dossier(
    feed: CompanyFeed,
    company: ListedCompany,
    code: str,
    known: Edition[CompanyDirectory],
    today: date,
    market: Market | None,
    voices: Voices | None,
    basis: Basis,
) -> Dossier | None:
    """Calcule le dossier d'une société. Bloquant : jamais sur le fil Qt.

    Args:
        feed: Où lire les comptes.
        company: La société.
        code: Titre qui intéresse la personne, ou numéro de la société.
        known: Répertoire de toutes les sociétés.
        today: Date du jour.
        market: Les cours, `None` s'ils ne sont pas là.
        voices: Ce que tous les dirigeants et les grands fonds font de leurs actions.
        basis: Devise de la personne, et son taux sans risque.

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
    isin = code if code in company.quotes else next(iter(company.quotes), code)
    notices = (*accounts.notices, *known.notices)
    dossier = _assemble(profile, found.record, isin, notices, market, basis)
    return _add_voices(dossier, company.company, voices or Voices())


def _add_voices(dossier: Dossier, company: str, voices: Voices) -> Dossier:
    """Joint ce que ses dirigeants et les grands fonds font de ses actions, s'ils le déclarent."""
    told: dict[str, Any] = {}
    notices = list(dossier.notices)
    if voices.insiders and (traded := sum_up_insiders(voices.insiders.content, company)):
        told[_INSIDERS] = export_insiders(traded, company)
        notices += voices.insiders.notices
    if voices.holders and (held := export_holders(voices.holders.content, company)):
        told[_HOLDERS] = held
        notices += voices.holders.notices
    return replace(
        dossier, document={**dossier.document, **told}, notices=tuple(dict.fromkeys(notices))
    )


def build_own_dossier(
    own: OwnAccounts, today: date, market: Market | None, basis: Basis
) -> Dossier | None:
    """Calcule le dossier d'une société dont la personne a ouvert le rapport officiel.

    Args:
        own: Ses comptes.
        today: Date du jour.
        market: Les cours, `None` s'ils ne sont pas là.
        basis: Devise de la personne, et son taux sans risque.

    Returns:
        `None` s'ils n'ont aucun exercice complet.
    """
    prices = market.prices.content if market else None
    price = prices.histories[own.isin] if prices and prices.is_alive(own.isin) else None
    filed = file_reports(own.reports, price.day if price else today)
    record = CompanyRecord(own.isin, own.name, prepare_history(filed, None, today))
    year_end = filed.accounts.periods[0].end
    is_old = is_outdated(year_end, today)
    if price and market and not is_old:
        quote = quote_from_history(price, year_end, filed.filing.published)
        record = with_quote(record, quote, market.rates.content)
    profile = build_financial_profile(record, today)
    if profile is None:
        return None
    # Le fichier ne dit pas quel jour il est sorti : rien n'annonce donc le suivant.
    dossier = _assemble(replace(profile, next_report=None), record, own.isin, (), market, basis)
    checks = {"is_verified": own.is_verified, "is_outdated": is_old}
    return replace(dossier, document={**dossier.document, _OWN_REPORT: checks})


def _assemble(
    profile: FinancialProfile,
    record: CompanyRecord,
    isin: str,
    notices: tuple[str, ...],
    market: Market | None,
    basis: Basis,
) -> Dossier:
    """Joint à la fiche ses codes en bourse, et ce que les cours en disent."""
    document = export_profile(profile)
    document[_TICKERS] = list(record.tickers)
    if market is not None:
        view = _look_at_market(profile, record.quote, isin, market, basis)
        document[_MARKET] = export_market(view)
        notices = (*notices, *market.prices.notices, *market.rates.notices)
    return Dossier(document, tuple(dict.fromkeys(notices)), profile)


def _look_at_market(
    profile: FinancialProfile,
    quote: Quote | None,
    isin: str,
    market: Market,
    basis: Basis,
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
