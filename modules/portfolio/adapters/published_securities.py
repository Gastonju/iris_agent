"""Relecture de la liste des titres échangés en Europe, préparée une fois pour tout le monde.

Elle est relue comme n'importe quel fichier téléchargé : une seule ligne impossible, et elle est
refusée en entier. La tâche de nuit la relit de la même façon avant de la publier.
"""

from __future__ import annotations

import csv
import io
from datetime import date

from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.security import Income, Security, SecurityKind

COLUMNS = ("isin", "name", "aliases", "kind", "income", "places", "listed_on")
# Longueur permise dans les déclarations des bourses.
_LONGEST_NAME = 350


class UnreadableSecurities(ValueError):
    """La liste des titres n'a pas la forme attendue."""


def read_securities(text: str) -> tuple[date, tuple[Security, ...]]:
    """Relit la liste des titres.

    Args:
        text: Contenu du fichier CSV.

    Returns:
        Le jour de la liste, et ses titres.

    Raises:
        UnreadableSecurities: Le fichier est abîmé, vide, ou incomplet.
    """
    try:
        header, *rows = csv.reader(io.StringIO(text, newline=""), strict=True)
        # Une version plus récente de la tâche de nuit peut ajouter des colonnes, à la fin.
        _require(tuple(header[: len(COLUMNS)]) == COLUMNS, "colonnes inattendues")
        _require(all(len(row) == len(header) for row in rows), "ligne coupée")
        known = [row[: len(COLUMNS)] for row in rows]
        [day] = {listed_on for *_, listed_on in known}
        securities = tuple(_security(*row) for row in known)
        _require(len({s.isin for s in securities}) == len(securities), "titre en double")
        return date.fromisoformat(day), securities
    except (TypeError, ValueError, csv.Error) as error:
        raise UnreadableSecurities(f"{type(error).__name__} : {error}") from error


def _security(
    isin: str, name: str, aliases: str, kind: str, income: str, places: str, _: str
) -> Security:
    _require(is_valid_isin(isin), "code de titre impossible")
    _require(0 < len(name) <= _LONGEST_NAME and name.isprintable(), "nom impossible")
    _require(len(aliases) <= _LONGEST_NAME, "autres noms trop longs")
    words = tuple(aliases.split())
    _require(all(word.isalpha() for word in words), "autre nom impossible")
    _require(places.isdecimal() and int(places) > 0, "nombre de bourses impossible")
    nature, dividends = SecurityKind(kind), Income(income) if income else None
    _require((nature is SecurityKind.FUND) == bool(income), "dividendes inattendus")
    return Security(isin, name, nature, dividends, int(places), words)


def _require(correct: bool, problem: str) -> None:
    if not correct:
        raise ValueError(problem)
