"""Levées de fonds de sociétés qui ne sont pas en bourse, déclarées à la SEC.

Vendre des actions sans passer par la bourse oblige à une courte déclaration, le formulaire D. La
SEC en publie toutes les réponses chaque trimestre. Elles disent qui a reçu combien, et presque
jamais les ventes ni la valeur de la société : rien de cela n'est donc montré.
"""

from __future__ import annotations

import csv
import io
import math
import re
import zipfile
import zlib
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import IO

from modules.portfolio.entities.young_company import Field, PrivateCompany
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sec import HOST, MAX_LIST_BYTES, Deposit
from scripts.market_data.web import download

_PAGE_URL = f"https://{HOST}/data-research/sec-markets-data/form-d-data-sets"
_LINK = re.compile(r'href="(/files/[\w/.-]*form-d-data-sets/(\d{4}q[1-4])_d\.zip)"')
# Une année entière : une société lève rarement plus d'une fois tous les douze mois.
_QUARTERS = 4
_MAX_ARCHIVE_BYTES = 50_000_000
_MAX_TABLE_BYTES = 200_000_000
_TABLES = ("FORMDSUBMISSION", "ISSUERS", "OFFERING")
_COLUMNS: Mapping[str, frozenset[str]] = {
    "FORMDSUBMISSION": frozenset({"ACCESSIONNUMBER", "FILE_NUM", "FILING_DATE", "TESTORLIVE"}),
    "ISSUERS": frozenset(
        {
            *("ACCESSIONNUMBER", "IS_PRIMARYISSUER_FLAG", "CIK", "ENTITYNAME", "ENTITYTYPE"),
            *("STATEORCOUNTRY", "STATEORCOUNTRYDESCRIPTION", "YEAROFINC_VALUE_ENTERED"),
        }
    ),
    "OFFERING": frozenset(
        {
            *("ACCESSIONNUMBER", "INDUSTRYGROUPTYPE", "ISEQUITYTYPE", "TOTALAMOUNTSOLD"),
            "ISBUSINESSCOMBINATIONTRANS",
        }
    ),
}
_DAMAGED = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError)
_YES = "true"
# En dollars, sur un an. En dessous, des milliers de très petites sociétés.
LEAST_RAISED = 10_000_000
# 931 sociétés le 26 décembre 2026, pour quatre trimestres.
_FEWEST_COMPANIES = 200
_CURRENCY = "USD"
_LONGEST_NAME = 150
_FIRST_YEAR = 1900

# Domaine que la société a coché. Les fonds, l'immobilier et la finance n'en sont pas.
_FIELDS: Mapping[str, Field] = {
    "Other Technology": Field.TECHNOLOGY,
    "Computers": Field.TECHNOLOGY,
    "Telecommunications": Field.TECHNOLOGY,
    "Biotechnology": Field.HEALTH,
    "Pharmaceuticals": Field.HEALTH,
    "Other Health Care": Field.HEALTH,
    "Other Energy": Field.ENERGY,
    "Energy Conservation": Field.ENERGY,
    "Electric Utilities": Field.ENERGY,
    "Environmental Services": Field.ENERGY,
    "Manufacturing": Field.INDUSTRY,
    "Airlines and Airports": Field.INDUSTRY,
    "Agriculture": Field.AGRICULTURE,
}
_COMPANY_TYPE = "Corporation"
_NOT_A_COMPANY = re.compile(r"\b(?:fund|reit|trust|spv)\b", re.I)
_AMERICAN_STATE = re.compile(r"[A-Z]{2}")
_AMERICAN = "United States"
# Noms de la SEC qui diffèrent de ceux des autres sources.
_COUNTRIES = {
    "KOREA, REPUBLIC OF": "South Korea",
    "TAIWAN, PROVINCE OF CHINA": "Taiwan",
    "RUSSIAN FEDERATION": "Russia",
    "VIET NAM": "Vietnam",
    "VIRGIN ISLANDS, BRITISH": "British Virgin Islands",
    "HONG KONG": "Hong Kong",
}


@dataclass(frozen=True)
class _Notice:
    """Une déclaration : l'état d'une vente d'actions à une date. `sale` la reconnaît."""

    sale: str
    deposit: Deposit
    country: str
    field: Field
    founded: int | None
    amount: float


@dataclass(frozen=True)
class Raises:
    """Levées de fonds d'une année, et le dernier jour qu'elles couvrent."""

    companies: tuple[PrivateCompany, ...]
    until: date


def read_raises(contact: str, reporting: Collection[int], report: SourceReport) -> Raises:
    """Lit les quatre derniers trimestres publiés.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        reporting: Sociétés qui publient déjà leurs comptes : elles sont en bourse, ou tout comme.
        report: Compte rendu à remplir.

    Raises:
        DownloadError: La SEC ne répond pas.
        ValueError: Un de ses fichiers n'a pas le format attendu, ou il en manque.
    """
    page = download(_PAGE_URL, HOST, MAX_LIST_BYTES, contact).read().decode("utf-8", "replace")
    links = {quarter: path for path, quarter in _LINK.findall(page)}
    wanted = sorted(links)[-_QUARTERS:]
    if len(wanted) < _QUARTERS:
        raise ValueError("page des levées de fonds de la SEC illisible")
    notices: list[_Notice] = []
    for quarter in wanted:
        url = f"https://{HOST}{links[quarter]}"
        with download(url, HOST, _MAX_ARCHIVE_BYTES, contact) as archive:
            notices += _read_quarter(archive)
    companies = _by_company(notice for notice in notices if notice.deposit.cik not in reporting)
    if len(companies) < _FEWEST_COMPANIES:
        raise ValueError(f"levées de fonds de {len(companies)} sociétés seulement")
    until = max(notice.deposit.published for notice in notices)
    report.measure(
        notices=len(notices), companies=len(companies), newest_quarter=wanted[-1], until=str(until)
    )
    return Raises(companies, until)


