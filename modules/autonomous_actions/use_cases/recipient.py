"""Retrouve dans le carnet la personne à qui écrire. Tout se passe sur ce PC."""

from __future__ import annotations

import unicodedata
from dataclasses import replace

from shared.actions import Contact, Message, Way
from shared.phone_number import is_international
from shared.plain_text import plain


def with_contact(message: Message, contacts: tuple[Contact, ...]) -> Message:
    """Remplit le numéro et l'adresse d'un message, si son destinataire ne fait aucun doute.

    Un nom qui désigne deux contacts n'en choisit aucun : le message irait à quelqu'un d'autre.

    Args:
        message: Le message. S'il a déjà un numéro ou une adresse, il ne change pas.
        contacts: Le carnet.
    """
    if message.phone or message.email:
        return message
    found = [contact for contact in contacts if _is_named(contact, message.recipient)]
    if len(found) != 1:
        return message
    contact, way = found[0], message.way
    if way is None and is_international(contact.phone):
        way = Way.WHATSAPP
    elif way is None and contact.email:
        way = Way.EMAIL
    return replace(message, phone=contact.phone, email=contact.email, way=way)


def _is_named(contact: Contact, name: str) -> bool:
    """Par son nom entier, ou par son prénom seul."""
    wanted, words = name.split(), contact.name.split()
    if len(wanted) not in (1, len(words)):
        return False
    return all(_is_same_word(*pair) for pair in zip(wanted, words, strict=False))


def _is_same_word(one: str, other: str) -> bool:
    """Le même mot, majuscules ou accents oubliés compris.

    Deux accents différents font deux noms (« Hà » et « Hạ »), et hors de l'alphabet latin un signe
    en moins est une autre lettre (« たいき » et « だいき »).
    """
    one, other = (unicodedata.normalize("NFC", word.lower()) for word in (one, other))
    bare = plain(one)
    is_accent_forgotten = bare.isascii() and bare == plain(other) and bare in (one, other)
    return one == other or is_accent_forgotten
