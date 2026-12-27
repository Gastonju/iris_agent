"""Dit combien d'années de bénéfices on paie en achetant tout un indice.

Le rapport d'un indice n'est pas la moyenne des rapports de ses sociétés : une société qui ne gagne
presque rien aurait le sien à mille, et fausserait tout. On additionne donc ce que gagne chaque euro
placé, pertes comprises, puis on retourne le résultat.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

from modules.portfolio.entities.fund_contents import IndexContents
from modules.portfolio.entities.index_fund import IndexPrice
from modules.portfolio.entities.profile import CompanyRecord
from modules.portfolio.entities.statement import Amount, Measure
from modules.portfolio.use_cases.value_statement import choose_statement, value_statement

# En dessous, les sociétés sans comptes connus pourraient changer la réponse. Ce sont surtout celles
# d'un même pays, donc pas un tirage au hasard.
_LEAST_COVERED = 0.8


def price_index(contents: IndexContents, yields: Mapping[str, float]) -> IndexPrice | None:
    """Prix d'un indice face aux bénéfices de ses sociétés.

    Args:
        contents: Ce qu'il contient.
        yields: Bénéfice d'un an pour un euro d'action, par code ISIN. Négatif pour une perte.

    Returns:
        `None` si trop de sociétés sont inconnues, ou si l'ensemble perd de l'argent.
    """
    covered = earned = 0.0
    for company in contents.largest:
        found = next((yields[isin] for isin in company.isins if isin in yields), None)
        if found is not None:
            covered += company.weight
            earned += company.weight * found
    if covered < _LEAST_COVERED or earned <= 0:
        return None
    return IndexPrice(round(covered / earned, 1), round(covered, 4))


def earnings_yield(record: CompanyRecord, today: date) -> float | None:
    """Bénéfice d'un an pour un euro d'action, négatif pour une perte.

    Args:
        record: Une société, avec son dernier cours.
        today: Jour du calcul.

    Returns:
        `None` si le cours ou le bénéfice par action manque.
    """
    history, quote = record.history, record.quote
    statement = None if quote is None else choose_statement(history, quote.day)
    if quote is None or statement is None:
        return None
    every_year = (*history.years, *history.trailing_years)
    market = value_statement(statement, quote, today, record.rate, every_year).market
    price, earnings = market[Measure.PRICE], market[Measure.EARNINGS_PER_SHARE]
    if not isinstance(price, Amount) or not isinstance(earnings, Amount) or not price.value:
        return None
    return float(earnings.value / price.value)
