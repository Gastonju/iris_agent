"""Writing Coach dans la fenêtre d'Iris : tuile, ligne du catalogue, page de réglages."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from shared.i18n import tr
from shared.launcher.module_catalog import ModuleInfo
from shared.launcher.qml_data_adapter import TileStatus
from shared.launcher.widgets import (
    Card,
    ToggleSwitch,
    build_module_breadcrumb,
    build_module_header,
    build_settings_row,
    build_settings_section,
    make_button,
    make_icon_badge,
    make_label,
    make_status_pill,
    style_frame,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_NAME = "Writing Coach"
# Un conseil d'Iris, à traduire. Les autres clés contiennent les mots de l'utilisateur.
_IRIS_RULE = "IRIS"
WRITING_AI_TITLE = "Relecture et reformulation par l'IA"
WRITING_AI_DESCRIPTION = (
    "Quand tu cliques sur la pastille d'Iris, le texte que tu écris est envoyé à l'IA (Groq) "
    "pour trouver les fautes plus difficiles et le reformuler. Jamais sans clic, et jamais le "
    "mail cité en dessous."
)
_TILE_LABELS = {
    ModuleStatus.PAUSED: "En pause",
    ModuleStatus.STARTING: "Démarrage…",
    ModuleStatus.RUNNING: "En cours",
    ModuleStatus.UNAVAILABLE: "Indisponible",
}
_STATUS_NOTES = {
    ModuleStatus.STARTING: "Le correcteur se prépare : environ 30 secondes.",
    ModuleStatus.UNAVAILABLE: (
        "Le correcteur n'est pas installé ou n'a pas démarré. Éteins puis rallume le module. Si "
        "ça ne suffit pas, réinstalle Iris."
    ),
}


class WritingCoachControls(Protocol):
    """Ce que la fenêtre d'Iris peut lire et changer du module."""

    @property
    def status(self) -> ModuleStatus:
        """Ce que fait le module en ce moment."""
        ...

    def set_enabled(self, enabled: bool) -> None:
        """Allume ou éteint le module."""
        ...

    @property
    def ai_consent_granted(self) -> bool:
        """L'utilisateur accepte l'envoi de son texte à l'IA."""
        ...

    def set_ai_consent(self, granted: bool) -> None:
        """Accorde ou retire cet accord."""
        ...

    @property
    def ignored_faults(self) -> tuple[str, ...]:
        """Fautes à ne plus signaler, sous la forme `règle:mots`."""
        ...

    def stop_ignoring(self, key: str) -> None:
        """Signale à nouveau une faute ignorée."""
        ...


def writing_coach_tile(status: ModuleStatus) -> TileStatus:
    """Ce qu'affiche la tuile de l'Accueil."""
    return TileStatus(
        on=status is not ModuleStatus.PAUSED,
        live=status is ModuleStatus.RUNNING,
        label=tr(_TILE_LABELS[status]),
    )


def build_writing_coach_row(
    theme: Theme,
    module: ModuleInfo,
    coach: WritingCoachControls,
    *,
    on_configure: Callable[[], None],
    on_changed: Callable[[], None],
) -> QWidget:
    """Construit la ligne du module dans l'écran « Modules ».

    Args:
        theme: Thème actif.
        module: Textes du catalogue.
        coach: Le module.
        on_configure: Appelé au clic sur « Configurer ».
        on_changed: Appelé après chaque changement, pour redessiner l'écran.
    """
    card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    layout = QHBoxLayout(card)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(14)
    layout.addWidget(
        make_icon_badge(
            module.icon, accent=theme.teal, tint=theme.teal_tint_active, box_size=48, icon_size=24
        )
    )
    texts = QVBoxLayout()
    texts.setSpacing(3)
    name_row = QHBoxLayout()
    name_row.setSpacing(8)
    name_row.addWidget(make_label(module.name, color=theme.slate_900, size=16, bold=True))
    name_row.addWidget(make_status_pill(theme, coach.status))
    name_row.addStretch(1)
    texts.addLayout(name_row)
    texts.addWidget(make_label(tr(module.tagline), color=theme.slate_500, size=12))
    layout.addLayout(texts, 1)
    configure = make_button(tr("Configurer"), bg=theme.teal, fg=theme.white)
    configure.clicked.connect(lambda: on_configure())
    layout.addWidget(configure)
    layout.addWidget(_enabled_toggle(theme, coach, on_changed))
    return card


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
    content = QWidget()
    style_frame(content, "ui-writing-coach-screen", f"background-color: {theme.bg_app};")
    layout = QVBoxLayout(content)
    layout.setContentsMargins(32, 28, 32, 32)
    layout.setSpacing(16)
    layout.addWidget(build_module_breadcrumb(theme, _NAME, on_back))
    layout.addWidget(
        build_module_header(
            theme,
            icon_key="writing",
            name=_NAME,
            status=coach.status,
            toggle=_enabled_toggle(theme, coach, on_changed),
        )
    )
    layout.addWidget(
        build_settings_section(theme, tr("Relecture"), _reading_rows(theme, coach, on_changed))
    )
    layout.addWidget(
        build_settings_section(
            theme, tr("Fautes ignorées"), _ignored_rows(theme, coach, on_changed)
        )
    )
    layout.addStretch(1)
    return content


def _reading_rows(
    theme: Theme, coach: WritingCoachControls, on_changed: Callable[[], None]
) -> list[QWidget]:
    rows = []
    note = _STATUS_NOTES.get(coach.status)
    if note is not None:
        rows.append(build_settings_row(theme, tr(_TILE_LABELS[coach.status]), tr(note), QWidget()))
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

    def set_ai_consent(granted: bool) -> None:
        coach.set_ai_consent(granted)
        on_changed()

    ai_toggle = _toggle(theme, coach.ai_consent_granted, set_ai_consent)
    rows.append(
        build_settings_row(theme, tr(WRITING_AI_TITLE), tr(WRITING_AI_DESCRIPTION), ai_toggle)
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


def _enabled_toggle(
    theme: Theme, coach: WritingCoachControls, on_changed: Callable[[], None]
) -> ToggleSwitch:
    def set_enabled(enabled: bool) -> None:
        coach.set_enabled(enabled)
        on_changed()

    return _toggle(theme, coach.status is not ModuleStatus.PAUSED, set_enabled)


def _toggle(theme: Theme, checked: bool, on_toggled: Callable[[bool], None]) -> ToggleSwitch:
    toggle = ToggleSwitch(
        checked=checked, on_color=theme.teal, off_color=theme.slate_200, knob_color=theme.white
    )
    toggle.toggled.connect(on_toggled)
    return toggle
