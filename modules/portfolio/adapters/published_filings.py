"""Écriture et relecture des déclarations à la SEC que prépare la tâche de nuit."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import asdict
from datetime import date, timedelta
from typing import Any

from modules.portfolio.adapters.typed_json import plain, require, typed
from modules.portfolio.entities.official_filing import FilingList

# Ce que garde le fichier. La SEC promet au moins cette année-là dans sa propre liste.
FILING_HISTORY = timedelta(days=365)
_COMPANY = re.compile(r"[1-9]\d{0,9}")
_FORM = re.compile(r"8-K(?:/A)?|NT 10-[A-Z/]{1,4}")
_ITEM = re.compile(r"\d\.\d\d")
_PAGE = re.compile(r"https://www\.sec\.gov/Archives/edgar/data/\d+/\d{18}/[\d-]{20}-index\.htm")


class UnreadableFilings(ValueError):
    """Le fichier des déclarations n'a pas la forme attendue."""


def write_filings(lists: Mapping[str, FilingList]) -> dict[str, Any]:
    """Prépare les déclarations pour un fichier JSON.

    Args:
        lists: Déclarations de chaque société, par numéro de la SEC.
    """
    return {company: plain(asdict(known)) for company, known in lists.items()}


def read_filings(content: Any, today: date) -> dict[str, FilingList]:
    """Relit les déclarations de chaque société, par numéro de la SEC.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Raises:
        UnreadableFilings: Le fichier est abîmé.
    """
    try:
        lists: dict[str, FilingList] = typed(Mapping[str, FilingList], content)
        for company, known in lists.items():
            require(bool(_COMPANY.fullmatch(company)), "numéro de société inattendu")
            require(known.read_on <= today, "lecture à venir")
            for filing in known.filings:
                oldest = known.read_on - FILING_HISTORY
                require(oldest <= filing.day <= known.read_on, "jour impossible")
                require(bool(_FORM.fullmatch(filing.form)), "formulaire inattendu")
                require(all(map(_ITEM.fullmatch, filing.items)), "rubrique inattendue")
                require(bool(_PAGE.fullmatch(filing.source)), "source inattendue")
    except (LookupError, OverflowError, TypeError, ValueError) as error:
        raise UnreadableFilings(f"{type(error).__name__} : {error}") from error
    return lists
