"""Donne à une société le cours d'un de ses titres, et de quoi le comparer à ses comptes."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.daily_price import PriceKind
from modules.portfolio.entities.price_history import PriceHistory
from modules.portfolio.entities.profile import CompanyRecord
from modules.portfolio.entities.quote import ExchangeRate, Quote
from modules.portfolio.entities.rate_book import RateBook

_RATE_SOURCE = "ecb_rates"
# Le fichier des cours, qui réunit plusieurs fournisseurs.
_PRICE_SOURCE = "histories"
_DAY = timedelta(days=1)


def quote_from_history(known: PriceHistory, year_end: date, published_by: date) -> Quote:
    """Dernier cours d'une action, prêt à être rapproché de comptes dont le jour exact est inconnu.

    Args:
        known: Ses cours.
        year_end: Fin de l'exercice de ces comptes.
        published_by: Jour où ils étaient déjà sortis.
    """
    jumps = tuple(
        PriceJump(split.day - _DAY, split.day, Verdict.SPLIT, split.ratio, _PRICE_SOURCE)
        for split in known.splits
        if split.day > published_by
    )
    # Une division entre ces deux jours est peut-être déjà comptée dans les comptes, peut-être pas.
    is_unclear = any(year_end < split.day <= published_by for split in known.splits)
    if is_unclear or (known.broken_on is not None and known.broken_on > year_end):
        jumps = (PriceJump(year_end, published_by + _DAY, Verdict.UNKNOWN),)
    return Quote(
        Decimal(repr(known.price)),
        Currency.EURO,
        known.day,
        PriceKind.DELAYED_CLOSE,
        _PRICE_SOURCE,
        jumps,
    )


def with_quote(record: CompanyRecord, quote: Quote | None, rates: RateBook) -> CompanyRecord:
    """Ajoute son cours à une société, et le taux de change qui le ramène à ses comptes.

    Args:
        record: La société.
        quote: Le cours d'un de ses titres, `None` s'il n'y en a pas.
        rates: Taux de change des jours de cotation.
    """
    if quote is None:
        return record
    return replace(record, quote=quote, rate=_rate(record, quote, rates))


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
