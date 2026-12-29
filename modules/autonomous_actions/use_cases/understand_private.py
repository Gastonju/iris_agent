"""Numéros, adresses et liens : ce qui n'en part pas vers l'IA, ce qu'on garde de sa réponse."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

from shared.actions import MAX_SHORT_CHARS, Action
from shared.phone_number import is_international, tidy_phone

# Les chiffres d'un même numéro, séparés ou non. Une virgule ou un mot l'arrêtent.
_PHONE = re.compile(r"\+?[0-9](?:[ \u00a0\u202f.()/-]*[0-9]){6,}")
# Mêmes signes, mais jamais un bout de « 06/12/34/56/78 » ni de « 0475/12.34.56 ».
_DATE = re.compile(
    r"(?<![0-9/])(?:[0-9]{1,2}/[0-9]{1,2}(?:/[0-9]{2,4})?|20[0-9]{2}-[01][0-9]-[0-3][0-9](?!-))"
    r"(?![0-9/])"
)
_LOCAL_PHONE = re.compile(r"[0-9]{7,15}")
# Plus court, un nombre peut être un prix ou une heure.
_FULL_PHONE_DIGITS = 9
_EMAIL = re.compile(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+")
# Un lien, même sans « https » : un nom de site suivi d'une page, ou d'une fin courante.
_LINK = re.compile(
    r"(?i:https?:/|www\.)\S*[\w/]"
    r"|(?<![\w@.-])(?:[\w-]+\.)+"
    r"(?:[a-z]{2,}/(?:\S*[\w/])?|(?:com|fr|net|org|eu|io|ch|uk|app|info|biz)\b)"
)
_LINK_START = re.compile(r"(?:https?:/+)?(?:www\.)?", re.IGNORECASE)
_MARK = re.compile(r"⟦([0-9]{1,3})⟧")
# À donner à l'IA avec un texte passé par `hide`.
MARK_RULE = (
    "« ⟦1⟧ » remplace un numéro ou une adresse qu'Iris garde pour elle : recopie ce signe tel quel."
)


def texts_of(drafts: Iterable[Action]) -> list[str]:
    """Tout ce qui est écrit dans des fiches."""
    return [text for draft in drafts for text in vars(draft).values() if isinstance(text, str)]


def private_words(drafts: Iterable[Action]) -> tuple[str, ...]:
    """Numéros et adresses écrits dans des fiches, y compris au milieu d'un message."""
    found = {word for text in texts_of(drafts) for word in (*_phones(text), *_EMAIL.findall(text))}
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
    for word in _phones(request):
        phone = tidy_phone(word, "")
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


def only_given(text: str, written: str) -> str:
    """Retire d'un texte de l'IA les liens, adresses et numéros que la personne n'a pas donnés.

    Args:
        text: Texte de l'IA, déjà sans caractère invisible : il cacherait un lien.
        written: Tout ce que la personne a écrit, nettoyé de même.
    """
    emails = {email.casefold() for email in _EMAIL.findall(written)}
    links = {_site(link) for link in _LINK.findall(written)}
    phones = {_digits(phone) for phone in _phones(written)}
    text = _EMAIL.sub(lambda found: found[0] if found[0].casefold() in emails else "", text)
    text = _LINK.sub(lambda found: found[0] if _site(found[0]) in links else "", text)
    for phone in _phones(text):
        digits = _digits(phone)
        if len(digits) >= _FULL_PHONE_DIGITS and digits not in phones:
            text = text.replace(phone, "")
    return text


def _phones(text: str) -> Iterator[str]:
    """Numéros écrits dans un texte. Une date n'en fait jamais partie."""
    for part in _DATE.split(text):
        yield from _PHONE.findall(part)


def _digits(phone: str) -> str:
    return tidy_phone(phone, "").removeprefix("+")


def _site(link: str) -> str:
    """Le lien, sans ce qui ne change pas où il mène. Une page garde ses majuscules."""
    site, slash, page = _LINK_START.sub("", link, count=1).partition("/")
    return f"{site.casefold()}{slash}{page}".rstrip("/")
