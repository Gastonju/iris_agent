"""Devises dans lesquelles Iris cherche des idées et montre des cours."""

from __future__ import annotations

from enum import StrEnum


class Currency(StrEnum):
    """Devise d'une liste d'idées, dans l'ordre où elles sont proposées."""

    EURO = "EUR"
    DOLLAR = "USD"
