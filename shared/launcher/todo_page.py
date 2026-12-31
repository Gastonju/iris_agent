"""Page « À faire » de la fenêtre d'Iris, et son rappel sur l'Accueil."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from enum import StrEnum
from functools import partial
from typing import Protocol

from PySide6.QtCore import QDate, QLocale, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QTextCharFormat
from PySide6.QtWidgets import (
    QButtonGroup,
    QCalendarWidget,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from shared.i18n import tr, translator
from shared.launcher.confirm_dialog import confirm
from shared.launcher.widgets import (
    Card,
    build_page_header,
    build_settings_section,
    make_button,
    make_label,
    make_pill,
    make_text_field,
    scroll_to,
    style_frame,
)
from shared.task_kind import TaskKind
from shared.ui_theme import icons
from shared.ui_theme.theme import Theme

logger = logging.getLogger(__name__)

_MAX_TITLE_CHARS = 200
_CHECK_PX = 22
# Au-delà, une tâche terminée n'intéresse plus personne.
_MAX_OVER_SHOWN = 10
# Rappel sur l'Accueil : un examen se prépare plus tôt qu'un devoir.
_SOON_DAYS = 7
_SOON_EXAM_DAYS = 14
_MAX_SOON = 4

# Textes sources en français, à traduire avec `tr()`.
_KIND_LABELS = {
    TaskKind.TASK: "Tâche",
    TaskKind.HOMEWORK: "Devoir",
    TaskKind.EXAM: "Examen",
}
_NOT_SAVED = "Iris n'a pas pu enregistrer ta liste. Vérifie qu'il reste de la place sur ton disque."


class _When(StrEnum):
    """Date choisie dans le formulaire. Les valeurs sont les textes sources des boutons."""

    NEVER = "Sans date"
    TODAY = "Aujourd'hui"
    TOMORROW = "Demain"
    OTHER = "Autre date"


class TodoItem(Protocol):
    """Ce que la fenêtre d'Iris montre d'une tâche."""

    @property
    def id(self) -> int:
        """Numéro de la tâche."""
        ...

    @property
    def title(self) -> str:
        """Ce qu'il faut faire."""
        ...

    @property
    def kind(self) -> TaskKind:
        """Tâche, devoir ou examen."""
        ...

    @property
    def due(self) -> date | None:
        """Dernier jour pour la faire, ou jour de l'examen."""
        ...

    @property
    def is_done(self) -> bool:
        """Cochée par l'utilisateur."""
        ...


class TodoControls(Protocol):
    """Ce que la fenêtre d'Iris peut lire et changer. Tout peut lever `sqlite3.Error`."""

    def all(self) -> Sequence[TodoItem]:
        """Toutes les tâches, la plus urgente d'abord."""
        ...

    def add(self, title: str, kind: TaskKind, due: date | None) -> None:
        """Ajoute une tâche."""
        ...

    def change(self, task_id: int, title: str, kind: TaskKind, due: date | None) -> None:
        """Remplace le contenu d'une tâche."""
        ...

    def set_done(self, task_id: int, is_done: bool) -> None:
        """Coche ou décoche une tâche."""
        ...

    def remove(self, task_id: int) -> None:
        """Supprime une tâche pour de bon."""
        ...


def is_over(item: TodoItem, today: date) -> bool:
    """Tâche cochée, ou examen passé : il n'y a plus rien à y faire."""
    is_past = item.due is not None and item.due < today
    return item.is_done or (item.kind is TaskKind.EXAM and is_past)


def due_text(due: date, today: date) -> str:
    """Date et délai, comme « lundi 18 janvier · dans 24 jours »."""
    days = (due - today).days
    near = {-1: "hier", 0: "aujourd'hui", 1: "demain"}
    delay = near.get(days, "dans {n} jours" if days > 0 else "il y a {n} jours")
    pattern = "dddd d MMMM" if due.year == today.year else "dddd d MMMM yyyy"
    day = QLocale(translator.language).toString(QDate(due.year, due.month, due.day), pattern)
    return f"{day} · {tr(delay).format(n=abs(days))}"


def sections_of(items: Sequence[TodoItem], today: date) -> list[tuple[str, list[TodoItem]]]:
    """Range les tâches par urgence.

    Returns:
        Titre (texte source en français) et tâches de chaque groupe non vide.
    """
    week = today + timedelta(days=_SOON_DAYS)
    groups: dict[str, list[TodoItem]] = {
        "En retard": [],
        "Aujourd'hui": [],
        "Les 7 prochains jours": [],
        "Plus tard": [],
        "Sans date": [],
    }
    for item in items:
        if is_over(item, today):
            continue
        if item.due is None:
            name = "Sans date"
        elif item.due <= today:
            name = "Aujourd'hui" if item.due == today else "En retard"
        else:
            name = "Les 7 prochains jours" if item.due <= week else "Plus tard"
        groups[name].append(item)
    over = sorted((i for i in items if is_over(i, today)), key=lambda i: i.id, reverse=True)
    groups["Terminé"] = over[:_MAX_OVER_SHOWN]
    return [(name, group) for name, group in groups.items() if group]


