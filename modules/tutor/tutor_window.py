"""Grande fenêtre du Tutor : espaces en haut, matières à gauche, travail au centre."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from PySide6.QtCore import QEasingCurve, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QScreen,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from modules.tutor.lesson import StudyMode
from modules.tutor.notebook import Notion, Subject
from modules.tutor.parts import in_the_middle, scrolling, serif_label, tinted_card
from shared.i18n.translator import tr
from shared.side_panel.parts import link_button, text_label
from shared.ui_theme.icons import build_app_icon, flower_pixmap
from shared.ui_theme.theme import theme_manager

_WIDTH_PX, _HEIGHT_PX = 1200, 680
_SCREEN_MARGIN_PX = 24
_RADIUS_PX = 20
_HEADER_HEIGHT_PX = 60
_LEFT_WIDTH_PX, _RIGHT_WIDTH_PX = 228, 270
# En dessous, les points faibles laissent leur place au travail en cours.
_ROOM_FOR_ALL_PX = 1060
_COLUMN_PADDING_PX = 20
_CENTER_TOP_PX = 30
_SUBJECT_HEIGHT_PX = 40
_MODE_HEIGHT_PX = 38
_SPACE_HEIGHT_PX, _SPACE_TRACK_PX = 30, 3
_CLOSE_PX = 30
_LOGO_PX = 30
# Voile posé sur le reste de l'écran.
_VEIL = QColor(15, 23, 42, 95)
_BAR_HEIGHT_PX = 8
_BAR_MS = 700
_MAX_NOTIONS = 5
_WEAK_BELOW, _STRONG_FROM = 0.5, 0.8

_UNDERSTAND_MODES = {
    StudyMode.MAP: "Carte mentale",
    StudyMode.GUIDE: "Guide d'étude",
    StudyMode.EXPLAIN: "Explications",
    StudyMode.PODCAST: "Podcast",
}
# Ce que l'élève vient faire, et comment. Un clic sur l'espace ouvre la première façon.
_SPACES = (
    ("Mon plan", ((StudyMode.PLAN, ""),)),
    ("Comprendre", tuple(_UNDERSTAND_MODES.items())),
    ("Réviser", ((StudyMode.CARDS, "Fiches"),)),
    (
        "S'entraîner",
        (
            (StudyMode.PRACTICE, ""),
            (StudyMode.QUIZ, "Quiz"),
            (StudyMode.PROGRESSIVE, "Questions progressives"),
            (StudyMode.ORAL, "Oral blanc"),
        ),
    ),
)


@dataclass(frozen=True)
class WindowActions:
    """Ce que la fenêtre demande au module."""

    choose_subject: Callable[[int], None]
    add_course: Callable[[], None]
    remove_subject: Callable[[], None]
    choose_mode: Callable[[StudyMode], None]


@dataclass(frozen=True)
class RoomSummary:
    """Ce qu'affichent les colonnes de gauche et de droite."""

    subjects: tuple[Subject, ...] = ()
    subject_id: int | None = None
    sessions: int = 0
    notions: tuple[Notion, ...] = ()
    weak_point: str = field(default="", repr=False)


