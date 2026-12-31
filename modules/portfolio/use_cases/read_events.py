"""Ce que disent les rubriques des déclarations d'une société américaine à la SEC.

Une société doit déclarer en quatre jours ce qui compte pour ses actionnaires, sous une rubrique
numérotée. Iris ne lit que ce numéro : il dit de quoi il s'agit, jamais si c'est grave.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from modules.portfolio.entities.idea import CompanyEvent, EventKind, Obstacle
from modules.portfolio.entities.official_filing import OfficialFiling

# Une seule de ces rubriques en un an suffit. Des comptes à ne plus croire faussent aussi la
# comparaison avec ceux d'un an plus tôt, même une fois corrigés.
_RULED_OUT = {
    "1.03": Obstacle.BANKRUPTCY,
    "3.01": Obstacle.LISTING_NOTICE,
    "4.02": Obstacle.UNRELIABLE_ACCOUNTS,
}
_EVENTS = {
    "1.02": EventKind.ENDED_CONTRACT,
    "2.04": EventKind.DEBT_DUE,
    "2.05": EventKind.RESTRUCTURING,
    "2.06": EventKind.IMPAIRMENT,
    "4.01": EventKind.NEW_AUDITOR,
    "5.02": EventKind.LEADERSHIP,
}
_NEW_CONTRACT = "1.01"
_CORRECTION = "/A"
_LATE_ACCOUNTS = "NT 10-"


def filing_obstacles(filings: Iterable[OfficialFiling], accounts_day: date) -> set[Obstacle]:
    """Déclarations qui écartent une société.

    Args:
        filings: Ses déclarations de l'année écoulée.
        accounts_day: Jour où sont sortis ses derniers comptes connus : un retard annoncé avant est
            rattrapé.
    """
    found = set()
    for filing in filings:
        found |= {_RULED_OUT[item] for item in filing.items if item in _RULED_OUT}
        if filing.form.startswith(_LATE_ACCOUNTS) and filing.day > accounts_day:
            found.add(Obstacle.LATE_ACCOUNTS)
    return found


def read_events(filings: Iterable[OfficialFiling], since: date) -> tuple[CompanyEvent, ...]:
    """Évènements déclarés depuis un jour, du plus récent au plus ancien, un par sorte.

    Une correction n'en est pas un : elle reprend, parfois des mois plus tard, un évènement déjà
    déclaré.

    Args:
        filings: Ses déclarations.
        since: Premier jour voulu.
    """
    found: dict[EventKind, CompanyEvent] = {}
    for filing in sorted(filings, key=lambda filing: filing.day, reverse=True):
        if filing.day < since or filing.form.endswith(_CORRECTION):
            continue
        for item in filing.items:
            kind = _EVENTS.get(item)
            # Un contrat remplacé le même jour, le plus souvent un crédit, n'est pas perdu.
            is_replaced = kind is EventKind.ENDED_CONTRACT and _NEW_CONTRACT in filing.items
            if kind is not None and not is_replaced:
                found.setdefault(kind, CompanyEvent(kind, filing.day, filing.source))
    return tuple(found.values())
