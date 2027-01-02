"""Onglet « Demander » d'Autonomous Actions : la demande, et les fiches qu'Iris en tire."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime
from itertools import pairwise
from typing import NamedTuple

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)

from shared.action_texts import PARTLY_READ, advice_about, not_understood_text, title_of
from shared.actions import (
    MAX_REQUEST_CHARS,
    Action,
    Booking,
    BookingKind,
    Message,
    NewEvent,
    NewTask,
    Step,
    StepStatus,
    Way,
    is_call,
    is_correctable,
)
from shared.ask_ai import PROBLEM_MESSAGES, AiProblem
from shared.clean_text import clean_line
from shared.i18n import tr
from shared.launcher.actions_controls import ActionsControls, VoiceState
from shared.launcher.actions_fields import (
    TOO_LONG,
    TextBox,
    breakable,
    make_main_button,
    make_plain_button,
    on_one_line,
)
from shared.launcher.actions_step_card import StepCard
from shared.launcher.actions_voice_zone import VoiceZone
from shared.launcher.fit_row import FitRow
from shared.launcher.widgets import (
    Card,
    build_message_card,
    fill_card,
    finish_layout,
    make_label,
    make_paragraph,
    scroll_area_of,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_GAP_PX = 14
_DIMMED = 0.45
# Textes sources en français, à traduire avec `tr()`.
ACTIONS_AI_TITLE = "Comprendre tes demandes avec l'IA"
ACTIONS_AI_DESCRIPTION = (
    "Quand tu envoies une demande, ses mots partent à l'IA (Groq), avec ce que disent les fiches "
    "pas encore terminées : noms, lieux, dates et messages. Jamais leurs numéros de téléphone ni "
    "leurs adresses e-mail, ni ta liste de contacts. Quand Iris téléphone à ta place, partent "
    "aussi ton nom, celui de la personne appelée, ce que dit « Quoi dire », même un numéro, et ce "
    "que cette personne dit pendant l'appel. Sans cet accord, tu remplis les fiches toi-même."
)
# Sous le champ, quand personne n'a cliqué sur « Terminer et envoyer ».
TO_READ_AGAIN = "Iris a arrêté d'écouter. Relis ta demande, puis envoie-la."
# Dans le champ, quand une fiche attend déjà.
CORRECTION = "Plutôt à 21 h, et préviens aussi Julie"
EXAMPLES = (
    "Réserve une table vendredi à 20 h pour deux, et préviens Thomas",
    "Trouve deux places de cinéma pour samedi soir",
    "Note le dentiste mardi à 9 h, et ajoute « rendre le devoir » pour lundi",
)
# Fiches à remplir soi-même, vides.
BLANKS: tuple[tuple[str, Action], ...] = (
    ("Table", Booking(BookingKind.TABLE)),
    ("Cinéma", Booking(BookingKind.CINEMA)),
    ("Autre réservation", Booking(BookingKind.OTHER)),
    ("Message", Message()),
    ("Appel", Message(way=Way.PHONE)),
    ("Évènement", NewEvent()),
    ("Tâche", NewTask()),
)


class UnsentRequest(NamedTuple):
    """Ce que la page garde quand elle est refaite : autre onglet, autre thème, autre langue."""

    text: str = ""
    # Demande restée sans fiche, déjà remise dans le champ : elle n'y revient pas deux fois.
    returned: str = ""
    # Le champ contient ce qu'Iris a entendu sans qu'un clic l'envoie.
    is_to_read_again: bool = False


class AskPage(QWidget):
    """Se met à jour seule, morceau par morceau : rien de ce qui est tapé n'est perdu."""

    def __init__(
        self,
        theme: Theme,
        actions: ActionsControls,
        now: Callable[[], datetime],
        unsent: UnsentRequest,
    ) -> None:
        """Construit la page.

        Args:
            theme: Thème actif.
            actions: Le module.
            now: Moment présent.
            unsent: Demande commencée avant de quitter la page.
        """
        super().__init__()
        self._theme, self._actions, self._now, self._unsent = theme, actions, now, unsent
        # Reçoit le clavier quand une carte est retirée : la touche Tab repart du haut.
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(_GAP_PX)
        self._top, self._top_shown = QWidget(), ""
        self._blanks = self._build_blanks()
        self._said = make_paragraph("", theme.slate_500, size=12)
        self._cards: dict[int, StepCard] = {}
        self._list = QWidget()
        self._column = QVBoxLayout(self._list)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(_GAP_PX)
        # Parmi les cartes, à la place de celle qui vient d'être retirée.
        self._gone = make_paragraph("", theme.slate_600)
        self._dropped = self._build_dropped()
        self._dropped_ids = frozenset(step.id for step in actions.dropped)
        self._ready = self._build_ready()
        for part in (self._top, self._blanks, self._said, self._list, self._ready):
            self._layout.addWidget(part)
        # À la même place : l'un ou l'autre.
        self._hide_done = make_plain_button(theme, tr("Masquer ce qui est fini"))
        self._hide_done.clicked.connect(self._put_away)
        self._layout.addWidget(self._hide_done, 0, Qt.AlignmentFlag.AlignRight)
        self._was_thinking = actions.is_thinking
        # Une seule fois, après tous les changements d'un même clic.
        self._reorder = QTimer(self)
        self._reorder.setSingleShot(True)
        self._reorder.setInterval(0)
        self._reorder.timeout.connect(self._order_tabs)
        self._refresh()
        actions.changed.connect(self._refresh)

    @property
    def unsent(self) -> UnsentRequest:
        """Demande commencée et pas encore envoyée."""
        return self._top.unsent if isinstance(self._top, _RequestCard) else self._unsent

    # ─── Mise à jour ──────────────────────────────────────────────────────────

    def _refresh(self) -> None:
        actions = self._actions
        is_paused = actions.status is ModuleStatus.PAUSED
        steps, is_thinking = actions.steps, actions.is_thinking
        self._show_top()
        if isinstance(self._top, _RequestCard):
            if is_thinking and not self._was_thinking and _has_keyboard(self):
                # Un bouton qui s'éteint donnerait le clavier au suivant : la page défilerait.
                self._top.start_writing()
            self._top.follow()
        first_told = self._show_cards(steps)
        for part in (self._blanks, self._list):
            _dim(part, is_dimmed=is_thinking)
        self._blanks.setVisible(not is_paused)
        self._list.setVisible(not is_paused and bool(steps or actions.dropped))
        # Encore dans le champ, ou sans réponse : ces fiches n'en viennent pas.
        is_in_field = isinstance(self._top, _RequestCard) and self._top.holds_request
        is_unanswered = is_in_field or actions.problem or actions.is_not_understood
        # Lue en partie, elle se compare aux fiches, même s'il n'en reste aucune.
        is_said = bool(steps or actions.is_partly_read) and not (is_paused or is_unanswered)
        said = on_one_line(actions.request) if is_said else ""
        self._said.setText(tr("Ta demande : « {request} »").format(request=breakable(said)))
        self._said.setVisible(bool(said))
        is_dropped = self._show_dropped(actions.dropped)
        done = [step for step in steps if step.status is StepStatus.DONE]
        can_put_away = bool(done) and not is_paused and not is_thinking
        is_ready = len(done) == len(steps) and actions.is_all_noted
        self._ready.setVisible(can_put_away and is_ready)
        self._hide_done.setVisible(can_put_away and not is_ready)
        if first_told is not None and self._was_thinking and not is_thinking:
            # « Annule la table, et le reste à 21 h » : ce qui est retiré au-dessus se voit aussi.
            line, column = self._dropped, self._column
            is_above = is_dropped and column.indexOf(line) < column.indexOf(first_told)
            self._reveal(line if is_above else first_told)
        elif is_dropped:
            self._reveal(self._dropped)
        self._was_thinking = is_thinking

    def _show_top(self) -> None:
        """La demande, ou ce qui empêche d'en faire une."""
        theme, actions = self._theme, self._actions
        wanted = "request" if actions.ai_consent_granted else "consent"
        if actions.status is ModuleStatus.PAUSED:
            wanted = "pause"
        if wanted == self._top_shown:
            return
        self._unsent, self._top_shown = self.unsent, wanted
        if wanted == "request":
            request = _RequestCard(theme, actions, self._unsent)
            request.rebuilt.connect(self._reorder.start)
            top: QWidget = request
        elif wanted == "consent":
            accept = make_main_button(theme, tr("Accepter"))
            accept.clicked.connect(lambda: actions.set_ai_consent(True))
            top = build_message_card(
                theme, tr(ACTIONS_AI_TITLE), tr(ACTIONS_AI_DESCRIPTION), accept
            )
        else:
            enable = make_main_button(theme, tr("Activer"))
            enable.clicked.connect(lambda: actions.set_enabled(True))
            text = tr("Allume-le pour demander, réserver et écrire.")
            top = build_message_card(theme, tr("Autonomous Actions est en pause"), text, enable)
        self._top = swap_widget(self._layout, self._top, top)
        self._reorder.start()

    def _show_cards(self, steps: Sequence[Step]) -> StepCard | None:
        """Ajoute, met à jour et retire les cartes. Rend la première nouvelle ou corrigée."""
        kept = {step.id for step in steps}
        for step_id in [known for known in self._cards if known not in kept]:
            self._remove(step_id)
        told = []
        for place, step in enumerate(steps):
            if step.id in self._cards:
                card = self._cards[step.id]
                if card.follow(step):
                    told.append(card)
                continue
            card = self._cards[step.id] = StepCard(self._theme, self._actions, step, self._now)
            card.rebuilt.connect(self._reorder.start)
            # `place` ne compte que les cartes. `_show_dropped` remet la ligne à la sienne.
            self._column.removeWidget(self._dropped)
            self._column.insertWidget(place, card)
            self._reorder.start()
            told.append(card)
        return told[0] if told else None

    def _show_dropped(self, dropped: Sequence[Step]) -> bool:
        """Dit ce qui vient d'être retiré : l'IA a pu mal comprendre, le doigt glisser.

        Returns:
            Vrai si une fiche de plus vient de l'être.
        """
        titles = ", ".join(title_of(step.action) for step in dropped)
        said = tr("Retiré : {titles}").format(titles=breakable(titles))
        self._gone.setText("\n".join(filter(None, (said, advice_about(dropped)))))
        if not dropped and _has_keyboard(self._dropped):
            # Voir `_remove`.
            self.setFocus()
        ids = frozenset(step.id for step in dropped)
        is_new, self._dropped_ids = not ids <= self._dropped_ids, ids
        if dropped:
            place = sum(step.id < min(ids) for step in self._actions.steps)
            if self._column.indexOf(self._dropped) != place:
                self._column.removeWidget(self._dropped)
                self._column.insertWidget(place, self._dropped)
                self._reorder.start()
        self._dropped.setVisible(bool(dropped))
        return is_new

    def _remove(self, step_id: int) -> None:
        card = self._cards.pop(step_id)
        if _has_keyboard(card):
            # Sinon Qt passe au bouton suivant, et fait défiler la page jusqu'à lui.
            self.setFocus()
        self._column.removeWidget(card)
        card.hide()
        # Plus tard : le clic qui l'a retirée vient d'un de ses boutons.
        card.deleteLater()

    def _order_tabs(self) -> None:
        """Remet la touche Tab dans l'ordre de la page : Qt met les nouvelles cartes à la fin."""
        steps = self._actions.steps
        shown: list[QWidget] = [self._cards[step.id] for step in steps if step.id in self._cards]
        if (place := self._column.indexOf(self._dropped)) >= 0:
            shown.insert(place, self._dropped)
        parts = (self, self._top, self._blanks, *shown)
        stops = [stop for part in parts for stop in _tab_stops(part, is_alone=part is self)]
        for before, after in pairwise(stops):
            QWidget.setTabOrder(before, after)

    def _reveal(self, part: QWidget, *, is_to_fill: bool = False) -> None:
        def show() -> None:
            _scroll_to_top_of(part)
            if is_to_fill and isinstance(part, StepCard):
                part.start_filling()

        # Au tour de boucle suivant : ce morceau de page n'a pas encore sa hauteur.
        QTimer.singleShot(0, part, show)

    # ─── Fiches remplies soi-même ─────────────────────────────────────────────

    def _build_blanks(self) -> QWidget:
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        title = tr("Ou remplis une fiche toi-même")
        column.addWidget(make_label(title, color=self._theme.slate_600, size=12, bold=True))
        row = FitRow(8, [*([0] * len(BLANKS)), 1])
        for name, blank in BLANKS:
            button = make_plain_button(self._theme, tr(name))
            button.setAccessibleName(tr("Nouvelle fiche : {name}").format(name=tr(name)))
            button.clicked.connect(lambda _=False, blank=blank: self._add(blank))
            row.addWidget(button)
        row.addWidget(QWidget())
        column.addLayout(row)
        return box

    def _add(self, blank: Action) -> None:
        step_id = self._already_there(blank)
        if step_id is None:
            step_id = self._actions.add(blank)
            self._refresh()
        if step_id in self._cards:
            self._reveal(self._cards[step_id], is_to_fill=True)

    def _already_there(self, blank: Action) -> int | None:
        """Une fiche encore vide, ou l'appel déjà préparé : en ouvrir une autre tromperait.

        « Appel » se prend pour le bouton qui appelle.
        """
        for step in reversed(self._actions.steps):
            is_same = step.action == blank or (is_call(blank) and is_call(step.action))
            if is_same and step.status is StepStatus.DRAFT:
                return step.id
        return None

    def _build_dropped(self) -> QWidget:
        # Sans parent, il s'ouvrirait comme une fenêtre.
        box = QWidget(self._list)
        box.hide()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        back = make_plain_button(self._theme, tr("Remettre"))
        back.clicked.connect(lambda: self._actions.take_back())
        row.addWidget(self._gone, 1)
        row.addWidget(back)
        return box

    def _build_ready(self) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.green_surface, border=theme.green_surface_border, shadow=False)
        row = QHBoxLayout()
        text = make_paragraph(tr("Tout est prêt"), theme.green_dark, size=15, bold=True)
        row.addWidget(text, 1)
        hide = make_plain_button(theme, tr("Tout masquer"))
        hide.clicked.connect(self._put_away)
        row.addWidget(hide)
        fill_card(card).addLayout(row)
        return card

    def _put_away(self) -> None:
        """Range les fiches terminées. Ce bouton disparaît avec elles : voir `_remove`."""
        self.setFocus()
        for step in self._actions.steps:
            if step.status is StepStatus.DONE:
                self._actions.drop(step.id)


