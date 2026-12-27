"""Ce que les comptes d'une société disaient un jour passé, avec les seuls rapports déjà sortis."""

from __future__ import annotations

from datetime import date

from modules.portfolio.entities.profile import EarlierView, FinancialProfile
from modules.portfolio.use_cases.explain_price import known_statement
from modules.portfolio.use_cases.measure_company import measure_company


def look_back(profile: FinancialProfile, day: date) -> EarlierView | None:
    """Mesure les douze mois que tout le monde pouvait lire ce jour-là.

    Le cours n'y entre pas : seuls les comptes sont comparés à ceux d'aujourd'hui.

    Args:
        profile: La fiche d'aujourd'hui.
        day: Le jour voulu.

    Returns:
        `None` si aucun rapport d'avant ce jour n'est connu.
    """
    history, currency = profile.history, profile.statement.currency
    statement = known_statement(history, currency, day)
    if statement is None:
        return None
    others = history.of_kind(statement.kind)
    metrics = measure_company(statement, others, profile.company.business)
    return EarlierView(statement, tuple(metrics.values()))
