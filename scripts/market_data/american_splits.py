"""Ce que la SEC sait des divisions d'actions d'une société : rapport déclaré, nombre d'actions."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping
from datetime import date
from typing import Any

from modules.portfolio.use_cases.find_splits import ShareCount, SplitEvidence

_RATIO = "StockholdersEquityNoteStockSplitConversionRatio1"
# Compté un jour précis, sur la première page de chaque rapport. Absent quand la société a
# plusieurs sortes d'actions.
_SHARES = "EntityCommonStockSharesOutstanding"
# Moyenne d'une période, toutes actions réunies. Après une division, les rapports suivants la
# redonnent à la nouvelle échelle, même pour les périodes passées.
_AVERAGE_SHARES = "WeightedAverageNumberOfDilutedSharesOutstanding"
_NEEDED = {"val", "end", "filed", "accn", "form"}
_AMENDED = "/A"
# Les prix suivis chaque nuit commencent en septembre 2025 : rien d'utile avant.
_FIRST_YEAR = 2025


def read_split_evidence(company: Mapping[str, Any], first_year: int = _FIRST_YEAR) -> SplitEvidence:
    """Relève les déclarations utiles dans la page d'une société.

    Args:
        company: Sa page du grand fichier de la SEC.
        first_year: Année du premier rapport à lire.
    """
    facts = company.get("facts", {})
    accounts = facts.get("us-gaap", {})
    ratios = {
        (_day(row, "filed"), float(row["val"])) for row in _rows(accounts, _RATIO, first_year)
    }
    counted = [
        _share_count(row, _day(row, "end"))
        for row in _rows(facts.get("dei", {}), _SHARES, first_year)
    ]
    averages = _averages(accounts, first_year)
    return SplitEvidence(
        sorted(ratios),
        [_positive(counted), _positive(averages)],
        # Un rapport redonne la même période un an plus tard : il faut aussi le premier des deux.
        _periods(accounts, first_year - 1),
    )


def _periods(accounts: Mapping[str, Any], first_year: int) -> list[list[ShareCount]]:
    """Moyenne de chaque période que plusieurs rapports ont donnée."""
    found: dict[tuple[str, str], list[ShareCount]] = defaultdict(list)
    for row in _rows(accounts, _AVERAGE_SHARES, first_year):
        if row["val"] > 0:
            found[row["start"], row["end"]].append(_share_count(row, _day(row, "end")))
    return [counts for counts in found.values() if len(counts) > 1]


def _averages(accounts: Mapping[str, Any], first_year: int) -> Iterator[ShareCount]:
    """Moyenne de la période la plus récente, pour chaque jour où un rapport est sorti.

    Elle est à l'échelle du jour de sortie. Deux valeurs pour la même période restent toutes les
    deux : c'est à la recherche de division de dire si elles se contredisent.
    """
    by_day: dict[date, list[Mapping[str, Any]]] = defaultdict(list)
    for row in _rows(accounts, _AVERAGE_SHARES, first_year):
        by_day[_day(row, "filed")].append(row)
    for filed, rows in by_day.items():
        # À fin égale, la période la plus courte : le trimestre plutôt que l'année.
        latest = max((row["end"], row["start"]) for row in rows)
        yield from (
            _share_count(row, filed) for row in rows if (row["end"], row["start"]) == latest
        )


def _share_count(row: Mapping[str, Any], counted: date) -> ShareCount:
    return ShareCount(
        filing=row["accn"],
        filed=_day(row, "filed"),
        counted=counted,
        number=float(row["val"]),
        amended=row["form"].endswith(_AMENDED),
    )


def _positive(counts: Iterator[ShareCount] | list[ShareCount]) -> list[ShareCount]:
    return [count for count in counts if count.number > 0]


def _rows(facts: Mapping[str, Any], tag: str, first_year: int) -> Iterator[Mapping[str, Any]]:
    """Lignes récentes et complètes : une ligne abîmée ne doit pas coûter les comptes."""
    for rows in facts.get(tag, {}).get("units", {}).values():
        for row in rows:
            # Des sociétés étiquettent une moyenne sans dire quand elle commence.
            dated = {"start": row.get("end"), **row}
            if dated.keys() >= _NEEDED and _day(row, "filed").year >= first_year:
                yield dated


def _day(row: Mapping[str, Any], name: str) -> date:
    return date.fromisoformat(row[name])
