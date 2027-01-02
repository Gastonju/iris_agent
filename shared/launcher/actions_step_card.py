"""Une fiche d'Autonomous Actions : la corriger, la confirmer, puis dire que c'est fait."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime

import shiboken6
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.action_texts import (
    CALL_PROBLEMS,
    booking_request,
    question_about,
    summary_of,
    title_of,
)
from shared.actions import (
    Action,
    Booking,
    BookingKind,
    Field,
    Message,
    NewEvent,
    NewTask,
    Step,
    StepProblem,
    StepStatus,
    Way,
    is_call,
    is_correctable,
    is_filled,
    is_led_by_iris,
    missing_fields,
)
from shared.i18n import tr
from shared.launcher.actions_controls import ActionsControls, TalkNeed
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
from shared.phone_number import to_dial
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
# Le texte est dans l'adresse de la page : il est chez WhatsApp dès le clic, et pas à l'envoi.
_IN_WHATSAPP = (
    "Confirmer et ouvrir WhatsApp",
    "Ouvre wa.me, le site de WhatsApp, avec ton message déjà écrit. Tu appuies sur Envoyer.",
)
_IN_WHATSAPP_TO_SOMEONE = (
    "Confirmer et ouvrir WhatsApp",
    "Ouvre wa.me, le site de WhatsApp, avec ton message déjà écrit. Tu choisis à qui l'envoyer, "
    "puis tu appuies sur Envoyer.",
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
_TO_CALL = (
    "Confirmer et appeler",
    "Appelle avec ton téléphone, par l'appli d'appels de ton PC, comme « Mobile connecté » sous "
    "Windows. C'est toi qui parles.",
)
_IRIS_CALLS = (
    "Confirmer : Iris appelle",
    "Iris appelle avec ton téléphone, dit ton nom et que c'est une IA, puis parle à ta place. Ce "
    "qu'elle entend est transformé en texte sur ton PC, puis envoyé à l'IA (Groq). L'appel n'est "
    "pas enregistré. Tu peux reprendre la main à tout moment.",
)
_TO_COPY = ("Confirmer et copier le texte", "Copie le message. Tu le colles où tu veux.")
_TO_AGENDA = (
    "Confirmer et ajouter à l'agenda",
    "Ajoute l'évènement à l'agenda d'Iris, et à ton compte en ligne s'il est relié.",
)
_TO_TASKS = ("Confirmer et noter la tâche", "Ajoute la tâche à « À faire ».")
_TO_TASKS_AND_ACCOUNT = (
    "Confirmer et noter la tâche",
    "Ajoute la tâche à « À faire », et à ton agenda en ligne s'il est relié.",
)
OUTCOMES = (
    *(_IN_MAPS, _IN_SEARCH, _BY_PHONE, _BOOK_BY_EMAIL, _IN_WHATSAPP, _IN_WHATSAPP_TO_SOMEONE),
    *(_IN_EMAIL, _IN_EMAIL_TO_SOMEONE, _TO_CALL, _IRIS_CALLS, _TO_COPY),
    *(_TO_AGENDA, _TO_TASKS, _TO_TASKS_AND_ACCOUNT),
)
OPENED_TEXTS = {
    Way.ONLINE: "La page est ouverte dans ton navigateur.",
    Way.PHONE: "Appelle ce numéro.",
    Way.WHATSAPP: "Le message est prêt dans WhatsApp. Appuie sur Envoyer.",
    Way.EMAIL: "Le message est prêt dans ton appli de mail. Appuie sur Envoyer.",
}
_BOOKING_EMAIL_OPENED = "La demande est prête dans ton appli de mail. Appuie sur Envoyer."
_CALL_OPENED = (
    "Ton appli d'appels s'ouvre et l'appel part. Si rien ne vient, appuie sur « Appeler », ou "
    "compose le numéro sur ton téléphone."
)
_TEXT_COPIED = (
    "C'est ouvert, mais ton texte est trop long pour y être déjà : Iris l'a copié. Colle-le, puis "
    "appuie sur Envoyer."
)
_TEXT_TO_COPY = (
    "Ton texte est trop long pour y être mis d'avance : Iris le copie. Tu le colles, puis tu "
    "appuies sur Envoyer."
)
_THEN_BOOKED = (
    "Quand c'est réservé, complète ou corrige la fiche, puis clique sur « C'est réservé » : Iris "
    "le note dans ton agenda."
)
_THEN_SENT = "Ensuite, clique ici sur « C'est envoyé »."
_THEN_CALLED = "Ensuite, clique ici sur « C'est fait »."
_NO_CALL_APP = (
    "Rien ne s'est ouvert : ce PC n'a pas trouvé d'appli pour appeler. Compose le numéro sur ton "
    "téléphone."
)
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
_CHANGED = "Iris vient de changer cette fiche : relis-la."
_ONLY_HERE = "C'est dans l'agenda d'Iris, mais pas dans ton compte en ligne, qui n'a pas répondu."
_IN_AGENDA = "C'est dans ton agenda."
_IN_TASKS = "C'est dans « À faire »."
_COPIED = "Le message est copié. Colle-le où tu veux."
_SENT = "C'est envoyé."
_CALLED = "C'est fait."
_SAVING = "Iris l'ajoute à ton agenda…"
_TALKING = "Iris s'occupe de l'appel. Suis-le sur la carte, dans le coin de ton écran."
NEED_TEXTS = {
    TalkNeed.BUSY: "Iris est déjà au téléphone. Attends la fin de l'appel.",
    TalkNeed.NAME: (
        "Iris doit dire pour qui elle appelle : écris ton nom dans l'onglet « Réglages »."
    ),
    TalkNeed.CONSENT: (
        "Pour parler à ta place, Iris a besoin de ton accord pour l'IA : clique sur « Accepter », "
        "en haut de cette page."
    ),
    TalkNeed.PHONE: (
        "Pour appeler à ta place, Iris se sert de ton téléphone : relie-le à « Mobile connecté », "
        "sur ce PC, Bluetooth allumé."
    ),
    TalkNeed.HEADSET: (
        "Déconnecte ton casque Bluetooth de ce PC : avec lui, le son de l'appel reste sur ton "
        "téléphone, et Iris n'entend rien."
    ),
    TalkNeed.MICROPHONE: (
        "Ton micro est coupé dans Windows (Paramètres, Système, Son) : réactive-le, sinon Iris "
        "n'entend rien de l'appel. Il ne sera pas transmis."
    ),
    TalkNeed.EAR: (
        "Clique sur « Télécharger », en haut de cette page : Iris pourra comprendre ce qu'on lui "
        "répond."
    ),
    TalkNeed.VOICE: (
        "La voix d'Iris manque dans cette langue. Choisis l'autre, ou réinstalle Iris."
    ),
}
# Réglé hors d'Iris, sans qu'elle en soit prévenue.
_SEEN_BY_LOOKING = (TalkNeed.PHONE, TalkNeed.HEADSET, TalkNeed.MICROPHONE)
_LOOK_AGAIN_MS = 1_000
_OR_SPEAK = "Pour parler toi-même, efface « Quoi dire »."
CARD_TEXTS = (
    *(_CONFIRM, _BOOKING_EMAIL_OPENED, _TEXT_TO_COPY, _TEXT_COPIED, _THEN_BOOKED, _THEN_SENT),
    *(_NOT_OPENED_DRAFT, _NOT_OPENED, _NOT_SAVED, _REFUSED, _CHANGED),
    *(_ONLY_HERE, _IN_AGENDA, _IN_TASKS, _COPIED, _SENT),
    *(_CALL_OPENED, _THEN_CALLED, _NO_CALL_APP, _CALLED, _SAVING, _TALKING, _OR_SPEAK),
    *NEED_TEXTS.values(),
)


def outcome_of(action: Action, *, can_talk: bool = False) -> tuple[str, str]:
    """Le bouton qui confirme une fiche, et ce qui va se passer (textes sources en français).

    Args:
        action: La fiche. Un message sans moyen choisi n'a encore rien à annoncer.
        can_talk: Iris sait parler dans un appel, sur ce système.
    """
    if isinstance(action, NewEvent):
        return _TO_AGENDA
    if isinstance(action, NewTask):
        return _TO_TASKS if action.due is None else _TO_TASKS_AND_ACCOUNT
    if isinstance(action, Booking):
        if action.way is Way.ONLINE:
            return _IN_MAPS if action.kind is BookingKind.TABLE else _IN_SEARCH
        return _BY_PHONE if action.way is Way.PHONE else _BOOK_BY_EMAIL
    if action.way is Way.WHATSAPP:
        return _IN_WHATSAPP if action.phone else _IN_WHATSAPP_TO_SOMEONE
    if action.way is Way.EMAIL:
        return _IN_EMAIL if action.email else _IN_EMAIL_TO_SOMEONE
    if action.way is Way.PHONE:
        return _IRIS_CALLS if can_talk and is_led_by_iris(action) else _TO_CALL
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
        self._is_refused = False
        self._fields: ActionFields | None = None
        # Ce qu'il faut dire au téléphone : suit l'heure corrigée.
        self._speech: QLabel | None = None
        # Ce qui empêche l'appel, tel que la carte le montre.
        self._need: TalkNeed | None = None
        # Le téléphone et le casque changent sans que le module le sache.
        self._until_ready = QTimer(self)
        self._until_ready.setInterval(_LOOK_AGAIN_MS)
        self._until_ready.timeout.connect(lambda: self.follow(self._step))
        # « Appeler à nouveau », et pourquoi il est éteint.
        self._call_again: QPushButton | None = None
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
        if step == seen:
            if self._fields is not None and self._need != self._call_need(self._fields.action):
                self._show_fields()
            self._show_busy()
            return False
        is_typed = self._fields is not None and step.action == self._fields.action
        if step.status is StepStatus.OPENED:
            # Rouverte, elle peut avoir autre chose à dire.
            typed = replace(seen, action=step.action, is_corrected=step.is_corrected)
            is_typed = is_typed and step == typed
        if is_typed and step.status is seen.status:
            self._show_fields()
            return False
        self._is_refused = False
        self._rebuild()
        return True

    def start_filling(self) -> None:
        """Met le clavier dans le premier champ."""
        if self._fields is not None:
            first = self._fields.findChildren(QWidget)
            next(part for part in first if part.focusPolicy() & Qt.FocusPolicy.TabFocus).setFocus()

    # ─── Construction ─────────────────────────────────────────────────────────

    def _rebuild(self) -> None:
        focused = QApplication.focusWidget()
        had_focus = focused is not None and self.isAncestorOf(focused)
        if self._fields is not None:
            # Quitter un champ peut encore le changer : la fiche affichée n'est plus celle-là.
            self._fields.blockSignals(True)
            self._fields = None
        self._speech = self._call_again = None
        theme, step = self._theme, self._step
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        column = fill_card(card, spacing=12)
        column.addLayout(self._build_head(step))
        if step.status is StepStatus.DRAFT:
            self._build_draft(column, step)
        elif step.status is StepStatus.OPENED:
            self._build_opened(column, step)
        self._content = swap_widget(self._layout, self._content, card)
        # Une fois rangé dans la page : avant, un texte montré s'ouvrirait comme une fenêtre.
        self._show_head(step.action)
        self._show_fields()
        self._show_busy()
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
        self._changed = make_paragraph(tr(_CHANGED), theme.amber_dark, bold=True)
        self._changed.hide()
        for label in (self._title, self._summary, self._changed):
            texts.addWidget(label)
        if step.status is StepStatus.WORKING:
            doing = _TALKING if is_call(step.action) else _SAVING
            texts.addWidget(make_paragraph(tr(doing), theme.teal))
        elif is_done:
            # Ce que l'autre a répondu à Iris est déjà dans sa langue.
            done = breakable(step.result) or tr(_done_text(step))
            texts.addWidget(make_paragraph(done, theme.slate_600))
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
        self._summary.setText(breakable(summary))
        self._summary.setVisible(bool(summary))
        self._changed.setVisible(self._step.is_corrected and is_correctable(self._step))

    # ─── À confirmer ──────────────────────────────────────────────────────────

    def _build_draft(self, column: QVBoxLayout, step: Step) -> None:
        theme = self._theme
        actions = self._actions
        self._fields = ActionFields(
            theme,
            step.action,
            actions.contacts,
            actions.contacts_named,
            can_talk=actions.can_talk,
        )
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

    def _show_fields(self) -> None:
        """Remet à jour tout ce qui dépend des champs, sans y toucher."""
        if self._fields is None:
            return
        action = self._fields.action
        missing = missing_fields(action, self._now())
        if self._step.status is StepStatus.OPENED:
            # Choisis sur la page ouverte. Rien ne les exige, mais l'agenda ne les dirait pas.
            chosen_there = (Field.WHAT, Field.TIME)
            missing += tuple(field for field in chosen_there if not is_filled(action, field))
        self._show_head(action)
        self._fields.mark(missing)
        if self._step.status is StepStatus.DRAFT:
            self._show_draft(action, missing)
        elif isinstance(action, Booking) and self._speech is not None:
            self._speech.setText(self._what_to_say(action))

    def _show_draft(self, action: Action, missing: Sequence[Field]) -> None:
        button, outcome = outcome_of(action, can_talk=self._actions.can_talk)
        if self._actions.leaves_text_out(action):
            outcome = _TEXT_TO_COPY
        self._need = self._call_need(action)
        if self._need in _SEEN_BY_LOOKING:
            self._until_ready.start()
        else:
            self._until_ready.stop()
        questions = [question_about(action, missing)]
        if self._need is not None:
            # Dire ce qu'il faut d'abord suffit.
            questions.append(tr(NEED_TEXTS[self._need]))
            if is_led_by_iris(action) and self._need is not TalkNeed.BUSY:
                questions.append(tr(_OR_SPEAK))
            outcome = ""
        # S'il manque quelque chose, le dire suffit.
        trouble = _REFUSED if self._is_refused and not missing else _trouble_of(self._step)
        for label, text in (
            (self._question, " ".join(filter(None, questions))),
            (self._trouble, tr(trouble)),
            (self._outcome, tr(outcome)),
        ):
            label.setText(text)
            label.setVisible(bool(text))
        self._confirm_button.setText(tr(button))
        self._confirm_button.setEnabled(not missing and self._need is None)
        for part in (self._confirm_button, self._drop_button):
            part.setAccessibleName(f"{part.text()} : {title_of(action)}")

    def _call_need(self, action: Action) -> TalkNeed | None:
        return self._actions.call_need(action) if is_call(action) else None

    def _on_edited(self) -> None:
        if self._fields is None:
            return
        self._is_refused = False
        self._show_fields()
        # Gardée à la lettre : la fiche qui revient est déjà affichée (voir `follow`).
        self._actions.change(self._step.id, self._fields.action)

    def _confirm(self) -> None:
        if self._fields is None:
            return
        is_agreed = self._actions.confirm(self._step.id, self._fields.action)
        # Le module a pu fermer l'écran entre-temps.
        if is_agreed or not shiboken6.isValid(self) or self._step.status is not StepStatus.DRAFT:
            return
        # Un casque vient de se relier : la fiche dit déjà quoi faire, et rien n'y a changé.
        self._is_refused = self._call_need(self._step.action) is None
        # La fiche du module, et non celle d'avant : c'est elle qu'il faut relire.
        self._rebuild()

    # ─── À finir soi-même ─────────────────────────────────────────────────────

    def _build_opened(self, column: QVBoxLayout, step: Step) -> None:
        theme, action = self._theme, step.action
        by_phone = isinstance(action, Booking | Message) and action.way is Way.PHONE
        if isinstance(action, Booking | Message) and by_phone:
            number = make_paragraph(breakable(action.phone), theme.slate_900, size=26, bold=True)
            number.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            column.addWidget(number)
        if isinstance(action, Booking) and by_phone:
            column.addWidget(self._build_speech(action))
        trouble = _trouble_of(step)
        if trouble:
            column.addWidget(make_paragraph(tr(trouble), theme.red))
        # Sans appli pour appeler, le numéro reste à composer soi-même : rien n'est à refaire.
        is_open = step.problem is not StepProblem.NOT_OPENED or by_phone
        if is_open and not (trouble and is_call(action)):
            column.addWidget(make_paragraph(_opened_text(step), theme.slate_600))
        if isinstance(action, Booking):
            self._fields = ActionFields(theme, action, is_opened=True)
            self._fields.edited.connect(self._on_edited)
            column.addWidget(self._fields)
        buttons = [self._button(tr(_finish_text(action)), self._finish, is_main=is_open)]
        again = _again_text(action)
        if again:
            # Rien ne s'est ouvert : c'est la première chose à refaire.
            place = 1 if is_open else 0
            buttons.insert(place, self._button(again, self._open_again, is_main=not is_open))
        buttons.append(self._button(tr("Retirer"), self._drop))
        if again and by_phone:
            self._call_again = buttons[place]
            self._busy = make_paragraph(tr(NEED_TEXTS[TalkNeed.BUSY]), theme.amber_dark, bold=True)
            self._busy.hide()
            column.addWidget(self._busy)
        column.addLayout(_buttons_row(*buttons))

    def _show_busy(self) -> None:
        """Un second appel prendrait la place de celui d'Iris."""
        if self._call_again is None:
            return
        is_busy = self._actions.call_need(self._step.action) is TalkNeed.BUSY
        self._call_again.setEnabled(not is_busy)
        self._busy.setVisible(is_busy)

    def _build_speech(self, booking: Booking) -> QWidget:
        """Ce qu'il faut dire au téléphone."""
        theme, box = self._theme, QWidget()
        style_frame(box, "ui-speech", f"background-color: {theme.slate_50}; border-radius: 9px;")
        column = QVBoxLayout(box)
        column.setContentsMargins(14, 12, 14, 12)
        column.setSpacing(4)
        column.addWidget(make_label(tr("À dire"), color=theme.slate_500, size=11, bold=True))
        self._speech = make_paragraph(self._what_to_say(booking), theme.slate_900, size=14)
        self._speech.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        column.addWidget(self._speech)
        return box

    def _what_to_say(self, booking: Booking) -> str:
        return breakable(booking_request(booking, self._actions.booking_name))

    # ─── Boutons ──────────────────────────────────────────────────────────────

    def _button(
        self, text: str, on_click: Callable[[], None], *, is_main: bool = False
    ) -> QPushButton:
        button = (make_main_button if is_main else make_plain_button)(self._theme, text)
        button.setAccessibleName(f"{text} : {title_of(self._step.action)}")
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
    if isinstance(action, Booking | Message) and action.way is Way.PHONE:
        return "call"
    if isinstance(action, Message):
        return "email"
    return "todo" if isinstance(action, NewTask) else "meeting"


