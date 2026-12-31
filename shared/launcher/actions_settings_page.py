"""Onglet « Réglages » d'Autonomous Actions : accords, nom des réservations et contacts."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from shared.actions import MAX_CONTACTS, MAX_SHORT_CHARS, Contact
from shared.clean_text import clean_line
from shared.email_address import is_email
from shared.i18n import tr
from shared.launcher.actions_accounts_card import ContactAccountsCard
from shared.launcher.actions_ask_page import ACTIONS_AI_DESCRIPTION, ACTIONS_AI_TITLE
from shared.launcher.actions_controls import ActionsControls, VoiceState, WakeState
from shared.launcher.actions_fields import (
    Cell,
    breakable,
    make_main_button,
    make_plain_button,
    message_email,
    message_phone,
    number_text,
)
from shared.launcher.actions_voice_zone import VOICE_TEXTS
from shared.launcher.confirm_dialog import confirm
from shared.launcher.fit_row import FitRow
from shared.launcher.holdings_form import REFUSED
from shared.launcher.module_screen import build_ai_consent_row, build_enabled_toggle, make_toggle
from shared.launcher.widgets import (
    Card,
    ToggleSwitch,
    build_message_card,
    build_settings_row,
    build_settings_section,
    fill_card,
    make_label,
    make_line,
    make_paragraph,
    make_text_field,
    scroll_to,
    swap_widget,
)
from shared.phone_number import is_international
from shared.plain_text import plain
from shared.ui_theme.theme import Theme

_GAP_PX = 16
_NAME_WIDTH_PX = 240
# Chaque ligne coûte une dizaine de millisecondes : deux mille figeaient la fenêtre trente secondes.
MAX_ROWS = 20
# Noms de marque : ils ne se traduisent pas.
_ACCOUNTS = {"google": "Google", "icloud": "iCloud"}

# Textes sources en français, à traduire avec `tr()`.
NO_NAME = "Écris son nom."
NO_WAY = "Ajoute un numéro ou une adresse e-mail."
BAD_PHONE = "Vérifie le numéro : il commence par l'indicatif du pays, comme +33 6 12 34 56 78."
BAD_EMAIL = "Vérifie l'adresse e-mail, comme prenom@exemple.fr."
KNOWN_NAME = "Ce nom est déjà dans tes contacts. Modifie-le, ou choisis-en un autre."
FULL = "Iris garde {n} contacts au plus. Retire d'abord une personne à qui tu n'écris plus."
NO_CONTACT = "Aucun contact. Ajoute les personnes à qui tu écris souvent."
NOT_OPENED = "Tes contacts ne s'ouvrent pas pour l'instant."
TOTAL = "Contacts : {n}."
FOUND = "Trouvés : {n} sur {total}."
NOT_FOUND = "Personne ne correspond à ta recherche."
FIRST_ONES = "Les {shown} premiers sont affichés : cherche les autres par leur nom."
HANDS_FREE_TITLE = "Appeler en disant « Hi Iris »"
HANDS_FREE_CALLS = (
    "Dis « Hi Iris, appelle Martial » : si Martial est dans tes contacts, l'appel part sans un "
    "clic. Dis « stop » pour l'arrêter."
)
# macOS et Linux : seule l'appli du système peut lancer l'appel.
HANDS_FREE_OPENS = (
    "Dis « Hi Iris, appelle Martial » : si Martial est dans tes contacts, ton appli d'appels "
    "s'ouvre avec son numéro, et tu valides."
)
HANDS_FREE_MICROPHONE = (
    "Le micro reste ouvert tant que c'est allumé. Ce qu'Iris entend n'est ni enregistré ni "
    "envoyé. Prend environ 1 Go de mémoire."
)
# Ce qui s'ajoute au texte, selon l'état de l'écoute.
WAKE_TEXTS = {
    WakeState.OFF: "",
    WakeState.NO_EAR: "Télécharge d'abord l'oreille d'Iris, dans l'onglet « Demander ».",
    WakeState.STARTING: "Iris se prépare à t'écouter…",
    WakeState.LISTENING: "Iris t'écoute.",
    WakeState.NO_MICROPHONE: VOICE_TEXTS[VoiceState.NO_MICROPHONE],
    WakeState.FAILED: "Ça n'a pas marché. Éteins ce réglage, puis rallume-le.",
}
STILL_BROKEN = (
    "Le coffre à mots de passe ne répond toujours pas. Redémarre ton ordinateur, puis réessaie."
)


class SettingsPage(QWidget):
    """Chaque changement s'enregistre tout de suite."""

    def __init__(self, theme: Theme, actions: ActionsControls) -> None:
        """Construit la page.

        Args:
            theme: Thème actif.
            actions: Le module.
        """
        super().__init__()
        self._theme, self._actions = theme, actions
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(_GAP_PX)
        self._broken = self._build_broken()
        self._general_shown = self._general_state()
        self._general = self._build_general()
        self._name = self._build_name_field()
        self._name_refused = make_paragraph(tr(REFUSED), theme.red)
        self._name_refused.hide()
        self._contacts = _ContactsCard(theme, actions)
        name_row = build_settings_row(
            theme,
            tr("Nom pour les réservations"),
            tr("Donné quand tu réserves, et quand Iris téléphone à ta place."),
            self._name,
        )
        self._layout.addWidget(self._broken)
        self._layout.addWidget(self._general)
        self._layout.addWidget(build_settings_section(theme, tr("Réservations"), [name_row]))
        self._layout.addWidget(self._name_refused)
        if actions.accounts is not None:
            self._layout.addWidget(ContactAccountsCard(theme, actions.accounts))
        self._layout.addWidget(self._contacts)
        self._refresh()
        actions.changed.connect(self._refresh)
        if actions.hands_free is not None:
            actions.hands_free.changed.connect(self._refresh)

    def hideEvent(self, event: QHideEvent) -> None:
        """Garde le nom, même si la personne quitte la page sans quitter le champ."""
        super().hideEvent(event)
        self._save_name()

    def _refresh(self) -> None:
        self._broken.setVisible(self._actions.is_memory_broken)
        if self._general_state() != self._general_shown:
            self._general_shown = self._general_state()
            self._general = swap_widget(self._layout, self._general, self._build_general())
        if not self._name.isModified() and self._name.text() != self._actions.booking_name:
            self._name.setText(self._actions.booking_name)
        self._contacts.follow()

    # ─── Rien ne se retient ───────────────────────────────────────────────────

    def _build_broken(self) -> QWidget:
        theme = self._theme
        start = make_plain_button(theme, tr("Repartir à zéro"))
        start.clicked.connect(self._start_over)
        card = build_message_card(
            theme,
            tr("Rien ne peut être retenu"),
            tr(
                "Le coffre à mots de passe de ce PC ne répond pas. Tes contacts, ton nom et ton "
                "historique ne sont ni lus ni enregistrés. Redémarre ton ordinateur : rien n'a "
                "été effacé."
            ),
            start,
        )
        self._still_broken = make_paragraph(tr(STILL_BROKEN), theme.red)
        self._still_broken.hide()
        if (column := card.layout()) is not None:
            column.addWidget(self._still_broken)
        return card

    def _start_over(self) -> None:
        is_agreed = confirm(
            self,
            tr("Repartir à zéro ?"),
            tr(
                "L'ancien fichier sera mis de côté, pas effacé. Mais sans sa clé, il restera sans "
                "doute illisible : il faudra entrer ton nom et tes contacts à nouveau, et "
                "l'historique repart de zéro."
            ),
            tr("Repartir à zéro"),
            is_final=True,
        )
        if is_agreed:
            is_new = self._actions.start_memory_over()
            # Faux aussi quand l'ancien carnet s'est ouvert entre-temps : tout est revenu.
            self._still_broken.setVisible(not is_new and self._actions.is_memory_broken)

    # ─── Accords ──────────────────────────────────────────────────────────────

    def _general_state(self) -> tuple[object, ...]:
        actions, voice = self._actions, self._actions.voice
        can_speak = voice is not None and voice.can_speak
        speaks = voice is not None and voice.speaks
        listening = actions.hands_free
        wake = None if listening is None else (listening.is_on, listening.state)
        return actions.status, actions.ai_consent_granted, can_speak, speaks, wake

    def _build_general(self) -> QWidget:
        theme, actions, voice = self._theme, self._actions, self._actions.voice
        rows = [
            build_settings_row(
                theme,
                tr("Module activé"),
                tr("Éteint, il ne prépare plus rien."),
                build_enabled_toggle(theme, actions, lambda: None),
            ),
            build_ai_consent_row(
                theme,
                actions,
                title=ACTIONS_AI_TITLE,
                description=ACTIONS_AI_DESCRIPTION,
                on_changed=lambda: None,
            ),
        ]
        names = [tr("Module activé"), tr(ACTIONS_AI_TITLE)]
        if voice is not None and voice.can_speak:
            title = tr("Lire ses réponses à voix haute")
            text = tr("Iris dit ce qui manque pour finir une fiche, et quand tout est prêt.")
            toggle = make_toggle(theme, voice.speaks, voice.set_speaks)
            rows.append(build_settings_row(theme, title, text, toggle))
            names.append(title)
        if (listening := actions.hands_free) is not None:
            what = HANDS_FREE_CALLS if listening.is_direct else HANDS_FREE_OPENS
            parts = (what, HANDS_FREE_MICROPHONE, WAKE_TEXTS[listening.state])
            told = " ".join(tr(part) for part in parts if part)
            toggle = make_toggle(theme, listening.is_on, listening.set_on)
            rows.append(build_settings_row(theme, tr(HANDS_FREE_TITLE), told, toggle))
            names.append(tr(HANDS_FREE_TITLE))
        for row, name in zip(rows, names, strict=True):
            for switch in row.findChildren(ToggleSwitch):
                switch.setAccessibleName(name)
        return build_settings_section(theme, tr("Général"), rows)

    # ─── Nom des réservations ─────────────────────────────────────────────────

    def _build_name_field(self) -> QLineEdit:
        field = make_text_field(self._theme, MAX_SHORT_CHARS)
        field.setFixedWidth(_NAME_WIDTH_PX)
        field.setPlaceholderText(tr("Ton nom"))
        field.setAccessibleName(tr("Nom pour les réservations"))
        field.setText(self._actions.booking_name)
        field.editingFinished.connect(self._save_name)
        return field

    def _save_name(self) -> None:
        name = clean_line(self._name.text(), MAX_SHORT_CHARS)
        is_kept = name == self._actions.booking_name or self._actions.set_booking_name(name)
        self._name_refused.setVisible(not is_kept)
        if is_kept:
            # Refusé, ce qui est tapé reste dans le champ.
            self._name.setText(self._actions.booking_name)


