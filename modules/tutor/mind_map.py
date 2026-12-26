"""Carte mentale d'un cours : le cours, ses thèmes, leurs idées, et le détail de celle choisie."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from modules.tutor.idea_view import add_idea
from modules.tutor.outline import Idea, Theme, same_name
from modules.tutor.parts import scrolling, serif_label
from modules.tutor.wrapped_button import WrappedButton
from shared.i18n.translator import tr
from shared.side_panel.parts import link_button, outline_button, text_label
from shared.ui_theme.theme import theme_manager

_COURSE_WIDTH_PX, _THEME_WIDTH_PX, _IDEA_WIDTH_PX = 140, 190, 232
_COLUMN_GAP_PX = 34
_ROW_GAP_PX, _THEME_GAP_PX = 8, 18
_MARGIN_PX = 6
_LINK_WIDTH_PX = 1.6
_DETAIL_WIDTH_PX = 292
_DETAIL_PADDING_PX = 20
# Un petit cours s'ouvre en entier. Un grand montre d'abord ses thèmes.
_MAX_IDEAS_OPEN_AT_FIRST = 12


@dataclass
class MapChoices:
    """Ce que l'élève a ouvert et choisi : il le retrouve en revenant sur la carte."""

    # Noms des thèmes ouverts, `None` tant qu'il n'a rien ouvert ni fermé.
    opened: set[str] | None = None
    chosen: Theme | Idea | None = None


class MindMap(QWidget):
    """Un clic sur un thème montre ses idées, un clic sur une idée l'explique à droite."""

    def __init__(
        self,
        title: str,
        choices: MapChoices,
        on_explain: Callable[[Idea], None],
        *,
        is_numbered: bool,
    ) -> None:
        """Construit une carte vide.

        Args:
            title: Titre du cours.
            choices: Ce que l'élève a déjà ouvert. Tenu à jour par la carte.
            on_explain: Reçoit l'idée que l'élève veut mieux comprendre.
            is_numbered: Les pages du cours ont un vrai numéro.
        """
        super().__init__()
        self._title, self._choices, self._on_explain = title, choices, on_explain
        self._is_numbered = is_numbered
        self._themes: tuple[Theme, ...] = ()
        self._panel: QWidget | None = None
        self._tree = _Tree(self._on_theme, self._on_idea)
        holder = QWidget()
        inside = QHBoxLayout(holder)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.addWidget(self._tree, 0, Qt.AlignmentFlag.AlignCenter)
        area = scrolling(holder)
        # Sur un petit écran, la carte est plus large que sa place.
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._toggle_all = link_button("", self._on_toggle_all)
        left = QVBoxLayout()
        left.setSpacing(6)
        left.addWidget(area, 1)
        left.addWidget(self._toggle_all, 0, Qt.AlignmentFlag.AlignHCenter)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(0)
        self._row.addLayout(left, 1)

    def show_themes(self, themes: Sequence[Theme]) -> None:
        """Dessine les thèmes. Ce que l'élève a ouvert le reste."""
        self._themes = tuple(themes)
        self._redraw()

    # ─── Choix de l'élève ─────────────────────────────────────────────────────

    def _on_theme(self, theme: Theme) -> None:
        self._choices.opened = self._opened() ^ {same_name(theme.title)}
        self._choices.chosen = theme
        self._redraw()

    def _on_idea(self, idea: Idea) -> None:
        self._choices.chosen = idea
        self._redraw()

    def _on_toggle_all(self) -> None:
        everything = {same_name(theme.title) for theme in self._themes}
        self._choices.opened = set() if self._opened() == everything else everything
        self._redraw()

    def _opened(self) -> set[str]:
        names = {same_name(theme.title) for theme in self._themes}
        if self._choices.opened is not None:
            return self._choices.opened & names
        count = sum(len(theme.ideas) for theme in self._themes)
        return names if count <= _MAX_IDEAS_OPEN_AT_FIRST else set()

    # ─── Dessin ───────────────────────────────────────────────────────────────

    def _redraw(self) -> None:
        opened = self._opened()
        self._tree.draw(self._title, self._themes, opened, self._choices.chosen)
        is_all_open = len(opened) == len(self._themes)
        self._toggle_all.setText(tr("Tout fermer") if is_all_open else tr("Tout ouvrir"))
        if self._panel is not None:
            self._panel.hide()
            self._panel.deleteLater()
        self._panel = self._detail_panel()
        self._row.addWidget(self._panel)
        # Tout de suite : sinon Qt attend un instant, et la place reste vide.
        self._panel.show()

    def _detail_panel(self) -> QWidget:
        theme = theme_manager.current
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(*(_DETAIL_PADDING_PX,) * 4)
        column.setSpacing(10)
        chosen = self._choices.chosen
        if isinstance(chosen, Idea):
            idea = chosen
            add_idea(column, idea, title_px=18, is_numbered=self._is_numbered)
            column.addSpacing(4)
            column.addWidget(outline_button(tr("Explique-moi"), lambda: self._on_explain(idea)))
        elif isinstance(chosen, Theme):
            column.addWidget(serif_label(chosen.title, 18))
            if chosen.goal:
                column.addWidget(text_label(tr("Tu dois savoir"), theme.teal, 12, bold=True))
                column.addWidget(text_label(chosen.goal, theme.slate_700, 13))
        else:
            column.addWidget(serif_label(tr("Ton cours en un coup d'œil"), 18))
            text = tr(
                "Clique sur un thème pour voir ses idées, puis sur une idée pour la comprendre et "
                "savoir où elle est dans ton cours."
            )
            column.addWidget(text_label(text, theme.slate_500, 13))
        column.addStretch(1)
        panel = QFrame()
        panel.setObjectName("tutorDetail")
        panel.setFixedWidth(_DETAIL_WIDTH_PX)
        panel.setStyleSheet(
            "#tutorDetail { background: transparent; border: none;"
            f" border-left: 1px solid {theme.slate_200}; }}"
        )
        inside = QVBoxLayout(panel)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.addWidget(scrolling(content))
        return panel


