"""Devises dans lesquelles Iris montre des cours, des tendances et un portefeuille."""

from __future__ import annotations

from enum import StrEnum


class Currency(StrEnum):
    """Devise choisie par la personne, dans l'ordre où elles sont proposées.

    Les idées ne sont cherchées qu'en euros et en dollars.
    """

    EURO = "EUR"
    DOLLAR = "USD"
    POUND = "GBP"
    SWISS_FRANC = "CHF"
    YEN = "JPY"
    CANADIAN_DOLLAR = "CAD"
    AUSTRALIAN_DOLLAR = "AUD"
    YUAN = "CNY"
