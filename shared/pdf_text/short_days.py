"""Rend leur année aux dates d'un relevé qui ne l'écrit pas : « 03/12 », « 3 déc. », « Dec 3 »."""

from __future__ import annotations

import re
from calendar import monthrange
from collections.abc import Collection, Iterable, Iterator, Sequence
from datetime import date, timedelta
from itertools import combinations
from typing import NamedTuple

from shared.table_cells import find_habits, month_number, simple_text

# « 2026-12-03 », « 2026/12/3 », « 2026. 12. 03. » et « 20261203 ».
_YEAR_FIRST = re.compile(r"(\d{4})([-/.]) ?(\d{1,2})\2 ?(\d{1,2})\.?")
_ALL_DIGITS = re.compile(r"(20\d{2})(\d{2})(\d{2})")
# « 04 05 » et « 04 05 2026 », dans une colonne de jours.
_SPACED = re.compile(r"(\d{2}) (\d{2})(?: (\d{4}|\d{2}))?")
_NUMBERS = re.compile(r"(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{4}|\d{2}))?\.?")
# Aussi « 04MAY2026 », « MAY04 » et « 4 de mayo de 2026 ».
_DAY_THEN_MONTH = re.compile(
    r"(\d{1,2})(?:er|st|nd|rd|th)? ?(?:de )?([a-z]{3,9})(?: ?(?:de )?(\d{4}|\d{2}))?"
)
_MONTH_THEN_DAY = re.compile(r"([a-z]{3,9}) ?(\d{1,2})(?:st|nd|rd|th)?(?: (\d{4}))?")
# Les mêmes au milieu d'une phrase, et entières.
_YEAR_FIRST_INSIDE = re.compile(r"(?<![\d/.\-])(\d{4})([-/.]) ?(\d{1,2})\2 ?(\d{1,2})(?!\d)")
_NUMBERS_INSIDE = re.compile(r"(?<![\d/.\-])(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?![\d/\-])")
_DAY_THEN_MONTH_INSIDE = re.compile(
    r"\b(\d{1,2})(?:er|st|nd|rd|th)? ?(?:de )?([a-z]{3,9}) ?(?:de )?(\d{4}|\d{2})\b"
)
_MONTH_THEN_DAY_INSIDE = re.compile(r"\b([a-z]{3,9}) (\d{1,2})(?:st|nd|rd|th)? (\d{4})\b")
# « APR 30/26 » : la barre est devant l'année.
_MONTH_DAY_YEAR_INSIDE = re.compile(r"\b([^\W\d_]{3,9})\.? (\d{1,2})/(\d{2})\b(?!/)")
# « 12/2026 » et « décembre 2026 ».
_MONTH_INSIDE = re.compile(r"(?<![\d/.\-])(\d{1,2})[/.\-](\d{4})(?!\d)")
_WRITTEN_MONTH_INSIDE = re.compile(r"\b([a-z]{3,9}) (\d{4})\b")
# « 28 déc 14:30 » n'est pas en 2014.
_HOUR = re.compile(r"\b\d{1,2} ?[:hH] ?\d{2}\b")
# Devant une date, en français, anglais, allemand, espagnol, italien, portugais et néerlandais.
_WEEKDAYS = frozenset(
    """
    lundi mardi mercredi jeudi vendredi samedi dimanche lun mar mer jeu ven sam dim
    monday tuesday wednesday thursday friday saturday sunday mon tue tues wed thu thur thurs fri sat
    sun montag dienstag mittwoch donnerstag freitag samstag sonnabend sonntag mo di mi do fr sa so
    lunes martes miercoles jueves viernes sabado domingo mie jue vie sab dom
    lunedi martedi mercoledi giovedi venerdi domenica gio
    segunda terca quarta quinta sexta seg ter qua qui sex
    maandag dinsdag woensdag donderdag vrijdag zaterdag zondag ma wo vr za zo
    """.split()
)

_CENTURY = 2000
_LEAP_YEAR = 2024
_MONTHS_IN_YEAR = 12
_ONE_MONTH = timedelta(days=31)
_ONE_YEAR = timedelta(days=366)
# Jours, entre une opération et la période du relevé : un relevé de trois mois, dont on ne connaît
# que la fin.
_FARTHEST = 62
# La période et les soldes sont écrits au début ou à la fin : inutile d'essayer toutes les dates.
_MOST_AT_EACH_END = 20
# Une opération est parfois datée de quelques jours après aujourd'hui.
_LATE = timedelta(days=5)


class _Day(NamedTuple):
    """Une date, dont l'année manque peut-être."""

    year: int | None
    month: int
    day: int

    def on(self, year: int) -> date | None:
        """Cette date, cette année-là. `None` pour un 29 février qui n'existe pas."""
        try:
            return date(year, self.month, self.day)
        except ValueError:
            return None

    def near(self, first: date, last: date) -> date | None:
        """Cette date, l'année où elle est dans cette période, ou au plus près."""
        years = range(first.year - 1, last.year + 2) if self.year is None else (self.year,)
        dates = [found for year in years if (found := self.on(year))]
        # Un solde au 31 décembre compte déjà les opérations de ce jour : la date est la suivante.
        return min(
            dates, key=lambda day: (_outside(day, first, last), -day.toordinal()), default=None
        )


