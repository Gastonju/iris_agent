"""Présentation d'Iris au tout premier lancement (plusieurs pages, "Suivant").

Retour de Gaston (2026-12-16) : avant de découvrir l'écran d'accueil, une
présentation flat design (même thème que le reste de l'app) qui explique ce
qu'Iris sait déjà faire et ce qui arrive, page par page. Reste plat (un seul
fichier) : ni argent, ni API externe, ni sécurité (voir `CLAUDE.md`, KISS).

Le contenu des pages "modules" vient directement de `module_catalog.
build_catalog()` — jamais de texte dupliqué ou inventé qui pourrait diverger
de ce qu'affiche vraiment l'écran "Modules" de `HomeWindow`.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QAbstractAnimation, QPropertyAnimation, Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from shared.app_paths import app_data_dir
from shared.i18n import tr
from shared.launcher.module_catalog import ModuleInfo, ModuleState, PlanSection, build_catalog
from shared.launcher.widgets import (
    Card,
    FramelessWindowBody,
    TitleBar,
    make_button,
    make_icon_badge,
    make_label,
    make_pill,
)
from shared.ui_theme import icons
from shared.ui_theme.theme import Theme, theme_manager

WIZARD_WIDTH = 720
WIZARD_HEIGHT = 560
PAGE_FADE_MS = 220
DOT_SIZE_PX = 7
DOT_ACTIVE_SIZE_PX = 20
_ONBOARDING_MARKER_NAME = ".onboarding_shown"

_STATE_LABEL: dict[ModuleState, str] = {
    ModuleState.ACTIVE: "Actif maintenant",
    ModuleState.SOON: "Bientôt",
    ModuleState.LOCKED: "À venir",
}


def has_seen_onboarding(*, marker_path: Path | None = None) -> bool:
    """Indique si la présentation a déjà été vue (fichier marqueur, voir `app_autostart.py`).

    Args:
        marker_path: Fichier marqueur à utiliser (remplaçable en test).
            `None` (défaut en usage réel) utilise le marqueur sous `app_data_dir()`.
    """
    path = marker_path if marker_path is not None else app_data_dir() / _ONBOARDING_MARKER_NAME
    return path.exists()


def mark_onboarding_seen(*, marker_path: Path | None = None) -> None:
    """Marque la présentation comme vue, pour ne plus jamais la réafficher au lancement.

    Args:
        marker_path: Fichier marqueur à utiliser (remplaçable en test).
            `None` (défaut en usage réel) utilise le marqueur sous `app_data_dir()`.
    """
    path = marker_path if marker_path is not None else app_data_dir() / _ONBOARDING_MARKER_NAME
    path.touch()


def _build_hero(theme: Theme, title: str, subtitle: str) -> QWidget:
    """Bloc commun à chaque page : grand badge + titre + sous-titre centrés."""
    container = QWidget()
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 8, 0, 20)
    layout.setSpacing(10)
    layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

    icon_badge = make_icon_badge(
        "focus", accent=theme.white, tint=theme.teal, box_size=64, icon_size=32
    )
    layout.addWidget(icon_badge, alignment=Qt.AlignmentFlag.AlignHCenter)

    title_label = make_label(title, color=theme.slate_900, size=20, bold=True)
    title_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    layout.addWidget(title_label)

    subtitle_label = make_label(subtitle, color=theme.slate_500, size=13)
    subtitle_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    subtitle_label.setWordWrap(True)
    layout.addWidget(subtitle_label)
    return container


def _build_welcome_page(theme: Theme) -> QWidget:
    """1ère page : qui est Iris, en une phrase."""
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(32, 24, 32, 12)
    layout.addWidget(
        _build_hero(
            theme,
            tr("Bienvenue sur Iris"),
            tr(
                "Ton assistant IA ambiant : il veille en arrière-plan et t'aide à rester "
                "concentré, sans jamais rien faire sans te le dire."
            ),
        )
    )
    layout.addStretch(1)
    return page


def _build_module_row(theme: Theme, module: ModuleInfo) -> QWidget:
    """Carte plate pour un module du catalogue (icône, nom, accroche, état)."""
    row = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(14, 12, 14, 12)
    layout.setSpacing(12)

    accent = theme.teal if module.is_active else theme.inactive_accent
    tint = theme.teal_surface if module.is_active else theme.inactive_tint
    layout.addWidget(
        make_icon_badge(module.icon, accent=accent, tint=tint, box_size=40, icon_size=20)
    )

    text_col = QVBoxLayout()
    text_col.setSpacing(2)
    text_col.addWidget(make_label(tr(module.name), color=theme.slate_900, size=13, bold=True))
    text_col.addWidget(make_label(tr(module.tagline), color=theme.slate_500, size=11))
    layout.addLayout(text_col, 1)

    state_fg = theme.green_dark if module.is_active else theme.slate_500
    state_bg = theme.green_surface if module.is_active else theme.slate_100
    layout.addWidget(make_pill(tr(_STATE_LABEL[module.state]), fg=state_fg, bg=state_bg, size=11))
    return row


def _build_plan_page(theme: Theme, section: PlanSection) -> QWidget:
    """1 page par plan (Free/Pro/Premium) : ses modules, dans l'ordre du catalogue."""
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(32, 16, 32, 12)
    layout.setSpacing(10)

    title_label = make_label(
        f"{tr('Plan')} {section.plan.value}", color=theme.slate_900, size=17, bold=True
    )
    title_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    layout.addWidget(title_label)
    subtitle_label = make_label(tr(section.subtitle), color=theme.slate_500, size=12)
    subtitle_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    layout.addWidget(subtitle_label)

    layout.addSpacing(6)
    for module in section.modules:
        layout.addWidget(_build_module_row(theme, module))
    layout.addStretch(1)
    return page


