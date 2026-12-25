"""La page que l'utilisateur a devant lui : son texte et ses champs de réponse."""

from __future__ import annotations

import platform
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from shared.screen_area import ScreenBox

# Tient la place d'un champ dans le texte. Caractère réservé : aucune page ne l'affiche.
FIELD_MARK = "\ue000"
# « cours.pdf » dans le titre ou l'adresse, « arxiv.org/pdf/… ».
_PDF_NAME = re.compile(r"\.pdf\b|/pdf/", re.IGNORECASE)


@dataclass(frozen=True)
class PageWindow:
    """Fenêtre au premier plan. Rapide à obtenir, à la différence de son contenu."""

    # Numéro de la fenêtre et son titre : changer d'onglet change la page.
    key: tuple[int, str] = field(repr=False)
    title: str = field(repr=False)
    area: ScreenBox


@dataclass(frozen=True)
class AnswerField:
    """Champ où l'on écrit une réponse courte."""

    label: str
    value: str = field(repr=False)
    has_focus: bool = False


@dataclass(frozen=True)
class Page:
    """Contenu d'une page. Le énième `FIELD_MARK` du texte est le énième champ."""

    title: str = field(repr=False)
    text: str = field(repr=False)
    fields: tuple[AnswerField, ...] = ()
    # Partie du texte visible à l'écran : positions de début et de fin.
    visible: tuple[int, int] = (0, 0)
    # PDF de cet ordinateur affiché par la page : son texte y est entier et numéroté.
    pdf: Path | None = field(default=None, repr=False)
    # Vide hors d'un navigateur. N'est donnée qu'au site lui-même.
    address: str = field(default="", repr=False)


def shows_pdf(title: str, address: str) -> bool:
    """Le navigateur ou le logiciel affiche un PDF, d'après son titre ou son adresse."""
    return _PDF_NAME.search(f"{title}\n{address}") is not None


class PageReader(Protocol):
    """Accès à la page affichée (Strategy, une implémentation par OS)."""

    def active(self) -> PageWindow | None:
        """Fenêtre au premier plan, `None` si Iris n'a pas à la regarder."""
        ...

    def read(self, window: PageWindow) -> Page | None:
        """Contenu de `window`, `None` s'il n'est pas lisible ou pas encore chargé."""
        ...


def create_page_reader() -> PageReader | None:
    """Accès aux pages de cet ordinateur, à créer dans le fil qui s'en servira.

    Returns:
        `None` là où Iris ne sait pas encore lire les autres applications.
    """
    if platform.system() != "Windows":
        return None
    from modules.tutor.windows_page import WindowsPageReader

    return WindowsPageReader()
