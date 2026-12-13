"""Orchestrateur Focus Guard : relie détection, Pomodoro, bilan et classification IA.

Pilote tout via un unique `QTimer` sur le thread Qt principal — décision du
projet : pas de thread séparé pour le polling. Reste la seule dépendance
PyQt6 du module ; le reste (`detector.py`, `pomodoro.py`, les cas d'usage...)
est de la logique pure, testable sans Qt.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from modules.focus_guard import constants
from modules.focus_guard.adapters.groq_activity_classifier import GroqActivityClassifier
from modules.focus_guard.adapters.sqlite_activity_repository import SqliteActivityRepository
from modules.focus_guard.detector import (
    ActivityCategory,
    DistractionDetector,
    activity_label,
    build_alert_message,
    categorize,
    is_within_work_hours,
)
from modules.focus_guard.entities.activity_summary import DailySummary, WeeklySummary
from modules.focus_guard.mode import FocusMode
from modules.focus_guard.pomodoro import PomodoroPhase, PomodoroTimer
from modules.focus_guard.use_cases.activity_classifier import ActivityClassifier
from modules.focus_guard.use_cases.classify_activity import ClassifyActivity
from modules.focus_guard.use_cases.compute_daily_summary import ComputeDailySummary
from modules.focus_guard.use_cases.compute_weekly_summary import ComputeWeeklySummary
from modules.focus_guard.use_cases.track_activity_time import TrackActivityTime
from modules.focus_guard.window_watcher import ActiveWindow, get_active_window
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.security.keyring_manager import get_api_key

logger = logging.getLogger(__name__)

_BREAK_PHASES = (PomodoroPhase.SHORT_BREAK, PomodoroPhase.LONG_BREAK)


class FocusGuard(QObject):
    """Surveille l'activité, déclenche des alertes et pilote le Pomodoro.

    Focus Guard (surveillance) et Pomodoro sont deux systèmes indépendants :
    la détection de distraction continue pendant la phase de travail (et
    hors Pomodoro), mais se suspend pendant une pause — une distraction
    pendant la pause est un comportement légitime.
    """

    alert_triggered = pyqtSignal(str)
    pomodoro_phase_changed = pyqtSignal(object)  # PomodoroPhase
    mode_changed = pyqtSignal(object)  # FocusMode

    def __init__(
        self,
        *,
        track_activity_time: TrackActivityTime,
        compute_daily_summary: ComputeDailySummary,
        compute_weekly_summary: ComputeWeeklySummary,
        classify_activity: ClassifyActivity,
        window_provider: Callable[[], ActiveWindow | None] = get_active_window,
        now_provider: Callable[[], datetime] = datetime.now,
        parent: QObject | None = None,
    ) -> None:
        """Assemble l'orchestrateur à partir de ses cas d'usage (Dependency Inversion).

        Args:
            track_activity_time: Cas d'usage d'alimentation du bilan.
            compute_daily_summary: Cas d'usage de calcul du bilan du jour.
            compute_weekly_summary: Cas d'usage de calcul du bilan hebdomadaire.
            classify_activity: Cas d'usage d'arbitrage IA (niveau 2).
            window_provider: Source de la fenêtre active (remplaçable en test).
            now_provider: Source de l'horodatage courant (remplaçable en test,
                même raison que `window_provider` — déterminisme sans Qt réel).
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._track_activity_time = track_activity_time
        self._compute_daily_summary = compute_daily_summary
        self._compute_weekly_summary = compute_weekly_summary
        self._classify_activity = classify_activity
        self._window_provider = window_provider
        self._now_provider = now_provider

        self._detector = DistractionDetector()
        self._pomodoro = PomodoroTimer()
        self._mode = FocusMode.MONITORING
        self._manual_override_active = False
        self._last_poll_at: datetime | None = None

        self._timer = QTimer(self)
        self._timer.setInterval(constants.POLL_INTERVAL_MS)
        self._timer.timeout.connect(self._poll)

    def start(self) -> None:
        """Démarre la boucle de surveillance (idempotent)."""
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        """Arrête la boucle de surveillance."""
        self._timer.stop()

    @property
    def mode(self) -> FocusMode:
        """Mode actif (`MONITORING`/`POMODORO`/`DEEP_WORK`)."""
        return self._mode

    @property
    def manual_override_active(self) -> bool:
        """Indique si la surveillance est autorisée hors horaires de bureau."""
        return self._manual_override_active

    def set_manual_override(self, *, enabled: bool) -> None:
        """Autorise (ou non) la surveillance en dehors des horaires de bureau."""
        self._manual_override_active = enabled

    def set_mode(self, mode: FocusMode) -> None:
        """Change de mode actif, idempotent.

        Nettoie l'état du mode quitté avant d'appliquer le nouveau (ex. arrête
        le Pomodoro en cours si on quitte `POMODORO`).

        Args:
            mode: Nouveau mode à appliquer.
        """
        if mode is self._mode:
            return
        if self._mode is FocusMode.POMODORO:
            self._pomodoro.stop()
        self._mode = mode
        if mode is FocusMode.POMODORO:
            self._pomodoro.start(self._now_provider())
        self.mode_changed.emit(mode)

    @property
    def pomodoro_phase(self) -> PomodoroPhase:
        """Phase Pomodoro courante (`IDLE` si le mode Pomodoro n'est pas actif)."""
        return self._pomodoro.phase

    @property
    def pomodoro_cycle(self) -> int:
        """Nombre de phases de travail complétées dans le cycle Pomodoro courant."""
        return self._pomodoro.cycle

    def pomodoro_remaining_s(self, now: datetime | None = None) -> int:
        """Secondes restantes dans la phase Pomodoro courante."""
        return self._pomodoro.remaining_s(now or self._now_provider())

    def daily_summary(self, day: date | None = None) -> DailySummary:
        """Bilan d'activité agrégé d'un jour (aujourd'hui par défaut)."""
        return self._compute_daily_summary.execute(day)

    def weekly_summary(self, end_day: date | None = None) -> WeeklySummary:
        """Bilan d'activité agrégé des 7 jours glissants se terminant à `end_day`."""
        return self._compute_weekly_summary.execute(end_day)

    @property
    def ai_consent_granted(self) -> bool:
        """Indique si la classification IA (niveau 2) est autorisée à contacter Groq."""
        return self._classify_activity.is_consent_granted()

    def set_ai_consent(self, *, granted: bool) -> None:
        """Accorde ou révoque le consentement de classification IA (niveau 2)."""
        self._classify_activity.set_consent(granted=granted)

    def poll_now(self) -> None:
        """Déclenche un cycle de surveillance immédiatement (hors `QTimer`, utile en test)."""
        self._poll()

    def _poll(self) -> None:
        now = self._now_provider()
        if not self._should_run(now):
            return
        self._advance_pomodoro(now)
        if self._pomodoro_on_break():
            return

        window = self._window_provider()
        category = categorize(window) if window is not None else ActivityCategory.UNKNOWN
        label = activity_label(window) if window is not None else ""
        elapsed_s = self._poll_elapsed_s(now)

        self._detector.observe(window, category, now)
        self._track_activity_time.record(category, label, elapsed_s, now)

        if not self._detector.should_alert(now, self._current_threshold_s()):
            return

        confirmed = True
        if self._detector.requires_ai_confirmation:
            context = _build_classification_context(window, label)
            confirmed = self._classify_activity.confirm(context, default_if_unavailable=False)

        # Toujours enregistré, même si l'IA n'a pas confirmé : sans ça, le
        # cooldown/plafond ne s'applique jamais à une fenêtre ambiguë non
        # confirmée, et `_poll()` redemande une confirmation IA à CHAQUE
        # poll tant que le seuil reste dépassé (bug constaté : spam de
        # `ClassifyActivity.confirm()` toutes les `POLL_INTERVAL_MS`, qui
        # deviendrait un spam de l'API Groq dès qu'une clé est configurée).
        alert_index = self._detector.session.alerts_sent
        self._detector.record_alert_sent(now)
        if confirmed:
            self._show_alert(now, alert_index)

    def _show_alert(self, now: datetime, alert_index: int) -> None:
        """Émet l'alerte visible par l'utilisateur (popup) et met à jour le bilan.

        Args:
            now: Horodatage de l'alerte.
            alert_index: Rang de cette alerte dans la session (voir
                `detector.build_alert_message`) — capturé avant
                `record_alert_sent()` pour que le 1er vrai rappel affiché
                utilise bien le ton "1er rappel", pas "2e".
        """
        session = self._detector.session
        # `total_distracted_s()`, pas `current_app_distracted_s()` : zapper
        # d'une distraction à l'autre (jeu -> YouTube) ne doit pas donner
        # l'impression que le compteur repart à zéro, seule une vraie pause
        # productive de `DISTRACTION_RECOVERY_S` efface l'épisode (résistant
        # au zapping, voir `DistractionDetector.observe`).
        message = build_alert_message(
            session.activity_label, session.total_distracted_s(), alert_index
        )
        self._track_activity_time.record_alert(now)
        logger.info("Alerte Focus Guard déclenchée : %s", session.activity_label)
        self.alert_triggered.emit(message)

    def _should_run(self, now: datetime) -> bool:
        return self._manual_override_active or is_within_work_hours(now)

    def _advance_pomodoro(self, now: datetime) -> None:
        if self._mode is not FocusMode.POMODORO:
            return
        if self._pomodoro.advance_if_elapsed(now):
            self.pomodoro_phase_changed.emit(self._pomodoro.phase)

    def _pomodoro_on_break(self) -> bool:
        return self._mode is FocusMode.POMODORO and self._pomodoro.phase in _BREAK_PHASES

    def _current_threshold_s(self) -> int:
        if self._mode is FocusMode.POMODORO and self._pomodoro.phase is PomodoroPhase.WORK:
            return constants.DISTRACTION_THRESHOLD_POMODORO_S
        return constants.DISTRACTION_THRESHOLD_FREE_S

    def _poll_elapsed_s(self, now: datetime) -> int:
        if self._last_poll_at is None:
            self._last_poll_at = now
            return 0
        elapsed = int((now - self._last_poll_at).total_seconds())
        self._last_poll_at = now
        return max(0, elapsed)


