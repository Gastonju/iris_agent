"""Page « Calendrier » de la fenêtre d'Iris : tâches datées, comptes en ligne et fichiers."""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from datetime import time as day_time
from functools import partial
from pathlib import Path
from typing import Any, Protocol

from PySide6.QtCore import QDate, QLocale, QRectF, QStandardPaths, Qt, QTime, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from shared.agenda import (
    FILE_ACCOUNT,
    OWN_AGENDA,
    Account,
    AccountStatus,
    Agenda,
    Event,
    EventProblem,
)
from shared.i18n import tr, translator
from shared.launcher.confirm_dialog import confirm
from shared.launcher.event_form import ask_event
from shared.launcher.todo_page import (
    TodoControls,
    TodoItem,
    build_task_row,
    confirms_removal,
    is_over,
    kind_colors,
    read_tasks,
)
from shared.launcher.widgets import (
    Card,
    build_page_header,
    build_settings_row,
    build_settings_section,
    make_button,
    make_label,
    style_frame,
)
from shared.ui_theme.theme import Theme

logger = logging.getLogger(__name__)

_WEEK_DAYS = 7
_WEEKS_SHOWN = 6
_CELL_HEIGHT_PX = 92
_LINE_HEIGHT_PX = 18
_NUMBER_PX = 22
_MAX_LINES = 3
_EXPORT_NAME = "Iris.ics"
_EVENT_TINT_ALPHA = 36

# Textes sources en français, à traduire avec `tr()`.
_UNREADABLE_FILE = (
    "Iris n'a pas pu lire ce fichier. Choisis un agenda .ics, ou le .zip téléchargé depuis"
    " Google Agenda, de moins de 10 Mo."
)
_NOTHING_IN_FILE = (
    "Rien à ajouter. Iris garde les évènements d'il y a moins d'un an, et des deux ans à venir."
)
_EXPORTED = (
    "Dates exportées : {n}. Dans Google Agenda, ouvre Paramètres, puis Importer et exporter,"
    " et choisis ce fichier."
)
_HOW_TO = (
    "Pour récupérer ton agenda Google : sur ordinateur, ouvre Google Agenda, puis Paramètres,"
    " Importer et exporter, Exporter. Importe ensuite ici le fichier téléchargé. Pour le mettre"
    " à jour plus tard, recommence : le nouveau remplace l'ancien."
)
_NOT_SAVED = (
    "Iris n'a pas pu enregistrer le calendrier. Vérifie qu'il reste de la place sur ton disque."
)
_NOT_EXPORTED = "Iris n'a pas pu écrire ce fichier. Choisis un autre dossier."
_WHAT_IT_DOES = (
    "Iris montre tes agendas ici, et ajoute dans ton compte un agenda « Iris » avec tes devoirs,"
    " tes examens et tes tâches datées. Ton ordinateur parle directement à Google ou à Outlook,"
    " sans passer par nous."
)
_WHAT_CAN_CHANGE = (
    "Iris ne change un de tes évènements que si tu cliques sur « Modifier » ou « Supprimer », et"
    " le change aussi dans ton compte. Pour une réunion que tu organises, tes invités voient le"
    " changement et reçoivent un mail : Iris te le dit avant. Un agenda que tu ne fais que suivre,"
    " comme les jours fériés, ne se change pas."
)
_ALSO_ONLINE = (
    "Le changement se fait aussi dans {name}. Si l'évènement se répète, seule cette fois-ci change."
)
_GUESTS_SEE_IT = (
    "Tes invités verront le changement, et recevront un mail de {name}. Si la réunion se répète,"
    " seule cette fois-ci change."
)
_ONLY_IN_IRIS = "Le changement reste dans Iris : ton agenda d'origine ne change pas."
_REMOVE_ONLINE = (
    "Supprimer « {title} » ? Il disparaîtra aussi de {name}. S'il se répète, seule cette fois-ci"
    " est supprimée."
)
_REMOVE_FOR_GUESTS = (
    "Supprimer « {title} » ? La réunion sera annulée pour tous tes invités, et ils recevront un"
    " mail de {name}. Si elle se répète, seule cette fois-ci est annulée."
)
_REMOVE_FROM_IRIS = (
    "Supprimer « {title} » ? Il disparaîtra seulement d'Iris. S'il se répète, seule cette fois-ci"
    " est supprimée."
)
_PROBLEM_TEXTS = {
    EventProblem.GONE: "Cet évènement n'existe plus dans ton compte.",
    EventProblem.FAILED: (
        "Le changement n'est pas passé : pas d'Internet, ou ton compte l'a refusé. Recommence"
        " dans un moment."
    ),
}
_ONE_GETS_TASKS = (
    "Avec plusieurs comptes du même service, tes devoirs vont seulement dans le premier : tu ne"
    " les verras pas en double sur ton téléphone."
)
_STATUS_TEXTS = {
    AccountStatus.SIGNED_OUT: "Pas connecté",
    AccountStatus.REFUSED: "La connexion n'a pas été acceptée.",
    AccountStatus.INCOMPLETE: "Il manque un accès : recommence, et coche toutes les cases.",
    AccountStatus.FAILED: "La connexion a échoué. Vérifie ta connexion Internet, puis recommence.",
    AccountStatus.DUPLICATE: "Ce compte est déjà connecté. Choisis-en un autre.",
    AccountStatus.EXPIRED: "L'accès a expiré ou a été retiré. Reconnecte-toi.",
    AccountStatus.SIGNING_IN: "Termine la connexion dans ton navigateur.",
    AccountStatus.READY: "Connecté, mise à jour en cours",
    AccountStatus.LATE: "Pas à jour pour l'instant. Iris réessaie toute seule.",
}


