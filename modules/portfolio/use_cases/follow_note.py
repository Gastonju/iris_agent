"""Mesure ce que le cours d'un titre a fait depuis que la personne a écrit pourquoi elle l'a.

Iris donne les faits sans juger la raison : un cours qui monte ne prouve pas qu'elle était bonne.
"""

from __future__ import annotations

from datetime import date, timedelta

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.note import FollowedNote, Note
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.use_cases.track_ideas import WORLD_FUND
from modules.portfolio.use_cases.value_holdings import price_before

# Avant, un cours ne raconte rien.
_SOONEST = timedelta(days=7)
# Une société publie au moins deux fois par an : la raison mérite d'être relue à ce rythme.
_STALE_AFTER = timedelta(days=183)


def follow_note(
    note: Note, prices: HistoryBook, rates: RateBook, currency: Currency, today: date
) -> FollowedNote:
    """Compare le cours d'aujourd'hui à celui du jour où la raison a été écrite.

    Args:
        note: La raison.
        prices: Cours de chaque semaine, en euros.
        rates: Taux de change.
        currency: Devise de la personne.
        today: Date du jour.
    """
    own, world = (
        _change(isin, note.written_on, prices, rates, currency) for isin in (note.isin, WORLD_FUND)
    )
    return FollowedNote(note, own, world, today - note.checked_on > _STALE_AFTER)


def _change(
    isin: str, since: date, prices: HistoryBook, rates: RateBook, currency: Currency
) -> float | None:
    if not prices.is_alive(isin) or prices.until - since < _SOONEST:
        return None
    known = prices.histories[isin]
    start = price_before(known, prices.weeks, since)
    then, now = (rates.change(Currency.EURO, currency, day) for day in (since, prices.until))
    if start is None or then is None or now is None:
        return None
    return known.price * now / (start * then) - 1
