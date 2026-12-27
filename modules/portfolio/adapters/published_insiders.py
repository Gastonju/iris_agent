"""Écriture et relecture des achats et ventes des dirigeants, préparés pour tout le monde.

Chaque PC reçoit toutes les sociétés : la demande ne dit jamais laquelle intéresse la personne. Une
seule valeur impossible, et tout le fichier est refusé.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date
from typing import Any

from modules.portfolio.adapters.typed_json import require, require_version
from modules.portfolio.entities.insider_trade import (
    FollowedInsiders,
    InsiderBook,
    InsiderTrade,
    TradeKind,
)

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 1
_COMPANY = re.compile(r"[1-9]\d{0,9}")
_WHO = re.compile(r"[0-9a-f]{8}")
_KINDS = frozenset(TradeKind)
# Plus que la plus grande vente jamais déclarée : au-delà, le formulaire est mal rempli.
_LARGEST = 100_000_000_000


class UnreadableInsiders(ValueError):
    """Le fichier des opérations de dirigeants n'a pas la forme attendue."""


def write_insiders(book: InsiderBook) -> dict[str, Any]:
    """Prépare ces opérations pour un fichier JSON.

    Args:
        book: Les opérations.
    """
    return {
        "version": VERSION,
        "until": book.until.isoformat(),
        "companies": {
            company: [known.since.isoformat(), known.has_filed, [*map(_write, known.trades)]]
            for company, known in book.companies.items()
        },
    }


def read_insiders(content: Any, today: date) -> InsiderBook:
    """Relit ces opérations, et vérifie tout ce que la fiche va montrer.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Raises:
        UnreadableInsiders: Le fichier est abîmé, vide, ou d'une version inconnue.
        NewerVersion: Cet Iris est trop ancien pour le lire.
    """
    try:
        require_version(content, VERSION, {"until", "companies"})
        until = date.fromisoformat(content["until"])
        require(until <= today, "date à venir")
        companies = {}
        for company, (since, has_filed, rows, *_) in content["companies"].items():
            require(bool(_COMPANY.fullmatch(company)), "société inconnue")
            require(type(has_filed) is bool, "société illisible")
            # Un sens ajouté par une version plus récente est laissé de côté.
            trades = tuple(_read(row, until) for row in rows if row[1] in _KINDS)
            companies[company] = FollowedInsiders(date.fromisoformat(since), has_filed, trades)
            require(companies[company].since <= until, "période impossible")
        require(bool(companies), "aucune société")
    except (AttributeError, LookupError, TypeError, ValueError) as error:
        raise UnreadableInsiders(f"{type(error).__name__} : {error}") from error
    return InsiderBook(until, companies)


def _write(trade: InsiderTrade) -> list[Any]:
    return [
        *(trade.day.isoformat(), str(trade.kind), trade.who, trade.value),
        *(trade.is_planned, trade.is_indirect),
    ]


def _read(row: Sequence[Any], until: date) -> InsiderTrade:
    day, kind, who, value, is_planned, is_indirect, *_ = row
    trade = InsiderTrade(
        date.fromisoformat(day), TradeKind(kind), who, value, is_planned, is_indirect
    )
    require(trade.day <= until, "opération à venir")
    require(bool(_WHO.fullmatch(who)), "opération illisible")
    require(type(is_planned) is type(is_indirect) is bool, "opération illisible")
    require(type(value) is int and 0 < value <= _LARGEST, "montant impossible")
    return trade
