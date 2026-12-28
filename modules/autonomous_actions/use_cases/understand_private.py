"""Numéros et adresses e-mail : ce qui n'en part pas vers l'IA, ce qu'on garde de sa réponse."""

from __future__ import annotations

import re
from collections.abc import Iterable

from shared.actions import MAX_SHORT_CHARS, Action
from shared.phone_number import is_international, tidy_phone

# Les chiffres d'un même numéro, séparés ou non. Une virgule, une barre ou un mot l'arrêtent.
_PHONE = re.compile(r"\+?[0-9](?:[ \u00a0\u202f.()-]*[0-9]){6,}")
_LOCAL_PHONE = re.compile(r"[0-9]{7,15}")
_EMAIL = re.compile(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+")
_MARK = re.compile(r"⟦([0-9]{1,3})⟧")
# À donner à l'IA avec un texte passé par `hide`.
MARK_RULE = (
    "« ⟦1⟧ » remplace un numéro ou une adresse qu'Iris garde pour elle : recopie ce signe tel quel."
)


def private_words(drafts: Iterable[Action]) -> tuple[str, ...]:
    """Numéros et adresses écrits dans des fiches, y compris au milieu d'un message."""
    texts = [text for draft in drafts for text in vars(draft).values() if isinstance(text, str)]
    found = {
        match.group()
        for text in texts
        for form in (_PHONE, _EMAIL)
        for match in form.finditer(text)
    }
    # Le plus long d'abord : un numéro peut en contenir un autre.
    return tuple(sorted(found, key=lambda word: (-len(word), word)))


def hide(text: str, words: tuple[str, ...]) -> str:
    """Met un signe à la place de chaque mot de `words`."""
    for number, word in enumerate(words, start=1):
        text = text.replace(word, f"⟦{number}⟧")
    return text


def show(text: str, words: tuple[str, ...]) -> str:
    """Remet les mots cachés par `hide`. Un signe inconnu disparaît."""

    def word_of(mark: re.Match[str]) -> str:
        number = int(mark[1])
        return words[number - 1] if 1 <= number <= len(words) else ""

    return _MARK.sub(word_of, text)


def phone_said(value: object, request: str) -> str:
    """Numéro donné par l'IA, seulement si la personne l'a écrit en entier.

    Args:
        value: Ce que l'IA a rendu.
        request: La demande entière : coupée, elle ferait passer un bout de numéro pour un vrai.

    Returns:
        Le numéro de la demande, sans espaces, sans indicatif deviné (voir `tidy_phone`), ou vide.
    """
    wanted = _digits(value) if isinstance(value, str) else ""
    for match in _PHONE.finditer(request):
        phone = tidy_phone(match.group(), "")
        is_valid = is_international(phone) or _LOCAL_PHONE.fullmatch(phone) is not None
        if is_valid and _digits(phone) == wanted:
            return phone
    return ""


def email_said(value: object, request: str) -> str:
    """Adresse e-mail donnée par l'IA, seulement si la personne l'a écrite. Sinon vide."""
    wanted = value.strip().casefold() if isinstance(value, str) else ""
    for match in _EMAIL.finditer(request):
        email = match.group()
        # Une adresse avec un accent est presque toujours mal écrite : mieux vaut la redemander.
        if email.casefold() == wanted and email.isascii() and len(email) <= MAX_SHORT_CHARS:
            return email
    return ""


def _digits(phone: str) -> str:
    return tidy_phone(phone, "").removeprefix("+")