class TutorWindow(QWidget):
    """Fenêtre centrée, posée sur un voile sombre. Échap ou ✕ la ferment."""

    def __init__(self, actions: WindowActions) -> None:
        """Construit la fenêtre, masquée.

        Args:
            actions: Ce que les boutons demandent au module.
        """
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Tutor")
        self.setWindowIcon(build_app_icon())
        self._actions = actions
        self._bars: dict[str, _MasteryBar] = {}
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(*(_SCREEN_MARGIN_PX,) * 4)
        self._card: QFrame | None = None
        self._weak_points: QWidget | None = None

    def open_on(self, screen: QScreen) -> None:
        """Affiche la fenêtre sur `screen` et lui donne le clavier."""
        self.setGeometry(screen.availableGeometry())
        self.show()
        self.raise_()
        self.activateWindow()

    def show_room(
        self, summary: RoomSummary, center: QWidget, mode: StudyMode, *, is_wide: bool = False
    ) -> None:
        """Redessine toute la fenêtre.

        Args:
            summary: Matières, séances et points faibles.
            center: Contenu du milieu.
            mode: Façon de travailler choisie.
            is_wide: Le contenu prend toute la largeur, et défile lui-même.
        """
        old = self._card
        card = QFrame()
        card.setObjectName("tutorWindow")
        card.setStyleSheet(
            f"#tutorWindow {{ background: {theme_manager.current.bg_card};"
            f" border-radius: {_RADIUS_PX}px; }}"
        )
        card.setMaximumSize(_WIDTH_PX, _HEIGHT_PX)
        column = QVBoxLayout(card)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._header(summary, mode))
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self._subjects_column(summary))
        content = center if is_wide else _centered(center)
        body.addWidget(self._center_column(summary, content, mode), 1)
        self._bars = {}
        self._weak_points = None
        # Pour comprendre, il faut de la place : rien n'y est noté. Le plan dit déjà tout. Sans
        # matière, la colonne serait vide.
        has_weak_points = mode is not StudyMode.PLAN and mode not in _UNDERSTAND_MODES
        if has_weak_points and summary.subject_id is not None:
            self._weak_points = self._weak_points_column(summary)
            body.addWidget(self._weak_points)
        column.addLayout(body, 1)
        # Une fois dans la fenêtre : montrée seule, la colonne en ouvrirait une autre.
        self._make_room()
        self._card = card
        if old is not None:
            self._grid.removeWidget(old)
            # Pas tout de suite : la demande vient peut-être d'un de ses boutons.
            old.hide()
            old.deleteLater()
        self._grid.addWidget(card, 0, 0)
        card.show()

    def update_mastery(self, notions: Sequence[Notion]) -> None:
        """Fait glisser les barres vers leur nouvelle valeur, sans les changer de place."""
        for notion in notions:
            bar = self._bars.get(notion.name)
            if bar is not None:
                bar.slide_to(notion.mastery)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Garde la place du travail en cours sur un petit écran."""
        super().resizeEvent(event)
        self._make_room()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Assombrit le reste de l'écran."""
        del event
        painter = QPainter(self)
        painter.fillRect(self.rect(), _VEIL)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Un clic sur le voile ferme la fenêtre."""
        point = event.position().toPoint()
        if self._card is not None and not self._card.geometry().contains(point):
            self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Échap ferme la fenêtre."""
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    # ─── Morceaux ─────────────────────────────────────────────────────────────

    def _make_room(self) -> None:
        if self._weak_points is not None:
            room = self.width() - 2 * _SCREEN_MARGIN_PX
            self._weak_points.setVisible(room >= _ROOM_FOR_ALL_PX)

    def _header(self, summary: RoomSummary, mode: StudyMode) -> QWidget:
        theme = theme_manager.current
        header = QFrame()
        header.setObjectName("tutorHeader")
        header.setFixedHeight(_HEADER_HEIGHT_PX)
        header.setStyleSheet(
            f"#tutorHeader {{ background: transparent; border: none;"
            f" border-bottom: 1px solid {theme.slate_200}; }}"
        )
        row = QHBoxLayout(header)
        row.setContentsMargins(_COLUMN_PADDING_PX + 2, 0, _COLUMN_PADDING_PX, 0)
        row.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(flower_pixmap(_LOGO_PX, with_throat=True))
        row.addWidget(logo)
        title = serif_label("Tutor", 21, bold=True)
        title.setWordWrap(False)
        row.addWidget(title)
        row.addStretch(1)
        if summary.subject_id is not None:
            row.addWidget(self._spaces(mode))
            row.addStretch(1)
        close = QPushButton("✕")
        close.setAccessibleName(tr("Fermer"))
        close.setFixedSize(_CLOSE_PX, _CLOSE_PX)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setStyleSheet(
            f"QPushButton {{ color: {theme.slate_500}; background: transparent; border: none;"
            f" border-radius: {_CLOSE_PX // 2}px; font-size: 15px; }}"
            f"QPushButton:hover {{ background: {theme.slate_100}; }}"
        )
        close.clicked.connect(lambda: self.close())
        row.addWidget(close)
        return header

    def _spaces(self, mode: StudyMode) -> QWidget:
        """Les espaces, côte à côte dans une même barre."""
        theme = theme_manager.current
        track = QFrame()
        track.setObjectName("tutorSpaces")
        height = _SPACE_HEIGHT_PX + 2 * _SPACE_TRACK_PX
        track.setFixedHeight(height)
        track.setStyleSheet(
            f"#tutorSpaces {{ background: {theme.slate_100}; border: none;"
            f" border-radius: {height // 2}px; }}"
        )
        row = QHBoxLayout(track)
        row.setContentsMargins(*(_SPACE_TRACK_PX,) * 4)
        row.setSpacing(2)
        for name, modes in _SPACES:
            is_chosen = mode in (kind for kind, _ in modes)
            background = theme.bg_card if is_chosen else "transparent"
            color = theme.teal if is_chosen else theme.slate_600
            button = self._choice(tr(name), modes[0][0], _SPACE_HEIGHT_PX)
            button.setStyleSheet(
                f"color: {color}; background: {background}; border: none; padding: 0 18px;"
                f" border-radius: {_SPACE_HEIGHT_PX // 2}px; font-size: 13px; font-weight: 600;"
                f" font-family: {theme.font_family};"
            )
            row.addWidget(button)
        return track

    def _subjects_column(self, summary: RoomSummary) -> QWidget:
        theme = theme_manager.current
        side = QFrame()
        side.setObjectName("tutorSubjects")
        side.setFixedWidth(_LEFT_WIDTH_PX)
        side.setStyleSheet(
            f"#tutorSubjects {{ background: {theme.slate_100}; border: none;"
            f" border-bottom-left-radius: {_RADIUS_PX}px; }}"
        )
        column = QVBoxLayout(side)
        column.setContentsMargins(12, _COLUMN_PADDING_PX + 2, 12, _COLUMN_PADDING_PX)
        column.setSpacing(4)
        column.addLayout(_indented(text_label(tr("Mes matières"), theme.slate_500, 13, bold=True)))
        column.addSpacing(6)
        names = QWidget()
        list_column = QVBoxLayout(names)
        list_column.setContentsMargins(0, 0, 0, 0)
        list_column.setSpacing(2)
        for subject in summary.subjects:
            list_column.addWidget(self._subject_button(subject, subject.id == summary.subject_id))
        list_column.addWidget(self._add_course_button())
        list_column.addStretch(1)
        column.addWidget(scrolling(names), 1)
        if summary.subject_id is not None:
            remove = _indented(
                link_button(tr("Supprimer cette matière"), self._actions.remove_subject)
            )
            remove.addStretch(1)
            column.addLayout(remove)
        sessions = text_label(_sessions_text(summary.sessions), theme.slate_500, 12)
        column.addLayout(_indented(sessions))
        return side

    def _subject_button(self, subject: Subject, is_chosen: bool) -> QPushButton:
        theme = theme_manager.current
        button = QPushButton(subject.name)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(_SUBJECT_HEIGHT_PX)
        button.setToolTip(subject.name)
        background = theme.bg_card if is_chosen else "transparent"
        color, weight = (theme.slate_900, 700) if is_chosen else (theme.slate_600, 400)
        button.setStyleSheet(
            f"text-align: left; color: {color}; background: {background}; border: none;"
            f" border-radius: 10px; padding: 0 14px; font-size: 14px; font-weight: {weight};"
            f" font-family: {theme.font_family};"
        )
        button.clicked.connect(lambda: self._actions.choose_subject(subject.id))
        return button

    def _add_course_button(self) -> QPushButton:
        theme = theme_manager.current
        button = QPushButton(tr("+ Ajouter un cours"))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(_SUBJECT_HEIGHT_PX)
        button.setStyleSheet(
            f"QPushButton {{ text-align: left; color: {theme.teal}; background: transparent;"
            f" border: none; border-radius: 10px; padding: 0 14px; font-size: 13px;"
            f" font-weight: 600; font-family: {theme.font_family}; }}"
            f"QPushButton:hover {{ background: {theme.bg_card}; }}"
        )
        button.clicked.connect(lambda: self._actions.add_course())
        return button

    def _center_column(self, summary: RoomSummary, center: QWidget, mode: StudyMode) -> QWidget:
        middle = QWidget()
        column = QVBoxLayout(middle)
        column.setContentsMargins(0, 24, 0, 24)
        column.setSpacing(16)
        column.addWidget(center, 1)
        modes = [(kind, label) for kind, label in _modes_beside(mode) if label]
        # Avant le choix d'un entraînement, les mêmes boutons sont déjà au milieu.
        is_choosing = mode is StudyMode.PRACTICE
        if summary.subject_id is not None and len(modes) > 1 and not is_choosing:
            row = QHBoxLayout()
            row.setSpacing(8)
            row.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            for kind, label in modes:
                row.addWidget(self._mode_button(kind, tr(label), kind == mode))
            column.addLayout(row)
        return middle

    def _mode_button(self, kind: StudyMode, label: str, is_chosen: bool) -> QPushButton:
        theme = theme_manager.current
        button = self._choice(label, kind, _MODE_HEIGHT_PX)
        color, background, border = (
            (theme.teal, theme.teal_tint_active, theme.teal_tint_active)
            if is_chosen
            else (theme.slate_900, theme.bg_card, theme.slate_200)
        )
        button.setStyleSheet(
            f"color: {color}; background: {background}; border: 1px solid {border};"
            f" border-radius: {_MODE_HEIGHT_PX // 2}px; padding: 0 14px; font-size: 13px;"
            f" font-weight: 600; font-family: {theme.font_family};"
        )
        return button

    def _choice(self, label: str, kind: StudyMode, height_px: int) -> QPushButton:
        button = QPushButton(label)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(height_px)
        button.clicked.connect(lambda: self._actions.choose_mode(kind))
        return button

    def _weak_points_column(self, summary: RoomSummary) -> QWidget:
        theme = theme_manager.current
        side = QFrame()
        side.setObjectName("tutorWeakPoints")
        side.setFixedWidth(_RIGHT_WIDTH_PX)
        side.setStyleSheet(
            "#tutorWeakPoints { background: transparent; border: none;"
            f" border-left: 1px solid {theme.slate_200}; }}"
        )
        column = QVBoxLayout(side)
        column.setContentsMargins(
            _COLUMN_PADDING_PX + 4, _COLUMN_PADDING_PX + 2, _COLUMN_PADDING_PX + 4, 20
        )
        column.setSpacing(8)
        if summary.notions:
            column.addWidget(text_label(tr("À consolider"), theme.slate_500, 13, bold=True))
        for notion in summary.notions[:_MAX_NOTIONS]:
            column.addSpacing(4)
            column.addWidget(text_label(notion.name, theme.slate_900, 13, bold=True))
            self._bars[notion.name] = _MasteryBar(notion.mastery)
            column.addWidget(self._bars[notion.name])
            column.addSpacing(8)
        if summary.weak_point:
            column.addSpacing(10)
            card, inside = tinted_card(theme.amber_badge_bg)
            title = tr("Ton point faible du jour")
            inside.addWidget(text_label(title, theme.amber_dark, 13, bold=True))
            inside.addWidget(text_label(summary.weak_point, theme.slate_900, 13))
            column.addWidget(card)
        column.addStretch(1)
        return side


