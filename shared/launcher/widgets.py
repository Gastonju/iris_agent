"""Widgets PyQt6 réutilisables pour l'écran d'accueil d'Iris.

Blocs de construction génériques (carte, badge, anneau de progression,
graphique en barres, interrupteur) utilisés par `home_window.py`.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QShowEvent,
)
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from shared.ui_theme import colors, icons
from shared.ui_theme.theme import Theme

CARD_RADIUS_PX = 14
SHADOW_BLUR_RADIUS_PX = 18
SHADOW_OFFSET_Y_PX = 3
PULSE_PERIOD_MS = 2000
PULSE_TICK_MS = 50
RESIZE_MARGIN_PX = 6
TITLE_BAR_HEIGHT_PX = 42
CHROME_BUTTON_WIDTH_PX = 44
CHROME_BUTTON_HEIGHT_PX = 30
CLOSE_BUTTON_HOVER_BG = "#E81123"
SIDEBAR_WIDTH_PX = 232
NAV_ITEM_HEIGHT_PX = 36


def style_frame(widget: QWidget, object_name: str, declarations: str) -> None:
    """Applique un style à un widget via un sélecteur d'ID, sans cascade aux enfants.

    En Qt, un style posé avec un sélecteur de type (`QFrame { ... }`) ou
    sans sélecteur s'applique à TOUS les descendants stylés — `QLabel`
    hérite de `QFrame`, et même un widget racine (fenêtre entière) propage
    un fond sans sélecteur à chacun de ses enfants. Ça fait apparaître un
    cadre ou un fond indésirable sur des widgets imbriqués qui n'ont rien
    demandé. Un sélecteur d'ID (`#nom`) ne cible que ce widget précis, quel
    que soit son type (`QWidget`, `QFrame`...).

    Args:
        widget: Le widget à styler.
        object_name: Nom d'objet utilisé comme sélecteur d'ID (peut être
            partagé par plusieurs instances du même rôle visuel).
        declarations: Déclarations CSS, sans accolades ni sélecteur.
    """
    widget.setObjectName(object_name)
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    widget.setStyleSheet(f"#{object_name} {{ {declarations} }}")


class Card(QFrame):
    """Carte à coins arrondis, avec légère ombre portée."""

    def __init__(
        self,
        *,
        bg: str = colors.BG_CARD,
        border: str = colors.BORDER_CARD,
        shadow: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        """Crée une carte vide.

        Args:
            bg: Couleur de fond (passer la couleur du thème actif — les
                valeurs par défaut sont figées sur le thème Clair).
            border: Couleur de bordure (idem).
            shadow: Si `True`, ajoute une légère ombre portée. À désactiver
                pour des cartes serrées côte à côte (ex. grille de tuiles) :
                l'ombre de deux cartes voisines se chevauche alors dans
                l'espacement et ressort comme un bord dur peu harmonieux,
                plutôt qu'une ombre douce.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        style_frame(
            self,
            "ui-card",
            f"background-color: {bg}; border: 1px solid {border};"
            f" border-radius: {CARD_RADIUS_PX}px;",
        )
        if shadow:
            effect = QGraphicsDropShadowEffect(self)
            effect.setBlurRadius(SHADOW_BLUR_RADIUS_PX)
            effect.setOffset(0, SHADOW_OFFSET_Y_PX)
            effect.setColor(QColor(15, 23, 42, 30))
            self.setGraphicsEffect(effect)


def make_label(
    text: str,
    *,
    color: str,
    size: int = 12,
    bold: bool = False,
    family: str = colors.FONT_FAMILY,
) -> QLabel:
    """Crée un `QLabel` stylé en une ligne.

    Args:
        text: Texte à afficher.
        color: Couleur du texte (hex).
        size: Taille de police en pixels.
        bold: Si `True`, utilise une police grasse (poids 600).
        family: Police à utiliser.

    Returns:
        Le label configuré.
    """
    label = QLabel(text)
    weight = QFont.Weight.DemiBold if bold else QFont.Weight.Normal
    font = QFont(family, -1, weight)
    font.setPixelSize(size)
    label.setFont(font)
    label.setStyleSheet(f"color: {color}; background: transparent;")
    return label


def make_pill(
    text: str,
    *,
    fg: str,
    bg: str,
    border: str | None = None,
    dot_color: str | None = None,
    trailing: QWidget | None = None,
    size: int = 12,
    bold: bool = True,
) -> QWidget:
    """Crée un badge en forme de pilule, avec puce de couleur optionnelle.

    Args:
        text: Texte du badge.
        fg: Couleur du texte.
        bg: Couleur de fond.
        border: Couleur de bordure optionnelle.
        dot_color: Couleur de la puce ronde affichée avant le texte, si fournie.
        trailing: Widget optionnel ajouté après le texte (ex. un interrupteur).
        size: Taille de police en pixels.
        bold: Si `True`, texte en gras.

    Returns:
        Le widget pilule assemblé.
    """
    pill = QFrame()
    border_rule = f"border: 1px solid {border};" if border else "border: none;"
    style_frame(pill, "ui-pill", f"background-color: {bg}; border-radius: 20px; {border_rule}")
    layout = QHBoxLayout(pill)
    layout.setContentsMargins(11, 5, 11, 5)
    layout.setSpacing(6)
    if dot_color is not None:
        dot = QFrame()
        dot.setFixedSize(6, 6)
        dot.setStyleSheet(f"background-color: {dot_color}; border-radius: 3px;")
        layout.addWidget(dot)
    layout.addWidget(make_label(text, color=fg, size=size, bold=bold))
    if trailing is not None:
        layout.addWidget(trailing)
    return pill


