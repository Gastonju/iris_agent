"""Source de données que la personne branche elle-même, avec son propre compte."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any


class SourceProblem(StrEnum):
    """Pourquoi une source ne se branche pas, ou ne répond pas."""

    ADDRESS = "address"
    OFFLINE = "offline"
    KEY = "key"
    LIMIT = "limit"
    # Elle ne parle pas le protocole attendu, ou sa réponse ne se lit pas.
    UNREADABLE = "unreadable"
    # Aucun outil qui se contente de lire et à qui il suffit de nommer une société.
    NOTHING_USABLE = "nothing_usable"
    TOO_MANY = "too_many"
    NOT_SAVED = "not_saved"


class CompanyCode(StrEnum):
    """Façon de nommer une société que l'outil attend."""

    TICKER = "ticker"
    ISIN = "isin"
    NAME = "name"


@dataclass(frozen=True)
class SourceTool:
    """Une question que la source sait recevoir. Ses textes viennent d'elle.

    Attributes:
        name: Son nom, tel que la source l'attend.
        title: Son nom pour la personne.
        description: Ce qu'il donne, d'après la source. Peut être vide.
        argument: Champ où écrire la société.
        wants: Comment la nommer.
        fixed: Autres champs obligatoires, avec la valeur que la source propose.
        allowed_on: Jour où la personne l'a autorisé, `None` tant qu'elle ne l'a pas fait.
    """

    name: str
    title: str
    description: str
    argument: str
    wants: CompanyCode
    fixed: Mapping[str, Any] = field(default_factory=dict)
    allowed_on: date | None = None


@dataclass(frozen=True)
class DataSource:
    """Une source branchée. Sa clé est dans le trousseau du système, jamais ici.

    Attributes:
        key: Empreinte de son adresse.
        address: Son adresse.
        name: Son site.
        tools: Ce qu'elle sait recevoir.
        added_on: Jour où elle a été branchée.
    """

    key: str
    address: str
    name: str
    tools: tuple[SourceTool, ...]
    added_on: date