class _MasteryBar(QWidget):
    """Barre arrondie, qui glisse quand la maîtrise change."""

    def __init__(self, value: float) -> None:
        super().__init__()
        self.setFixedHeight(_BAR_HEIGHT_PX)
        theme = theme_manager.current
        self._color = theme.teal_light
        if value < _WEAK_BELOW:
            self._color = theme.amber
        elif value >= _STRONG_FROM:
            self._color = theme.teal
        self._value = value
        self._slide = QVariantAnimation(self)
        self._slide.setDuration(_BAR_MS)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide.valueChanged.connect(self._on_slide)

    def slide_to(self, value: float) -> None:
        """Anime la barre jusqu'à `value`."""
        self._slide.stop()
        self._slide.setStartValue(float(self._value))
        self._slide.setEndValue(float(value))
        self._slide.start()

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        radius = _BAR_HEIGHT_PX / 2
        track = QRectF(self.rect())
        painter.setBrush(QColor(theme_manager.current.slate_100))
        painter.drawRoundedRect(track, radius, radius)
        painter.setBrush(QColor(self._color))
        width = max(float(_BAR_HEIGHT_PX), track.width() * self._value)
        painter.drawRoundedRect(QRectF(0, 0, width, track.height()), radius, radius)
        painter.end()

    def _on_slide(self, value: float) -> None:
        self._value = value
        self.update()


def _modes_beside(mode: StudyMode) -> tuple[tuple[StudyMode, str], ...]:
    """Façons de travailler de l'espace où se trouve `mode`."""
    return next(modes for _, modes in _SPACES if mode in (kind for kind, _ in modes))


def _centered(center: QWidget) -> QWidget:
    """`center` au milieu. S'il est trop long, il défile, et les boutons restent visibles."""
    holder = QWidget()
    inside = QVBoxLayout(holder)
    inside.setContentsMargins(0, _CENTER_TOP_PX, 0, 0)
    inside.addLayout(in_the_middle(center))
    inside.addStretch(1)
    return scrolling(holder)


def _indented(widget: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setContentsMargins(10, 0, 0, 0)
    row.addWidget(widget)
    return row


def _sessions_text(count: int) -> str:
    if count == 0:
        return tr("Aucune séance cette semaine")
    if count == 1:
        return tr("1 séance cette semaine")
    return tr("{count} séances cette semaine").format(count=count)
