"""Retrouve dans le carnet la personne à joindre. Tout se passe sur ce PC."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import replace
from difflib import SequenceMatcher

from modules.autonomous_actions.use_cases.same_text import is_same_text
from shared.actions import Contact, Message, Way
from shared.phone_number import is_international, to_dial
from shared.plain_text import plain

# Combien de noms proposer quand Iris n'est pas sûre d'avoir bien entendu.
MAX_CHOICES = 3
# En dessous, le nom entendu et le contact ne se ressemblent plus. Mesuré sur les noms des tests.
_LIKENESS = 0.62
# Un nom nettement plus proche que les autres est proposé seul : un « oui » suffit.
_CLOSE_SECOND = 0.15
# Des lettres différentes pour un même son, en français ou en anglais : « Martial », « Marshall ».
_SOUNDS = tuple(
    (re.compile(pattern), sound)
    for pattern, sound in (
        (r"ph", "f"),
        (r"sch|sh|ch|ti(?=[aeo])|c(?=[eiy])|z|ç", "s"),
        (r"qu|q|c|k", "k"),
        (r"eau|au", "o"),
        (r"ai|ei|ay|ey", "e"),
        (r"y", "i"),
        (r"h|[^a-z ]", ""),
        (r"(.)\1+", r"\1"),
        # Muettes à la fin d'un mot.
        (r"(?<=\w\w)[estdx]+\b", ""),
    )
)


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


def to_call(name: str, contacts: Sequence[Contact]) -> tuple[Contact, ...]:
    """Les contacts que ce nom désigne et qui ont un numéro. Un seul : il ne fait aucun doute.

    Args:
        name: Le nom entendu. Entier, il l'emporte sur les prénoms : « Martial » n'est pas « Martial
            Dupont » si les deux sont dans le carnet.
        contacts: Le carnet.
    """
    found = _one_per_number(named(name, contacts))
    whole = [one for one in found if is_same_text(one.name, name)]
    return tuple(whole or found)


def closest(name: str, contacts: Sequence[Contact]) -> tuple[Contact, ...]:
    """Les contacts dont le nom ressemble le plus à ce qui a été entendu, le plus proche d'abord.

    À proposer, jamais à appeler sans demander.

    Args:
        name: Le nom entendu.
        contacts: Le carnet.

    Returns:
        `MAX_CHOICES` contacts au plus, tous avec un numéro. Un seul s'il est nettement plus proche,
        aucun si rien ne ressemble.
    """
    # `SequenceMatcher` prépare une fois son second texte, puis le compare à tous les autres.
    matcher = SequenceMatcher(None, "", _sound(name), autojunk=False)
    scored: list[tuple[float, Contact]] = []
    for contact in contacts:
        whole = _sound(contact.name)
        likeness = max(_likeness(matcher, part) for part in {whole, *whole.split()})
        if likeness >= _LIKENESS:
            scored.append((likeness, contact))
    scored.sort(key=lambda pair: -pair[0])
    least = scored[0][0] - _CLOSE_SECOND if scored else 0.0
    return _one_per_number(one for likeness, one in scored if likeness >= least)[:MAX_CHOICES]


def _one_per_number(contacts: Iterable[Contact]) -> tuple[Contact, ...]:
    """Ceux qui ont un numéro. La même personne est souvent dans deux comptes."""
    kept: dict[str, Contact] = {}
    for contact in contacts:
        if number := to_dial(contact.phone):
            kept.setdefault(number, contact)
    return tuple(kept.values())


def _likeness(matcher: SequenceMatcher[str], sound: str) -> float:
    matcher.set_seq1(sound)
    # Les deux premiers sont des majorants, bien plus rapides : le carnet a parfois 5 000 noms.
    if matcher.real_quick_ratio() < _LIKENESS or matcher.quick_ratio() < _LIKENESS:
        return 0.0
    return matcher.ratio()


def _sound(name: str) -> str:
    """Le nom à peu près comme il se prononce."""
    heard = plain(name)
    for pattern, sound in _SOUNDS:
        heard = pattern.sub(sound, heard)
    return " ".join(heard.split())
