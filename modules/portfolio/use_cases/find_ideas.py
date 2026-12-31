"""Tri des sociétés : ventes en forte hausse, action en forte chute, aucune raison visible.

Les mêmes règles pour toutes les sociétés d'un marché, et la même liste pour tout le monde : rien
ici ne connaît l'utilisateur. Essai sur les cours du 24 décembre 2026, aux États-Unis : 1 005
sociétés lisibles, 263 en forte croissance, dont 98 en forte chute, dont 13 sans raison visible.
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
    Announcement,
    Candidate,
    ChangeRange,
    Idea,
    IdeaSearch,
    Listing,
    Market,
    Obstacle,
    Region,
    SearchSteps,
)
from modules.portfolio.entities.metric import Metric
from modules.portfolio.entities.price_story import Method
from modules.portfolio.entities.profile import CompanyRecord, FinancialProfile
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.entities.statement import Statement, StatementHistory
from modules.portfolio.use_cases.build_financial_profile import build_financial_profile
from modules.portfolio.use_cases.calculate_metrics import yearly_growth
from modules.portfolio.use_cases.count_bets import count_bets
from modules.portfolio.use_cases.expect_growth import past_growth
from modules.portfolio.use_cases.explain_price import closes_the_year, next_report
from modules.portfolio.use_cases.find_doubts import find_doubts
from modules.portfolio.use_cases.find_neighbours import measure_neighbours
from modules.portfolio.use_cases.find_obstacles import (
    announced_since,
    find_obstacles,
    measure_quarter,
)
from modules.portfolio.use_cases.follow_prices import (
    SAME_BET,
    Decline,
    SharePrices,
    measure_decline,
    measure_gain,
    moves_together,
)
from modules.portfolio.use_cases.identify_business import identify_business
from modules.portfolio.use_cases.identify_theme import identify_theme
from modules.portfolio.use_cases.quote_company import with_quote
from modules.portfolio.use_cases.read_backlog import read_backlog
from modules.portfolio.use_cases.read_events import read_events
from modules.portfolio.use_cases.read_guidance import Guidance, read_guidance
from modules.portfolio.use_cases.read_sales_forecast import read_sales_forecast

MOST_SHOWN = 10
_AMERICAN_CURRENCY = "USD"
_OLDEST_PRICE = timedelta(days=7)
_RECENT_TRADES = timedelta(days=30)
# En euros par jour. En dessous, le cours européen d'une action américaine ne suit plus le vrai.
_LEAST_TRADED = 1_000
# Par an, en dollars aux États-Unis et en euros ailleurs.
_LEAST_SALES = 100_000_000
_LEAST_GROWTH = Decimal("0.25")
_LEAST_FALL = -0.30
# Trois chiffres d'un code SIC : assez précis pour un métier, assez large pour avoir des voisins.
_SECTOR_DIGITS = 3
_FEWEST_NEIGHBOURS = 5
# En dessous, l'action du milieu ne dit rien de l'ensemble de la bourse.
_FEWEST_COMPANIES = 50
_YEAR_DAYS = 365


@dataclass(frozen=True)
class _Pace:
    """Rythme des comptes d'un marché, et délais que la loi laisse pour les sortir."""

    in_a_year: int
    oldest: timedelta
    deadline: timedelta
    year_deadline: timedelta


_PACE = {
    # Délais des plus petites sociétés. Les grandes ont moins de temps, et un délai qui finit un
    # week-end est repoussé de quelques jours.
    Market.AMERICAN: _Pace(4, timedelta(150), timedelta(45), timedelta(90)),
    # Délais européens, plus longs que ceux du Japon, de Hong Kong ou du Canada. Un semestre sort
    # deux ou trois mois après sa fin, et vieillit jusqu'au suivant.
    Market.WORLD: _Pace(2, timedelta(210), timedelta(92), timedelta(122)),
}


@dataclass(frozen=True)
class _Priced:
    """Une société dont le cours est récent et lisible."""

    candidate: Candidate
    listing: Listing
    decline: Decline

    @property
    def prices(self) -> SharePrices:
        return closes(self.listing), self.listing.jumps


@dataclass(frozen=True)
class _Case(_Priced):
    """Une société dont les comptes le sont aussi."""

    business: BusinessType
    revenue: Decimal
    growth: Decimal

    @property
    def quarters(self) -> tuple[Statement, ...]:
        return self.candidate.history.quarters


