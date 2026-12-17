"""Popup flottante d'alerte Focus Guard.

Dépend de `shared/ui_theme` (design tokens génériques), jamais de
`shared/launcher` : les couches UI (`shared/launcher`) et métier
(`modules/*`) restent mutuellement indépendantes, coordonnées uniquement par
`main.py` (composition root) — même règle que Dependency Inversion/Strategy
déjà appliquée au reste du projet.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from modules.focus_guard import constants
from modules.focus_guard.detector import DistractionAlert, build_alert_message, format_duration
from shared.ui_theme.theme import Theme, theme_manager

_WIDGET_WIDTH_PX = 360
_SCREEN_MARGIN_PX = 24

# ─── Géométrie de la capsule de distraction (px logiques, voir la maquette) ─
# `_DISTRACTION_SCALE` : la maquette (624×204...) rendait la capsule trop
# grande à l'écran (retour de Gaston, 2026-12-17) — un seul facteur, pas une
# valeur recalculée à la main pour chaque dimension (DRY, et facile à
# rajuster si besoin).
_DISTRACTION_SCALE = 0.70


def _scaled(value: float) -> int:
    """Convertit une dimension de maquette (échelle 1) en pixels réels."""
    return round(value * _DISTRACTION_SCALE)


_DISTRACTION_CARD_WIDTH_PX = _scaled(624)
_DISTRACTION_CARD_HEIGHT_PX = _scaled(204)
_DISTRACTION_CARD_RADIUS_PX = _scaled(38)
_DISTRACTION_CARD_BORDER_PX = _scaled(2)
_DISTRACTION_TOP_MARGIN_PX = _scaled(16)
_DISTRACTION_SHADOW_MARGIN_PX = _scaled(24)
_DISTRACTION_SHADOW_OFFSET_Y_PX = _scaled(6)
_DISTRACTION_SHADOW_LAYERS = 6
_DISTRACTION_SHADOW_MAX_ALPHA = 60
_DISTRACTION_IRIS_X_PX = _scaled(22)
_DISTRACTION_IRIS_Y_PX = _scaled(42)
_DISTRACTION_IRIS_SIZE_PX = _scaled(120)
_DISTRACTION_LASH_COUNT = 48
_DISTRACTION_LASH_WIDTH_PX = _scaled(3)
_DISTRACTION_LASH_HEIGHT_PX = _scaled(11)
_DISTRACTION_LASH_STEP_DEG = 360 / _DISTRACTION_LASH_COUNT
_DISTRACTION_TEXT_X_PX = _scaled(164)
_DISTRACTION_TEXT_Y_PX = _scaled(22)
_DISTRACTION_TEXT_WIDTH_PX = _scaled(440)
_DISTRACTION_CONTENT_BOTTOM_MARGIN_PX = _scaled(20)
_DISTRACTION_TITLE_FONT_PX = _scaled(24)
_DISTRACTION_PHRASE_FONT_PX = _scaled(15)
_DISTRACTION_BUTTON_HEIGHT_PX = _scaled(46)
# Rayon = moitié de la hauteur (pilule pleine) : dérivé de la hauteur déjà
# mise à l'échelle, pas de `_scaled(23)` indépendamment — sinon un
# arrondi à un pixel près peut rendre le bouton visiblement moins rond
# (retour de Gaston, 2026-12-17).
_DISTRACTION_BUTTON_RADIUS_PX = round(_DISTRACTION_BUTTON_HEIGHT_PX / 2)
_DISTRACTION_BUTTON_FONT_PX = _scaled(15)
_DISTRACTION_SNOOZE_HEIGHT_PX = _scaled(36)
_DISTRACTION_SNOOZE_RADIUS_PX = round(_DISTRACTION_SNOOZE_HEIGHT_PX / 2)
_DISTRACTION_SNOOZE_FONT_PX = _scaled(13)
_DISTRACTION_PUPIL_DIAMETERS_PX = tuple(_scaled(d) for d in (74, 82, 90))  # par niveau (0, 1, 2)
_DISTRACTION_PUPIL_VALUE_FONT_PX = _scaled(32)
_DISTRACTION_PUPIL_UNIT_FONT_PX = _scaled(13)
# Cadence du compte à rebours visible (traits allumés) — pas liée à
# `auto_dismiss_ms` lui-même, juste à quelle fréquence on le recalcule.
_DISTRACTION_TICK_INTERVAL_MS = 100
# Niveau 2 ("dernier rappel") : le fond plein `amber`/`amber_dark` n'a pas de
# nuance "éteinte"/"contour" dédiée dans `Theme` (ces champs n'ont jusqu'ici
# jamais servi de fond plein, seulement d'accent) — on atténue `theme.white`
# (déjà le bon contraste sur `amber_dark`, voir le bouton principal) plutôt
# que d'introduire une couleur fixe.
_DISTRACTION_LEVEL3_LASH_OFF_OPACITY = 0.20
_DISTRACTION_LEVEL3_OUTLINE_OPACITY = 0.55


def _rgba_css(color: QColor) -> str:
    """Formate une `QColor` (opacité comprise) pour une feuille de style Qt."""
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {color.alphaF():.3f})"


def _with_opacity(hex_color: str, opacity: float) -> QColor:
    """Applique une opacité à une couleur hexadécimale du thème courant."""
    color = QColor(hex_color)
    color.setAlphaF(opacity)
    return color


@dataclass(frozen=True)
class _DistractionLook:
    """Couleurs et tailles résolues pour le niveau d'une alerte (voir `_resolve_look`)."""

    bg: str
    border: str
    text: str
    text_secondary: str
    lash_on: QColor
    lash_off: QColor
    pupil_diameter: int
    pupil_bg: str
    pupil_text: str
    button_bg: str
    button_text: str
    secondary_outline: QColor


