"""Une fiche d'Autonomous Actions : la corriger, la confirmer, puis dire que c'est fait."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import shiboken6
from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.action_texts import booking_request, question_about, summary_of, title_of
from shared.actions import (
    Action,
    Booking,
    BookingKind,
    Message,
    NewEvent,
    NewTask,
    Step,
    StepProblem,
    StepStatus,
    Way,
    missing_fields,
)
from shared.i18n import tr
from shared.launcher.actions_controls import ActionsControls
from shared.launcher.actions_fields import breakable, make_main_button, make_plain_button
from shared.launcher.actions_form import ActionFields
from shared.launcher.fit_row import FitRow
from shared.launcher.widgets import (
    Card,
    fill_card,
    make_icon_badge,
    make_label,
    make_paragraph,
    style_frame,
    swap_widget,
)
from shared.ui_theme.theme import Theme

# Textes sources en français, à traduire avec `tr()` : le bouton, puis ce qui va se passer.
_CONFIRM = "Confirmer"
_IN_MAPS = (
    "Confirmer et ouvrir Google Maps",
    "Ouvre Google Maps dans ton navigateur. Tu réserves toi-même.",
)
_IN_SEARCH = (
    "Confirmer et ouvrir Google",
    "Ouvre une recherche Google dans ton navigateur. Tu réserves toi-même.",
)
_BY_PHONE = (
    "Confirmer et voir quoi dire",
    "Montre le numéro et ce qu'il faut dire. C'est toi qui appelles.",
)
_BOOK_BY_EMAIL = (
    "Confirmer et ouvrir l'e-mail",
    "Prépare la demande dans ton appli de mail. Tu appuies sur Envoyer.",
)
_IN_WHATSAPP = (
    "Confirmer et ouvrir WhatsApp",
    "Prépare le message dans WhatsApp. Tu appuies sur Envoyer.",
)
_IN_WHATSAPP_TO_SOMEONE = (
    "Confirmer et ouvrir WhatsApp",
    "Prépare le message dans WhatsApp. Tu choisis à qui l'envoyer, puis tu appuies sur Envoyer.",
)
_IN_EMAIL = (
    "Confirmer et ouvrir l'e-mail",
    "Prépare le message dans ton appli de mail. Tu appuies sur Envoyer.",
)
_IN_EMAIL_TO_SOMEONE = (
    "Confirmer et ouvrir l'e-mail",
    "Prépare le message dans ton appli de mail. Tu choisis à qui l'envoyer, puis tu appuies sur "
    "Envoyer.",
)
_TO_COPY = ("Confirmer et copier le texte", "Copie le message. Tu le colles où tu veux.")
_TO_AGENDA = (
    "Confirmer et ajouter à l'agenda",
    "Ajoute l'évènement à l'agenda d'Iris, et à ton compte en ligne s'il est relié.",
)
_TO_TASKS = ("Confirmer et noter la tâche", "Ajoute la tâche à « À faire ».")
OUTCOMES = (
    *(_IN_MAPS, _IN_SEARCH, _BY_PHONE, _BOOK_BY_EMAIL, _IN_WHATSAPP, _IN_WHATSAPP_TO_SOMEONE),
    *(_IN_EMAIL, _IN_EMAIL_TO_SOMEONE, _TO_COPY, _TO_AGENDA, _TO_TASKS),
)
_THEN_BOOKED = "Quand c'est réservé, dis-le ici : Iris le note dans ton agenda."
OPENED_TEXTS = {
    Way.ONLINE: "La page est ouverte dans ton navigateur.",
    Way.PHONE: "Appelle ce numéro.",
    Way.WHATSAPP: "Le message est prêt dans WhatsApp. Appuie sur Envoyer, puis dis-le ici.",
    Way.EMAIL: "Le message est prêt dans ton appli de mail. Appuie sur Envoyer, puis dis-le ici.",
}
_BOOKING_EMAIL_OPENED = "La demande est prête dans ton appli de mail. Appuie sur Envoyer."
_NOT_OPENED_DRAFT = (
    "Rien ne s'est ouvert : ce PC n'a pas trouvé d'appli pour ça. Choisis un autre moyen, ou "
    "réessaie."
)
_NOT_OPENED = (
    "Rien ne s'est ouvert : ce PC n'a pas trouvé d'appli pour ça. Essaie « Ouvrir à nouveau »."
)
_NOT_SAVED = (
    "Iris n'a pas pu l'enregistrer. Vérifie qu'il reste de la place sur ton disque, puis réessaie."
)
_REFUSED = "Rien n'a été fait : la fiche venait de changer. Relis-la, puis confirme à nouveau."
_TEXT_COPIED = "Texte trop long pour le lien : il est copié, colle-le."
_ONLY_HERE = "C'est dans l'agenda d'Iris, mais pas dans ton compte en ligne, qui n'a pas répondu."
_IN_AGENDA = "C'est dans ton agenda."
_IN_TASKS = "C'est dans « À faire »."
_COPIED = "Le message est copié. Colle-le où tu veux."
_SENT = "C'est envoyé."
CARD_TEXTS = (
    *(_CONFIRM, _THEN_BOOKED, _BOOKING_EMAIL_OPENED, _NOT_OPENED_DRAFT, _NOT_OPENED, _NOT_SAVED),
    *(_REFUSED, _TEXT_COPIED, _ONLY_HERE, _IN_AGENDA, _IN_TASKS, _COPIED, _SENT),
)


def outcome_of(action: Action) -> tuple[str, str]:
    """Le bouton qui confirme une fiche, et ce qui va se passer (textes sources en français).

    Args:
        action: La fiche. Un message sans moyen choisi n'a encore rien à annoncer.
    """
    if isinstance(action, NewEvent):
        return _TO_AGENDA
    if isinstance(action, NewTask):
        return _TO_TASKS
    if isinstance(action, Booking):
        if action.way is Way.ONLINE:
            return _IN_MAPS if action.kind is BookingKind.TABLE else _IN_SEARCH
        return _BY_PHONE if action.way is Way.PHONE else _BOOK_BY_EMAIL
    if action.way is Way.WHATSAPP:
        return _IN_WHATSAPP if action.phone else _IN_WHATSAPP_TO_SOMEONE
    if action.way is Way.EMAIL:
        return _IN_EMAIL if action.email else _IN_EMAIL_TO_SOMEONE
    return _TO_COPY if action.way is Way.COPY else (_CONFIRM, "")


class StepCard(QWidget):
    """Ne se reconstruit que si la fiche a changé autrement que par ce que la personne tape."""

    # Des boutons ont changé : l'ordre de la touche Tab est à refaire.
    rebuilt = Signal()

    def __init__(
        self, theme: Theme, actions: ActionsControls, step: Step, now: Callable[[], datetime]
    ) -> None:
        """Construit la carte.

        Args:
            theme: Thème actif.
            actions: Le module.
            step: La fiche.
            now: Moment présent.
        """
        super().__init__()
        self._theme, self._actions, self._step, self._now = theme, actions, step, now
        self._is_typing = self._is_refused = False
        self._fields: ActionFields | None = None
        # Reçoit le clavier quand le bouton choisi disparaît : la touche Tab repart d'ici.
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._content = QWidget()
        self._layout.addWidget(self._content)
        self._rebuild()

    def follow(self, step: Step) -> bool:
        """Montre où en est la fiche. Ce que la personne est en train de taper ne bouge pas.

        Args:
            step: La fiche, telle que le module la connaît.

        Returns:
            Vrai si la carte ne montre plus la même chose.
        """
        seen, self._step = self._step, step
        if step == seen or self._is_typing:
            return False
        is_same_draft = step.status is StepStatus.DRAFT and seen.status is StepStatus.DRAFT
        if is_same_draft and self._fields is not None and step.action == self._fields.action:
            self._show_draft()
            return False
        self._is_refused = False
        self._rebuild()
        return True

    def start_filling(self) -> None:
        """Met le clavier dans le premier champ."""
        if self._fields is not None:
            first = self._fields.findChildren(QWidget)
            next(part for part in first if part.focusPolicy() & Qt.FocusPolicy.TabFocus).setFocus()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Un double-clic compte pour un : le second tomberait sur le bouton qui prend la place."""
        if event.type() == QEvent.Type.MouseButtonDblClick:
            return True
        return super().eventFilter(watched, event)

    # ─── Construction ─────────────────────────────────────────────────────────

    def _rebuild(self) -> None:
        focused = QApplication.focusWidget()
        had_focus = focused is not None and self.isAncestorOf(focused)
        if self._fields is not None:
            # Quitter un champ peut encore le changer : la fiche affichée n'est plus celle-là.
            self._fields.blockSignals(True)
            self._fields = None
        theme, step = self._theme, self._step
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        column = fill_card(card, spacing=12)
        column.addLayout(self._build_head(step))
        if step.status is StepStatus.DRAFT:
            self._build_draft(column, step)
        elif step.status is StepStatus.OPENED:
            self._build_opened(column, step)
        self._content = swap_widget(self._layout, self._content, card)
        if step.status is StepStatus.DRAFT:
            self._show_draft()
        if had_focus:
            self.setFocus()
        self.rebuilt.emit()

    def _build_head(self, step: Step) -> QHBoxLayout:
        theme, is_done = self._theme, step.status is StepStatus.DONE
        row = QHBoxLayout()
        row.setSpacing(12)
        accent = theme.green_dark if is_done else theme.teal
        tint = theme.green_surface if is_done else theme.teal_tint_active
        if is_done:
            badge: QLabel = make_label("✓", color=accent, size=16, bold=True)
            badge.setFixedSize(34, 34)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setStyleSheet(f"color: {accent}; background-color: {tint}; border-radius: 9px;")
        else:
            icon = _icon_of(step.action)
            badge = make_icon_badge(icon, accent=accent, tint=tint, box_size=34, icon_size=18)
        row.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self._title = make_paragraph("", theme.slate_900, size=15, bold=True)
        self._summary = make_paragraph("", theme.slate_600)
        texts.addWidget(self._title)
        texts.addWidget(self._summary)
        self._show_head(step.action)
        if step.status is StepStatus.WORKING:
            texts.addWidget(make_paragraph(tr("Iris l'ajoute à ton agenda…"), theme.teal))
        elif is_done:
            texts.addWidget(make_paragraph(tr(_done_text(step)), theme.slate_600))
        row.addLayout(texts, 1)
        if is_done:
            if isinstance(step.action, Message) and step.action.way is Way.COPY:
                # Copier autre chose l'aurait effacé, et la carte ne montre plus son texte.
                again = self._button(tr("Copier à nouveau"), self._open_again)
                row.addWidget(again, 0, Qt.AlignmentFlag.AlignTop)
            hide = self._button(tr("Masquer"), self._drop)
            row.addWidget(hide, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _show_head(self, action: Action) -> None:
        title, summary = title_of(action), summary_of(action)
        self.setAccessibleName(title)
        self._title.setText(breakable(title))
        self._summary.setText(summary)
        self._summary.setVisible(bool(summary))

    # ─── À confirmer ──────────────────────────────────────────────────────────

    def _build_draft(self, column: QVBoxLayout, step: Step) -> None:
        theme = self._theme
        self._fields = ActionFields(theme, step.action, self._actions.contacts)
        self._fields.edited.connect(self._on_edited)
        column.addWidget(self._fields)
        self._question = make_paragraph("", theme.amber_dark, bold=True)
        self._trouble = make_paragraph("", theme.red)
        self._outcome = make_paragraph("", theme.slate_600)
        for label in (self._question, self._trouble, self._outcome):
            label.hide()
            column.addWidget(label)
        self._confirm_button = self._button("", self._confirm, is_main=True)
        self._drop_button = self._button(tr("Retirer"), self._drop)
        column.addLayout(_buttons_row(self._confirm_button, self._drop_button))

    def _show_draft(self) -> None:
        """Remet à jour tout ce qui dépend des champs, sans y toucher."""
        if self._fields is None:
            return
        action = self._fields.action
        missing = missing_fields(action, self._now())
        self._show_head(action)
        self._fields.mark(missing)
        button, outcome = outcome_of(action)
        # S'il manque quelque chose, le dire suffit.
        trouble = _REFUSED if self._is_refused and not missing else _trouble_of(self._step)
        for label, text in (
            (self._question, question_about(action, missing)),
            (self._trouble, tr(trouble)),
            (self._outcome, tr(outcome)),
        ):
            label.setText(text)
            label.setVisible(bool(text))
        self._confirm_button.setText(tr(button))
        self._confirm_button.setEnabled(not missing)
        for part in (self._confirm_button, self._drop_button):
            part.setAccessibleName(f"{part.text()} : {title_of(action)}")

    def _on_edited(self) -> None:
        if self._fields is None:
            return
        self._is_refused = False
        # Le module prévient aussitôt qu'une fiche a changé : c'est ce qui est déjà affiché.
        self._is_typing = True
        try:
            self._actions.change(self._step.id, self._fields.action)
        finally:
            self._is_typing = False
        if shiboken6.isValid(self):
            self._show_draft()

    def _confirm(self) -> None:
        if self._fields is None:
            return
        is_agreed = self._actions.confirm(self._step.id, self._fields.action)
        # Le module a pu fermer l'écran entre-temps.
        if is_agreed or not shiboken6.isValid(self) or self._step.status is not StepStatus.DRAFT:
            return
        self._is_refused = True
        # La fiche du module, et non celle d'avant : c'est elle qu'il faut relire.
        self._rebuild()

    # ─── À finir soi-même ─────────────────────────────────────────────────────

    def _build_opened(self, column: QVBoxLayout, step: Step) -> None:
        theme, action = self._theme, step.action
        is_call = isinstance(action, Booking) and action.way is Way.PHONE
        if isinstance(action, Booking) and is_call:
            number = make_paragraph(breakable(action.phone), theme.slate_900, size=26, bold=True)
            number.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            column.addWidget(number)
            column.addWidget(self._build_speech(action))
        trouble = _trouble_of(step)
        if trouble:
            column.addWidget(make_paragraph(tr(trouble), theme.red))
        is_open = step.problem is not StepProblem.NOT_OPENED
        if is_open:
            column.addWidget(make_paragraph(_opened_text(action), theme.slate_600))
        if step.is_text_copied:
            column.addWidget(make_paragraph(tr(_TEXT_COPIED), theme.amber_dark, bold=True))
        finish_text = tr("C'est réservé") if isinstance(action, Booking) else tr("C'est envoyé")
        buttons = [self._button(finish_text, self._finish, is_main=is_open)]
        if not is_call:
            again = self._button(tr("Ouvrir à nouveau"), self._open_again, is_main=not is_open)
            # Rien ne s'est ouvert : c'est la première chose à refaire.
            buttons.insert(1 if is_open else 0, again)
        buttons.append(self._button(tr("Retirer"), self._drop))
        column.addLayout(_buttons_row(*buttons))

    def _build_speech(self, booking: Booking) -> QWidget:
        """Ce qu'il faut dire au téléphone."""
        theme, box = self._theme, QWidget()
        style_frame(box, "ui-speech", f"background-color: {theme.slate_50}; border-radius: 9px;")
        column = QVBoxLayout(box)
        column.setContentsMargins(14, 12, 14, 12)
        column.setSpacing(4)
        column.addWidget(make_label(tr("À dire"), color=theme.slate_500, size=11, bold=True))
        speech = make_paragraph(
            breakable(booking_request(booking, self._actions.booking_name)),
            theme.slate_900,
            size=14,
        )
        speech.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        column.addWidget(speech)
        return box

    # ─── Boutons ──────────────────────────────────────────────────────────────

    def _button(
        self, text: str, on_click: Callable[[], None], *, is_main: bool = False
    ) -> QPushButton:
        button = (make_main_button if is_main else make_plain_button)(self._theme, text)
        button.setAccessibleName(f"{text} : {title_of(self._step.action)}")
        button.installEventFilter(self)
        button.clicked.connect(lambda: on_click())
        return button

    def _open_again(self) -> None:
        self._actions.open_again(self._step.id)

    def _finish(self) -> None:
        self._actions.finish(self._step.id)

    def _drop(self) -> None:
        self._actions.drop(self._step.id)


def _buttons_row(*buttons: QPushButton) -> FitRow:
    """Boutons côte à côte, puis l'un sous l'autre quand la place manque."""
    row = FitRow(8, [*([0] * len(buttons)), 1])
    for button in buttons:
        row.addWidget(button)
    row.addWidget(QWidget())
    return row


def _icon_of(action: Action) -> str:
    if isinstance(action, Message):
        return "email"
    if isinstance(action, NewTask):
        return "todo"
    if isinstance(action, Booking) and action.way is Way.PHONE:
        return "call"
    return "meeting"


def _trouble_of(step: Step) -> str:
    """Pourquoi rien n'a abouti (texte source en français), vide si tout va bien."""
    if step.problem is StepProblem.NOT_SAVED:
        return _NOT_SAVED
    if step.problem is StepProblem.NOT_OPENED:
        return _NOT_OPENED_DRAFT if step.status is StepStatus.DRAFT else _NOT_OPENED
    return ""


def _opened_text(action: Action) -> str:
    """Ce qu'il reste à faire, déjà traduit."""
    if isinstance(action, Booking):
        is_email = action.way is Way.EMAIL
        opened = _BOOKING_EMAIL_OPENED if is_email else OPENED_TEXTS[action.way]
        return f"{tr(opened)} {tr(_THEN_BOOKED)}"
    if isinstance(action, Message) and action.way in OPENED_TEXTS:
        return tr(OPENED_TEXTS[action.way])
    return ""


def _done_text(step: Step) -> str:
    """Où est maintenant une action terminée (texte source en français)."""
    if step.problem is not None:
        return _trouble_of(step)
    if isinstance(step.action, NewTask):
        return _IN_TASKS
    if isinstance(step.action, Message):
        return _COPIED if step.action.way is Way.COPY else _SENT
    return _ONLY_HERE if step.is_only_on_this_pc else _IN_AGENDA
