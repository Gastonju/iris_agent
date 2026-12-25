"""Champ où l'utilisateur écrit, dans n'importe quelle application (Strategy par OS).

Windows : UI Automation, l'accès prévu pour les lecteurs d'écran, sans rien à
installer. Linux et macOS : pas encore implémentés.
"""

from __future__ import annotations

import sys
from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from typing import Protocol

from modules.writing_coach.faults import Fault, Severity
from shared.screen_area import ScreenBox

# Dans un long document, seul ce qui entoure la frappe est relu.
PASSAGE_CHARS = 3000


@dataclass(frozen=True)
class Mark:
    """Un morceau de faute à souligner : un mot coupé en fin de ligne en donne deux."""

    box: ScreenBox
    severity: Severity


class TextField(Protocol):
    """Un champ de texte d'une autre application."""

    @property
    def key(self) -> Hashable:
        """Identifie le champ, et la partie lue d'un long document."""
        ...

    def text(self) -> str | None:
        """Texte du champ, ou ce qui entoure le curseur dans un long document.

        `None` si l'application ne répond pas.
        """
        ...

    def cursor(self) -> int:
        """Position du curseur dans `text`, à quelques caractères près. 0 si elle est inconnue."""
        ...

    def area(self) -> ScreenBox | None:
        """Partie visible du champ, `None` s'il a disparu."""
        ...

    def locate(self, text: str, faults: Sequence[Fault]) -> None:
        """Retrouve chaque faute dans le champ, pour `marks`.

        Args:
            text: Texte dans lequel les fautes ont été trouvées.
            faults: Fautes, dans l'ordre du texte.
        """
        ...

    def marks(self) -> tuple[Mark, ...]:
        """Place actuelle à l'écran des fautes localisées et visibles."""
        ...

    def replace(self, text: str, fault: Fault) -> bool:
        """Remplace une faute, comme si l'utilisateur la retapait.

        Args:
            text: Texte attendu dans le champ : s'il a changé, rien n'est tapé.
            fault: Faute à remplacer par sa correction.

        Returns:
            `True` si le champ contient ensuite exactement le texte corrigé.
        """
        ...

    def put_cursor(self, text: str, position: int) -> None:
        """Place le curseur après le caractère `position` de `text`."""
        ...


class TextFieldReader(Protocol):
    """Trouve le champ où l'utilisateur est en train d'écrire."""

    def focused(self) -> TextField | None:
        """Champ actif, `None` si ce n'est pas un endroit où l'on rédige du texte."""
        ...


def create_text_field_reader() -> TextFieldReader | None:
    """Lecteur pour cet OS, `None` s'il n'est pas géré.

    À appeler depuis le fil qui l'utilisera (règle de Windows).
    """
    if sys.platform != "win32":
        return None
    from modules.writing_coach.windows_text_field import WindowsTextFieldReader

    return WindowsTextFieldReader()