def _resolve_look(level: int, theme: Theme) -> _DistractionLook:
    """Résout les couleurs/tailles de la capsule pour `level` (0, 1 ou 2, voir `DistractionAlert`).

    Toutes les couleurs viennent de `Theme` — aucune valeur fixe : la
    capsule doit changer avec le thème actif, niveau 2 ("dernier rappel")
    compris (retour de Gaston, 2026-12-17).
    """
    if level >= 2:
        return _DistractionLook(
            bg=theme.amber,
            border=theme.amber_lighter,
            text=theme.white,
            text_secondary=theme.white,
            lash_on=QColor(theme.white),
            lash_off=_with_opacity(theme.white, _DISTRACTION_LEVEL3_LASH_OFF_OPACITY),
            pupil_diameter=_DISTRACTION_PUPIL_DIAMETERS_PX[2],
            pupil_bg=theme.amber_dark,
            pupil_text=theme.white,
            button_bg=theme.amber_dark,
            button_text=theme.white,
            secondary_outline=_with_opacity(theme.white, _DISTRACTION_LEVEL3_OUTLINE_OPACITY),
        )
    if level == 1:
        return _DistractionLook(
            bg=theme.bg_card,
            border=theme.amber,
            text=theme.slate_900,
            text_secondary=theme.slate_700,
            lash_on=QColor(theme.amber),
            lash_off=QColor(theme.amber_badge_bg),
            pupil_diameter=_DISTRACTION_PUPIL_DIAMETERS_PX[1],
            pupil_bg=theme.amber_badge_bg,
            pupil_text=theme.amber_dark,
            button_bg=theme.teal,
            button_text=theme.white,
            secondary_outline=QColor(theme.slate_300),
        )
    return _DistractionLook(
        bg=theme.bg_card,
        border=theme.slate_300,
        text=theme.slate_900,
        text_secondary=theme.slate_600,
        lash_on=QColor(theme.amber),
        lash_off=QColor(theme.slate_200),
        pupil_diameter=_DISTRACTION_PUPIL_DIAMETERS_PX[0],
        pupil_bg=theme.amber_badge_bg,
        pupil_text=theme.amber_dark,
        button_bg=theme.teal,
        button_text=theme.white,
        secondary_outline=QColor(theme.slate_300),
    )


