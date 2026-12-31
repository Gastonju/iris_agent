"""Fichiers d'agenda : lecture (.ics, ou le .zip que donne Google Agenda) et écriture.

Le fichier vient d'Internet : taille, durée de lecture et nombre d'évènements sont bornés, et un
évènement abîmé est ignoré sans perdre les autres.
"""

from __future__ import annotations

import logging
import re
import time
import zipfile
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator
from datetime import UTC, date, datetime, timedelta, tzinfo
from datetime import time as day_time
from pathlib import Path, PurePath
from uuid import NAMESPACE_URL, uuid5

from dateutil.rrule import rrulestr
from icalendar import Calendar
from icalendar import Event as FileEvent
from icalendar.prop import vRecur

from modules.planner.task_list import Task
from modules.planner.task_title import title_elsewhere
from shared.agenda import MAX_NAME_CHARS, MAX_TITLE_CHARS, OWN_AGENDA, Agenda, Event
from shared.clean_text import clean_line

logger = logging.getLogger(__name__)

# Un agenda Google de dix ans pèse 2 à 3 Mo.
_MAX_BYTES = 10_000_000
_MAX_EVENTS = 20_000
_TIME_LIMIT_S = 60
# Un cours « chaque lundi » n'a souvent pas de fin : seules ces années sont gardées.
_PAST = timedelta(days=365)
_FUTURE = timedelta(days=730)
_ONE_DAY = timedelta(days=1)
# Une répétition plus serrée n'est pas celle d'un agenda, et peut occuper le PC sans fin.
_REPEATS = {"DAILY", "WEEKLY", "MONTHLY", "YEARLY"}
# « Cours (1).ics » : deuxième téléchargement du même agenda.
_COPY_NUMBER = re.compile(r"\s*\(\d+\)$")
# Au 1er janvier 2020 : le numéro de version doit tenir dans un petit nombre, et grandir.
_VERSION_START = datetime(2020, 1, 1, tzinfo=UTC)
_PRODUCT = "-//Iris Agent//Planner//FR"


class _TooBigError(ValueError):
    """Le fichier entier est refusé, pas seulement un évènement."""


def read_agendas(path: Path, today: date, own_uids: Collection[str] = ()) -> tuple[Agenda, ...]:
    """Lit les agendas d'un fichier. Peut durer plusieurs secondes.

    Args:
        path: Fichier .ics ou .zip.
        today: Date du jour. Les évènements de plus d'un an, ou dans plus de deux ans, sont laissés.
        own_uids: Tâches et évènements d'Iris, déjà au calendrier : laissés aussi.

    Returns:
        Les agendas qui ont au moins un évènement.

    Raises:
        OSError: Le fichier ne s'ouvre pas.
        ValueError: Ce n'est pas un agenda, ou il est trop gros.
    """
    window = _Window(today - _PAST, today + _FUTURE)
    found: dict[str, list[Event]] = defaultdict(list)
    for file_name, text in _calendar_texts(path):
        for calendar in Calendar.from_ical(text, multiple=True):
            name = _clean(calendar.get("X-WR-CALNAME"), MAX_NAME_CHARS) or file_name
            if name.strip().casefold() == OWN_AGENDA.casefold():
                # Sous ce nom, il effacerait les évènements ajoutés par Iris.
                name = f"{name.strip()} (2)"
            for event in _events(calendar, window, own_uids):
                found[name].append(event)
                if sum(map(len, found.values())) > _MAX_EVENTS:
                    raise _TooBigError("trop d'évènements")
    return tuple(Agenda(name, tuple(events)) for name, events in found.items())


