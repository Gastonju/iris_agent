"""Titre qu'on peut acheter en bourse : une action, un certificat d'action ou un ETF."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class SecurityKind(StrEnum):
    """Nature d'un titre."""

    SHARE = "share"
    # Titre d'une banque qui garde l'action étrangère à la place de l'acheteur (ADR, GDR).
    RECEIPT = "receipt"
    FUND = "fund"


class Income(StrEnum):
    """Ce qu'un ETF fait des dividendes qu'il reçoit."""

    KEPT = "kept"
    PAID = "paid"
    # Les documents ne le disent pas, ou se contredisent.
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Security:
    """Un titre de la liste officielle.

    Attributes:
        isin: Son code, unique au monde.
        name: Son nom, sans les mentions techniques que des bourses y ajoutent.
        kind: Sa nature.
        income: Ce qu'un ETF fait des dividendes. `None` pour une action.
        places: Nombre de lieux d'Europe où il s'échange. Un grand nombre signale un titre connu.
        aliases: Mots que d'autres bourses emploient pour lui, en minuscules, comme « bmw » pour
            Bayerische Motoren Werke.
        issuer: Code LEI de la société qui l'a émis, vide s'il n'est pas sûr.
    """

    isin: str
    name: str
    kind: SecurityKind
    income: Income | None
    places: int
    aliases: tuple[str, ...] = ()
    issuer: str = ""