class _IrisGauge(QWidget):
    """Anneau de 48 traits + pupille centrale (durée) — partie peinte de `DistractionNotification`.

    Isolée dans son propre widget pour ne redessiner que son contenu, pas
    toute la capsule, quand le compte à rebours avance (voir
    `set_remaining_fraction`).
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        """Construit l'anneau, vide tant que `set_look`/`set_duration_text` ne sont pas appelés."""
        super().__init__(parent)
        self.setFixedSize(_DISTRACTION_IRIS_SIZE_PX, _DISTRACTION_IRIS_SIZE_PX)
        self._lit_count = _DISTRACTION_LASH_COUNT
        self._lash_on = QColor(Qt.GlobalColor.black)
        self._lash_off = QColor(Qt.GlobalColor.gray)
        self._pupil_diameter = _DISTRACTION_PUPIL_DIAMETERS_PX[0]
        self._pupil_bg = QColor(Qt.GlobalColor.white)
        self._pupil_text_color = QColor(Qt.GlobalColor.black)
        self._value_text = ""
        self._unit_text = ""

    def set_look(self, look: _DistractionLook) -> None:
        """Applique les couleurs/tailles résolues pour le niveau d'alerte courant."""
        self._lash_on = look.lash_on
        self._lash_off = look.lash_off
        self._pupil_diameter = look.pupil_diameter
        self._pupil_bg = QColor(look.pupil_bg)
        self._pupil_text_color = QColor(look.pupil_text)
        self.update()

    def set_duration_text(self, remaining_s: int) -> None:
        """Affiche `remaining_s` dans la pupille, en valeur/unité (voir `format_duration`)."""
        value, _, unit = format_duration(remaining_s).partition(" ")
        self._value_text = value
        self._unit_text = unit
        self.update()

    def set_remaining_fraction(self, fraction: float) -> None:
        """Met à jour le nombre de traits allumés (arrondi supérieur de 48 × restant/total).

        Ne redessine que si le nombre change — redessiner à chaque tick pour
        rien serait un gaspillage (voir la note de passation).
        """
        lit_count = math.ceil(_DISTRACTION_LASH_COUNT * max(0.0, min(1.0, fraction)))
        if lit_count != self._lit_count:
            self._lit_count = lit_count
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Peint l'anneau de traits puis la pupille (durée) par-dessus."""
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QPointF(self.width() / 2, self.height() / 2)
        radius = self.width() / 2 - _DISTRACTION_LASH_HEIGHT_PX / 2
        painter.setPen(Qt.PenStyle.NoPen)
        for index in range(_DISTRACTION_LASH_COUNT):
            painter.save()
            painter.translate(center)
            painter.rotate(index * _DISTRACTION_LASH_STEP_DEG)
            painter.translate(0, -radius)
            painter.setBrush(self._lash_on if index < self._lit_count else self._lash_off)
            painter.drawRect(
                QRectF(
                    -_DISTRACTION_LASH_WIDTH_PX / 2,
                    -_DISTRACTION_LASH_HEIGHT_PX / 2,
                    _DISTRACTION_LASH_WIDTH_PX,
                    _DISTRACTION_LASH_HEIGHT_PX,
                )
            )
            painter.restore()

        pupil_rect = QRectF(0, 0, self._pupil_diameter, self._pupil_diameter)
        pupil_rect.moveCenter(center)
        painter.setBrush(self._pupil_bg)
        painter.drawEllipse(pupil_rect)

        painter.setPen(self._pupil_text_color)
        value_font = QFont(self.font())
        value_font.setPixelSize(_DISTRACTION_PUPIL_VALUE_FONT_PX)
        value_font.setBold(True)
        unit_font = QFont(self.font())
        unit_font.setPixelSize(_DISTRACTION_PUPIL_UNIT_FONT_PX)
        painter.setFont(value_font)
        value_rect = QRectF(
            pupil_rect.left(),
            center.y() - _DISTRACTION_PUPIL_VALUE_FONT_PX,
            pupil_rect.width(),
            _DISTRACTION_PUPIL_VALUE_FONT_PX,
        )
        painter.drawText(
            value_rect,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
            self._value_text,
        )
        painter.setFont(unit_font)
        unit_rect = QRectF(
            pupil_rect.left(), center.y(), pupil_rect.width(), _DISTRACTION_PUPIL_UNIT_FONT_PX + 4
        )
        painter.drawText(
            unit_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self._unit_text
        )