class _ContactsCard(Card):
    """Les personnes à qui écrire, et le formulaire qui en ajoute ou en corrige une."""

    def __init__(self, theme: Theme, actions: ActionsControls) -> None:
        super().__init__(bg=theme.bg_card, border=theme.border_card, shadow=False)
        self._theme, self._actions = theme, actions
        self._layout = fill_card(self, spacing=12)
        head = QHBoxLayout()
        head.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(make_paragraph(tr("Contacts"), theme.slate_900, size=15, bold=True))
        about = tr("Chiffrés sur ce PC. Cette liste ne part jamais à l'IA.")
        texts.addWidget(make_paragraph(about, theme.slate_500, size=12))
        head.addLayout(texts, 1)
        add = make_plain_button(theme, tr("Ajouter un contact"))
        add.clicked.connect(lambda: self._open_form(None))
        head.addWidget(add)
        self._layout.addLayout(head)
        self._form = QWidget()
        self._layout.addWidget(self._form)
        self._form.hide()
        self._refused = make_paragraph(tr(REFUSED), theme.red)
        self._refused.hide()
        self._layout.addWidget(self._refused)
        self._search = make_text_field(theme, MAX_SHORT_CHARS)
        self._search.setPlaceholderText(tr("Chercher un contact"))
        self._search.setAccessibleName(tr("Chercher un contact"))
        self._search.textChanged.connect(self._show)
        self._layout.addWidget(self._search)
        self._told = make_paragraph("", theme.slate_600)
        self._layout.addWidget(self._told)
        self._rows: list[_ContactRow] = []
        # Ce qui se cherche de chacun, calculé à la première recherche.
        self._words: list[str] = []
        self._shown = self._state()
        self._show()

    def follow(self) -> None:
        """Remet la liste à jour. Le formulaire ouvert ne bouge pas."""
        if self._state() != self._shown:
            self._shown, self._words = self._state(), []
            self._show()

    def _state(self) -> tuple[tuple[Contact, ...], bool]:
        return self._actions.contacts, self._actions.is_memory_broken

    def _show(self) -> None:
        """Montre les premiers contacts cherchés. Une ligne coûte cher à créer : elle resservira."""
        found = self._found()
        shown = found[:MAX_ROWS]
        while len(self._rows) < len(shown):
            row = _ContactRow(self._theme, self._open_form, self._forget)
            self._layout.addWidget(row)
            self._rows.append(row)
        for index, row in enumerate(self._rows):
            row.show_contact(shown[index] if index < len(shown) else None)
        self._told.setText(self._told_about(found))
        self._search.setVisible(bool(self._shown[0]))

    def _found(self) -> Sequence[Contact]:
        contacts, _ = self._shown
        wanted = plain(self._search.text()).split()
        if not wanted:
            return contacts
        if not self._words:
            self._words = [plain(f"{one.name} {one.phone} {one.email}") for one in contacts]
        pairs = zip(contacts, self._words, strict=True)
        return [one for one, words in pairs if all(word in words for word in wanted)]

    def _told_about(self, found: Sequence[Contact]) -> str:
        """Combien il y en a, et ce qui n'est pas affiché. Déjà traduit."""
        contacts, is_broken = self._shown
        if not contacts:
            return tr(NOT_OPENED if is_broken else NO_CONTACT)
        text = TOTAL if len(found) == len(contacts) else FOUND if found else NOT_FOUND
        n, total = number_text(len(found)), number_text(len(contacts))
        told = tr(text).format(n=n, total=total)
        if len(found) <= MAX_ROWS:
            return told
        return f"{told} {tr(FIRST_ONES).format(shown=MAX_ROWS)}"

    def _open_form(self, contact: Contact | None) -> None:
        form = _ContactForm(self._theme, self._actions, contact)
        form.closed.connect(self._close_form)
        self._form = swap_widget(self._layout, self._form, form)
        form.start_writing()
        # Le formulaire est en haut de la liste, peut-être hors de l'écran.
        scroll_to(form)

    def _close_form(self) -> None:
        self._form = swap_widget(self._layout, self._form, QWidget())
        self._form.hide()

    def _forget(self, contact: Contact) -> None:
        question = tr("Retirer {name} de tes contacts ? Son numéro et son adresse seront effacés.")
        is_agreed = confirm(
            self,
            tr("Retirer un contact"),
            question.format(name=breakable(contact.name)),
            tr("Retirer"),
            is_final=True,
        )
        if is_agreed:
            self._refused.setVisible(not self._actions.forget_contact(contact.name))


