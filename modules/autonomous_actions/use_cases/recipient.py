"""Retrouve dans le carnet la personne à qui écrire. Tout se passe sur ce PC."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from modules.autonomous_actions.use_cases.same_text import is_same_text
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
    found = named(message.recipient, contacts)
    if len(found) != 1:
        return message
    contact, way = found[0], message.way
    if way is None and is_international(contact.phone):
        way = Way.WHATSAPP
    elif way is None and contact.email:
        way = Way.EMAIL
    return replace(message, phone=contact.phone, email=contact.email, way=way)


def named(name: str, contacts: Sequence[Contact]) -> tuple[Contact, ...]:
    """Les contacts que ce nom peut désigner, dans leur ordre.

    Args:
        name: Nom entier, ou prénom seul.
        contacts: Le carnet.
    """
    first, *_ = (*name.split(), "")
    # Lu à chaque lettre tapée : comparer tout à fait des milliers de noms ralentirait la frappe.
    start = plain(first)
    near = (contact for contact in contacts if plain(contact.name).startswith(start))
    return tuple(contact for contact in near if _is_named(contact, name))


def _is_named(contact: Contact, name: str) -> bool:
    """Par son nom entier, ou par son prénom seul."""
    wanted, words = name.split(), contact.name.split()
    if len(wanted) not in (1, len(words)):
        return False
    return all(map(is_same_text, wanted, words))
