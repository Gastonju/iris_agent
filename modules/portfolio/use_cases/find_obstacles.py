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
from modules.portfolio.entities.idea import Announcement, Market, Obstacle
from modules.portfolio.entities.metric import Metric
from modules.portfolio.entities.official_filing import OfficialFiling
from modules.portfolio.entities.statement import APPROXIMATE, Amount, Caveat, Statement
from modules.portfolio.use_cases.calculate_metrics import (
    calculate_metric,
    year_before,
    yearly_growth,
)
from modules.portfolio.use_cases.derive_amounts import find_amount
from modules.portfolio.use_cases.metric_catalog import CATALOG
from modules.portfolio.use_cases.read_backlog import read_backlog
from modules.portfolio.use_cases.read_events import filing_obstacles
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
# Sparcero ne donne pas la moyenne diluée de la période, seulement le nombre écrit au rapport.
_SHARES = {
    Market.AMERICAN: Figure.DILUTED_SHARES,
    Market.WORLD: Figure.SHARES_OUTSTANDING,
}
# Une semaine de plus dans le trimestre gonfle les ventes d'un treizième.
_UNFAIR = APPROXIMATE | {Caveat.EXTRA_WEEK, Caveat.TINY_BASE}


def find_obstacles(
    quarters: Sequence[Statement],
    business: BusinessType,
    announcements: Iterable[Announcement],
    market: Market = Market.AMERICAN,
    filings: Iterable[OfficialFiling] = (),
) -> frozenset[Obstacle]:
    """Cherche toutes les raisons d'écarter une société.

    Args:
        quarters: Ses trimestres, ou ses semestres, du plus récent au plus ancien.
        business: Son métier.
        announcements: Ses annonces de résultats connues.
        market: Où ses comptes sont lus. Hors des États-Unis, ses annonces ne le sont pas : ce
            n'est pas un obstacle, mais un argument contre elle, toujours affiché.
        filings: Ses autres déclarations à la SEC de l'année écoulée.
    """
    if business in _NOT_SALES:
        return frozenset({Obstacle.OTHER_BUSINESS})
    latest = quarters[0]
    found = _in_the_accounts(quarters, business) | _in_the_shares(quarters, _SHARES[market])
    if market is Market.WORLD:
        return frozenset(found | _in_the_purchases(quarters) | _before_tax(latest))
    found |= _in_the_goodwill(quarters) | _in_the_announcements(quarters, announcements)
    found |= filing_obstacles(filings, latest.filing.published)
    return frozenset(found)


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
    # Peu de sociétés étiquettent leurs commandes : leur absence ne dit rien.
    backlog = yearly_growth(Figure.ORDER_BACKLOG, quarters[0], quarters)
    if backlog is not None and backlog < 0:
        found.add(Obstacle.FALLING_BACKLOG)
    return found


def _in_the_shares(quarters: Sequence[Statement], counted: Figure) -> set[Obstacle]:
    """Actions créées en masse : la croissance a été payée par les actionnaires."""
    # Un quatrième trimestre, déduit de l'année, n'a pas de nombre moyen d'actions.
    new_shares = next(
        (
            growth
            for quarter in quarters[:2]
            if (growth := yearly_growth(counted, quarter, quarters)) is not None
        ),
        None,
    )
    if new_shares is None or new_shares < _MOST_FEWER_SHARES:
        return {Obstacle.UNCLEAR_ACCOUNTS}
    return {Obstacle.DILUTION} if new_shares > _MOST_NEW_SHARES else set()


def _in_the_goodwill(quarters: Sequence[Statement]) -> set[Obstacle]:
    """Sociétés rachetées, d'après le prix payé que garde le bilan.

    Une société rachetée pendant le trimestre d'il y a un an n'a mis qu'une partie de ses ventes
    dans ce trimestre-là : elle gonfle encore la hausse. Le bilan qui l'ouvre compte donc aussi.
    Celui qui le ferme reste : une perte de valeur entre les deux cacherait un rachat fait depuis.
    """
    latest, before = quarters[0], year_before(quarters[0], quarters)
    if before is None or Figure.ASSETS not in latest.amounts:
        return {Obstacle.UNCLEAR_ACCOUNTS}
    if Figure.GOODWILL in {*latest.rejected, *before.rejected}:
        return {Obstacle.UNCLEAR_ACCOUNTS}
    known = [latest, before]
    opening = before.opening
    # Un bilan d'ouverture qui manque, souvent celui d'une société arrivée depuis en bourse, ne
    # prouve aucun rachat : sans total de l'actif, une ligne absente n'est pas un zéro.
    if opening and Figure.ASSETS in opening.amounts and Figure.GOODWILL not in opening.rejected:
        known.append(opening)
    # Sans ligne à ce nom, une société n'a rien racheté : c'est bien zéro.
    bought, *already = (
        statement.amounts[Figure.GOODWILL].value
        if Figure.GOODWILL in statement.amounts
        else Decimal(0)
        for statement in known
    )
    too_much = bought - min(already) > latest.amounts[Figure.ASSETS].value * _MOST_BOUGHT
    return {Obstacle.BOUGHT_GROWTH} if too_much else set()


def _before_tax(latest: Statement) -> set[Obstacle]:
    """Perte avant impôt, là où le résultat opérationnel n'est qu'approché.

    Ajouter les intérêts à une perte peut la changer en bénéfice, à quelques points de marge près :
    dans le doute, la société est écartée.
    """
    income = latest.amounts.get(Figure.PRETAX_INCOME)
    if income is None:
        return {Obstacle.UNCLEAR_ACCOUNTS}
    return {Obstacle.OPERATING_LOSS} if income.value < 0 else set()


def _in_the_purchases(half_years: Sequence[Statement]) -> set[Obstacle]:
    """Sociétés rachetées, d'après l'argent sorti en douze mois."""
    assets = half_years[0].amounts.get(Figure.ASSETS)
    if assets is None:
        return {Obstacle.UNCLEAR_ACCOUNTS}
    spent = sum((amount.value for amount in purchases(half_years)), Decimal(0))
    return {Obstacle.BOUGHT_GROWTH} if spent > assets.value * _MOST_BOUGHT else set()


def purchases(half_years: Sequence[Statement]) -> tuple[Amount, ...]:
    """Argent dépensé en rachats sur douze mois : moins de deux montants si la source se tait.

    Args:
        half_years: Semestres de la société, du plus récent au plus ancien.
    """
    known = (half.amounts.get(Figure.ACQUISITIONS) for half in half_years[:2])
    return tuple(amount for amount in known if amount is not None)


def _in_the_announcements(
    quarters: Sequence[Statement], announcements: Iterable[Announcement]
) -> set[Obstacle]:
    latest = quarters[0]
    since = announced_since(latest, announcements)
    if not since:
        return {Obstacle.NO_ANNOUNCEMENT}
    found = set()
    if since[-1].day > latest.filing.published + _ACCOUNTS_FOLLOW_WITHIN:
        found.add(Obstacle.NEWER_ANNOUNCEMENT)
    if read_guidance(announcement.text for announcement in since) is Guidance.LOWERED:
        found.add(Obstacle.LOWERED_GUIDANCE)
    # Les comptes passent d'abord : le texte ne sert que s'ils ne disent rien des commandes.
    if yearly_growth(Figure.ORDER_BACKLOG, latest, quarters) is None:
        backlog = read_backlog(since, latest.end)
        if backlog is not None and backlog.value < 0:
            found.add(Obstacle.FALLING_BACKLOG)
    return found
