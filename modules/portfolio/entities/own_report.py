"""Rapport annuel officiel que la personne a ouvert elle-même, depuis le site d'une société."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from modules.portfolio.entities.company_accounts import CompanyAccounts

# À la place de l'adresse d'un rapport.
OWN_FILE = "own_file"
# Un rapport annuel sort au plus tard quatre mois après la fin de l'exercice (directive européenne
# 2004/109/CE, article 4). Le fichier, lui, ne dit pas quel jour il est sorti.
LONGEST_DELAY = timedelta(days=122)
_YEAR = timedelta(days=365)

# Début du code ISIN des pays où une société cotée publie ce fichier : l'Espace économique
# européen, et le Royaume-Uni avec ses îles.
_COUNTRIES = frozenset(
    "AT BE BG CY CZ DE DK EE ES FI FR GB GG GR HR HU IE IM IS IT JE LI LT LU LV MT NL NO PL PT RO "
    "SE SI SK".split()
)


class ReportProblem(StrEnum):
    """Pourquoi Iris n'a pas gardé un rapport."""

    UNREADABLE = "unreadable"
    INCOHERENT = "incoherent"
    # Le numéro officiel écrit dedans n'est pas celui de la société : à confirmer.
    OTHER_COMPANY = "other_company"
    NOT_SAVED = "not_saved"


@dataclass(frozen=True)
class OwnAccounts:
    """Comptes d'une société, lus dans les rapports que la personne a ouverts.

    Attributes:
        isin: Code de son action.
        name: Son nom, celui de la liste des titres.
        reports: Comptes de chaque rapport, du plus récent au plus ancien.
        is_verified: Vrai si chaque rapport porte le numéro officiel de cette société.
    """

    isin: str
    name: str
    reports: tuple[CompanyAccounts, ...]
    is_verified: bool


def is_outdated(year_end: date, today: date) -> bool:
    """Vrai si le rapport de l'exercice suivant est forcément sorti.

    Un cours d'aujourd'hui ne se compare plus à ces comptes : la bourse en connaît de plus récents.

    Args:
        year_end: Fin de l'exercice du dernier rapport ouvert.
        today: Date du jour.
    """
    return today > year_end + _YEAR + LONGEST_DELAY


def has_official_file(isin: str) -> bool:
    """Vrai si une société de ce pays doit publier ses comptes dans un fichier lisible par Iris.

    Args:
        isin: Code de son action.
    """
    return isin[:2] in _COUNTRIES
