"""Ce qu'Email Coach trouve à dire d'un message, et que Writing Coach affiche.

Les deux modules ne se connaissent pas : `main.py` les relie avec ces types.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class FamiliarWords:
    """Des mots trop familiers pour le destinataire, et de quoi les remplacer.

    Le texte est exclu du `repr` : il ne doit jamais finir dans un log.
    """

    start: int
    words: str = field(repr=False)
    formal: str = field(repr=False)


@dataclass(frozen=True)
class MailAdvice:
    """Conseils sur le message en cours d'écriture. Vide : rien à dire."""

    # Le message annonce un fichier : est-il joint ? `None` : rien d'annoncé, ou on ne sait pas.
    has_attachment: bool | None = None
    # Vide si le ton convient.
    familiar: tuple[FamiliarWords, ...] = ()
    # Pour qui le ton ne convient pas, vide si on ne sait pas.
    recipient: str = field(default="", repr=False)
    # Salutation polie, comme « Bonjour Madame Laurent ». Vide si le ton convient.
    greeting: str = field(default="", repr=False)

    @property
    def lacks_attachment(self) -> bool:
        """Une pièce jointe annoncée est absente, c'est sûr."""
        return self.has_attachment is False


# Texte écrit par l'utilisateur -> conseils sur le message où il se trouve.
CheckMail = Callable[[str], MailAdvice]
