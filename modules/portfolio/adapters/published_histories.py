"""Écriture et relecture des cours de chaque semaine, préparés une fois pour tout le monde.

Chaque PC reçoit la liste entière : demander seulement ses propres titres dirait à quelqu'un ce que
contient son portefeuille.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

from modules.portfolio.adapters.typed_json import require
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.price_history import HistoryBook, PriceHistory, Split, friday_of

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 1
_WEEK = timedelta(weeks=1)
# Une division par mille n'existe pas, un regroupement de mille actions non plus.
_LARGEST_SPLIT = 1_000.0


class UnreadableHistories(ValueError):
    """Le fichier des cours n'a pas la forme attendue."""


def write_histories(book: HistoryBook) -> dict[str, Any]:
    """Prépare les cours pour un fichier JSON.

    Les semaines vides du début ne sont pas écrites : c'est le cas de presque tous les trous.

    Args:
        book: Les cours.
    """
    return {
        "version": VERSION,
        "until": book.until.isoformat(),
        "first_week": book.weeks[0].isoformat(),
        "weeks": len(book.weeks),
        "histories": {isin: _write(known) for isin, known in sorted(book.histories.items())},
    }


def _write(known: PriceHistory) -> list[Any]:
    start = next((n for n, close in enumerate(known.closes) if close is not None), None)
    return [
        known.day.isoformat(),
        known.price,
        [] if start is None else list(known.closes[start:]),
        [[split.day.isoformat(), split.ratio] for split in known.splits],
        known.broken_on.isoformat() if known.broken_on else None,
    ]


def read_histories(content: Any, today: date) -> HistoryBook:
    """Relit les cours, et refuse tout le fichier si un seul est impossible.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Raises:
        UnreadableHistories: Le fichier est abîmé, vide, ou d'une version inconnue.
    """
    try:
        fields = {"version", "until", "first_week", "weeks", "histories"}
        require(set(content) == fields, "champs inattendus")
        require(content["version"] == VERSION, "version inconnue")
        until, first = (date.fromisoformat(content[name]) for name in ("until", "first_week"))
        weeks = tuple(first + _WEEK * n for n in range(content["weeks"]))
        require(until <= today and bool(weeks), "dates impossibles")
        require(friday_of(first) == first and friday_of(until) == weeks[-1], "semaines impossibles")
        histories = {
            isin: _read(isin, known, len(weeks), until)
            for isin, known in content["histories"].items()
        }
        require(bool(histories), "aucun cours")
    except (AttributeError, LookupError, TypeError, ValueError, OverflowError) as error:
        raise UnreadableHistories(f"{type(error).__name__} : {error}") from error
    return HistoryBook(until, weeks, histories)


def _read(isin: str, known: Sequence[Any], weeks: int, until: date) -> PriceHistory:
    require(is_valid_isin(isin), "code de titre impossible")
    day, price, closes, splits, broken_on = known
    require(len(closes) <= weeks and _is_price(price), "cours impossible")
    require(all(close is None or _is_price(close) for close in closes), "cours impossible")
    found = PriceHistory(
        date.fromisoformat(day),
        float(price),
        (*(None,) * (weeks - len(closes)), *closes),
        tuple(Split(date.fromisoformat(split_day), float(ratio)) for split_day, ratio in splits),
        None if broken_on is None else date.fromisoformat(broken_on),
    )
    require(found.day <= until, "date impossible")
    require(all(1 / _LARGEST_SPLIT <= s.ratio <= _LARGEST_SPLIT for s in found.splits), "division")
    return found


def _is_price(value: Any) -> bool:
    return type(value) in (int, float) and 0 < value < math.inf
