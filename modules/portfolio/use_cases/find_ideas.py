"""Tri des sociétés : ventes en forte hausse, action en forte chute, aucune raison visible.

Les mêmes règles pour toutes les sociétés, et la même liste pour tout le monde : rien ici ne connaît
l'utilisateur. Essai sur les cours du 24 décembre 2026 : 1 005 sociétés lisibles, 263 en
forte croissance, dont 98 en forte chute, dont 13 sans raison visible.
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.idea import (
    Candidate,
    Idea,
    IdeaSearch,
    Listing,
    Obstacle,
    SearchSteps,
)
from modules.portfolio.entities.statement import Statement, StatementHistory
from modules.portfolio.use_cases.calculate_metrics import yearly_growth
from modules.portfolio.use_cases.find_doubts import find_doubts
from modules.portfolio.use_cases.find_obstacles import (
    announced_since,
    find_obstacles,
    measure_quarter,
)
from modules.portfolio.use_cases.follow_prices import Decline, measure_decline, moves_together
from modules.portfolio.use_cases.identify_business import identify_business
from modules.portfolio.use_cases.read_guidance import Guidance, read_guidance

MOST_IDEAS = 3
_CURRENCY = "USD"
_OLDEST_QUARTER = timedelta(days=150)
_OLDEST_PRICE = timedelta(days=7)
_RECENT_TRADES = timedelta(days=30)
# En euros par jour. En dessous, le cours européen d'une action américaine ne suit plus le vrai.
_LEAST_TRADED = 1_000
_LEAST_SALES = 25_000_000
_LEAST_GROWTH = Decimal("0.25")
_LEAST_FALL = -0.30
_BACKLOG_UP = 0.10
# Trois chiffres d'un code SIC : assez précis pour un métier, assez large pour avoir des voisins.
_SECTOR_DIGITS = 3
_FEWEST_NEIGHBOURS = 5
_SAME_BET = 0.4
_QUARTER = timedelta(days=91)
_YEAR_DAYS = 365
_SAME_DAY_MARGIN = 20
# Délais que la loi américaine laisse aux plus petites sociétés. Les grandes ont moins de temps, et
# un délai qui finit un week-end est repoussé de quelques jours.
_QUARTER_DEADLINE = timedelta(days=45)
_YEAR_DEADLINE = timedelta(days=90)


@dataclass(frozen=True)
class _Case:
    """Une société dont les comptes et le cours sont récents et lisibles."""

    candidate: Candidate
    listing: Listing
    business: BusinessType
    revenue: Decimal
    growth: Decimal
    decline: Decline

    @property
    def quarters(self) -> tuple[Statement, ...]:
        return self.candidate.history.quarters


def find_ideas(candidates: Iterable[Candidate], today: date) -> IdeaSearch:
    """Garde les sociétés dont la chute n'a pas de raison visible.

    Args:
        candidates: Toutes les sociétés connues.
        today: Jour du tri.

    Returns:
        Les idées, la plus appuyée en premier, et le compte des étapes. Une liste vide est une
        réponse normale : aucun seuil ne baisse pour la remplir.
    """
    examined = [case for c in candidates if (case := _examine(c, today))]
    growing = [case for case in examined if case.growth > _LEAST_GROWTH]
    fallen = [case for case in growing if case.decline.fall <= _LEAST_FALL]
    sector_falls = _falls_by_sector(examined)
    obstacles: Counter[Obstacle] = Counter()
    kept = []
    for case in fallen:
        found = find_obstacles(case.quarters, case.business, case.candidate.announcements)
        obstacles.update(found)
        if not found:
            kept.append(case)
    ideas = [_describe(case, sector_falls.get(_sector(case))) for case in kept]
    together = _same_bets(kept)
    ranked = sorted(
        (replace(idea, moves_with=together[idea.company]) for idea in ideas), key=_strongest_first
    )
    steps = SearchSteps(len(examined), len(growing), len(fallen), dict(obstacles))
    return IdeaSearch(tuple(ranked), steps)


def choose_ideas(ideas: Sequence[Idea]) -> tuple[Idea, ...]:
    """Garde les premières idées, sans jamais prendre deux fois le même pari.

    Args:
        ideas: Idées, la plus appuyée en premier.
    """
    chosen: list[Idea] = []
    for idea in ideas:
        if len(chosen) == MOST_IDEAS:
            break
        if not any(other.company in idea.moves_with for other in chosen):
            chosen.append(idea)
    return tuple(chosen)


def _examine(candidate: Candidate, today: date) -> _Case | None:
    history = candidate.history
    if not history.quarters:
        return None
    latest = history.quarters[0]
    if latest.currency != _CURRENCY or today - latest.end > _OLDEST_QUARTER:
        return None
    revenue = latest.amounts.get(Figure.REVENUE)
    growth = yearly_growth(Figure.REVENUE, latest, history.quarters)
    if revenue is None or growth is None or revenue.value < _LEAST_SALES:
        return None
    listing = _most_traded(candidate.listings, today)
    decline = measure_decline(closes(listing), listing.jumps) if listing else None
    if listing is None or decline is None:
        return None
    business = identify_business(_widest(history), candidate.sic)
    return _Case(candidate, listing, business, revenue.value, growth, decline)


def _widest(history: StatementHistory) -> Statement:
    """Relevé le plus long : un métier se reconnaît mieux sur un an."""
    return (*history.trailing_years, *history.years, *history.quarters)[0]


def _most_traded(listings: Iterable[Listing], today: date) -> Listing | None:
    """Titre le plus échangé d'une société, s'il s'échange assez pour avoir un vrai cours."""
    best, most = None, 0.0
    for listing in listings:
        recent = [p.turnover for d, p in listing.prices.items() if d >= today - _RECENT_TRADES]
        fresh = any(day >= today - _OLDEST_PRICE for day in listing.prices)
        if fresh and statistics.median(recent) >= _LEAST_TRADED and sum(recent) > most:
            best, most = listing, sum(recent)
    return best