def write_dates(path: Path, tasks: Iterable[Task], events: Iterable[Event], now: datetime) -> int:
    """Écrit les tâches datées qui restent à faire, et les évènements pas encore finis.

    Google Agenda ignore les « tâches » de ce format : elles y sont des évènements d'une journée.

    Args:
        path: Fichier .ics à créer ou à remplacer.
        tasks: Toutes les tâches.
        events: Évènements ajoutés dans Iris.
        now: Heure de l'export, avec son fuseau.

    Returns:
        Le nombre de dates écrites. À 0, aucun fichier n'est créé.

    Raises:
        OSError: Le fichier ne peut pas être écrit.
    """
    calendar = Calendar()
    calendar.add("prodid", _PRODUCT)
    calendar.add("version", "2.0")
    calendar.add("x-wr-calname", "Iris")
    for task in tasks:
        if task.due is None or task.is_done:
            continue
        day = _file_event(task.uid, title_elsewhere(task), task.due, task.due + _ONE_DAY, now)
        day.add("transp", "TRANSPARENT")
        calendar.add_component(day)
    local_now = now.astimezone().replace(tzinfo=None)
    for event in events:
        if event.ends <= local_now:
            continue
        try:
            # En temps universel : un téléphone réglé sur un autre fuseau montre le bon moment.
            starts, ends = (
                side.date() if event.is_all_day else side.astimezone(UTC)
                for side in (event.starts, event.ends)
            )
        except (OSError, OverflowError):
            # Une année mal tapée, comme 3027 : les autres dates sortent quand même.
            continue
        file_event = _file_event(uid_of(event), event.title, starts, ends, now)
        if event.place:
            file_event.add("location", event.place)
        calendar.add_component(file_event)
    count = len(calendar.subcomponents)
    if count:
        path.write_bytes(calendar.to_ical())
    return count


def uid_of(event: Event) -> str:
    """Nom unique d'un évènement ajouté dans Iris, tiré de son contenu.

    Ne pas changer cette recette : un agenda qui l'a déjà importé en ferait un doublon.
    """
    content = "\n".join(map(str, (event.title, event.place, *event.span)))
    return f"{uuid5(NAMESPACE_URL, content)}@iris-agent"


