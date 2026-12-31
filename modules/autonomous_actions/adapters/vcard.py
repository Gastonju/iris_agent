"""Contacts écrits en vCard, comme les donne iCloud.

Ce texte vient d'ailleurs : ses lignes et le nombre de contacts gardés sont bornés, et une fiche
abîmée est laissée sans perdre les autres. Photos, notes et anniversaires ne sont pas lus.
"""

from __future__ import annotations

import quopri
import re
from collections.abc import Iterator
from urllib.parse import unquote

from shared.actions import MAX_CONTACTS, MAX_SHORT_CHARS, Contact
from shared.clean_text import clean_line
from shared.email_address import is_email
from shared.phone_number import tidy_phone, to_dial

# Un nom ou un numéro tient dans une centaine de lettres.
_MAX_LINE_CHARS = 8_000
# « item1.TEL;TYPE=CELL:06 12 34 56 78 ». Un « : » entre guillemets ne finit pas les précisions.
_LINE = re.compile(r'(?:[\w-]+\.)?([\w-]+)((?:;(?:"[^"]*"|[^";:])*)*):(.*)', re.DOTALL | re.ASCII)
_ESCAPED = re.compile(r"\\([\\,;:nN])|;")
_NEXT_PART = "\0"
_QUOTED_PRINTABLE = {"QUOTED-PRINTABLE", "ENCODING=QUOTED-PRINTABLE"}
_MOBILE = {"CELL", "MOBILE"}
# Personne n'y répond.
_NOT_A_VOICE = {"FAX", "PAGER"}
_PREFERENCE = re.compile(r"PREF=([0-9]{1,3})")
# En 4.0, la préférence va de 1, la plus forte, à 100.
_NOT_PREFERRED = 101
# Ce que le téléphone compose après une pause : collé au numéro, il en ferait un autre.
_AFTER_PAUSE = re.compile(r"[,;]")
_LINK = "tel:"


def read_vcards(text: str) -> tuple[Contact, ...]:
    """Lit des contacts, sans jamais échouer : ce qui ne se lit pas est laissé.

    Une fiche sans nom, sans fin, ou sans numéro ni adresse e-mail qui puisse servir n'y est pas.

    Args:
        text: Une ou plusieurs fiches, de la version 2.1 à la 4.0.

    Returns:
        Les contacts, dans l'ordre du texte, `MAX_CONTACTS` au plus. Un numéro sans indicatif le
        reste : c'est à celui qui connaît le pays de le mettre (`tidy_phone`).
    """
    found: list[Contact] = []
    card: _Card | None = None
    for line in _lines(text):
        # Trop longue, elle est coupée : ce qu'il en reste ne dit plus la vérité.
        parts = _LINE.fullmatch(line) if len(line) <= _MAX_LINE_CHARS else None
        if parts is None:
            continue
        name, value = parts[1].upper(), parts[3]
        is_edge = value.strip().upper() == "VCARD"
        if name == "BEGIN" and is_edge:
            # Sans fin, la fiche d'avant s'en va : son dernier numéro est peut-être coupé.
            card = _Card()
        elif name == "END" and is_edge and card is not None:
            contact, card = card.contact, None
            if contact is not None:
                found.append(contact)
            if len(found) == MAX_CONTACTS:
                break
        elif card is not None:
            card.read(name, _words(parts[2]), value)
    return tuple(found)


def _lines(text: str) -> Iterator[str]:
    """Chaque ligne, avec ses suites. Au-delà de `_MAX_LINE_CHARS`, elle est coupée."""
    line, is_old, start = "", False, 0
    while start < len(text):
        end = text.find("\n", start)
        end = len(text) if end < 0 else end
        part = text[start : min(end, start + _MAX_LINE_CHARS + 1)].rstrip("\r")
        start = end + 1
        if line.endswith("=") and "QUOTED-PRINTABLE" in line.partition(":")[0].upper():
            line = line[:-1]
        elif part[:1] in (" ", "\t"):
            # En 2.1, l'espace fait partie du texte. Ensuite, elle ne fait que dire « suite ».
            part = part if is_old else part[1:]
        else:
            if line.upper().startswith("VERSION:"):
                is_old = line.endswith(":2.1")
            yield line
            line = part
            continue
        # Une photo prend des milliers de lignes : elles ne sont pas assemblées.
        if len(line) <= _MAX_LINE_CHARS:
            line += part
    yield line