class _ContactRow(QWidget):
    """Une personne de la liste, sous un trait."""

    def __init__(
        self, theme: Theme, on_edit: Callable[[Contact], None], on_forget: Callable[[Contact], None]
    ) -> None:
        super().__init__()
        self._contact = Contact("")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        column.addWidget(make_line(theme))
        row = QHBoxLayout()
        row.setSpacing(8)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self._name = make_paragraph("", theme.slate_900, bold=True)
        self._ways = make_paragraph("", theme.slate_600, size=12)
        texts.addWidget(self._name)
        texts.addWidget(self._ways)
        row.addLayout(texts, 1)
        self._account = make_label("", color=theme.slate_500, size=12, bold=True)
        row.addWidget(self._account)
        self._buttons = []
        for text, on_click in ((tr("Modifier"), on_edit), (tr("Retirer"), on_forget)):
            button = make_plain_button(theme, text)
            button.clicked.connect(lambda _=False, act=on_click: act(self._contact))
            row.addWidget(button)
            self._buttons.append(button)
        column.addLayout(row)

    def show_contact(self, contact: Contact | None) -> None:
        """Montre cette personne à la place de l'autre. `None` : la ligne disparaît."""
        # Celui d'un compte reviendrait à la lecture suivante : il se change dans ce compte.
        is_editable = contact is not None and not contact.source
        focused = self.focusWidget()
        if not is_editable and focused is not None:
            # Sinon Qt passe au bouton suivant, et fait défiler la page jusqu'à lui.
            focused.clearFocus()
        self.setVisible(contact is not None)
        if contact is None or contact == self._contact:
            return
        self._contact = contact
        self._account.setText(_ACCOUNTS.get(contact.source, contact.source))
        self._account.setVisible(not is_editable)
        self._name.setText(breakable(contact.name))
        self._ways.setText(breakable(" · ".join(filter(None, (contact.phone, contact.email)))))
        for button in self._buttons:
            button.setAccessibleName(f"{button.text()} : {contact.name}")
            button.setVisible(is_editable)


