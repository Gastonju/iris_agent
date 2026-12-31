"""Bilan des idées : ce qu'elles sont devenues, échecs compris.

Une idée est figée le jour de sa sortie et ne disparaît jamais. Deux questions lui sont posées : la
société a-t-elle tenu sa croissance au trimestre suivant, et son action a-t-elle fait mieux qu'un
fonds qui achète le monde entier ? Si les idées perdent contre ce fonds, elles ne servent à rien.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta

from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.idea import (
    Candidate,
    Idea,
    IdeaBook,
    IdeaSearch,
    Listing,
    TrackedIdea,
)
from modules.portfolio.entities.statement import Statement
from modules.portfolio.use_cases.calculate_metrics import yearly_growth
from modules.portfolio.use_cases.find_ideas import choose_ideas, closes
from modules.portfolio.use_cases.follow_prices import OLDEST_NEIGHBOUR, measure_gain

# iShares Core MSCI World, à Amsterdam, en euros : 1 300 sociétés de 23 pays, dividendes gardés.
WORLD_FUND = "IE00B4L5Y983"
FOLLOWED = timedelta(days=365)
# En dessous, une bonne ou une mauvaise moyenne peut n'être que du hasard.
FEWEST_JUDGED = 20


@dataclass(frozen=True)
class TrackRecord:
    """Résultat de toutes les idées sorties.

    Attributes:
        issued: Idées sorties depuis le début.
        answered: Celles dont le trimestre suivant est connu.
        held: Parmi elles, celles dont la croissance a tenu.
        judged: Idées suivies un an entier, et comparables au fonds Monde.
        lead: Leur avance moyenne sur ce fonds, `None` s'il n'y en a aucune.
        ahead: Nombre de celles qui ont fait mieux que lui.
        uncertain: Nombre de celles dont le résultat est incertain : un saut de prix inexpliqué,
            ou des cours qui se sont arrêtés. Elles comptent quand même : les retirer cacherait
            surtout des ratés.
    """

    issued: int
    answered: int
    held: int
    judged: int
    lead: float | None
    ahead: int
    uncertain: int

    @property
    def is_conclusive(self) -> bool:
        """Vrai si assez d'idées ont un an pour que leur moyenne dise quelque chose."""
        return self.judged >= FEWEST_JUDGED

    @property
    def failed(self) -> bool:
        """Vrai si assez d'idées ont un an, et qu'elles ne battent pas le fonds Monde."""
        return self.is_conclusive and self.lead is not None and self.lead <= 0


def update_book(
    book: IdeaBook | None,
    search: IdeaSearch,
    candidates: Iterable[Candidate],
    world_fund: Mapping[date, float],
    today: date,
) -> IdeaBook:
    """Suit les idées déjà sorties, et ajoute celles du jour.

    Args:
        book: Bilan de la veille, `None` la première fois.
        search: Tri du jour.
        candidates: Sociétés connues, avec leurs cours et leurs comptes du jour.
        world_fund: Cours du fonds Monde, par jour.
        today: Jour du tri.

    Returns:
        Le nouveau bilan. Aucune idée de l'ancien n'y manque.
    """
    known = {candidate.company: candidate for candidate in candidates}
    tracked = [
        _follow(idea, known.get(idea.company), world_fund, today)
        for idea in (book.tracked if book else ())
    ]
    followed = {idea.company for idea in tracked if today - idea.found_on < FOLLOWED}
    first = {idea.company for idea in choose_ideas(search.ideas)}
    fresh = [
        _start(idea, idea.company in first, world_fund, today)
        for idea in search.ideas
        if idea.company not in followed
    ]
    days = [day for c in known.values() for listing in c.listings for day in listing.prices]
    return IdeaBook(today, max(days), search.steps, search.ideas, (*tracked, *fresh), search.bets)


