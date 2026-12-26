"""Relecture des comptes dans les fichiers communs que prépare la tâche de nuit."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    FiledAccounts,
    Filing,
    FiscalPeriod,
    Origin,
    Rejection,
)


class UnreadableAccounts(Exception):
    """Les comptes de cette société n'ont pas la forme attendue."""


@dataclass(frozen=True)
class PublishedCompany:
    """Une société dans un fichier commun.

    Attributes:
        company: Son code : numéro de la SEC, ou code ISIN.
        name: Son nom.
        tickers: Ses codes en bourse, vide pour une société française.
        filed: Ses comptes, et le rapport le plus récent d'où ils viennent.
    """

    company: str
    name: str
    tickers: tuple[str, ...]
    filed: FiledAccounts


def read_company(company: str, entry: Mapping[str, Any]) -> PublishedCompany:
    """Lit la fiche d'une société.

    Un nom de chiffre inconnu est ignoré : une version plus récente de la tâche a pu en ajouter.

    Args:
        company: Code sous lequel elle est rangée.
        entry: Sa fiche, telle qu'elle est dans le fichier.

    Raises:
        UnreadableAccounts: La fiche est abîmée. Rien n'en est gardé.
    """
    try:
        tags = entry["tags"]
        accounts = CompanyAccounts(
            str(entry["currency"]),
            tuple(_period(row, tags) for row in entry["periods"]),
            str(entry["standard"]),
        )
        return PublishedCompany(
            company,
            str(entry["name"]),
            tuple(str(ticker) for ticker in entry["tickers"]),
            FiledAccounts(accounts, _filing(entry)),
        )
    except (LookupError, TypeError, ValueError, AttributeError) as error:
        raise UnreadableAccounts(f"{company} : {type(error).__name__}") from error


def _filing(row: Mapping[str, Any]) -> Filing:
    return Filing(date.fromisoformat(row["published"]), str(row["source"]))


def _period(row: Mapping[str, Any], usual_tags: Mapping[str, str]) -> FiscalPeriod:
    known = Figure.__members__.values()
    tags = {**usual_tags, **row.get("tags", {})}
    calculations = {
        name: (_days(step["whole"]), _days(step["minus"]), name in step["verified"])
        for step in row.get("derived", ())
        for name in step["figures"]
    }
    restated = set(row.get("restated", ()))
    figures = {
        Figure(name): _number(value) for name, value in row["figures"].items() if name in known
    }
    origins = {}
    for figure in figures:
        whole, part, verified = calculations.get(figure, (None, None, False))
        origins[figure] = Origin(str(tags[figure]), whole, part, verified, figure in restated)
    return FiscalPeriod(
        date.fromisoformat(row["start"]),
        date.fromisoformat(row["end"]),
        figures,
        origins,
        {Figure(n): Rejection(why) for n, why in row.get("rejected", {}).items() if n in known},
        _filing(row) if "source" in row else None,
    )


def _days(days: list[str]) -> tuple[date, date]:
    first, last = days
    return date.fromisoformat(first), date.fromisoformat(last)


def _number(value: Any) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("montant illisible")
    return float(value)
