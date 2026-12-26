"""Page de réglages d'Email Coach dans la fenêtre d'Iris."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QWidget

from shared.i18n import tr
from shared.launcher.module_screen import (
    AiModuleControls,
    build_ai_consent_row,
    build_module_screen,
)
from shared.launcher.widgets import build_settings_row, build_settings_section
from shared.ui_theme.theme import Theme

_ROWS = (
    (
        "Ton trop familier",
        "« Salut » dans un mail à un prof ou à un employeur : Iris le surligne en jaune "
        "et propose une version polie. Il regarde pour ça le nom du destinataire, sans "
        "l'envoyer sur Internet.",
    ),
    (
        "Pièce jointe oubliée",
        "Si ton message annonce un fichier et qu'il n'y en a pas, un trombone apparaît sur "
        "la pastille. Iris regarde pour ça les noms des fichiers joints au message, sans "
        "les ouvrir ni rien envoyer.",
    ),
    (
        "C'est toi qui envoies",
        "Iris ne clique jamais sur « Envoyer » à ta place. Ses conseils s'affichent avec ceux "
        "de Writing Coach : les deux modules marchent ensemble.",
    ),
)
_AI_TITLE = "Reformulation polie par l'IA"
_AI_DESCRIPTION = (
    "Quand tu cliques sur la pastille d'Iris, le texte de ton mail est envoyé à l'IA (Groq) pour "
    "le reformuler. C'est le même accord que pour Writing Coach. Jamais sans clic."
)


def build_email_coach_screen(
    theme: Theme,
    controls: AiModuleControls,
    *,
    on_back: Callable[[], None],
    on_changed: Callable[[], None],
) -> QWidget:
    """Construit la page de réglages du module.

    Args:
        theme: Thème actif.
        controls: Le module.
        on_back: Appelé au clic sur « Modules », dans le fil d'Ariane.
        on_changed: Appelé après chaque changement, pour redessiner l'écran.
    """
    rows = [build_settings_row(theme, tr(title), tr(text), QWidget()) for title, text in _ROWS]
    rows.append(
        build_ai_consent_row(
            theme, controls, title=_AI_TITLE, description=_AI_DESCRIPTION, on_changed=on_changed
        )
    )
    return build_module_screen(
        theme,
        controls,
        name="Email Coach",
        icon_key="email",
        sections=[build_settings_section(theme, tr("Avant l'envoi"), rows)],
        on_back=on_back,
        on_changed=on_changed,
    )
