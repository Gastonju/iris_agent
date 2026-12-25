"""Cadre du panneau de droite : en-tête, contenu défilant, zone fixe et note de bas."""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRect,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QGuiApplication, QHideEvent, QScreen, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from shared.animation_preference import animations_enabled
from shared.i18n.translator import tr, translator
from shared.ui_theme.floating_widget import SHADOW_MARGIN_PX, FloatingWidget
from shared.ui_theme.icons import flower_pixmap
from shared.ui_theme.theme import theme_manager

CONTENT_WIDTH_PX = 320
_PADDING_PX = 18
_SCROLLBAR_PX = 6
_RADIUS_PX = 16
_SCREEN_MARGIN_PX = 16
_TOP_MARGIN_PX = 72
_LOGO_SIZE_PX = 22
_CLOSE_SIZE_PX = 26
_SPACING_PX = 12
_SLIDE_PX = 28
_SLIDE_MS = 180


class _PanelEvents(QObject):
    """Prévient quand un panneau s'ouvre ou se ferme, quel que soit le module."""

    changed = Signal()


panel_events = _PanelEvents()


def is_panel_open() -> bool:
    """Un panneau d'Iris est affiché."""
    windows = QApplication.topLevelWidgets()
    return any(isinstance(window, SidePanel) and window.isVisible() for window in windows)


