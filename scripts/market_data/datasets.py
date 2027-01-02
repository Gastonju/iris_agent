"""Familles de fichiers publiés : leur nom, leur forme, et ce qu'il faut vérifier avant l'envoi."""

from __future__ import annotations

import csv
import gzip
import io
import json
import math
import re
import zlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, NoReturn

from modules.portfolio.adapters.published_securities import ADDED_COLUMNS, read_securities
from modules.portfolio.adapters.published_securities import COLUMNS as SECURITY_COLUMNS
from scripts.market_data import sources
from scripts.market_data.american_missing_reports import MissingFigure
from scripts.market_data.record_checks import (
    Check,
    check_american_quarters,
    check_american_years,
    check_company_directory,
    check_company_groups,
    check_economy,
    check_events,
    check_french_years,
    check_fund_contents,
    check_histories,
    check_holders,
    check_ideas,
    check_index_funds,
    check_insiders,
    check_news,
    check_rates,
    check_releases,
    check_trends,
    check_young_companies,
    count_followed_companies,
    count_indexes,
    count_tracked_ideas,
)
from scripts.market_data.sources import Source
from scripts.market_data.taiwan_sales import read_archive
from shared.typed_json import LARGEST_CONTENT, LARGEST_FILE, NewerVersion

_PART = "{part}"
_PERIOD = r"\d{4}-\d\d[ab]?"
_BUSINESS_GROUP = r"\d\d"
_MAX_TEXT_BYTES = 1_000_000_000
# Le bilan des idées suit chacune pendant un an, avec de la marge pour des nuits ratées.
_PRICE_HISTORY = timedelta(days=400)
# Une société publie ses résultats jusqu'à trois mois après son trimestre.
_ANNOUNCEMENT_HISTORY = timedelta(days=190)


class InvalidDataset(Exception):
    """Le fichier n'est pas publiable."""


@dataclass(frozen=True)
class Family:
    """Fichiers de même forme, un seul ou un par partie : période, ou métier.

    Attributes:
        pattern: Nom du fichier, avec `{part}` à la place de la partie.
        source: D'où viennent les données.
        columns: Colonnes d'un tableau CSV ; vide pour un fichier JSON.
        added: Les dernières d'entre elles, absentes des fichiers préparés avant leur ajout.
        check: Contrôle du contenu d'un fichier JSON. Sans lui, ce fichier n'est pas publiable.
        count: Nombre de lignes d'un fichier JSON, pour voir s'il en perd : ses entrées, sauf
            mention contraire.
        reread: Lecture stricte d'un tableau, par l'application ou par la nuit suivante. Lève
            `ValueError`.
        numbers: Colonnes qui contiennent toujours un nombre positif.
        days: Colonnes qui contiennent toujours une date.
        completed: Vrai si chaque nuit complète le fichier de la veille au lieu de le refaire.
        history: Durée que relit la préparation des idées, en plus des mois à compléter.
        part_shape: Forme de la partie. Une période, sauf mention contraire.
        may_shrink: Vrai si perdre beaucoup de lignes d'un coup n'a rien d'étonnant.
        night_only: Vrai si seule la tâche de nuit le relit : l'application ne l'ouvre jamais, et sa
            limite de taille ne compte pas.
    """

    pattern: str
    source: Source
    columns: tuple[str, ...] = ()
    numbers: tuple[str, ...] = ()
    days: tuple[str, ...] = ()
    completed: bool = False
    check: Check | None = None
    count: Callable[[Mapping[str, Any]], int] = len
    reread: Callable[[str], object] | None = None
    history: timedelta = timedelta(0)
    part_shape: str = _PERIOD
    may_shrink: bool = False
    night_only: bool = False
    added: tuple[str, ...] = ()

    def file_name(self, part: str = "") -> str:
        """Nom du fichier d'une partie, comme `2026-12`."""
        return self.pattern.replace(_PART, part)

    def part_of(self, file_name: str) -> str | None:
        """Partie d'un fichier de cette famille, vide s'il n'y en a pas, ou `None` ailleurs."""
        before, _, after = self.pattern.partition(_PART)
        shape = self.part_shape if _PART in self.pattern else ""
        found = re.fullmatch(f"{re.escape(before)}({shape}){re.escape(after)}", file_name)
        return found[1] if found else None