class CalendarControls(Protocol):
    """Ce que la page peut lire et changer. Tout peut lever `sqlite3.Error`."""

    def events(self, first: date, last: date) -> Sequence[Event]:
        """Évènements importés qui touchent la période, dans l'ordre."""
        ...

    def agendas(self) -> Sequence[tuple[str, int]]:
        """Nom et nombre d'évènements de chaque agenda importé."""
        ...

    def read_file(self, path: Path) -> Sequence[Agenda]:
        """Lit un fichier d'agenda sans rien enregistrer. Lent, appelé hors du fil Qt."""
        ...

    def keep(self, agenda: Agenda) -> None:
        """Enregistre un agenda, à la place de celui du même nom."""
        ...

    def remove(self, name: str) -> None:
        """Retire un agenda importé."""
        ...

    def replace_event(self, before: Event, after: Event | None) -> None:
        """Change un évènement importé d'un fichier. Sans `after`, le supprime."""
        ...

    def export(self, path: Path) -> int:
        """Écrit tâches datées et évènements d'Iris dans un fichier .ics. Peut lever `OSError`."""
        ...


class AccountControls(Protocol):
    """Comptes en ligne. Un signal prévient quand l'un d'eux change."""

    @property
    def changed(self) -> Any:
        """Signal Qt sans argument."""
        ...

    @property
    def event_changed(self) -> Any:
        """Signal Qt : fin d'un `change_event`, avec `None` ou un `EventProblem`."""
        ...

    def accounts(self) -> Sequence[Account]:
        """Les comptes possibles, connectés ou non."""
        ...

    def refresh(self) -> None:
        """Relit les comptes connectés, sans attendre."""
        ...

    def connect_account(self, key: str) -> None:
        """Ouvre la page de connexion dans le navigateur."""
        ...

    def cancel(self, key: str) -> None:
        """N'attend plus la réponse du navigateur."""
        ...

    def disconnect_account(self, key: str) -> None:
        """Retire un compte et ses évènements. Peut lever `sqlite3.Error`."""
        ...

    def change_event(self, before: Event, after: Event | None) -> None:
        """Change un évènement dans son compte, sans attendre. Sans `after`, le supprime."""
        ...


@dataclass(frozen=True)
class _Line:
    """Une ligne dans la case d'un jour."""

    text: str = field(repr=False)
    fg: QColor
    bg: QColor


def is_on(event: Event, day: date) -> bool:
    """L'évènement a lieu ce jour-là, en entier ou en partie."""
    first = event.starts.date()
    return first == day or (first < day and event.ends > datetime.combine(day, day_time.min))