def find_ideas(
    candidates: Iterable[Candidate],
    today: date,
    rates: Mapping[str, float] | None = None,
    quote_rates: RateBook | None = None,
) -> IdeaSearch:
    """Garde les sociétés dont la chute n'a pas de raison visible.

    Args:
        candidates: Toutes les sociétés connues. Hors des États-Unis, celles dont l'action n'a pas
            chuté n'ont pas besoin de comptes : elles servent à juger leur métier.
        today: Jour du tri.
        rates: Unités de chaque devise pour un euro. Hors des États-Unis, une société dont la
            devise n'y est pas est laissée de côté.
        quote_rates: Taux qui ramènent `Candidate.quote` à la devise des comptes. Sans eux, ce que
            suppose un prix dans une autre devise est inconnu.

    Returns:
        Les idées, par ordre alphabétique, et le compte des étapes. Une liste vide est une réponse
        normale : aucun seuil ne baisse pour la remplir.
    """
    rates = rates or {}
    markets: dict[Market, list[_Priced]] = defaultdict(list)
    for candidate in candidates:
        if priced := _read_price(candidate, today):
            markets[candidate.market].append(priced)
    steps, ideas, cases = {}, [], []
    for market, listed in markets.items():
        readable = [case for priced in listed if (case := _read_accounts(priced, today, rates))]
        # Aux États-Unis, seules comptent les sociétés aux comptes lisibles ; ailleurs, les comptes
        # de celles qui n'ont pas chuté ne sont pas connus.
        known: Sequence[_Priced] = readable if market is Market.AMERICAN else listed
        falls = _falls_by_sector(known)
        growing = [case for case in readable if case.growth > _LEAST_GROWTH]
        fallen = [case for case in readable if has_fallen(case.decline)]
        both = [case for case in growing if has_fallen(case.decline)]
        obstacles: Counter[Obstacle] = Counter()
        for case in both:
            found = find_obstacles(
                case.quarters,
                case.business,
                case.candidate.announcements,
                market,
                case.candidate.filings or (),
            )
            obstacles.update(found)
            if not found:
                cases.append(case)
                decline = case.decline
                ideas.append(
                    _describe(
                        case,
                        today,
                        falls.get(_sector(case.candidate)),
                        _usual_change(known, decline.high_day, decline.day),
                        _neighbours(case, known),
                        _read_company(case.candidate, today, quote_rates),
                    )
                )
        first, second = (growing, both) if market is Market.AMERICAN else (both, fallen)
        steps[market] = SearchSteps(len(known), len(first), len(second), dict(obstacles))
    together = _same_bets(cases)
    linked = [replace(idea, moves_with=together[idea.company]) for idea in ideas]
    shown = {idea.company for idea in choose_ideas(linked)}
    bets = count_bets([case.prices for case in cases if case.candidate.company in shown])
    return IdeaSearch(tuple(sorted(linked, key=_by_name)), steps, bets)


def growing_and_fallen(candidates: Iterable[Candidate], today: date) -> frozenset[str]:
    """Sociétés américaines dont il reste à chercher la raison de la chute.

    Seules leurs autres déclarations à la SEC sont lues : les demander toutes prendrait une heure.

    Args:
        candidates: Toutes les sociétés connues.
        today: Jour du tri.
    """
    found = set()
    for candidate in candidates:
        if candidate.market is not Market.AMERICAN:
            continue
        priced = _read_price(candidate, today)
        if priced is None or not has_fallen(priced.decline):
            continue
        case = _read_accounts(priced, today, {})
        if case is not None and case.growth > _LEAST_GROWTH:
            found.add(candidate.company)
    return frozenset(found)


def choose_ideas(ideas: Iterable[Idea]) -> tuple[Idea, ...]:
    """Garde celles qui ont de quoi être jugées, par ordre alphabétique, sans classement.

    Le tri refait sur le passé perd contre un fonds large : rien ne permet de dire laquelle est la
    meilleure. S'il y en a trop, celles dont les comptes sont les plus récents restent.

    Args:
        ideas: Idées d'un tri, dans n'importe quel ordre.
    """
    ready = sorted((idea for idea in ideas if idea.can_be_shown), key=_by_name)
    latest = sorted(ready, key=lambda idea: idea.accounts_day or date.min, reverse=True)
    return tuple(sorted(latest[:MOST_SHOWN], key=_by_name))


def _by_name(idea: Idea) -> tuple[str, str]:
    return idea.name.casefold(), idea.company


def has_fallen(decline: Decline) -> bool:
    """Vrai si l'action a assez baissé pour que la société soit étudiée."""
    return decline.fall <= _LEAST_FALL


def read_decline(candidate: Candidate, today: date) -> Decline | None:
    """Chute de l'action la plus échangée d'une société, `None` si son cours n'est pas sûr.

    Args:
        candidate: La société. Ses comptes ne servent pas.
        today: Jour du tri.
    """
    priced = _read_price(candidate, today)
    return priced.decline if priced else None


def _read_price(candidate: Candidate, today: date) -> _Priced | None:
    listing = _most_traded(candidate.listings, today)
    decline = measure_decline(closes(listing), listing.jumps) if listing else None
    if listing is None or decline is None:
        return None
    return _Priced(candidate, listing, decline)