_PRICE_COLUMNS = (
    "isin",
    "day",
    "close",
    "currency",
    "venue",
    "turnover",
    "traded_at",
    "source",
    "kind",
)
EURONEXT_PRICES = Family(
    "prices-euronext-{part}.csv.gz",
    sources.EURONEXT_PRICES,
    _PRICE_COLUMNS,
    numbers=("close",),
    days=("day",),
    completed=True,
    history=_PRICE_HISTORY,
    night_only=True,
)
SPARCERO_PRICES = Family(
    "prices-sparcero-{part}.csv.gz",
    sources.SPARCERO_PRICES,
    _PRICE_COLUMNS,
    numbers=("close",),
    days=("day",),
    completed=True,
    history=_PRICE_HISTORY,
    night_only=True,
)
SEC_REFERENCE_PRICES = Family(
    "sec-ftd-prices-{part}.csv.gz",
    sources.SEC_REFERENCE_PRICES,
    ("ticker", "day", "price", "source", "kind"),
    numbers=("price",),
    days=("day",),
    night_only=True,
)
AMERICAN_JUMPS = Family(
    "price-jumps-us.csv.gz",
    sources.SEC_REFERENCE_PRICES,
    ("ticker", "company", "last_old_day", "first_new_day", "verdict", "ratio", "evidence"),
    numbers=("ratio",),
    days=("last_old_day", "first_new_day"),
    completed=True,
    night_only=True,
)
AMERICAN_TICKERS = Family(
    "tickers-us.csv.gz",
    sources.SPARCERO_PRICES,
    ("isin", "ticker", "company", "first_seen", "replaced_on"),
    days=("first_seen",),
    completed=True,
    night_only=True,
)
AMERICAN_SHARE_KINDS = Family(
    "share-kinds-us.csv.gz",
    sources.SEC_REFERENCE_PRICES,
    ("ticker", "kind", "last_seen"),
    days=("last_seen",),
    completed=True,
    night_only=True,
)
AMERICAN_COMPANIES = Family(
    "companies-us.csv.gz",
    sources.SEC_COMPANIES,
    ("company", "sic", "country", "filed"),
    numbers=("company",),
    days=("filed",),
    completed=True,
    night_only=True,
)
FRENCH_ACCOUNTS = Family(
    "accounts.json.gz", sources.FRENCH_ACCOUNTS, completed=True, check=check_french_years
)
AMERICAN_ACCOUNTS = Family(
    "accounts-us.json.gz",
    sources.SEC_ACCOUNTS,
    completed=True,
    check=check_american_years,
    night_only=True,
)
AMERICAN_QUARTERS = Family(
    "quarters-us.json.gz",
    sources.SEC_ACCOUNTS,
    check=check_american_quarters,
    night_only=True,
)
# Rapports absents de la page de leur société, lus à part : une seule fois chacun.
AMERICAN_MISSING_REPORTS = Family(
    "missing-reports-us.csv.gz",
    sources.SEC_ACCOUNTS,
    MissingFigure._fields,
    numbers=("company", "reading"),
    days=("filed",),
    completed=True,
    night_only=True,
)
# Les mêmes comptes, rangés par métier : chaque PC n'en prend qu'un morceau. Une société qui change
# de métier vide d'un coup le quart d'un petit fichier.
COMPANY_GROUPS = Family(
    "accounts-us-{part}.json.gz",
    sources.SEC_ACCOUNTS,
    check=check_company_groups,
    part_shape=_BUSINESS_GROUP,
    may_shrink=True,
)
COMPANY_DIRECTORY = Family(
    "company-directory.json.gz", sources.COMPANY_DIRECTORY, check=check_company_directory
)
AMERICAN_RELEASES = Family(
    "results-us-{part}.json.gz",
    sources.SEC_RELEASES,
    completed=True,
    check=check_releases,
    history=_ANNOUNCEMENT_HISTORY,
    night_only=True,
)
# Seulement les sociétés en chute et en croissance : leur nombre suit la bourse.
AMERICAN_EVENTS = Family(
    "events-us.json.gz",
    sources.SEC_EVENTS,
    completed=True,
    check=check_events,
    may_shrink=True,
    night_only=True,
)
SECURITIES = Family(
    "securities.csv.gz",
    sources.ESMA_SECURITIES,
    SECURITY_COLUMNS,
    numbers=("places",),
    days=("listed_on",),
    completed=True,
    reread=read_securities,
    added=ADDED_COLUMNS,
)
# Ses entrées sont des rubriques : leur nombre change avec la version du fichier, et ne dirait pas
# qu'une idée suivie a disparu du bilan.
IDEAS = Family(
    "ideas.json.gz",
    sources.IDEAS,
    completed=True,
    check=check_ideas,
    count=count_tracked_ideas,
)
TRENDS = Family("trends.json.gz", sources.TRENDS, check=check_trends)
# Une année de comptes, pour savoir ce qui est habituel : l'application ne lit que `NEWS`.
PRESS_COUNTS = Family(
    "press-counts.csv.gz",
    sources.PRESS,
    ("day", "subject", "titles", "reading"),
    numbers=("titles", "reading"),
    days=("day",),
    completed=True,
    night_only=True,
)
# Les bourses ne donnent que le dernier mois : un mois perdu ici ne se retrouve pas. Des ventes
# peuvent être nulles ou négatives, et celles d'un an avant absentes : `read_archive` les contrôle,
# et non `numbers`.
TAIWAN_SALES = Family(
    "taiwan-sales.csv.gz",
    sources.TAIWAN_SALES,
    ("month", "market", "company", "name", "business", "sales", "sales_year_before"),
    days=("month",),
    completed=True,
    reread=read_archive,
    night_only=True,
)
NEWS = Family("news.json.gz", sources.NEWS, check=check_news)
# Une source en panne n'efface pas ce qu'elle avait donné : le fichier de la veille est complété.
ECONOMY = Family("economy.json.gz", sources.ECONOMY, completed=True, check=check_economy)
# Seulement pour qui a rempli son portefeuille : l'application ne les demande pas avant.
EXCHANGE_RATES = Family("exchange-rates.json.gz", sources.ECB_RATES, check=check_rates)
HISTORIES = Family("histories.json.gz", sources.HISTORIES, check=check_histories)
# Un rapport par trimestre et par fonds : ceux d'avant restent.
FUND_CONTENTS = Family(
    "fund-contents.json.gz",
    sources.SEC_FUNDS,
    completed=True,
    check=check_fund_contents,
    count=count_indexes,
)
# Six mois ne se relisent pas en une nuit : le fichier de la veille est complété.
INSIDERS = Family(
    "insider-trades.json.gz",
    sources.SEC_INSIDERS,
    completed=True,
    check=check_insiders,
    count=count_followed_companies,
)
# Relu une fois par mois : les autres nuits, le fichier de la veille reste.
BIG_HOLDERS = Family(
    "big-holders.json.gz",
    sources.SEC_HOLDERS,
    completed=True,
    check=check_holders,
    count=count_followed_companies,
)
INDEX_FUNDS = Family("index-funds.json.gz", sources.INDEX_FUNDS, check=check_index_funds)
# Trois listes, trois sources : celle qui a manqué garde sa liste de la veille.
YOUNG_COMPANIES = Family(
    "young-companies.json.gz",
    sources.YOUNG_COMPANIES,
    completed=True,
    check=check_young_companies,
)
FAMILIES = (
    EURONEXT_PRICES,
    SPARCERO_PRICES,
    SEC_REFERENCE_PRICES,
    AMERICAN_JUMPS,
    AMERICAN_TICKERS,
    AMERICAN_SHARE_KINDS,
    AMERICAN_COMPANIES,
    FRENCH_ACCOUNTS,
    AMERICAN_ACCOUNTS,
    AMERICAN_QUARTERS,
    AMERICAN_MISSING_REPORTS,
    COMPANY_GROUPS,
    COMPANY_DIRECTORY,
    AMERICAN_RELEASES,
    AMERICAN_EVENTS,
    SECURITIES,
    IDEAS,
    TRENDS,
    PRESS_COUNTS,
    TAIWAN_SALES,
    NEWS,
    ECONOMY,
    EXCHANGE_RATES,
    HISTORIES,
    FUND_CONTENTS,
    INDEX_FUNDS,
    INSIDERS,
    BIG_HOLDERS,
    YOUNG_COMPANIES,
)