def make_icon_badge(
    icon_key: str, *, accent: str, tint: str, box_size: int = 44, icon_size: int = 24
) -> QLabel:
    """Crée un badge carré arrondi contenant une icône centrée.

    Args:
        icon_key: Clé de l'icône dans `shared.ui_theme.icons.ICONS`.
        accent: Couleur du trait de l'icône.
        tint: Couleur de fond du badge.
        box_size: Taille (largeur = hauteur) du badge en pixels.
        icon_size: Taille de l'icône rendue à l'intérieur.

    Returns:
        Le label contenant le badge.
    """
    badge = QLabel()
    badge.setFixedSize(box_size, box_size)
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    radius = box_size * 0.26
    badge.setStyleSheet(f"background-color: {tint}; border-radius: {radius:.0f}px;")
    badge.setPixmap(icons.icon_pixmap(icon_key, accent, icon_size))
    return badge


def make_button(text: str, *, bg: str, fg: str, border: str | None = None) -> QPushButton:
    """Crée un bouton stylé cohérent avec le design.

    Args:
        text: Libellé du bouton.
        bg: Couleur de fond.
        fg: Couleur du texte.
        border: Couleur de bordure optionnelle.

    Returns:
        Le bouton configuré.
    """
    button = QPushButton(text)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    border_rule = f"border: 1px solid {border};" if border else "border: none;"
    hover_bg = QColor(bg).darker(108).name()
    # border-radius répété dans chaque état (:hover/:pressed) : une règle
    # de pseudo-état qui ne répète pas une propriété déjà posée dans la
    # règle de base n'est pas garantie de la conserver partout (vu plus
    # tôt avec des coins qui redevenaient carrés) — ceinture et bretelles.
    button.setStyleSheet(
        f"QPushButton {{"
        f"background-color: {bg}; color: {fg}; {border_rule}"
        f"font-size: 12px; font-weight: 600; padding: 7px 15px; border-radius: 9px;"
        f"}}"
        f"QPushButton:hover {{ background-color: {hover_bg}; border-radius: 9px; {border_rule} }}"
        f"QPushButton:pressed {{ background-color: {hover_bg}; border-radius: 9px; {border_rule} }}"
    )
    return button


def build_page_header(
    theme: Theme, title: str, subtitle: str, *, trailing: QWidget | None = None
) -> QWidget:
    """Construit l'en-tête d'une page (titre + sous-titre, action optionnelle à droite).

    Motif réutilisé par chaque écran navigable (Accueil excepté, qui garde
    sa propre barre de salutation) : Réglages, Modules, Bilan, Consentements.

    Args:
        theme: Thème actif.
        title: Titre de la page.
        subtitle: Sous-titre descriptif.
        trailing: Widget optionnel aligné à droite (ex. onglets, bouton).

    Returns:
        L'en-tête assemblé.
    """
    wrapper = QWidget()
    row = QHBoxLayout(wrapper)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(16)

    text_block = QVBoxLayout()
    text_block.setSpacing(4)
    text_block.addWidget(make_label(title, color=theme.slate_900, size=24, bold=True))
    subtitle_label = make_label(subtitle, color=theme.slate_500, size=13)
    subtitle_label.setWordWrap(True)
    text_block.addWidget(subtitle_label)
    row.addLayout(text_block, 1)

    if trailing is not None:
        row.addWidget(trailing, 0, Qt.AlignmentFlag.AlignTop)
    return wrapper


def build_settings_row(theme: Theme, title: str, description: str, control: QWidget) -> QWidget:
    """Construit une ligne de réglage (titre + description à gauche, contrôle à droite).

    Args:
        theme: Thème actif.
        title: Titre du réglage.
        description: Description courte sous le titre.
        control: Widget de contrôle (interrupteur, bouton...) aligné à droite.

    Returns:
        La ligne assemblée (sans bordure ni fond — à placer dans une
        `build_settings_section`, qui fournit la carte et les séparateurs).
    """
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 14, 0, 14)
    layout.setSpacing(16)

    text_block = QVBoxLayout()
    text_block.setSpacing(2)
    text_block.addWidget(make_label(title, color=theme.slate_900, size=13, bold=True))
    description_label = make_label(description, color=theme.slate_500, size=12)
    description_label.setWordWrap(True)
    text_block.addWidget(description_label)
    layout.addLayout(text_block, 1)

    layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