def hours_text(event: Event, day: date) -> str:
    """Heures de l'évènement ce jour-là, comme « 09:00 – 10:30 »."""
    midnight = datetime.combine(day, day_time.min)
    is_from_before = event.starts < midnight
    is_until_later = event.ends >= midnight + timedelta(days=1)
    if event.is_all_day or (is_from_before and is_until_later):
        return tr("Toute la journée")
    if is_from_before:
        return tr("jusqu'à {time}").format(time=_clock(event.ends))
    if is_until_later:
        return tr("à partir de {time}").format(time=_clock(event.starts))
    if event.ends == event.starts:
        return _clock(event.starts)
    return f"{_clock(event.starts)} – {_clock(event.ends)}"


class CalendarPage(QWidget):
    """Le mois, le détail du jour choisi, et les agendas importés."""

    # Agendas lus, ou `None` si le fichier est illisible. Émis hors du fil Qt.
    _file_read = Signal(object)

    def __init__(
        self,
        theme: Theme,
        calendar: CalendarControls,
        todo: TodoControls,
        on_form: Callable[[date | TodoItem], None],
        today: Callable[[], date] = date.today,
        accounts: AccountControls | None = None,
    ) -> None:
        """Construit la page, sur le mois en cours.

        Args:
            theme: Thème actif.
            calendar: Les agendas importés.
            todo: Les tâches.
            on_form: Ouvre le formulaire d'une tâche, avec celle à modifier ou le jour d'une
                nouvelle.
            today: Date du jour.
            accounts: Comptes en ligne, `None` si cette version d'Iris n'en propose pas.
        """
        super().__init__()
        self._theme, self._calendar, self._todo = theme, calendar, todo
        self._accounts = accounts
        self._on_form, self._today = on_form, today
        self._locale = QLocale(translator.language)
        self._day = self._shown_today = today()
        self._month = self._day.replace(day=1)
        self._tasks: Sequence[TodoItem] = ()
        self._events: Sequence[Event] = ()
        # Nom du service de chaque compte où un évènement peut changer, vide pour un fichier.
        self._services: dict[str, str] = {}
        # Où en est le changement d'un évènement en ligne, et sa couleur.
        self._progress = ("", theme.slate_500)
        style_frame(self, "ui-calendar-page", f"background-color: {theme.bg_app};")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 32)
        layout.setSpacing(18)
        subtitle = tr("Tes devoirs, tes examens et tes agendas au même endroit.")
        layout.addWidget(
            build_page_header(
                theme, tr("Calendrier"), subtitle, trailing=self._build_file_buttons()
            )
        )
        self._message = make_label("", color=theme.slate_700, size=13)
        self._message.setWordWrap(True)
        self._message.hide()
        layout.addWidget(self._message)
        self._invitation = QVBoxLayout()
        layout.addLayout(self._invitation)
        layout.addWidget(self._build_month())
        self._details = QVBoxLayout()
        layout.addLayout(self._details)
        layout.addStretch(1)
        self._detail, self._offer = QWidget(), QWidget()
        self._details.addWidget(self._detail)
        self._invitation.addWidget(self._offer)
        self._file_read.connect(self._on_file_read)
        self._show()
        if accounts is not None:
            accounts.changed.connect(self._show)
            accounts.event_changed.connect(self._on_event_changed)
            accounts.refresh()

    # ─── Mois ─────────────────────────────────────────────────────────────────

    def _build_month(self) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 18)
        layout.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(8)
        self._month_title = make_label("", color=theme.slate_900, size=16, bold=True)
        top.addWidget(self._month_title, 1)
        for text, name, action in (
            ("‹", "Mois précédent", lambda: self._go_to(self._month - timedelta(days=1))),
            ("Aujourd'hui", "Aujourd'hui", lambda: self._go_to(self._today())),
            ("›", "Mois suivant", lambda: self._go_to(self._month + timedelta(days=31))),
        ):
            button = self._plain_button(tr(text))
            button.setAccessibleName(tr(name))
            button.clicked.connect(lambda _=False, action=action: action())
            top.addWidget(button)
        layout.addLayout(top)
        grid = QGridLayout()
        grid.setSpacing(4)
        for column in range(_WEEK_DAYS):
            name = self._locale.dayName(column + 1, QLocale.FormatType.ShortFormat)
            label = make_label(name, color=theme.slate_500, size=11, bold=True)
            grid.addWidget(label, 0, column, Qt.AlignmentFlag.AlignHCenter)
            grid.setColumnStretch(column, 1)
        self._cells = [_DayCell(theme) for _ in range(_WEEKS_SHOWN * _WEEK_DAYS)]
        self._group = QButtonGroup(self)
        for index, cell in enumerate(self._cells):
            self._group.addButton(cell, index)
            grid.addWidget(cell, 1 + index // _WEEK_DAYS, index % _WEEK_DAYS)
        self._group.idClicked.connect(self._choose_day)
        layout.addLayout(grid)
        return card

    def _go_to(self, day: date) -> None:
        """Montre le mois de `day`. Le jour choisi est aujourd'hui, ou le premier du mois."""
        today = self._today()
        self._month = day.replace(day=1)
        self._day = today if today.replace(day=1) == self._month else self._month
        self._say_progress("")

    def follow_day(self) -> None:
        """Déplace « aujourd'hui » si minuit est passé, sans quitter un autre jour choisi."""
        before, today = self._shown_today, self._today()
        if today == before:
            return
        # Ici seulement : un compte synchronisé juste après minuit remet aussi la page à jour.
        self._shown_today = today
        if self._day == before:
            self._go_to(today)
        else:
            self._show()

    def _choose_day(self, index: int) -> None:
        self._day = self._first_shown + timedelta(days=index)
        self._say_progress("")

    @property
    def _first_shown(self) -> date:
        """Le lundi de la première semaine montrée."""
        return self._month - timedelta(days=self._month.weekday())

    def _show(self) -> None:
        """Relit les dates et remet la page à jour."""
        first = self._first_shown
        self._tasks = read_tasks(self._todo) or ()
        try:
            self._events = self._calendar.events(first, first + timedelta(days=len(self._cells)))
            agendas = self._calendar.agendas()
        except sqlite3.Error as error:
            logger.warning("Calendrier illisible : %s.", type(error).__name__)
            self._events, agendas = (), ()
            self._say("Iris n'arrive pas à lire ton calendrier. Redémarre Iris pour réessayer.")
        title = self._locale.toString(_qdate(self._month), "MMMM yyyy")
        self._month_title.setText(title[:1].upper() + title[1:])
        for index, cell in enumerate(self._cells):
            day = first + timedelta(days=index)
            name = self._locale.toString(_qdate(day), "dddd d MMMM")
            cell.show_day(day, name, self._lines(day), is_in_month=day.month == self._month.month)
            cell.is_today = day == self._today()
            cell.setChecked(day == self._day)
        self._show_details(agendas)

    def _lines(self, day: date) -> list[_Line]:
        theme = self._theme
        lines = []
        for item in self._tasks_on(day):
            fg, bg = kind_colors(theme, item.kind)
            if is_over(item, self._today()):
                fg, bg = theme.slate_400, theme.slate_50
            lines.append(_Line(item.title, QColor(fg), QColor(bg)))
        tint = QColor(theme.blue)
        tint.setAlpha(_EVENT_TINT_ALPHA)
        for event in self._events_on(day):
            title = event.title or tr("Sans titre")
            is_timed = not event.is_all_day and event.starts.date() == day
            text = f"{_clock(event.starts)} {title}" if is_timed else title
            lines.append(_Line(text, QColor(theme.slate_700), tint))
        return lines

    def _tasks_on(self, day: date) -> list[TodoItem]:
        return [item for item in self._tasks if item.due == day]

    def _events_on(self, day: date) -> list[Event]:
        """Évènements du jour, ceux qui durent toute la journée d'abord."""
        events = [event for event in self._events if is_on(event, day)]
        return sorted(events, key=lambda event: not event.is_all_day)

    # ─── Jour choisi et agendas ───────────────────────────────────────────────

    def _show_details(self, agendas: Sequence[tuple[str, int]]) -> None:
        controls = self._accounts
        accounts = controls.accounts() if controls is not None else ()
        self._services = {a.key: tr(a.name) for a in accounts if a.is_connected}
        self._services[FILE_ACCOUNT] = ""
        detail, offer = QWidget(), QWidget()
        layout = _column(detail)
        layout.addWidget(self._build_day())
        if controls is not None and accounts:
            # En haut tant qu'il n'y a rien à montrer, puis hors du chemin.
            is_connected = any(account.is_connected for account in accounts)
            place = layout if is_connected else _column(offer)
            place.addWidget(self._build_accounts(controls, accounts))
        rows = [self._agenda_row(name, count) for name, count in agendas]
        rows.append(self._note(_HOW_TO))
        layout.addWidget(build_settings_section(self._theme, tr("Agendas sur ce PC"), rows))
        offer.setVisible(offer.layout() is not None)
        self._detail = _swap(self._details, self._detail, detail)
        self._offer = _swap(self._invitation, self._offer, offer)

    def _note(self, text: str) -> QWidget:
        note = make_label(tr(text), color=self._theme.slate_500, size=12)
        note.setWordWrap(True)
        note.setContentsMargins(0, 12, 0, 12)
        return note

    def _build_day(self) -> QWidget:
        theme, day = self._theme, self._day
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)
        top = QHBoxLayout()
        name = self._locale.toString(_qdate(day), "dddd d MMMM yyyy")
        title = make_label(name[:1].upper() + name[1:], color=theme.slate_900, size=14, bold=True)
        top.addWidget(title, 1)
        add = self._plain_button(tr("Ajouter une tâche"))
        add.clicked.connect(lambda: self._on_form(day))
        top.addWidget(add)
        layout.addLayout(top)
        tasks, events = self._tasks_on(day), self._events_on(day)
        task_rows = QVBoxLayout()
        # Chaque ligne a déjà ses marges.
        task_rows.setSpacing(0)
        for item in tasks:
            task_rows.addWidget(
                build_task_row(
                    theme,
                    item,
                    self._today(),
                    on_done=partial(self._set_done, item.id),
                    on_change=partial(self._on_form, item),
                    on_remove=partial(self._remove_task, item),
                    shows_due=False,
                )
            )
        layout.addLayout(task_rows)
        rows = QGridLayout()
        rows.setHorizontalSpacing(14)
        rows.setVerticalSpacing(10)
        rows.setColumnStretch(1, 1)
        for event in events:
            self._add_event(rows, event)
        layout.addLayout(rows)
        progress, color = self._progress
        if progress:
            label = make_label(progress, color=color, size=12, bold=True)
            label.setWordWrap(True)
            layout.addWidget(label)
        if not tasks and not events:
            layout.addWidget(make_label(tr("Rien ce jour-là."), color=theme.slate_500, size=13))
        return card

    def _add_event(self, rows: QGridLayout, event: Event) -> None:
        theme, row = self._theme, rows.rowCount()
        hours = hours_text(event, self._day)
        rows.addWidget(make_label(hours, color=theme.slate_500, size=12, bold=True), row, 0)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        title = event.title or tr("Sans titre")
        for text, size, color in (
            (title, 13, theme.slate_900),
            (event.place, 12, theme.slate_500),
        ):
            if text:
                label = make_label(text, color=color, size=size)
                label.setWordWrap(True)
                texts.addWidget(label)
        rows.addLayout(texts, row, 1)
        service = self._services.get(event.key.account) if event.key is not None else None
        if service is None:
            return
        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        for name, action in (("Modifier", self._change_event), ("Supprimer", self._remove_event)):
            button = self._plain_button(tr(name))
            button.clicked.connect(lambda _=False, action=action: action(event, service))
            buttons.addWidget(button)
        rows.addLayout(buttons, row, 2)

    def _change_event(self, event: Event, service: str) -> None:
        text = _ALSO_ONLINE if service else _ONLY_IN_IRIS
        if event.tells_guests:
            text = _GUESTS_SEE_IT
        wanted = ask_event(self, event, tr(text).format(name=service))
        if wanted is not None and wanted != event:
            self._send(event, wanted, service)

    def _remove_event(self, event: Event, service: str) -> None:
        text, action = _REMOVE_ONLINE if service else _REMOVE_FROM_IRIS, "Supprimer"
        if event.tells_guests:
            text, action = _REMOVE_FOR_GUESTS, "Supprimer et prévenir"
        question = tr(text).format(title=event.title or tr("Sans titre"), name=service)
        if confirm(self, tr("Supprimer l'évènement"), question, tr(action), is_final=True):
            self._send(event, None, service)

    def _send(self, event: Event, wanted: Event | None, service: str) -> None:
        if not service:
            self._save(lambda: self._calendar.replace_event(event, wanted))
        elif self._accounts is not None:
            self._say_progress(tr("Envoi à {name}…").format(name=service))
            self._accounts.change_event(event, wanted)

    def _on_event_changed(self, problem: EventProblem | None) -> None:
        text = "" if problem is None else tr(_PROBLEM_TEXTS[problem])
        self._say_progress(text, self._theme.red)

    def _say_progress(self, text: str, color: str | None = None) -> None:
        self._progress = (text, color or self._theme.slate_500)
        self._show()

    def _set_done(self, task_id: int, is_done: bool) -> None:
        self._save(lambda: self._todo.set_done(task_id, is_done))

    def _remove_task(self, item: TodoItem) -> None:
        if confirms_removal(self, item):
            self._save(lambda: self._todo.remove(item.id))

    # ─── Comptes en ligne ─────────────────────────────────────────────────────

    def _build_accounts(self, controls: AccountControls, accounts: Sequence[Account]) -> QWidget:
        connected = [account.name for account in accounts if account.is_connected]
        rows = [
            self._another_row(controls, account)
            if account.status is AccountStatus.SIGNED_OUT and account.name in connected
            else self._account_row(controls, account)
            for account in accounts
        ]
        rows += [self._note(_WHAT_IT_DOES), self._note(_WHAT_CAN_CHANGE)]
        if len(connected) > len(set(connected)):
            rows.append(self._note(_ONE_GETS_TASKS))
        return build_settings_section(self._theme, tr("Mes comptes"), rows)

    def _another_row(self, controls: AccountControls, account: Account) -> QWidget:
        button = self._plain_button(tr("Ajouter un compte"))
        button.clicked.connect(lambda: controls.connect_account(account.key))
        text = tr("Un autre compte, par exemple celui de ton école")
        return build_settings_row(self._theme, tr(account.name), text, button)

    def _account_row(self, controls: AccountControls, account: Account) -> QWidget:
        key = account.key
        if account.is_connected:
            button = self._plain_button(tr("Se déconnecter"))
            button.clicked.connect(lambda: self._disconnect(controls, account))
        elif account.status is AccountStatus.SIGNING_IN:
            button = self._plain_button(tr("Annuler"))
            button.clicked.connect(lambda: controls.cancel(key))
        else:
            button = make_button(tr("Se connecter"), bg=self._theme.teal, fg=self._theme.white)
            button.clicked.connect(lambda: controls.connect_account(key))
        return build_settings_row(self._theme, tr(account.name), _account_text(account), button)

    def _disconnect(self, controls: AccountControls, account: Account) -> None:
        question = tr(
            "Déconnecter {name} ? Ses évènements quittent Iris. L'agenda « Iris » reste dans ton"
            " compte : tu peux l'y supprimer."
        ).format(
            name=f"{tr(account.name)} ({account.owner})" if account.owner else tr(account.name)
        )
        title = tr("Se déconnecter")
        if confirm(self, title, question, title):
            self._save(lambda: controls.disconnect_account(account.key))

    # ─── Agendas venus d'un fichier ───────────────────────────────────────────

    def _agenda_row(self, name: str, count: int) -> QWidget:
        is_own = name == OWN_AGENDA
        remove = self._plain_button(tr("Effacer") if is_own else tr("Retirer"))
        remove.clicked.connect(lambda: self._remove(name))
        text = tr("Évènements : {n}").format(n=count)
        return build_settings_row(self._theme, tr(name) if is_own else name, text, remove)

    def _remove(self, name: str) -> None:
        title, action = tr("Retirer l'agenda"), tr("Retirer")
        question = tr("Retirer « {name} » du calendrier ? Tu pourras le réimporter.")
        is_own = name == OWN_AGENDA
        if is_own:
            title, action = tr("Effacer les évènements"), tr("Effacer")
            question = tr("Effacer les évènements ajoutés par Iris ? Ils n'existent que sur ce PC.")
        if confirm(self, title, question.format(name=name), action, is_final=is_own):
            self._message.hide()
            self._save(lambda: self._calendar.remove(name))

    # ─── Fichiers ─────────────────────────────────────────────────────────────

    def _build_file_buttons(self) -> QWidget:
        buttons = QWidget()
        layout = QHBoxLayout(buttons)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self._import_button = self._plain_button(tr("Importer un agenda"))
        self._import_button.clicked.connect(self._choose_import)
        layout.addWidget(self._import_button)
        export = self._plain_button(tr("Exporter mes dates"))
        export.clicked.connect(self._choose_export)
        layout.addWidget(export)
        return buttons

    def _choose_import(self) -> None:
        name, _filter = QFileDialog.getOpenFileName(
            self.window(), tr("Importer un agenda"), _downloads(), "Agenda (*.ics *.zip)"
        )
        if not name:
            return
        self._import_button.setEnabled(False)
        self._say("Lecture de ton agenda…")
        # Fil `daemon` : un gros agenda prend quelques secondes, quitter Iris ne les attend pas.
        threading.Thread(
            target=self._read_file, args=(Path(name),), name="iris-agenda", daemon=True
        ).start()

    def _read_file(self, path: Path) -> None:
        agendas = None
        try:
            agendas = self._calendar.read_file(path)
        except Exception as error:
            # Jamais la trace : elle peut contenir une ligne de l'agenda.
            logger.warning("Agenda illisible : %s.", type(error).__name__)
        try:
            self._file_read.emit(agendas)
        except RuntimeError:
            logger.info("Import d'un agenda abandonné : la page est fermée.")

    def _on_file_read(self, agendas: Sequence[Agenda] | None) -> None:
        self._import_button.setEnabled(True)
        if not agendas:
            self._say(_UNREADABLE_FILE if agendas is None else _NOTHING_IN_FILE)
            return
        self._message.hide()
        self._save(lambda: self._keep(agendas))

    def _keep(self, agendas: Sequence[Agenda]) -> None:
        known = {name for name, _count in self._calendar.agendas()}
        replaced = ", ".join(f"« {agenda.name} »" for agenda in agendas if agenda.name in known)
        question = tr("Déjà importé : {names}. Remplacer par ce fichier ?").format(names=replaced)
        if replaced and not confirm(self, tr("Importer un agenda"), question, tr("Remplacer")):
            return
        for agenda in agendas:
            self._calendar.keep(agenda)
        self._say("Évènements importés : {n}.", sum(len(agenda.events) for agenda in agendas))

    def _choose_export(self) -> None:
        name, _filter = QFileDialog.getSaveFileName(
            self.window(),
            tr("Exporter mes dates"),
            str(Path(_downloads()) / _EXPORT_NAME),
            "Agenda (*.ics)",
        )
        if not name:
            return
        try:
            count = self._calendar.export(Path(name))
        except (OSError, sqlite3.Error) as error:
            logger.warning("Dates non exportées : %s.", type(error).__name__)
            self._say(_NOT_EXPORTED)
            return
        self._say(_EXPORTED if count else "Aucune date à exporter : note d'abord un devoir.", count)

    # ─── Outils ───────────────────────────────────────────────────────────────

    def _save(self, change: Callable[[], None]) -> None:
        try:
            change()
        except sqlite3.Error as error:
            logger.warning("Calendrier non enregistré : %s.", type(error).__name__)
            self._say(_NOT_SAVED)
        self._show()

    def _say(self, text: str, count: int = 0) -> None:
        self._message.setText(tr(text).format(n=count))
        self._message.show()

    def _plain_button(self, text: str) -> QAbstractButton:
        theme = self._theme
        return make_button(text, bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)


