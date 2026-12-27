"""Jeunes sociétés que l'Union européenne a choisi d'aider, d'après son registre CORDIS.

L'Accélérateur du Conseil européen de l'innovation donne jusqu'à 2,5 millions d'euros à des sociétés
dont l'invention est risquée. Seuls des faits sont repris : nom, pays, domaine, montant et date. Le
titre et la description des projets sont écrits par les sociétés, qui en gardent les droits.
"""

from __future__ import annotations

import csv
import io
import zipfile
import zlib
from collections import Counter, defaultdict
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import IO

from modules.portfolio.entities.young_company import Field, PrivateCompany
from modules.portfolio.use_cases.find_names import short_name
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import download

NOTICE = "European start-ups: CORDIS, © European Union. Facts selected and reorganised by Iris."

_HOST = "cordis.europa.eu"
_ARCHIVE_URL = f"https://{_HOST}/data/cordis-HORIZONprojects-csv.zip"
_PROJECT_URL = f"https://{_HOST}/project/id/{{number}}"
_MAX_ARCHIVE_BYTES = 200_000_000
_MAX_TABLE_BYTES = 500_000_000
_PROJECTS, _ORGANISATIONS, _FIELDS_OF_SCIENCE = "project.csv", "organization.csv", "euroSciVoc.csv"
_COLUMNS = {
    _PROJECTS: {"id", "status", "fundingScheme", "ecSignatureDate", "ecMaxContribution"},
    _ORGANISATIONS: {"projectID", "organisationID", "name", "country", "role", "activityType"},
    _FIELDS_OF_SCIENCE: {"projectID", "euroSciVocPath"},
}
_DAMAGED = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError)
# Accélérateur : l'aide va à une seule société, déjà créée.
_SCHEME = "HORIZON-EIC-ACC"
_STOPPED = "TERMINATED"
_COMPANY = "PRC"
_RECENT = timedelta(days=3 * 365)
_CURRENCY = "EUR"
_LONGEST_NAME = 150
# 353 sociétés le 26 décembre 2026.
_FEWEST_COMPANIES = 80

# Début du classement scientifique de l'Union, du plus précis au plus général.
_FIELD_OF_PATH = (
    ("natural sciences/computer and information sciences", Field.TECHNOLOGY),
    ("natural sciences/biological sciences", Field.HEALTH),
    ("natural sciences/earth and related environmental sciences", Field.ENERGY),
    ("natural sciences/mathematics", Field.TECHNOLOGY),
    ("natural sciences/physical sciences/electromagnetism", Field.TECHNOLOGY),
    ("natural sciences/physical sciences/optics", Field.TECHNOLOGY),
    ("natural sciences", Field.INDUSTRY),
    ("medical and health sciences", Field.HEALTH),
    ("agricultural sciences", Field.AGRICULTURE),
    ("engineering and technology/electrical engineering", Field.TECHNOLOGY),
    ("engineering and technology/environmental", Field.ENERGY),
    ("engineering and technology/medical engineering", Field.HEALTH),
    ("engineering and technology/other engineering and technologies/food", Field.AGRICULTURE),
    ("engineering and technology", Field.INDUSTRY),
)
# Pays des sociétés déjà choisies, tels que l'Union les écrit : EL pour la Grèce, UK pour le
# Royaume-Uni.
_COUNTRIES = {
    "AL": "Albania",
    "AM": "Armenia",
    "AT": "Austria",
    "BA": "Bosnia and Herzegovina",
    "BE": "Belgium",
    "BG": "Bulgaria",
    "CH": "Switzerland",
    "CY": "Cyprus",
    "CZ": "Czech Republic",
    "DE": "Germany",
    "DK": "Denmark",
    "EE": "Estonia",
    "EL": "Greece",
    "ES": "Spain",
    "FI": "Finland",
    "FR": "France",
    "GE": "Georgia",
    "HR": "Croatia",
    "HU": "Hungary",
    "IE": "Ireland",
    "IL": "Israel",
    "IS": "Iceland",
    "IT": "Italy",
    "LT": "Lithuania",
    "LU": "Luxembourg",
    "LV": "Latvia",
    "MD": "Moldova",
    "ME": "Montenegro",
    "MK": "North Macedonia",
    "MT": "Malta",
    "NL": "Netherlands",
    "NO": "Norway",
    "PL": "Poland",
    "PT": "Portugal",
    "RO": "Romania",
    "RS": "Serbia",
    "SE": "Sweden",
    "SI": "Slovenia",
    "SK": "Slovakia",
    "TR": "Turkey",
    "UA": "Ukraine",
    "UK": "United Kingdom",
}


