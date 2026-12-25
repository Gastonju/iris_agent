"""Ce qu'Iris pose dans le coin de la page : une petite carte, ou la pastille."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from shared.i18n.translator import tr, translator
from shared.screen_area import ScreenBox, screen_of, to_logical
from shared.side_panel.parts import link_button, outline_button, panel_button, text_label
from shared.ui_theme.floating_widget import SHADOW_MARGIN_PX, FloatingWidget
from shared.ui_theme.icons import flower_pixmap
from shared.ui_theme.theme import theme_manager

# Distance au bord de la fenêtre : laisse la barre de défilement accessible.
_INSET_PX = 24
_CARD_WIDTH_PX = 344
_CARD_PADDING_PX = 18
_CARD_RADIUS_PX = 16
_CARD_LOGO_PX = 34
_PILL_PX = 44
_PILL_LOGO_PX = 26
_ROW_SPACING_PX = 14
_BUTTONS_PER_ROW = 2
_LINK_SPACING_PX = 18
_MAX_TITLE_CHARS = 60


@dataclass(frozen=True)
class CardAction:
    """Un bouton de la carte. `label` est un texte source en français."""

    label: str
    on_click: Callable[[], None]


@dataclass(frozen=True)
class CardSection:
    """Boutons sur le même sujet, sous un titre s'il y a plusieurs rubriques."""

    actions: tuple[CardAction, ...]
    heading: str = ""


@dataclass(frozen=True)
class CardContent:
    """Textes sources en français. `topic` remplace `{topic}` dans le titre et le texte."""

    title: str
    text: str
    sections: tuple[CardSection, ...]
    links: tuple[CardAction, ...] = ()
    topic: str = ""


class CornerCard(FloatingWidget):
    """Question courte et ses boutons. Ne prend jamais le focus."""

    # Un bouton va agir, quel qu'il soit.
    used = Signal()

    def __init__(self) -> None:
        """Construit la carte, masquée."""
        super().__init__()
        self._content: CardContent | None = None
        self._body: QWidget | None = None
        inset = SHADOW_MARGIN_PX + _CARD_PADDING_PX
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(inset, inset, inset, inset)
        self.setFixedWidth(_CARD_WIDTH_PX + 2 * SHADOW_MARGIN_PX)
        self._area: ScreenBox | None = None
        theme_manager.theme_changed.connect(self._on_appearance_changed)
        translator.language_changed.connect(self._on_appearance_changed)

    def show_card(self, content: CardContent, area: ScreenBox) -> None:
        """Affiche `content` dans le coin de la fenêtre qui occupe `area`."""
        self._area = area
        if content != self._content:
            self._content = content
            self._rebuild()
        _place(self, area)
        self.show()

    def shape_color(self) -> str:
        """Fond de carte du thème courant."""
        return theme_manager.current.bg_card

    def shape_radius(self, shape: QRectF) -> float:
        """Coins arrondis fixes : ce n'est pas une pilule."""
        del shape
        return _CARD_RADIUS_PX

    def _rebuild(self) -> None:
        if self._body is not None:
            self._layout.removeWidget(self._body)
            # Pas tout de suite : la demande vient peut-être d'un de ses boutons.
            self._body.hide()
            self._body.deleteLater()
            self._body = None
        if self._content is None:
            return
        self._body = self._build_body(self._content)
        self._layout.addWidget(self._body)
        self._body.show()
        self._layout.activate()
        self.setFixedHeight(self._layout.totalHeightForWidth(self.width()))

    def _build_body(self, content: CardContent) -> QWidget:
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(_ROW_SPACING_PX)
        column.addLayout(_header(content))
        for index, section in enumerate(content.sections):
            column.addLayout(self._build_section(section, is_first=index == 0))
        if content.links:
            column.addLayout(self._build_links(content.links))
        return body

    def _build_links(self, links: tuple[CardAction, ...]) -> QVBoxLayout:
        """Tous sur une ligne s'ils y tiennent, sinon par deux : leur texte serait coupé."""
        buttons = [link_button(tr(link.label), partial(self._use, link)) for link in links]
        widths = [button.sizeHint().width() + _LINK_SPACING_PX for button in buttons]
        room = _CARD_WIDTH_PX - 2 * _CARD_PADDING_PX + _LINK_SPACING_PX
        # Une police plus large, sur un autre système, peut demander une ligne par lien.
        per_row = next(
            (
                count
                for count in (len(buttons), _BUTTONS_PER_ROW)
                if all(
                    sum(widths[first : first + count]) <= room
                    for first in range(0, len(widths), count)
                )
            ),
            1,
        )
        rows = QVBoxLayout()
        rows.setSpacing(6)
        for first in range(0, len(buttons), per_row):
            row = QHBoxLayout()
            row.setSpacing(_LINK_SPACING_PX)
            row.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            for button in buttons[first : first + per_row]:
                row.addWidget(button)
            rows.addLayout(row)
        return rows

    def _build_section(self, section: CardSection, *, is_first: bool) -> QVBoxLayout:
        rows = QVBoxLayout()
        rows.setSpacing(8)
        if section.heading:
            color = theme_manager.current.slate_500
            rows.addWidget(text_label(tr(section.heading), color, 12, bold=True))
        # Au-delà d'une ligne, c'est une liste : aucun choix ne vaut mieux que les autres.
        is_list = len(section.actions) > _BUTTONS_PER_ROW
        for first in range(0, len(section.actions), _BUTTONS_PER_ROW):
            buttons = QHBoxLayout()
            buttons.setSpacing(10)
            for index, action in enumerate(section.actions[first : first + _BUTTONS_PER_ROW]):
                use = partial(self._use, action)
                # Une seule action mise en avant sur toute la carte.
                is_main = is_first and index == 0 and not is_list
                button = (
                    panel_button(tr(action.label), use, primary=True)
                    if is_main
                    else outline_button(tr(action.label), use)
                )
                buttons.addWidget(button, 1)
            rows.addLayout(buttons)
        return rows

    def _use(self, action: CardAction) -> None:
        self.used.emit()
        action.on_click()

    def _on_appearance_changed(self, choice: object) -> None:
        del choice
        self._rebuild()
        if self._area is not None:
            _place(self, self._area)
        self.update()


