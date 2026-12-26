"""Ce que la SEC sait des divisions d'actions d'une société : rapport déclaré, nombre d'actions."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import date
from typing import Any

from modules.portfolio.use_cases.find_splits import SplitEvidence

_RATIO = "StockholdersEquityNoteStockSplitConversionRatio1"
# Compté un jour précis, sur la première page de chaque rapport. Absent quand la société a
# plusieurs sortes d'actions.
_SHARES = "EntityCommonStockSharesOutstanding"
# Moyenne d'une période, toutes actions réunies. Après une division, les rapports suivants la
# redonnent à la nouvelle échelle, même pour les périodes passées.
_AVERAGE_SHARES = "WeightedAverageNumberOfDilutedSharesOutstanding"
# Le seul historique de prix commence en septembre 2025 : rien d'utile avant.
_FIRST_YEAR = 2025


def read_split_evidence(company: Mapping[str, Any]) -> SplitEvidence:
    """Relève les déclarations utiles dans la page d'une société.

    Args:
        company: Sa page du grand fichier de la SEC.
    """
    facts = company.get("facts", {})
    accounts = facts.get("us-gaap", {})
    ratios = [(_day(row, "filed"), float(row["val"])) for row in _rows(accounts, _RATIO)]
    counted = [
        (_day(row, "end"), float(row["val"])) for row in _rows(facts.get("dei", {}), _SHARES)
    ]
    return SplitEvidence(ratios, [counted, _latest_averages(accounts)])


def _latest_averages(accounts: Mapping[str, Any]) -> list[tuple[date, float]]:
    """Moyenne la plus récente de chaque rapport, à la date où il est sorti."""
    latest: dict[date, tuple[date, date, float]] = {}
    for row in _rows(accounts, _AVERAGE_SHARES):
        filed = _day(row, "filed")
        found = _day(row, "end"), _day(row, "start"), float(row["val"])
        # À fin égale, la période la plus courte : le trimestre plutôt que l'année.
        latest[filed] = max(found, latest.get(filed, found))
    return [(filed, value) for filed, (_, _, value) in latest.items()]


def _rows(facts: Mapping[str, Any], tag: str) -> Iterator[Mapping[str, Any]]:
    """Lignes récentes et complètes : une ligne abîmée ne doit pas coûter les comptes."""
    for rows in facts.get(tag, {}).get("units", {}).values():
        for row in rows:
            # Des sociétés étiquettent une moyenne sans dire quand elle commence.
            dated = {"start": row.get("end"), **row}
            if {"val", "end", "filed"} <= dated.keys() and _day(row, "filed").year >= _FIRST_YEAR:
                yield dated


def _day(row: Mapping[str, Any], name: str) -> date:
    return date.fromisoformat(row[name])