class DistractionNotification(QWidget):
    """Capsule flottante affichée lors d'une alerte de distraction.

    Peinte à la main (`QPainter`, pas de style Qt pour le fond) : fond,
    bordure, ombre et anneau de durée changent avec le niveau de l'alerte
    (`DistractionAlert.level`, voir `_resolve_look`). Deux actions sur la
    fenêtre distrayante (`window_actions`) : "Fermer la distraction" la
    ferme (onglet ou fenêtre selon l'appli), "Reprendre le travail" la
    minimise seulement — plus doux, rien n'est perdu si l'utilisateur veut y
    revenir plus tard. Dans les deux cas, la détection en cours n'est pas
    réinitialisée ici — la surveillance continue normalement, une nouvelle
    alerte peut arriver via le cooldown si l'utilisateur reste distrait
    malgré tout.

    Une 2e rangée propose de mettre l'alerte en pause (`snooze_requested`,
    voir `FocusGuard.snooze_alerts_for`) : un bouton "Ignorer" générique
    (scope = `activity_label`, l'alerte exacte affichée) et, seulement si
    `site_scope` est fourni et distinct du libellé (ex. YouTube, où le
    libellé change à chaque vidéo), un 2e bouton "Ignorer tout {site}".
    """

    acknowledged = Signal()
    close_requested = Signal()
    minimize_requested = Signal()
    snooze_requested = Signal(str)

    def __init__(
        self,
        alert: DistractionAlert,
        *,
        theme: Theme | None = None,
        auto_dismiss_ms: int = constants.POPUP_AUTO_DISMISS_MS,
        parent: QWidget | None = None,
    ) -> None:
        """Construit la capsule et la positionne en haut, centrée, de l'écran principal.

        Args:
            alert: Alerte brute à afficher (`FocusGuard.alert_triggered`).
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
        active_theme = theme or theme_manager.current
        self._look = _resolve_look(alert.level, active_theme)

        total_width = _DISTRACTION_CARD_WIDTH_PX + 2 * _DISTRACTION_SHADOW_MARGIN_PX
        total_height = (
            _DISTRACTION_CARD_HEIGHT_PX
            + 2 * _DISTRACTION_SHADOW_MARGIN_PX
            + _DISTRACTION_SHADOW_OFFSET_Y_PX
        )
        self.setFixedSize(total_width, total_height)
        # Pas de `setMask()` ici : un masque de fenêtre est binaire pixel par
        # pixel (jamais anti-crénelé), donc un masque suivant exactement le
        # rectangle arrondi rendrait ses bords visiblement en escalier —
        # constaté à l'écran (retour de Gaston, 2026-12-17). Les coins
        # arrondis restent donc dans le rectangle cliquable de la fenêtre
        # (petite zone morte aux 4 coins, l'ombre déborde peu au-delà), au
        # profit d'un rendu lisse.

        self._iris = _IrisGauge(self)
        self._iris.move(
            _DISTRACTION_SHADOW_MARGIN_PX + _DISTRACTION_IRIS_X_PX,
            _DISTRACTION_SHADOW_MARGIN_PX + _DISTRACTION_IRIS_Y_PX,
        )
        self._iris.set_look(self._look)
        self._iris.set_remaining_fraction(1.0)

        content = QWidget(self)
        content.move(
            _DISTRACTION_SHADOW_MARGIN_PX + _DISTRACTION_TEXT_X_PX,
            _DISTRACTION_SHADOW_MARGIN_PX + _DISTRACTION_TEXT_Y_PX,
        )
        content.setFixedSize(
            _DISTRACTION_TEXT_WIDTH_PX,
            _DISTRACTION_CARD_HEIGHT_PX
            - _DISTRACTION_TEXT_Y_PX
            - _DISTRACTION_CONTENT_BOTTOM_MARGIN_PX,
        )
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(6)

        resolved_x = alert.site_scope if alert.site_scope is not None else alert.app_label
        title, phrase = build_alert_message(resolved_x, None, alert.level)
        title_font = QFont(active_theme.font_family)
        title_font.setPixelSize(_DISTRACTION_TITLE_FONT_PX)
        title_font.setBold(True)
        elided_title = QFontMetrics(title_font).elidedText(
            title, Qt.TextElideMode.ElideRight, _DISTRACTION_TEXT_WIDTH_PX
        )
        title_label = QLabel(elided_title)
        title_label.setFont(title_font)
        title_label.setStyleSheet(f"color: {self._look.text};")
        content_layout.addWidget(title_label)

        phrase_label = QLabel(phrase)
        phrase_label.setWordWrap(True)
        phrase_label.setStyleSheet(
            f"color: {self._look.text_secondary}; font-size: {_DISTRACTION_PHRASE_FONT_PX}px;"
            f" font-family: '{active_theme.font_family}';"
        )
        content_layout.addWidget(phrase_label)
        content_layout.addStretch(1)

        button_row = QHBoxLayout()
        button_row.setSpacing(10)
        primary_button = QPushButton("Reprendre le travail")
        primary_button.setCursor(Qt.CursorShape.PointingHandCursor)
        primary_button.setFixedHeight(_DISTRACTION_BUTTON_HEIGHT_PX)
        primary_button.setStyleSheet(
            f"QPushButton {{ background-color: {self._look.button_bg};"
            f" color: {self._look.button_text}; border: none;"
            f" border-radius: {_DISTRACTION_BUTTON_RADIUS_PX}px;"
            f" padding: 0 18px; font-size: {_DISTRACTION_BUTTON_FONT_PX}px;"
            f" font-family: '{active_theme.font_family}'; }}"
        )
        primary_button.clicked.connect(self._on_acknowledge)
        button_row.addWidget(primary_button)

        secondary_button = QPushButton("Fermer la distraction")
        secondary_button.setCursor(Qt.CursorShape.PointingHandCursor)
        secondary_button.setFixedHeight(_DISTRACTION_BUTTON_HEIGHT_PX)
        outline_css = _rgba_css(self._look.secondary_outline)
        secondary_button.setStyleSheet(
            f"QPushButton {{ background-color: transparent; color: {self._look.text};"
            f" border: {_DISTRACTION_CARD_BORDER_PX}px solid {outline_css};"
            f" border-radius: {_DISTRACTION_BUTTON_RADIUS_PX}px; padding: 0 18px;"
            f" font-size: {_DISTRACTION_BUTTON_FONT_PX}px;"
            f" font-family: '{active_theme.font_family}'; }}"
        )
        secondary_button.clicked.connect(self._on_close)
        button_row.addWidget(secondary_button)
        button_row.addStretch(1)
        content_layout.addLayout(button_row)

        snooze_minutes = constants.ALERT_SNOOZE_MINUTES
        snooze_row = QHBoxLayout()
        snooze_row.setSpacing(8)
        snooze_row.addWidget(
            self._build_snooze_button(f"Ignorer {snooze_minutes} min", alert.app_label)
        )
        if alert.site_scope is not None and alert.site_scope != alert.app_label:
            snooze_row.addWidget(
                self._build_snooze_button(
                    f"Ignorer {alert.site_scope} {snooze_minutes} min", alert.site_scope
                )
            )
        snooze_row.addStretch(1)
        content_layout.addLayout(snooze_row)

        self._total_dismiss_ms = auto_dismiss_ms
        self._remaining_dismiss_ms = auto_dismiss_ms
        self._displayed_remaining_s = math.ceil(auto_dismiss_ms / 1000)
        self._iris.set_duration_text(self._displayed_remaining_s)
        self._countdown_timer = QTimer(self)
        self._countdown_timer.timeout.connect(self._on_tick)
        self._countdown_timer.start(_DISTRACTION_TICK_INTERVAL_MS)

        self._move_to_top_center()

    def _build_snooze_button(self, text: str, scope: str) -> QPushButton:
        """Construit un bouton "Ignorer" secondaire (contour, pas de fond plein)."""
        button = QPushButton(text)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(_DISTRACTION_SNOOZE_HEIGHT_PX)
        button.setStyleSheet(
            f"QPushButton {{ background-color: transparent; color: {self._look.text_secondary};"
            f" border: 1px solid {_rgba_css(self._look.secondary_outline)};"
            f" border-radius: {_DISTRACTION_SNOOZE_RADIUS_PX}px; padding: 0 12px;"
            f" font-size: {_DISTRACTION_SNOOZE_FONT_PX}px; }}"
        )
        button.clicked.connect(lambda: self._on_snooze(scope))
        return button

    def paintEvent(self, event: QPaintEvent) -> None:
        """Peint l'ombre portée (à la main, voir le docstring du module) puis la carte."""
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        card_rect = QRectF(
            _DISTRACTION_SHADOW_MARGIN_PX,
            _DISTRACTION_SHADOW_MARGIN_PX,
            _DISTRACTION_CARD_WIDTH_PX,
            _DISTRACTION_CARD_HEIGHT_PX,
        )
        self._paint_shadow(painter, card_rect)
        painter.setPen(QColor(self._look.border))
        painter.setBrush(QColor(self._look.bg))
        painter.drawRoundedRect(card_rect, _DISTRACTION_CARD_RADIUS_PX, _DISTRACTION_CARD_RADIUS_PX)

    def _paint_shadow(self, painter: QPainter, card_rect: QRectF) -> None:
        """Empile des rectangles arrondis semi-transparents (pas de `QGraphicsDropShadowEffect`)."""
        painter.setPen(Qt.PenStyle.NoPen)
        for layer in range(_DISTRACTION_SHADOW_LAYERS, 0, -1):
            spread = layer * (_DISTRACTION_SHADOW_MARGIN_PX / _DISTRACTION_SHADOW_LAYERS)
            alpha = int(
                _DISTRACTION_SHADOW_MAX_ALPHA * (1 - layer / (_DISTRACTION_SHADOW_LAYERS + 1))
            )
            shadow_rect = card_rect.adjusted(
                -spread,
                -spread + _DISTRACTION_SHADOW_OFFSET_Y_PX,
                spread,
                spread + _DISTRACTION_SHADOW_OFFSET_Y_PX,
            )
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawRoundedRect(
                shadow_rect, _DISTRACTION_CARD_RADIUS_PX, _DISTRACTION_CARD_RADIUS_PX
            )

    def _move_to_top_center(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        x = available.center().x() - self.width() // 2
        y = available.top() + _DISTRACTION_TOP_MARGIN_PX - _DISTRACTION_SHADOW_MARGIN_PX
        self.move(x, y)

    def _on_acknowledge(self) -> None:
        self._countdown_timer.stop()
        self.minimize_requested.emit()
        self.acknowledged.emit()
        self.close()

    def _on_snooze(self, scope: str) -> None:
        self._countdown_timer.stop()
        self.snooze_requested.emit(scope)
        self.acknowledged.emit()
        self.close()

    def _on_close(self) -> None:
        self._countdown_timer.stop()
        self.close_requested.emit()
        self.acknowledged.emit()
        self.close()

    def dismiss(self) -> None:
        """Ferme la capsule sans action de l'utilisateur (minuteur, ou remplacée par une alerte
        plus récente, voir `main.py`, pour qu'une seule capsule reste affichée à la fois).
        """
        self._countdown_timer.stop()
        self.acknowledged.emit()
        self.close()

    def _on_tick(self) -> None:
        """Fait avancer le compte à rebours d'un cran : anneau en continu, chiffre à la seconde."""
        self._remaining_dismiss_ms -= _DISTRACTION_TICK_INTERVAL_MS
        if self._remaining_dismiss_ms <= 0:
            self.dismiss()
            return
        self._iris.set_remaining_fraction(self._remaining_dismiss_ms / self._total_dismiss_ms)
        remaining_s = math.ceil(self._remaining_dismiss_ms / 1000)
        if remaining_s != self._displayed_remaining_s:
            self._displayed_remaining_s = remaining_s
            self._iris.set_duration_text(remaining_s)


class PomodoroPhaseNotification(QWidget):
    """Notification flottante affichée à chaque changement de phase Pomodoro.

    Volontairement distincte de `DistractionNotification` plutôt que
    réutilisée telle quelle : ses deux boutons ("Fermer la distraction"/
    "Reprendre le travail") n'ont pas de sens ici (il n'y a rien à fermer
    ni minimiser) — un simple message, teal (pas ambre, pas une alerte).
    """

    acknowledged = Signal()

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

    acknowledged = Signal()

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

    acknowledged = Signal()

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