class _ContactForm(QWidget):
    """Ajoute un contact, ou en corrige un."""

    closed = Signal()

    def __init__(self, theme: Theme, actions: ActionsControls, contact: Contact | None) -> None:
        super().__init__()
        self._actions, self._old = actions, contact
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        self._name, self._phone, self._email = (
            make_text_field(theme, MAX_SHORT_CHARS) for _ in range(3)
        )
        shown = contact or Contact("")
        row = FitRow(12)
        for name, field, text, example in (
            (tr("Nom"), self._name, shown.name, ""),
            (tr("Numéro de téléphone"), self._phone, shown.phone, "+33 6 12 34 56 78"),
            (tr("Adresse e-mail"), self._email, shown.email, tr("prenom@exemple.fr")),
        ):
            field.setText(text)
            field.setCursorPosition(0)
            field.setPlaceholderText(example)
            field.returnPressed.connect(self._save)
            row.addWidget(Cell(theme, name, field))
        column.addLayout(row)
        self._problem = make_paragraph("", theme.red)
        self._problem.hide()
        column.addWidget(self._problem)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        save = make_main_button(theme, tr("Enregistrer"))
        save.clicked.connect(self._save)
        cancel = make_plain_button(theme, tr("Annuler"))
        cancel.clicked.connect(lambda: self.closed.emit())
        buttons.addWidget(save)
        buttons.addWidget(cancel)
        buttons.addStretch(1)
        column.addLayout(buttons)

    def start_writing(self) -> None:
        """Met le clavier dans le premier champ."""
        self._name.setFocus()

    def _save(self) -> None:
        wanted = Contact(
            # Un signe invisible, collé avec lui, ferait un autre « Thomas » à l'œil pareil.
            clean_line(self._name.text(), MAX_SHORT_CHARS),
            message_phone(self._phone.text()),
            message_email(self._email.text()),
        )
        problem = self._problem_with(wanted) or self._keep(wanted)
        self._problem.setText(tr(problem).format(n=number_text(MAX_CONTACTS)))
        self._problem.setVisible(bool(problem))
        if not problem:
            self.closed.emit()

    def _keep(self, wanted: Contact) -> str:
        """Enregistre. Dit ce qui l'en empêche (texte source en français), vide si tout va bien."""
        old_name = "" if self._old is None else self._old.name
        if self._actions.keep_contact(wanted, old_name):
            return ""
        written = [one for one in self._actions.contacts if not one.source]
        is_full = self._old is None and len(written) >= MAX_CONTACTS
        return FULL if is_full else REFUSED

    def _problem_with(self, wanted: Contact) -> str:
        """Ce qui empêche d'enregistrer (texte source en français), vide si tout va bien."""
        if not wanted.name:
            return NO_NAME
        old = "" if self._old is None else self._old.name.casefold()
        # Le même nom dans un compte n'empêche rien : c'est ainsi qu'on corrige son numéro.
        written = {one.name.casefold() for one in self._actions.contacts if not one.source}
        others = written - {old}
        if wanted.name.casefold() in others:
            return KNOWN_NAME
        if not wanted.phone and not wanted.email:
            return NO_WAY
        if wanted.phone and not is_international(wanted.phone):
            return BAD_PHONE
        return BAD_EMAIL if wanted.email and not is_email(wanted.email) else ""