def is_day(text: str) -> bool:
    """Vrai si le texte n'est qu'une date, avec ou sans année.

    Args:
        text: Une cellule. Un jour de la semaine peut précéder la date, et une étoile la suivre.
    """
    return _is_date(_bare(text))


def add_years(rows: Sequence[Sequence[str]], others: Sequence[str], today: date) -> list[list[str]]:
    """Écrit en entier les dates sans année, et celles qu'un tableur ne saurait pas lire.

    L'année vient de la période du relevé et de la date de ses soldes. Une date qu'on ne sait pas
    compléter reste comme elle est : mieux vaut une date manquante, que la personne voit, qu'une
    année inventée. « 02/01 » devient « 02/01/2026 » si ses deux sens sont en 2026 : il reste à
    demander lequel est le bon.

    Args:
        rows: Pour chaque opération, dans leur ordre, son jour puis ses autres dates (`is_day` est
            vrai pour toutes).
        others: Le reste du relevé, sans les libellés.
        today: Date du jour.
    """
    rows = [[_bare(text) for text in row] for row in rows]
    order = _is_month_first([text for row in rows for text in row], others)
    readings = [_reading(rows, others, today, one) for one in (False, True) if order in (one, None)]
    if order is None:
        # « 09/01 » : un seul des deux sens met peut-être toutes les opérations dans la période.
        inside = [reading for reading in readings if reading.is_inside]
        if len(inside) != 1:
            return _undecided(rows, readings, _reading(rows, others, today, None))
        readings = inside
    return _completed(rows, readings[0])


def _bare(text: str) -> str:
    """« jeu. 03/12* » et « 03 12 » deviennent « 03/12 ». « Mar 3 », lui, est le 3 mars."""
    text = text.strip("* ")
    if _SPACED.fullmatch(text):
        return text.replace(" ", "/")
    first, _, rest = text.partition(" ")
    return rest if simple_text(first) in _WEEKDAYS and not _is_date(text) else text


def _is_date(text: str) -> bool:
    return any(_read(text, month_first) is not None for month_first in (False, True))


class _Reading(NamedTuple):
    """Les dates d'un relevé, lues dans un sens.

    `own` est le jour de chaque opération, et `is_inside` dit si la période les contient tous.
    """

    days: list[list[_Day | None]]
    own: list[date | None]
    is_inside: bool


def _completed(rows: Sequence[Sequence[str]], reading: _Reading) -> list[list[str]]:
    return [
        [_written(*pair, own) for pair in zip(texts, days, strict=True)]
        for texts, days, own in zip(rows, reading.days, reading.own, strict=True)
    ]


def _undecided(
    rows: Sequence[Sequence[str]], both: Iterable[_Reading], neither: _Reading
) -> list[list[str]]:
    """Donne leur année, sans choisir leur sens, aux dates qui sont dans la même des deux côtés."""
    tables = [_completed(rows, reading) for reading in (neither, *both)]
    return [
        [_with_year(*texts) for texts in zip(*row, strict=True)]
        for row in zip(*tables, strict=True)
    ]


def _with_year(text: str, day_first: str, month_first: str) -> str:
    found = _NUMBERS.fullmatch(text)
    one, other = _YEAR_FIRST.fullmatch(day_first), _YEAR_FIRST.fullmatch(month_first)
    if not (found and one and other) or found[3] or one[1] != other[1]:
        return text
    return f"{text.rstrip('.')}{text[found.end(1)]}{one[1]}"


def _reading(
    rows: Sequence[Sequence[str]], others: Sequence[str], today: date, month_first: bool | None
) -> _Reading:
    days = [[_read(text, month_first) for text in row] for row in rows]
    wholes = [next((day.on(day.year) for day in row if day and day.year), None) for row in days]
    period = [day for text in others for day in _whole_days(text, month_first is True)]
    firsts = [next((day for day in row if day), None) for row in days]
    short = {day for day, whole in zip(firsts, wholes, strict=True) if day and not whole}
    away, placed = _placed(short, period or [day for day in wholes if day], today)
    own = [
        whole or (placed.get(first) if first else None)
        for first, whole in zip(firsts, wholes, strict=True)
    ]
    return _Reading(days, own, bool(short) and away == 0)


def _written(text: str, day: _Day | None, own: date | None) -> str:
    """Une date en entier : la plus proche du jour de son opération, `own`."""
    # « 03/12/2026 » se lit déjà partout, « 03 Dec 26 » non.
    if day is None or own is None or (day.year and _NUMBERS.fullmatch(text)):
        return text
    whole = day.near(own, own)
    return whole.isoformat() if whole else text