class _Answer(NamedTuple):
    """Où en est la dernière demande."""

    is_thinking: bool = False
    problem: AiProblem | None = None
    is_not_understood: bool = False
    is_partly_read: bool = False

    @property
    def has_failed(self) -> bool:
        """Rien n'en est sorti : elle est à corriger, ou à renvoyer."""
        return self.problem is not None or self.is_not_understood


class _RequestCard(Card):
    """Le champ, le micro, et où en est la réponse."""

    # Des boutons ont changé : l'ordre de la touche Tab est à refaire.
    rebuilt = Signal()

    def __init__(self, theme: Theme, actions: ActionsControls, unsent: UnsentRequest) -> None:
        super().__init__(bg=theme.bg_card, border=theme.border_card, shadow=False)
        self._theme, self._actions, self._returned = theme, actions, unsent.returned
        self._layout = fill_card(self, spacing=12)
        self._layout.addWidget(
            make_paragraph(tr("Que veux-tu organiser ?"), theme.slate_900, size=15, bold=True)
        )
        promise = tr("Iris prépare, tu confirmes : rien ne part sans toi.")
        self._layout.addWidget(make_paragraph(promise, theme.slate_500, size=12))
        self._field = TextBox(
            theme, MAX_REQUEST_CHARS, unsent.text, keeps_lines=True, on_enter=self._send
        )
        self._field.setAccessibleName(tr("Ta demande"))
        self._layout.addWidget(self._field)
        too_long = tr(TOO_LONG).format(n=MAX_REQUEST_CHARS)
        self._too_long = make_paragraph(too_long, theme.amber_dark, size=12, bold=True)
        self._too_long.hide()
        self._layout.addWidget(self._too_long)
        to_read = tr(TO_READ_AGAIN)
        self._to_read_again = make_paragraph(to_read, theme.amber_dark, size=12, bold=True)
        # Rangé d'abord : montré avant, il s'ouvrirait comme une fenêtre.
        self._layout.addWidget(self._to_read_again)
        self._to_read_again.setVisible(unsent.is_to_read_again)
        self._field.cut_short.connect(lambda: self._say_under(self._too_long))
        self._field.edited.connect(self._on_edited)
        self._send_button = make_main_button(theme, tr("Envoyer"))
        self._send_button.clicked.connect(self._send)
        self._voice = None if actions.voice is None else VoiceZone(theme, actions.voice)
        row = QHBoxLayout()
        row.setSpacing(12)
        if self._voice is not None and actions.voice is not None:
            self._voice.rebuilt.connect(self.rebuilt)
            actions.voice.changed.connect(self._follow_voice)
        row.addWidget(self._voice or QWidget(), 1)
        row.addWidget(self._send_button, 0, Qt.AlignmentFlag.AlignTop)
        self._layout.addLayout(row)
        # Sous le champ : où en est la réponse, ou des exemples si la page est vide.
        self._answer, self._has_examples, self._can_correct = _Answer(), False, False
        self._below = QWidget()
        self._below.hide()
        self._layout.addWidget(self._below)
        self._is_awaited = False
        self._show_send()

    @property
    def unsent(self) -> UnsentRequest:
        """Ce que le champ contient, sauf une demande en route : le module la garde."""
        is_on_its_way = self._actions.is_thinking and self.holds_request
        text = "" if is_on_its_way else self._field.toPlainText()
        return UnsentRequest(text, self._returned, not self._to_read_again.isHidden())

    def start_writing(self) -> None:
        """Met le clavier dans le champ."""
        self._field.setFocus()

    @property
    def holds_request(self) -> bool:
        """Le champ contient la dernière demande envoyée. Le module la garde nettoyée."""
        written, sent = self._field.toPlainText(), self._actions.request
        return clean_line(written, MAX_REQUEST_CHARS) == clean_line(sent, MAX_REQUEST_CHARS)

    def showEvent(self, event: QShowEvent) -> None:
        """Iris a pu finir d'écouter pendant que la page était fermée."""
        super().showEvent(event)
        self._follow_voice()

    def _follow_voice(self) -> None:
        """Prend ce qu'Iris a entendu quand aucun clic ne l'envoie : c'est à relire."""
        voice = self._actions.voice
        if voice is None:
            return
        if voice.state is VoiceState.LISTENING:
            self._to_read_again.hide()
        # Cachée, la page est peut-être en train d'être remplacée : le texte partirait avec elle.
        if voice.state is VoiceState.HEARD and self.isVisible() and (heard := voice.take()):
            if _has_keyboard(self):
                self.start_writing()
            self._field.add(heard)
            self._say_under(self._to_read_again)
        self._show_send()

    def _say_under(self, notice: QWidget) -> None:
        """Montre un avis sous le champ, et l'amène sous les yeux."""
        notice.show()
        self._field.scroll_page(self._field, notice)

    def follow(self) -> None:
        """Montre où en est la réponse."""
        actions = self._actions
        self._can_correct = any(is_correctable(step) for step in actions.steps)
        example = tr(CORRECTION if self._can_correct else EXAMPLES[0])
        self._field.setPlaceholderText(tr("Exemple : {text}").format(text=example))
        has_examples = not actions.steps
        answer = _Answer(
            actions.is_thinking,
            actions.problem,
            actions.is_not_understood,
            actions.is_partly_read,
        )
        if answer == self._answer and has_examples is self._has_examples:
            return
        if answer != self._answer:
            self._follow_request(answer)
        self._answer, self._has_examples = answer, has_examples
        self._below = swap_widget(self._layout, self._below, self._build_below(answer))
        self._below.setVisible(has_examples or answer != _Answer())
        self.rebuilt.emit()

    def _follow_request(self, answer: _Answer) -> None:
        """Garde la demande dans le champ, tant qu'Iris n'en a pas tiré de fiches."""
        if answer.is_thinking:
            self._is_awaited, self._returned = True, ""
            self._to_read_again.hide()
            if not self._field.toPlainText().strip():
                # Dite à voix haute, ou envoyée avant de quitter la page : elle se lit d'ici.
                self._field.write(self._actions.request)
        elif self._is_awaited:
            self._is_awaited = False
            if not answer.has_failed and self.holds_request:
                self._field.write("")
        if answer.has_failed:
            self._put_back()
        self._field.setReadOnly(answer.is_thinking)
        self._show_send()
        if self._voice is not None:
            self._voice.setEnabled(not answer.is_thinking)

    def _put_back(self) -> None:
        """Ajoute au champ la demande restée sans fiche : dite, elle n'est nulle part ailleurs."""
        request = self._actions.request
        if request != self._returned and not self.holds_request:
            self._field.add(request)
        self._returned = request

    def _on_edited(self) -> None:
        self._too_long.hide()
        self._to_read_again.hide()
        self._show_send()

    def _show_send(self) -> None:
        """Allume « Envoyer » s'il y a de quoi.

        Jamais pendant l'écoute : coloré, il prendrait le clic de « Terminer et envoyer », et ce
        qui vient d'être dit serait perdu.
        """
        is_written, voice = bool(self._field.toPlainText().strip()), self._actions.voice
        is_busy = self._actions.is_thinking or (
            voice is not None and voice.state in (VoiceState.LISTENING, VoiceState.WRITING)
        )
        self._send_button.setEnabled(is_written and not is_busy)

    def _build_below(self, answer: _Answer) -> QWidget:
        theme, box = self._theme, QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        if answer.is_thinking:
            row = QHBoxLayout()
            row.setSpacing(12)
            row.addWidget(
                make_label(tr("Iris prépare tes fiches…"), color=theme.teal, size=13, bold=True)
            )
            stop = make_plain_button(theme, tr("Arrêter"))
            stop.clicked.connect(self._stop)
            row.addWidget(stop)
            row.addStretch(1)
            column.addLayout(row)
        elif answer.problem is not None:
            column.addWidget(make_paragraph(tr(PROBLEM_MESSAGES[answer.problem]), theme.red))
        elif answer.is_not_understood:
            said = not_understood_text(self._actions.steps)
            column.addWidget(make_paragraph(said, theme.amber_dark))
        elif answer.is_partly_read:
            column.addWidget(make_paragraph(tr(PARTLY_READ), theme.amber_dark))
        if self._has_examples and not (answer.is_thinking or answer.has_failed):
            for example in EXAMPLES:
                button = make_plain_button(theme, tr(example))
                button.clicked.connect(lambda _=False, text=tr(example): self._try(text))
                column.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        return box

    def _try(self, example: str) -> None:
        """Remplit le champ, sans envoyer : la personne change d'abord les noms et les dates."""
        self.start_writing()
        # Comme si elle le tapait : Ctrl+Z ramène ce qui y était écrit.
        self._field.selectAll()
        self._field.insertPlainText(example)

    def _send(self) -> None:
        # La touche Entrée ne fait que ce que ferait le bouton (voir `_show_send`).
        if self._send_button.isEnabled():
            text = self._field.toPlainText().strip()
            self.start_writing()
            self._actions.ask(text)

    def _stop(self) -> None:
        self._is_awaited = False
        self.start_writing()
        # Avant : arrêtée, le module l'oublie.
        self._put_back()
        self._actions.stop_asking()