class Pill(FloatingWidget):
    """Rond avec la fleur d'Iris : elle reste sur la page. Un clic ouvre ses choix."""

    clicked = Signal()

    def __init__(self) -> None:
        """Construit la pastille, masquée."""
        super().__init__()
        side = _PILL_PX + 2 * SHADOW_MARGIN_PX
        self.setFixedSize(side, side)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        logo = QLabel()
        logo.setPixmap(flower_pixmap(_PILL_LOGO_PX, with_throat=True))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(logo)
        theme_manager.theme_changed.connect(self._on_theme_changed)

    def show_in(self, area: ScreenBox, hint: str) -> None:
        """Affiche la pastille dans le coin d'une fenêtre.

        Args:
            area: Place de la fenêtre.
            hint: Ce qu'Iris peut faire ici (texte source en français).
        """
        self.setAccessibleName(tr(hint))
        self.setToolTip(tr(hint))
        _place(self, area)
        self.show()

    def shape_color(self) -> str:
        """Fond de carte du thème courant."""
        return theme_manager.current.bg_card

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Un clic gauche relâché sur la pastille ouvre ses choix."""
        inside = self.rect().contains(event.position().toPoint())
        if event.button() is Qt.MouseButton.LeftButton and inside:
            self.clicked.emit()

    def _on_theme_changed(self, theme: object) -> None:
        del theme
        self.update()


def _header(content: CardContent) -> QHBoxLayout:
    theme = theme_manager.current
    header = QHBoxLayout()
    header.setSpacing(12)
    logo = QLabel()
    logo.setPixmap(flower_pixmap(_CARD_LOGO_PX, with_throat=True))
    header.addWidget(logo, 0, Qt.AlignmentFlag.AlignTop)
    texts = QVBoxLayout()
    texts.setSpacing(3)
    topic = _shortened(content.topic)
    title, text = tr(content.title).format(topic=topic), tr(content.text).format(topic=topic)
    texts.addWidget(text_label(title, theme.slate_900, 15, bold=True))
    texts.addWidget(text_label(text, theme.slate_500, 13))
    header.addLayout(texts, 1)
    return header


def _shortened(topic: str) -> str:
    if len(topic) <= _MAX_TITLE_CHARS:
        return topic
    return f"{topic[: _MAX_TITLE_CHARS - 1].rstrip()}…"


def _place(widget: QWidget, area: ScreenBox) -> None:
    """Met `widget` dans le coin bas droit, sans sortir de l'écran."""
    screen = screen_of(area)
    window = to_logical(area, screen)
    # Une fenêtre agrandie dépasse un peu de l'écran.
    visible = window.intersected(QRectF(screen.availableGeometry()))
    margin = SHADOW_MARGIN_PX
    widget.move(
        round(visible.right()) - _INSET_PX - widget.width() + margin,
        round(visible.bottom()) - _INSET_PX - widget.height() + margin,
    )