def build_settings_section(theme: Theme, label: str | None, rows: list[QWidget]) -> QWidget:
    """Construit une section de réglages : libellé en majuscules + carte à lignes séparées.

    Args:
        theme: Thème actif.
        label: Libellé de section (ex. "Général"). `None` pour omettre le
            libellé (carte autonome, sans catégorie nommée).
        rows: Lignes à empiler (généralement issues de `build_settings_row`),
            séparées par un fin trait de division.

    Returns:
        La section assemblée.
    """
    container = QWidget()
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    if label is not None:
        layout.addWidget(make_label(label.upper(), color=theme.slate_400, size=11, bold=True))

    card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    card_layout = QVBoxLayout(card)
    card_layout.setContentsMargins(18, 2, 18, 2)
    card_layout.setSpacing(0)
    for index, row in enumerate(rows):
        if index > 0:
            divider = QFrame()
            divider.setFixedHeight(1)
            divider.setStyleSheet(f"background-color: {theme.divider};")
            card_layout.addWidget(divider)
        card_layout.addWidget(row)
    layout.addWidget(card)
    return container


class ToggleSwitch(QWidget):
    """Interrupteur à bascule (pilule + poignée), cliquable."""

    toggled = pyqtSignal(bool)

    def __init__(
        self,
        checked: bool = False,
        *,
        on_color: str = colors.TEAL,
        off_color: str = colors.SLATE_200,
        knob_color: str = colors.WHITE,
        width: int = 36,
        height: int = 21,
        parent: QWidget | None = None,
    ) -> None:
        """Crée un interrupteur.

        Args:
            checked: État initial (activé ou non).
            on_color: Couleur de la piste à l'état activé.
            off_color: Couleur de la piste à l'état désactivé.
            knob_color: Couleur de la poignée.
            width: Largeur totale en pixels.
            height: Hauteur totale en pixels.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self._checked = checked
        self._on_color = on_color
        self._off_color = off_color
        self._knob_color = knob_color
        self.setFixedSize(width, height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def isChecked(self) -> bool:  # noqa: N802 - convention Qt (cf. QAbstractButton)
        """Retourne l'état courant de l'interrupteur."""
        return self._checked

    def setChecked(self, checked: bool) -> None:  # noqa: N802 - convention Qt
        """Définit l'état de l'interrupteur et redessine.

        Args:
            checked: Nouvel état.
        """
        if checked == self._checked:
            return
        self._checked = checked
        self.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:
        """Bascule l'état au clic et émet `toggled`."""
        self._checked = not self._checked
        self.update()
        self.toggled.emit(self._checked)
        super().mousePressEvent(event)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine la piste puis la poignée."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track_color = QColor(self._on_color if self._checked else self._off_color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track_color)
        painter.drawRoundedRect(self.rect(), self.height() / 2, self.height() / 2)

        knob_diameter = self.height() - 5
        knob_x = self.width() - knob_diameter - 2.5 if self._checked else 2.5
        painter.setBrush(QColor(self._knob_color))
        painter.drawEllipse(QRectF(knob_x, 2.5, knob_diameter, knob_diameter))
        painter.end()


class PulsingDot(QWidget):
    """Puce ronde animée (opacité + échelle), signalant un état "en cours"."""

    def __init__(
        self, color: str = colors.GREEN, *, diameter: int = 7, parent: QWidget | None = None
    ) -> None:
        """Crée la puce animée.

        Args:
            color: Couleur de la puce.
            diameter: Diamètre de base en pixels.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self._color = color
        self._diameter = diameter
        self._phase = 0.0
        halo = diameter + 6
        self.setFixedSize(halo, halo)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._timer.start(PULSE_TICK_MS)

    def _advance(self) -> None:
        """Avance la phase d'animation et déclenche un redessin."""
        step = (2 * math.pi) * (PULSE_TICK_MS / PULSE_PERIOD_MS)
        self._phase = (self._phase + step) % (2 * math.pi)
        self.update()

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine le halo fixe puis la puce à l'opacité/échelle courantes."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        center = QPointF(self.rect().center())
        halo_color = QColor(self._color)
        halo_color.setAlpha(40)
        painter.setBrush(halo_color)
        painter.drawEllipse(center, self._diameter / 2 + 3, self._diameter / 2 + 3)

        factor = (math.cos(self._phase) + 1) / 2
        opacity = 0.4 + 0.6 * factor
        scale = 0.78 + 0.22 * factor
        dot_color = QColor(self._color)
        dot_color.setAlphaF(opacity)
        painter.setBrush(dot_color)
        radius = (self._diameter / 2) * scale
        painter.drawEllipse(center, radius, radius)
        painter.end()


