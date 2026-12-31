"""Annonces de résultats et achats des dirigeants, au jour où la SEC les a reçus.

Deux sources gratuites : la liste des dépôts de chaque société (`submissions.zip`), et les
déclarations d'achats et de ventes des dirigeants, trimestre par trimestre (`form345`). Le nom des
personnes n'est jamais gardé, seul un numéro sert à reconnaître leurs habitudes, le temps du calcul.
"""

from __future__ import annotations

import csv
import io
import json
import math
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from scripts.market_data.insiders import LEAST_VALUE

_RESULTS_FORM, _RESULTS_ITEM = "8-K", "2.02"
_PURCHASE_FORM, _PURCHASE_CODE = "4", "P"
_LEADERS = ("Director", "Officer")
# Une étude appelle « routine » un achat fait le même mois, trois années de suite.
_ROUTINE_YEARS = 3


@dataclass(frozen=True, slots=True)
class Declared:
    """Ce qu'une société et ses dirigeants ont déclaré : seuls les jours de dépôt comptent.

    Attributes:
        results: Annonces de résultats.
        purchases: Achats des dirigeants, hors de leurs habitudes.
    """

    results: tuple[date, ...] = ()
    purchases: tuple[date, ...] = ()


@dataclass(frozen=True, slots=True)
class _Declaration:
    """Achats en bourse d'une personne, dans une déclaration.

    Attributes:
        company: Numéro de la société à la SEC.
        person: Numéro du dirigeant ou de l'administrateur à la SEC.
        filed: Jour du dépôt.
        months: Année et mois de chaque achat, et si l'un d'eux atteint le montant voulu.
    """

    company: int
    person: int
    filed: date
    months: tuple[tuple[int, int, bool], ...]


def read_announcements(archive: zipfile.ZipFile, cik: int) -> tuple[date, ...]:
    """Jours où une société a déposé une annonce de résultats, dans l'ordre.

    Args:
        archive: `submissions.zip`.
        cik: Numéro de la société à la SEC.
    """
    name = f"CIK{cik:010d}.json"
    try:
        filings = json.loads(archive.read(name))["filings"]
    except KeyError:
        return ()
    # Les dépôts au-delà du millième sont rangés dans d'autres fichiers.
    older = (json.loads(archive.read(part["name"])) for part in filings["files"])
    return tuple(sorted({day for page in (filings["recent"], *older) for day in _results(page)}))


def _results(page: dict[str, Any]) -> Iterator[date]:
    for form, filed, items in zip(page["form"], page["filingDate"], page["items"], strict=True):
        if form == _RESULTS_FORM and _RESULTS_ITEM in items.split(","):
            yield date.fromisoformat(filed)


def read_purchases(files: Sequence[Path], workers: int) -> dict[int, tuple[date, ...]]:
    """Jours où un dirigeant a déclaré un achat hors de ses habitudes, par société.

    Args:
        files: Déclarations de la SEC, un fichier par trimestre.
        workers: Programmes lancés en même temps.
    """
    with ProcessPoolExecutor(workers) as pool:
        found = [declared for some in pool.map(_read_quarter, files) for declared in some]
    return unusual_purchases(found)


def unusual_purchases(declared: Iterable[_Declaration]) -> dict[int, tuple[date, ...]]:
    """Garde les achats assez gros, faits un mois où la personne n'achète pas chaque année.

    Args:
        declared: Toutes les déclarations d'achats, petits achats compris : ils disent l'habitude.
    """
    bought: dict[tuple[int, int], set[tuple[int, int]]] = defaultdict(set)
    kept: dict[int, set[date]] = defaultdict(set)
    for each in sorted(declared, key=lambda each: each.filed):
        past = bought[each.company, each.person]
        for year, month, is_big in each.months:
            before = {(year - back, month) for back in range(1, _ROUTINE_YEARS + 1)}
            if is_big and not before <= past:
                kept[each.company].add(each.filed)
        past.update((year, month) for year, month, _ in each.months)
    return {company: tuple(sorted(days)) for company, days in kept.items()}


def _read_quarter(path: Path) -> list[_Declaration]:
    with zipfile.ZipFile(path) as archive:
        filings = {
            row["ACCESSION_NUMBER"]: (int(row["ISSUERCIK"]), _day(row["FILING_DATE"]))
            for row in _rows(archive, "SUBMISSION.tsv")
            if row["DOCUMENT_TYPE"] == _PURCHASE_FORM
        }
        values: dict[str, dict[date, float]] = defaultdict(lambda: defaultdict(float))
        for row in _rows(archive, "NONDERIV_TRANS.tsv"):
            if row["TRANS_CODE"] == _PURCHASE_CODE and row["ACCESSION_NUMBER"] in filings:
                value = _number(row["TRANS_SHARES"]) * _number(row["TRANS_PRICEPERSHARE"])
                if (
                    value
                    and (day := _day(row["TRANS_DATE"])) <= filings[row["ACCESSION_NUMBER"]][1]
                ):
                    values[row["ACCESSION_NUMBER"]][day] += value
        return [
            _Declaration(
                *(company, int(row["RPTOWNERCIK"]), filed),
                tuple((day.year, day.month, value >= LEAST_VALUE) for day, value in days.items()),
            )
            for row in _rows(archive, "REPORTINGOWNER.tsv")
            if (days := values.get(row["ACCESSION_NUMBER"]))
            and any(role in row["RPTOWNER_RELATIONSHIP"] for role in _LEADERS)
            for company, filed in (filings[row["ACCESSION_NUMBER"]],)
        ]


def _rows(archive: zipfile.ZipFile, name: str) -> Iterator[dict[str, str]]:
    with archive.open(name) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
        yield from csv.DictReader(text, delimiter="\t", quoting=csv.QUOTE_NONE)


def _day(text: str) -> date:
    return datetime.strptime(text, "%d-%b-%Y").date()


def _number(text: str) -> float:
    """Nombre positif, zéro s'il est absent ou impossible : l'achat ne compte alors pas."""
    try:
        value = float(text or 0)
    except ValueError:
        return 0.0
    return value if math.isfinite(value) and value > 0 else 0.0
