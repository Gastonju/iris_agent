"""Popup flottante d'alerte Focus Guard.

Dépend de `shared/ui_theme` (design tokens génériques), jamais de
`shared/launcher` : les couches UI (`shared/launcher`) et métier
(`modules/*`) restent mutuellement indépendantes, coordonnées uniquement par
`main.py` (composition root) — même règle que Dependency Inversion/Strategy
déjà appliquée au reste du projet.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from modules.focus_guard import constants
from shared.ui_theme.theme import Theme, theme_manager

_WIDGET_WIDTH_PX = 360
_DISTRACTION_WIDGET_WIDTH_PX = 420
_SCREEN_MARGIN_PX = 24


class DistractionNotification(QWidget):
    """Notification flottante affichée lors d'une alerte de distraction.

    Deux boutons, deux actions sur la fenêtre distrayante (`window_actions`) :
    "Fermer la distraction" la ferme (onglet ou fenêtre selon l'appli),
    "Reprendre le travail" la minimise seulement — plus doux, rien n'est
    perdu si l'utilisateur veut y revenir plus tard. Dans les deux cas, la
    détection en cours n'est pas réinitialisée ici — la surveillance
    continue normalement, une nouvelle alerte peut arriver via le cooldown
    si l'utilisateur reste distrait malgré tout.

    Une 2e rangée propose de mettre l'alerte en pause (`snooze_requested`,
    voir `FocusGuard.snooze_alerts_for`) : un bouton "Ignorer" générique
    (scope = `activity_label`, l'alerte exacte affichée) et, seulement si
    `site_scope` est fourni et distinct du libellé (ex. YouTube, où le
    libellé change à chaque vidéo), un 2e bouton "Ignorer tout {site}".
    """

    acknowledged = pyqtSignal()
    close_requested = pyqtSignal()
    minimize_requested = pyqtSignal()
    snooze_requested = pyqtSignal(str)

    def __init__(
        self,
        message: str,
        *,
        activity_label: str = "",
        site_scope: str | None = None,
        theme: Theme | None = None,
        auto_dismiss_ms: int = constants.POPUP_AUTO_DISMISS_MS,
        parent: QWidget | None = None,
    ) -> None:
        """Construit la popup et la positionne en bas à droite de l'écran principal.

        Args:
            message: Texte d'alerte déjà formaté (`detector.build_alert_message`).
            activity_label: Scope exact à ignorer si l'utilisateur clique
                "Ignorer" (`FocusGuard.current_alert_label`). Par défaut ""
                (pas de bouton utile tant que l'appelant ne le fournit pas).
            site_scope: Scope "site" (ex. "YouTube") à ignorer si
                l'utilisateur clique le 2e bouton, ou `None` pour ne pas
                l'afficher (`FocusGuard.current_alert_site_scope`).
            theme: Thème à appliquer (thème courant par défaut).
            auto_dismiss_ms: Délai avant fermeture automatique (réglage
                utilisateur, voir `FocusGuard.popup_auto_close_ms`).
            parent: Widget parent, le cas échéant.
        """
        # `WindowStaysOnTopHint` est indispensable : l'alerte doit interrompre
        # visuellement n'importe quelle appli au premier plan (navigateur
        # maximisé, jeu...), pas juste s'afficher dans l'ordre d'empilement
        # normal où elle resterait cachée derrière la fenêtre active (bug
        # constaté en test réel 2026-10-16 : 2 alertes confirmées par Groq
        # dans les logs, popup jamais vue car masquée par Chrome maximisé).
        # `WindowDoesNotAcceptFocus` : la popup ne doit JAMAIS devenir la
        # fenêtre au premier plan, même en cliquant son bouton — sinon
        # `window_actions.close_active_distraction()` se tromperait de
        # cible (elle fermerait la popup elle-même, pas la vraie distraction
        # derrière, voir le docstring de ce module).
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(_DISTRACTION_WIDGET_WIDTH_PX)
        active_theme = theme or theme_manager.current

        card = QWidget(self)
        card.setObjectName("card")
        card.setStyleSheet(
            f"#card {{ background-color: {active_theme.bg_card};"
            f" border: 1px solid {active_theme.amber_surface_border}; border-radius: 14px; }}"
        )
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 12, 16, 12)
        card_layout.setSpacing(8)

        label = QLabel(message)
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {active_theme.slate_900}; font-size: 13px;")
        card_layout.addWidget(label)

        button_row = QHBoxLayout()
        button_row.addStretch(1)

        close_button = QPushButton("Fermer la distraction")
        close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        close_button.setStyleSheet(
            f"QPushButton {{ background-color: {active_theme.amber}; color: {active_theme.white};"
            " border: none; border-radius: 8px; padding: 6px 14px; }"
        )
        close_button.clicked.connect(self._on_close)
        button_row.addWidget(close_button)

        button = QPushButton("Reprendre le travail")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(
            f"QPushButton {{ background-color: {active_theme.teal}; color: {active_theme.white};"
            " border: none; border-radius: 8px; padding: 6px 14px; }"
        )
        button.clicked.connect(self._on_acknowledge)
        button_row.addWidget(button)
        card_layout.addLayout(button_row)

        snooze_minutes = constants.ALERT_SNOOZE_MINUTES
        snooze_row = QHBoxLayout()
        snooze_row.addStretch(1)
        snooze_row.addWidget(
            self._build_snooze_button(f"Ignorer {snooze_minutes} min", activity_label, active_theme)
        )
        if site_scope is not None and site_scope != activity_label:
            snooze_row.addWidget(
                self._build_snooze_button(
                    f"Ignorer {site_scope} {snooze_minutes} min", site_scope, active_theme
                )
            )
        card_layout.addLayout(snooze_row)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

        self._dismiss_timer = QTimer(self)
        self._dismiss_timer.setSingleShot(True)
        self._dismiss_timer.timeout.connect(self._on_auto_dismiss)
        self._dismiss_timer.start(auto_dismiss_ms)

        self.adjustSize()
        self._move_to_bottom_right()

    def _build_snooze_button(self, text: str, scope: str, active_theme: Theme) -> QPushButton:
        """Construit un bouton "Ignorer" secondaire (style neutre, pas amber/teal)."""
        button = QPushButton(text)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(
            f"QPushButton {{ background-color: {active_theme.bg_card};"
            f" color: {active_theme.slate_600}; border: 1px solid {active_theme.slate_200};"
            " border-radius: 8px; padding: 6px 14px; }"
        )
        button.clicked.connect(lambda: self._on_snooze(scope))
        return button

    def _move_to_bottom_right(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        x = available.right() - self.width() - _SCREEN_MARGIN_PX
        y = available.bottom() - self.height() - _SCREEN_MARGIN_PX
        self.move(x, y)

    def _on_acknowledge(self) -> None:
        self._dismiss_timer.stop()
        self.minimize_requested.emit()
        self.acknowledged.emit()
        self.close()

    def _on_snooze(self, scope: str) -> None:
        self._dismiss_timer.stop()
        self.snooze_requested.emit(scope)
        self.acknowledged.emit()
        self.close()

    def _on_close(self) -> None:
        self._dismiss_timer.stop()
        self.close_requested.emit()
        self.acknowledged.emit()
        self.close()

    def _on_auto_dismiss(self) -> None:
        self.close()


class PomodoroPhaseNotification(QWidget):
    """Notification flottante affichée à chaque changement de phase Pomodoro.

    Volontairement distincte de `DistractionNotification` plutôt que
    réutilisée telle quelle : ses deux boutons ("Fermer la distraction"/
    "Reprendre le travail") n'ont pas de sens ici (il n'y a rien à fermer
    ni minimiser) — un simple message, teal (pas ambre, pas une alerte).
    """

    acknowledged = pyqtSignal()

    def __init__(
        self,
        message: str,
        *,
        theme: Theme | None = None,
        auto_dismiss_ms: int = constants.POPUP_AUTO_DISMISS_MS,
        parent: QWidget | None = None,
    ) -> None:
        """Construit la popup et la positionne en bas à droite de l'écran principal.

        Args:
            message: Texte déjà formaté (`pomodoro.build_phase_change_message`).
            theme: Thème à appliquer (thème courant par défaut).
            auto_dismiss_ms: Délai avant fermeture automatique (réglage
                utilisateur, voir `FocusGuard.popup_auto_close_ms`).
            parent: Widget parent, le cas échéant.
        """
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(_WIDGET_WIDTH_PX)
        active_theme = theme or theme_manager.current

        card = QWidget(self)
        card.setObjectName("card")
        card.setStyleSheet(
            f"#card {{ background-color: {active_theme.bg_card};"
            f" border: 1px solid {active_theme.teal_surface_border}; border-radius: 14px; }}"
        )
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 12, 16, 12)
        card_layout.setSpacing(8)

        label = QLabel(message)
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {active_theme.slate_900}; font-size: 13px;")
        card_layout.addWidget(label)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        button = QPushButton("OK")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(
            f"QPushButton {{ background-color: {active_theme.teal}; color: {active_theme.white};"
            " border: none; border-radius: 8px; padding: 6px 14px; }"
        )
        button.clicked.connect(self._on_acknowledge)
        button_row.addWidget(button)
        card_layout.addLayout(button_row)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

        self._dismiss_timer = QTimer(self)
        self._dismiss_timer.setSingleShot(True)
        self._dismiss_timer.timeout.connect(self._on_acknowledge)
        self._dismiss_timer.start(auto_dismiss_ms)

        self.adjustSize()
        self._move_to_bottom_right()

    def _move_to_bottom_right(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        x = available.right() - self.width() - _SCREEN_MARGIN_PX
        y = available.bottom() - self.height() - _SCREEN_MARGIN_PX
        self.move(x, y)

    def _on_acknowledge(self) -> None:
        self._dismiss_timer.stop()
        self.acknowledged.emit()
        self.close()


class BreakReminderNotification(QWidget):
    """Notification flottante affichée après une période prolongée sans pause.

    Même structure que `PomodoroPhaseNotification`/`EndOfDaySummaryNotification`
    (message + bouton "OK", teal, auto-fermeture) — gardée comme classe
    distincte plutôt que partagée, même raison que les deux autres.
    """

    acknowledged = pyqtSignal()

    def __init__(
        self,
        message: str,
        *,
        theme: Theme | None = None,
        auto_dismiss_ms: int = constants.POPUP_AUTO_DISMISS_MS,
        parent: QWidget | None = None,
    ) -> None:
        """Construit la popup et la positionne en bas à droite de l'écran principal.

        Args:
            message: Texte déjà formaté (`detector.build_break_reminder_message`).
            theme: Thème à appliquer (thème courant par défaut).
            auto_dismiss_ms: Délai avant fermeture automatique (réglage
                utilisateur, voir `FocusGuard.popup_auto_close_ms`).
            parent: Widget parent, le cas échéant.
        """
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(_WIDGET_WIDTH_PX)
        active_theme = theme or theme_manager.current

        card = QWidget(self)
        card.setObjectName("card")
        card.setStyleSheet(
            f"#card {{ background-color: {active_theme.bg_card};"
            f" border: 1px solid {active_theme.teal_surface_border}; border-radius: 14px; }}"
        )
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 12, 16, 12)
        card_layout.setSpacing(8)

        label = QLabel(message)
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {active_theme.slate_900}; font-size: 13px;")
        card_layout.addWidget(label)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        button = QPushButton("OK")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(
            f"QPushButton {{ background-color: {active_theme.teal}; color: {active_theme.white};"
            " border: none; border-radius: 8px; padding: 6px 14px; }"
        )
        button.clicked.connect(self._on_acknowledge)
        button_row.addWidget(button)
        card_layout.addLayout(button_row)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

        self._dismiss_timer = QTimer(self)
        self._dismiss_timer.setSingleShot(True)
        self._dismiss_timer.timeout.connect(self._on_acknowledge)
        self._dismiss_timer.start(auto_dismiss_ms)

        self.adjustSize()
        self._move_to_bottom_right()

    def _move_to_bottom_right(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        x = available.right() - self.width() - _SCREEN_MARGIN_PX
        y = available.bottom() - self.height() - _SCREEN_MARGIN_PX
        self.move(x, y)

    def _on_acknowledge(self) -> None:
        self._dismiss_timer.stop()
        self.acknowledged.emit()
        self.close()


class EndOfDaySummaryNotification(QWidget):
    """Notification flottante affichée à la fin de la journée de travail (bilan récapitulatif).

    Même structure que `PomodoroPhaseNotification` (message + bouton "OK",
    teal, auto-fermeture) — gardée comme classe distincte plutôt que
    partagée : la raison d'être de chaque popup diffère (bilan de fin de
    journée vs changement de phase Pomodoro), même règle que celle qui
    sépare déjà `PomodoroPhaseNotification` de `DistractionNotification`.
    """

    acknowledged = pyqtSignal()

    def __init__(
        self,
        message: str,
        *,
        theme: Theme | None = None,
        auto_dismiss_ms: int = constants.POPUP_AUTO_DISMISS_MS,
        parent: QWidget | None = None,
    ) -> None:
        """Construit la popup et la positionne en bas à droite de l'écran principal.

        Args:
            message: Texte déjà formaté (`detector.build_end_of_day_summary_message`).
            theme: Thème à appliquer (thème courant par défaut).
            auto_dismiss_ms: Délai avant fermeture automatique (réglage
                utilisateur, voir `FocusGuard.popup_auto_close_ms`).
            parent: Widget parent, le cas échéant.
        """
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(_WIDGET_WIDTH_PX)
        active_theme = theme or theme_manager.current

        card = QWidget(self)
        card.setObjectName("card")
        card.setStyleSheet(
            f"#card {{ background-color: {active_theme.bg_card};"
            f" border: 1px solid {active_theme.teal_surface_border}; border-radius: 14px; }}"
        )
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 12, 16, 12)
        card_layout.setSpacing(8)

        label = QLabel(message)
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {active_theme.slate_900}; font-size: 13px;")
        card_layout.addWidget(label)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        button = QPushButton("OK")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(
            f"QPushButton {{ background-color: {active_theme.teal}; color: {active_theme.white};"
            " border: none; border-radius: 8px; padding: 6px 14px; }"
        )
        button.clicked.connect(self._on_acknowledge)
        button_row.addWidget(button)
        card_layout.addLayout(button_row)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

        self._dismiss_timer = QTimer(self)
        self._dismiss_timer.setSingleShot(True)
        self._dismiss_timer.timeout.connect(self._on_acknowledge)
        self._dismiss_timer.start(auto_dismiss_ms)

        self.adjustSize()
        self._move_to_bottom_right()

    def _move_to_bottom_right(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        x = available.right() - self.width() - _SCREEN_MARGIN_PX
        y = available.bottom() - self.height() - _SCREEN_MARGIN_PX
        self.move(x, y)

    def _on_acknowledge(self) -> None:
        self._dismiss_timer.stop()
        self.acknowledged.emit()
        self.close()