class FocusRing(QWidget):
    """Anneau de progression circulaire (type "donut") avec pourcentage au centre."""

    def __init__(
        self,
        percent: int,
        *,
        label: str = "concentré",
        diameter: int = 150,
        track_color: str = colors.TRACK_BG,
        progress_color: str = colors.TEAL,
        value_color: str = colors.SLATE_900,
        label_color: str = colors.SLATE_400,
        parent: QWidget | None = None,
    ) -> None:
        """Crée l'anneau.

        Args:
            percent: Valeur affichée (0 à 100).
            label: Légende sous le pourcentage.
            diameter: Diamètre du widget en pixels.
            track_color: Couleur de la piste de fond.
            progress_color: Couleur de l'arc de progression.
            value_color: Couleur du pourcentage central.
            label_color: Couleur de la légende.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self._percent = max(0, min(100, percent))
        self._label = label
        self._track_color = track_color
        self._progress_color = progress_color
        self._value_color = value_color
        self._label_color = label_color
        self.setFixedSize(diameter, diameter)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine la piste, l'arc de progression puis les textes centraux."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        stroke_width = self.width() * 0.087
        margin = stroke_width / 2 + 2
        rect = QRectF(margin, margin, self.width() - 2 * margin, self.height() - 2 * margin)

        track_pen = QPen(QColor(self._track_color), stroke_width)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.drawArc(rect, 0, 360 * 16)

        progress_pen = QPen(QColor(self._progress_color), stroke_width)
        progress_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(progress_pen)
        span = -int(self._percent / 100 * 360 * 16)
        painter.drawArc(rect, 90 * 16, span)

        painter.setPen(QColor(self._value_color))
        percent_font = QFont(colors.FONT_FAMILY, -1, QFont.Weight.Bold)
        percent_font.setPixelSize(int(self.width() * 0.2))
        painter.setFont(percent_font)
        text_rect = QRectF(0, self.height() * 0.32, self.width(), self.height() * 0.28)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, f"{self._percent}%")

        painter.setPen(QColor(self._label_color))
        label_font = QFont(colors.FONT_FAMILY)
        label_font.setPixelSize(int(self.width() * 0.08))
        painter.setFont(label_font)
        label_rect = QRectF(0, self.height() * 0.58, self.width(), self.height() * 0.2)
        painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, self._label)
        painter.end()


class HourlyBars(QWidget):
    """Graphique en barres verticales (ex. concentration par heure)."""

    def __init__(
        self, values: list[tuple[float, str]], *, height: int = 96, parent: QWidget | None = None
    ) -> None:
        """Crée le graphique.

        Args:
            values: Liste de `(valeur relative 0..1, couleur hex)`, une par barre.
            height: Hauteur du widget en pixels.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self._values = values
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine chaque barre proportionnellement à sa valeur."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        bar_count = len(self._values)
        if bar_count == 0:
            painter.end()
            return

        gap = 8.0
        total_gap = gap * (bar_count - 1)
        bar_width = (self.width() - total_gap) / bar_count
        radius = min(4.0, bar_width / 2)

        for index, (value, color) in enumerate(self._values):
            bar_height = max(2.0, self.height() * max(0.0, min(1.0, value)))
            x = index * (bar_width + gap)
            y = self.height() - bar_height
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(QRectF(x, y, bar_width, bar_height), radius, radius)
        painter.end()


