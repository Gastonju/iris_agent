"""Tous les indicateurs d'une société sur une période, et ce qui permet de la comparer."""

from __future__ import annotations

from collections.abc import Sequence

from modules.portfolio.entities.business import FINANCIAL, BusinessType
from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.comparison import ComparableCompany
from modules.portfolio.entities.metric import Category, Metric
from modules.portfolio.entities.statement import Statement
from modules.portfolio.use_cases.calculate_metrics import calculate_metric
from modules.portfolio.use_cases.identify_business import identify_business
from modules.portfolio.use_cases.metric_catalog import definitions_for


def measure_company(
    statement: Statement,
    others: Sequence[Statement] = (),
    business: BusinessType = BusinessType.UNKNOWN,
    valued: Statement | None = None,
) -> dict[str, Metric]:
    """Calcule tous les indicateurs qui ont un sens pour cette durée.

    Args:
        statement: Période mesurée.
        others: Relevés de même durée de la société, pour les comparaisons dans le temps.
        business: Son métier.
        valued: Relevé rapproché d'un cours. C'est parfois une période plus ancienne : le dernier
            cours connu peut dater d'avant la sortie des derniers comptes.

    Returns:
        Les indicateurs, par identifiant.
    """
    return {
        definition.id: calculate_metric(
            definition,
            valued if valued and definition.category is Category.VALUATION else statement,
            others,
            business,
        )
        for definition in definitions_for(statement.kind)
    }


def describe_company(
    company: str, name: str, statement: Statement, sic: str = ""
) -> ComparableCompany:
    """Résume ce qui décide si une société se compare à une autre.

    Args:
        company: Son code.
        name: Son nom.
        statement: Douze mois de comptes.
        sic: Son code SIC, vide s'il est inconnu.
    """
    business = identify_business(statement, sic)
    size = statement.amounts.get(Figure.ASSETS if business in FINANCIAL else Figure.REVENUE)
    return ComparableCompany(
        company,
        name,
        business,
        sic,
        statement.end,
        statement.standard,
        statement.currency,
        size.value if size else None,
    )
