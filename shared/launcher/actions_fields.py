"""Champs d'Autonomous Actions : texte qui grandit, jour, heure, choix, et ce qui leur manque."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import date, time

from PySide6.QtCore import (
    QDate,
    QEvent,
    QLocale,
    QMimeData,
    QObject,
    QPoint,
    QSignalBlocker,
    Qt,
    QTime,
    Signal,
)
from PySide6.QtGui import QKeyEvent, QResizeEvent, QTextCursor, QWheelEvent
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from shared.actions import MAX_DAYS_AHEAD, MAX_SHORT_CHARS
from shared.clean_text import clean_line
from shared.i18n import tr, translator
from shared.launcher.fit_row import FitRow
from shared.launcher.todo_page import DateButton
from shared.launcher.widgets import (
    finish_layout,
    make_button,
    make_paragraph,
    scroll_area_of,
)
from shared.phone_number import tidy_phone
from shared.ui_theme.theme import Theme

_LONG_WORD = re.compile(r"(\S{24})(?=\S)")
_ZERO_WIDTH_SPACE = "\u200b"
# Numéro ou adresse e-mail à la fin d'un texte coupé : leur début passerait pour le tout, et le
# message irait à quelqu'un d'autre. « (?<!\S) » : cherchée depuis chaque lettre d'une longue liste
# d'adresses, la fin figerait la fenêtre.
_CUT_SHORT = re.compile(r"(?:\+?[0-9][0-9\s().-]*|(?<!\S)\S*@\S*)$")
_CELL_MIN_PX = 150
# Des champs côte à côte ont la même hauteur, quelle que soit leur sorte.
FIELD_HEIGHT_PX = 37
# Marges et bordures d'un champ de texte, au-dessus et en dessous des mots. Un pixel de plus :
# quand la hauteur est exacte, Qt croit que la dernière ligne dépasse, et la molette la décale.
_BOX_AROUND_PX = 19
# Au-delà, le texte défile dans son champ : des centaines de lignes feraient une page sans fin.
_BOX_MAX_PX = 560
_MISSING = "isMissing"
# Texte source en français, à traduire avec `tr()`.
TOO_LONG = "{n} lettres au plus, la fin n'y est pas"


def breakable(text: str) -> str:
    """Laisse un mot très long passer à la ligne, au lieu d'élargir la page jusqu'à la couper.

    Args:
        text: Texte à afficher, venu de la personne ou de l'IA.
    """
    return _LONG_WORD.sub(rf"\1{_ZERO_WIDTH_SPACE}", text)


def number_text(number: int) -> str:
    """Un grand nombre comme on l'écrit dans la langue choisie : « 5 000 » ou « 5,000 ».

    Args:
        number: Le nombre.
    """
    return QLocale(translator.language).toString(number)


def message_phone(text: str) -> str:
    """Numéro tapé, avec l'indicatif du pays quand il ne fait aucun doute.

    Args:
        text: Ce que la personne a tapé. Illisible, il reste tel quel : l'effacer ferait partir le
            message sans destinataire.
    """
    # Sans les signes invisibles que WhatsApp ou Excel posent autour d'un numéro copié.
    written = clean_line(text, MAX_SHORT_CHARS)
    country = QLocale.territoryToCode(QLocale.system().territory())
    return tidy_phone(written, country) or written


def message_email(text: str) -> str:
    """Adresse tapée, sans espace ni signe invisible.

    Args:
        text: Ce que la personne a tapé.
    """
    return clean_line(text, MAX_SHORT_CHARS).replace(" ", "")


def on_one_line(text: str) -> str:
    """Le texte, sans retour à la ligne ni espace en trop.

    Args:
        text: Ce que la personne a tapé.
    """
    return " ".join(text.split())


def make_main_button(theme: Theme, text: str) -> QPushButton:
    """Crée le bouton coloré, celui de l'action attendue.

    Args:
        theme: Thème actif.
        text: Libellé, déjà traduit.
    """
    return _finish_button(theme, make_button(text, bg=theme.teal, fg=theme.white))


class _OneClick(QObject):
    """Un double-clic compte pour un : le second tomberait sur le bouton qui prend la place."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Arrête le second clic."""
        if event.type() == QEvent.Type.MouseButtonDblClick:
            return True
        return super().eventFilter(watched, event)