def _by_company(notices: Iterator[_Notice]) -> tuple[PrivateCompany, ...]:
    """Additionne les ventes de chaque société. Une déclaration corrigée remplace la première."""
    latest: dict[str, _Notice] = {}
    for notice in sorted(notices, key=lambda n: (n.deposit.published, n.deposit.number)):
        latest[notice.sale] = notice
    sales: dict[int, list[_Notice]] = defaultdict(list)
    for notice in latest.values():
        sales[notice.deposit.cik].append(notice)
    found = [company for made in sales.values() if (company := _company(made))]
    return tuple(sorted(found, key=lambda company: (-company.amount, company.name)))


def _company(sales: Sequence[_Notice]) -> PrivateCompany | None:
    raised = sum(notice.amount for notice in sales)
    if raised < LEAST_RAISED:
        return None
    last = max(sales, key=lambda notice: (notice.deposit.published, notice.deposit.number))
    return PrivateCompany(
        name=last.deposit.name,
        country=last.country,
        field=last.field,
        founded=last.founded,
        amount=raised,
        currency=_CURRENCY,
        day=last.deposit.published,
        page=last.deposit.page,
    )


def _read_quarter(archive: IO[bytes]) -> Iterator[_Notice]:
    """Déclarations utiles d'un trimestre.

    Raises:
        ValueError: Ce n'est pas l'archive attendue.
    """
    try:
        with zipfile.ZipFile(archive) as files:
            submissions, issuers, offerings = (_read_table(files, name) for name in _TABLES)
    except _DAMAGED as error:
        raise ValueError("archive des levées de fonds abîmée") from error
    submitted = {row["ACCESSIONNUMBER"]: row for row in submissions if row["TESTORLIVE"] == "LIVE"}
    issued = {
        row["ACCESSIONNUMBER"]: row for row in issuers if row["IS_PRIMARYISSUER_FLAG"] == "YES"
    }
    for offering in offerings:
        number = offering["ACCESSIONNUMBER"]
        if number in submitted and number in issued:
            notice = _read_notice(submitted[number], issued[number], offering)
            if notice:
                yield notice


def _read_table(files: zipfile.ZipFile, name: str) -> list[dict[str, str]]:
    path = next((p for p in files.namelist() if p.upper().endswith(f"{name}.TSV")), None)
    if path is None or files.getinfo(path).file_size > _MAX_TABLE_BYTES:
        raise ValueError(f"table {name} absente ou trop grosse")
    text = files.read(path).decode("utf-8", "replace")
    table = csv.DictReader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE)
    if not _COLUMNS[name] <= set(table.fieldnames or ()):
        raise ValueError(f"table {name} : colonnes inattendues")
    # Une ligne coupée laisse des cases sans valeur.
    return [{key: value or "" for key, value in row.items() if key} for row in table]


def _read_notice(
    submission: Mapping[str, str], issuer: Mapping[str, str], offering: Mapping[str, str]
) -> _Notice | None:
    """Une déclaration, ou `None` si ce n'est pas une société qui vend ses propres actions."""
    field, name = _FIELDS.get(offering["INDUSTRYGROUPTYPE"]), issuer["ENTITYNAME"].strip()
    is_wanted = (
        offering["ISEQUITYTYPE"] == _YES
        and offering["ISBUSINESSCOMBINATIONTRANS"] != _YES
        and issuer["ENTITYTYPE"] == _COMPANY_TYPE
        and 0 < len(name) <= _LONGEST_NAME
        and not _NOT_A_COMPANY.search(name)
    )
    if field is None or not is_wanted:
        return None
    try:
        filed = datetime.strptime(submission["FILING_DATE"], "%d-%b-%Y").date()
        cik, amount = int(issuer["CIK"]), float(offering["TOTALAMOUNTSOLD"] or 0)
    except ValueError:
        return None
    if not 0 <= amount < math.inf:
        return None
    deposit = Deposit(cik, name, offering["ACCESSIONNUMBER"], filed)
    year = issuer["YEAROFINC_VALUE_ENTERED"]
    return _Notice(
        submission["FILE_NUM"].strip() or deposit.number,
        deposit,
        _country(issuer["STATEORCOUNTRY"], issuer["STATEORCOUNTRYDESCRIPTION"]),
        field,
        # Une année mal tapée ne vaut pas mieux qu'une année absente.
        int(year) if year.isdecimal() and _FIRST_YEAR <= int(year) <= filed.year else None,
        amount,
    )


def _country(code: str, description: str) -> str:
    """Pays d'un siège. La SEC donne aux États américains deux lettres, et un chiffre au reste."""
    if _AMERICAN_STATE.fullmatch(code):
        return _AMERICAN
    # « ONTARIO, CANADA »
    name = "CANADA" if description.endswith(", CANADA") else description
    return _COUNTRIES.get(name, name.title())
