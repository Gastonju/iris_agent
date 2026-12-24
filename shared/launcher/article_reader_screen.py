"""Page de réglages d'Article Reader (Aide à la lecture) dans la fenêtre d'Iris."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QWidget

from shared.i18n import tr
from shared.launcher.module_screen import (
    ModuleControls,
    build_ai_consent_row,
    build_module_screen,
)
from shared.launcher.widgets import build_settings_row, build_settings_section
from shared.ui_theme.theme import Theme

READING_AI_TITLE = "Résumés, explications et réponses par l'IA"
READING_AI_DESCRIPTION = (
    "Quand tu cliques sur « Résumer » ou « Expliquer », le texte sélectionné, l'article ou le PDF "
    "affiché est envoyé à l'IA (Groq), puis tes questions. Jamais sans clic. Évite les documents "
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
        "fenêtre. Clique dessus, sans rien sélectionner. Si l'article est réservé aux abonnés, "
        "Iris ne lit que ce que la page affiche.",
    ),
    (
        "Un PDF entier",
        "Ouvre un PDF : la même fleur apparaît en bas à droite de sa fenêtre. Clique dessus. "
        "Si c'est un cours, elle te propose aussi de le réviser.",
    ),
)


def build_article_reader_screen(
    theme: Theme,
    reader: ModuleControls,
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
            build_settings_section(theme, tr("Accord pour l'IA"), [consent]),
        ],
        on_back=on_back,
        on_changed=on_changed,
    )
