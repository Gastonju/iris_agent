"""Presse inventée : des titres, des sujets et des événements tout prêts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import date, timedelta

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.news import (
    Attention,
    Effect,
    Event,
    EventReport,
    Headline,
    Move,
    NewsBook,
    Stage,
    Verdict,
)
from modules.portfolio.entities.trend import Topic
from modules.portfolio.use_cases.measure_attention import ALL_TITLES, HISTORY
from tests._statements import TODAY

READ_UNTIL = TODAY - timedelta(1)


def counts(
    subject: str, usual: int, lately: int, days_lately: int = 28, last: date = READ_UNTIL
) -> dict[date, dict[str, int]]:
    """Une année de titres, 1 000 par jour, dont un sujet change dans les derniers jours."""
    return {
        last - timedelta(back): {
            ALL_TITLES: 1000,
            subject: lately if back < days_lately else usual,
        }
        for back in range(HISTORY.days)
    }


def headline(
    title: str = "Tanker traffic through Hormuz falls as oil prices rise", **changes: object
) -> Headline:
    """Article ordinaire d'un site reconnu."""
    base = Headline(READ_UNTIL, "reuters.com", title, "https://www.reuters.com/markets/hormuz-1")
    return replace(base, **changes)  # type: ignore[arg-type]


def attention(topic: Topic = Topic.SEMICONDUCTORS, **changes: object) -> Attention:
    """Sujet dont on parle deux fois plus que d'habitude."""
    base = Attention(
        topic=topic,
        stage=Stage.ACCELERATING,
        share=7.5,
        usual_share=3.1,
        months=(3.0, 3.1, 3.2, 7.5),
        sites=131,
        headlines=(headline("Chip sales jump to a record", address="https://reuters.com/chips"),),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def both(gain: float, world: float, verdict: Verdict) -> Mapping[Currency, Move]:
    """Le même mouvement dans chaque devise."""
    return dict.fromkeys(Currency, Move(gain, world, verdict))


def event(name: Event = Event.OIL_ROUTE, **changes: object) -> EventReport:
    """Événement avec un gagnant, un perdant, et un sujet impossible à mesurer."""
    base = EventReport(
        event=name,
        stage=Stage.DECLINING,
        since=date(2026, 2, 28),
        share=1.3,
        sites=34,
        headlines=(headline(), headline("Ships avoid the strait", address="https://reuters.com/2")),
        effects=(
            Effect(Topic.INDIA, False, both(0.09, 0.16, Verdict.OPPOSITE)),
            Effect(Topic.OIL, True, both(0.85, 0.16, Verdict.AS_EXPECTED)),
            Effect(Topic.NORWEGIAN_KRONE, True, {}),
        ),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def news_book(**changes: object) -> NewsBook:
    """Une semaine de presse."""
    base = NewsBook(
        read_until=READ_UNTIL,
        titles=32_252,
        sites=3_730,
        attention=(attention(), attention(Topic.OIL, stage=Stage.STEADY, headlines=())),
        events=(event(),),
        companies={},
    )
    return replace(base, **changes)  # type: ignore[arg-type]