class TimelineBar(QWidget):
    """Barre de chronologie horizontale (segments contigus, ex. répartition d'une journée).

    Les segments sont dessinés en rectangles adjacents, puis l'ensemble est
    découpé (`setClipPath`) par un rectangle à coins arrondis : plus simple
    et plus fiable qu'arrondir chaque segment individuellement (seuls les
    deux segments aux extrémités auraient de toute façon des coins visibles).
    """

    def __init__(
        self, segments: list[tuple[float, str]], *, height: int = 32, parent: QWidget | None = None
    ) -> None:
        """Crée la barre.

        Args:
            segments: Liste de `(fraction 0..1, couleur hex)`, dans l'ordre
                d'affichage de gauche à droite. Les fractions devraient
                sommer à 1.0 pour couvrir toute la largeur.
            height: Hauteur du widget en pixels.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self._segments = segments
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine les segments adjacents, découpés par un contour arrondi."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        radius = self.height() / 2
        clip_path = QPainterPath()
        clip_path.addRoundedRect(QRectF(0, 0, self.width(), self.height()), radius, radius)
        painter.setClipPath(clip_path)

        x = 0.0
        for fraction, color in self._segments:
            segment_width = self.width() * max(0.0, fraction)
            painter.setBrush(QColor(color))
            painter.drawRect(QRectF(x, 0, segment_width + 1, self.height()))
            x += segment_width
        painter.end()


class LabeledProgress(QWidget):
    """Ligne "libellé + valeur" au-dessus d'une barre de progression fine."""

    def __init__(
        self,
        label: str,
        value_text: str,
        fraction: float,
        *,
        bar_color: str,
        label_color: str = colors.SLATE_700,
        value_color: str = colors.SLATE_500,
        track_color: str = colors.TRACK_BG,
        parent: QWidget | None = None,
    ) -> None:
        """Crée la ligne de progression.

        Args:
            label: Libellé affiché à gauche (ex. nom de l'application).
            value_text: Valeur affichée à droite (ex. durée).
            fraction: Remplissage de la barre, de 0.0 à 1.0.
            bar_color: Couleur de la portion remplie.
            label_color: Couleur du libellé.
            value_color: Couleur de la valeur.
            track_color: Couleur de fond de la piste.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        fraction = max(0.0, min(1.0, fraction))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        header = QHBoxLayout()
        header.addWidget(make_label(label, color=label_color, size=13))
        header.addStretch(1)
        header.addWidget(make_label(value_text, color=value_color, size=12))
        layout.addLayout(header)

        track = QFrame()
        track.setFixedHeight(6)
        style_frame(track, "ui-track", f"background-color: {track_color}; border-radius: 3px;")
        track_layout = QHBoxLayout(track)
        track_layout.setContentsMargins(0, 0, 0, 0)
        track_layout.setSpacing(0)

        filled = QFrame()
        filled.setStyleSheet(f"background-color: {bar_color}; border-radius: 3px;")
        remainder = QFrame()
        remainder.setStyleSheet("background: transparent;")
        track_layout.addWidget(filled, max(1, round(fraction * 1000)))
        if fraction < 1.0:
            track_layout.addWidget(remainder, max(1, round((1 - fraction) * 1000)))

        layout.addWidget(track)


class FlowGrid(QWidget):
    """Grille de tuiles dont le nombre de colonnes s'adapte à la largeur disponible.

    Remplace une `QGridLayout` à colonnes fixes : le nombre de colonnes est
    recalculé à chaque redimensionnement à partir d'une largeur minimale de
    tuile, pour que les grilles de modules restent lisibles aussi bien dans
    une petite fenêtre qu'en plein écran, sans ascenseur horizontal.
    """

    def __init__(
        self, *, min_tile_width: int = 230, gap: int = 14, parent: QWidget | None = None
    ) -> None:
        """Crée une grille vide.

        Args:
            min_tile_width: Largeur minimale d'une tuile, en pixels.
            gap: Espacement horizontal et vertical entre tuiles, en pixels.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self._min_tile_width = min_tile_width
        self._gap = gap
        self._tiles: list[QWidget] = []
        self._columns = 0
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(gap)

    def set_tiles(self, tiles: list[QWidget]) -> None:
        """Remplace les tuiles affichées et relance la mise en page.

        Args:
            tiles: Nouvelles tuiles, dans l'ordre d'affichage.
        """
        for tile in self._tiles:
            self._grid.removeWidget(tile)
        self._tiles = tiles
        self._columns = 0  # force un relayout même si la largeur n'a pas changé
        self._relayout()

    def resizeEvent(self, event: QResizeEvent | None) -> None:
        """Relance la mise en page quand la largeur disponible change."""
        super().resizeEvent(event)
        self._relayout()

    def _relayout(self) -> None:
        """Recalcule le nombre de colonnes et replace les tuiles dans la grille.

        Le nombre de colonnes dépend uniquement de la largeur disponible —
        jamais du nombre de tuiles de cette grille précise. Plusieurs
        `FlowGrid` côte à côte (une par section de plan) affichent ainsi
        toujours le même nombre de colonnes à une largeur de fenêtre
        donnée ; une section avec moins de modules laisse juste des
        cellules vides en fin de ligne plutôt que d'avoir ses propres
        colonnes, plus larges ou moins nombreuses que les autres sections.
        """
        if not self._tiles:
            return
        tile_span = self._min_tile_width + self._gap
        columns = max(1, (self.width() + self._gap) // tile_span)
        if columns == self._columns:
            return
        self._columns = columns

        while self._grid.count():
            self._grid.takeAt(0)
        for column in range(columns):
            self._grid.setColumnStretch(column, 1)

        for index, tile in enumerate(self._tiles):
            row, column = divmod(index, columns)
            self._grid.addWidget(tile, row, column)


def _resize_edges_at(pos: QPointF, width: int, height: int, margin: int) -> Qt.Edge:
    """Détermine les bords de redimensionnement concernés par une position.

    Args:
        pos: Position du curseur dans le widget.
        width: Largeur du widget.
        height: Hauteur du widget.
        margin: Épaisseur de la zone sensible, en pixels.

    Returns:
        La combinaison de `Qt.Edge` concernée (vide si `pos` est à l'intérieur).
    """
    edges = Qt.Edge(0)
    if pos.x() <= margin:
        edges |= Qt.Edge.LeftEdge
    elif pos.x() >= width - margin:
        edges |= Qt.Edge.RightEdge
    if pos.y() <= margin:
        edges |= Qt.Edge.TopEdge
    elif pos.y() >= height - margin:
        edges |= Qt.Edge.BottomEdge
    return edges


_DIAGONAL_TOP_LEFT = Qt.Edge.LeftEdge | Qt.Edge.TopEdge
_DIAGONAL_BOTTOM_RIGHT = Qt.Edge.RightEdge | Qt.Edge.BottomEdge
_DIAGONAL_TOP_RIGHT = Qt.Edge.RightEdge | Qt.Edge.TopEdge
_DIAGONAL_BOTTOM_LEFT = Qt.Edge.LeftEdge | Qt.Edge.BottomEdge


def _cursor_for_edges(edges: Qt.Edge) -> Qt.CursorShape:
    """Choisit la forme de curseur correspondant aux bords survolés."""
    if edges == _DIAGONAL_TOP_LEFT or edges == _DIAGONAL_BOTTOM_RIGHT:
        return Qt.CursorShape.SizeFDiagCursor
    if edges == _DIAGONAL_TOP_RIGHT or edges == _DIAGONAL_BOTTOM_LEFT:
        return Qt.CursorShape.SizeBDiagCursor
    if edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge):
        return Qt.CursorShape.SizeHorCursor
    if edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge):
        return Qt.CursorShape.SizeVerCursor
    return Qt.CursorShape.ArrowCursor