class SidePanel(FloatingWidget):
    """Panneau blanc à droite de l'écran.

    Sa hauteur suit le contenu, qui défile s'il dépasse l'écran. Il ne prend le
    focus que si on clique dessus et que sa zone du bas contient un champ de texte.
    """

    closed = Signal()

    def __init__(self, title: str) -> None:
        """Construit le panneau, masqué.

        Args:
            title: Nom affiché en haut (texte source en français).
        """
        super().__init__()
        self._title = title
        self._title_label = QLabel()
        self._logo = QLabel()
        self._logo.setPixmap(flower_pixmap(_LOGO_SIZE_PX))
        self._close_button = QPushButton("✕")
        self._close_button.setFixedSize(_CLOSE_SIZE_PX, _CLOSE_SIZE_PX)
        self._close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._close_button.clicked.connect(self.dismiss)
        self._header = QWidget()
        self._header.setFixedHeight(_CLOSE_SIZE_PX)
        header = QHBoxLayout(self._header)
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(self._logo)
        header.addWidget(self._title_label, 1)
        header.addWidget(self._close_button)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Sinon Qt réserve la place d'une barre de défilement, plus haute qu'un court message.
        self._scroll.setMinimumHeight(1)
        self._footer = QLabel()
        self._footer.setWordWrap(True)
        # Peut contenir le titre d'une page : jamais interprété comme du HTML.
        self._footer.setTextFormat(Qt.TextFormat.PlainText)
        self._footer.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout = QVBoxLayout(self)
        inset = SHADOW_MARGIN_PX + _PADDING_PX
        # À droite, la barre de défilement prend place dans la marge (voir `set_content`).
        layout.setContentsMargins(inset, inset, SHADOW_MARGIN_PX, inset)
        layout.setSpacing(_SPACING_PX)
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, _PADDING_PX, 0)
        header_row.addWidget(self._header)
        layout.addLayout(header_row)
        layout.addWidget(self._scroll, 1)
        self._bottom: QWidget | None = None
        self._bottom_row = QHBoxLayout()
        self._bottom_row.setContentsMargins(0, 0, _PADDING_PX, 0)
        layout.addLayout(self._bottom_row)
        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(0, 0, _PADDING_PX, 0)
        footer_row.addWidget(self._footer)
        layout.addLayout(footer_row)
        self.setFixedWidth(inset + CONTENT_WIDTH_PX + _PADDING_PX + SHADOW_MARGIN_PX)
        # Pas l'écran lui-même : il n'existe plus si on le débranche.
        self._area: QRect | None = None
        self._slide = QPropertyAnimation(self, b"pos", self)
        self._slide.setDuration(_SLIDE_MS)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.set_footer("")
        theme_manager.theme_changed.connect(self._on_appearance_changed)
        translator.language_changed.connect(self._on_appearance_changed)

    def set_title(self, title: str) -> None:
        """Change le nom affiché en haut (texte source en français)."""
        self._title = title
        self._title_label.setText(tr(title))

    def set_content(self, content: QWidget) -> None:
        """Remplace le contenu (l'ancien est détruit) et ajuste la hauteur."""
        holder = QWidget()
        # Largeur fixe, barre de défilement affichée ou non : sinon la barre rétrécit le
        # texte, qui passe à la ligne, dépasse, et garde affichée une barre inutile.
        margin = _PADDING_PX - _SCROLLBAR_PX
        holder.setFixedWidth(CONTENT_WIDTH_PX + margin)
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, margin, 0)
        column.addWidget(content)
        column.addStretch(1)
        old = self._scroll.takeWidget()
        self._scroll.setWidget(holder)
        if old is not None:
            # Pas tout de suite : la demande vient peut-être d'un de ses boutons.
            old.hide()
            old.deleteLater()
        self._apply_theme()
        self.refit()

    def set_bottom(self, widget: QWidget | None) -> None:
        """Place un champ de texte sous le contenu, hors du défilement, ou le retire.

        Args:
            widget: Zone de hauteur fixe où l'utilisateur écrit, `None` pour aucune.
        """
        if self._bottom is not None:
            self._bottom_row.removeWidget(self._bottom)
            self._bottom.hide()
            self._bottom.deleteLater()
        self._bottom = widget
        if widget is not None:
            self._bottom_row.addWidget(widget)
        self._set_typing_allowed(widget is not None)

    def scroll_to(self, widget: QWidget) -> None:
        """Fait défiler le contenu pour amener `widget` en haut, si possible."""
        # Au prochain tour de Qt : la nouvelle taille n'est connue qu'après la mise en page.
        QTimer.singleShot(0, widget, lambda: self._scroll_now(widget))

    def _scroll_now(self, widget: QWidget) -> None:
        holder = self._scroll.widget()
        if holder is not None and holder.isAncestorOf(widget):
            top = widget.mapTo(holder, QPoint(0, 0)).y()
            self._scroll.verticalScrollBar().setValue(top)

    def _set_typing_allowed(self, allowed: bool) -> None:
        # Sur la fenêtre native : passer par le widget la masquerait puis la recréerait.
        self.winId()
        window = self.windowHandle()
        if window is not None:
            window.setFlag(Qt.WindowType.WindowDoesNotAcceptFocus, not allowed)

    def set_footer(self, text: str) -> None:
        """Change la note de bas de panneau (texte source en français, vide pour la masquer)."""
        self._footer_text = text
        self._footer.setText(tr(text) if text else "")
        self._footer.setVisible(bool(text))

    def open_on(self, screen: QScreen | None = None) -> None:
        """Affiche le panneau à droite de `screen` (l'écran principal par défaut).

        Le panneau d'un autre module se ferme : il serait caché dessous.
        """
        for other in QApplication.topLevelWidgets():
            if isinstance(other, SidePanel) and other is not self:
                other.dismiss()
        was_visible = self.isVisible()
        self._area = (screen or QGuiApplication.primaryScreen()).availableGeometry()
        self._apply_theme()
        self.refit()
        if was_visible:
            return
        target = self.pos()
        if animations_enabled():
            self.move(target + QPoint(_SLIDE_PX, 0))
            self._slide.setStartValue(self.pos())
            self._slide.setEndValue(target)
            self.show()
            self._slide.start()
        else:
            self.show()

    def refit(self) -> None:
        """Ajuste la hauteur au contenu. À appeler quand il s'agrandit ou se réduit."""
        holder = self._scroll.widget()
        area = self._area
        if area is None or holder is None:
            return
        self._slide.stop()
        _forget_sizes(holder)
        holder_layout = holder.layout()
        content_height = 0
        if holder_layout is not None:
            content_height = holder_layout.heightForWidth(holder.maximumWidth())
            if content_height < 0:
                content_height = holder.sizeHint().height()
        height = 2 * (SHADOW_MARGIN_PX + _PADDING_PX) + _CLOSE_SIZE_PX + _SPACING_PX
        height += content_height
        if self._bottom is not None:
            height += _SPACING_PX + self._bottom.height()
        if self._footer.text():
            height += _SPACING_PX + self._footer.heightForWidth(CONTENT_WIDTH_PX)
        margin = SHADOW_MARGIN_PX
        tallest = area.height() - _TOP_MARGIN_PX - _SCREEN_MARGIN_PX + 2 * margin
        self.setFixedHeight(min(height, tallest))
        self.move(
            area.right() + 1 - _SCREEN_MARGIN_PX - self.width() + margin,
            area.top() + _TOP_MARGIN_PX - margin,
        )

    def dismiss(self) -> None:
        """Ferme le panneau et prévient le module."""
        if self.isVisible():
            self.hide()
            self.closed.emit()

    def showEvent(self, event: QShowEvent) -> None:
        """Prévient les autres éléments d'Iris posés sur l'écran."""
        super().showEvent(event)
        panel_events.changed.emit()

    def hideEvent(self, event: QHideEvent) -> None:
        """Voir `showEvent`."""
        super().hideEvent(event)
        panel_events.changed.emit()

    def shape_color(self) -> str:
        """Fond de carte du thème courant."""
        return theme_manager.current.bg_card

    def shape_radius(self, shape: QRectF) -> float:
        """Coins arrondis fixes : ce n'est pas une pilule."""
        del shape
        return _RADIUS_PX

    def _on_appearance_changed(self, choice: object) -> None:
        """Nouveau thème ou nouvelle langue."""
        del choice
        self._apply_theme()
        self.set_footer(self._footer_text)
        self.update()
        # Après les contenus, qui se refont eux aussi à ce signal.
        QTimer.singleShot(0, self, self.refit)

    def _apply_theme(self) -> None:
        theme = theme_manager.current
        font = f"font-family: {theme.font_family};"
        # Jamais affiché : sert à Focus Guard et aux lecteurs d'écran.
        self.setWindowTitle(f"Iris — {tr(self._title)}")
        self._title_label.setText(tr(self._title))
        self._title_label.setStyleSheet(
            f"color: {theme.slate_900}; {font} font-size: 15px; font-weight: 700;"
        )
        self._close_button.setStyleSheet(
            f"QPushButton {{ color: {theme.slate_500}; background: transparent; border: none;"
            f" border-radius: {_CLOSE_SIZE_PX // 2}px; font-size: 13px; }}"
            f"QPushButton:hover {{ background: {theme.slate_100}; }}"
        )
        self._footer.setStyleSheet(f"color: {theme.slate_500}; {font} font-size: 11px;")
        self._scroll.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }"
            f"QScrollBar:vertical {{ background: transparent; width: {_SCROLLBAR_PX}px;"
            " margin: 0; }"
            f"QScrollBar::handle:vertical {{ background: {theme.scrollbar_thumb};"
            " border-radius: 3px; min-height: 24px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )


def _forget_sizes(widget: QWidget) -> None:
    """Fait remesurer un contenu à Qt, de l'intérieur vers l'extérieur.

    Sinon un texte qu'on vient de cacher compte encore, et laisse un vide.
    """
    for child in widget.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
        _forget_sizes(child)
    layout = widget.layout()
    if layout is not None:
        layout.activate()
    widget.updateGeometry()
