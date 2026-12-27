"""Ce que la fenêtre d'Iris montre de tout module : tuile, ligne du catalogue, réglages."""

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
    build_message_card,
    build_module_breadcrumb,
    build_module_header,
    build_settings_row,
    make_button,
    make_icon_badge,
    make_label,
    make_status_pill,
    style_frame,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

STATUS_LABELS = {
    ModuleStatus.PAUSED: "En pause",
    ModuleStatus.STARTING: "Démarrage…",
    ModuleStatus.RUNNING: "En cours",
    ModuleStatus.UNAVAILABLE: "Indisponible",
}


class ModuleControls(Protocol):
    """Ce que la fenêtre d'Iris peut lire et changer d'un module."""

    @property
    def status(self) -> ModuleStatus:
        """Ce que fait le module en ce moment."""
        ...

    def set_enabled(self, enabled: bool) -> None:
        """Allume ou éteint le module."""
        ...


class AiModuleControls(ModuleControls, Protocol):
    """Un module qui peut envoyer du texte à l'IA, avec l'accord de l'utilisateur."""

    @property
    def ai_consent_granted(self) -> bool:
        """L'utilisateur accepte l'envoi de son texte à l'IA."""
        ...

    def set_ai_consent(self, granted: bool) -> None:
        """Accorde ou retire cet accord."""
        ...


def module_tile(status: ModuleStatus) -> TileStatus:
    """Ce qu'affiche la tuile de l'Accueil."""
    return TileStatus(
        on=status is not ModuleStatus.PAUSED,
        live=status is ModuleStatus.RUNNING,
        label=tr(STATUS_LABELS[status]),
    )


def build_module_row(
    theme: Theme,
    module: ModuleInfo,
    controls: ModuleControls,
    *,
    on_configure: Callable[[], None],
    on_changed: Callable[[], None],
    on_open: Callable[[], None] | None = None,
    is_settings_only: bool = True,
) -> QWidget:
    """Construit la ligne d'un module dans l'écran « Modules ».

    Args:
        theme: Thème actif.
        module: Textes du catalogue.
        controls: Le module.
        on_configure: Appelé au clic sur « Configurer ».
        on_changed: Appelé après chaque changement, pour redessiner l'écran.
        on_open: Appelé au clic sur « Ouvrir », pour un module qui a sa propre fenêtre.
        is_settings_only: Faux si la page du module montre autre chose que des réglages : le bouton
            dit alors « Ouvrir ».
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
    name_row.addWidget(make_status_pill(theme, controls.status))
    name_row.addStretch(1)
    texts.addLayout(name_row)
    texts.addWidget(make_label(tr(module.tagline), color=theme.slate_500, size=12))
    layout.addLayout(texts, 1)
    if on_open is not None:
        layout.addWidget(build_open_button(theme, on_open))
    text = tr("Configurer") if is_settings_only else tr("Ouvrir")
    configure = make_button(text, bg=theme.teal, fg=theme.white)
    configure.clicked.connect(lambda: on_configure())
    layout.addWidget(configure)
    layout.addWidget(build_enabled_toggle(theme, controls, on_changed))
    return card


def build_open_button(theme: Theme, on_open: Callable[[], None]) -> QWidget:
    """Bouton « Ouvrir » d'un module qui a sa propre fenêtre."""
    button = make_button(tr("Ouvrir"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
    button.clicked.connect(lambda: on_open())
    return button


def build_module_screen(
    theme: Theme,
    controls: ModuleControls,
    *,
    name: str,
    icon_key: str,
    sections: list[QWidget],
    on_back: Callable[[], None],
    on_changed: Callable[[], None],
) -> QWidget:
    """Construit la page de réglages d'un module.

    Args:
        theme: Thème actif.
        controls: Le module.
        name: Nom du module.
        icon_key: Icône du module.
        sections: Réglages propres au module (voir `build_settings_section`).
        on_back: Appelé au clic sur « Modules », dans le fil d'Ariane.
        on_changed: Appelé après chaque changement, pour redessiner l'écran.
    """
    content = QWidget()
    style_frame(content, "ui-module-screen", f"background-color: {theme.bg_app};")
    layout = QVBoxLayout(content)
    layout.setContentsMargins(32, 28, 32, 32)
    layout.setSpacing(16)
    layout.addWidget(build_module_breadcrumb(theme, name, on_back))
    layout.addWidget(
        build_module_header(
            theme,
            icon_key=icon_key,
            name=name,
            status=controls.status,
            toggle=build_enabled_toggle(theme, controls, on_changed),
        )
    )
    for section in sections:
        layout.addWidget(section)
    layout.addStretch(1)
    return content


def build_ai_consent_row(
    theme: Theme,
    controls: AiModuleControls,
    *,
    title: str,
    description: str,
    on_changed: Callable[[], None],
) -> QWidget:
    """Construit la ligne qui accorde ou retire l'envoi à l'IA.

    Args:
        theme: Thème actif.
        controls: Le module.
        title: Titre (texte source en français).
        description: Ce qui est envoyé, et quand (texte source en français).
        on_changed: Appelé après chaque changement, pour redessiner l'écran.
    """

    def set_ai_consent(granted: bool) -> None:
        controls.set_ai_consent(granted)
        on_changed()

    toggle = make_toggle(theme, controls.ai_consent_granted, set_ai_consent)
    return build_settings_row(theme, tr(title), tr(description), toggle)


def build_enabled_toggle(
    theme: Theme, controls: ModuleControls, on_changed: Callable[[], None]
) -> ToggleSwitch:
    """Interrupteur qui allume ou éteint un module.

    Args:
        theme: Thème actif.
        controls: Le module.
        on_changed: Appelé après chaque changement.
    """

    def set_enabled(enabled: bool) -> None:
        controls.set_enabled(enabled)
        on_changed()

    return make_toggle(theme, controls.status is not ModuleStatus.PAUSED, set_enabled)


def build_paused_card(theme: Theme, controls: ModuleControls, text: str) -> QWidget:
    """Construit la carte d'un module en pause, avec de quoi le rallumer.

    Args:
        theme: Thème actif.
        controls: Le module.
        text: Ce que la pause change ici.
    """
    button = make_button(tr("Activer"), bg=theme.teal, fg=theme.white)
    button.clicked.connect(lambda: controls.set_enabled(True))
    title = tr("Portfolio est en pause")
    return build_message_card(theme, title, text, button)


def make_toggle(theme: Theme, checked: bool, on_toggled: Callable[[bool], None]) -> ToggleSwitch:
    """Interrupteur aux couleurs du thème.

    Args:
        theme: Thème actif.
        checked: Vrai s'il est allumé.
        on_toggled: Appelé avec son nouvel état.
    """
    toggle = ToggleSwitch(
        checked=checked, on_color=theme.teal, off_color=theme.slate_200, knob_color=theme.white
    )
    toggle.toggled.connect(on_toggled)
    return toggle