class _Tree(QWidget):
    """Les cases et les traits qui les relient."""

    def __init__(self, on_theme: Callable[[Theme], None], on_idea: Callable[[Idea], None]) -> None:
        super().__init__()
        self._on_theme, self._on_idea = on_theme, on_idea
        self._nodes: list[WrappedButton] = []
        self._links: list[tuple[WrappedButton, WrappedButton]] = []

    def draw(
        self, title: str, themes: Sequence[Theme], opened: set[str], chosen: Theme | Idea | None
    ) -> None:
        """Remplace toutes les cases."""
        has_focus = any(node.hasFocus() for node in self._nodes)
        for node in self._nodes:
            # Pas tout de suite : la demande vient peut-être d'une de ces cases.
            node.hide()
            node.deleteLater()
        self._nodes, self._links = [], []
        colors = theme_manager.current
        theme_x = _MARGIN_PX + _COURSE_WIDTH_PX + _COLUMN_GAP_PX
        idea_x = theme_x + _THEME_WIDTH_PX + _COLUMN_GAP_PX
        root = self._add(
            WrappedButton(self, title, _COURSE_WIDTH_PX, colors.teal, colors.bg_card, is_bold=True)
        )
        # Rien à ouvrir : tout le cours est déjà là.
        root.setEnabled(False)
        y, centers = _MARGIN_PX, []
        for theme in themes:
            is_open = same_name(theme.title) in opened
            tint, mark = colors.teal_tint_active, "−" if is_open else str(len(theme.ideas))
            branch = self._add(
                WrappedButton(
                    self,
                    theme.title,
                    _THEME_WIDTH_PX,
                    tint,
                    colors.slate_900,
                    mark=mark,
                    is_bold=True,
                )
            )
            branch.is_chosen = _is_same(theme, chosen)
            branch.clicked.connect(lambda _checked=False, theme=theme: self._on_theme(theme))
            self._links.append((root, branch))
            top = bottom = y
            for idea in theme.ideas if is_open else ():
                leaf = self._add(
                    WrappedButton(
                        self, idea.title, _IDEA_WIDTH_PX, colors.bg_card, colors.slate_900
                    )
                )
                leaf.border = colors.slate_200
                leaf.is_chosen = _is_same(idea, chosen)
                leaf.clicked.connect(lambda _checked=False, idea=idea: self._on_idea(idea))
                leaf.move(idea_x, bottom)
                self._links.append((branch, leaf))
                bottom += leaf.height() + _ROW_GAP_PX
            bottom = max(bottom - _ROW_GAP_PX, top + branch.height())
            branch.move(theme_x, (top + bottom - branch.height()) // 2)
            centers.append((top + bottom) // 2)
            y = bottom + _THEME_GAP_PX
        middle = (centers[0] + centers[-1]) // 2 if centers else 0
        root.move(_MARGIN_PX, max(_MARGIN_PX, middle - root.height() // 2))
        height = max(y - _THEME_GAP_PX, root.y() + root.height()) + _MARGIN_PX
        self.setFixedSize(idea_x + _IDEA_WIDTH_PX + _MARGIN_PX, height)
        for node in self._nodes:
            node.show()
            if has_focus and node.is_chosen:
                node.setFocus()
        self.update()

    def _add(self, node: WrappedButton) -> WrappedButton:
        self._nodes.append(node)
        return node

    def paintEvent(self, event: QPaintEvent) -> None:
        """Traits courbes, d'une case à ses branches."""
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(theme_manager.current.slate_300), _LINK_WIDTH_PX))
        for parent, child in self._links:
            start = QPointF(parent.x() + parent.width(), parent.y() + parent.height() / 2)
            end = QPointF(child.x(), child.y() + child.height() / 2)
            middle = (start.x() + end.x()) / 2
            path = QPainterPath(start)
            path.cubicTo(QPointF(middle, start.y()), QPointF(middle, end.y()), end)
            painter.drawPath(path)
        painter.end()


def _is_same(item: Theme | Idea, chosen: Theme | Idea | None) -> bool:
    """Reconnaît le choix de l'élève par son nom : un thème s'agrandit pendant la lecture."""
    return type(item) is type(chosen) and same_name(item.title) == same_name(chosen.title)
