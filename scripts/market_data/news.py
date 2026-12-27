"""Prépare ce que l'application dit de la presse : sujets, événements, et sociétés des idées.

Un événement n'est retenu qu'avec des articles à ouvrir, venus de sites reconnus. Ses effets sont
des hypothèses écrites d'avance, comparées ici à ce que les prix ont fait.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from datetime import date, timedelta
from pathlib import Path

from modules.portfolio.adapters.published_ideas import read_books
from modules.portfolio.adapters.published_news import write_news
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.news import (
    Attention,
    Event,
    EventReport,
    Headline,
    NewsBook,
    is_article_address,
)
from modules.portfolio.entities.trend import Topic
from modules.portfolio.use_cases.choose_headlines import choose_headlines
from modules.portfolio.use_cases.find_names import find_names
from modules.portfolio.use_cases.measure_attention import (
    WEEK,
    find_stage,
    find_start,
    measure_months,
    measure_share,
    measure_usual,
)
from modules.portfolio.use_cases.measure_effects import measure_effects
from modules.portfolio.use_cases.measure_trends import Followed
from scripts.market_data.datasets import IDEAS, NEWS
from scripts.market_data.gdelt import PressTitle
from scripts.market_data.press import PressYear
from scripts.market_data.press_subjects import EVENTS, SHOWN_SITES, TOPICS
from scripts.market_data.publish import read_json, write_json
from scripts.market_data.run_report import SourceReport

# Sous ce nombre d'articles à ouvrir, un événement n'est pas assez confirmé pour être montré.
_FEWEST_ARTICLES = 2
_LONGEST_ADDRESS = 200

_Titles = Iterable[tuple[date, PressTitle]]


def prepare_news(
    directory: Path,
    today: date,
    report: SourceReport,
    press: PressYear,
    followed: Mapping[Currency, Followed],
    already_up: Collection[Topic],
) -> None:
    """Mesure l'attention et les effets, et écrit le fichier de la presse.

    Args:
        directory: Fichiers de cette nuit et des précédentes.
        today: Date du jour.
        report: Compte rendu à remplir.
        press: Titres lus et comptés.
        followed: Prix de chaque sujet, par devise. Vide si aucun cours n'a été lu.
        already_up: Sujets dont le prix a déjà beaucoup monté en un an.
    """
    attention = tuple(_attention(topic, press, already_up) for topic in TOPICS)
    reports = [found for event in EVENTS if (found := _event(event, press, followed))]
    events = tuple(sorted(reports, key=lambda found: found.share, reverse=True))
    companies = _companies(directory, today, press)
    write_json(
        directory / NEWS.file_name(),
        write_news(
            NewsBook(
                read_until=press.last,
                titles=len(press.week),
                sites=len({title.site for _, title in press.week}),
                attention=attention,
                events=events,
                companies=companies,
            )
        ),
    )
    report.measure(
        topics=len(attention),
        topics_without_article=sum(not found.headlines for found in attention),
        events=" ".join(found.event for found in events),
        companies_cited=len(companies),
    )


def _attention(topic: Topic, press: PressYear, already_up: Collection[Topic]) -> Attention:
    found = _about(TOPICS[topic], press.week)
    months = measure_months(press.counts, topic, press.last)
    return Attention(
        topic=topic,
        stage=find_stage(press.counts, topic, press.last, already_up),
        share=months[-1],
        usual_share=measure_usual(press.counts, topic, press.last) or 0.0,
        months=months,
        sites=len({title.site for _, title in found}),
        headlines=choose_headlines(_shown(found)),
    )


def _event(
    event: Event, press: PressYear, followed: Mapping[Currency, Followed]
) -> EventReport | None:
    """Un événement, `None` si la presse n'en parle pas ou si aucun site reconnu ne le confirme."""
    since = find_start(press.counts, event, press.last)
    found = _about(EVENTS[event], press.week)
    headlines = choose_headlines(_shown(found))
    share = measure_share(press.counts, event, press.last - WEEK + timedelta(1), press.last)
    if since is None or share is None or len(headlines) < _FEWEST_ARTICLES:
        return None
    return EventReport(
        event=event,
        stage=find_stage(press.counts, event, press.last, ()),
        since=since,
        share=share,
        sites=len({title.site for _, title in found}),
        headlines=headlines,
        effects=measure_effects(event, since, followed),
    )


def _companies(directory: Path, today: date, press: PressYear) -> dict[str, tuple[Headline, ...]]:
    """Articles de la semaine qui citent une société des idées du jour."""
    path = directory / IDEAS.file_name()
    books = read_books(read_json(path), today) if path.exists() else {}
    ideas = {idea.company: idea for book in books.values() for idea in book.ideas}
    names = {company: idea.name for company, idea in ideas.items()}
    tickers = {company: idea.ticker for company, idea in ideas.items()}
    by_text = {title.text: (day, title) for day, title in press.week}
    cited = {
        company: choose_headlines(_shown([by_text[text] for text in texts]))
        for company, texts in find_names(names, tickers, by_text).items()
    }
    return {company: headlines for company, headlines in cited.items() if headlines}


def _about(pattern: re.Pattern[str], titles: _Titles) -> list[tuple[date, PressTitle]]:
    return [(day, title) for day, title in titles if pattern.search(title.text)]


def _shown(titles: _Titles) -> list[Headline]:
    """Ceux qui peuvent être proposés : un site reconnu, et une adresse sûre."""
    return [
        Headline(day, title.site, title.text, title.address)
        for day, title in titles
        if title.site in SHOWN_SITES
        and len(title.address) <= _LONGEST_ADDRESS
        and is_article_address(title.address, title.site)
    ]
