"""Contrôle de cohérence des comptes lus, avant de les montrer ou de les publier."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import date

from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    FiscalPeriod,
    Rejection,
)
from modules.portfolio.use_cases.fiscal_years import LONGEST_YEAR_DAYS, SHORTEST_YEAR_DAYS

# Deux totaux arrondis chacun de leur côté peuvent différer un peu.
_ROUNDING = 0.001
_INCOME_PER_SHARE = (Figure.EPS_BASIC, Figure.EPS_DILUTED)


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


def without_wrong_signs(accounts: CompanyAccounts) -> CompanyAccounts:
    """Retire le bénéfice par action écrit avec le mauvais signe, et garde le reste des comptes.

    Des sociétés en perte oublient le signe moins de leur perte par action. Le total doit être
    confirmé par un deuxième chiffre du rapport : à un contre un, rien ne dit lequel est faux.

    Args:
        accounts: Comptes lus dans un rapport.
    """
    return replace(accounts, periods=tuple(_without_wrong_signs(p) for p in accounts.periods))


def _without_wrong_signs(year: FiscalPeriod) -> FiscalPeriod:
    figures = year.figures
    income, confirmation = _income_for_shares(figures), figures.get(Figure.NET_INCOME)
    if not income or not confirmation or _opposite_signs(income, confirmation):
        return year
    wrong = {f for f in _INCOME_PER_SHARE if _opposite_signs(income, figures.get(f))}
    return replace(
        year,
        figures={f: amount for f, amount in figures.items() if f not in wrong},
        origins={f: origin for f, origin in year.origins.items() if f not in wrong},
        rejected={**year.rejected, **dict.fromkeys(wrong, Rejection.UNEXPECTED_SIGN)},
    )


def _income_for_shares(figures: Mapping[Figure, float]) -> float | None:
    """Bénéfice qui revient aux actions ordinaires.

    Les actionnaires prioritaires peuvent prendre tout le bénéfice, et plus encore.
    """
    return figures.get(Figure.NET_INCOME_COMMON, figures.get(Figure.NET_INCOME_GROUP))


def _opposite_signs(first: float | None, second: float | None) -> bool:
    if not first or not second:
        return False
    return (first > 0) != (second > 0)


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
    group = figures.get(Figure.NET_INCOME_GROUP)
    common = figures.get(Figure.NET_INCOME_COMMON)
    if group and common and abs(group + common) <= _ROUNDING * abs(group):
        problems.append("même bénéfice écrit avec deux signes contraires")
    income = _income_for_shares(figures)
    if _opposite_signs(income, figures.get(Figure.EPS_BASIC)):
        problems.append("bénéfice et bénéfice par action de signes contraires")
    # Il faudrait moins d'une action : le montant total a été écrit dans la mauvaise case.
    per_share = (figures.get(figure) for figure in _INCOME_PER_SHARE)
    if income and any(value and abs(value) > abs(income) for value in per_share):
        problems.append("bénéfice par action plus grand que le bénéfice")
    return problems
