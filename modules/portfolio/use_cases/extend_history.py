"""Relier les rapports annuels successifs d'une société, pour voir plus loin que trois ans.

Un rapport ne redonne que deux ou trois exercices. Celui d'avant en donne un de plus, mais une
activité vendue, une règle changée ou une division d'actions a pu modifier la mesure entre les
deux. Un chiffre ancien n'est donc repris que si les deux rapports disent la même chose de lui
pour un exercice commun.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    Filing,
    FiscalPeriod,
    Origin,
    Rejection,
)
from modules.portfolio.use_cases.fiscal_years import follows

# Six exercices : de quoi mesurer une croissance sur cinq ans.
MOST_YEARS = 6
# Au-delà d'un arrondi, les deux rapports ne parlent plus de la même chose.
_ROUNDING = 0.005


@dataclass(frozen=True)
class FiledAccounts:
    """Comptes d'un rapport, avec sa date de sortie et son adresse."""

    accounts: CompanyAccounts
    filing: Filing


def extend_history(latest: CompanyAccounts, older: Iterable[FiledAccounts]) -> CompanyAccounts:
    """Ajoute les exercices que seuls des rapports plus anciens donnent.

    Args:
        latest: Comptes du rapport retenu, laissés tels quels.
        older: Ses rapports précédents, du plus récent au plus ancien.

    Returns:
        Les mêmes comptes, avec à la suite des exercices qui disent de quel rapport ils viennent.
    """
    years = list(latest.periods)
    broken: set[Figure] = set()
    for report in older:
        accounts = report.accounts
        if (accounts.currency, accounts.standard) != (latest.currency, latest.standard):
            continue
        shared = [(year, old) for year in years for old in accounts.periods if year.end == old.end]
        for old in accounts.periods:
            if len(years) >= MOST_YEARS:
                return replace(latest, periods=tuple(years))
            if follows(old.end, years[-1].start):
                year = _linked(old, shared, broken, report.filing)
                if not year.figures:
                    # Plus rien ne se compare : les exercices encore plus anciens non plus.
                    return replace(latest, periods=tuple(years))
                years.append(year)
    return replace(latest, periods=tuple(years))


def _linked(
    old: FiscalPeriod,
    shared: list[tuple[FiscalPeriod, FiscalPeriod]],
    broken: set[Figure],
    filing: Filing,
) -> FiscalPeriod:
    """Exercice ancien, réduit aux chiffres dont la mesure n'a pas changé depuis.

    `broken` retient les chiffres dont le fil est rompu : il ne se renoue pas plus loin.
    """
    figures: dict[Figure, float] = {}
    origins: dict[Figure, Origin] = {}
    rejected = dict(old.rejected)
    for figure, amount in old.figures.items():
        pairs = [
            (new.figures[figure], known.figures[figure])
            for new, known in shared
            if figure in new.figures and figure in known.figures
        ]
        if figure in broken or any(not _agree(*pair) for pair in pairs):
            broken.add(figure)
            rejected[figure] = Rejection.SCOPE_CHANGED
        elif pairs:
            figures[figure] = amount
            if figure in old.origins:
                origins[figure] = old.origins[figure]
    return FiscalPeriod(old.start, old.end, figures, origins, rejected, filing)


def _agree(first: float, second: float) -> bool:
    return abs(first - second) <= _ROUNDING * max(abs(first), abs(second))