def _finish_text(action: Action) -> str:
    """Le bouton qui dit que la personne a fini (texte source en français)."""
    if isinstance(action, Booking):
        return "C'est réservé"
    return "C'est fait" if is_call(action) else "C'est envoyé"


def _again_text(action: Action) -> str:
    """Le bouton qui ouvre à nouveau, déjà traduit. Vide si ce numéro ne se compose pas."""
    if is_call(action):
        return tr("Appeler à nouveau")
    if isinstance(action, Booking) and action.way is Way.PHONE:
        # Le numéro qui part, et non celui qui est écrit : la personne voit ce qu'elle appelle.
        number = to_dial(action.phone)
        return tr("Appeler le {number}").format(number=number) if number else ""
    return tr("Ouvrir à nouveau")


def _trouble_of(step: Step) -> str:
    """Pourquoi rien n'a abouti (texte source en français), vide si tout va bien."""
    if step.problem is StepProblem.NOT_SAVED:
        return _NOT_SAVED
    if step.problem in CALL_PROBLEMS:
        return CALL_PROBLEMS[step.problem]
    if step.problem is StepProblem.NOT_OPENED:
        if isinstance(step.action, Booking | Message) and step.action.way is Way.PHONE:
            return _NO_CALL_APP
        return _NOT_OPENED_DRAFT if step.status is StepStatus.DRAFT else _NOT_OPENED
    return ""


def _opened_text(step: Step) -> str:
    """Ce qu'il reste à faire, déjà traduit."""
    action = step.action
    if not isinstance(action, Booking | Message) or action.way not in OPENED_TEXTS:
        return ""
    opened, then = OPENED_TEXTS[action.way], _THEN_SENT
    if isinstance(action, Booking):
        then = _THEN_BOOKED
        opened = _BOOKING_EMAIL_OPENED if action.way is Way.EMAIL else opened
    elif is_call(action):
        opened, then = _CALL_OPENED, _THEN_CALLED
    if step.is_text_copied:
        opened = _TEXT_COPIED
    return f"{tr(opened)} {tr(then)}"


def _done_text(step: Step) -> str:
    """Où est maintenant une action terminée (texte source en français)."""
    if step.problem is not None:
        return _trouble_of(step)
    if isinstance(step.action, NewTask):
        return _IN_TASKS
    if is_call(step.action):
        return _CALLED
    if isinstance(step.action, Message):
        return _COPIED if step.action.way is Way.COPY else _SENT
    return _ONLY_HERE if step.is_only_on_this_pc else _IN_AGENDA