def _file_event(uid: str, title: str, start: date, end: date, now: datetime) -> FileEvent:
    event = FileEvent()
    event.add("uid", uid)
    event.add("dtstamp", now)
    # Un export plus récent remplace le précédent au lieu de faire un doublon.
    event.add("sequence", int((now - _VERSION_START).total_seconds() // 60))
    event.add("summary", title)
    event.add("dtstart", start)
    event.add("dtend", end)
    return event


def _calendar_texts(path: Path) -> Iterator[tuple[str, str]]:
    """Nom et contenu de chaque agenda du fichier."""
    if not zipfile.is_zipfile(path):
        if path.stat().st_size > _MAX_BYTES:
            raise ValueError("fichier trop gros")
        yield _name_from(path), _decoded(path.read_bytes())
        return
    room = _MAX_BYTES
    try:
        with zipfile.ZipFile(path) as archive:
            for entry in archive.infolist():
                inside = PurePath(entry.filename)
                if inside.suffix.lower() != ".ics":
                    continue
                # La taille annoncée peut mentir : la lecture est bornée aussi.
                with archive.open(entry) as file:
                    content = file.read(room + 1)
                room -= len(content)
                if room < 0:
                    raise ValueError("fichier trop gros")
                yield _name_from(inside), _decoded(content)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as error:
        raise ValueError("archive illisible") from error


def _name_from(path: PurePath) -> str:
    return _COPY_NUMBER.sub("", path.stem)[:MAX_NAME_CHARS] or path.stem


def _decoded(content: bytes) -> str:
    text = content.decode("utf-8-sig", errors="replace")
    if "BEGIN:VCALENDAR" not in text.upper():
        raise ValueError("ce n'est pas un agenda")
    return text


class _Window:
    """Période gardée, et temps accordé pour la lire."""

    def __init__(self, first: date, last: date) -> None:
        self.first = datetime.combine(first, day_time.min)
        self.last = datetime.combine(last, day_time.max)
        self._deadline = time.monotonic() + _TIME_LIMIT_S

    def check_time(self) -> None:
        if time.monotonic() > self._deadline:
            raise _TooBigError("agenda trop long à lire")


def _events(calendar: Calendar, window: _Window, own_uids: Collection[str]) -> Iterator[Event]:
    file_events = [event for event in calendar.walk("VEVENT") if isinstance(event, FileEvent)]
    # Séances déplacées ou annulées d'un cours répété : décrites à part, avec leur date d'origine.
    moved: dict[str, list[date | datetime]] = defaultdict(list)
    for file_event in file_events:
        original = getattr(file_event.get("RECURRENCE-ID"), "dt", None)
        if isinstance(original, date):
            moved[str(file_event.get("UID"))].append(original)
    skipped = 0
    for file_event in file_events:
        window.check_time()
        uid = str(file_event.get("UID"))
        if uid in own_uids or str(file_event.get("STATUS")).upper() == "CANCELLED":
            continue
        is_moved_one = "RECURRENCE-ID" in file_event
        try:
            yield from _occurrences(file_event, window, () if is_moved_one else moved[uid])
        except _TooBigError:
            raise
        except (ValueError, TypeError, OSError, OverflowError):
            skipped += 1
    if skipped:
        logger.info("Agenda importé : %d évènement(s) illisible(s).", skipped)


def _occurrences(
    file_event: FileEvent, window: _Window, moved: Iterable[date | datetime]
) -> Iterator[Event]:
    """Chaque séance d'un évènement, répété ou non."""
    start, end = file_event.start, file_event.end
    is_all_day = not isinstance(start, datetime)
    zone = start.tzinfo if isinstance(start, datetime) else None
    duration = max(end - start, timedelta(0))
    title = _clean(file_event.get("SUMMARY"), MAX_TITLE_CHARS)
    place = _clean(file_event.get("LOCATION"), MAX_TITLE_CHARS)
    absent = {_wall_time(day, zone) for day in (*file_event.exdates, *moved)}
    for wall in sorted(_starts(file_event, _wall_time(start, zone), zone, window) - absent):
        if wall + duration < window.first or wall > window.last:
            continue
        starts = wall if is_all_day else _local_time(wall, zone)
        ends = wall + duration if is_all_day else _local_time(wall + duration, zone)
        yield Event(title, place, starts, ends, is_all_day)


def _starts(
    file_event: FileEvent, first: datetime, zone: tzinfo | None, window: _Window
) -> set[datetime]:
    """Débuts des séances, à l'heure de l'agenda : 9 h reste 9 h après le changement d'heure."""
    starts = {_wall_time(day, zone) for day, _end in file_event.rdates}
    for rule in file_event.rrules:
        starts |= _repeated(rule, first, zone, window)
    return starts if file_event.rrules else starts | {first}


def _repeated(rule: vRecur, first: datetime, zone: tzinfo | None, window: _Window) -> set[datetime]:
    rule = vRecur(rule)
    until = rule.pop("UNTIL", None)
    last = window.last
    if until:
        # Sans heure, la dernière journée compte en entier.
        end = until[0]
        is_day = not isinstance(end, datetime)
        last = min(last, datetime.combine(end, day_time.max) if is_day else _wall_time(end, zone))
    if rule["FREQ"][0] not in _REPEATS or min(rule.get("INTERVAL", [1])) < 1:
        raise ValueError("répétition impossible")
    text = rule.to_ical().decode()  # type: ignore[no-untyped-call]
    starts: set[datetime] = set()
    for start in rrulestr(text, dtstart=first):
        window.check_time()
        if start > last:
            break
        # La marge garde une longue séance commencée avant la période.
        if start >= window.first - _PAST:
            starts.add(start)
        if len(starts) > _MAX_EVENTS:
            raise _TooBigError("trop de répétitions")
    return starts


def _wall_time(moment: date | datetime, zone: tzinfo | None) -> datetime:
    """Heure lue sur une horloge du fuseau `zone`, minuit pour une journée entière."""
    if not isinstance(moment, datetime):
        return datetime.combine(moment, day_time.min)
    if moment.tzinfo is not None and zone is not None:
        moment = moment.astimezone(zone)
    return moment.replace(tzinfo=None)


def _local_time(wall: datetime, zone: tzinfo | None) -> datetime:
    """Même instant, à l'heure de l'ordinateur."""
    if zone is None:
        return wall
    return wall.replace(tzinfo=zone).astimezone().replace(tzinfo=None)


def _clean(value: object, max_chars: int) -> str:
    """Texte sur une ligne, sans caractère invisible. Vide si le fichier n'en donne pas."""
    first = value[0] if isinstance(value, list) else value
    # Comme un titre lu en ligne : le calendrier regroupe les copies d'un même évènement.
    return "" if first is None else clean_line(str(first), max_chars)
