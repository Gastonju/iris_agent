"""Contrôle de cohérence des comptes lus, avant de les montrer ou de les publier."""

from __future__ import annotations

from datetime import date

from modules.portfolio.entities.company_accounts import CompanyAccounts, Figure, FiscalYear

# Un changement de date de clôture donne un exercice plus court ou plus long.
_SHORTEST_YEAR_DAYS = 150
_LONGEST_YEAR_DAYS = 550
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
    problems = [] if accounts.years else ["aucun exercice"]
    for year in accounts.years:
        problems += [f"exercice {year.end} : {text}" for text in _year_problems(year, today)]
    return problems


def _year_problems(year: FiscalYear, today: date) -> list[str]:
    figures = year.figures
    problems = []
    if year.end > today:
        problems.append("pas encore terminé")
    if not _SHORTEST_YEAR_DAYS <= (year.end - year.start).days <= _LONGEST_YEAR_DAYS:
        problems.append("durée anormale")
    assets, funding = figures.get(Figure.ASSETS), figures.get(Figure.EQUITY_AND_LIABILITIES)
    if assets is not None and assets <= 0:
        problems.append("total du bilan nul ou négatif")
    if assets and funding is not None and abs(assets - funding) > _ROUNDING * abs(assets):
        problems.append("bilan déséquilibré")
    income, per_share = figures.get(Figure.NET_INCOME_GROUP), figures.get(Figure.EPS_BASIC)
    if income and per_share and (income > 0) != (per_share > 0):
        problems.append("bénéfice et bénéfice par action de signes contraires")
    return problems
