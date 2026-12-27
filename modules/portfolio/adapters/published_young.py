"""Écriture et relecture du fichier des jeunes sociétés, préparé une fois pour tout le monde.

Les noms viennent de documents officiels écrits par d'autres : la page les montre tels quels, sans
jamais les interpréter. Une seule valeur impossible, et tout le fichier est refusé.
"""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import date
from typing import Any

from modules.portfolio.adapters.typed_json import (
    plain,
    require,
    require_different,
    require_version,
    typed,
)
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.young_company import Arrival, PrivateCompany, YoungBook

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 1
_CIK = re.compile(r"[1-9]\d{0,9}")
_CURRENCY = re.compile(r"[A-Z]{3}")
# Les seules pages vers lesquelles la page d'Iris peut envoyer.
FILING_PAGE = re.compile(
    r"https://www\.sec\.gov/Archives/edgar/data/\d+/\d{18}/[\d-]{20}-index\.htm"
)
_PROJECT = re.compile(r"https://cordis\.europa\.eu/project/id/\d{6,12}")
_FIRST_YEAR = 1900
_LONGEST_PERIOD_MONTHS = 13
# Au-delà, une virgule a sans doute sauté.
_LARGEST_RAISE = 1e12


class UnreadableYoungCompanies(ValueError):
    """Le fichier des jeunes sociétés n'a pas la forme attendue."""


def write_young(book: YoungBook) -> dict[str, Any]:
    """Prépare les jeunes sociétés pour un fichier JSON.

    Args:
        book: Les sociétés.
    """
    return {"version": VERSION, "book": plain(asdict(book))}


def read_young(content: Any, today: date) -> YoungBook:
    """Relit les jeunes sociétés, et vérifie tout ce que la page va montrer.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Raises:
        UnreadableYoungCompanies: Le fichier est abîmé, vide, ou d'une version inconnue.
        NewerVersion: Cet Iris est trop ancien pour le lire.
    """
    try:
        require_version(content, VERSION, {"book"})
        book: YoungBook = typed(YoungBook, content["book"])
        _check_book(book, today)
    except (AttributeError, LookupError, TypeError, ValueError) as error:
        raise UnreadableYoungCompanies(f"{type(error).__name__} : {error}") from error
    return book


def _check_book(book: YoungBook, today: date) -> None:
    require(not book.is_empty, "aucune société")
    require(bool(book.raised) == (book.raised_until is not None), "levées de fonds sans date")
    require(bool(book.aided) == (book.aided_read_on is not None), "aides sans date")
    for day in (book.raised_until, book.aided_read_on):
        require(day is None or day <= today, "date impossible")
    require_different([arrival.company for arrival in book.arrivals], "société en double")
    for arrival in book.arrivals:
        _check_arrival(arrival, today)
    for companies, page in ((book.raised, FILING_PAGE), (book.aided, _PROJECT)):
        require_different([company.page for company in companies], "document en double")
        for company in companies:
            _check_private(company, page, today)


def _check_arrival(arrival: Arrival, today: date) -> None:
    require(bool(_CIK.fullmatch(arrival.company)), "code de société impossible")
    require(is_valid_isin(arrival.isin) and bool(arrival.name.strip()), "société mal décrite")
    require(bool(FILING_PAGE.fullmatch(arrival.page)), "adresse inattendue")
    require(bool(_CURRENCY.fullmatch(arrival.currency)), "devise impossible")
    require(max(arrival.day, arrival.accounts_end, arrival.price_day) <= today, "date impossible")
    require(1 <= arrival.months <= _LONGEST_PERIOD_MONTHS, "durée impossible")
    require(arrival.price > 0, "cours impossible")
    require((arrival.change is None) == (arrival.change_since is None), "évolution sans date")
    require(arrival.change is None or arrival.change > -1, "évolution impossible")
    for never_negative in (arrival.sales, arrival.cash_months, arrival.price_to_sales):
        require(never_negative is None or never_negative >= 0, "montant négatif")


def _check_private(company: PrivateCompany, page: re.Pattern[str], today: date) -> None:
    require(bool(company.name.strip()), "société sans nom")
    require(bool(page.fullmatch(company.page)), "adresse inattendue")
    require(bool(_CURRENCY.fullmatch(company.currency)), "devise impossible")
    require(0 < company.amount < _LARGEST_RAISE, "montant impossible")
    require(company.day <= today, "date impossible")
    require(company.founded is None or _FIRST_YEAR <= company.founded <= today.year, "année")
