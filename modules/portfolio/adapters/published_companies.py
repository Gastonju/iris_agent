"""Relecture des métiers, des pays et de la nature des titres dans les fichiers communs."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from modules.portfolio.entities.quote import ShareKind


class UnreadableCompanies(Exception):
    """Un fichier de sociétés ou de titres n'a pas la forme attendue."""


@dataclass(frozen=True)
class CompanyOrigin:
    """Ce que la SEC dit d'une société, en dehors de ses comptes.

    Attributes:
        sic: Code de son métier, vide s'il est inconnu.
        country: Pays où elle est constituée, en deux lettres, vide s'il est inconnu.
    """

    sic: str = ""
    country: str = ""


def read_origins(rows: Iterable[Mapping[str, str]]) -> dict[str, CompanyOrigin]:
    """Métier et pays de chaque société, par numéro de la SEC.

    Args:
        rows: Lignes du fichier des sociétés.

    Raises:
        UnreadableCompanies: Une ligne est abîmée.
    """
    try:
        return {row["company"]: CompanyOrigin(row["sic"], row["country"]) for row in rows}
    except KeyError as error:
        raise UnreadableCompanies(f"colonne {error} absente") from error


def read_share_kinds(rows: Iterable[Mapping[str, str]]) -> dict[str, ShareKind]:
    """Nature de chaque titre, par code en bourse.

    Args:
        rows: Lignes du fichier des titres.

    Raises:
        UnreadableCompanies: Une ligne est abîmée.
    """
    try:
        return {row["ticker"]: ShareKind(row["kind"]) for row in rows}
    except (KeyError, ValueError) as error:
        raise UnreadableCompanies(f"titre illisible : {type(error).__name__}") from error