def _read_accounts(priced: _Priced, today: date, rates: Mapping[str, float]) -> _Case | None:
    candidate = priced.candidate
    history, pace = candidate.history, _PACE[candidate.market]
    is_american = candidate.market is Market.AMERICAN
    if not history.quarters:
        return None
    latest = history.quarters[0]
    is_known = latest.currency == _AMERICAN_CURRENCY if is_american else latest.currency in rates
    if not is_known or today - latest.end > pace.oldest:
        return None
    revenue = latest.amounts.get(Figure.REVENUE)
    growth = yearly_growth(Figure.REVENUE, latest, history.quarters)
    if revenue is None or growth is None:
        return None
    sales = float(revenue.value) * pace.in_a_year
    in_euros = sales / rates.get(latest.currency, 1.0)
    if (sales if is_american else in_euros) < _LEAST_SALES:
        return None
    business = identify_business(_widest(history), candidate.sic)
    return _Case(candidate, priced.listing, priced.decline, business, revenue.value, growth)


def _widest(history: StatementHistory) -> Statement:
    """Relevé le plus long : un métier se reconnaît mieux sur un an."""
    return (*history.trailing_years, *history.years, *history.quarters)[0]


def _most_traded(listings: Iterable[Listing], today: date) -> Listing | None:
    """Titre le plus échangé d'une société, s'il s'échange assez pour avoir un vrai cours."""
    best, most = None, 0.0
    for listing in listings:
        recent = _recent_trades(listing, today)
        fresh = any(day >= today - _OLDEST_PRICE for day in listing.prices)
        if fresh and statistics.median(recent) >= _LEAST_TRADED and sum(recent) > most:
            best, most = listing, sum(recent)
    return best


def _recent_trades(listing: Listing, today: date) -> list[float]:
    """Argent échangé chacun des jours de bourse du dernier mois."""
    return [p.turnover for day, p in listing.prices.items() if day >= today - _RECENT_TRADES]


def closes(listing: Listing) -> Mapping[date, float]:
    """Cours de clôture d'un titre, par jour."""
    return {day: price.close for day, price in listing.prices.items()}


def _sector(candidate: Candidate) -> str:
    return candidate.abroad.sector if candidate.abroad else candidate.sic[:_SECTOR_DIGITS]


def _falls_by_sector(companies: Iterable[_Priced]) -> dict[str, float]:
    """Chute du milieu de chaque métier : la moitié de ses sociétés ont fait pire."""
    falls = defaultdict(list)
    for company in companies:
        if sector := _sector(company.candidate):
            falls[sector].append(company.decline.fall)
    return {
        sector: statistics.median(known)
        for sector, known in falls.items()
        if len(known) >= _FEWEST_NEIGHBOURS
    }


def _usual_change(companies: Sequence[_Priced], since: date, until: date) -> float | None:
    """Ce que l'action du milieu a fait entre deux jours.

    Les sociétés dont le prix a sauté sans raison connue ont déjà été écartées par `_read_price`.
    """
    gains = [
        gain.value for company in companies if (gain := measure_gain(*company.prices, since, until))
    ]
    return statistics.median(gains) if len(gains) >= _FEWEST_COMPANIES else None


def _neighbours(case: _Case, companies: Iterable[_Priced]) -> ChangeRange | None:
    """Ce qu'ont fait les actions qui bougeaient comme la sienne, depuis son plus haut."""
    company, decline = case.candidate.company, case.decline
    others = (other.prices for other in companies if other.candidate.company != company)
    return measure_neighbours(case.prices, others, decline.high_day, decline.day)


def _backlog_growth(
    quarters: Sequence[Statement], since: Iterable[Announcement]
) -> Decimal | float | None:
    """Évolution des commandes sur un an : celle des comptes, sinon celle que dit l'annonce."""
    growth = yearly_growth(Figure.ORDER_BACKLOG, quarters[0], quarters)
    if growth is not None:
        return growth
    said = read_backlog(since, quarters[0].end)
    return said.value if said and said.is_yearly else None


def _read_company(
    candidate: Candidate, today: date, rates: RateBook | None
) -> FinancialProfile | None:
    """La fiche de la société, avec le même cours et les mêmes calculs que celle qui s'ouvre."""
    record = CompanyRecord(candidate.company, candidate.name, candidate.history, candidate.sic)
    if rates is not None:
        record = with_quote(record, candidate.quote, rates)
    return build_financial_profile(record, today)