@dataclass(frozen=True)
class _Project:
    number: str
    signed: date
    amount: float


def read_startups(
    listed_names: Collection[str], today: date, report: SourceReport
) -> tuple[PrivateCompany, ...]:
    """Lit les sociétés aidées depuis trois ans.

    Args:
        listed_names: Nom des sociétés cotées en Europe : celles-là n'ont rien à faire ici.
        today: Jour en cours.
        report: Compte rendu à remplir.

    Raises:
        DownloadError: Le site ne répond pas.
        ValueError: Son fichier n'a pas le format attendu.
    """
    with download(_ARCHIVE_URL, _HOST, _MAX_ARCHIVE_BYTES) as archive:
        found = _read_archive(archive, today)
    listed = {short_name(name) for name in listed_names}
    private = [company for company in found if short_name(company.name) not in listed]
    if len(private) < _FEWEST_COMPANIES:
        raise ValueError(f"{len(private)} sociétés aidées seulement")
    report.measure(companies=len(private), already_listed=len(found) - len(private))
    return tuple(sorted(private, key=lambda company: (-company.day.toordinal(), company.name)))


def _read_archive(archive: IO[bytes], today: date) -> list[PrivateCompany]:
    try:
        with zipfile.ZipFile(archive) as files:
            projects = {
                project.number: project
                for row in _rows(files, _PROJECTS)
                if (project := _read_project(row, today))
            }
            paths: dict[str, list[str]] = defaultdict(list)
            for row in _rows(files, _FIELDS_OF_SCIENCE):
                if row["projectID"] in projects:
                    paths[row["projectID"]].append(row["euroSciVocPath"])
            owners = [
                row
                for row in _rows(files, _ORGANISATIONS)
                if row["projectID"] in projects and row["role"] == "coordinator"
            ]
    except _DAMAGED as error:
        raise ValueError("archive de CORDIS abîmée") from error
    latest: dict[str, tuple[_Project, PrivateCompany]] = {}
    for row in owners:
        project = projects[row["projectID"]]
        company = _read_company(row, project, paths[project.number])
        known = latest.get(row["organisationID"])
        # Quelques sociétés ont été aidées deux fois : la dernière compte.
        if company and (known is None or project.signed > known[0].signed):
            latest[row["organisationID"]] = project, company
    return [company for _, company in latest.values()]


def _rows(files: zipfile.ZipFile, name: str) -> Iterator[Mapping[str, str]]:
    try:
        info = files.getinfo(name)
    except KeyError as error:
        raise ValueError(f"{name} absent") from error
    if info.file_size > _MAX_TABLE_BYTES:
        raise ValueError(f"{name} trop gros")
    with files.open(info) as raw:
        table = csv.DictReader(io.TextIOWrapper(raw, "utf-8-sig", "replace"), delimiter=";")
        if not _COLUMNS[name] <= set(table.fieldnames or ()):
            raise ValueError(f"{name} : colonnes inattendues")
        for row in table:
            yield {key: value or "" for key, value in row.items() if key}


def _read_project(row: Mapping[str, str], today: date) -> _Project | None:
    if not row["fundingScheme"].startswith(_SCHEME) or row["status"] == _STOPPED:
        return None
    try:
        signed = date.fromisoformat(row["ecSignatureDate"])
        amount = float(row["ecMaxContribution"].replace(",", "."))
    except ValueError:
        return None
    is_wanted = today - _RECENT <= signed <= today and amount > 0 and row["id"].isdecimal()
    return _Project(row["id"], signed, amount) if is_wanted else None


def _read_company(
    row: Mapping[str, str], project: _Project, paths: Collection[str]
) -> PrivateCompany | None:
    name = row["name"].strip()
    if row["activityType"] != _COMPANY or not 0 < len(name) <= _LONGEST_NAME:
        return None
    return PrivateCompany(
        name=name,
        country=_COUNTRIES.get(row["country"], ""),
        field=_field(paths),
        founded=None,
        amount=project.amount,
        currency=_CURRENCY,
        day=project.signed,
        page=_PROJECT_URL.format(number=project.number),
    )


def _field(paths: Collection[str]) -> Field:
    """Domaine le plus cité par le classement d'un projet.

    Ce classement est fait par un programme de l'Union, qui y mêle souvent de l'économie ou de la
    sociologie : elles ne comptent que s'il n'y a rien d'autre.
    """
    found = Counter(
        field
        for path in paths
        if (field := next((f for start, f in _FIELD_OF_PATH if path.startswith(start)), None))
    )
    return found.most_common(1)[0][0] if found else Field.OTHER
