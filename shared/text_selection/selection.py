"""Données échangées autour d'une sélection de texte.

Le texte est exclu du `repr` : il vient de l'écran de l'utilisateur et ne doit
jamais finir dans un log (voir `security.md`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ScreenPoint:
    """Position en pixels physiques de l'écran (pas les pixels logiques de Qt)."""

    x: int
    y: int


@dataclass(frozen=True)
class DragGesture:
    """Glissement du bouton gauche : le geste qui sélectionne du texte."""

    press: ScreenPoint
    release: ScreenPoint


@dataclass(frozen=True)
class SelectionReading:
    """Réponse de l'application à « quel texte est sélectionné ? ».

    `text` vaut `None` si l'application ne donne pas accès à son texte, et une
    chaîne vide si elle y donne accès mais que rien n'est sélectionné.
    `in_pdf` signale un PDF affiché dans un navigateur : son texte est préparé
    page après page, donc une réponse vide n'y prouve pas l'absence de sélection.
    """

    text: str | None = field(repr=False)
    in_pdf: bool = False


@dataclass(frozen=True)
class Selection:
    """Texte sélectionné, prêt à être utilisé par un module."""

    text: str = field(repr=False)


@dataclass(frozen=True)
class SelectionAction:
    """Bouton ajouté à la barre par un module.

    `label` est le texte source en français (traduit à l'affichage).
    """

    label: str
    handler: Callable[[Selection], None]
