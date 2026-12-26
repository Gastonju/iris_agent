"""Montre les idées en dollars, pour qui le préfère.

Chaque cours est converti au taux de son propre jour. Une baisse n'a donc pas la même taille dans
les deux devises, parce que le dollar a bougé lui aussi. Rien d'autre ne change : les idées sont
cherchées et jugées en euros, pour que la liste et le bilan restent les mêmes pour tout le monde.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import date

from modules.portfolio.entities.idea import Idea, IdeaBook, TrackedIdea
from modules.portfolio.use_cases.follow_prices import known_day


class MissingRate(Exception):
    """Aucun taux connu pour l'un des jours : convertir serait inventer."""


def convert_to_dollars(book: IdeaBook) -> IdeaBook:
    """Convertit les cours et les gains d'un bilan.

    Les ventes restent dans la devise des comptes, pour se retrouver dans le document officiel.

    Args:
        book: Le bilan publié, en euros, avec les taux du dollar.

    Raises:
        MissingRate: Un taux manque. Un bilan à moitié converti mélangerait deux devises.
    """
    return replace(
        book,
        ideas=tuple(_convert_idea(idea, book.dollars) for idea in book.ideas),
        tracked=tuple(_convert_tracked(idea, book.dollars) for idea in book.tracked),
    )


def _convert_idea(idea: Idea, dollars: Mapping[date, float]) -> Idea:
    return replace(
        idea,
        price=idea.price * _rate(dollars, idea.price_day),
        high=idea.high * _rate(dollars, idea.high_day),
    )


def _convert_tracked(idea: TrackedIdea, dollars: Mapping[date, float]) -> TrackedIdea:
    start = _rate(dollars, idea.price_day)
    change = _rate(dollars, idea.measured_on) / start
    fund = idea.fund_gain
    return replace(
        idea,
        price=idea.price * start,
        gain=(1 + idea.gain) * change - 1,
        fund_gain=None if fund is None else (1 + fund) * change - 1,
    )


def _rate(dollars: Mapping[date, float], day: date) -> float:
    """Taux du jour, ou du dernier jour ouvré qui le précède."""
    known = known_day(dollars, day)
    if known is None:
        raise MissingRate(day.isoformat())
    return dollars[known]
