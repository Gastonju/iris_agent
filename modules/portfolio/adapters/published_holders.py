"""Écriture et relecture des grands gérants de chaque société, préparés pour tout le monde.

Chaque PC reçoit toutes les sociétés : la demande ne dit jamais laquelle intéresse la personne. Une
seule valeur impossible, et tout le fichier est refusé.
"""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import date
from typing import Any

from modules.portfolio.adapters.typed_json import plain, require, require_version, typed
from modules.portfolio.entities.big_holder import CompanyHolders, HolderBook

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 1
_COMPANY = re.compile(r"[1-9]\d{0,9}")


class UnreadableHolders(ValueError):
    """Le fichier des grands gérants n'a pas la forme attendue."""


def write_holders(book: HolderBook) -> dict[str, Any]:
    """Prépare ces gérants pour un fichier JSON.

    Args:
        book: Les gérants de toutes les sociétés.
    """
    return {"version": VERSION, **plain(asdict(book))}


def read_holders(content: Any, today: date) -> HolderBook:
    """Relit ces gérants, et vérifie tout ce que la fiche va montrer.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Raises:
        UnreadableHolders: Le fichier est abîmé, vide, ou d'une version inconnue.
        NewerVersion: Cet Iris est trop ancien pour le lire.
    """
    try:
        require_version(content, VERSION, {"companies"})
        book: HolderBook = typed(HolderBook, content)
        require(book.before < book.day < book.filed_until <= today, "dates impossibles")
        require(book.read_on <= today, "date à venir")
        require(bool(book.companies), "aucune société")
        for company, holders in book.companies.items():
            require(bool(_COMPANY.fullmatch(company)), "société inconnue")
            _check(holders)
    except (AttributeError, LookupError, TypeError, ValueError) as error:
        raise UnreadableHolders(f"{type(error).__name__} : {error}") from error
    return book


def _check(holders: CompanyHolders) -> None:
    values = [holder.value for holder in holders.largest]
    require(0 < len(values) <= holders.managers, "gérants absents")
    require(values == sorted(values, reverse=True), "gérants en désordre")
    require(0 <= values[-1] and sum(values) <= holders.value + len(values), "montant impossible")
    require(all(holder.name.strip() for holder in holders.largest), "gérant sans nom")
    if moves := holders.moves:
        require(min(moves.more, moves.fewer) >= 0, "nombre impossible")
        require(moves.change >= -1, "évolution impossible")
