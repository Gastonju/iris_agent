"""Écriture et relecture des comptes américains, rangés par métier.

Une fiche compare une société à ses semblables, qui ont le même code de métier. Rangées par grand
métier, elles tiennent toutes dans un seul petit fichier : le PC n'a rien d'autre à télécharger, et
le site ne sait pas de quelle société il s'agit.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

from modules.portfolio.adapters.published_accounts import read_company
from modules.portfolio.entities.profile import CompanyRecord
from modules.portfolio.use_cases.prepare_statements import prepare_history

# Les deux premiers chiffres du code SIC disent le grand métier : 28 pour la chimie et la pharmacie.
_GROUP_DIGITS = 2
_NO_GROUP = "00"
_FIELDS = {"sic", "years", "quarters"}


class UnreadableGroup(ValueError):
    """Le fichier d'un métier n'a pas la forme attendue."""


def group_of(sic: str) -> str:
    """Grand métier d'une société, `00` s'il est inconnu.

    Args:
        sic: Son code SIC, vide s'il est inconnu.
    """
    return sic.zfill(4)[:_GROUP_DIGITS] if sic else _NO_GROUP


def write_member(
    sic: str, years: Mapping[str, Any] | None, quarters: Mapping[str, Any] | None
) -> dict[str, Any]:
    """Prépare une société pour le fichier de son métier.

    Args:
        sic: Son code SIC, vide s'il est inconnu.
        years: Ses comptes annuels, tels qu'ils sont dans leur propre fichier.
        quarters: Ses comptes trimestriels.
    """
    return {"sic": sic, "years": years, "quarters": quarters}


def read_member(company: str, content: Mapping[str, Any], today: date) -> CompanyRecord:
    """Relit une société, sans son cours.

    Args:
        company: Son numéro à la SEC.
        content: Contenu du fichier de son métier.
        today: Jour où l'on se place. Un rapport sorti après n'existe pas encore.

    Raises:
        UnreadableGroup: Elle n'y est pas, ou sa fiche est abîmée.
        UnreadableAccounts: Ses comptes sont abîmés.
    """
    entry = content.get(company)
    if not isinstance(entry, Mapping) or not entry.keys() >= _FIELDS:
        raise UnreadableGroup(f"{company} : forme inattendue")
    if type(entry["sic"]) is not str:
        raise UnreadableGroup(f"{company} : forme inattendue")
    years, quarters = (
        read_company(company, entry[name]) if entry[name] is not None else None
        for name in ("years", "quarters")
    )
    recent = quarters or years
    if recent is None:
        raise UnreadableGroup(f"{company} : aucun compte")
    history = prepare_history(
        years.filed if years else None, quarters.filed if quarters else None, today
    )
    return CompanyRecord(company, recent.name, history, entry["sic"], tickers=recent.tickers)


def read_french_member(company: str, content: Mapping[str, Any], today: date) -> CompanyRecord:
    """Relit une société française, sans son cours. Ses comptes ne disent pas son métier.

    Args:
        company: Son code ISIN.
        content: Contenu du fichier des comptes français.
        today: Jour où l'on se place. Un rapport sorti après n'existe pas encore.

    Raises:
        UnreadableGroup: Elle n'y est pas.
        UnreadableAccounts: Ses comptes sont abîmés.
    """
    entry = content.get(company)
    if not isinstance(entry, Mapping):
        raise UnreadableGroup(f"{company} : absente")
    known = read_company(company, entry)
    return CompanyRecord(company, known.name, prepare_history(known.filed, None, today))


def same_business(company: str, content: Mapping[str, Any]) -> tuple[str, ...]:
    """Autres sociétés du même code SIC, vide s'il est inconnu.

    Args:
        company: Son numéro à la SEC.
        content: Contenu du fichier de son métier.
    """
    sic = content[company]["sic"]
    return tuple(
        other for other, entry in content.items() if other != company and entry["sic"] == sic != ""
    )
