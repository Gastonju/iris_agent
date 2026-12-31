"""Repère un nombre d'actions que le reste du même rapport contredit.

Au bilan, des sociétés écrivent toutes les actions créées un jour, y compris celles qu'elles ont
rachetées depuis ; d'autres en oublient une partie. Disney paraissait alors valoir 11 % de trop, et
Eastman le double. Deux autres nombres du même rapport le montrent : celui de la première page, et
la moyenne qui sert au bénéfice par action.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping
from typing import Any

_ON_BALANCE_SHEET = "CommonStockSharesOutstanding"
# Absent quand la société a plusieurs sortes d'actions : rien n'est alors contredit.
_ON_FIRST_PAGE = "EntityCommonStockSharesOutstanding"
_AVERAGES = (
    "WeightedAverageNumberOfDilutedSharesOutstanding",
    "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
)
# En dessous, quelques actions créées ou rachetées entre deux dates suffisent à l'expliquer.
_SMALLEST_GAP = math.log(1.05)


def drop_contradicted_counts(company: Mapping[str, Any]) -> None:
    """Retire de la page d'une société les nombres d'actions que leur propre rapport contredit.

    La première page et la moyenne doivent être plus proches l'une de l'autre que du bilan : une
    fusion ou une grosse émission n'en éloigne qu'une seule. Sans ce nombre, l'application prend la
    moyenne, et le dit.

    Args:
        company: Sa page du grand fichier de la SEC, modifiée sur place.
    """
    facts = company.get("facts", {})
    accounts = facts.get("us-gaap", {})
    if _ON_BALANCE_SHEET not in accounts:
        return
    written = _latest(accounts, (_ON_BALANCE_SHEET,))
    first_pages = _latest(facts.get("dei", {}), (_ON_FIRST_PAGE,))
    averages = _latest(accounts, _AVERAGES)
    wrong = {
        report
        for report in written.keys() & first_pages.keys() & averages.keys()
        if _is_contradicted(written[report], first_pages[report], averages[report])
    }
    units = accounts[_ON_BALANCE_SHEET]["units"]
    for unit, rows in units.items():
        units[unit] = [row for row in rows if row.get("accn") not in wrong]


def _is_contradicted(written: float, first_page: float, average: float) -> bool:
    nearest = min(_gap(written, first_page), _gap(written, average))
    return nearest > max(_SMALLEST_GAP, _gap(first_page, average))


def _gap(first: float, second: float) -> float:
    return abs(math.log(first / second))


def _is_readable(row: Mapping[str, Any]) -> bool:
    """Une ligne abîmée ne doit pas coûter tous les comptes de la société."""
    number = row.get("val")
    return (
        isinstance(row.get("accn"), str)
        and isinstance(row.get("end"), str)
        and isinstance(number, int | float)
        and 0 < number < math.inf
    )


def _latest(facts: Mapping[str, Any], tags: tuple[str, ...]) -> dict[str, float]:
    """Nombre le plus récent de chaque rapport, sur la période la plus courte à fin égale."""
    found: dict[str, list[tuple[str, str, float]]] = defaultdict(list)
    for tag in tags:
        for rows in facts.get(tag, {}).get("units", {}).values():
            for row in rows:
                if _is_readable(row):
                    found[row["accn"]].append((row["end"], row.get("start", ""), row["val"]))
    return {report: max(rows)[2] for report, rows in found.items()}