def _build_classification_context(window: ActiveWindow | None, label: str) -> str:
    """Construit le contexte textuel envoyé à l'IA (niveau 2)."""
    if window is None:
        return label
    return (
        f"Application détectée : {label}. Process : {window.process_name}."
        f" Titre de fenêtre complet : {window.title}."
    )


def build_focus_guard(*, parent: QObject | None = None) -> FocusGuard:
    """Construit un `FocusGuard` prêt à l'emploi, avec ses adapters réels.

    Racine de composition (lit le trousseau Windows pour la clé Groq
    optionnelle, instancie les adapters SQLite) — à appeler depuis `main.py`
    ou un script de test manuel, jamais depuis un autre module métier
    (Dependency Inversion : seule la racine de composition connaît les
    adapters concrets).

    Returns:
        Un `FocusGuard` prêt à être démarré (`start()`). La classification IA
        niveau 2 reste disponible même sans clé Groq configurée : elle
        retombe alors silencieusement sur le niveau 1 (fail-open).
    """
    activity_repository = SqliteActivityRepository()
    consent_manager = ConsentManager(SqliteConsentRepository())

    classifier: ActivityClassifier | None = None
    api_key = get_api_key("groq")
    if api_key:
        classifier = GroqActivityClassifier(api_key)
    else:
        logger.info("Aucune clé Groq configurée — classification IA niveau 2 indisponible.")

    return FocusGuard(
        track_activity_time=TrackActivityTime(activity_repository),
        compute_daily_summary=ComputeDailySummary(activity_repository),
        compute_weekly_summary=ComputeWeeklySummary(activity_repository),
        classify_activity=ClassifyActivity(consent_manager, classifier),
        parent=parent,
    )
