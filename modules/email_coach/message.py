"""Message en cours d'écriture dans une autre application (Strategy par OS).

Windows : UI Automation, sans rien à installer. Linux et macOS : pas encore implémentés.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class OpenMessage:
    """Ce qui entoure le texte du message."""

    has_attachment: bool
    # Textes affichés au-dessus du message qui peuvent nommer le destinataire. Exclus du
    # `repr` : un nom ou une adresse ne doit jamais finir dans un log.
    header: tuple[str, ...] = field(default=(), repr=False)


class MessageReader(Protocol):
    """Lit ce qui entoure le champ actif."""

    def read(self, *, pictures_count: bool) -> OpenMessage | None:
        """Lit le message dans lequel se trouve le curseur.

        Args:
            pictures_count: Une image collée dans le texte compte comme un fichier joint.

        Returns:
            `None` si l'utilisateur n'écrit pas un message.
        """
        ...


def create_message_reader() -> MessageReader | None:
    """Lecteur pour cet OS, `None` s'il n'est pas géré.

    À appeler depuis le fil qui l'utilisera (règle de Windows).
    """
    if sys.platform != "win32":
        return None
    from modules.email_coach.windows_message import WindowsMessageReader

    return WindowsMessageReader()
