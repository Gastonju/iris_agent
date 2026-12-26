"""Ce qui explique la chute d'une société en croissance, ou empêche de la juger.

Le tri ne cherche pas de bonnes nouvelles : il cherche une raison de dire non. Un chiffre absent est
une de ces raisons.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import timedelta
from decimal import Decimal

from modules.portfolio.entities.business import FINANCIAL, BusinessType
from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.idea import Announcement, Obstacle
from modules.portfolio.entities.metric import Metric
from modules.portfolio.entities.statement import APPROXIMATE, Amount, Caveat, Statement
from modules.portfolio.use_cases.calculate_metrics import (
    calculate_metric,
    year_before,
    yearly_growth,
)
from modules.portfolio.use_cases.derive_amounts import find_amount
from modules.portfolio.use_cases.metric_catalog import CATALOG
from modules.portfolio.use_cases.read_guidance import Guidance, read_guidance

_DEFINITIONS = {definition.id: definition for definition in CATALOG}
_NOT_SALES = FINANCIAL | {BusinessType.REAL_ESTATE}
_MOST_NEW_SHARES = Decimal("0.10")
# Peu de sociétés rachètent plus d'un cinquième de leurs actions en un an : au-delà, c'est un
# regroupement d'actions, qui cacherait celles qui viennent d'être créées.
_MOST_FEWER_SHARES = Decimal("-0.20")
_MOST_BOUGHT = Decimal("0.05")
_WORST_MARGIN_CHANGE = Decimal("-0.02")
_WORST_SLOWDOWN = Decimal("-0.02")
_ACCOUNTS_FOLLOW_WITHIN = timedelta(days=30)
# Une semaine de plus dans le trimestre gonfle les ventes d'un treizième.
_UNFAIR = APPROXIMATE | {Caveat.EXTRA_WEEK, Caveat.TINY_BASE}


def find_obstacles(
    quarters: Sequence[Statement],
    business: BusinessType,
    announcements: Iterable[Announcement],
) -> frozenset[Obstacle]:
    """Cherche toutes les raisons d'écarter une société.

    Args:
        quarters: Ses trimestres, du plus récent au plus ancien.
        business: Son métier.
        announcements: Ses annonces de résultats connues.
    """
    if business in _NOT_SALES:
        return frozenset({Obstacle.OTHER_BUSINESS})
    latest = quarters[0]
    return frozenset(
        {
            *_in_the_accounts(quarters, business),
            *_in_the_shares(quarters),
            *_in_the_announcements(latest, announcements),
        }
    )


def measure_quarter(name: str, quarters: Sequence[Statement], business: BusinessType) -> Metric:
    """Calcule un indicateur du catalogue sur le trimestre le plus récent."""
    return calculate_metric(_DEFINITIONS[name], quarters[0], quarters, business)


def announced_since(
    latest: Statement, announcements: Iterable[Announcement]
) -> tuple[Announcement, ...]:
    """Annonces faites depuis la fin d'un trimestre, de la plus ancienne à la plus récente."""
    return tuple(sorted((a for a in announcements if a.day > latest.end), key=lambda a: a.day))


def _in_the_accounts(quarters: Sequence[Statement], business: BusinessType) -> set[Obstacle]:
    limits = (
        ("revenue_growth_acceleration", _WORST_SLOWDOWN, Obstacle.SLOWING_GROWTH),
        ("operating_margin", Decimal(0), Obstacle.OPERATING_LOSS),
        ("operating_margin_change", _WORST_MARGIN_CHANGE, Obstacle.FALLING_MARGIN),
    )
    found = set()
    for name, least, obstacle in limits:
        metric = measure_quarter(name, quarters, business)
        if metric.value is None or metric.caveats & _UNFAIR:
            found.add(Obstacle.UNCLEAR_ACCOUNTS)
        elif metric.value < least:
            found.add(obstacle)
    cash = find_amount(quarters[0], Figure.OPERATING_CASH_FLOW)
    if not isinstance(cash, Amount):
        found.add(Obstacle.UNCLEAR_ACCOUNTS)
    elif cash.value < 0:
        found.add(Obstacle.CASH_GOES_OUT)
    # Peu de sociétés publient leurs commandes : leur absence ne dit rien.
    backlog = yearly_growth(Figure.ORDER_BACKLOG, quarters[0], quarters)
    if backlog is not None and backlog < 0:
        found.add(Obstacle.FALLING_BACKLOG)
    return found


def _in_the_shares(quarters: Sequence[Statement]) -> set[Obstacle]:
    """Actions créées en masse, et sociétés rachetées : la croissance a été payée."""
    found = set()
    # Un quatrième trimestre, déduit de l'année, n'a pas de nombre moyen d'actions.
    new_shares = next(
        (
            growth
            for quarter in quarters[:2]
            if (growth := yearly_growth(Figure.DILUTED_SHARES, quarter, quarters)) is not None
        ),
        None,
    )
    if new_shares is None or new_shares < _MOST_FEWER_SHARES:
        found.add(Obstacle.UNCLEAR_ACCOUNTS)
    elif new_shares > _MOST_NEW_SHARES:
        found.add(Obstacle.DILUTION)

    latest, before = quarters[0], year_before(quarters[0], quarters)
    if before is None or Figure.ASSETS not in latest.amounts:
        return found | {Obstacle.UNCLEAR_ACCOUNTS}
    if Figure.GOODWILL in {*latest.rejected, *before.rejected}:
        return found | {Obstacle.UNCLEAR_ACCOUNTS}
    # Sans ligne à ce nom, une société n'a rien racheté : c'est bien zéro.
    bought, already = (
        statement.amounts[Figure.GOODWILL].value
        if Figure.GOODWILL in statement.amounts
        else Decimal(0)
        for statement in (latest, before)
    )
    if bought - already > latest.amounts[Figure.ASSETS].value * _MOST_BOUGHT:
        found.add(Obstacle.BOUGHT_GROWTH)
    return found


def _in_the_announcements(
    latest: Statement, announcements: Iterable[Announcement]
) -> set[Obstacle]:
    since = announced_since(latest, announcements)
    if not since:
        return {Obstacle.NO_ANNOUNCEMENT}
    found = set()
    if since[-1].day > latest.filing.published + _ACCOUNTS_FOLLOW_WITHIN:
        found.add(Obstacle.NEWER_ANNOUNCEMENT)
    if read_guidance(announcement.text for announcement in since) is Guidance.LOWERED:
        found.add(Obstacle.LOWERED_GUIDANCE)
    return found