def _finish_button(theme: Theme, button: QPushButton) -> QPushButton:
    """`make_button` garde les mêmes couleurs à un bouton éteint, qui semble alors cassé."""
    button.installEventFilter(_OneClick(button))
    # La couleur seulement : un bord de plus rognerait le texte du bouton coloré, qui n'en a pas.
    button.setStyleSheet(
        f"{button.styleSheet()}QPushButton:disabled {{ background-color: {theme.slate_100};"
        f" color: {theme.slate_400}; border-color: {theme.slate_200}; }}"
    )
    return button


def make_plain_button(theme: Theme, text: str) -> QPushButton:
    """Crée un bouton ordinaire, à côté du bouton coloré.

    Args:
        theme: Thème actif.
        text: Libellé, déjà traduit.
    """
    button = make_button(text, bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
    return _finish_button(theme, button)


class TextBox(QPlainTextEdit):
    """Champ qui grandit avec son texte : rien n'y est coupé."""

    # La personne a changé le texte.
    edited = Signal(str)
    # Ce qu'elle a collé ou tapé est trop long : la fin n'y est pas.
    cut_short = Signal()

    def __init__(
        self,
        theme: Theme,
        max_chars: int,
        text: str = "",
        *,
        keeps_lines: bool = False,
        on_enter: Callable[[], None] | None = None,
    ) -> None:
        """Crée le champ.

        Args:
            theme: Thème actif.
            max_chars: Longueur la plus grande. Ce qui dépasse est refusé.
            text: Ce qui y est déjà écrit.
            keeps_lines: Accepte les retours à la ligne.
            on_enter: Appelé par Entrée ; Maj+Entrée va alors à la ligne.
        """
        super().__init__()
        self.max_chars, self._keeps_lines, self._on_enter = max_chars, keeps_lines, on_enter
        self._known = ""
        self.setTabChangesFocus(True)
        # Qt en montre une pour l'espace qui finit une ligne pleine, par-dessus la dernière ligne.
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(0)
        self.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {theme.slate_50}; color: {theme.slate_900};"
            f" border: 1px solid {theme.slate_200}; border-radius: 9px; padding: 8px 14px;"
            " font-size: 13px; }"
            f"QPlainTextEdit:focus {{ border: 1px solid {theme.teal}; }}"
        )
        self.write(text)
        self.textChanged.connect(self._on_text_changed)

    def write(self, text: str) -> None:
        """Change le texte sans prévenir : ce n'est pas la personne qui l'a tapé.

        Args:
            text: Nouveau texte.
        """
        with QSignalBlocker(self):
            self.setPlainText(text)
        self._known = self.toPlainText()
        self._fit()

    def add(self, text: str) -> None:
        """Ajoute un texte à la fin, comme s'il y était collé.

        Args:
            text: Ce que la personne a dit au lieu de l'écrire.
        """
        self.moveCursor(QTextCursor.MoveOperation.End)
        written = self.toPlainText()
        self._insert(f" {text}" if written and not written[-1].isspace() else text)

    def _on_text_changed(self) -> None:
        text = self.toPlainText()
        if text == self._known:
            return
        if len(text) > self.max_chars:
            self._undo(len(text) - len(self._known))
            self.cut_short.emit()
            return
        self._known = text
        is_resized = self._fit()
        self.edited.emit(text)
        # Pas à chaque lettre : mettre en forme une page de vingt fiches rendrait la frappe lente.
        if is_resized or not self._is_cursor_in_view():
            self.scroll_page()

    def _undo(self, added: int) -> None:
        """Remet le texte d'avant, et le curseur là où il était."""
        place = self.textCursor().position() - added
        self.write(self._known)
        cursor = self.textCursor()
        cursor.setPosition(min(max(0, place), self.document().characterCount() - 1))
        self.setTextCursor(cursor)

    def _fit(self) -> bool:
        """Donne au champ la hauteur de son texte. Rend vrai si elle change."""
        self.ensurePolished()
        height, block = 0.0, self.document().firstBlock()
        while block.isValid():
            height += self.blockBoundingRect(block).height()
            block = block.next()
        wanted = max(FIELD_HEIGHT_PX, math.ceil(height) + _BOX_AROUND_PX)
        policy = Qt.ScrollBarPolicy
        self.setVerticalScrollBarPolicy(
            policy.ScrollBarAsNeeded if wanted > _BOX_MAX_PX else policy.ScrollBarAlwaysOff
        )
        before, height = self.maximumHeight(), min(wanted, _BOX_MAX_PX)
        self.setFixedHeight(height)
        return height != before

    def _is_cursor_in_view(self) -> bool:
        """La ligne où la personne écrit est sous ses yeux."""
        area, line = scroll_area_of(self), self.cursorRect()
        if area is None:
            return True
        bottom = self.viewport().mapTo(area.viewport(), line.bottomLeft()).y()
        return line.height() <= bottom <= area.viewport().height()

    def _is_other_field_in_use(self) -> bool:
        """La personne écrit ailleurs : la page ne s'en va pas sous ses doigts."""
        used = QApplication.focusWidget()
        takes_text = Qt.WidgetAttribute.WA_InputMethodEnabled
        return used is not None and used is not self and used.testAttribute(takes_text)

    def scroll_page(self, *parts: QWidget) -> None:
        """Fait défiler la page jusqu'à ces morceaux s'ils y tiennent, et toujours au curseur.

        Args:
            parts: Le champ lui-même, et ce qui est dit de lui au-dessus ou en dessous.
        """
        area = scroll_area_of(self)
        if area is None or (page := area.widget()) is None or self._is_other_field_in_use():
            return
        finish_layout(self)
        # Le champ défile d'abord lui-même : sinon le curseur semble être loin en dessous de lui.
        self.ensureCursorVisible()
        if parts:
            tops = [part.mapTo(page, QPoint()).y() for part in parts]
            ends = [top + part.height() for top, part in zip(tops, parts, strict=True)]
            half = (max(ends) - min(tops) + 1) // 2
            area.ensureVisible(0, min(tops) + half, 0, half)
        place = self.viewport().mapTo(page, self.cursorRect().bottomLeft())
        area.ensureVisible(place.x(), place.y(), 0, _BOX_AROUND_PX)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Plus étroit, le même texte prend plus de lignes."""
        super().resizeEvent(event)
        self._fit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Entrée envoie, ou ne fait rien dans un champ d'une ligne."""
        if event.key() not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            super().keyPressEvent(event)
            return
        is_new_line = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if self._on_enter is not None and not is_new_line:
            self._on_enter()
        elif self._keeps_lines:
            super().keyPressEvent(event)

    def insertFromMimeData(self, source: QMimeData) -> None:
        """Colle sans mise en forme."""
        self._insert(source.text() if self._keeps_lines else " ".join(source.text().split()))

    def _insert(self, text: str) -> None:
        """Écrit ce qui tient encore, et prévient si la fin n'y est pas."""
        kept = len(self.toPlainText()) - len(self.textCursor().selectedText())
        room = max(0, self.max_chars - kept)
        is_too_long = len(text) > room
        if is_too_long:
            text = _CUT_SHORT.sub("", text[:room])
        self.insertPlainText(text)
        self.scroll_page(self)
        if is_too_long:
            self.cut_short.emit()


