"""Comptes annuels des sociétés cotées aux États-Unis, groupes étrangers compris.

Source : la SEC, le gendarme de la bourse américaine. Un seul fichier par nuit contient les
chiffres étiquetés de presque toutes les sociétés. Des centaines de rapports, surtout
étrangers, y manquent : ils sont repérés dans le registre des dépôts, puis lus un par un.
"""

from __future__ import annotations

import gzip
import json
import logging
import re
import zipfile
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import IO, Any

from modules.portfolio.adapters.report_reader import ReportError, read_report
from modules.portfolio.entities.accounting_standard import IFRS, US_GAAP, AccountingStandard
from modules.portfolio.entities.company_accounts import CompanyAccounts
from modules.portfolio.use_cases.build_accounts import TaggedAmount, build_accounts
from modules.portfolio.use_cases.check_accounts import find_problems
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.web import DownloadError, download

logger = logging.getLogger(__name__)

NOTICE = "Source: U.S. Securities and Exchange Commission (EDGAR)."

_HOST = "www.sec.gov"
_ARCHIVES = f"https://{_HOST}/Archives/edgar"
_LIST_URL = f"https://{_HOST}/files/company_tickers_exchange.json"
_ACCOUNTS_URL = f"{_ARCHIVES}/daily-index/xbrl/companyfacts.zip"
_REGISTER_URL = f"{_ARCHIVES}/full-index/{{year}}/QTR{{quarter}}/master.gz"
_MAX_LIST_BYTES = 20_000_000
_MAX_ARCHIVE_BYTES = 5_000_000_000
_MAX_COMPANY_BYTES = 200_000_000
_MAX_REPORT_BYTES = 200_000_000

_ANNUAL_FORMS = {"10-K", "10-KT", "20-F", "20-FT", "40-F"}
_AMENDED = "/A"
_STANDARDS: dict[str, AccountingStandard] = {"us-gaap": US_GAAP, "ifrs-full": IFRS}
# Dernière clôture trop ancienne : la société ne publie plus.
_DEAD_DAYS = 800
# Un rapport par an : au-delà, le registre n'apprend plus rien.
_REGISTER_DAYS = 400
# Un rapport tout neuf arrive souvent dans le grand fichier un ou deux jours plus tard.
_USUAL_DELAY_DAYS = 3
_REPORT_PATH = re.compile(r"edgar/data/\d+/(\d{10}-\d\d-\d{6})\.txt")
_FIGURES_FILE = re.compile(r"[\w.-]+_htm\.xml")


@dataclass(frozen=True)
class Deposit:
    """Rapport annuel déposé à la SEC, reconnu par son numéro."""

    cik: int
    name: str
    number: str
    published: date

    @property
    def folder(self) -> str:
        """Dossier du rapport sur le site de la SEC."""
        return f"{_ARCHIVES}/data/{self.cik}/{self.number.replace('-', '')}"

    @property
    def page(self) -> str:
        """Page lisible par tous, avec tous les documents du rapport."""
        return f"{self.folder}/{self.number}-index.htm"


def download_accounts(
    contact: str, today: date, known_pages: Collection[str]
) -> list[CompanyReport]:
    """Lit les comptes de toutes les sociétés cotées aux États-Unis.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        today: Date du jour, pour le contrôle des exercices.
        known_pages: Rapports déjà publiés les nuits passées, à ne pas relire un par un.

    Raises:
        DownloadError: La SEC ne répond pas ou refuse.
        ValueError: Un de ses fichiers n'a pas le format attendu.
    """
    companies = read_company_list(json.load(download(_LIST_URL, _HOST, _MAX_LIST_BYTES, contact)))
    with download(_ACCOUNTS_URL, _HOST, _MAX_ARCHIVE_BYTES, contact) as archive:
        reports, seen = read_companies(archive, companies, today)
    logger.info("SEC : %d sociétés lues dans le grand fichier", len(reports))
    missing = [
        deposit
        for deposit in _latest_deposits(contact, companies, today)
        if deposit.number not in seen and deposit.page not in known_pages
    ]
    found = [r for d in missing if (r := _read_deposit(d, companies[d.cik], contact, today))]
    logger.info("SEC : %d rapports lus à part, sur %d manquants", len(found), len(missing))
    return reports + found