class FramelessWindowBody(QWidget):
    """Widget central d'une fenêtre sans bordure native (`FramelessWindowHint`).

    Réserve une fine marge tout autour (`RESIZE_MARGIN_PX`) qui sert à la
    fois de liseré visuel (couleur de bordure du thème) et de zone de
    redimensionnement : `QWindow.startSystemResize()` délègue le
    redimensionnement à l'OS, sans code Win32 spécifique ni calcul manuel
    de delta. Le vrai contenu se place dans `content_layout`.
    """

    def __init__(self, *, bg: str, border: str, parent: QWidget | None = None) -> None:
        """Crée le corps de fenêtre.

        Args:
            bg: Couleur de fond du contenu.
            border: Couleur du liseré (= zone de redimensionnement).
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self.setMouseTracking(True)
        # `style_frame` (sélecteur d'ID), jamais un fond posé sans sélecteur :
        # `self` est l'ancêtre de TOUTE l'application (central widget), un
        # fond sans sélecteur d'ID s'infiltrerait dans chaque descendant
        # stylé (même logique que le bug de cascade déjà rencontré avec
        # `QLabel`/`QFrame`, mais ici au niveau racine de toute la fenêtre).
        style_frame(self, "ui-frameless-body", f"background-color: {border};")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(
            RESIZE_MARGIN_PX, RESIZE_MARGIN_PX, RESIZE_MARGIN_PX, RESIZE_MARGIN_PX
        )
        outer.setSpacing(0)

        inner = QWidget()
        style_frame(inner, "ui-frameless-body-content", f"background-color: {bg};")
        self.content_layout = QVBoxLayout(inner)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(0)
        outer.addWidget(inner)

    def mousePressEvent(self, event: QMouseEvent | None) -> None:
        """Démarre un redimensionnement système si le clic est sur un bord."""
        window = self.window()
        if event is not None and event.button() == Qt.MouseButton.LeftButton and window is not None:
            if not window.isMaximized():
                edges = _resize_edges_at(
                    event.position(), self.width(), self.height(), RESIZE_MARGIN_PX
                )
                handle = window.windowHandle()
                if edges != Qt.Edge(0) and handle is not None:
                    handle.startSystemResize(edges)
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:
        """Met à jour le curseur selon la proximité d'un bord."""
        if event is not None and event.buttons() == Qt.MouseButton.NoButton:
            edges = _resize_edges_at(
                event.position(), self.width(), self.height(), RESIZE_MARGIN_PX
            )
            self.setCursor(_cursor_for_edges(edges))
        super().mouseMoveEvent(event)