class Cell(QWidget):
    """Un champ sous son nom, mis en évidence tant qu'il manque."""

    def __init__(self, theme: Theme, name: str, field: QWidget) -> None:
        """Range le champ sous son nom.

        Args:
            theme: Thème actif.
            name: Nom du champ, déjà traduit.
            field: Le champ.
        """
        super().__init__()
        self._theme, self._name, self._note, self.field = theme, name, "", field
        layout = QVBoxLayout(self)
        layout.addStrut(_CELL_MIN_PX)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self._label = make_paragraph(name, theme.slate_600, size=11, bold=True)
        layout.addWidget(self._label)
        layout.addWidget(field)
        layout.addStretch(1)
        # Un champ fait de plusieurs morceaux les nomme lui-même.
        if not field.accessibleName():
            field.setAccessibleName(name)
        if isinstance(field, TextBox):
            field.cut_short.connect(lambda: self._say_too_long(field))
            field.edited.connect(lambda: self._forget_too_long(field))
        # Ce qui a un bord à colorer : le champ, ou ses morceaux.
        self._outlined: Sequence[QWidget] = getattr(field, "outlined", (field,))
        for part in self._outlined:
            part.setStyleSheet(
                f'{part.styleSheet()}*[{_MISSING}="true"] {{ border-color: {theme.amber}; }}'
            )

    def _say_too_long(self, field: TextBox) -> None:
        self.mark(tr(TOO_LONG).format(n=field.max_chars))
        field.scroll_page(field, self._label)

    def _forget_too_long(self, field: TextBox) -> None:
        if self._note == tr(TOO_LONG).format(n=field.max_chars):
            self.mark("")

    def mark(self, note: str) -> None:
        """Dit ce qui ne va pas à côté du nom. Vide : tout va bien.

        Args:
            note: Ce qu'il faut faire, déjà traduit.
        """
        if note == self._note:
            # À chaque lettre : remettre le même style referait la mise en page de tout l'écran.
            return
        self._note, is_missing = note, bool(note)
        self._label.setText(f"{self._name} · {note}" if note else self._name)
        color = self._theme.amber_dark if is_missing else self._theme.slate_600
        self._label.setStyleSheet(f"color: {color}; background: transparent;")
        for part in self._outlined:
            if bool(part.property(_MISSING)) is is_missing:
                continue
            part.setProperty(_MISSING, is_missing)
            part.style().unpolish(part)
            part.style().polish(part)