def read_company_list(content: Any) -> dict[int, tuple[str, ...]]:
    """Codes en bourse de chaque société, par numéro de la SEC (CIK).

    Args:
        content: Liste officielle, un tableau avec le nom des colonnes à part.

    Raises:
        ValueError: Le tableau n'a pas les colonnes attendues.
    """
    try:
        cik, ticker = content["fields"].index("cik"), content["fields"].index("ticker")
        tickers: dict[int, tuple[str, ...]] = defaultdict(tuple)
        for row in content["data"]:
            tickers[int(row[cik])] += (str(row[ticker]),)
    except (KeyError, TypeError, IndexError) as error:
        raise ValueError("liste des sociétés américaines illisible") from error
    return dict(tickers)


def read_companies(
    archive: IO[bytes], companies: Mapping[int, tuple[str, ...]], today: date
) -> tuple[list[CompanyReport], set[str]]:
    """Lit les comptes de chaque société cotée présente dans le grand fichier.

    Args:
        archive: Fichier zip de la SEC, une page de chiffres par société.
        companies: Codes en bourse par numéro de la SEC.
        today: Date du jour, pour le contrôle des exercices.

    Returns:
        Les comptes, puis le numéro de tous les rapports annuels vus, même refusés.

    Raises:
        ValueError: L'archive est abîmée.
    """
    reports: list[CompanyReport] = []
    seen: set[str] = set()
    try:
        with zipfile.ZipFile(archive) as files:
            names = set(files.namelist())
            for cik, tickers in companies.items():
                name = f"CIK{cik:010d}.json"
                if name not in names or files.getinfo(name).file_size > _MAX_COMPANY_BYTES:
                    continue
                try:
                    company = json.loads(files.read(name))
                    # Une société sans aucun chiffre n'a pas de rubrique `facts`.
                    deposits = _annual_deposits(cik, company.get("facts", {}), company)
                except (KeyError, TypeError, ValueError, AttributeError) as error:
                    logger.warning("Société %d illisible : %s", cik, type(error).__name__)
                    continue
                seen |= {deposit.number for deposit, _ in deposits}
                if report := _best_report(deposits, tickers, today):
                    reports.append(report)
    except zipfile.BadZipFile as error:
        raise ValueError("archive de la SEC abîmée") from error
    return reports, seen


def _annual_deposits(
    cik: int, facts: Mapping[str, Any], company: Mapping[str, Any]
) -> list[tuple[Deposit, CompanyAccounts | None]]:
    """Comptes de chaque rapport annuel d'une société, `None` sans exercice reconnaissable."""
    deposits = []
    for norm, standard in _STANDARDS.items():
        tagged = facts.get(norm, {})
        amounts: dict[tuple[str, str], list[TaggedAmount]] = defaultdict(list)
        for tag in standard.tags & tagged.keys():
            for unit, rows in tagged[tag]["units"].items():
                for row in rows:
                    if row["form"].removesuffix(_AMENDED) in _ANNUAL_FORMS:
                        amounts[row["accn"], row["filed"]].append(_tagged_amount(tag, unit, row))
        for (number, filed), found in amounts.items():
            deposit = Deposit(cik, str(company["entityName"]), number, date.fromisoformat(filed))
            deposits.append((deposit, build_accounts(found, standard)))
    return deposits


def _tagged_amount(tag: str, unit: str, row: Mapping[str, Any]) -> TaggedAmount:
    start = date.fromisoformat(row["start"]) if "start" in row else None
    # Bénéfice par action : la devise d'abord, les actions ensuite.
    currency = unit.partition("/")[0]
    return TaggedAmount(tag, currency, start, date.fromisoformat(row["end"]), float(row["val"]))


