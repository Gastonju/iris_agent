"""Des chiffres étiquetés d'un rapport aux comptes, exercice par exercice.

Rien n'est deviné : un chiffre pour lequel le rapport se contredit est laissé de côté.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date

from modules.portfolio.entities.accounting_standard import (
    AccountingStandard,
    is_partial_revenue,
)
from modules.portfolio.entities.company_accounts import (
    COUNTED_IN_SHARES,
    NEVER_NEGATIVE,
    SHARES,
    CompanyAccounts,
    Figure,
    FiscalPeriod,
    Origin,
    Rejection,
)
from modules.portfolio.use_cases.fiscal_years import consecutive_years

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class TaggedAmount:
    """Un chiffre du groupe entier. Sans `start`, c'est une situation à la date `end`.

    `currency` vaut `SHARES` pour un nombre d'actions. `precision` est l'écart maximal entre le
    chiffre écrit et le vrai : 500 000 pour un chiffre arrondi au million.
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
    amounts = list(amounts)
    misleading = standard.misleading({item.tag for item in amounts})
    for item in amounts:
        if item.tag in misleading:
            continue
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
        tuple(_period(found, standard, currency, start, end) for start, end in years[currency]),
        standard.name,
    )


def _period(
    found: dict[_Key, list[TaggedAmount]],
    standard: AccountingStandard,
    currency: str,
    start: date,
    end: date,
) -> FiscalPeriod:
    figures: dict[Figure, float] = {}
    origins: dict[Figure, Origin] = {}
    rejected: dict[Figure, Rejection] = {}
    for names, first_day in ((standard.flows, start), (standard.balances, None)):
        for figure, tags in names.items():
            unit = SHARES if figure in COUNTED_IN_SHARES else currency
            candidates = (found.get((tag, unit, first_day, end)) for tag in tags)
            if not (known := [items for items in candidates if items]):
                continue
            amount = agreed_amount(known[0])
            others = (_most_precise(items).amount for items in known[1:])
            if amount is None:
                rejected[figure] = Rejection.SELF_CONTRADICTED
            elif standard.is_contradicted(figure, amount, others):
                rejected[figure] = Rejection.BELOW_PART
            elif has_impossible_sign(figure, amount):
                rejected[figure] = Rejection.UNEXPECTED_SIGN
            else:
                figures[figure] = amount
                origins[figure] = Origin(known[0][0].tag)
    return without_partial_revenue(FiscalPeriod(start, end, figures, origins, rejected))


def without_partial_revenue(period: FiscalPeriod) -> FiscalPeriod:
    """Retire les ventes d'une période quand elles n'en sont visiblement qu'une partie.

    Args:
        period: Exercice ou trimestre, avec tous ses chiffres.
    """
    if not is_partial_revenue(period.figures):
        return period
    return replace(
        period,
        figures={f: amount for f, amount in period.figures.items() if f is not Figure.REVENUE},
        origins={f: origin for f, origin in period.origins.items() if f is not Figure.REVENUE},
        rejected={**period.rejected, Figure.REVENUE: Rejection.BELOW_PART},
    )


def has_impossible_sign(figure: Figure, amount: float) -> bool:
    """Vrai pour une charge négative, ou pour une société sans aucune action.

    Un actif total négatif n'est pas concerné : il fait douter du rapport entier, pas d'un chiffre.

    Args:
        figure: Chiffre lu.
        amount: Sa valeur.
    """
    if figure in COUNTED_IN_SHARES:
        return amount <= 0
    return figure in NEVER_NEGATIVE and figure is not Figure.ASSETS and amount < 0


def _most_precise(same: list[TaggedAmount]) -> TaggedAmount:
    return min(same, key=lambda item: item.precision)


def agreed_amount(same: list[TaggedAmount]) -> float | None:
    """Chiffre le plus précis, ou `None` si le rapport se contredit au-delà des arrondis.

    Args:
        same: Le même chiffre, chaque fois que le rapport le donne.
    """
    best = _most_precise(same)
    if all(abs(i.amount - best.amount) <= i.precision + best.precision for i in same):
        return best.amount
    logger.debug("Chiffre contradictoire ignoré : %s au %s", best.tag, best.end)
    return None
