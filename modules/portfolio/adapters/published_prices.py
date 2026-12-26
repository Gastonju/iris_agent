"""Relecture des cours dans les fichiers communs que prépare la tâche de nuit."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal, InvalidOperation

from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.daily_price import PriceKind
from modules.portfolio.entities.quote import Quote

# Les prix de référence de la SEC n'ont pas de colonne pour la devise.
_REFERENCE_CURRENCY = "USD"

Row = Mapping[str, str]


class UnreadablePrices(Exception):
    """Un fichier de cours n'a pas la forme attendue."""


def latest_quotes(
    rows: Iterable[Row],
    currency: str,
    jumps: Mapping[str, tuple[PriceJump, ...]] | None = None,
) -> dict[str, Quote]:
    """Dernier cours de chaque titre, par code ISIN ou par code en bourse.

    Args:
        rows: Lignes d'un ou de plusieurs fichiers de cours de la même source.
        currency: Devise voulue. Un même titre s'échange parfois dans plusieurs.
        jumps: Sauts de prix de chaque code, `None` si cette source n'en a pas.

    Raises:
        UnreadablePrices: Une ligne est abîmée.
    """
    latest: dict[str, Quote] = {}
    for row in rows:
        if row.get("currency", _REFERENCE_CURRENCY) != currency:
            continue
        try:
            code = row["isin"] if "isin" in row else row["ticker"]
            quote = _quote(row, currency, jumps.get(code, ()) if jumps is not None else None)
        except (LookupError, ValueError, InvalidOperation) as error:
            raise UnreadablePrices(f"ligne de cours illisible : {type(error).__name__}") from error
        if code not in latest or quote.day > latest[code].day:
            latest[code] = quote
    return latest


def _quote(row: Row, currency: str, jumps: tuple[PriceJump, ...] | None) -> Quote:
    price = Decimal(row["close"] if "close" in row else row["price"])
    if not price.is_finite() or price <= 0:
        raise ValueError("prix impossible")
    day = date.fromisoformat(row["day"])
    return Quote(price, currency, day, PriceKind(row["kind"]), row["source"], jumps)


def read_jumps(rows: Iterable[Row]) -> dict[str, tuple[PriceJump, ...]]:
    """Sauts de prix de chaque code en bourse.

    Args:
        rows: Lignes du fichier des sauts de prix.

    Raises:
        UnreadablePrices: Une ligne est abîmée.
    """
    found: dict[str, tuple[PriceJump, ...]] = {}
    for row in rows:
        try:
            jump = PriceJump(
                date.fromisoformat(row["last_old_day"]),
                date.fromisoformat(row["first_new_day"]),
                Verdict(row["verdict"]),
                float(row["ratio"]),
                row["evidence"],
            )
            found[row["ticker"]] = (*found.get(row["ticker"], ()), jump)
        except (LookupError, ValueError) as error:
            raise UnreadablePrices(f"saut de prix illisible : {type(error).__name__}") from error
    return found
