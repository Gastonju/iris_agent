"""Writing Coach : relit ce que l'utilisateur écrit et souligne ses fautes.

Pendant la frappe, tout se passe sur l'ordinateur. Le texte n'est envoyé à l'IA
qu'après l'accord de l'utilisateur, et seulement quand il clique.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from functools import partial

from PySide6.QtCore import QObject, Signal

from modules.writing_coach.ai_review import AiReview, AiState, AiStatus, Improve, improve
from modules.writing_coach.badge import Badge
from modules.writing_coach.faults import Fault, Severity
from modules.writing_coach.language_tool import LanguageTool
from modules.writing_coach.review_panel import PanelRequests, ReviewPanel
from modules.writing_coach.session import CreateAttachmentCheck, CreateReader, WritingSession
from modules.writing_coach.text_field import create_text_field_reader
from modules.writing_coach.underlines import Underlines
from modules.writing_coach.watcher import LacksAttachment, Review
from shared.app_settings import SettingsStore
from shared.ask_ai import AiError, AiProblem
from shared.i18n.translator import translator
from shared.iris_memory.entities.consent import ConsentFeature, ConsentStatus
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.module_status import ModuleStatus
from shared.screen_area import screen_of, to_logical

logger = logging.getLogger(__name__)

_ENABLED_SETTING = "writing_coach_enabled"
_IGNORED_SETTING = "writing_coach_ignored"
# Un texte sans faute ne montre la pastille que s'il vaut la peine d'être reformulé.
_MIN_WORDS_TO_REWRITE = 8


def _no_attachment_check() -> LacksAttachment:
    return lambda _text: False


class WritingCoach(QObject):
    """Relie le suivi du champ, les vagues, la pastille, le panneau et l'IA."""

    # L'état a changé sans passer par la fenêtre d'Iris.
    changed = Signal()

    # Premier argument : la session, pour écarter ce qu'une session arrêtée enverrait encore.
    _status_changed = Signal(int, object)
    _reviewed = Signal(int, object)
    _applied = Signal(int, bool)
    _ai_answered = Signal(object, object)

    def __init__(
        self,
        settings: SettingsStore,
        consents: ConsentManager,
        *,
        create_reader: CreateReader = create_text_field_reader,
        create_language_tool: Callable[[], LanguageTool] = LanguageTool,
        improve_text: Improve = improve,
        create_attachment_check: CreateAttachmentCheck = _no_attachment_check,
    ) -> None:
        """Prépare le module, arrêté jusqu'à `start`.

        Args:
            settings: Réglages conservés d'un lancement à l'autre.
            consents: Accord de l'utilisateur pour l'envoi à l'IA.
            create_reader: Construit l'accès aux champs, dans le fil qui s'en servira.
            create_language_tool: Construit le correcteur (celui installé avec Iris par défaut).
            improve_text: Relecture par l'IA (Groq par défaut).
            create_attachment_check: Construit la recherche d'une pièce jointe oubliée
                (fournie par Email Coach), dans le fil qui s'en servira.
        """
        super().__init__()
        self._settings, self._consents = settings, consents
        self._create_reader = create_reader
        self._create_language_tool = create_language_tool
        self._improve = improve_text
        self._create_attachment_check = create_attachment_check
        self._session: WritingSession | None = None
        self._session_id = 0
        self._status = ModuleStatus.PAUSED
        self._ignored = _saved_keys(settings)
        self._review: Review | None = None
        # Dernier texte confié à l'IA, et ce qu'elle en a fait.
        self._ai_text = ""
        self._ai = AiState(AiStatus.IDLE)
        self.underlines = Underlines()
        self.badge = Badge()
        requests = PanelRequests(
            apply=self._apply, ignore=self._ignore, ask_ai=self._ask_ai, allow_ai=self._allow_ai
        )
        self.panel = ReviewPanel(requests)
        self.badge.clicked.connect(self._on_badge_clicked)
        self._status_changed.connect(self._on_status)
        self._reviewed.connect(self._on_reviewed)
        self._applied.connect(self._on_applied)
        self._ai_answered.connect(self._on_ai_answered)

    # ─── Marche, arrêt et réglages ────────────────────────────────────────────

    def start(self) -> None:
        """Démarre en arrière-plan, sauf si l'utilisateur a éteint le module."""
        if self._settings.get(_ENABLED_SETTING) is not False:
            self._start_session()

    def stop(self) -> None:
        """Arrête tout et masque l'affichage. Le réglage de l'utilisateur ne change pas."""
        self._session_id += 1
        session, self._session = self._session, None
        if session is not None:
            session.stop()
        self._status = ModuleStatus.PAUSED
        self._review = None
        self._show_marks(None)
        self.panel.close()

    @property
    def status(self) -> ModuleStatus:
        """Ce que fait le module en ce moment."""
        return self._status

    def set_enabled(self, enabled: bool) -> None:
        """Allume ou éteint le module, et s'en souvient au prochain lancement."""
        self._settings.set(_ENABLED_SETTING, enabled)
        self.stop()
        if enabled:
            self._start_session()

    @property
    def ai_consent_granted(self) -> bool:
        """L'utilisateur accepte que son texte soit envoyé à l'IA quand il clique."""
        return self._consents.is_granted(ConsentFeature.CLOUD_WRITING)

    def set_ai_consent(self, granted: bool) -> None:
        """Accorde ou retire l'accord pour l'IA."""
        self._consents.set_consent(ConsentFeature.CLOUD_WRITING, granted=granted)
        # Une réponse encore attendue ne vaut plus rien.
        self._ai_text = ""
        if self._review is not None:
            self._on_reviewed(self._session_id, self._review)

    @property
    def ignored_faults(self) -> tuple[str, ...]:
        """Fautes que l'utilisateur ne veut plus voir (voir `Fault.key`)."""
        return self._ignored

    def stop_ignoring(self, key: str) -> None:
        """Signale à nouveau une faute ignorée."""
        self._save_ignored(tuple(other for other in self._ignored if other != key))
        if self._session is not None:
            self._session.post(lambda watcher: watcher.stop_ignoring(key))

    def _start_session(self) -> None:
        self._session_id += 1
        self._status = ModuleStatus.STARTING
        self._session = WritingSession(
            self._create_reader,
            self._create_language_tool(),
            self._create_attachment_check,
            ignored=self._ignored,
            on_status=partial(self._status_changed.emit, self._session_id),
            on_review=partial(self._reviewed.emit, self._session_id),
        )
        self._session.start()

    def _on_status(self, session_id: int, status: ModuleStatus) -> None:
        if session_id == self._session_id and status is not self._status:
            self._status = status
            self.changed.emit()

    # ─── Affichage ────────────────────────────────────────────────────────────

    def _on_reviewed(self, session_id: int, review: Review | None) -> None:
        if session_id != self._session_id:
            return
        self._review = review
        self._show_marks(review)
        if review is not None:
            self.panel.update_review(review, self._ai_state(review))

    def _show_marks(self, review: Review | None) -> None:
        if review is None or not (
            review.faults or review.lacks_attachment or self._is_worth_rewriting(review)
        ):
            self.underlines.hide()
            self.badge.hide()
            return
        screen = screen_of(review.area)
        area = to_logical(review.area, screen)
        if review.faults:
            words = [(to_logical(mark.box, screen), mark.severity) for mark in review.marks]
            self.underlines.show_under(words, area)
        else:
            self.underlines.hide()
        worst = max((fault.severity for fault in review.faults), default=Severity.LIGHT)
        self.badge.show_count(
            len(review.faults), worst, area, lacks_attachment=review.lacks_attachment
        )

    def _is_worth_rewriting(self, review: Review) -> bool:
        words = review.passage_with(()).split()
        return len(words) >= _MIN_WORDS_TO_REWRITE and self.ai_consent_granted

    def _on_badge_clicked(self) -> None:
        if self.panel.is_showing_review():
            self.panel.close()
        elif self._review is not None:
            if self._ai_state(self._review).status is AiStatus.IDLE:
                self._start_ai(self._review)
            self.panel.open(self._review, self._ai_state(self._review))

    # ─── Demandes du panneau ──────────────────────────────────────────────────

    def _apply(self, text: str, changes: Sequence[Fault]) -> None:
        self.underlines.hide()
        self.badge.hide()
        session_id = self._session_id
        # Correcteur en plein redémarrage : personne ne répondrait au panneau.
        if self._session is None or self._status is not ModuleStatus.RUNNING:
            self.panel.show_applied(False)
            return
        self._session.post(
            lambda watcher: self._applied.emit(session_id, watcher.apply(text, changes))
        )

    def _on_applied(self, session_id: int, done: bool) -> None:
        if session_id != self._session_id:
            return
        self.panel.show_applied(done)
        if not done:
            self._show_marks(self._review)

    def _ignore(self, key: str) -> None:
        if key not in self._ignored:
            self._save_ignored((*self._ignored, key))
        if self._session is not None:
            self._session.post(lambda watcher: watcher.ignore(key))
        self.changed.emit()

    def _save_ignored(self, keys: tuple[str, ...]) -> None:
        self._ignored = keys
        self._settings.set(_IGNORED_SETTING, list(keys))

    # ─── IA ───────────────────────────────────────────────────────────────────

    def _ai_state(self, review: Review) -> AiState:
        status = self._consents.status(ConsentFeature.CLOUD_WRITING)
        if status is ConsentStatus.DECLINED:
            return AiState(AiStatus.REFUSED)
        if status is ConsentStatus.UNDECIDED:
            return AiState(AiStatus.TO_ALLOW)
        return self._ai if review.text == self._ai_text else AiState(AiStatus.IDLE)

    def _allow_ai(self, review: Review, allowed: bool) -> None:
        self._consents.set_consent(ConsentFeature.CLOUD_WRITING, granted=allowed)
        if allowed:
            self._ask_ai(review)
        else:
            self.panel.update_review(review, self._ai_state(review))
        self.changed.emit()

    def _ask_ai(self, review: Review) -> None:
        self._start_ai(review)
        self.panel.update_review(review, self._ai_state(review))

    def _start_ai(self, review: Review) -> None:
        # Vérifié ici aussi : c'est le seul endroit d'où un texte peut partir.
        if not self.ai_consent_granted:
            return
        self._ai_text, self._ai = review.text, AiState(AiStatus.WAITING)
        # Fil `daemon` : quitter Iris n'attend pas la réponse.
        threading.Thread(
            target=self._improve_in_background,
            args=(review, translator.language),
            name="writing-ai",
            daemon=True,
        ).start()

    def _improve_in_background(self, review: Review, language: str) -> None:
        answer: AiReview | AiProblem
        try:
            answer = self._improve(review.text[slice(*review.passage)], language)
        except AiError as error:
            answer = error.problem
        except Exception as error:
            # Jamais la trace : elle peut contenir le texte.
            logger.error("Relecture par l'IA en échec : %s.", type(error).__name__)
            answer = AiProblem.FAILED
        self._ai_answered.emit(review, answer)

    def _on_ai_answered(self, review: Review, answer: AiReview | AiProblem) -> None:
        if review.text != self._ai_text or not self.ai_consent_granted:
            return
        if isinstance(answer, AiProblem):
            self._ai = AiState(AiStatus.FAILED, problem=answer)
        else:
            start = review.passage[0]
            faults = tuple(fault.shifted(start) for fault in answer.faults)
            rewrites = tuple(change.shifted(start) for change in answer.rewrites)
            self._ai = AiState(AiStatus.READY, rewrites)
            if self._session is not None:
                self._session.post(lambda watcher: watcher.add_faults(review.text, faults))
        shown = self._review if self._review is not None else review
        if shown.text == review.text:
            self.panel.update_review(shown, self._ai_state(shown))


def _saved_keys(settings: SettingsStore) -> tuple[str, ...]:
    saved = settings.get(_IGNORED_SETTING)
    return tuple(key for key in saved if isinstance(key, str)) if isinstance(saved, list) else ()