def build_soon_card(
    theme: Theme, todo: TodoControls, on_open: Callable[[], None], today: date
) -> QWidget | None:
    """Rappelle sur l'Accueil ce qui presse, `None` si rien ne presse.

    Args:
        theme: Thème actif.
        todo: Les tâches.
        on_open: Appelé au clic sur « Tout voir ».
        today: Date du jour.
    """
    soon = [item for item in read_tasks(todo) or () if _is_soon(item, today)]
    if not soon:
        return None
    card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(8)
    top = QHBoxLayout()
    top.addWidget(make_label(tr("À faire bientôt"), color=theme.slate_900, size=14, bold=True), 1)
    see_all = make_button(
        tr("Tout voir"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
    )
    see_all.clicked.connect(lambda: on_open())
    top.addWidget(see_all)
    layout.addLayout(top)
    for item in soon[:_MAX_SOON]:
        layout.addLayout(_summary_row(theme, item, today))
    if len(soon) > _MAX_SOON:
        more = tr("et {n} de plus").format(n=len(soon) - _MAX_SOON)
        layout.addWidget(make_label(more, color=theme.slate_500, size=12))
    return card


class TodoPage(QWidget):
    """Un formulaire, et la liste rangée par urgence. Se met à jour sans reconstruire la fenêtre."""

    def __init__(
        self,
        theme: Theme,
        todo: TodoControls,
        today: Callable[[], date] = date.today,
        *,
        start: date | TodoItem | None = None,
    ) -> None:
        """Construit la page.

        Args:
            theme: Thème actif.
            todo: Les tâches.
            today: Date du jour.
            start: Ce que le calendrier demande au formulaire : une tâche à modifier, ou le jour
                d'une nouvelle.
        """
        super().__init__()
        self._theme, self._todo, self._today = theme, todo, today
        # Numéro de la tâche en cours de modification.
        self._changed_id: int | None = None
        style_frame(self, "ui-todo-page", f"background-color: {theme.bg_app};")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 32)
        layout.setSpacing(18)
        subtitle = tr("Tes tâches, tes devoirs et tes examens.")
        layout.addWidget(build_page_header(theme, tr("À faire"), subtitle))
        self._form = self._build_form()
        if isinstance(start, date):
            self._fill_form(None, "", TaskKind.TASK, start)
        elif start is not None:
            self._fill_form(start.id, start.title, start.kind, start.due)
        layout.addWidget(self._form)
        self._problem = make_label(tr(_NOT_SAVED), color=theme.red, size=12)
        self._problem.setWordWrap(True)
        self._problem.hide()
        layout.addWidget(self._problem)
        self._list = QVBoxLayout()
        layout.addLayout(self._list)
        layout.addStretch(1)
        self._groups = QWidget()
        self._list.addWidget(self._groups)
        self._show_tasks()

    # ─── Formulaire ───────────────────────────────────────────────────────────

    def _build_form(self) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        self._title = make_text_field(theme, _MAX_TITLE_CHARS)
        self._title.setPlaceholderText(tr("Ex. : rendre le devoir de macro"))
        self._title.returnPressed.connect(self._save)
        layout.addWidget(self._title)

        self._kind = _Choice(theme, [tr(label) for label in _KIND_LABELS.values()])
        layout.addWidget(self._kind)

        self._when = _Choice(theme, [tr(when.value) for when in _When])
        self._date = DateButton(theme)
        self._when.changed.connect(self._show_date_field)
        dates = QHBoxLayout()
        dates.setSpacing(8)
        dates.addWidget(self._when)
        dates.addWidget(self._date)
        dates.addStretch(1)
        self._cancel = make_button(
            tr("Annuler"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        self._cancel.clicked.connect(self._clear_form)
        dates.addWidget(self._cancel)
        self._submit = make_button("", bg=theme.teal, fg=theme.white)
        self._submit.clicked.connect(self._save)
        dates.addWidget(self._submit)
        layout.addLayout(dates)
        self._clear_form()
        return card

    def _show_date_field(self) -> None:
        self._date.setVisible(list(_When)[self._when.index] is _When.OTHER)

    def _clear_form(self) -> None:
        # La sorte reste : on note souvent plusieurs devoirs d'affilée.
        self._fill_form(None, "", list(_KIND_LABELS)[self._kind.index], None)

    def _fill_form(self, task_id: int | None, title: str, kind: TaskKind, due: date | None) -> None:
        self._changed_id = task_id
        self._title.setText(title)
        self._kind.index = list(_KIND_LABELS).index(kind)
        self._when.index = list(_When).index(_When.NEVER if due is None else _When.OTHER)
        self._date.date = due or self._today() + timedelta(days=_SOON_DAYS)
        self._show_date_field()
        self._submit.setText(tr("Ajouter") if task_id is None else tr("Enregistrer"))
        self._cancel.setVisible(task_id is not None)

    def _chosen_date(self) -> date | None:
        when, today = list(_When)[self._when.index], self._today()
        if when is _When.OTHER:
            return self._date.date
        days = {_When.TODAY: 0, _When.TOMORROW: 1}.get(when)
        return None if days is None else today + timedelta(days=days)

    def _save(self) -> None:
        title = " ".join(self._title.text().split())
        if not title:
            self._title.setFocus()
            return
        kind, due = list(_KIND_LABELS)[self._kind.index], self._chosen_date()
        task_id = self._changed_id
        if task_id is None:
            is_saved = self._apply(lambda: self._todo.add(title, kind, due))
        else:
            is_saved = self._apply(lambda: self._todo.change(task_id, title, kind, due))
        if is_saved:
            self._clear_form()
        self._title.setFocus()

    # ─── Liste ────────────────────────────────────────────────────────────────

    def _apply(self, change: Callable[[], None]) -> bool:
        """Enregistre un changement et remontre la liste. Faux si le disque a refusé."""
        try:
            change()
            is_saved = True
        except sqlite3.Error as error:
            logger.warning("Liste des tâches non enregistrée : %s.", type(error).__name__)
            is_saved = False
        self._problem.setVisible(not is_saved)
        self._show_tasks()
        return is_saved

    def follow_day(self) -> None:
        """Range à nouveau la liste si minuit est passé. Le formulaire en cours ne bouge pas."""
        if self._today() != self._shown_day:
            self._show_tasks()

    def _show_tasks(self) -> None:
        items = read_tasks(self._todo)
        groups = QWidget()
        layout = QVBoxLayout(groups)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)
        today = self._shown_day = self._today()
        for name, tasks in sections_of(items or (), today):
            rows = [
                build_task_row(
                    self._theme,
                    item,
                    today,
                    on_done=partial(self._set_done, item.id),
                    on_change=partial(self._change, item),
                    on_remove=partial(self._remove, item),
                )
                for item in tasks
            ]
            layout.addWidget(build_settings_section(self._theme, tr(name), rows))
        if not items:
            layout.addWidget(self._empty_text(is_unreadable=items is None))
        self._list.replaceWidget(self._groups, groups)
        self._groups.hide()
        # Plus tard : le clic qui a demandé ce changement vient d'un de ses boutons.
        self._groups.deleteLater()
        self._groups = groups

    def _empty_text(self, *, is_unreadable: bool) -> QLabel:
        text = "Iris n'arrive pas à lire ta liste. Redémarre Iris pour réessayer."
        if not is_unreadable:
            text = "Rien pour l'instant. Note ton prochain devoir ou ton prochain examen."
        label = make_label(tr(text), color=self._theme.slate_500, size=13)
        label.setWordWrap(True)
        return label

    def _set_done(self, task_id: int, is_done: bool) -> None:
        self._apply(lambda: self._todo.set_done(task_id, is_done))

    def _change(self, item: TodoItem) -> None:
        self._fill_form(item.id, item.title, item.kind, item.due)
        # Le formulaire est en haut de la page, peut-être hors de l'écran.
        scroll_to(self._form)
        self._title.setFocus()

    def _remove(self, item: TodoItem) -> None:
        if not confirms_removal(self, item):
            return
        if self._apply(lambda: self._todo.remove(item.id)) and self._changed_id == item.id:
            self._clear_form()


class _Choice(QWidget):
    """Boutons côte à côte, dont un seul est choisi."""

    changed = Signal()

    def __init__(self, theme: Theme, labels: Sequence[str]) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self._buttons = QButtonGroup(self)
        for index, label in enumerate(labels):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(
                f"QPushButton {{ background-color: {theme.bg_card}; color: {theme.slate_600};"
                f" border: 1px solid {theme.slate_200}; border-radius: 11px; padding: 5px 13px;"
                " font-size: 12px; font-weight: 600; }"
                f"QPushButton:hover {{ background-color: {theme.slate_100}; }}"
                f"QPushButton:checked {{ background-color: {theme.teal_tint_active};"
                f" color: {theme.teal}; border: 1px solid {theme.teal}; }}"
            )
            self._buttons.addButton(button, index)
            layout.addWidget(button)
        layout.addStretch(1)
        self.index = 0
        self._buttons.idClicked.connect(lambda _: self.changed.emit())

    @property
    def index(self) -> int:
        """Place du bouton choisi."""
        return self._buttons.checkedId()

    @index.setter
    def index(self, index: int) -> None:
        self._buttons.button(index).setChecked(True)


class DateButton(QPushButton):
    """Montre une date, et un calendrier pour en changer."""

    def __init__(self, theme: Theme) -> None:
        """Crée le bouton, sur aujourd'hui."""
        super().__init__()
        self._locale = QLocale(translator.language)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIcon(QIcon(icons.icon_pixmap("meeting", theme.slate_500, 16)))
        self.setStyleSheet(
            f"QPushButton {{ background-color: {theme.slate_50}; color: {theme.slate_900};"
            f" border: 1px solid {theme.slate_200}; border-radius: 9px; padding: 5px 13px;"
            " font-size: 12px; font-weight: 600; }"
            f"QPushButton:hover {{ border-color: {theme.teal}; }}"
        )
        self.calendar = _calendar(theme, self._locale)
        # Au clavier, chaque flèche change déjà la date : le bouton la montre aussitôt.
        self.calendar.selectionChanged.connect(lambda: self._show(self.calendar.selectedDate()))
        # Un clic, ou Entrée.
        for picked in (self.calendar.clicked, self.calendar.activated):
            picked.connect(self._pick)
        self._popup = QMenu(self)
        content = QWidgetAction(self._popup)
        content.setDefaultWidget(self.calendar)
        self._popup.addAction(content)
        self.clicked.connect(self._open)

    @property
    def date(self) -> date:
        """Date montrée."""
        chosen = self.calendar.selectedDate()
        return date(chosen.year(), chosen.month(), chosen.day())

    @date.setter
    def date(self, shown: date) -> None:
        self._show(QDate(shown.year, shown.month, shown.day))

    def _open(self) -> None:
        self._popup.popup(self.mapToGlobal(self.rect().bottomLeft()))
        # Sans cela, la première flèche entre dans le calendrier sans changer de jour.
        self.calendar.setFocus()

    def _pick(self, day: QDate) -> None:
        self._show(day)
        self._popup.close()

    def _show(self, day: QDate) -> None:
        self.calendar.setSelectedDate(day)
        self.setText(self._locale.toString(day, "ddd d MMM yyyy"))


def _calendar(theme: Theme, locale: QLocale) -> QCalendarWidget:
    calendar = QCalendarWidget()
    calendar.setLocale(locale)
    calendar.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
    calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
    letters = QCalendarWidget.HorizontalHeaderFormat.SingleLetterDayNames
    calendar.setHorizontalHeaderFormat(letters)
    # Les flèches de Windows sont blanches quand il est en mode sombre, même sur fond blanc.
    for name, arrow in (("qt_calendar_prevmonth", "‹"), ("qt_calendar_nextmonth", "›")):
        button = calendar.findChild(QToolButton, name)
        if button is not None:
            button.setIcon(QIcon())
            button.setText(arrow)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
    plain = QTextCharFormat()
    plain.setForeground(QColor(theme.slate_700))
    # Qt écrit le samedi et le dimanche en rouge, comme un retard.
    for day in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
        calendar.setWeekdayTextFormat(day, plain)
    header = QTextCharFormat()
    header.setForeground(QColor(theme.slate_500))
    header.setBackground(QColor(theme.bg_card))
    calendar.setHeaderTextFormat(header)
    calendar.setStyleSheet(
        f"QWidget {{ background-color: {theme.bg_card}; color: {theme.slate_900}; }}"
        f"QToolButton {{ color: {theme.slate_900}; border: none; padding: 5px 9px;"
        " font-weight: 600; }"
        f"QToolButton:hover {{ background-color: {theme.slate_100}; border-radius: 7px; }}"
        "QToolButton::menu-indicator { image: none; }"
        "QAbstractItemView { outline: none; }"
        f"QAbstractItemView::item:selected {{ background-color: {theme.teal};"
        f" color: {theme.white}; border-radius: 7px; }}"
        f"QAbstractItemView:disabled {{ color: {theme.slate_300}; }}"
    )
    return calendar


def build_task_row(
    theme: Theme,
    item: TodoItem,
    today: date,
    *,
    on_done: Callable[[bool], None],
    on_change: Callable[[], None],
    on_remove: Callable[[], None],
    shows_due: bool = True,
) -> QWidget:
    """Une tâche avec sa case à cocher et ses boutons.

    Args:
        theme: Thème actif.
        item: La tâche.
        today: Date du jour.
        on_done: Appelé quand la case change, vrai si la tâche est faite.
        on_change: Appelé au clic sur « Modifier ».
        on_remove: Appelé au clic sur « Supprimer ».
        shows_due: Écrit la date sous le titre.
    """
    over = is_over(item, today)
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 12, 0, 12)
    layout.setSpacing(12)
    check = _check_box(theme, item)
    check.clicked.connect(lambda is_done: on_done(is_done))
    layout.addWidget(check, 0, Qt.AlignmentFlag.AlignVCenter)
    texts = QVBoxLayout()
    texts.setSpacing(2)
    title = make_label(
        item.title, color=theme.slate_400 if over else theme.slate_900, size=14, bold=not over
    )
    title.setWordWrap(True)
    texts.addWidget(title)
    if shows_due and item.due is not None:
        texts.addWidget(_due_label(theme, item, item.due, today))
    layout.addLayout(texts, 1)
    layout.addWidget(kind_pill(theme, item.kind))
    for text, action in (("Modifier", on_change), ("Supprimer", on_remove)):
        button = make_button(tr(text), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
        button.clicked.connect(lambda _=False, action=action: action())
        layout.addWidget(button)
    return row


def confirms_removal(parent: QWidget, item: TodoItem) -> bool:
    """Demande s'il faut vraiment supprimer `item`."""
    question = tr("Supprimer « {title} » ? Tu ne pourras pas la retrouver.")
    return confirm(
        parent,
        tr("Supprimer la tâche"),
        question.format(title=item.title),
        tr("Supprimer"),
        is_final=True,
    )


def read_tasks(todo: TodoControls) -> Sequence[TodoItem] | None:
    """Les tâches, `None` si le fichier est illisible."""
    try:
        return todo.all()
    except sqlite3.Error as error:
        logger.warning("Liste des tâches illisible : %s.", type(error).__name__)
        return None


def _is_soon(item: TodoItem, today: date) -> bool:
    if item.due is None or is_over(item, today):
        return False
    days = _SOON_EXAM_DAYS if item.kind is TaskKind.EXAM else _SOON_DAYS
    return item.due <= today + timedelta(days=days)


def _summary_row(theme: Theme, item: TodoItem, today: date) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(10)
    row.addWidget(kind_pill(theme, item.kind))
    title = make_label(item.title, color=theme.slate_900, size=13)
    title.setWordWrap(True)
    row.addWidget(title, 1)
    if item.due is not None:
        row.addWidget(_due_label(theme, item, item.due, today))
    return row


def _due_label(theme: Theme, item: TodoItem, due: date, today: date) -> QLabel:
    is_late = due < today and not is_over(item, today)
    color = theme.red if is_late else theme.slate_500
    return make_label(due_text(due, today), color=color, size=12, bold=is_late)


def kind_colors(theme: Theme, kind: TaskKind) -> tuple[str, str]:
    """Couleurs du texte et du fond d'une sorte de tâche."""
    return {
        TaskKind.TASK: (theme.slate_600, theme.slate_100),
        TaskKind.HOMEWORK: (theme.teal, theme.teal_tint_active),
        TaskKind.EXAM: (theme.amber_dark, theme.amber_badge_bg),
    }[kind]


def kind_pill(theme: Theme, kind: TaskKind) -> QWidget:
    """Badge « Tâche », « Devoir » ou « Examen »."""
    fg, bg = kind_colors(theme, kind)
    return make_pill(tr(_KIND_LABELS[kind]), fg=fg, bg=bg, size=11)


def _check_box(theme: Theme, item: TodoItem) -> QPushButton:
    check = QPushButton("✓" if item.is_done else "")
    check.setCheckable(True)
    check.setChecked(item.is_done)
    check.setFixedSize(_CHECK_PX, _CHECK_PX)
    check.setCursor(Qt.CursorShape.PointingHandCursor)
    check.setAccessibleName(item.title)
    check.setStyleSheet(
        f"QPushButton {{ background-color: {theme.bg_card}; border: 2px solid {theme.slate_300};"
        f" border-radius: {_CHECK_PX // 2}px; color: {theme.white}; font-weight: 700; }}"
        f"QPushButton:hover {{ border-color: {theme.teal}; }}"
        f"QPushButton:checked {{ background-color: {theme.teal}; border-color: {theme.teal}; }}"
    )
    return check
