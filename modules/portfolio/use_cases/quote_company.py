"""Donne à une société le cours d'un de ses titres, et de quoi le comparer à ses comptes."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

from modules.portfolio.entities.listed_company import CompanyDirectory
from modules.portfolio.entities.profile import CompanyRecord
from modules.portfolio.entities.quote import ExchangeRate, Quote
from modules.portfolio.entities.rate_book import RateBook

_RATE_SOURCE = "ecb_rates"


def with_quote(
    record: CompanyRecord, quote: Quote | None, directory: CompanyDirectory
) -> CompanyRecord:
    """Ajoute son cours à une société, et le taux de change qui le ramène à ses comptes.

    Args:
        record: La société.
        quote: Le cours d'un de ses titres, `None` s'il n'y en a pas.
        directory: Répertoire d'où il vient.
    """
    if quote is None:
        return record
    return replace(record, quote=quote, rate=_rate(record, quote, directory.rates))


def _rate(record: CompanyRecord, quote: Quote, rates: RateBook) -> ExchangeRate | None:
    """Taux pour ramener le cours à la devise des comptes."""
    statements = (*record.history.years, *record.history.quarters)
    day = rates.published_on(quote.day)
    if not statements or day is None or statements[0].currency == quote.currency:
        return None
    target = statements[0].currency
    change = rates.change(quote.currency, target, day)
    if change is None:
        return None
    return ExchangeRate(quote.currency, target, Decimal(repr(change)), day, _RATE_SOURCE)
