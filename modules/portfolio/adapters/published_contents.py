"""Écriture et relecture de ce que contiennent les grands indices, préparé pour tout le monde.

Chaque PC reçoit tous les indices : personne ne peut deviner lesquels la personne détient. Une seule
valeur impossible, et tout le fichier est refusé.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import asdict
from datetime import date
from itertools import pairwise
from typing import Any

from modules.portfolio.adapters.published_young import FILING_PAGE
from modules.portfolio.adapters.typed_json import plain, require, require_version, typed
from modules.portfolio.entities.fund_contents import ContentsBook, HeldCompany, IndexContents
from modules.portfolio.entities.isin import is_valid_isin

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 1
_COUNTRY = re.compile(r"(?:[A-Z]{2})?")
_CURRENCY = re.compile(r"[A-Z]{3}")
# Les parts sont arrondies avant d'être publiées.
_ROUNDING = 0.001


class UnreadableContents(ValueError):
    """Le fichier du contenu des indices n'a pas la forme attendue."""


def write_contents(book: ContentsBook) -> dict[str, Any]:
    """Prépare le contenu des indices pour un fichier JSON.

    Args:
        book: Les indices.
    """
    return {"version": VERSION, "book": plain(asdict(book))}


def read_contents(content: Any, today: date) -> ContentsBook:
    """Relit le contenu des indices, et vérifie tout ce que la page va montrer.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Raises:
        UnreadableContents: Le fichier est abîmé, vide, ou d'une version inconnue.
        NewerVersion: Cet Iris est trop ancien pour le lire.
    """
    try:
        require_version(content, VERSION, {"book"})
        book: ContentsBook = typed(ContentsBook, content["book"])
        require(bool(book.indexes), "aucun indice")
        for contents in book.indexes.values():
            _check(contents, today)
    except (AttributeError, LookupError, TypeError, ValueError) as error:
        raise UnreadableContents(f"{type(error).__name__} : {error}") from error
    return book


def _check(contents: IndexContents, today: date) -> None:
    require(bool(contents.fund.strip()) and contents.day <= today, "fonds ou date impossible")
    require(bool(FILING_PAGE.fullmatch(contents.page)), "page inattendue")
    require(0 < len(contents.largest) <= contents.companies, "nombre de sociétés impossible")
    for company in contents.largest:
        _check_company(company)
    weights = [company.weight for company in contents.largest]
    require(all(one >= other for one, other in pairwise(weights)), "sociétés dans le désordre")
    require(sum(weights) <= 1 + _ROUNDING, "parts impossibles")
    _check_shares(contents.countries, _COUNTRY)
    _check_shares(contents.currencies, _CURRENCY)


def _check_company(company: HeldCompany) -> None:
    require(bool(company.name.strip()) and 0 < company.weight <= 1, "société impossible")
    require(bool(_COUNTRY.fullmatch(company.country)), "pays impossible")
    require(all(map(is_valid_isin, company.isins)), "code de titre impossible")


def _check_shares(shares: Mapping[str, float], code: re.Pattern[str]) -> None:
    require(all(map(code.fullmatch, shares)), "code impossible")
    require(all(share >= 0 for share in shares.values()), "part impossible")
    require(math.isclose(sum(shares.values()), 1, abs_tol=_ROUNDING), "parts incomplètes")