def closes(listing: Listing) -> Mapping[date, float]:
    """Cours de clôture d'un titre, par jour."""
    return {day: price.close for day, price in listing.prices.items()}


def _sector(case: _Case) -> str:
    return case.candidate.sic[:_SECTOR_DIGITS]


def _falls_by_sector(cases: Iterable[_Case]) -> dict[str, float]:
    """Chute du milieu de chaque métier : la moitié de ses sociétés ont fait pire."""
    falls = defaultdict(list)
    for case in cases:
        if case.candidate.sic:
            falls[_sector(case)].append(case.decline.fall)
    return {
        sector: statistics.median(known)
        for sector, known in falls.items()
        if len(known) >= _FEWEST_NEIGHBOURS
    }


def _same_bets(cases: Sequence[_Case]) -> dict[str, tuple[str, ...]]:
    """Pour chaque société, les autres dont l'action bouge comme la sienne.

    Deux actions qu'on ne peut pas comparer sont tenues pour un seul pari, par prudence.
    """
    together: dict[str, list[str]] = {case.candidate.company: [] for case in cases}
    for index, one in enumerate(cases):
        for other in cases[:index]:
            link = moves_together(
                (closes(one.listing), one.listing.jumps),
                (closes(other.listing), other.listing.jumps),
            )
            if link is None or link > _SAME_BET:
                together[one.candidate.company].append(other.candidate.company)
                together[other.candidate.company].append(one.candidate.company)
    return {company: tuple(sorted(others)) for company, others in together.items()}


def _strongest_first(idea: Idea) -> tuple[int, float]:
    """Les idées appuyées par la direction ou les commandes d'abord, puis les plus grandes."""
    backlog_up = idea.backlog_growth is not None and idea.backlog_growth > _BACKLOG_UP
    return -(idea.guidance_raised + backlog_up), -idea.revenue


def _describe(case: _Case, sector_fall: float | None) -> Idea:
    """Fige tout ce qui sera montré. Rien n'est vide : `find_obstacles` a écarté ces cas."""
    candidate, quarters = case.candidate, case.quarters
    latest = quarters[0]
    since = announced_since(latest, candidate.announcements)
    margin, margin_change, acceleration = (
        measure_quarter(name, quarters, case.business).value or Decimal(0)
        for name in ("operating_margin", "operating_margin_change", "revenue_growth_acceleration")
    )
    backlog = yearly_growth(Figure.ORDER_BACKLOG, latest, quarters)
    return Idea(
        company=candidate.company,
        name=candidate.name,
        ticker=case.listing.ticker,
        isin=case.listing.isin,
        sic=candidate.sic,
        quarter_end=latest.end,
        accounts_day=latest.filing.published,
        accounts_source=latest.filing.source,
        announcement_day=since[-1].day,
        announcement_source=since[-1].source,
        currency=latest.currency,
        revenue=float(case.revenue),
        growth=float(case.growth),
        growth_before=float(case.growth - acceleration),
        margin=float(margin),
        margin_before=float(margin - margin_change),
        backlog_growth=None if backlog is None else float(backlog),
        guidance_raised=read_guidance(a.text for a in since) is Guidance.RAISED,
        price_day=case.decline.day,
        price=case.decline.price,
        high_day=case.decline.high_day,
        high=case.decline.high,
        arguments=find_doubts(candidate.history, case.business, sector_fall),
        next_accounts_by=_next_deadline(candidate.history),
    )


def _next_deadline(history: StatementHistory) -> date:
    """Dernier jour que la loi laisse à la société pour sortir ses prochains comptes."""
    end = history.quarters[0].end + _QUARTER
    if not history.years:
        return end + _YEAR_DEADLINE
    days_since_year_end = (end - history.years[0].end).days % _YEAR_DAYS
    closes_the_year = min(days_since_year_end, _YEAR_DAYS - days_since_year_end) <= _SAME_DAY_MARGIN
    return end + (_YEAR_DEADLINE if closes_the_year else _QUARTER_DEADLINE)
