"""Ce qu'Iris écrit d'une action : titre, résumé, ce qui manque, demande de réservation."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, datetime, time

from PySide6.QtCore import QDate, QLocale, QTime

from shared.actions import (
    MAX_PEOPLE,
    Action,
    Booking,
    BookingKind,
    Field,
    Message,
    NewEvent,
    NewTask,
    Step,
    StepProblem,
    StepStatus,
    is_call,
    is_correctable,
    is_filled,
)
from shared.i18n import tr, translator

# Entre un titre et ce que sa fiche n'a pas de champ pour dire : « Maths · salle B12 · 14:00 ».
DETAIL = " · "

# Textes sources en français, à traduire avec `tr()`.
FIELD_NAMES = {
    Field.WHAT: "ce que tu réserves",
    Field.DAY: "le jour",
    Field.TIME: "l'heure",
    Field.PEOPLE: "le nombre de personnes",
    Field.WAY: "le moyen d'envoi",
    Field.PHONE: "le numéro de téléphone",
    Field.EMAIL: "l'adresse e-mail",
    Field.TEXT: "le texte du message",
}
_FILM, _TITLE = "le film", "le titre"
# Rempli, mais inutilisable tel quel.
WRONG_TEXTS = {
    Field.DAY: "Ce jour est passé.",
    Field.TIME: "Cette heure est passée.",
    Field.PEOPLE: "Le nombre de personnes va de 1 à {n}.",
    Field.PHONE: "Vérifie le numéro : il commence par l'indicatif du pays, comme +33.",
    Field.EMAIL: "Vérifie l'adresse e-mail.",
}
NOT_UNDERSTOOD = (
    "Iris n'a pas trouvé d'action à préparer. Il sait préparer une réservation, un message ou un "
    "appel, et noter un évènement ou une tâche."
)
# Une fiche attend : la demande était peut-être de la confirmer, ou de noter ce qui est réservé.
NOTHING_TO_CHANGE = (
    "Iris n'a rien trouvé à préparer ni à changer. Une fiche se confirme avec son bouton, et une "
    "réservation va dans ton agenda quand tu cliques sur « C'est réservé »."
)
# « Annule la table », une fois qu'elle est dans l'agenda : Iris n'y touche plus.
ALREADY_NOTED = "Ce qui est déjà noté se change dans « Calendrier » ou « À faire »."
PARTLY_READ = (
    "Iris n'a peut-être pas tout noté. Compare avec ta demande, et redemande ce qui manque."
)
# Pourquoi un appel où Iris parlait n'a pas abouti.
CALL_PROBLEMS = {
    StepProblem.NOT_CALLED: (
        "Iris n'a pas lancé l'appel. Si tu l'as lancé toi-même, à toi de parler. Sinon, vérifie "
        "que ton micro n'est pas coupé et que ton téléphone est relié à « Mobile connecté », puis "
        "réessaie."
    ),
    StepProblem.NO_ANSWER: "Personne n'a répondu.",
    StepProblem.NOTHING_HEARD: (
        "Iris n'a rien entendu : personne n'a répondu, ou le son est resté sur ton téléphone. Si "
        "l'appel dure encore, continue toi-même : ton micro est de retour."
    ),
    StepProblem.CALL_CUT: "L'appel s'est arrêté avant qu'Iris ait sa réponse.",
    StepProblem.AI_FAILED: (
        "L'IA n'a pas répondu à temps. Iris s'est excusée et a dit que tu rappellerais."
    ),
    StepProblem.CALL_BROKEN: (
        "Iris n'arrive plus à entendre ou à parler. Si l'appel dure encore, continue toi-même, et "
        "vérifie que ton micro n'est pas coupé dans Windows : plus rien ne s'entendrait."
    ),
    StepProblem.NOT_READY: (
        "Iris n'a pas réussi à se préparer. Personne n'a été appelé. Réessaie, ou redémarre Iris."
    ),
    StepProblem.ALREADY_ON_CALL: (
        "Un appel est déjà en cours dans « Mobile connecté ». Termine-le, puis réessaie."
    ),
}
TELL_THE_PLACE = "Si tu avais déjà réservé, préviens le lieu toi-même."
_ASKED = "Je voudrais réserver {wanted}, {when}."
_ASKED_IN_ITS_WORDS = "Je voudrais faire une réservation : {wanted}, {when}."


def spoken(title: str) -> str:
    """Un titre et ses détails tels qu'on les dit : « Maths, salle B12, 14:00 »."""
    return title.replace(DETAIL, ", ")


def title_of(action: Action) -> str:
    """Titre court : celui de la fiche, de l'évènement et de l'historique."""
    if isinstance(action, Booking):
        if action.kind is BookingKind.TABLE:
            if action.place:
                return tr("Table : {place}").format(place=action.place)
            return tr("Table au restaurant")
        if action.kind is BookingKind.CINEMA:
            return tr("Cinéma : {film}").format(film=action.what) if action.what else tr("Cinéma")
        return spoken(action.what) or tr("Réservation")
    if isinstance(action, Message) and is_call(action):
        if action.recipient:
            return tr("Appel à {name}").format(name=action.recipient)
        return tr("Appel")
    if isinstance(action, Message):
        if action.recipient:
            return tr("Message à {name}").format(name=action.recipient)
        return tr("Message")
    if isinstance(action, NewEvent):
        return spoken(action.title) or tr("Évènement")
    return spoken(action.title) or tr("Tâche")


