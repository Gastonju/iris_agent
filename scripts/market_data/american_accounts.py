"""Comptes des sociétés cotées aux États-Unis, groupes étrangers compris.

Source : la SEC, le gendarme de la bourse américaine. Un seul fichier par nuit contient les
chiffres étiquetés de presque toutes les sociétés. Des centaines de rapports, surtout
étrangers, y manquent : ils sont repérés dans le registre des dépôts, puis lus un par un.
Ceux des sociétés américaines, du trimestre ou de l'année, complètent la page de leur société :
voir `american_missing_reports`.
"""

from __future__ import annotations

import gzip
import json
import logging
import zipfile
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import IO, Any

from modules.portfolio.adapters.report_reader import ReportError, read_report
from modules.portfolio.entities.accounting_standard import IFRS, US_GAAP, AccountingStandard
from modules.portfolio.entities.company_accounts import CompanyAccounts, FiledAccounts, Filing
from modules.portfolio.use_cases.build_accounts import TaggedAmount, build_accounts
from modules.portfolio.use_cases.check_accounts import find_problems
from modules.portfolio.use_cases.extend_history import extend_history
from modules.portfolio.use_cases.find_splits import SplitEvidence
from scripts.market_data.american_missing_reports import (
    AMERICAN_FORMS,
    MissingFigure,
    MissingReports,
)
from scripts.market_data.american_quarters import read_quarters
from scripts.market_data.american_splits import read_split_evidence
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sec import (
    ARCHIVES,
    HOST,
    MAX_LIST_BYTES,
    NEW_REGISTER_DAYS,
    Deposit,
    download_figures,
    read_register,
    tagged_amount,
    tidy_name,
)
from scripts.market_data.share_counts import drop_contradicted_counts
from scripts.market_data.web import DAMAGED_ARCHIVE, DownloadError, download

logger = logging.getLogger(__name__)

_ACCOUNTS_URL = f"{ARCHIVES}/daily-index/xbrl/companyfacts.zip"
_REGISTER_URL = f"{ARCHIVES}/full-index/{{year}}/QTR{{quarter}}/master.gz"
_MAX_ARCHIVE_BYTES = 5_000_000_000
_MAX_COMPANY_BYTES = 200_000_000

_ANNUAL_FORMS = {"10-K", "10-KT", "20-F", "20-FT", "40-F"}
_AMENDED = "/A"
_STANDARDS: dict[str, AccountingStandard] = {"us-gaap": US_GAAP, "ifrs-full": IFRS}
# Dernière clôture trop ancienne : la société ne publie plus.
_DEAD_DAYS = 800
# Un exercice et trois mois pour le publier : au-delà, le rapport suivant est en retard.
_OUTDATED_DAYS = 460
# Un rapport par an : au-delà, le registre n'apprend plus rien.
_REGISTER_DAYS = 400
# Un rapport tout neuf arrive souvent dans le grand fichier un ou deux jours plus tard.
_USUAL_DELAY_DAYS = 3


@dataclass
class AmericanAccounts:
    """Ce que les rapports déposés à la SEC apprennent.

    Attributes:
        years: Comptes par exercice.
        quarters: Comptes par trimestre.
        splits: De quoi reconnaître une division d'actions, par numéro de la SEC.
        seen: Numéro de tous les rapports annuels vus, même refusés.
        missing_reports: Chiffres des rapports américains lus à part, cette nuit ou avant. À
            redonner la nuit suivante, pour ne pas les relire.
        of_others: Adresse des rapports déposés au nom d'une société avec les comptes d'une autre.
    """

    years: list[CompanyReport] = field(default_factory=list)
    quarters: list[CompanyReport] = field(default_factory=list)
    splits: dict[int, SplitEvidence] = field(default_factory=dict)
    seen: set[str] = field(default_factory=set)
    missing_reports: list[MissingFigure] = field(default_factory=list)
    of_others: set[str] = field(default_factory=set)