def _is_month_first(days: Sequence[str], others: Sequence[str]) -> bool | None:
    """Le mois est-il écrit avant le jour ? `None` si rien ne le prouve."""
    pairs = [found for text in days if (found := _NUMBERS.fullmatch(text))]
    if any(int(found[1]) > _MONTHS_IN_YEAR for found in pairs):
        return False
    if any(int(found[2]) > _MONTHS_IN_YEAR for found in pairs):
        return True
    habits = find_habits([*days, *others])
    return habits.month_first if habits.is_order_sure else None


def _read(text: str, month_first: bool | None) -> _Day | None:
    """La date que ce texte est tout entier.

    « 03/05 » est le 3 mai ou le 5 mars : si rien ne le dit (`month_first` vaut `None`), on ne
    devine pas.
    """
    if found := _YEAR_FIRST.fullmatch(text):
        return _day(found[1], int(found[3]), found[4])
    if found := _ALL_DIGITS.fullmatch(text):
        return _day(found[1], int(found[2]), found[3])
    if found := _NUMBERS.fullmatch(text):
        if month_first is None:
            return None
        month, day = (found[1], found[2]) if month_first else (found[2], found[1])
        return _day(found[3], int(month), day)
    plain = simple_text(text)
    if found := _DAY_THEN_MONTH.fullmatch(plain):
        return _day(found[3], month_number(found[2]), found[1])
    if found := _MONTH_THEN_DAY.fullmatch(plain):
        return _day(found[3], month_number(found[1]), found[2])
    return None


def _whole_days(text: str, month_first: bool) -> Iterator[date]:
    """Les dates complètes d'une phrase. Un mois seul vaut son premier et son dernier jour."""
    plain = simple_text(_HOUR.sub(" ", text))
    days = [_day(found[1], int(found[3]), found[4]) for found in _YEAR_FIRST_INSIDE.finditer(text)]
    for found in _NUMBERS_INSIDE.finditer(text):
        month, day = (found[1], found[2]) if month_first else (found[2], found[1])
        days.append(_day(found[3], int(month), day))
    for found in _DAY_THEN_MONTH_INSIDE.finditer(plain):
        days.append(_day(found[3], month_number(found[2]), found[1]))
    for found in _MONTH_THEN_DAY_INSIDE.finditer(plain):
        days.append(_day(found[3], month_number(found[1]), found[2]))
    for found in _MONTH_DAY_YEAR_INSIDE.finditer(text):
        days.append(_day(found[3], month_number(simple_text(found[1])), found[2]))
    months = [(found[2], int(found[1])) for found in _MONTH_INSIDE.finditer(text)]
    months += [
        (found[2], month)
        for found in _WRITTEN_MONTH_INSIDE.finditer(plain)
        if (month := month_number(found[1]))
    ]
    for year, month in months:
        if 1 <= month <= _MONTHS_IN_YEAR:
            days += [
                _day(year, month, "1"),
                _day(year, month, str(monthrange(int(year), month)[1])),
            ]
    for one in days:
        if one and one.year and (whole := one.on(one.year)):
            yield whole


def _day(year: str | None, month: int | None, day: str) -> _Day | None:
    if month is None:
        return None
    whole = None if year is None else int(year) + (_CENTURY if len(year) == 2 else 0)
    found = _Day(whole, month, int(day))
    return found if found.on(whole or _LEAP_YEAR) else None


def _placed(
    days: Collection[_Day], known: Iterable[date], today: date
) -> tuple[int, dict[_Day, date]]:
    """Range ces jours dans la période du relevé, et dit de combien ils en dépassent.

    Vide si aucune période ne leur convient.

    La période est entre deux dates connues ; si le relevé n'a que celle de sa fin, dans le mois qui
    la précède. Une date étrangère au relevé, comme celle d'un tarif, donne d'autres périodes : la
    bonne est celle qui contient toutes les opérations, et la plus courte.
    """
    seen = list(dict.fromkeys(known))
    found = sorted({*seen[:_MOST_AT_EACH_END], *seen[-_MOST_AT_EACH_END:]})
    periods = [(True, day - _ONE_MONTH, day) for day in found]
    periods += [
        (False, first, last) for first, last in combinations(found, 2) if last - first <= _ONE_YEAR
    ]
    best, chosen = (_FARTHEST + 1, False, 0, 0), {}
    for is_guessed, first, last in periods:
        away, placed = 0, {}
        for day in days:
            near = day.near(first, last)
            if near is None or near > today + _LATE:
                break
            placed[day], away = near, max(away, _outside(near, first, last))
            if away > best[0]:
                break
        score = (away, is_guessed, (last - first).days, -last.toordinal())
        if len(placed) == len(days) and score < best:
            best, chosen = score, placed
    return best[0], chosen


def _outside(day: date, first: date, last: date) -> int:
    """Nombre de jours entre cette date et la période, zéro si elle est dedans."""
    return max((first - day).days, (day - last).days, 0)
