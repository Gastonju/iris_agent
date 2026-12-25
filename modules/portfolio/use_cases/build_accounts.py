"""Des chiffres étiquetés d'un rapport aux comptes, exercice par exercice.

Rien n'est deviné : un chiffre pour lequel le rapport se contredit est laissé de côté.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from modules.portfolio.entities.accounting_standard import AccountingStandard
from modules.portfolio.entities.company_accounts import CompanyAccounts, Figure, FiscalYear
from modules.portfolio.use_cases.fiscal_years import consecutive_years

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class TaggedAmount:
    """Un chiffre du groupe entier. Sans `start`, c'est une situation à la date `end`.

    `precision` est l'écart maximal entre le chiffre écrit et le vrai : 500 000 pour un
    chiffre arrondi au million.
    """

    tag: str
    currency: str
    start: date | None
    end: date
    amount: float
    precision: float = 0.0


_Key = tuple[str, str, date | None, date]


def build_accounts(
    amounts: Iterable[TaggedAmount], standard: AccountingStandard
) -> CompanyAccounts | None:
    """Range les chiffres d'un rapport par exercice, dans la devise de la société.

    Args:
        amounts: Chiffres du rapport, dans n'importe quel ordre.
        standard: Norme comptable de leurs étiquettes.

    Returns:
        Les comptes, ou `None` si aucun exercice n'est reconnaissable.
    """
    found: dict[_Key, list[TaggedAmount]] = defaultdict(list)
    periods: dict[str, set[tuple[date, date]]] = defaultdict(set)
    for item in amounts:
        found[item.tag, item.currency, item.start, item.end].append(item)
        if item.start is not None and item.tag in standard.profit_tags:
            periods[item.currency].add((item.start, item.end))
    years = {currency: consecutive_years(dates) for currency, dates in periods.items()}
    if not any(years.values()):
        return None
    # Des groupes étrangers traduisent leur dernier exercice en dollars : la vraie devise est
    # celle qui couvre le plus d'exercices, puis le plus de chiffres.
    figures_in = {currency: sum(key[1] == currency for key in found) for currency in years}
    currency = max(years, key=lambda unit: (len(years[unit]), figures_in[unit]))
    return CompanyAccounts(
        currency,
        tuple(
            FiscalYear(start, end, _figures(found, standard, currency, start, end))
            for start, end in years[currency]
        ),
    )


def _figures(
    found: dict[_Key, list[TaggedAmount]],
    standard: AccountingStandard,
    currency: str,
    start: date,
    end: date,
) -> dict[Figure, float]:
    figures = {}
    for names, first_day in ((standard.flows, start), (standard.balances, None)):
        for figure, tags in names.items():
            candidates = (found.get((tag, currency, first_day, end)) for tag in tags)
            same = next((items for items in candidates if items), None)
            if same and (amount := _agreed_amount(same)) is not None:
                figures[figure] = amount
    return figures


def _agreed_amount(same: list[TaggedAmount]) -> float | None:
    """Chiffre le plus précis, ou `None` si le rapport se contredit au-delà des arrondis."""
    best = min(same, key=lambda item: item.precision)
    if all(abs(i.amount - best.amount) <= i.precision + best.precision for i in same):
        return best.amount
    logger.debug("Chiffre contradictoire ignoré : %s au %s", best.tag, best.end)
    return None
