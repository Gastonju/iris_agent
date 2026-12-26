"""Comptes annuels des sociétés cotées en France, depuis le site officiel de l'État.

Source : info-financiere.gouv.fr (DILA), Licence Ouverte Etalab 2.0.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Collection
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlencode

from modules.portfolio.adapters.report_reader import ReportError, read_report
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.use_cases.check_accounts import find_problems, without_wrong_signs
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import DownloadError, download

logger = logging.getLogger(__name__)

NOTICE = "Source : info-financiere.gouv.fr (DILA), Licence Ouverte Etalab 2.0."

_LIST_HOST = "www.info-financiere.gouv.fr"
_LIST_URL = f"https://{_LIST_HOST}/api/explore/v2.1/catalog/datasets/flux-amf-new-prod/records?"
FILE_HOST = "fr.ftp.opendatasoft.com"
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


def read_companies(
    filings: list[Filing], today: date, known_sources: Collection[str], report: SourceReport
) -> list[CompanyReport]:
    """Lit le meilleur rapport de chaque société : le plus récent dont les comptes tiennent.

    Args:
        filings: Rapports, du plus récent au plus ancien.
        today: Date du jour, pour le contrôle des exercices.
        known_sources: Rapports déjà publiés les nuits passées, à ne pas relire.
        report: Compte rendu à remplir.
    """
    by_company: dict[str, list[Filing]] = {}
    for filing in filings:
        by_company.setdefault(filing.isin, []).append(filing)
    with ThreadPoolExecutor(_DOWNLOADS_AT_ONCE, thread_name_prefix="filing") as executor:
        found = executor.map(
            lambda group: _read_company(group, today, known_sources, report),
            by_company.values(),
        )
        companies = [company for company in found if company is not None]
    report.measure(
        filings=len(filings),
        companies_expected=len(by_company),
        companies_already_known=sum(
            any(filing.url in known_sources for filing in group) for group in by_company.values()
        ),
        companies_extracted=len(companies),
    )
    return companies


def _read_company(
    filings: list[Filing], today: date, known_sources: Collection[str], report: SourceReport
) -> CompanyReport | None:
    """Lit les rapports d'une société jusqu'au premier qui convient, ou qui est déjà publié."""
    for filing in filings:
        if filing.url in known_sources:
            return None
        try:
            report_file = download(filing.url, FILE_HOST, _MAX_REPORT_BYTES)
            accounts = without_wrong_signs(read_report(report_file))
        except (DownloadError, ReportError) as error:
            logger.warning("%s, rapport du %s ignoré : %s", filing.name, filing.published, error)
            report.reject(filing.isin, f"rapport du {filing.published} : {error}")
            continue
        if problems := find_problems(accounts, today):
            logger.warning("%s refusé : %s", filing.name, " ; ".join(problems))
            report.reject(filing.isin, f"rapport du {filing.published} : {' ; '.join(problems)}")
            continue
        return CompanyReport(filing.isin, filing.name, filing.published, filing.url, accounts)
    return None