def _same_bets(cases: Sequence[_Case]) -> dict[str, tuple[str, ...]]:
    """Pour chaque société, les autres dont l'action bouge comme la sienne.

    Deux actions qu'on ne peut pas comparer sont tenues pour un seul pari, par prudence.
    """
    together: dict[str, list[str]] = {case.candidate.company: [] for case in cases}
    for index, one in enumerate(cases):
        for other in cases[:index]:
            link = moves_together(one.prices, other.prices)
            if link is None or link > SAME_BET:
                together[one.candidate.company].append(other.candidate.company)
                together[other.candidate.company].append(one.candidate.company)
    return {company: tuple(sorted(others)) for company, others in together.items()}


def _describe(
    case: _Case,
    today: date,
    sector_fall: float | None,
    market_change: float | None,
    neighbours: ChangeRange | None,
    profile: FinancialProfile | None,
) -> Idea:
    """Fige tout ce qui sera montré.

    Aux États-Unis rien n'est vide : `find_obstacles` a écarté ces cas. Ailleurs, un rapport sans
    adresse publique n'a pas non plus de date connue : la société est suivie, mais pas montrée.
    """
    candidate, quarters, abroad = case.candidate, case.quarters, case.candidate.abroad
    latest = quarters[0]
    since = announced_since(latest, candidate.announcements)
    margin, margin_change, acceleration = (
        measure_quarter(name, quarters, case.business).value or Decimal(0)
        for name in ("operating_margin", "operating_margin_change", "revenue_growth_acceleration")
    )
    backlog = _backlog_growth(quarters, since)
    day, deadline = case.decline.day, _next_deadline(candidate.history, _PACE[candidate.market])
    year = measure_gain(*case.prices, day - timedelta(_YEAR_DAYS), day)
    year_change = None if year is None or year.is_worst_case else year.value
    expected = next_report(candidate.history, today, is_sure=True)
    forecast = read_sales_forecast(candidate.announcements, candidate.history)
    filings = candidate.filings
    events = None if filings is None else read_events(filings, case.decline.high_day)
    whole_year = _figures(profile.metrics if profile else ())
    of_period = _figures(profile.quarter_metrics if profile else ())
    price = profile.expectation if profile else None
    # Lue à part : elle reste connue quand le prix ne se lit pas.
    done = past_growth({m.definition.id: m for m in profile.metrics}) if profile else None
    return Idea(
        company=candidate.company,
        name=candidate.name,
        ticker=case.listing.ticker,
        isin=case.listing.isin,
        market=candidate.market,
        region=abroad.region if abroad else Region.UNITED_STATES,
        country=abroad.country if abroad else "",
        theme=abroad.theme if abroad else identify_theme(candidate.sic),
        period_end=latest.end,
        accounts_day=latest.filing.published if latest.filing.source else None,
        accounts_source=latest.filing.source,
        announcement_day=since[-1].day if since else None,
        announcement_source=since[-1].source if since else "",
        currency=latest.currency,
        revenue=float(case.revenue),
        growth=float(case.growth),
        growth_before=float(case.growth - acceleration),
        margin=float(margin),
        margin_before=float(margin - margin_change),
        backlog_growth=None if backlog is None else float(backlog),
        guidance_raised=read_guidance(a.text for a in since) is Guidance.RAISED,
        price_day=day,
        price=case.decline.price,
        high_day=case.decline.high_day,
        high=case.decline.high,
        arguments=find_doubts(
            candidate.history,
            case.business,
            sector_fall,
            candidate.market,
            sic=candidate.sic,
            neighbours=neighbours,
            own_fall=neighbours.compare(case.decline.fall).high if neighbours else None,
            profile=profile,
            forecast=forecast,
            year_change=year_change,
            events=events or (),
        ),
        next_accounts_by=deadline,
        traded_a_day=statistics.median(_recent_trades(case.listing, today)),
        year_change=year_change,
        next_accounts_expected=expected if expected and expected < deadline else None,
        net_margin=of_period.get("net_margin"),
        free_cash_flow=whole_year.get("free_cash_flow"),
        cash_yield=whole_year.get("free_cash_flow_yield"),
        twelve_months_end=profile.statement.end if profile else None,
        needed_growth=price.needed if price else None,
        is_from_profit=price is not None and price.method is Method.PROFIT,
        unusual_cash=price.unusual if price else None,
        actual_growth=done[0] if done else None,
        actual_years=done[1] if done else None,
        forecast=forecast,
        market_change=market_change,
        neighbours=neighbours,
        events=events,
    )


def _figures(metrics: Iterable[Metric]) -> dict[str, float]:
    """Indicateurs qui ont une valeur, par identifiant."""
    return {m.definition.id: float(m.value) for m in metrics if m.value is not None}


def _next_deadline(history: StatementHistory, pace: _Pace) -> date:
    """Dernier jour que la loi laisse à la société pour sortir ses prochains comptes."""
    end = history.quarters[0].end + timedelta(_YEAR_DAYS // pace.in_a_year)
    is_short = bool(history.years) and not closes_the_year(history, end)
    return end + (pace.deadline if is_short else pace.year_deadline)
