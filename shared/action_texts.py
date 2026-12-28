"""Ce qu'Iris écrit d'une action : titre, résumé, ce qui manque, demande de réservation."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time

from PySide6.QtCore import QDate, QLocale, QTime

from shared.actions import (
    Action,
    Booking,
    BookingKind,
    Field,
    Message,
    NewEvent,
    NewTask,
)
from shared.i18n import tr, translator

# Textes sources en français, à traduire avec `tr()`.
FIELD_NAMES = {
    Field.WHAT: "ce que tu veux",
    Field.DAY: "le jour",
    Field.TIME: "l'heure",
    Field.PEOPLE: "le nombre de personnes",
    Field.WAY: "comment l'envoyer",
    Field.PHONE: "le numéro de téléphone",
    Field.EMAIL: "l'adresse e-mail",
    Field.TEXT: "le texte du message",
}
_FILM = "le film"


def title_of(action: Action) -> str:
    """Titre court : celui de la fiche, de l'évènement et de l'historique."""
    if isinstance(action, Booking):
        if action.kind is BookingKind.TABLE:
            if action.place:
                return tr("Table : {place}").format(place=action.place)
            return tr("Table au restaurant")
        if action.kind is BookingKind.CINEMA:
            return tr("Cinéma : {film}").format(film=action.what) if action.what else tr("Cinéma")
        return action.what or tr("Réservation")
    if isinstance(action, Message):
        if action.recipient:
            return tr("Message à {name}").format(name=action.recipient)
        return tr("Message")
    if isinstance(action, NewEvent):
        return action.title or tr("Évènement")
    return action.title or tr("Tâche")


def day_text(day: date) -> str:
    """Jour en toutes lettres, avec son nom : « vendredi 1er janvier 2027 »."""
    is_first = day.day == 1 and translator.language == "fr"
    pattern = "dddd d'er' MMMM yyyy" if is_first else "dddd d MMMM yyyy"
    return QLocale(translator.language).toString(QDate(day.year, day.month, day.day), pattern)


def time_text(moment: time) -> str:
    """Heure dans la langue de l'interface : « 20:00 » ou « 8:00 PM »."""
    clock = QTime(moment.hour, moment.minute)
    return QLocale(translator.language).toString(clock, QLocale.FormatType.ShortFormat)


def moment_text(day: date, at: time | None) -> str:
    """Jour, et heure s'il y en a une."""
    if at is None:
        return day_text(day)
    return tr("{day} à {time}").format(day=day_text(day), time=time_text(at))


def people_text(people: int) -> str:
    """Nombre de personnes en toutes lettres."""
    return tr("1 personne") if people == 1 else tr("{n} personnes").format(n=people)


def summary_of(action: Action) -> str:
    """Le quand et le combien, sur une ligne. Vide si rien n'est connu."""
    if isinstance(action, Message):
        return ""
    if isinstance(action, NewTask):
        return day_text(action.due) if action.due is not None else ""
    parts = [] if action.day is None else [moment_text(action.day, action.time)]
    if isinstance(action, Booking) and action.people is not None:
        parts.append(people_text(action.people))
    return " · ".join(parts)


def question_about(action: Action, missing: Sequence[Field]) -> str:
    """Demande ce qui manque : « Il me manque l'heure et le nombre de personnes. »"""
    is_film = isinstance(action, Booking) and action.kind is BookingKind.CINEMA
    names = [tr(_FILM if is_film and name is Field.WHAT else FIELD_NAMES[name]) for name in missing]
    if len(names) > 1:
        names = [", ".join(names[:-1]), names[-1]]
        return tr("Il me manque {first} et {last}.").format(first=names[0], last=names[1])
    return tr("Il me manque {first}.").format(first=names[0]) if names else ""


def booking_request(booking: Booking, name: str) -> str:
    """Ce qu'on écrit, ou ce qu'on dit au téléphone, pour réserver.

    Args:
        booking: Une réservation complète (voir `missing_fields`).
        name: Au nom de qui. Vide : la phrase s'en passe.
    """
    if booking.kind is BookingKind.TABLE:
        wanted = tr("une table")
    elif booking.kind is BookingKind.CINEMA:
        wanted = tr("des places pour « {film} »").format(film=booking.what)
    else:
        wanted = booking.what
    if booking.people is not None:
        wanted = tr("{thing} pour {people}").format(
            thing=wanted, people=people_text(booking.people)
        )
    when = "" if booking.day is None else moment_text(booking.day, booking.time)
    lines = [
        tr("Bonjour,"),
        tr("Je voudrais réserver {wanted}, {when}.").format(wanted=wanted, when=when),
    ]
    if name:
        lines.append(tr("La réservation est au nom de {name}.").format(name=name))
    lines += [tr("Est-ce possible ?"), tr("Merci d'avance.")]
    return "\n".join(lines)


def booking_subject(booking: Booking) -> str:
    """Objet du mail de réservation."""
    when = "" if booking.day is None else moment_text(booking.day, booking.time)
    return tr("Réservation, {when}").format(when=when) if when else tr("Réservation")


def past_moment_text(starts: datetime, *, is_all_day: bool) -> str:
    """Quand a lieu une action de l'historique."""
    return moment_text(starts.date(), None if is_all_day else starts.time())
