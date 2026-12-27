"""Compte les titres de presse de chaque jour, par sujet et par événement.

Les sept derniers jours sont relus chaque nuit. L'année qui précède sert seulement à savoir ce qui
est habituel : la première fois, un relevé par jour suffit, et ses comptes sont gardés d'une nuit à
l'autre. Les titres, eux, ne sont pas gardés.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from itertools import groupby
from pathlib import Path

from modules.portfolio.use_cases.measure_attention import ALL_TITLES, HISTORY, WEEK, Counts
from scripts.market_data.gdelt import PressTitle, read_titles, same_story
from scripts.market_data.press_subjects import EVENTS, READING, TOPICS
from scripts.market_data.publish import published_press_counts, write_press_counts
from scripts.market_data.run_report import SourceReport

_DAY = timedelta(days=1)
_RECENT_HOURS = range(0, 24, 3)
# Un seul relevé par jour ancien : son heure change chaque jour, pour ne pas lire toujours les
# mêmes pays.
_HOUR_STEP = 7
# Il manque parfois un relevé. Un sur dix, et GDELT est en panne ou a changé.
_MOST_ABSENT = 0.1
_SUBJECTS: tuple[tuple[str, re.Pattern[str]], ...] = (*TOPICS.items(), *EVENTS.items())


@dataclass(frozen=True)
class PressYear:
    """Ce qui a été lu et compté.

    Attributes:
        last: Dernier jour lu.
        counts: Titres différents de chaque jour, par sujet.
        week: Titres différents des sept derniers jours, avec leur jour. Une même histoire n'y est
            qu'une fois.
    """

    last: date
    counts: Counts
    week: tuple[tuple[date, PressTitle], ...]


def read_press(directory: Path, today: date, report: SourceReport) -> PressYear:
    """Lit la semaine et les jours qui manquent, puis écrit les comptes de l'année.

    Args:
        directory: Fichiers de cette nuit et des précédentes.
        today: Jour en cours, laissé de côté : il n'est pas fini.
        report: Compte rendu à remplir.

    Raises:
        ValueError: Trop de relevés manquent : les comptes de la veille restent en ligne.
    """
    last, first = today - _DAY, today - HISTORY
    known = published_press_counts(READING, directory)
    counts = {day: found for day, found in known.items() if first <= day <= last}
    moments = list(_moments(first, last, counts))
    week: dict[str, tuple[date, PressTitle]] = {}
    absent = 0
    for day, files in groupby(read_titles(moments), key=lambda file: file[0].date()):
        read = [titles for _, titles in files]
        absent += read.count(None)
        titles = {same_story(title.text): title for found in read for title in found or ()}
        if titles:
            counts[day] = _count(titles.values())
        if day > last - WEEK:
            week |= {key: (day, title) for key, title in titles.items() if key not in week}
    report.measure(
        files_expected=len(moments), files_absent=absent, days=len(counts), titles_week=len(week)
    )
    if absent > _MOST_ABSENT * len(moments):
        raise ValueError(f"{absent} relevés absents sur {len(moments)}")
    write_press_counts(counts, READING, directory)
    return PressYear(last, counts, tuple(week.values()))


def _moments(first: date, last: date, known: Mapping[date, object]) -> Iterable[datetime]:
    """Relevés à lire, dans l'ordre : plusieurs par jour cette semaine, un par jour manquant."""
    for back in range((last - first).days, -1, -1):
        day = last - back * _DAY
        if day > last - WEEK:
            yield from (datetime.combine(day, time(hour), UTC) for hour in _RECENT_HOURS)
        elif day not in known:
            yield datetime.combine(day, time(day.toordinal() * _HOUR_STEP % 24), UTC)


def _count(titles: Iterable[PressTitle]) -> dict[str, int]:
    texts = [title.text for title in titles]
    return {ALL_TITLES: len(texts)} | {
        subject: sum(pattern.search(text) is not None for text in texts)
        for subject, pattern in _SUBJECTS
    }
