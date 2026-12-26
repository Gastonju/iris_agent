"""Devises dans lesquelles Iris peut montrer un cours."""

from __future__ import annotations

from enum import StrEnum


class Currency(StrEnum):
    """Devise d'affichage, dans l'ordre où elles sont proposées."""

    EURO = "EUR"
    DOLLAR = "USD"