def _build_closing_page(theme: Theme) -> QWidget:
    """Dernière page : lance l'app pour de vrai (bouton "Commencer")."""
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(32, 24, 32, 12)
    layout.addWidget(
        _build_hero(
            theme,
            tr("C'est parti"),
            tr(
                "Focus Guard démarre dès que tu cliques sur Commencer. Les autres modules "
                "arrivent au fil des mises à jour."
            ),
        )
    )
    layout.addStretch(1)
    return page


def _build_pages(theme: Theme) -> list[QWidget]:
    """Construit toutes les pages : accueil, une par plan, puis clôture."""
    pages = [_build_welcome_page(theme)]
    pages.extend(_build_plan_page(theme, section) for section in build_catalog())
    pages.append(_build_closing_page(theme))
    return pages


def _build_dots(theme: Theme, count: int, current: int) -> QWidget:
    """Indicateur de progression (pastilles), reconstruit à chaque changement de page."""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    for index in range(count):
        dot = QFrame()
        active = index == current
        width = DOT_ACTIVE_SIZE_PX if active else DOT_SIZE_PX
        dot.setFixedSize(width, DOT_SIZE_PX)
        color = theme.teal if active else theme.slate_200
        dot.setStyleSheet(f"background-color: {color}; border-radius: {DOT_SIZE_PX // 2}px;")
        layout.addWidget(dot)
    return row