class _Clock(QTimeEdit):
    """Une heure à taper."""

    def wheelEvent(self, event: QWheelEvent) -> None:
        """Faire défiler la page ne change pas l'heure sous la souris."""
        event.ignore()


class DayField(QWidget):
    """Un jour, ou aucun."""

    # La personne a choisi un jour (`date`), ou l'a retiré (`None`).
    edited = Signal(object)

    def __init__(self, theme: Theme, name: str, day: date | None, *, clear: str = "") -> None:
        """Crée le champ.

        Args:
            theme: Thème actif.
            name: Nom du champ, déjà traduit.
            day: Jour montré d'abord.
            clear: Texte du bouton qui retire le jour, déjà traduit. Vide : pas de bouton.
        """
        super().__init__()
        self._name = name
        self._button = DateButton(theme)
        self._button.calendar.setMaximumDate(QDate.currentDate().addDays(MAX_DAYS_AHEAD))
        self._clear = make_plain_button(theme, clear)
        for button in (self._button, self._clear):
            button.setMinimumHeight(FIELD_HEIGHT_PX)
        row = _row(self, self._button, self._clear)
        row.addStretch(1)
        self._can_clear = bool(clear)
        self._show(day)
        self._button.calendar.clicked.connect(lambda _day: self._pick(self._button.date))
        # Au clavier, Entrée ne compte pas comme un clic.
        self._button.calendar.activated.connect(self._pick_with_keys)
        self.outlined = (self._button,)
        self._clear.clicked.connect(lambda: self._pick(None))
        self.setAccessibleName(name)

    def _pick_with_keys(self, day: QDate) -> None:
        self._pick(date(day.year(), day.month(), day.day()))
        self._button.calendar.window().close()

    def _pick(self, day: date | None) -> None:
        if day is None:
            # Le bouton qui retire le jour disparaît : Qt donnerait le clavier au champ suivant.
            self._button.setFocus()
        self._show(day)
        self.edited.emit(day)

    def _show(self, day: date | None) -> None:
        if day is None:
            self._button.setText(tr("Choisir le jour"))
        else:
            self._button.date = day
        self._button.setAccessibleName(f"{self._name} : {self._button.text()}")
        self._clear.setVisible(self._can_clear and day is not None)


