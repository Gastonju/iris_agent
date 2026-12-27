"""Mesure l'attention que la presse porte à un sujet : combien de titres, et si c'est inhabituel.

La mesure est une part de tous les titres du jour, jamais un nombre brut : il sort moins d'articles
un dimanche ou à Noël. Elle dit ce dont on parle, pas ce qui vaut quelque chose.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Collection, Mapping
from datetime import date, timedelta

from modules.portfolio.entities.news import Stage

# Comptés avec les sujets : tous les titres différents de ce jour-là.
ALL_TITLES = "all"
WEEK = timedelta(days=7)
_DAY = timedelta(days=1)
_MONTH = 28
_MONTHS = 13
HISTORY = timedelta(days=_MONTH * _MONTHS)
# Il faut de quoi dire « d'habitude » : la moitié d'une année.
_FEWEST_DAYS_BEFORE = 180
_MANY = 3.0  # Titres pour mille : à peu près la place du pétrole un jour ordinaire.
_MORE, _LESS = 2.0, 0.5
# Écart que le seul hasard donnerait moins d'une fois sur vingt.
_CLEAR = 2.0
_SPOKEN_OF = 0.5  # Titres pour mille : en dessous, un événement passe inaperçu.
_SMOOTH_WEEKS = 4
# Une semaine sur cinq est plus calme que celle-ci : c'est le bruit de fond, même quand un événement
# a duré les trois quarts de l'année.
_QUIET_RANK = 5

Counts = Mapping[date, Mapping[str, int]]
"""Titres de chaque jour, par sujet, et `ALL_TITLES`."""


def measure_share(counts: Counts, subject: str, start: date, end: date) -> float | None:
    """Part des titres qui parlent d'un sujet, pour mille.

    Args:
        counts: Titres comptés, par jour.
        subject: Le sujet.
        start: Premier jour compris.
        end: Dernier jour compris.

    Returns:
        La part, `None` si rien n'a été lu entre ces jours.
    """
    known = [found for day, found in counts.items() if start <= day <= end]
    every = sum(found.get(ALL_TITLES, 0) for found in known)
    return 1000 * sum(found.get(subject, 0) for found in known) / every if every else None


def measure_months(counts: Counts, subject: str, last: date) -> tuple[float, ...]:
    """Part d'un sujet par bloc de quatre semaines, du plus ancien au plus récent.

    Les blocs commencent au premier dont la presse a été lue.

    Args:
        counts: Titres comptés, par jour.
        subject: Le sujet.
        last: Dernier jour lu.
    """
    found: list[float] = []
    for back in range(_MONTHS):
        end = last - timedelta(back * _MONTH)
        share = measure_share(counts, subject, end - timedelta(_MONTH - 1), end)
        if share is None:
            break
        found.append(share)
    return tuple(reversed(found))


def measure_usual(counts: Counts, subject: str, last: date) -> float | None:
    """Part d'un sujet le reste de l'année, avant les quatre dernières semaines.

    Args:
        counts: Titres comptés, par jour.
        subject: Le sujet.
        last: Dernier jour lu.

    Returns:
        La part, `None` s'il y a trop peu de jours pour parler d'habitude.
    """
    end = last - timedelta(_MONTH)
    start = last - HISTORY + timedelta(1)
    if sum(start <= day <= end for day in counts) < _FEWEST_DAYS_BEFORE:
        return None
    return measure_share(counts, subject, start, end)


def find_stage(counts: Counts, subject: str, last: date, already_up: Collection[str]) -> Stage:
    """Dit où en est l'attention portée à un sujet.

    Args:
        counts: Titres comptés, par jour.
        subject: Le sujet.
        last: Dernier jour lu.
        already_up: Sujets dont le prix a déjà beaucoup monté en un an.
    """
    months, usual = measure_months(counts, subject, last), measure_usual(counts, subject, last)
    if not months or usual is None:
        return Stage.STEADY
    now, is_much = months[-1], months[-1] >= _MANY
    ratio = now / usual if usual else math.inf
    is_clear = _is_clear(counts, subject, last, usual)
    if is_clear and ratio >= _MORE:
        if subject in already_up and now >= max(months):
            return Stage.OVERHEATED
        return Stage.ACCELERATING if is_much else Stage.EMERGING
    if is_clear and ratio <= _LESS:
        return Stage.DECLINING
    return Stage.MAINSTREAM if is_much else Stage.STEADY


def find_start(counts: Counts, event: str, last: date) -> date | None:
    """Cherche depuis quand la presse parle d'un événement presque sans arrêt.

    Une semaine calme n'y met pas fin : c'est la moyenne de quatre semaines qui compte. Le bruit de
    fond n'est pas un début : il faut deux fois plus de titres que dans les semaines calmes.

    Args:
        counts: Titres comptés, par jour.
        event: L'événement.
        last: Dernier jour lu.

    Returns:
        Le premier jour de la première semaine où elle en parlait, un an en arrière au plus. `None`
        si elle n'en parle pas cette semaine. Quand elle en parle autant toute l'année, aucune
        semaine n'est calme : l'événement a un an au moins.
    """
    weeks: list[float] = []
    for back in range(HISTORY // WEEK):
        end = last - back * WEEK
        share = measure_share(counts, event, end - WEEK + _DAY, end)
        if share is None:
            break
        weeks.append(share)
    if not weeks or weeks[0] < _SPOKEN_OF:
        return None
    noticed = max(_SPOKEN_OF, _MORE * sorted(weeks)[len(weeks) // _QUIET_RANK])
    if statistics.fmean(weeks[:_SMOOTH_WEEKS]) < noticed:
        noticed = _SPOKEN_OF
    first = 0
    for back in range(1, len(weeks)):
        if statistics.fmean(weeks[back : back + _SMOOTH_WEEKS]) < noticed:
            break
        if weeks[back] >= noticed:
            first = back
    return last - (first + 1) * WEEK + _DAY


def _is_clear(counts: Counts, subject: str, last: date, usual: float) -> bool:
    """Vrai si le nombre de titres du mois s'écarte de l'habitude plus que par hasard."""
    recent = [found for day, found in counts.items() if last - timedelta(_MONTH) < day <= last]
    expected = usual * sum(found.get(ALL_TITLES, 0) for found in recent) / 1000
    actual = sum(found.get(subject, 0) for found in recent)
    return abs(actual - expected) >= _CLEAR * math.sqrt(max(expected, 1.0))