class OnboardingWizard(QMainWindow):
    """Fenêtre de présentation, affichée une seule fois avant l'écran d'accueil."""

    completed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        """Construit la présentation (thème actif, voir `theme_manager`)."""
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setFixedSize(WIZARD_WIDTH, WIZARD_HEIGHT)
        self._closing = False
        self._animation: QPropertyAnimation | None = None

        theme = theme_manager.current
        self.setWindowTitle(tr("Iris — bienvenue"))
        self.setWindowIcon(icons.build_app_icon(theme))

        self._pages = _build_pages(theme)
        self._stack = QStackedWidget()
        for page in self._pages:
            self._stack.addWidget(page)

        central = FramelessWindowBody(bg=theme.bg_app, border=theme.border_card)
        root_layout = central.content_layout
        root_layout.addWidget(TitleBar(theme, "Iris", tr("bienvenue")))
        root_layout.addWidget(self._stack, 1)

        self._dots_slot = QVBoxLayout()
        self._dots_slot.setContentsMargins(0, 0, 0, 4)
        root_layout.addLayout(self._dots_slot)
        self._render_dots(theme)

        root_layout.addLayout(self._build_nav_row(theme))
        self.setCentralWidget(central)

    def _render_dots(self, theme: Theme) -> None:
        """Reconstruit l'indicateur de pastilles pour la page courante."""
        while self._dots_slot.count():
            item = self._dots_slot.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        self._dots_slot.addWidget(_build_dots(theme, len(self._pages), self._stack.currentIndex()))

    def _build_nav_row(self, theme: Theme) -> QHBoxLayout:
        """Ligne "Passer" / Précédent / Suivant, en bas de la fenêtre."""
        row = QHBoxLayout()
        row.setContentsMargins(20, 0, 20, 18)
        row.setSpacing(10)

        self._skip_button = make_button(
            tr("Passer"), bg=theme.bg_app, fg=theme.slate_500, border=theme.border_card
        )
        self._skip_button.clicked.connect(self.close)
        row.addWidget(self._skip_button)
        row.addStretch(1)

        self._previous_button = make_button(
            tr("Précédent"), bg=theme.bg_app, fg=theme.slate_700, border=theme.border_card
        )
        self._previous_button.clicked.connect(self._go_previous)
        row.addWidget(self._previous_button)

        self._next_button = make_button(tr("Suivant"), bg=theme.teal, fg=theme.white)
        self._next_button.clicked.connect(self._on_next_clicked)
        row.addWidget(self._next_button)

        self._sync_nav_buttons()
        return row

    def _on_next_clicked(self) -> None:
        """Avance, ou ferme la présentation si "Suivant" est déjà devenu "Commencer".

        Connecté une seule fois dans `_build_nav_row` : la bascule se fait ici
        selon l'état courant, plutôt que de déconnecter/reconnecter le signal
        à chaque page (ce dernier `.disconnect()` d'un signal pas encore
        connecté se comportait différemment entre PyQt6 et PySide6).
        """
        if self._stack.currentIndex() == len(self._pages) - 1:
            self.close()
        else:
            self._go_next()

    def _sync_nav_buttons(self) -> None:
        """Ajuste visibilité et libellé des boutons de navigation à la page courante."""
        is_last = self._stack.currentIndex() == len(self._pages) - 1
        self._previous_button.setVisible(self._stack.currentIndex() > 0)
        self._skip_button.setVisible(not is_last)
        self._next_button.setText(tr("Commencer") if is_last else tr("Suivant"))

    def _go_next(self) -> None:
        """Avance d'une page (le dernier "Suivant" est déjà devenu "Commencer")."""
        self._go_to(self._stack.currentIndex() + 1)

    def _go_previous(self) -> None:
        """Recule d'une page."""
        self._go_to(self._stack.currentIndex() - 1)

    def _go_to(self, index: int) -> None:
        """Change de page avec un fondu, et resynchronise pastilles/boutons."""
        if not 0 <= index < len(self._pages):
            return
        self._stack.setCurrentIndex(index)
        self._animate_current_page()
        self._render_dots(theme_manager.current)
        self._sync_nav_buttons()

    def _animate_current_page(self) -> None:
        """Fondu d'entrée léger sur la page qui vient d'apparaître."""
        widget = self._stack.currentWidget()
        if widget is None:
            return
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(PAGE_FADE_MS)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        # Référence gardée sur `self` : une variable locale serait détruite
        # par le ramasse-miettes avant la fin de l'animation (même
        # précaution que pour les popups de notification, voir `main.py`).
        self._animation = animation
        animation.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)

    def closeEvent(self, event: QCloseEvent) -> None:
        """Marque la présentation comme vue, quelle que soit la façon dont elle se ferme."""
        if not self._closing:
            self._closing = True
            mark_onboarding_seen()
            self.completed.emit()
        super().closeEvent(event)
