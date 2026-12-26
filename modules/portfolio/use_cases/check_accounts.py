"""Contrôle de cohérence des comptes lus, avant de les montrer ou de les publier."""

from __future__ import annotations

from datetime import date

from modules.portfolio.entities.company_accounts import CompanyAccounts, Figure, FiscalPeriod
from modules.portfolio.use_cases.fiscal_years import LONGEST_YEAR_DAYS, SHORTEST_YEAR_DAYS

# Deux totaux arrondis chacun de leur côté peuvent différer un peu.
_ROUNDING = 0.001


def find_problems(accounts: CompanyAccounts, today: date) -> list[str]:
    """Cherche ce qui trahit une mauvaise lecture ou un document incomplet.

    Args:
        accounts: Comptes à contrôler.
        today: Date du jour, pour refuser un exercice qui n'est pas fini.

    Returns:
        Une phrase par problème, vide si tout est cohérent.
    """
    problems = [] if accounts.periods else ["aucun exercice"]
    for year in accounts.periods:
        problems += [f"exercice {year.end} : {text}" for text in _year_problems(year, today)]
    return problems


def _year_problems(year: FiscalPeriod, today: date) -> list[str]:
    figures = year.figures
    problems = []
    if year.end > today:
        problems.append("pas encore terminé")
    if not SHORTEST_YEAR_DAYS <= (year.end - year.start).days <= LONGEST_YEAR_DAYS:
        problems.append("durée anormale")
    assets, funding = figures.get(Figure.ASSETS), figures.get(Figure.EQUITY_AND_LIABILITIES)
    if assets is not None and assets <= 0:
        problems.append("total du bilan nul ou négatif")
    if assets and funding is not None and abs(assets - funding) > _ROUNDING * abs(assets):
        problems.append("bilan déséquilibré")
    # Les actionnaires prioritaires peuvent prendre tout le bénéfice, et plus encore.
    group = figures.get(Figure.NET_INCOME_GROUP)
    common = figures.get(Figure.NET_INCOME_COMMON)
    if group and common and abs(group + common) <= _ROUNDING * abs(group):
        problems.append("même bénéfice écrit avec deux signes contraires")
    income = group if common is None else common
    per_share = figures.get(Figure.EPS_BASIC)
    if income and per_share and (income > 0) != (per_share > 0):
        problems.append("bénéfice et bénéfice par action de signes contraires")
    # Il faudrait moins d'une action : le montant total a été écrit dans la mauvaise case.
    shares = (per_share, figures.get(Figure.EPS_DILUTED))
    if income and any(value and abs(value) > abs(income) for value in shares):
        problems.append("bénéfice par action plus grand que le bénéfice")
    return problems
