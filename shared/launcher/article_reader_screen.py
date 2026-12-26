"""Page de réglages d'Article Reader (Aide à la lecture) dans la fenêtre d'Iris."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Protocol

from PySide6.QtWidgets import QHBoxLayout, QWidget

from shared.i18n import long_date, tr
from shared.launcher.confirm_dialog import confirm
from shared.launcher.module_screen import (
    AiModuleControls,
    build_ai_consent_row,
    build_module_screen,
)
from shared.launcher.widgets import build_settings_row, build_settings_section, make_button
from shared.ui_theme.theme import Theme

READING_AI_TITLE = "Résumés, explications et réponses par l'IA"
READING_AI_DESCRIPTION = (
    "Quand tu cliques sur « Résumer » ou « Expliquer », le texte sélectionné, ou l'article ou le "
    "PDF affiché avec ses images, est envoyé à l'IA (Groq), puis tes questions. Une image que tu "
    "entoures à l'écran l'est aussi, et rien autour. Jamais sans clic. Évite les documents "
    "confidentiels."
)
_HOW_TO = (
    (
        "Un passage",
        "Sélectionne du texte dans une page web, un mail, un document ou un PDF : une petite "
        "barre propose « Résumer » et « Expliquer ».",
    ),
    (
        "Un article du web",
        "Ouvre un article dans ton navigateur : la fleur d'Iris apparaît en bas à droite de sa "
        "fenêtre. Clique dessus, sans rien sélectionner. Iris regarde aussi les schémas de la "
        "page. Si l'article est réservé aux abonnés, Iris ne lit que ce que la page affiche.",
    ),
    (
        "Un PDF entier",
        "Ouvre un PDF : la même fleur apparaît en bas à droite de sa fenêtre. Clique dessus. "
        "Si c'est un cours, elle te propose aussi de le réviser. Iris regarde aussi ses schémas. "
        "Sur un site qui demande un mot de passe, enregistre d'abord le PDF sur ton ordinateur.",
    ),
    (
        "Une image, n'importe où",
        "Fais un clic droit sur l'icône d'Iris, près de l'heure, puis « Expliquer une "
        "image » : entoure un schéma avec la souris, dans Word, PowerPoint, une vidéo ou un "
        "site, et Iris te l'explique.",
    ),
    (
        "À voix haute",
        "Clique sur le bouton de lecture sous un résumé : Iris te le lit. La voix est fabriquée "
        "sur ton ordinateur, sans Internet.",
    ),
)


class KeptNote(Protocol):
    """Ce que la fenêtre d'Iris montre d'une lecture gardée."""

    @property
    def id(self) -> int:
        """Numéro de la note."""
        ...

    @property
    def kept_at(self) -> datetime:
        """Quand elle a été gardée."""
        ...

    @property
    def source(self) -> str:
        """Nom du document ou de la page, vide s'il est inconnu."""
        ...

    @property
    def title(self) -> str:
        """Idée principale."""
        ...


class ArticleReaderControls(AiModuleControls, Protocol):
    """Ce que la fenêtre d'Iris peut lire et changer du module."""

    @property
    def notes(self) -> Sequence[KeptNote]:
        """Lectures gardées, la plus récente d'abord."""
        ...

    def open_note(self, note_id: int) -> None:
        """Rouvre une lecture gardée dans le panneau."""
        ...

    def forget_note(self, note_id: int) -> None:
        """Supprime une note pour de bon."""
        ...


def build_article_reader_screen(
    theme: Theme,
    reader: ArticleReaderControls,
    *,
    on_back: Callable[[], None],
    on_changed: Callable[[], None],
) -> QWidget:
    """Construit la page de réglages du module.

    Args:
        theme: Thème actif.
        reader: Le module.
        on_back: Appelé au clic sur « Modules », dans le fil d'Ariane.
        on_changed: Appelé après chaque changement, pour redessiner l'écran.
    """
    how_to = [
        build_settings_row(theme, tr(title), tr(description), QWidget())
        for title, description in _HOW_TO
    ]
    consent = build_ai_consent_row(
        theme,
        reader,
        title=READING_AI_TITLE,
        description=READING_AI_DESCRIPTION,
        on_changed=on_changed,
    )
    return build_module_screen(
        theme,
        reader,
        name="Article Reader",
        icon_key="article",
        sections=[
            build_settings_section(theme, tr("Comment t'en servir"), how_to),
            build_settings_section(theme, tr("Tes notes"), _note_rows(theme, reader, on_changed)),
            build_settings_section(theme, tr("Accord pour l'IA"), [consent]),
        ],
        on_back=on_back,
        on_changed=on_changed,
    )


def _note_rows(
    theme: Theme, reader: ArticleReaderControls, on_changed: Callable[[], None]
) -> list[QWidget]:
    notes = reader.notes
    if notes:
        return [_note_row(theme, reader, note, on_changed) for note in notes]
    empty = tr("Clique sur « Garder dans mes notes » sous un résumé pour le retrouver ici.")
    return [build_settings_row(theme, tr("Rien pour l'instant"), empty, QWidget())]


def _note_row(
    theme: Theme, reader: ArticleReaderControls, note: KeptNote, on_changed: Callable[[], None]
) -> QWidget:
    buttons = QWidget()
    layout = QHBoxLayout(buttons)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)

    def forget() -> None:
        question = tr("Supprimer cette note ? Tu ne pourras pas la retrouver.")
        title = tr("Supprimer la note")
        if confirm(buttons, title, question, tr("Supprimer"), is_final=True):
            reader.forget_note(note.id)
            on_changed()

    open_button = make_button(tr("Ouvrir"), bg=theme.teal, fg=theme.white)
    open_button.clicked.connect(lambda: reader.open_note(note.id))
    forget_button = make_button(
        tr("Supprimer"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
    )
    forget_button.clicked.connect(lambda: forget())
    layout.addWidget(open_button)
    layout.addWidget(forget_button)
    date = long_date(note.kept_at)
    title = f"{note.source} · {date}" if note.source else date
    return build_settings_row(theme, title, note.title, buttons)
