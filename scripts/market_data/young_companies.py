"""Réunit les jeunes sociétés à surveiller dans un seul fichier, complété chaque nuit.

Rien n'est classé par mérite : les entrées en bourse vont de la plus récente à la plus ancienne, les
levées de fonds de la plus grosse à la plus petite.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from modules.portfolio.adapters.published_groups import read_member
from modules.portfolio.adapters.published_histories import read_histories
from modules.portfolio.adapters.published_quotes import read_directory
from modules.portfolio.adapters.published_young import read_young, write_young
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.young_company import Arrival, PrivateCompany, YoungBook
from modules.portfolio.use_cases.measure_arrival import Debut, measure_arrival
from modules.portfolio.use_cases.quote_company import with_quote
from scripts.market_data.datasets import (
    COMPANY_DIRECTORY,
    COMPANY_GROUPS,
    HISTORIES,
    SECURITIES,
    YOUNG_COMPANIES,
)
from scripts.market_data.private_raises import Raises
from scripts.market_data.publish import read_json, read_rows, write_json
from scripts.market_data.run_report import SourceReport

logger = logging.getLogger(__name__)

# La liste européenne pèse 40 Mo et ne change qu'une fois par mois : inutile de la relire chaque
# nuit.
_READ_AGAIN = timedelta(days=7)
# Au-delà, une source en panne depuis longtemps ferait passer une vieille liste pour la bonne.
_OLDEST_RAISES = timedelta(days=240)
_OLDEST_AIDS = timedelta(days=90)
_OLDEST_PRICE = timedelta(days=30)
_SHARE = "share"
# La SEC ajoute parfois l'État d'une société à son nom : « X Inc./TX ».
_STATE_MARK = re.compile(r"\s*/[A-Z]{2,3}/?$")
# Sociétés sans activité propre (« blank check »), et paniers de matières premières ou de monnaies.
_NOT_COMPANIES = frozenset({"", "6770", "6221"})


def known_companies(directory: Path, today: date) -> YoungBook:
    """Liste déjà publiée, vide la première fois ou si sa forme a changé depuis.

    Args:
        directory: Fichiers rapportés de l'édition en ligne.
        today: Jour en cours.
    """
    path = directory / YOUNG_COMPANIES.file_name()
    if not path.exists():
        return YoungBook()
    try:
        return read_young(read_json(path), today)
    except ValueError as error:
        logger.warning("Jeunes sociétés de la veille illisibles, tout est relu : %s", error)
        return YoungBook()


def must_read_startups(known: YoungBook, today: date) -> bool:
    """Vrai si la liste européenne n'a pas été lue depuis une semaine."""
    return known.aided_read_on is None or today - known.aided_read_on >= _READ_AGAIN


def listed_names(directory: Path) -> list[str]:
    """Nom de toutes les actions échangées en Europe."""
    return [row["name"] for row in read_rows(directory, SECURITIES) if row["kind"] == _SHARE]


def measure_arrivals(directory: Path, debuts: Iterable[Debut], today: date) -> tuple[Arrival, ...]:
    """Mesure les entrées en bourse dont Iris connaît les comptes et un cours en Europe.

    Args:
        directory: Fichiers de cette nuit : comptes par métier, répertoire et cours par semaine.
        debuts: Entrées en bourse, de la plus récente à la plus ancienne.
        today: Jour en cours.

    Raises:
        ValueError: Un de ces fichiers manque ou ne se lit pas.
    """
    known = read_directory(read_json(directory / COMPANY_DIRECTORY.file_name()), today)
    histories = _read_histories(directory, today)
    groups: dict[str, Mapping[str, Any]] = {}
    found = []
    for debut in debuts:
        company = known.companies.get(debut.company)
        if company is None or not company.quotes:
            continue
        group = company.group
        if group not in groups:
            groups[group] = read_json(directory / COMPANY_GROUPS.file_name(group))
        record = read_member(debut.company, groups[group], today)
        if record.sic in _NOT_COMPANIES:
            continue
        isin, quote = next(iter(company.quotes.items()))
        record = replace(record, name=_STATE_MARK.sub("", record.name))
        arrival = measure_arrival(
            debut, with_quote(record, quote, known.rates), isin, histories, today
        )
        if arrival:
            found.append(arrival)
    return tuple(found)


def _read_histories(directory: Path, today: date) -> HistoryBook | None:
    """Cours de chaque semaine, `None` s'ils ont manqué : le reste se mesure sans eux."""
    path = directory / HISTORIES.file_name()
    return read_histories(read_json(path), today) if path.exists() else None


def prepare_young_companies(
    directory: Path,
    today: date,
    report: SourceReport,
    known: YoungBook,
    arrivals: tuple[Arrival, ...],
    raises: Raises | None,
    aided: tuple[PrivateCompany, ...],
) -> None:
    """Complète le fichier de la veille avec ce qui a été lu cette nuit.

    Args:
        directory: Fichiers de cette nuit et des précédentes.
        today: Jour en cours.
        report: Compte rendu à remplir.
        known: Liste déjà publiée.
        arrivals: Entrées en bourse mesurées cette nuit, vide si une source a manqué.
        raises: Levées de fonds, `None` si leur source a manqué.
        aided: Sociétés aidées par l'Union, vide si leur liste n'a pas été relue.

    Raises:
        ValueError: Il ne reste aucune société.
    """
    book = known
    if arrivals:
        book = replace(book, arrivals=arrivals)
    if raises:
        book = replace(book, raised=raises.companies, raised_until=raises.until)
    if aided:
        book = replace(book, aided=aided, aided_read_on=today)
    book = _without_old_lists(book, today)
    if book.is_empty:
        raise ValueError("aucune jeune société")
    write_json(directory / YOUNG_COMPANIES.file_name(), write_young(book))
    report.measure(arrivals=len(book.arrivals), raised=len(book.raised), aided=len(book.aided))


def _without_old_lists(book: YoungBook, today: date) -> YoungBook:
    recent = tuple(a for a in book.arrivals if today - a.price_day <= _OLDEST_PRICE)
    book = replace(book, arrivals=recent)
    if book.raised_until and today - book.raised_until > _OLDEST_RAISES:
        book = replace(book, raised=(), raised_until=None)
    if book.aided_read_on and today - book.aided_read_on > _OLDEST_AIDS:
        book = replace(book, aided=(), aided_read_on=None)
    return book
