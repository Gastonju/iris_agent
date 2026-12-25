"""Fenêtre qui modifie un évènement venu de Google Agenda ou d'Outlook."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from datetime import time as day_time

from PySide6.QtCore import QLocale, QTime, Signal
from PySide6.QtWidgets import QAbstractSpinBox, QGridLayout, QHBoxLayout, QTimeEdit, QWidget

from shared.agenda import MAX_TITLE_CHARS, Event
from shared.i18n import tr, translator
from shared.launcher.confirm_dialog import IrisDialog
from shared.launcher.todo_page import DateButton
from shared.launcher.widgets import ToggleSwitch, make_label, make_text_field
from shared.ui_theme.theme import Theme, theme_manager

_ONE_DAY = timedelta(days=1)
# Heures proposées quand un évènement n'est plus sur toute la journée.
_USUAL_START, _USUAL_END = day_time(9), day_time(10)


def ask_event(parent: QWidget, event: Event, service: str) -> Event | None:
    """Laisse l'utilisateur modifier un évènement, et attend sa réponse.

    Args:
        parent: Élément de la fenêtre d'Iris qui la demande.
        event: Évènement à modifier.
        service: Où il sera changé, comme « Google Agenda ».

    Returns:
        L'évènement voulu, `None` si l'utilisateur renonce.
    """
    form = _EventForm(parent, event, service)
    return form.wanted if form.ask() else None


class _EventForm(IrisDialog):
    def __init__(self, parent: QWidget, event: Event, service: str) -> None:
        super().__init__(parent, tr("Modifier l'évènement"))
        theme = theme_manager.current
        self._event = self.wanted = event
        self._title = make_text_field(theme, MAX_TITLE_CHARS)
        self._title.setText(event.title)
        self._place = make_text_field(theme, MAX_TITLE_CHARS)
        self._place.setText(event.place)
        self._all_day = ToggleSwitch(
            event.is_all_day,
            on_color=theme.teal,
            off_color=theme.slate_200,
            knob_color=theme.white,
        )
        self._all_day.toggled.connect(self._show_times)
        self._starts, self._ends = _MomentField(theme), _MomentField(theme)
        if event.is_all_day:
            self._starts.moment = datetime.combine(event.starts, _USUAL_START)
            # Une journée entière finit à minuit, le lendemain : on montre son dernier jour.
            self._ends.moment = datetime.combine(event.ends - _ONE_DAY, _USUAL_END)
        else:
            self._starts.moment, self._ends.moment = event.starts, event.ends
        self._last_start = self._starts.moment
        self._starts.changed.connect(self._move_end)

        fields = QGridLayout()
        fields.setHorizontalSpacing(14)
        fields.setVerticalSpacing(10)
        fields.setColumnStretch(1, 1)
        rows: tuple[tuple[str, QWidget], ...] = (
            ("Titre", self._title),
            ("Lieu", self._place),
            ("Toute la journée", self._all_day),
            ("Début", self._starts),
            ("Fin", self._ends),
        )
        for row, (name, field) in enumerate(rows):
            field.setAccessibleName(tr(name))
            fields.addWidget(
                make_label(tr(name), color=theme.slate_600, size=12, bold=True), row, 0
            )
            fields.addWidget(field, row, 1)
        self.body.addSpacing(6)
        self.body.addLayout(fields)
        self._problem = make_label(tr("La fin est avant le début."), color=theme.red, size=12)
        self._problem.hide()
        self.body.addWidget(self._problem)
        note = tr(
            "Le changement se fait aussi dans {name}. Si l'évènement se répète, seule cette fois-ci"
            " change."
        )
        label = make_label(note.format(name=service), color=theme.slate_500, size=12)
        label.setWordWrap(True)
        self.body.addSpacing(4)
        self.body.addWidget(label)
        save, _cancel = self.add_buttons(tr("Enregistrer"))
        save.setDefault(True)
        self._show_times()

    def accept(self) -> None:
        """Garde ce qui est demandé, sauf si les dates sont impossibles."""
        wanted = self._read()
        is_possible = wanted.starts <= wanted.ends
        self._problem.setVisible(not is_possible)
        if is_possible:
            self.wanted = wanted
            super().accept()

    def _read(self) -> Event:
        event, starts, ends = self._event, self._starts.moment, self._ends.moment
        is_all_day = self._all_day.isChecked()
        if is_all_day:
            starts = datetime.combine(starts, day_time.min)
            ends = datetime.combine(ends, day_time.min)
            # Une fin choisie avant le début doit le rester.
            ends += _ONE_DAY if ends >= starts else timedelta()
        # Un champ non touché garde son texte exact, même si Qt n'en montre qu'une partie.
        return replace(
            event,
            title=_clean(self._title.text()) if self._title.isModified() else event.title,
            place=_clean(self._place.text()) if self._place.isModified() else event.place,
            starts=starts,
            ends=ends,
            is_all_day=is_all_day,
        )

    def _show_times(self) -> None:
        for field in (self._starts, self._ends):
            field.shows_time = not self._all_day.isChecked()

    def _move_end(self) -> None:
        """Déplacer le début déplace la fin : un cours reporté garde sa durée."""
        starts = self._starts.moment
        self._ends.moment += starts - self._last_start
        self._last_start = starts


class _MomentField(QWidget):
    """Une date et une heure, l'une à côté de l'autre."""

    changed = Signal()

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        locale = QLocale(translator.language)
        self._day = DateButton(theme)
        self._time = QTimeEdit()
        self._time.setDisplayFormat(locale.timeFormat(QLocale.FormatType.ShortFormat))
        self._time.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self._time.setStyleSheet(
            f"QTimeEdit {{ background-color: {theme.slate_50}; color: {theme.slate_900};"
            f" border: 1px solid {theme.slate_200}; border-radius: 9px; padding: 5px 13px;"
            " font-size: 12px; font-weight: 600; }"
            f"QTimeEdit:focus {{ border: 1px solid {theme.teal}; }}"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self._day)
        layout.addWidget(self._time)
        layout.addStretch(1)
        self._day.calendar.clicked.connect(lambda _day: self.changed.emit())
        self._time.timeChanged.connect(lambda _time: self.changed.emit())

    @property
    def moment(self) -> datetime:
        """Date et heure montrées."""
        time = self._time.time()
        return datetime.combine(self._day.date, day_time(time.hour(), time.minute()))

    @moment.setter
    def moment(self, moment: datetime) -> None:
        self._day.date = moment.date()
        self._time.setTime(QTime(moment.hour, moment.minute))

    @property
    def shows_time(self) -> bool:
        """L'heure se choisit aussi."""
        return not self._time.isHidden()

    @shows_time.setter
    def shows_time(self, is_shown: bool) -> None:
        self._time.setVisible(is_shown)


def _clean(text: str) -> str:
    return " ".join(text.split())