def day_text(day: date, *, has_year: bool = True) -> str:
    """Jour en toutes lettres, avec son nom : « vendredi 1er janvier 2027 »."""
    is_first = day.day == 1 and translator.language == "fr"
    pattern = "dddd d'er' MMMM" if is_first else "dddd d MMMM"
    if has_year:
        pattern += " yyyy"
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


def length_text(minutes: int) -> str:
    """Durée : « 45 min », « 1 h », « 1 h 30 ».

    Args:
        minutes: La durée.
    """
    hours, rest = divmod(minutes, 60)
    if not hours:
        return tr("{m} min").format(m=rest)
    return tr("{h} h {m:02d}").format(h=hours, m=rest) if rest else tr("{h} h").format(h=hours)


def summary_of(action: Action) -> str:
    """Le quand et le combien, sur une ligne. Vide si rien n'est connu."""
    if isinstance(action, Message):
        return ""
    if isinstance(action, NewTask):
        return day_text(action.due) if action.due is not None else ""
    parts = [] if action.day is None else [moment_text(action.day, action.time)]
    if isinstance(action, NewEvent) and parts and action.time is None:
        parts.append(tr("toute la journée"))
    if isinstance(action, Booking) and action.people is not None:
        parts.append(people_text(action.people))
    if isinstance(action, Booking) and action.kind is BookingKind.TABLE and action.what:
        # Une fois la page ouverte, la fiche n'a plus de champ pour le souhait.
        parts.append(action.what)
    return " · ".join(parts)


def question_about(action: Action, missing: Sequence[Field]) -> str:
    """Dit ce qui ne va pas, puis ce qui manque : « Cette heure est passée. Il me manque le film. »

    Args:
        action: La fiche.
        missing: Voir `missing_fields`.
    """
    wrong = [field for field in missing if field in WRONG_TEXTS and is_filled(action, field)]
    names = [tr(_name_of(action, field)) for field in missing if field not in wrong]
    parts = [tr(WRONG_TEXTS[field]).format(n=MAX_PEOPLE) for field in wrong]
    if len(names) > 1:
        first, last = ", ".join(names[:-1]), names[-1]
        parts.append(tr("Il me manque {first} et {last}.").format(first=first, last=last))
    elif names:
        parts.append(tr("Il me manque {first}.").format(first=names[0]))
    return " ".join(parts)


def not_understood_text(steps: Iterable[Step]) -> str:
    """Ce qu'Iris répond quand l'IA n'a trouvé aucune action dans une demande.

    Args:
        steps: Toutes les fiches.
    """
    steps = tuple(steps)
    is_waiting = any(is_correctable(step) for step in steps)
    said = tr(NOTHING_TO_CHANGE if is_waiting else NOT_UNDERSTOOD)
    is_noted = any(
        step.status is StepStatus.DONE and not isinstance(step.action, Message) for step in steps
    )
    return f"{said} {tr(ALREADY_NOTED)}" if is_noted else said


def advice_about(dropped: Iterable[Step]) -> str:
    """Rappelle de prévenir le lieu quand une réservation déjà ouverte est retirée.

    Iris n'annule rien là-bas, et ne sait pas si c'était déjà réservé.

    Args:
        dropped: Les fiches retirées.

    Returns:
        Le rappel, vide si aucune page de réservation n'était ouverte.
    """
    was_opened = any(
        step.status is StepStatus.OPENED and isinstance(step.action, Booking) for step in dropped
    )
    return tr(TELL_THE_PLACE) if was_opened else ""


def _name_of(action: Action, field: Field) -> str:
    if field is not Field.WHAT:
        return FIELD_NAMES[field]
    if isinstance(action, NewEvent | NewTask):
        return _TITLE
    is_film = isinstance(action, Booking) and action.kind is BookingKind.CINEMA
    return _FILM if is_film else FIELD_NAMES[field]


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
        wanted = spoken(booking.what)
    if booking.people is not None:
        wanted = tr("{thing} pour {people}").format(
            thing=wanted, people=people_text(booking.people)
        )
    when = "" if booking.day is None else moment_text(booking.day, booking.time)
    # Les mots de la personne n'ont pas toujours d'article : « réserver coupe de cheveux ».
    is_named = booking.kind is not BookingKind.OTHER
    asked = tr(_ASKED if is_named else _ASKED_IN_ITS_WORDS).format(wanted=wanted, when=when)
    lines = [tr("Bonjour,"), asked]
    if booking.kind is BookingKind.TABLE and (wish := booking.what.rstrip(" .")):
        # Jamais « si possible » : c'est parfois une allergie.
        lines.append(tr("Précision : {wish}.").format(wish=wish))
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