@dataclass(frozen=True)
class Content:
    """Ce qu'un fichier contient, une fois vérifié."""

    records: int
    first_day: str = ""
    last_day: str = ""


def family_of(file_name: str) -> Family | None:
    """Famille d'un fichier d'après son nom, `None` s'il n'est pas à publier."""
    return next((family for family in FAMILIES if family.part_of(file_name) is not None), None)


def check_dataset(path: Path, family: Family, today: date) -> Content:
    """Relit un fichier en entier, comme le fera l'application.

    Args:
        path: Fichier à vérifier.
        family: Sa famille.
        today: Jour de l'édition : rien ne peut être daté d'après.

    Raises:
        InvalidDataset: Fichier abîmé, vide, ou avec une valeur impossible.
    """
    try:
        if not family.night_only and path.stat().st_size > LARGEST_FILE:
            raise InvalidDataset("fichier trop gros pour l'application")
        most = _MAX_TEXT_BYTES if family.night_only else LARGEST_CONTENT
        with gzip.open(path) as file:
            text = file.read(most + 1)
        if len(text) > most:
            raise InvalidDataset("contenu trop gros")
        decoded = text.decode("utf-8")
    except (OSError, EOFError, zlib.error, UnicodeDecodeError) as error:
        raise InvalidDataset(f"fichier illisible ({type(error).__name__})") from error
    if family.columns:
        return _check_table(decoded, family)
    return _check_json(decoded, family, today)