class _Card:
    """Une fiche en cours de lecture. N'en garde que le meilleur numéro et la meilleure adresse."""

    def __init__(self) -> None:
        self._full_name = self._name_in_parts = self._phone = self._email = ""
        self._phone_rank = (True, _NOT_PREFERRED + 1)
        self._email_rank = _NOT_PREFERRED + 1

    @property
    def contact(self) -> Contact | None:
        """Le contact, `None` sans nom, ou sans numéro ni adresse."""
        name = self._full_name or self._name_in_parts
        if not name or not (self._phone or self._email):
            return None
        return Contact(name, self._phone, self._email)

    def read(self, name: str, words: set[str], value: str) -> None:
        """Retient cette ligne si elle dit un nom, un numéro ou une adresse."""
        if name == "FN":
            self._full_name = self._full_name or _one_line(";".join(_texts(words, value)))
        elif name == "N":
            family, given, middle, *_ = (*_texts(words, value), "", "", "")
            self._name_in_parts = _one_line(f"{given} {middle} {family}")
        elif name == "TEL" and not words & _NOT_A_VOICE:
            rank = (not words & _MOBILE, _preference(words))
            if rank < self._phone_rank and (phone := _usable_phone(words, value)):
                self._phone, self._phone_rank = phone, rank
        elif name == "EMAIL" and _preference(words) < self._email_rank:
            email = clean_line(";".join(_texts(words, value)), _MAX_LINE_CHARS)
            if len(email) <= MAX_SHORT_CHARS and is_email(email):
                self._email, self._email_rank = email, _preference(words)


def _usable_phone(words: set[str], value: str) -> str:
    """Le numéro, sans ses espaces. Vide s'il en deviendrait un autre."""
    text = ";".join(_texts(words, value)).strip()
    if text.lower().startswith(_LINK):
        text = unquote(text[len(_LINK) :])
    is_whole = not _AFTER_PAUSE.search(text) and to_dial(text)
    return tidy_phone(text, "") if is_whole else ""


def _words(options: str) -> set[str]:
    """Précisions d'une ligne : « CELL » et « PREF=1 », que le format dise « TYPE= » ou non."""
    words: set[str] = set()
    for option in options.upper().split(";"):
        key, _, values = option.rpartition("=")
        words |= set(values.strip('"').split(",")) if key in ("", "TYPE") else {option}
    return words


def _preference(words: set[str]) -> int:
    """Rang que la personne a donné à ce numéro : le plus petit d'abord."""
    if "PREF" in words:
        return 1
    ranks = (int(found[1]) for word in words if (found := _PREFERENCE.fullmatch(word)))
    return min(ranks, default=_NOT_PREFERRED)


def _texts(words: set[str], value: str) -> list[str]:
    """Le texte d'une ligne, coupé à ses « ; »."""
    if words & _QUOTED_PRINTABLE:
        charset = next((word[8:] for word in words if word.startswith("CHARSET=")), "UTF-8")
        value = _decoded(quopri.decodestring(value.encode(errors="replace")), charset)
    return _ESCAPED.sub(_unescaped, value).split(_NEXT_PART)


def _unescaped(found: re.Match[str]) -> str:
    sign: str | None = found[1]
    if sign is None:
        return _NEXT_PART
    return " " if sign in "nN" else sign


def _decoded(value: bytes, charset: str) -> str:
    try:
        return value.decode(charset)
    except (LookupError, ValueError):
        return value.decode(errors="replace")


def _one_line(name: str) -> str:
    return clean_line(name, MAX_SHORT_CHARS)
