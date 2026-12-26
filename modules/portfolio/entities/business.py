"""Métier d'une société : un même indicateur n'a pas le même sens dans tous."""

from __future__ import annotations

from enum import StrEnum


class BusinessType(StrEnum):
    """Grande famille de métiers."""

    BANK = "bank"
    INSURER = "insurer"
    # Crédit, bourse et gestion d'actifs, sans dépôts.
    FINANCE = "finance"
    REAL_ESTATE = "real_estate"
    TECHNOLOGY = "technology"
    RETAIL = "retail"
    MANUFACTURING = "manufacturing"
    ENERGY = "energy"
    OTHER = "other"
    UNKNOWN = "unknown"


EVERY_BUSINESS = frozenset(BusinessType)
# L'argent est leur marchandise : leur dette, leur trésorerie et leurs intérêts ne se lisent pas
# comme ceux des autres.
LENDERS = frozenset({BusinessType.BANK, BusinessType.FINANCE})
NOT_A_LENDER = EVERY_BUSINESS - LENDERS
FINANCIAL = LENDERS | {BusinessType.INSURER}
NOT_FINANCIAL = EVERY_BUSINESS - FINANCIAL
# Un métier inconnu n'écarte rien : si le chiffre manque, l'indicateur le dira.
ONLY_BANKS = frozenset({BusinessType.BANK, BusinessType.UNKNOWN})
ONLY_INSURERS = frozenset({BusinessType.INSURER, BusinessType.UNKNOWN})