class _DayCell(QAbstractButton):
    """Case d'un jour, dessinée à la main : 42 cases de libellés seraient lentes à refaire."""

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self._theme = theme
        self._day = date.min
        self._lines: Sequence[_Line] = ()
        self._is_in_month = True
        self.is_today = False
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFixedHeight(_CELL_HEIGHT_PX)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def show_day(self, day: date, name: str, lines: Sequence[_Line], *, is_in_month: bool) -> None:
        """Change le contenu de la case.

        Args:
            day: Jour montré.
            name: Le même en toutes lettres, pour les lecteurs d'écran.
            lines: Ce qu'il y a ce jour-là.
            is_in_month: Faux pour les jours du mois d'avant ou d'après.
        """
        self._day, self._lines, self._is_in_month = day, lines, is_in_month
        self.setAccessibleName(", ".join([name, *(line.text for line in lines)]))
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - convention Qt
        """Dessine le numéro du jour et les premières lignes."""
        theme = self._theme
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        is_marked = self.isChecked() or self.hasFocus()
        painter.setPen(QPen(QColor(theme.teal if is_marked else theme.slate_200), 1 + is_marked))
        is_plain = self._is_in_month and not self.underMouse()
        painter.setBrush(QColor(theme.bg_card if is_plain else theme.slate_50))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)

        number = QRectF(5, 5, _NUMBER_PX, _NUMBER_PX)
        color = theme.slate_700 if self._is_in_month else theme.slate_400
        if self.is_today:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.teal))
            painter.drawEllipse(number)
            color = theme.white
        painter.setFont(self._font(12, is_bold=True))
        painter.setPen(QColor(color))
        painter.drawText(number, Qt.AlignmentFlag.AlignCenter, str(self._day.day))

        painter.setFont(self._font(11))
        # La dernière ligne laisse sa place au compte quand tout ne tient pas.
        shown = _MAX_LINES if len(self._lines) <= _MAX_LINES else _MAX_LINES - 1
        for index, line in enumerate(self._lines[:shown]):
            self._draw_line(painter, index, line)
        if len(self._lines) > shown:
            more = _Line(
                f"+ {len(self._lines) - shown}", QColor(theme.slate_500), QColor(0, 0, 0, 0)
            )
            self._draw_line(painter, shown, more)

    def _draw_line(self, painter: QPainter, index: int, line: _Line) -> None:
        top = 5 + _NUMBER_PX + 2 + index * (_LINE_HEIGHT_PX + 1)
        box = QRectF(5, top, self.width() - 10, _LINE_HEIGHT_PX)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(line.bg)
        painter.drawRoundedRect(box, 4, 4)
        inside = box.adjusted(5, 0, -4, 0)
        text = QFontMetrics(painter.font()).elidedText(
            line.text, Qt.TextElideMode.ElideRight, int(inside.width())
        )
        painter.setPen(line.fg)
        painter.drawText(inside, Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine, text)

    def _font(self, size_px: int, *, is_bold: bool = False) -> QFont:
        weight = QFont.Weight.DemiBold if is_bold else QFont.Weight.Normal
        font = QFont(self._theme.font_family, -1, weight)
        font.setPixelSize(size_px)
        return font


def _account_text(account: Account) -> str:
    text = tr(_STATUS_TEXTS[account.status])
    if account.status is AccountStatus.READY and account.synced_at is not None:
        text = tr("À jour à {time}").format(time=_clock(account.synced_at))
    return f"{account.owner} · {text}" if account.owner else text


def _column(parent: QWidget) -> QVBoxLayout:
    layout = QVBoxLayout(parent)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(18)
    return layout


def _swap(place: QVBoxLayout, old: QWidget, new: QWidget) -> QWidget:
    """Met `new` à la place de `old`."""
    place.replaceWidget(old, new)
    old.hide()
    # Plus tard : le clic qui a demandé ce changement vient peut-être d'un de ses boutons.
    old.deleteLater()
    return new


def _clock(moment: datetime) -> str:
    time = QTime(moment.hour, moment.minute)
    return QLocale(translator.language).toString(time, QLocale.FormatType.ShortFormat)


def _qdate(day: date) -> QDate:
    return QDate(day.year, day.month, day.day)


def _downloads() -> str:
    return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
