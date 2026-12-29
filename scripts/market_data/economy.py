"""Réunit les chiffres officiels de l'économie dans un seul fichier, complété chaque nuit."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import date
from pathlib import Path

from modules.portfolio.adapters.published_economy import read_economy, write_economy
from modules.portfolio.entities.economy import EconomyBook
from modules.portfolio.use_cases.update_economy import update_economy
from scripts.market_data.datasets import ECONOMY
from scripts.market_data.publish import read_json, write_json
from scripts.market_data.run_report import SourceReport

logger = logging.getLogger(__name__)


def prepare_economy(
    directory: Path, today: date, report: SourceReport, fresh: Iterable[EconomyBook]
) -> None:
    """Complète le fichier de la veille avec ce qui a été lu cette nuit.

    Args:
        directory: Fichiers de cette nuit et des précédentes.
        today: Jour en cours.
        report: Compte rendu à remplir.
        fresh: Chiffres lus cette nuit, un par source qui a répondu.

    Raises:
        ValueError: Il ne reste aucun chiffre récent.
    """
    path = directory / ECONOMY.file_name()
    book = _known(path, today)
    for found in (*fresh, EconomyBook()):
        book = update_economy(book, found, today)
    if book.is_empty:
        raise ValueError("aucun chiffre récent")
    write_json(path, write_economy(book))
    report.measure(
        zones=len(book.rates),
        inflations=len(book.inflation),
        countries=len(book.countries),
        positions=len(book.positions),
        gas=int(book.gas is not None),
        oil=int(book.oil is not None),
        oil_emergency=int(book.oil_emergency is not None),
    )


def _known(path: Path, today: date) -> EconomyBook:
    """Chiffres déjà publiés, aucun la première fois ou si leur forme a changé depuis."""
    if not path.exists():
        return EconomyBook()
    try:
        return read_economy(read_json(path), today)
    except ValueError as error:
        logger.warning("Chiffres de la veille illisibles, tout est relu : %s", error)
        return EconomyBook()
