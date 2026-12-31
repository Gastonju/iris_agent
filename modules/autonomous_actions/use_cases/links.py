"""Adresses qu'Iris ouvre : carte, recherche, WhatsApp, e-mail, appel.

Tout ce qui vient de la personne ou de l'IA y est encodé : un texte ne peut ni ajouter un
destinataire, ni changer de site.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from urllib.parse import quote

from shared.action_texts import DETAIL, day_text
from shared.actions import Booking, BookingKind
from shared.email_address import is_email
from shared.i18n import tr
from shared.phone_number import is_international, to_dial

# Limite de Google Maps.
MAX_SEARCH_CHARS = 2_048
# Windows coupe vers 2 083 caractères : un message coupé partirait sans que la personne le voie.
MAX_MESSAGE_CHARS = 2_000

_MAPS = "https://www.google.com/maps/search/?api=1&query="
_SEARCH = "https://www.google.com/search?q="
_WHATSAPP = "https://wa.me/"
_MAIL = "mailto:"
_CALL = "tel:"
_TO_REPLACE = "…"

_RESTAURANT = "restaurant"
_CINEMA, _SHOWTIMES = "Cinéma", "séances"
# Retour à la ligne d'un e-mail (RFC 6068).
_MAIL_LINE_END = "\r\n"


@dataclass(frozen=True)
class Link:
    """Une adresse à ouvrir."""

    address: str = field(repr=False)
    # Trop long : la personne devra coller le texte elle-même.
    is_text_left_out: bool = False


def booking_link(booking: Booking) -> Link:
    """Page où finir une réservation : une carte pour une table, une recherche pour le reste."""
    if booking.kind is BookingKind.TABLE:
        return _search_link(_MAPS, booking.place.strip() or _RESTAURANT, booking.city)
    if booking.kind is not BookingKind.CINEMA:
        # Sans la durée : on cherche où aller.
        what = booking.what.partition(DETAIL)[0]
        return _search_link(_SEARCH, what, booking.place, booking.city)
    wanted = f"{booking.what} {booking.place}".strip() or tr(_CINEMA)
    # Sans le jour, la page montre les séances d'aujourd'hui.
    day = "" if booking.day is None else day_text(booking.day, has_year=False)
    return _search_link(_SEARCH, wanted, booking.city, tr(_SHOWTIMES), day)


def whatsapp_link(phone: str, text: str) -> Link:
    """Message WhatsApp déjà écrit. Sans numéro international, WhatsApp demande à qui l'envoyer.

    Args:
        phone: Numéro, vide s'il n'est pas connu.
        text: Le message.
    """
    start = _WHATSAPP + (phone.removeprefix("+") if is_international(phone) else "")
    link = _with_text(start, f"?text={_encoded(_lines(text))}")
    if link.address == _WHATSAPP:
        # Sans numéro ni texte, WhatsApp n'ouvre rien : la personne remplacera ce signe.
        return replace(link, address=f"{_WHATSAPP}?text={_encoded(_TO_REPLACE)}")
    return link


def mail_link(email: str, subject: str, body: str) -> Link:
    """E-mail déjà écrit, dans l'appli de mail du PC.

    Args:
        email: Destinataire. Une adresse mal formée n'est pas mise : la personne la choisira.
        subject: Objet, vide s'il n'y en a pas.
        body: Texte du mail.
    """
    email = email.strip()
    start = _MAIL + (_encoded_email(email) if is_email(email) else "")
    title = " ".join(subject.split())
    if title:
        start = _shortened(f"{start}?subject=", title, MAX_MESSAGE_CHARS)
    mark = "&" if title else "?"
    return _with_text(start, f"{mark}body={_encoded(_lines(body, _MAIL_LINE_END))}")


def call_link(phone: str) -> Link | None:
    """Numéro passé à l'appli d'appels du PC. `None` s'il ne se compose pas (voir `to_dial`)."""
    number = to_dial(phone)
    return Link(_CALL + number) if number else None


def _search_link(start: str, *words: str) -> Link:
    query = " ".join(" ".join(words).split())
    return Link(_shortened(start, query, MAX_SEARCH_CHARS))


def _with_text(start: str, text: str) -> Link:
    if len(start) + len(text) > MAX_MESSAGE_CHARS:
        return Link(start, is_text_left_out=True)
    return Link(start + text)


def _shortened(start: str, words: str, limit: int) -> str:
    """Ajoute `words` à `start`, sans ses derniers caractères s'ils dépassent la limite."""
    words = words[:limit]
    while words and len(start) + len(_encoded(words)) > limit:
        words = words[:-1]
    return start + _encoded(words)


def _lines(text: str, end: str = "\n") -> str:
    return end.join(text.splitlines())


def _encoded_email(email: str) -> str:
    # L'arobase reste lisible : elle sépare le nom du site (RFC 6068).
    return "@".join(_encoded(part) for part in email.split("@"))


def _encoded(text: str) -> str:
    # `replace` : la moitié d'un emoji coupé en deux ne s'encode pas, et arrêterait tout.
    return quote(text, safe="", errors="replace")