class TitleBar(QFrame):
    """Barre de titre personnalisée (icône, nom, sous-titre, boutons système).

    Remplace le chrome natif Windows : `HomeWindow` passe en
    `FramelessWindowHint` pour afficher ce bandeau à la place. Le
    glissé-déplacer et le double-clic (agrandir/restaurer) s'appuient sur
    `QWindow.startSystemMove()` — c'est l'OS qui gère le déplacement, pas un
    calcul manuel de delta, ce qui conserve l'ancrage Windows (Aero Snap)
    gratuitement.
    """

    def __init__(
        self,
        theme: Theme,
        title: str,
        subtitle: str,
        *,
        parent: QWidget | None = None,
    ) -> None:
        """Crée la barre de titre.

        Args:
            theme: Thème actif (couleurs).
            title: Nom affiché en gras.
            subtitle: Sous-titre affiché en gris, à côté du nom.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self.setFixedHeight(TITLE_BAR_HEIGHT_PX)
        style_frame(
            self,
            "ui-titlebar",
            f"background-color: {theme.bg_card}; border-bottom: 1px solid {theme.border_card};",
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 4, 0)
        layout.setSpacing(9)

        icon_badge = QLabel()
        icon_badge.setFixedSize(22, 22)
        icon_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_badge.setStyleSheet(f"background-color: {theme.teal}; border-radius: 6px;")
        icon_badge.setPixmap(icons.icon_pixmap("focus", theme.white, 13))
        layout.addWidget(icon_badge)

        layout.addWidget(make_label(title, color=theme.slate_900, size=12, bold=True))
        layout.addWidget(make_label(subtitle, color=theme.slate_400, size=11))
        layout.addStretch(1)

        self._theme = theme
        self._maximize_button = self._make_chrome_button(
            "window_maximize", theme, self._toggle_maximize
        )
        layout.addWidget(self._make_chrome_button("window_minimize", theme, self._minimize))
        layout.addWidget(self._maximize_button)
        layout.addWidget(
            self._make_chrome_button(
                "window_close", theme, self._close, hover_bg=CLOSE_BUTTON_HOVER_BG
            )
        )

    def _make_chrome_button(
        self,
        icon_key: str,
        theme: Theme,
        handler: Callable[[], None],
        *,
        hover_bg: str | None = None,
    ) -> QPushButton:
        """Crée un bouton système (réduire/agrandir/fermer)."""
        button = QPushButton()
        button.setFixedSize(CHROME_BUTTON_WIDTH_PX, CHROME_BUTTON_HEIGHT_PX)
        button.setCursor(Qt.CursorShape.ArrowCursor)
        button.setIcon(QIcon(icons.icon_pixmap(icon_key, theme.slate_500, 11, 2.2)))
        button.setStyleSheet(
            "QPushButton { border: none; background: transparent; }"
            f"QPushButton:hover {{ background-color: {hover_bg or theme.slate_100}; }}"
        )
        button.clicked.connect(handler)
        return button

    def _minimize(self) -> None:
        """Réduit la fenêtre dans la barre des tâches."""
        window = self.window()
        if window is not None:
            window.showMinimized()

    def _toggle_maximize(self) -> None:
        """Bascule entre agrandi et restauré."""
        window = self.window()
        if window is None:
            return
        if window.isMaximized():
            window.showNormal()
        else:
            window.showMaximized()
        self.sync_maximize_icon()

    def sync_maximize_icon(self) -> None:
        """Aligne l'icône du bouton central sur l'état réel de la fenêtre.

        Carré simple quand la fenêtre peut être agrandie, carrés superposés
        ("restaurer") quand elle est déjà agrandie — sinon l'icône reste
        figée et ne reflète plus ce que fera un clic. Public : `HomeWindow`
        doit pouvoir la rappeler depuis son propre `changeEvent`, car un
        changement d'état déclenché hors de ce bouton (ex. `showMaximized()`
        appelé juste après `show()` au lancement, Aero Snap, restauration
        depuis la barre des tâches) ne passe jamais par `_toggle_maximize`.
        """
        window = self.window()
        maximized = window is not None and window.isMaximized()
        icon_key = "window_restore" if maximized else "window_maximize"
        self._maximize_button.setIcon(
            QIcon(icons.icon_pixmap(icon_key, self._theme.slate_500, 11, 2.2))
        )

    def showEvent(self, event: QShowEvent | None) -> None:
        """Resynchronise l'icône à l'affichage (ex. fenêtre ouverte en plein écran)."""
        super().showEvent(event)
        self.sync_maximize_icon()

    def _close(self) -> None:
        """Ferme la fenêtre."""
        window = self.window()
        if window is not None:
            window.close()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:
        """Démarre un déplacement système (glissé-déplacer la fenêtre)."""
        window = self.window()
        if event is not None and event.button() == Qt.MouseButton.LeftButton and window is not None:
            handle = window.windowHandle()
            if handle is not None:
                handle.startSystemMove()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent | None) -> None:
        """Agrandit ou restaure la fenêtre au double-clic."""
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            self._toggle_maximize()
            return
        super().mouseDoubleClickEvent(event)


class Sidebar(QFrame):
    """Barre latérale de navigation (direction de design "Cockpit").

    Seules les entrées dont `screen_key` n'est pas `None` correspondent à
    un écran réel : les autres (ex. "Bilan", "Modules", "Consentements"
    tant que ces écrans n'existent pas) restent de simples entrées
    visuelles, non cliquables. Cliquer une entrée active émet
    `nav_requested(screen_key)` — à l'appelant de reconstruire l'écran.

    Ne traduit rien elle-même (comme `TitleBar`) : tous les textes arrivent
    déjà traduits en paramètres, pour garder ce module agnostique de la
    langue/thème actifs.
    """

    nav_requested = pyqtSignal(str)
    deep_work_toggled = pyqtSignal(bool)

    def __init__(
        self,
        theme: Theme,
        *,
        nav_items: list[tuple[str, str, str | None]],
        active_screen: str,
        deep_work_title: str,
        deep_work_description: str,
        deep_work_active: bool,
        surveillance_label: str,
        plan_badge_label: str,
        plan_name: str,
        plan_description: str,
        upgrade_label: str,
        parent: QWidget | None = None,
    ) -> None:
        """Crée la barre latérale.

        Args:
            theme: Thème actif.
            nav_items: Entrées `(clé d'icône, libellé, clé d'écran)`,
                libellé déjà traduit. `clé d'écran` à `None` pour une
                entrée purement visuelle (pas encore d'écran réel).
            active_screen: Clé de l'écran actuellement affiché.
            deep_work_title: Titre de la carte Deep Work.
            deep_work_description: Description de la carte Deep Work.
            deep_work_active: État réel du mode Deep Work — bascule la
                carte et émet `deep_work_toggled` au clic (raccourci rapide
                vers/depuis `FocusMode.DEEP_WORK`, voir `HomeWindow`).
            surveillance_label: Texte du statut de surveillance.
            plan_badge_label: Texte du petit badge ("Plan actuel").
            plan_name: Nom du plan courant (ex. "Free").
            plan_description: Texte d'accroche pour la mise à niveau.
            upgrade_label: Libellé du bouton de mise à niveau.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self.setFixedWidth(SIDEBAR_WIDTH_PX)
        style_frame(
            self,
            "ui-sidebar",
            f"background-color: {theme.bg_card}; border-right: 1px solid {theme.border_card};",
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(2)

        for icon_key, label, screen_key in nav_items:
            item = self._build_nav_item(
                theme,
                icon_key,
                label,
                active=screen_key is not None and screen_key == active_screen,
            )
            layout.addWidget(item)
            if screen_key is not None:
                item.clicked.connect(
                    lambda checked=False, key=screen_key: self.nav_requested.emit(key)
                )

        layout.addSpacing(16)
        layout.addWidget(
            self._build_deep_work_card(
                theme, deep_work_title, deep_work_description, deep_work_active
            )
        )

        layout.addSpacing(12)
        layout.addLayout(self._build_surveillance_row(theme, surveillance_label))

        layout.addStretch(1)
        layout.addWidget(
            self._build_plan_card(
                theme, plan_badge_label, plan_name, plan_description, upgrade_label
            )
        )

    def _build_nav_item(
        self, theme: Theme, icon_key: str, label: str, *, active: bool
    ) -> QPushButton:
        """Construit une entrée de navigation cliquable."""
        fg = theme.teal if active else theme.slate_500
        bg = theme.teal_tint_active if active else "transparent"
        hover_bg = bg if active else theme.slate_100

        button = QPushButton()
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(NAV_ITEM_HEIGHT_PX)
        # border-radius répété dans chaque état (:hover/:pressed) : une
        # règle de pseudo-état qui ne répète pas une propriété déjà posée
        # dans la règle de base n'est pas garantie de la conserver partout
        # (vu plus tôt avec des coins qui redevenaient carrés) — ceinture
        # et bretelles.
        button.setStyleSheet(
            "QPushButton { border: none; text-align: left;"
            f" border-radius: 9px; background-color: {bg}; }}"
            f"QPushButton:hover {{ border-radius: 9px; background-color: {hover_bg}; }}"
            f"QPushButton:pressed {{ border-radius: 9px; background-color: {hover_bg}; }}"
        )
        # Espacement interne posé sur la mise en page, pas en QSS
        # `padding` : plus fiable pour un QPushButton dont le contenu est
        # un layout personnalisé plutôt que son texte/icône natifs.
        inner = QHBoxLayout(button)
        inner.setContentsMargins(15, 0, 11, 0)
        inner.setSpacing(11)
        icon_label = QLabel()
        icon_label.setFixedSize(17, 17)
        icon_label.setStyleSheet("background: transparent;")
        icon_label.setPixmap(icons.icon_pixmap(icon_key, fg, 17))
        inner.addWidget(icon_label)
        inner.addWidget(make_label(label, color=fg, size=13, bold=active))
        inner.addStretch(1)
        return button

    def _build_deep_work_card(
        self, theme: Theme, title: str, description: str, active: bool
    ) -> QWidget:
        """Construit la carte "Mode Deep Work" (bascule + description)."""
        card = QFrame()
        style_frame(
            card,
            "ui-sidebar-deepwork",
            f"background-color: {theme.bg_card}; border: 1px solid {theme.border_card};"
            " border-radius: 12px;",
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(13, 13, 13, 13)
        layout.setSpacing(5)

        header = QHBoxLayout()
        header.addWidget(make_label(title, color=theme.slate_900, size=13, bold=True))
        header.addStretch(1)
        toggle = ToggleSwitch(
            checked=active,
            on_color=theme.teal,
            off_color=theme.slate_200,
            knob_color=theme.white,
            width=38,
            height=22,
        )
        toggle.toggled.connect(self.deep_work_toggled)
        header.addWidget(toggle)
        layout.addLayout(header)

        description_label = make_label(description, color=theme.slate_400, size=11)
        description_label.setWordWrap(True)
        layout.addWidget(description_label)
        return card

    def _build_surveillance_row(self, theme: Theme, label: str) -> QHBoxLayout:
        """Construit la ligne "Surveillance active · 9h–20h"."""
        row = QHBoxLayout()
        row.setContentsMargins(4, 0, 4, 0)
        row.setSpacing(8)
        dot = QFrame()
        dot.setFixedSize(7, 7)
        dot.setStyleSheet(f"background-color: {theme.green}; border-radius: 3px;")
        row.addWidget(dot)
        row.addWidget(make_label(label, color=theme.slate_500, size=11))
        row.addStretch(1)
        return row

    def _build_plan_card(
        self, theme: Theme, badge_label: str, plan_name: str, description: str, upgrade_label: str
    ) -> QWidget:
        """Construit la carte "Plan actuel" (teal, avec bouton de mise à niveau)."""
        card = QFrame()
        style_frame(
            card, "ui-sidebar-plan", f"background-color: {theme.teal}; border-radius: 12px;"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 13)
        layout.setSpacing(2)

        layout.addWidget(make_label(badge_label.upper(), color=theme.teal_pale, size=10, bold=True))
        layout.addWidget(make_label(plan_name, color=theme.white, size=16, bold=True))

        description_label = make_label(description, color=theme.teal_surface_border_strong, size=11)
        description_label.setWordWrap(True)
        layout.addWidget(description_label)
        layout.addSpacing(5)

        # Pas de largeur en QSS (les % ne sont pas supportés) : un QPushButton
        # ajouté à un QVBoxLayout s'étire déjà sur toute la largeur disponible.
        upgrade_button = make_button(upgrade_label, bg=theme.white, fg=theme.teal)
        layout.addWidget(upgrade_button)
        return card
