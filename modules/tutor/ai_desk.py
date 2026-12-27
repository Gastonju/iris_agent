"""Seul endroit d'où un texte peut partir vers l'IA : l'accord de l'élève y est vérifié."""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable
from typing import Any, TypeVar

from PySide6.QtCore import QObject, Signal

from modules.tutor.teacher import Teacher
from shared.ask_ai import AiError, AiProblem, Effort, ask_ai
from shared.i18n.translator import translator
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager

logger = logging.getLogger(__name__)

T = TypeVar("T")

# L'IA limite ce qu'elle lit par minute, et dit combien de temps attendre. Au-delà, c'est la
# limite du jour : l'élève doit le savoir tout de suite.
_MAX_PAUSE_S = 60
_MAX_PAUSES = 2


class AiDesk(QObject):
    """Pose une question à la fois à l'IA, sans bloquer Iris. La dernière demande l'emporte."""

    # Secondes avant qu'Iris repose sa question, l'IA ayant demandé d'attendre.
    paused = Signal(int)

    # Premier argument : la demande, pour écarter ce qui revient d'une demande abandonnée.
    _answered = Signal(int, object, object)
    _pausing = Signal(int, int)

    def __init__(
        self,
        consents: ConsentManager,
        create_teacher: Callable[[str], Teacher] | None = None,
        parent: QObject | None = None,
        *,
        max_pauses: int = _MAX_PAUSES,
    ) -> None:
        """Prépare l'accès à l'IA.

        Args:
            consents: Accord de l'élève pour l'envoi à l'IA.
            create_teacher: Construit le précepteur pour une langue (Groq par défaut).
            parent: Parent Qt, le cas échéant.
            max_pauses: Pauses acceptées avant de renoncer, quand l'IA demande d'attendre.
        """
        super().__init__(parent)
        self._max_pauses = max_pauses
        self._consents = consents
        self._create_teacher = create_teacher or self._teacher
        self._request = 0
        self._is_working = False
        self._cancelled = threading.Event()
        self._answered.connect(self._on_answered)
        self._pausing.connect(self._on_pausing)

    @property
    def is_allowed(self) -> bool:
        """L'élève accepte l'envoi du cours et de ses réponses à l'IA."""
        return self._consents.is_granted(ConsentFeature.CLOUD_TUTORING)

    @property
    def is_working(self) -> bool:
        """L'élève attend une réponse."""
        return self._is_working

    @property
    def cancelled(self) -> threading.Event:
        """Levé quand la demande en cours est abandonnée, pour une IA qui regarde des images.

        À prendre sur le fil Qt, avant de lancer la demande.
        """
        return self._cancelled

    def allow(self, allowed: bool) -> None:
        """Enregistre l'accord ou le refus de l'élève."""
        self._consents.set_consent(ConsentFeature.CLOUD_TUTORING, granted=allowed)
        if not allowed:
            self.forget()

    def ask(
        self,
        job: Callable[[Teacher], T],
        on_done: Callable[[T], None],
        on_problem: Callable[[AiProblem], None],
    ) -> bool:
        """Fait travailler le précepteur en arrière-plan.

        Args:
            job: Ce qu'on lui demande. Exécuté hors du fil Qt, plusieurs fois s'il faut patienter.
            on_done: Reçoit sa réponse, sur le fil Qt.
            on_problem: Reçoit la raison d'un échec, sur le fil Qt.

        Returns:
            `False` si l'élève n'a pas donné son accord : rien n'est parti.
        """
        if not self.is_allowed:
            return False
        self._request += 1
        self._is_working = True
        # Fil `daemon` : quitter Iris n'attend pas la réponse.
        threading.Thread(
            target=self._work,
            args=(self._request, translator.language, job, on_done, on_problem),
            name="tutor-ai",
            daemon=True,
        ).start()
        return True

    def forget(self) -> None:
        """N'attend plus la réponse en cours."""
        self._request += 1
        self._is_working = False
        self._cancelled.set()
        self._cancelled = threading.Event()

    def _teacher(self, language: str) -> Teacher:
        return Teacher(language, self._ask_if_allowed)

    def _ask_if_allowed(
        self,
        rules: str,
        text: str,
        schema: dict[str, Any],
        *,
        max_tokens: int,
        effort: Effort = "medium",
    ) -> dict[str, Any]:
        """Relit l'accord juste avant l'envoi : lire un cours et ses schémas prend du temps."""
        if not self.is_allowed:
            raise AiError(AiProblem.FAILED)
        return ask_ai(rules, text, schema, max_tokens=max_tokens, effort=effort)

    def _work(
        self,
        request: int,
        language: str,
        job: Callable[[Teacher], Any],
        on_done: Callable[[Any], None],
        on_problem: Callable[[AiProblem], None],
    ) -> None:
        try:
            answer = self._patiently(request, lambda: job(self._create_teacher(language)))
        except AiError as error:
            self._answered.emit(request, on_problem, error.problem)
        except Exception as error:
            # Jamais la trace : elle peut contenir le texte du cours.
            logger.error("Demande du Tutor à l'IA en échec : %s.", type(error).__name__)
            self._answered.emit(request, on_problem, AiProblem.FAILED)
        else:
            self._answered.emit(request, on_done, answer)

    def _patiently(self, request: int, job: Callable[[], T]) -> T:
        """Fait `job`, et le refait après la pause demandée par l'IA si elle est courte."""
        for _ in range(self._max_pauses):
            try:
                return job()
            except AiError as error:
                pause_s = error.retry_after_s
                if pause_s is None or pause_s > _MAX_PAUSE_S or request != self._request:
                    raise
                self._pausing.emit(request, math.ceil(pause_s))
                time.sleep(pause_s)
                # Demande abandonnée ou accord retiré pendant la pause : ne plus rien envoyer.
                if request != self._request or not self.is_allowed:
                    raise
        return job()

    def _on_pausing(self, request: int, pause_s: int) -> None:
        if request == self._request:
            self.paused.emit(pause_s)

    def _on_answered(self, request: int, callback: Callable[[Any], None], answer: object) -> None:
        if request == self._request:
            self._is_working = False
            callback(answer)