def _best_report(
    deposits: list[tuple[Deposit, CompanyAccounts | None]],
    tickers: tuple[str, ...],
    today: date,
) -> CompanyReport | None:
    """Rapport le plus récent dont les comptes tiennent, ou `None`."""
    usable = [(accounts, deposit) for deposit, accounts in deposits if accounts]
    # Un rapport corrigé peut sortir après celui de l'exercice suivant : l'exercice d'abord.
    usable.sort(key=lambda pair: (pair[0].years[0].end, pair[1].published), reverse=True)
    for accounts, deposit in usable:
        if report := _checked_report(deposit, accounts, tickers, today):
            return report
    return None


def _checked_report(
    deposit: Deposit, accounts: CompanyAccounts, tickers: tuple[str, ...], today: date
) -> CompanyReport | None:
    problems = find_problems(accounts, today)
    if (today - accounts.years[0].end).days > _DEAD_DAYS:
        problems.append("trop ancien")
    if problems:
        logger.debug("%s refusé : %s", deposit.name, " ; ".join(problems))
        return None
    return CompanyReport(
        str(deposit.cik), deposit.name.strip(), deposit.published, deposit.page, accounts, tickers
    )


def _latest_deposits(contact: str, companies: Collection[int], today: date) -> Iterator[Deposit]:
    """Dernier rapport annuel de chaque société, d'après le registre des dépôts."""
    since, until = today - timedelta(_REGISTER_DAYS), today - timedelta(_USUAL_DELAY_DAYS)
    latest: dict[int, Deposit] = {}
    year, quarter = since.year, (since.month + 2) // 3
    while (year, quarter) <= (until.year, (until.month + 2) // 3):
        url = _REGISTER_URL.format(year=year, quarter=quarter)
        register = download(url, _HOST, _MAX_LIST_BYTES, contact)
        try:
            text = gzip.decompress(register.read()).decode("latin-1")
        except (OSError, EOFError) as error:
            raise ValueError("registre de la SEC illisible") from error
        for deposit in _read_register(text):
            known = latest.get(deposit.cik)
            if (
                deposit.cik in companies
                and since <= deposit.published <= until
                and (known is None or deposit.published >= known.published)
            ):
                latest[deposit.cik] = deposit
        year, quarter = (year + 1, 1) if quarter == 4 else (year, quarter + 1)
    yield from latest.values()


def _read_register(text: str) -> Iterator[Deposit]:
    """Rapports annuels d'un trimestre : une ligne par dépôt, cinq colonnes."""
    for line in text.splitlines():
        columns = line.split("|")
        if len(columns) != 5 or columns[2] not in _ANNUAL_FORMS:
            continue
        cik, name, _, filed, path = columns
        if place := _REPORT_PATH.fullmatch(path):
            yield Deposit(int(cik), name, place[1], date.fromisoformat(filed))


def _read_deposit(
    deposit: Deposit, tickers: tuple[str, ...], contact: str, today: date
) -> CompanyReport | None:
    """Lit un rapport à part, dans le fichier de chiffres que la SEC en a tiré.

    Un rapport à la fois : la SEC refuse au-delà de dix demandes par seconde.
    """
    try:
        listing = json.load(
            download(f"{deposit.folder}/index.json", _HOST, _MAX_LIST_BYTES, contact)
        )
        names = [str(item["name"]) for item in listing["directory"]["item"]]
        figures = next((name for name in names if _FIGURES_FILE.fullmatch(name)), None)
        if figures is None:
            logger.debug("%s : aucun chiffre étiqueté", deposit.name)
            return None
        url = f"{deposit.folder}/{figures}"
        with download(url, _HOST, _MAX_REPORT_BYTES, contact) as content:
            accounts = read_report(content)
    except (DownloadError, ReportError, KeyError, TypeError, ValueError) as error:
        logger.debug("%s, rapport du %s ignoré : %s", deposit.name, deposit.published, error)
        return None
    return _checked_report(deposit, accounts, tickers, today)