def find_stop(stopped_on: date | None, books: Iterable[IdeaBook], today: date) -> date | None:
    """Jour où Iris a cessé de montrer des sociétés, `None` si elle continue.

    Args:
        stopped_on: Ce jour, s'il est déjà connu. Il ne s'efface jamais : quelques bons mois après
            une année perdante peuvent n'être que de la chance.
        books: Bilan de chaque devise. Un seul perdant suffit, sinon changer de devise ferait
            revenir les sociétés.
        today: Jour du tri.
    """
    if stopped_on is not None:
        return stopped_on
    return today if any(judge(book.tracked, today).failed for book in books) else None


def judge(tracked: Sequence[TrackedIdea], today: date) -> TrackRecord:
    """Fait le bilan des idées sorties, sans en oublier aucune.

    Args:
        tracked: Toutes les idées suivies.
        today: Jour du bilan.
    """
    answers = [idea.held for idea in tracked if idea.held is not None]
    old = [idea for idea in tracked if today - idea.found_on >= FOLLOWED and idea.lead is not None]
    leads = [idea.lead for idea in old if idea.lead is not None]
    return TrackRecord(
        issued=len(tracked),
        answered=len(answers),
        held=sum(answers),
        judged=len(leads),
        lead=statistics.fmean(leads) if leads else None,
        ahead=sum(lead > 0 for lead in leads),
        uncertain=sum(idea.is_worst_case or idea.is_stale for idea in old),
    )


def _start(
    idea: Idea, among_first: bool, world_fund: Mapping[date, float], today: date
) -> TrackedIdea:
    fund = measure_gain(world_fund, (), idea.price_day, idea.price_day)
    return TrackedIdea(
        company=idea.company,
        name=idea.name,
        ticker=idea.ticker,
        isin=idea.isin,
        found_on=today,
        period_end=idea.period_end,
        growth=idea.growth,
        among_first=among_first,
        price_day=idea.price_day,
        price=idea.price,
        measured_on=idea.price_day,
        fund_gain=fund.value if fund else None,
        least_growth=idea.least_growth,
    )


def _follow(
    idea: TrackedIdea,
    candidate: Candidate | None,
    world_fund: Mapping[date, float],
    today: date,
) -> TrackedIdea:
    """Met à jour une idée. Sans cours récent, elle garde son dernier résultat, et le dit."""
    if candidate is not None and idea.next_period_end is None:
        idea = _check_growth(idea, candidate.history.quarters)
    listings = candidate.listings if candidate is not None else ()
    listing = next((known for known in listings if known.isin == idea.isin), None)
    end = min(today, idea.found_on + FOLLOWED)
    if listing is not None:
        idea = _measure(idea, listing, world_fund, end)
    return replace(idea, is_stale=end - idea.measured_on > OLDEST_NEIGHBOUR)


def _measure(
    idea: TrackedIdea, listing: Listing, world_fund: Mapping[date, float], end: date
) -> TrackedIdea:
    """Compare l'action et le fonds Monde entre les mêmes jours, si les deux sont connus."""
    gain = measure_gain(closes(listing), listing.jumps, idea.price_day, end)
    if gain is None:
        return idea
    fund = measure_gain(world_fund, (), idea.price_day, gain.day)
    if fund is not None and fund.is_worst_case:
        # Mille sociétés ne perdent pas un tiers en un jour : les parts du fonds ont été divisées.
        fund = None
    if fund is None and idea.fund_gain is not None:
        # Une nuit sans cours du fonds ne doit pas effacer la dernière comparaison juste.
        return idea
    return replace(
        idea,
        measured_on=gain.day,
        gain=gain.value,
        fund_gain=fund.value if fund else None,
        is_worst_case=gain.is_worst_case,
    )


def _check_growth(idea: TrackedIdea, quarters: Sequence[Statement]) -> TrackedIdea:
    """Cherche la réponse dans le premier trimestre publié après celui de l'idée."""
    later = [quarter for quarter in quarters if quarter.end > idea.period_end]
    if not later:
        return idea
    following = min(later, key=lambda quarter: quarter.end)
    growth = yearly_growth(Figure.REVENUE, following, quarters)
    return replace(
        idea,
        next_period_end=following.end,
        next_growth=None if growth is None else float(growth),
    )
