"""Comptes annuels des sociétés cotées en France, depuis le site officiel de l'État.

Source : info-financiere.gouv.fr (DILA), Licence Ouverte Etalab 2.0.
"""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlencode

from modules.portfolio.adapters.esef_reader import EsefError, read_esef
from modules.portfolio.entities.company_accounts import CompanyAccounts
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.use_cases.check_accounts import find_problems
from scripts.market_data.web import DownloadError, download

logger = logging.getLogger(__name__)

NOTICE = "Source : info-financiere.gouv.fr (DILA), Licence Ouverte Etalab 2.0."

_LIST_HOST = "www.info-financiere.gouv.fr"
_LIST_URL = f"https://{_LIST_HOST}/api/explore/v2.1/catalog/datasets/flux-amf-new-prod/records?"
_FILE_HOST = "fr.ftp.opendatasoft.com"
_REPORT_KINDS = ("Rapports financiers et d'audit annuels", "Document de référence")
_READABLE_SUFFIXES = (".zip", ".xbri", ".xhtml")
_PAGE_SIZE = 100
_MAX_LIST_BYTES = 5_000_000
_MAX_REPORT_BYTES = 200_000_000
_DOWNLOADS_AT_ONCE = 4

_ISIN = "identificationsociete_iso_cd_isi"
_NAME = "identificationsociete_iso_nom_soc"
_PUBLISHED = "informationdeposee_inf_dat_emt"
_KIND = "sous_type_d_information"
_URL = "url_de_recuperation"


@dataclass(frozen=True)
class Filing:
    """Rapport annuel déposé par une société."""

    isin: str
    name: str
    published: date
    url: str


@dataclass(frozen=True)
class CompanyReport:
    """Comptes lus et contrôlés, avec le rapport d'où ils viennent."""

    filing: Filing
    accounts: CompanyAccounts


def list_filings(since: date) -> list[Filing]:
    """Rapports annuels lisibles par un programme, du plus récent au plus ancien.

    Args:
        since: Premier jour de publication à regarder.

    Raises:
        DownloadError: Le site ne répond pas.
        ValueError: Sa réponse n'a pas le format attendu.
    """
    kinds = " or ".join(f'{_KIND}="{kind}"' for kind in _REPORT_KINDS)
    question = {
        "select": ",".join((_ISIN, _NAME, _PUBLISHED, _URL)),
        "where": f"{_PUBLISHED}>=date'{since.isoformat()}' and ({kinds})",
        "order_by": f"{_PUBLISHED} desc",
        "limit": _PAGE_SIZE,
    }
    filings: list[Filing] = []
    offset, total = 0, 1
    while offset < total:
        url = _LIST_URL + urlencode({**question, "offset": offset})
        page = json.load(download(url, _LIST_HOST, _MAX_LIST_BYTES))
        if not isinstance(page, dict) or not isinstance(page.get("results"), list):
            raise ValueError("liste des rapports illisible")
        total = int(page.get("total_count", 0))
        filings += [filing for row in page["results"] if (filing := _filing(row))]
        offset += _PAGE_SIZE
    return filings


def _filing(row: dict[str, Any]) -> Filing | None:
    """Rapport décrit par une ligne, ou `None` s'il est inutilisable (PDF, code absent...)."""
    isin, url = str(row.get(_ISIN) or ""), str(row.get(_URL) or "")
    if not is_valid_isin(isin) or not url.lower().endswith(_READABLE_SUFFIXES):
        return None
    published = date.fromisoformat(str(row.get(_PUBLISHED))[:10])
    return Filing(isin, str(row.get(_NAME) or "").strip(), published, url)


def read_companies(filings: list[Filing], today: date) -> list[CompanyReport]:
    """Lit le meilleur rapport de chaque société : le plus récent dont les comptes tiennent.

    Args:
        filings: Rapports, du plus récent au plus ancien.
        today: Date du jour, pour le contrôle des exercices.
    """
    by_company: dict[str, list[Filing]] = {}
    for filing in filings:
        by_company.setdefault(filing.isin, []).append(filing)
    with ThreadPoolExecutor(_DOWNLOADS_AT_ONCE, thread_name_prefix="filing") as executor:
        reports = executor.map(lambda group: _read_company(group, today), by_company.values())
        return [report for report in reports if report is not None]


def _read_company(filings: list[Filing], today: date) -> CompanyReport | None:
    for filing in filings:
        try:
            accounts = read_esef(download(filing.url, _FILE_HOST, _MAX_REPORT_BYTES))
        except (DownloadError, EsefError) as error:
            logger.warning("%s, rapport du %s ignoré : %s", filing.name, filing.published, error)
            continue
        if problems := find_problems(accounts, today):
            logger.warning("%s refusé : %s", filing.name, " ; ".join(problems))
            continue
        return CompanyReport(filing, accounts)
    return None