class HourField(QWidget):
    """Une heure, ou aucune."""

    # La personne a choisi une heure (`time`), ou l'a retirée (`None`).
    edited = Signal(object)

    def __init__(
        self, theme: Theme, name: str, hour: time | None, usual: time, *, clear: str = ""
    ) -> None:
        """Crée le champ.

        Args:
            theme: Thème actif.
            name: Nom du champ, déjà traduit.
            hour: Heure montrée d'abord.
            usual: Heure proposée au clic sur « Choisir l'heure ».
            clear: Texte du bouton qui retire l'heure, déjà traduit. Vide : pas de bouton.
        """
        super().__init__()
        self._usual, self._can_clear = usual, bool(clear)
        look = (
            f"{{ background-color: {theme.slate_50}; color: {theme.slate_900};"
            f" border: 1px solid {theme.slate_200}; border-radius: 9px; padding: 5px 13px;"
            " font-size: 12px; font-weight: 600; }"
        )
        self._choose = QPushButton(tr("Choisir l'heure"))
        self._choose.setCursor(Qt.CursorShape.PointingHandCursor)
        self._choose.setStyleSheet(
            f"QPushButton {look} QPushButton:hover {{ border-color: {theme.teal}; }}"
        )
        self._clock = _Clock()
        locale = QLocale(translator.language)
        self._clock.setLocale(locale)
        self._clock.setDisplayFormat(locale.timeFormat(QLocale.FormatType.ShortFormat))
        self._clock.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self._clock.setAccessibleName(name)
        self._clock.setStyleSheet(
            f"QTimeEdit {look} QTimeEdit:focus {{ border: 1px solid {theme.teal}; }}"
        )
        self._clear = make_plain_button(theme, clear)
        for part in (self._choose, self._clock, self._clear):
            part.setMinimumHeight(FIELD_HEIGHT_PX)
        row = _row(self, self._choose, self._clock, self._clear)
        row.addStretch(1)
        self._show(hour)
        self._choose.clicked.connect(self._start)
        self._clear.clicked.connect(self._remove)
        self._clock.timeChanged.connect(lambda at: self.edited.emit(time(at.hour(), at.minute())))
        self.outlined = (self._choose, self._clock)
        self.setAccessibleName(name)

    def _start(self) -> None:
        # Le clavier passe à l'heure avant que le bouton disparaisse : Qt le donnerait au suivant.
        self._clock.show()
        self._clock.setFocus()
        self._show(self._usual)
        # L'heure proposée est choisie d'avance : il suffit de taper la sienne par-dessus.
        self._clock.setSelectedSection(QTimeEdit.Section.HourSection)
        self.edited.emit(self._usual)

    def _remove(self) -> None:
        self._choose.show()
        self._choose.setFocus()
        self._show(None)
        self.edited.emit(None)

    def _show(self, hour: time | None) -> None:
        if hour is not None:
            with QSignalBlocker(self._clock):
                self._clock.setTime(QTime(hour.hour, hour.minute))
        self._clock.setVisible(hour is not None)
        self._choose.setVisible(hour is None)
        self._clear.setVisible(self._can_clear and hour is not None)


class Choice(QWidget):
    """Boutons côte à côte, dont un seul est choisi, ou aucun."""

    edited = Signal(str)

    def __init__(self, theme: Theme, choices: Mapping[str, str], chosen: str | None) -> None:
        """Crée les boutons.

        Args:
            theme: Thème actif.
            choices: Texte de chaque choix, déjà traduit.
            chosen: Le choix déjà fait.
        """
        super().__init__()
        row = FitRow(6, [0] * len(choices))
        self.setLayout(row)
        group = QButtonGroup(self)
        self.outlined: list[QWidget] = []
        for choice, text in choices.items():
            button = QPushButton(text)
            button.installEventFilter(_OneClick(button))
            button.setCheckable(True)
            button.setChecked(choice == chosen)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(
                f"QPushButton {{ background-color: {theme.bg_card}; color: {theme.slate_600};"
                f" border: 1px solid {theme.slate_200}; border-radius: 11px; padding: 5px 13px;"
                " font-size: 12px; font-weight: 600; }"
                f"QPushButton:hover {{ background-color: {theme.slate_100}; }}"
                f"QPushButton:checked {{ background-color: {theme.teal_tint_active};"
                f" color: {theme.teal}; border: 1px solid {theme.teal}; }}"
            )
            self.outlined.append(button)
            button.clicked.connect(lambda _=False, choice=choice: self.edited.emit(choice))
            group.addButton(button)
            row.addWidget(button)


def _row(parent: QWidget, *widgets: QWidget) -> QHBoxLayout:
    row = QHBoxLayout(parent)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(8)
    for widget in widgets:
        row.addWidget(widget)
    return row