def download_accounts(
    contact: str,
    companies: Mapping[int, tuple[str, ...]],
    today: date,
    known_pages: Collection[str],
    report: SourceReport,
    known_reports: Iterable[MissingFigure] = (),
) -> AmericanAccounts:
    """Lit les comptes de toutes les sociétés cotées aux États-Unis.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        companies: Codes en bourse par numéro de la SEC.
        today: Date du jour, pour le contrôle des exercices.
        known_pages: Rapports déjà publiés les nuits passées, à ne pas relire un par un.
        report: Compte rendu à remplir.
        known_reports: Chiffres des rapports américains lus à part les nuits passées.

    Raises:
        DownloadError: La SEC ne répond pas ou refuse.
        ValueError: Un de ses fichiers n'a pas le format attendu.
    """
    deposits = _recent_deposits(contact, companies, today)
    reports = MissingReports(contact, deposits, known_reports)
    with download(_ACCOUNTS_URL, HOST, _MAX_ARCHIVE_BYTES, contact) as archive:
        accounts = read_companies(archive, companies, today, report, reports)
    accounts.missing_reports, accounts.of_others = reports.figures, reports.of_others
    logger.info("SEC : %d sociétés lues", len(accounts.years))
    latest = {deposit.cik: deposit for deposit in deposits if deposit.form in _ANNUAL_FORMS}
    missing = [
        deposit
        for deposit in latest.values()
        if deposit.number not in accounts.seen
        and deposit.page not in known_pages
        # `MissingReports` lit ceux-là, et lui regarde de quelle société sont les comptes.
        and deposit.form not in AMERICAN_FORMS
    ]
    found = [
        company
        for deposit in missing
        if (company := _read_deposit(deposit, companies[deposit.cik], contact, today, report))
    ]
    logger.info("SEC : %d rapports lus à part, sur %d manquants", len(found), len(missing))
    accounts.years += found
    # Un rapport lu à part peut remplacer celui que le grand fichier a fait refuser.
    for company in accounts.years:
        report.rejected.pop(company.company, None)
    report.measure(
        annual_extracted=len({company.company for company in accounts.years}),
        annual_outdated=sum(
            (today - company.accounts.periods[0].end).days > _OUTDATED_DAYS
            for company in accounts.years
        ),
        quarterly_extracted=len(accounts.quarters),
        read_one_by_one=len(found),
        read_one_by_one_expected=len(missing),
        missing_reports_read=reports.read,
        missing_reports_expected=reports.expected,
    )
    if reports.missed:
        number, reason = next(iter(reports.missed.items()))
        count = len(reports.missed)
        report.miss(f"{count} rapports américains non lus, dont {number} : {reason}")
    return accounts


def read_companies(
    archive: IO[bytes],
    companies: Mapping[int, tuple[str, ...]],
    today: date,
    report: SourceReport,
    reports: MissingReports | None = None,
) -> AmericanAccounts:
    """Lit les comptes de chaque société cotée présente dans le grand fichier.

    Args:
        archive: Fichier zip de la SEC, une page de chiffres par société.
        companies: Codes en bourse par numéro de la SEC.
        today: Date du jour, pour le contrôle des exercices.
        report: Compte rendu à remplir.
        reports: De quoi compléter chaque page avec les rapports qui lui manquent.

    Raises:
        ValueError: L'archive est abîmée.
    """
    accounts = AmericanAccounts()
    processed = 0
    not_in_file: list[str] = []
    without_annual: list[str] = []
    without_quarterly: list[str] = []
    try:
        with zipfile.ZipFile(archive) as files:
            names = set(files.namelist())
            for cik, tickers in companies.items():
                name = f"CIK{cik:010d}.json"
                if name not in names or files.getinfo(name).file_size > _MAX_COMPANY_BYTES:
                    not_in_file.append(str(cik))
                    continue
                processed += 1
                try:
                    page = files.read(name)
                    company = json.loads(page)
                    if reports:
                        reports.complete(cik, company, page)
                    drop_contradicted_counts(company)
                    # Une société sans aucun chiffre n'a pas de rubrique `facts`.
                    deposits = _annual_deposits(cik, company.get("facts", {}), company)
                    latest = read_quarters(cik, company, tickers, today)
                    accounts.splits[cik] = read_split_evidence(company)
                except (KeyError, TypeError, ValueError, AttributeError) as error:
                    logger.warning("Société %d illisible : %s", cik, type(error).__name__)
                    report.reject(str(cik), f"page illisible ({type(error).__name__})")
                    continue
                accounts.seen |= {deposit.number for deposit, _ in deposits}
                if not deposits:
                    without_annual.append(str(cik))
                if best := _best_report(deposits, tickers, today, report):
                    accounts.years.append(best)
                if latest:
                    accounts.quarters.append(latest)
                else:
                    without_quarterly.append(str(cik))
    except DAMAGED_ARCHIVE as error:
        raise ValueError("archive de la SEC abîmée") from error
    report.measure(
        companies_expected=len(companies),
        companies_processed=processed,
        companies_without_annual_report=len(without_annual),
        companies_without_quarterly_report=len(without_quarterly),
    )
    report.absent.update(
        not_in_sec_file=not_in_file,
        without_annual_report=without_annual,
        without_quarterly_report=without_quarterly,
    )
    return accounts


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
                    if row["form"].removesuffix(_AMENDED) in _ANNUAL_FORMS and (
                        amount := tagged_amount(tag, unit, row)
                    ):
                        amounts[row["accn"], row["filed"]].append(amount)
        for (number, filed), found in amounts.items():
            name = tidy_name(str(company["entityName"]))
            deposit = Deposit(cik, name, number, date.fromisoformat(filed))
            deposits.append((deposit, build_accounts(found, standard)))
    return deposits


