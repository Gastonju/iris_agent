"""Métier d'une société : un même indicateur n'a pas le même sens dans tous."""

from __future__ import annotations

from enum import StrEnum


class BusinessType(StrEnum):
    """Grande famille de métiers."""

    BANK = "bank"
    INSURER = "insurer"
    REAL_ESTATE = "real_estate"
    TECHNOLOGY = "technology"
    RETAIL = "retail"
    MANUFACTURING = "manufacturing"
    ENERGY = "energy"
    OTHER = "other"
    UNKNOWN = "unknown"


EVERY_BUSINESS = frozenset(BusinessType)
# L'argent est la marchandise d'une banque et d'un assureur : leur dette, leur trésorerie et leurs
# intérêts ne se lisent pas comme ceux des autres.
FINANCIAL = frozenset({BusinessType.BANK, BusinessType.INSURER})
NOT_FINANCIAL = EVERY_BUSINESS - FINANCIAL
NOT_A_BANK = EVERY_BUSINESS - {BusinessType.BANK}