def _dim(part: QWidget, *, is_dimmed: bool) -> None:
    """Grise un morceau de page, et le rend inerte."""
    if part.isEnabled() is not is_dimmed:
        return
    part.setEnabled(not is_dimmed)
    if is_dimmed:
        effect = QGraphicsOpacityEffect(part)
        effect.setOpacity(_DIMMED)
        part.setGraphicsEffect(effect)
    else:
        part.setGraphicsEffect(None)  # type: ignore[arg-type]


def _has_keyboard(part: QWidget) -> bool:
    focused = QApplication.focusWidget()
    return focused is not None and (part is focused or part.isAncestorOf(focused))


def _scroll_to_top_of(part: QWidget) -> None:
    """Montre une carte depuis son titre, si elle dépasse de l'écran."""
    area = scroll_area_of(part)
    if area is None or (page := area.widget()) is None:
        return
    finish_layout(part)
    top, bar = part.mapTo(page, QPoint()).y(), area.verticalScrollBar()
    if top < bar.value() or top + part.height() > bar.value() + area.viewport().height():
        bar.setValue(top - _GAP_PX)


def _tab_stops(part: QWidget, *, is_alone: bool = False) -> list[QWidget]:
    """Ce qui prend le clavier dans un morceau de page, sauf dans les fenêtres qu'il ouvre.

    Aucun morceau n'a de `setFocusProxy` : Tab s'y arrêterait aussi, et reviendrait en arrière.
    """
    return [
        child
        for child in (part, *(() if is_alone else part.findChildren(QWidget)))
        if child.focusPolicy() != Qt.FocusPolicy.NoFocus
        and child.focusProxy() is None
        and child.window() is part.window()
    ]