def _best_report(
    deposits: list[tuple[Deposit, CompanyAccounts | None]],
    tickers: tuple[str, ...],
    today: date,
    report: SourceReport,
) -> CompanyReport | None:
    """Rapport le plus récent dont les comptes tiennent, complété par les précédents, ou `None`."""
    usable = [(accounts, deposit) for deposit, accounts in deposits if accounts]
    # Un rapport corrigé peut sortir après celui de l'exercice suivant : l'exercice d'abord.
    usable.sort(key=lambda pair: (pair[0].periods[0].end, pair[1].published), reverse=True)
    reasons = []
    for rank, (accounts, deposit) in enumerate(usable):
        if not (problems := _problems(accounts, today)):
            older = (
                FiledAccounts(before, Filing(earlier.published, earlier.page))
                for before, earlier in usable[rank + 1 :]
                if before.periods[0].end <= earlier.published <= deposit.published
                and not find_problems(before, today)
            )
            linked = extend_history(accounts, older)
            while find_problems(linked, today):
                # Un exercice ancien, privé d'un chiffre, peut ne plus se tenir.
                linked = replace(linked, periods=linked.periods[:-1])
            return _company_report(deposit, linked, tickers)
        reasons.append(" ; ".join(problems))
    if deposits:
        # La raison qui compte est celle du rapport le plus récent.
        report.reject(str(deposits[0][0].cik), (reasons or ["aucun exercice reconnu"])[0])
    return None


def _problems(accounts: CompanyAccounts, today: date) -> list[str]:
    problems = find_problems(accounts, today)
    if (today - accounts.periods[0].end).days > _DEAD_DAYS:
        problems.append("trop ancien")
    return problems


def _company_report(
    deposit: Deposit, accounts: CompanyAccounts, tickers: tuple[str, ...]
) -> CompanyReport:
    return CompanyReport(
        str(deposit.cik), deposit.name, deposit.published, deposit.page, accounts, tickers
    )


def _recent_deposits(contact: str, companies: Collection[int], today: date) -> list[Deposit]:
    """Rapports des sociétés cotées d'après le registre des dépôts, du plus ancien au dernier."""
    since, until = today - timedelta(_REGISTER_DAYS), today - timedelta(_USUAL_DELAY_DAYS)
    newest = today - timedelta(NEW_REGISTER_DAYS)
    deposits: list[Deposit] = []
    year, quarter = since.year, (since.month + 2) // 3
    while (year, quarter) <= (newest.year, (newest.month + 2) // 3):
        url = _REGISTER_URL.format(year=year, quarter=quarter)
        register = download(url, HOST, MAX_LIST_BYTES, contact)
        try:
            text = gzip.decompress(register.read()).decode("latin-1")
        except DAMAGED_ARCHIVE as error:
            raise ValueError("registre de la SEC illisible") from error
        deposits += (
            deposit
            for deposit in read_register(text, AMERICAN_FORMS | _ANNUAL_FORMS)
            if deposit.cik in companies and since <= deposit.published <= until
        )
        year, quarter = (year + 1, 1) if quarter == 4 else (year, quarter + 1)
    return sorted(deposits, key=lambda deposit: deposit.published)


def _read_deposit(
    deposit: Deposit,
    tickers: tuple[str, ...],
    contact: str,
    today: date,
    report: SourceReport,
) -> CompanyReport | None:
    """Lit un rapport à part, dans le fichier de chiffres que la SEC en a tiré.

    Un rapport à la fois : la SEC refuse au-delà de dix demandes par seconde.
    """
    try:
        figures = download_figures(deposit, contact)
        if figures is None:
            report.reject(str(deposit.cik), "aucun chiffre étiqueté")
            return None
        with figures:
            accounts = read_report(figures)
    except (DownloadError, ReportError, ValueError) as error:
        report.reject(str(deposit.cik), f"rapport du {deposit.published} : {error}")
        return None
    if problems := _problems(accounts, today):
        report.reject(str(deposit.cik), " ; ".join(problems))
        return None
    return _company_report(deposit, accounts, tickers)