def _check_table(text: str, family: Family) -> Content:
    table = csv.DictReader(io.StringIO(text))
    older = family.columns[: len(family.columns) - len(family.added)]
    if tuple(table.fieldnames or ()) not in (family.columns, older):
        raise InvalidDataset("colonnes inattendues")
    records = 0
    days: set[str] = set()
    for row in table:
        records += 1
        try:
            if None in row:
                raise ValueError("trop de colonnes")
            days.update(row[column] for column in family.days)
            correct = all(0 < float(row[column]) < math.inf for column in family.numbers)
        except (TypeError, ValueError) as error:
            raise InvalidDataset(f"ligne {records} illisible") from error
        if not correct:
            raise InvalidDataset(f"ligne {records} : nombre impossible")
    if not records:
        raise InvalidDataset("fichier vide")
    try:
        for day in days:
            date.fromisoformat(day)
    except (TypeError, ValueError) as error:
        raise InvalidDataset("date illisible") from error
    if family.reread is not None:
        try:
            family.reread(text)
        except ValueError as error:
            raise InvalidDataset(f"refusé à la relecture : {error}") from error
    return Content(records, min(days, default=""), max(days, default=""))


def _check_json(text: str, family: Family, today: date) -> Content:
    if family.check is None:
        raise InvalidDataset("aucun contrôle prévu pour ce contenu")
    try:
        content: Any = json.loads(
            text, parse_constant=_refuse_constant, object_pairs_hook=_refuse_duplicates
        )
    except (ValueError, RecursionError) as error:
        raise InvalidDataset(f"fichier illisible (JSON) : {error}") from error
    if not isinstance(content, dict) or not content:
        raise InvalidDataset("fichier vide")
    try:
        wrong = family.check(content, today)
    except NewerVersion as error:
        # La tâche est revenue à un code plus ancien que ses propres fichiers.
        raise InvalidDataset(f"écrit par une version plus récente : {error}") from error
    if wrong:
        key, reason = next(iter(wrong.items()))
        raise InvalidDataset(f"{len(wrong)} contenus refusés, dont {key} : {reason}")
    return Content(family.count(content))


def _refuse_constant(name: str) -> NoReturn:
    raise ValueError(f"nombre impossible : {name}")


def _refuse_duplicates(pairs: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    """Un nom écrit deux fois est permis en JSON, et la première valeur disparaît sans bruit."""
    pairs = list(pairs)
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("même nom écrit deux fois")
    return found
