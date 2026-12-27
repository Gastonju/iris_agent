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


def saved_currency(value: object) -> Currency:
    """Devise enregistrée dans les réglages.

    Args:
        value: Ce qu'ils contiennent, qui a pu être modifié à la main.

    Returns:
        L'euro sans choix valable : c'est la devise des bourses où les cours sont lus.
    """
    return next((known for known in Currency if known == value), Currency.EURO)
