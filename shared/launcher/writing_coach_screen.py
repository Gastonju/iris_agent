"""Page de réglages de Writing Coach dans la fenêtre d'Iris."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from PySide6.QtWidgets import QWidget

from shared.i18n import tr
from shared.launcher.module_screen import (
    STATUS_LABELS,
    ModuleControls,
    build_ai_consent_row,
    build_module_screen,
)
from shared.launcher.widgets import build_settings_row, build_settings_section, make_button
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

# Un conseil d'Iris, à traduire. Les autres clés contiennent les mots de l'utilisateur.
_IRIS_RULE = "IRIS"
WRITING_AI_TITLE = "Relecture et reformulation par l'IA"
WRITING_AI_DESCRIPTION = (
    "Quand tu cliques sur la pastille d'Iris, le texte que tu écris est envoyé à l'IA (Groq) "
    "pour trouver les fautes plus difficiles et le reformuler. Jamais sans clic, et jamais le "
    "mail cité en dessous."
)
_STATUS_NOTES = {
    ModuleStatus.STARTING: "Le correcteur se prépare : environ 30 secondes.",
    ModuleStatus.UNAVAILABLE: (
        "Le correcteur n'est pas installé ou n'a pas démarré. Éteins puis rallume le module. Si "
        "ça ne suffit pas, réinstalle Iris."
    ),
}


class WritingCoachControls(ModuleControls, Protocol):
    """Ce que la fenêtre d'Iris peut lire et changer du module."""

    @property
    def ignored_faults(self) -> tuple[str, ...]:
        """Fautes à ne plus signaler, sous la forme `règle:mots`."""
        ...

    def stop_ignoring(self, key: str) -> None:
        """Signale à nouveau une faute ignorée."""
        ...


def build_writing_coach_screen(
    theme: Theme,
    coach: WritingCoachControls,
    *,
    on_back: Callable[[], None],
    on_changed: Callable[[], None],
) -> QWidget:
    """Construit la page de réglages du module.

    Args:
        theme: Thème actif.
        coach: Le module.
        on_back: Appelé au clic sur « Modules », dans le fil d'Ariane.
        on_changed: Appelé après chaque changement, pour redessiner l'écran.
    """
    reading = _reading_rows(theme, coach, on_changed)
    ignored = _ignored_rows(theme, coach, on_changed)
    return build_module_screen(
        theme,
        coach,
        name="Writing Coach",
        icon_key="writing",
        sections=[
            build_settings_section(theme, tr("Relecture"), reading),
            build_settings_section(theme, tr("Fautes ignorées"), ignored),
        ],
        on_back=on_back,
        on_changed=on_changed,
    )


def _reading_rows(
    theme: Theme, coach: WritingCoachControls, on_changed: Callable[[], None]
) -> list[QWidget]:
    rows = []
    note = _STATUS_NOTES.get(coach.status)
    if note is not None:
        rows.append(build_settings_row(theme, tr(STATUS_LABELS[coach.status]), tr(note), QWidget()))
    rows.append(
        build_settings_row(
            theme,
            tr("Pendant que tu écris"),
            tr(
                "Après une courte pause, Iris souligne tes fautes dans tes mails, tes messages et "
                "tes documents. Cette relecture se fait sur ton ordinateur. Elle ne lit jamais les "
                "mots de passe."
            ),
            QWidget(),
        )
    )

    rows.append(
        build_settings_row(
            theme,
            tr("Pièce jointe oubliée"),
            tr(
                "Si ton message annonce un fichier et qu'il n'y en a pas, un trombone apparaît sur "
                "la pastille. Iris regarde pour ça les noms des fichiers joints au message, sans "
                "les ouvrir ni rien envoyer."
            ),
            QWidget(),
        )
    )

    rows.append(
        build_ai_consent_row(
            theme,
            coach,
            title=WRITING_AI_TITLE,
            description=WRITING_AI_DESCRIPTION,
            on_changed=on_changed,
        )
    )
    return rows


def _ignored_rows(
    theme: Theme, coach: WritingCoachControls, on_changed: Callable[[], None]
) -> list[QWidget]:
    rows = [
        build_settings_row(
            theme,
            tr("Ce qu'Iris ne souligne plus"),
            tr("Clique « Ignorer » à côté d'une faute pour l'ajouter ici."),
            QWidget(),
        )
    ]
    return rows + [_ignored_row(theme, coach, key, on_changed) for key in coach.ignored_faults]


def _ignored_row(
    theme: Theme, coach: WritingCoachControls, key: str, on_changed: Callable[[], None]
) -> QWidget:
    def remove() -> None:
        coach.stop_ignoring(key)
        on_changed()

    button = make_button(
        tr("Retirer"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
    )
    button.clicked.connect(lambda: remove())
    rule, _, words = key.partition(":")
    return build_settings_row(theme, tr(words) if rule == _IRIS_RULE else words, "", button)
