"""Pièce jointe oubliée : le message en annonce une, mais aucun fichier n'y est joint."""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from typing import Protocol

from shared.plain_text import plain

# Cherché dans un texte sans accents ni majuscules.
_ANNOUNCES = re.compile(
    r"\ben pj\b"
    r"|\b(?:en|voir|cf|dans) (?:la |les |ma |mes )?pieces?[ -]jointes?\b"
    r"|\bci[ -]?joint(?:e|s|es)?\b"
    r"|\b(?:voir|voici|dans) (?:le |les |mon |mes )?(?:fichier|document)s? joints?\b"
    r"|\bje (?:te |vous |lui |leur )?joins\b"
    r"|\b(?:j'ai|je (?:t'|vous |lui |leur )ai|nous avons|on a) joint\b"
    r"|\b(?:i|we)(?:'ve| have|'m| am)? attach(?:ed|ing)?\b"
    r"|\b(?:find|see|is|are) (?:the |my )?(?:attached|attachments?)\b"
    r"|(?:^|, )attached (?:is|are|you|please|the|my)\b"
)
# « Le document que vous m'avez envoyé en pièce jointe » : c'est le fichier de l'autre.
_IS_THEIRS = re.compile(
    r"\brecue?s?\b|\b(?:tu m'as|vous m'avez|il m'a|elle m'a|ils m'ont)\b"
    r"|\b(?:received|you sent|you've sent|you attached)\b|\bpar telephone\b"
)
_SENTENCE_END = re.compile(r"[.!?;\n]+")
_PICTURE = re.compile(r"\b(?:photo|image|capture|screenshot|picture)s?\b")


class AttachmentFinder(Protocol):
    """Regarde si un fichier est joint au message en cours d'écriture (Strategy par OS)."""

    def has_attachment(self, *, pictures_count: bool) -> bool | None:
        """Cherche un fichier joint au message dans lequel se trouve le curseur.

        Args:
            pictures_count: Une image collée dans le texte compte comme un fichier joint.

        Returns:
            `None` si l'utilisateur n'écrit pas un message.
        """
        ...


def announces_attachment(text: str) -> bool:
    """`True` si l'auteur de `text` dit qu'il joint un fichier."""
    for sentence in _SENTENCE_END.split(plain(text).replace("’", "'")):
        announced = _ANNOUNCES.search(sentence)
        if announced and not _IS_THEIRS.search(sentence[: announced.end()]):
            return True
    return False


def lacks_attachment(text: str, finder: AttachmentFinder) -> bool:
    """`True` si `text` annonce un fichier et qu'on est sûr qu'aucun n'est joint."""
    if not announces_attachment(text):
        return False
    # « Voici la capture ci-jointe » : elle est souvent collée dans le texte. Sans ce mot,
    # une image est plutôt le logo de la signature.
    pictures_count = _PICTURE.search(plain(text)) is not None
    return finder.has_attachment(pictures_count=pictures_count) is False


def create_attachment_check() -> Callable[[str], bool]:
    """Prépare la vérification pour cet OS. À appeler depuis le fil qui s'en servira.

    Returns:
        Une fonction qui dit si un texte annonce une pièce jointe absente. Là où ce
        n'est pas encore possible, elle répond toujours non.
    """
    if sys.platform != "win32":
        return lambda _text: False
    from modules.email_coach.windows_attachments import WindowsAttachmentFinder

    finder = WindowsAttachmentFinder()
    return lambda text: lacks_attachment(text, finder)
