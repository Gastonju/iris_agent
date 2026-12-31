"""Catégories d'une opération."""

from __future__ import annotations

from enum import StrEnum


class Category(StrEnum):
    """À quoi sert une opération."""

    GROCERIES = "groceries"
    HOUSING = "housing"
    TRANSPORT = "transport"
    OUTINGS = "outings"
    SHOPPING = "shopping"
    SUBSCRIPTIONS = "subscriptions"
    HEALTH = "health"
    EDUCATION = "education"
    TRAVEL = "travel"
    INSURANCE = "insurance"
    TAXES = "taxes"
    BANK_FEES = "bank_fees"
    CASH = "cash"
    # Vers quelqu'un, ou rendu par lui : le libellé ne dit pas pourquoi.
    TRANSFERS = "transfers"
    OTHER = "other"
    INCOME = "income"
    # Entre ses propres comptes, épargne comprise : ni dépense ni revenu.
    INTERNAL = "internal"
    # Iris ne sait pas : jamais deviné en silence.
    TO_SORT = "to_sort"


# Celles qui peuvent avoir un budget. Un montant positif y est un remboursement.
SPENDING = tuple(
    category
    for category in Category
    if category not in (Category.INCOME, Category.INTERNAL, Category.TO_SORT)
)
# Celles que la personne peut choisir.
CHOICES = (*SPENDING, Category.INCOME, Category.INTERNAL)
