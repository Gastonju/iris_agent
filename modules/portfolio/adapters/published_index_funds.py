"""Écriture et relecture des ETF comparés à ceux du même indice, préparés pour tout le monde.

Chaque PC reçoit toute la liste : personne ne peut deviner lequel la personne regarde. Une seule
valeur impossible, et tout le fichier est refusé.
"""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import date
from typing import Any

from modules.portfolio.adapters.typed_json import plain, require, require_version, typed
from modules.portfolio.entities.index_fund import IndexFund, IndexFundBook, Likeness
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.security import Income

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 1
_HEDGE = re.compile(r"(?:[A-Z]{3}|\?)?")
_MEASURED = frozenset({Likeness.ALIKE, Likeness.APART})
# Un ETF a fait dix fois plus ou dix fois moins que les autres : un cours est faux.
_WIDEST_GAP = 10.0


class UnreadableIndexFunds(ValueError):
    """Le fichier des ETF comparés n'a pas la forme attendue."""


def write_index_funds(book: IndexFundBook) -> dict[str, Any]:
    """Prépare les ETF comparés pour un fichier JSON.

    Args:
        book: Les ETF et le prix des indices.
    """
    return {"version": VERSION, "book": plain(asdict(book))}


def read_index_funds(content: Any, today: date) -> IndexFundBook:
    """Relit les ETF comparés, et vérifie tout ce que la page va montrer.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Raises:
        UnreadableIndexFunds: Le fichier est abîmé, vide, ou d'une version inconnue.
        NewerVersion: Cet Iris est trop ancien pour le lire.
    """
    try:
        require_version(content, VERSION, {"book"})
        book: IndexFundBook = typed(IndexFundBook, content["book"])
        require(bool(book.funds) and book.until <= today, "aucun ETF, ou date impossible")
        for isin, fund in book.funds.items():
            _check(isin, fund)
        for price in book.prices.values():
            require(price.earnings_multiple > 0 and 0 < price.covered <= 1, "prix impossible")
    except (AttributeError, LookupError, TypeError, ValueError) as error:
        raise UnreadableIndexFunds(f"{type(error).__name__} : {error}") from error
    return book


def _check(isin: str, fund: IndexFund) -> None:
    require(fund.isin == isin and is_valid_isin(isin), "code de titre impossible")
    require(bool(fund.name.strip()) and bool(fund.index.strip()), "nom absent")
    require(bool(_HEDGE.fullmatch(fund.hedge)) and fund.places >= 0, "ETF impossible")
    is_measured = fund.likeness in _MEASURED
    require(is_measured == (fund.gap is not None) == (fund.margin is not None), "écart impossible")
    require(not is_measured or fund.income is Income.KEPT, "écart sans les dividendes")
    if fund.gap is not None and fund.margin is not None:
        require(-1 < fund.gap < _WIDEST_GAP and fund.margin > 0, "écart impossible")
