"""Cours d'un titre, un jour, sur une bourse."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum


class PriceKind(StrEnum):
    """Ce qu'un prix représente vraiment. Un prix absent n'est jamais remplacé par un autre."""

    # Dernière transaction du carnet d'ordres, enchère de clôture comprise.
    LAST_TRADE = "last_trade"
    # Clôture d'une séance, reconstituée par un tiers à partir des transactions différées.
    DELAYED_CLOSE = "delayed_close"
    # Prix que la SEC joint à ses titres non livrés. Ce n'est pas un cours de clôture officiel.
    SEC_REFERENCE = "sec_reference"


@dataclass(frozen=True)
class DailyPrice:
    """Dernier cours du jour dans le carnet d'ordres.

    Attributes:
        isin: Code du titre.
        day: Jour de bourse.
        close: Dernier cours, dans `currency`, sans correction de division ni de dividende.
        currency: Devise, en trois lettres.
        venue: Code de la bourse (MIC).
        turnover: Argent échangé ce jour-là dans le carnet d'ordres, dans `currency`.
        traded_at: Heure de la transaction qui a fait le cours, si la source la donne.
    """

    isin: str
    day: date
    close: float
    currency: str
    venue: str
    turnover: float
    traded_at: datetime | None = None


def most_active(prices: list[DailyPrice]) -> list[DailyPrice]:
    """Garde une seule bourse par titre, devise et jour : celle où il s'échange le plus d'argent.

    Args:
        prices: Cours venant de plusieurs bourses.

    Returns:
        Les cours gardés, triés par code ISIN, puis par devise et par jour.
    """
    best: dict[tuple[str, str, date], DailyPrice] = {}
    for price in prices:
        key = (price.isin, price.currency, price.day)
        if key not in best or price.turnover > best[key].turnover:
            best[key] = price
    return [best[key] for key in sorted(best)]


def replace_prices(known: list[DailyPrice], fresh: list[DailyPrice]) -> list[DailyPrice]:
    """Complète des cours déjà connus par ceux qui viennent d'être relus.

    Un cours relu sur la même bourse remplace l'ancien, même s'il est plus petit : une
    transaction a pu être annulée depuis. Une bourse qui manque ce soir garde ses anciens cours.

    Args:
        known: Cours des nuits passées.
        fresh: Cours lus cette nuit.
    """
    read_again = {(p.isin, p.currency, p.day, p.venue) for p in fresh}
    kept = [p for p in known if (p.isin, p.currency, p.day, p.venue) not in read_again]
    return most_active(kept + fresh)
