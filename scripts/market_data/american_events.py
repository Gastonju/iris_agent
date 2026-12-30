"""Évènements et retards de comptes que des sociétés américaines ont déclarés à la SEC.

La SEC donne pour chaque société la liste datée de ses dépôts, avec les rubriques de chacun : une
demande par société suffit, et toute l'année écoulée y est. Aucun document n'est ouvert.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Collection, Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from modules.portfolio.adapters.published_filings import (
    FILING_HISTORY,
    read_filings,
    write_filings,
)
from modules.portfolio.entities.official_filing import FilingList, OfficialFiling
from scripts.market_data.datasets import AMERICAN_EVENTS
from scripts.market_data.publish import read_json, write_json
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sec import MAX_LIST_BYTES, Deposit
from scripts.market_data.web import DownloadError, download

logger = logging.getLogger(__name__)

HOST = "data.sec.gov"
_LIST_URL = f"https://{HOST}/submissions/CIK{{:010d}}.json"
_COLUMNS = ("form", "filingDate", "items", "accessionNumber")
_EVENT_FORMS = ("8-K", "8-K/A")
_LATE_ACCOUNTS = "NT 10-"
# Au-delà, un évènement récent manquerait sans que rien ne le dise : mieux vaut « pas lu ».
_OLDEST_READING = timedelta(days=7)
# Quelques listes illisibles ne comptent pas ; au-delà, c'est la SEC qui ne répond plus.
_MAX_MISSED = 5


def update_events(
    contact: str, directory: Path, today: date, companies: Collection[str], report: SourceReport
) -> dict[str, tuple[OfficialFiling, ...]]:
    """Lit les déclarations de ces sociétés, et complète le fichier des nuits précédentes.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        directory: Fichiers de cette nuit et des précédentes.
        today: Jour en cours.
        companies: Numéro à la SEC des sociétés à lire.
        report: Compte rendu à remplir. Une panne y est notée, sans erreur.

    Returns:
        Les déclarations de chaque société, celles de cette nuit ou, à défaut, d'une nuit récente.
        Une société absente n'a pas été lue.
    """
    path = directory / AMERICAN_EVENTS.file_name()
    known = _recent(path, today)
    missed: list[str] = []
    for company in sorted(companies, key=int):
        try:
            address = _LIST_URL.format(int(company))
            content = json.load(download(address, HOST, MAX_LIST_BYTES, contact))
            known[company] = FilingList(today, list_filings(content, int(company), today))
        except (DownloadError, RecursionError, ValueError) as error:
            missed.append(f"société {company} : {error}")
            if len(missed) > _MAX_MISSED:
                break
    read = sum(found.read_on == today for found in known.values())
    if companies and not read:
        report.fail(missed[-1])
    elif missed:
        report.miss(f"{len(missed)} listes illisibles, dont {missed[0]}")
    report.measure(companies_expected=len(companies), companies_read=read)
    if known:
        write_json(path, write_filings(known))
    return {company: found.filings for company, found in known.items()}


def list_filings(content: Any, company: int, today: date) -> tuple[OfficialFiling, ...]:
    """Évènements et retards de l'année écoulée, dans la liste que donne la SEC.

    Args:
        content: Réponse de la SEC, un tableau rangé par colonnes.
        company: Numéro de la société demandée.
        today: Jour en cours.

    Raises:
        ValueError: La liste n'a pas la forme attendue, ou parle d'une autre société.
    """
    try:
        if int(content["cik"]) != company:
            raise ValueError("autre société")
        recent: Mapping[str, list[str]] = content["filings"]["recent"]
        rows = [*zip(*(recent[name] for name in _COLUMNS), strict=True)]
        found = []
        for form, filed, items, number in rows:
            day = date.fromisoformat(filed)
            is_wanted = form in _EVENT_FORMS or form.startswith(_LATE_ACCOUNTS)
            if is_wanted and today - FILING_HISTORY <= day:
                page = Deposit(company, "", number, day).page
                said = tuple(item for item in items.split(",") if item)
                found.append(OfficialFiling(day, form, said, page))
    except (AttributeError, KeyError, OverflowError, TypeError, ValueError) as error:
        # Ce message est publié : il ne cite jamais ce qui a été reçu.
        raise ValueError("liste illisible, ou d'une autre société") from error
    filings = tuple(found)
    # Une seule ligne impossible ferait refuser le fichier de toutes les sociétés.
    read_filings(write_filings({str(company): FilingList(today, filings)}), today)
    return filings


def _recent(path: Path, today: date) -> dict[str, FilingList]:
    """Ce que les nuits précédentes ont lu, sauf ce qui est devenu trop vieux."""
    try:
        known = read_filings(read_json(path), today)
    except ValueError as error:
        logger.warning("déclarations de la veille illisibles, tout est relu : %s", error)
        return {}
    return {
        company: found
        for company, found in known.items()
        if today - found.read_on <= _OLDEST_READING
    }
