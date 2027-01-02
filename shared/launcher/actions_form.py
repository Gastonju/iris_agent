"""Formulaire d'une fiche d'Autonomous Actions : tous ses champs, selon ce qu'elle prépare."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date, time
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import QCompleter, QLineEdit, QListView, QVBoxLayout, QWidget

from shared.action_texts import length_text
from shared.actions import (
    BOOKING_WAYS,
    MAX_PEOPLE,
    MAX_REQUEST_CHARS,
    MAX_SHORT_CHARS,
    MAX_TEXT_CHARS,
    MESSAGE_WAYS,
    Action,
    Booking,
    BookingKind,
    Contact,
    Field,
    Message,
    NewEvent,
    NewTask,
    Way,
    is_call,
    is_filled,
    is_led_by_iris,
)
from shared.clean_text import clean_line, one_line
from shared.i18n import tr, translator
from shared.i18n.translator import LANGUAGE_DISPLAY_NAMES
from shared.launcher.actions_fields import (
    FIELD_HEIGHT_PX,
    Cell,
    Choice,
    DayField,
    HourField,
    TextBox,
    make_plain_button,
    message_email,
    message_phone,
    on_one_line,
)
from shared.launcher.fit_row import FitRow
from shared.launcher.widgets import (
    make_choice_button,
    make_paragraph,
    make_text_field,
    scrollbar_style,
    swap_widget,
)
from shared.task_kind import TaskKind
from shared.ui_theme.theme import Theme

_GAP_PX = 12
_PEOPLE_WIDTH_PX = 90
_USUAL_LENGTHS_MIN = (15, 30, 45, 60, 90, 120, 180, 240, 480)
_USUAL_HOURS = {BookingKind.TABLE: time(20), BookingKind.CINEMA: time(20)}
_USUAL_HOUR = time(9)
# Sous « À qui ». Un bouton ne passe pas à la ligne : un nom trop long y finit par « … ».
_MAX_PROPOSALS = 5
_NAME_CHARS = 36
_REACH_CHARS = 32

# Textes sources en français, à traduire avec `tr()`.
WAY_NAMES = {
    Way.ONLINE: "En ligne",
    Way.PHONE: "Par téléphone",
    Way.EMAIL: "Par e-mail",
    Way.WHATSAPP: "WhatsApp",
    Way.COPY: "À copier",
}
TASK_NAMES = {TaskKind.TASK: "Tâche", TaskKind.HOMEWORK: "Devoir", TaskKind.EXAM: "Examen"}
WHAT_NAMES = {
    BookingKind.TABLE: "Souhait",
    BookingKind.CINEMA: "Film",
    BookingKind.OTHER: "Ce que tu réserves",
}
PLACE_NAMES = {
    BookingKind.TABLE: "Restaurant",
    BookingKind.CINEMA: "Cinéma",
    BookingKind.OTHER: "Lieu",
}
TO_FILL = "à remplir"
TO_SAY_HINT = "Facultatif : Iris le dit à ta place. Vide, c'est toi qui parles."
WHICH_ONE = "Dans tes contacts, clique sur la bonne personne :"
MORE_PEOPLE = "Il y en a {n} de plus : écris le nom entier."
# Rempli, mais inutilisable tel quel.
WRONG_NOTES = {
    Field.DAY: "déjà passé",
    Field.TIME: "déjà passée",
    Field.PEOPLE: "de 1 à {n}",
    Field.PHONE: "à vérifier, comme +33 6 12 34 56 78",
    Field.EMAIL: "à vérifier, comme prenom@exemple.fr",
}


class ActionFields(QWidget):
    """Tous les champs d'une fiche. `action` est la fiche telle qu'elle est affichée."""

    edited = Signal()

    def __init__(
        self,
        theme: Theme,
        action: Action,
        contacts: Sequence[Contact] = (),
        contacts_named: Callable[[str], Sequence[Contact]] = lambda _name: (),
        *,
        is_opened: bool = False,
        can_talk: bool = False,
    ) -> None:
        """Construit les champs, remplis avec ce qui est déjà connu.

        Args:
            theme: Thème actif.
            action: La fiche.
            contacts: Proposés pour un message.
            contacts_named: Ceux que peut désigner un nom, ou un prénom seul.
            is_opened: Réservation déjà ouverte : ce qui est convenu se note, le reste est parti.
            can_talk: Iris sait parler dans un appel, sur ce système.
        """
        super().__init__()
        self._theme, self.action = theme, action
        self._contacts, self._contacts_named = contacts, contacts_named
        self._can_talk = can_talk
        self._cells: dict[Field, Cell] = {}
        # Numéro ou adresse tapés par la personne, et pour qui (vide : avant tout nom). Ils restent
        # sous un nom inconnu, mais un autre contact a les siens.
        self._by_hand: dict[str, tuple[str, str]] = {}
        # Champs qui ne servent qu'à certains moyens : le numéro, l'adresse, l'objet, le texte.
        self._only_for: list[tuple[QWidget, Sequence[Way | None]]] = []
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(_GAP_PX)
        if isinstance(action, Booking) and is_opened:
            self._build_agreed(action)
        elif isinstance(action, Booking):
            self._build_booking(action)
        elif isinstance(action, Message):
            self._build_message(action)
        elif isinstance(action, NewEvent):
            self._build_event(action)
        else:
            self._build_task(action)
        self._show_for_way()

    def mark(self, missing: Sequence[Field]) -> None:
        """Met en évidence ce qui manque ou ne va pas, et rien d'autre.

        Args:
            missing: Voir `missing_fields`.
        """
        for field, cell in self._cells.items():
            if field not in missing:
                cell.mark("")
            elif field in WRONG_NOTES and is_filled(self.action, field):
                cell.mark(tr(WRONG_NOTES[field]).format(n=MAX_PEOPLE))
            else:
                cell.mark(tr(TO_FILL))

    def _change(self, **changes: Any) -> None:
        # Seul le champ touché change : les autres gardent leur texte exact.
        self.action = replace(self.action, **changes)
        self._show_for_way()
        self.edited.emit()

    def _show_for_way(self) -> None:
        way = getattr(self.action, "way", None)
        for part, ways in self._only_for:
            part.setVisible(way in ways)
        if isinstance(self.action, Message):
            # Un appel a besoin d'un numéro. WhatsApp, lui, demande à qui écrire.
            hint = (
                "" if is_call(self.action) else tr("Facultatif : sinon, tu choisis dans WhatsApp")
            )
            self._phone.setPlaceholderText(hint)
            if self._can_talk:
                self._language.setVisible(is_led_by_iris(self.action))

    # ─── Une fiche de chaque sorte ────────────────────────────────────────────

    def _build_booking(self, booking: Booking) -> None:
        kind, is_table = booking.kind, booking.kind is BookingKind.TABLE
        if not is_table:
            self._add_text(tr(WHAT_NAMES[kind]), "what", booking.what, field=Field.WHAT)
        place = self._text("place", booking.place)
        city = self._text("city", booking.city)
        for box in (place, city):
            box.setPlaceholderText(tr("Facultatif"))
        self._add_row(
            (Cell(self._theme, tr(PLACE_NAMES[kind]), place), 2),
            (Cell(self._theme, tr("Ville"), city), 1),
        )
        people = make_text_field(self._theme, len(str(MAX_PEOPLE)))
        people.setValidator(QIntValidator(1, MAX_PEOPLE, people))
        people.setFixedWidth(_PEOPLE_WIDTH_PX)
        people.setText("" if booking.people is None else str(booking.people))
        people.textEdited.connect(lambda text: self._change(people=_people(text)))
        self._add_row(
            *self._moment_cells(booking),
            (self._known(Field.PEOPLE, Cell(self._theme, tr("Personnes"), people)), 0),
        )
        if is_table:
            wish = tr("Facultatif : en terrasse, une chaise haute…")
            self._add_text(tr(WHAT_NAMES[kind]), "what", booking.what, placeholder=wish)
        self._add_ways(tr("Comment réserver"), BOOKING_WAYS, booking.way)
        phone = self._line(booking.phone, lambda text: self._change(phone=_spoken_phone(text)))
        self._add_for_ways((Way.PHONE,), Field.PHONE, tr("Numéro de téléphone"), phone)
        self._add_email(booking.email)

    def _build_agreed(self, booking: Booking) -> None:
        """Ce que `as_agreed` garde encore : choisi sur la page, ou convenu au téléphone."""
        place = self._text("place", booking.place)
        place.setPlaceholderText(tr("Facultatif"))
        cells = [Cell(self._theme, tr(PLACE_NAMES[booking.kind]), place)]
        if booking.kind is BookingKind.CINEMA:
            film = self._text("what", booking.what)
            cells.insert(0, self._known(Field.WHAT, Cell(self._theme, tr("Film"), film)))
        self._add_row(*((cell, 1) for cell in cells))
        self._add_row(*self._moment_cells(booking))

    def _moment_cells(self, booking: Booking) -> tuple[tuple[Cell, int], ...]:
        usual = _USUAL_HOURS.get(booking.kind, _USUAL_HOUR)
        return (self._day_cell(booking.day), 0), (self._hour_cell(booking.time, usual), 0)

    def _build_message(self, message: Message) -> None:
        self._recipient = self._line(message.recipient, self._rename)
        if self._contacts:
            self._recipient.setCompleter(self._completer())
        self._recipient.setPlaceholderText(tr("Facultatif"))
        # Le numéro et l'adresse de la fiche sont ceux de la personne qu'elle nomme.
        self._own: Contact | None = None
        if message.phone or message.email:
            self._own = Contact(message.recipient, message.phone, message.email)
        if not message.recipient:
            # Sans nom, celui qu'on ajoute est le leur.
            given = {"phone": message.phone, "email": message.email}
            self._by_hand = {way: (text, "") for way, text in given.items() if text}
        self._recipient.editingFinished.connect(self._end_name)
        self._layout.addWidget(Cell(self._theme, tr("À qui"), self._recipient))
        self._proposed: Sequence[Contact] = ()
        self._proposals = QWidget()
        self._proposals.hide()
        self._layout.addWidget(self._proposals)
        self.edited.connect(self._propose)
        self._propose()
        self._add_ways(tr("Par quel moyen"), MESSAGE_WAYS, message.way)
        self._phone = self._line(
            message.phone, lambda text: self._type("phone", message_phone(text))
        )
        ways = (Way.WHATSAPP, Way.PHONE)
        self._add_for_ways(ways, Field.PHONE, tr("Numéro de téléphone"), self._phone)
        if self._can_talk:
            to_say = TextBox(self._theme, MAX_REQUEST_CHARS, message.to_say)
            to_say.setPlaceholderText(tr(TO_SAY_HINT))
            to_say.edited.connect(lambda written: self._change(to_say=on_one_line(written)))
            call = Cell(self._theme, tr("Quoi dire"), to_say)
            self._only_for.append((call, (Way.PHONE,)))
            self._layout.addWidget(call)
            chosen = message.language or translator.language
            language = Choice(self._theme, LANGUAGE_DISPLAY_NAMES, chosen)
            language.edited.connect(lambda code: self._change(language=code))
            self._language = Cell(self._theme, tr("Langue de l'appel"), language)
            self._layout.addWidget(self._language)
        self._email = self._add_email(message.email)
        self._email.setPlaceholderText(tr("Facultatif : sinon, tu choisis dans ton appli"))
        subject = Cell(self._theme, tr("Objet"), self._text("subject", message.subject))
        self._only_for.append((subject, (Way.EMAIL,)))
        self._layout.addWidget(subject)
        text = TextBox(self._theme, MAX_TEXT_CHARS, message.text, keeps_lines=True)
        text.edited.connect(lambda written: self._change(text=written))
        # Avant de choisir un moyen aussi : le message peut s'écrire en premier.
        written_ways = (None, *(way for way in MESSAGE_WAYS if way is not Way.PHONE))
        self._add_for_ways(written_ways, Field.TEXT, tr("Message"), text)

    def _build_event(self, event: NewEvent) -> None:
        self._add_text(tr("Titre"), "title", event.title, field=Field.WHAT)
        self._add_text(tr("Lieu"), "place", event.place, placeholder=tr("Facultatif"))
        choices = sorted({*_USUAL_LENGTHS_MIN, event.minutes})
        length = make_choice_button(
            self._theme,
            {str(minutes): length_text(minutes) for minutes in choices},
            str(event.minutes),
            lambda minutes: self._change(minutes=int(minutes)),
        )
        length.setMinimumHeight(FIELD_HEIGHT_PX)
        cell = Cell(self._theme, tr("Durée"), length)
        if event.time is None:
            cell.hide()
        self.edited.connect(lambda: cell.setVisible(is_filled(self.action, Field.TIME)))
        hour = self._hour_cell(event.time, _USUAL_HOUR, clear=tr("Toute la journée"))
        self._add_row((self._day_cell(event.day), 0), (hour, 0), (cell, 0))

    def _build_task(self, task: NewTask) -> None:
        self._add_text(tr("Titre"), "title", task.title, field=Field.WHAT)
        kinds = Choice(self._theme, {str(k): tr(name) for k, name in TASK_NAMES.items()}, task.kind)
        kinds.edited.connect(lambda kind: self._change(kind=TaskKind(kind)))
        due = DayField(self._theme, tr("Pour le"), task.due, clear=tr("Sans date"))
        due.edited.connect(lambda day: self._change(due=day))
        self._add_row(
            (self._known(Field.DAY, Cell(self._theme, tr("Pour le"), due)), 0),
            (Cell(self._theme, tr("Sorte"), kinds), 1),
        )

    # ─── Contacts ─────────────────────────────────────────────────────────────

    def _completer(self) -> QCompleter:
        theme, completer = self._theme, QCompleter([one.name for one in self._contacts], self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        if isinstance(popup := completer.popup(), QListView):
            # Sans cela, Qt mesure tous les noms à chaque fiche : 0,1 s pour cinq mille contacts.
            popup.setUniformItemSizes(True)
            # Marges : Qt n'en compte que six pixels en tout, et cacherait le dernier nom.
            popup.setStyleSheet(
                f"QAbstractItemView {{ background: {theme.bg_card}; color: {theme.slate_900};"
                f" border: 1px solid {theme.slate_200}; font-size: 13px; padding: 2px 4px; }}"
                f"QAbstractItemView::item:selected {{ background: {theme.slate_100};"
                f" color: {theme.slate_900}; }}{scrollbar_style(theme)}"
            )
        completer.activated.connect(self._pick)
        return completer

    def _propose(self) -> None:
        """Montre sous « À qui » les contacts que ce nom peut désigner, tant qu'aucun n'est choisi.

        Un prénom en désigne souvent plusieurs : Iris n'en choisit aucun, un clic le fait.
        """
        message, found = self.action, tuple[Contact, ...]()
        if isinstance(message, Message) and message.way is not Way.COPY:
            is_reached = message.phone or message.email
            found = () if is_reached else tuple(self._contacts_named(message.recipient))
        if found == self._proposed:
            return
        self._proposed = found
        self._proposals = swap_widget(self._layout, self._proposals, self._build_proposals(found))
        self._proposals.setVisible(bool(found))

    def _build_proposals(self, found: Sequence[Contact]) -> QWidget:
        theme, proposals = self._theme, QWidget()
        column = QVBoxLayout(proposals)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        column.addWidget(make_paragraph(tr(WHICH_ONE), theme.slate_600, size=12))
        for contact in found[:_MAX_PROPOSALS]:
            reach = contact.phone or contact.email
            text = f"{one_line(contact.name, _NAME_CHARS)} · {one_line(reach, _REACH_CHARS)}"
            # Qt souligne la lettre qui suit un « & » seul, et ne montre pas le signe.
            button = make_plain_button(theme, text.replace("&", "&&"))
            button.setAccessibleName(f"{contact.name} · {reach}")
            button.clicked.connect(lambda _=False, contact=contact: self._choose(contact))
            column.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        more = len(found) - _MAX_PROPOSALS
        if more > 0:
            text = tr(MORE_PEOPLE).format(n=more)
            column.addWidget(make_paragraph(text, theme.slate_600, size=12))
        return proposals

    def _choose(self, contact: Contact) -> None:
        """Cette personne, et pas une autre du même nom."""
        # Le bouton va disparaître : Qt donnerait le clavier au champ suivant.
        self._recipient.setFocus()
        self._pick(contact.name, contact)

    def _pick(self, name: str, contact: Contact | None = None) -> None:
        """Un contact choisi dans la liste remplace ce qui était rempli."""
        self._own = contact
        self._by_hand.clear()
        self._recipient.setText(name)
        self._rename(name)

    def _rename(self, name: str) -> None:
        """Le numéro suit le nom : resté d'un autre, il enverrait le message à sa place."""
        name, message = clean_line(name, MAX_SHORT_CHARS), self.action
        if not isinstance(message, Message):
            return
        known = _named(name, () if self._own is None else (self._own,))
        known = known or _named(name, self._contacts)
        phone, email = self._reach("phone", known), self._reach("email", known)
        if phone != message.phone:
            self._phone.setText(phone)
        if email != message.email:
            self._email.write(email)
        self._change(recipient=name, phone=phone, email=email)

    def _reach(self, way: str, known: Contact | None) -> str:
        """Le numéro ou l'adresse de ce contact, sauf si la personne en a tapé un pour lui."""
        typed, whom = self._by_hand.get(way, ("", ""))
        if known is None or (typed and whom in ("", known.name.casefold())):
            return typed
        return str(getattr(known, way))

    def _type(self, way: str, text: str) -> None:
        """Un numéro ou une adresse que la personne tape, ou efface."""
        if text:
            self._by_hand[way] = text, self._whom()
        else:
            self._by_hand.pop(way, None)
        self._change(**{way: text})

    def _end_name(self) -> None:
        """Le nom est écrit : ce qui était tapé avant lui est à cette personne."""
        for way, (text, whom) in self._by_hand.items():
            self._by_hand[way] = text, whom or self._whom()

    def _whom(self) -> str:
        return self.action.recipient.casefold() if isinstance(self.action, Message) else ""

    # ─── Morceaux ─────────────────────────────────────────────────────────────

    def _known(self, field: Field, cell: Cell) -> Cell:
        self._cells[field] = cell
        return cell

    def _text(self, name: str, text: str) -> TextBox:
        box = TextBox(self._theme, MAX_SHORT_CHARS, text)
        box.edited.connect(lambda written: self._change(**{name: on_one_line(written)}))
        return box

    def _add_text(
        self,
        label: str,
        name: str,
        text: str,
        *,
        field: Field | None = None,
        placeholder: str = "",
    ) -> None:
        box = self._text(name, text)
        box.setPlaceholderText(placeholder)
        cell = Cell(self._theme, label, box)
        self._layout.addWidget(cell if field is None else self._known(field, cell))

    def _line(self, text: str, on_edited: Callable[[str], None]) -> QLineEdit:
        line = make_text_field(self._theme, MAX_SHORT_CHARS)
        line.setText(text)
        # Sinon un long texte montre sa fin.
        line.setCursorPosition(0)
        line.textEdited.connect(on_edited)
        return line

    def _add_email(self, text: str) -> TextBox:
        box = TextBox(self._theme, MAX_SHORT_CHARS, text)
        box.edited.connect(lambda typed: self._type("email", message_email(typed)))
        self._add_for_ways((Way.EMAIL,), Field.EMAIL, tr("Adresse e-mail"), box)
        return box

    def _add_for_ways(
        self, ways: Sequence[Way | None], field: Field, label: str, widget: QWidget
    ) -> None:
        cell = self._known(field, Cell(self._theme, label, widget))
        self._only_for.append((cell, ways))
        self._layout.addWidget(cell)

    def _add_ways(self, label: str, ways: Sequence[Way], chosen: Way | None) -> None:
        choice = Choice(self._theme, {str(way): tr(WAY_NAMES[way]) for way in ways}, chosen)
        choice.edited.connect(lambda way: self._change(way=Way(way)))
        self._layout.addWidget(self._known(Field.WAY, Cell(self._theme, label, choice)))

    def _day_cell(self, day: date | None) -> Cell:
        field = DayField(self._theme, tr("Jour"), day)
        field.edited.connect(lambda chosen: self._change(day=chosen))
        return self._known(Field.DAY, Cell(self._theme, tr("Jour"), field))

    def _hour_cell(self, hour: time | None, usual: time, *, clear: str = "") -> Cell:
        field = HourField(self._theme, tr("Heure"), hour, usual, clear=clear)
        field.edited.connect(lambda chosen: self._change(time=chosen))
        return self._known(Field.TIME, Cell(self._theme, tr("Heure"), field))

    def _add_row(self, *cells: tuple[QWidget, int]) -> None:
        """Range des champs côte à côte, avec leur part de la largeur. Zéro : le minimum."""
        row = FitRow(_GAP_PX, [share for _cell, share in cells])
        for cell, _share in cells:
            row.addWidget(cell)
        self._layout.addLayout(row)


def _people(text: str) -> int | None:
    """Le nombre tapé, même trop grand : la fiche le dit, au lieu de l'oublier."""
    return int(text) if text.isdecimal() else None


def _spoken_phone(text: str) -> str:
    """Numéro à composer soi-même : il garde ses espaces, plus faciles à lire."""
    return on_one_line(text) if any(letter.isdecimal() for letter in text) else ""


def _named(name: str, contacts: Sequence[Contact]) -> Contact | None:
    """Le contact qui a ce nom entier. Aucun si deux l'ont : le message irait à l'autre."""
    wanted = name.casefold()
    found = [one for one in contacts if one.name.casefold() == wanted]
    return found[0] if len(found) == 1 else None
