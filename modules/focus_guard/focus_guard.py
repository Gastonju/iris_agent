"""Orchestrateur Focus Guard : relie détection, Pomodoro, bilan et classification IA.

Pilote tout via un unique `QTimer` sur le thread Qt principal — décision du
projet : pas de thread séparé pour le polling. Reste la seule dépendance
PySide6 du module ; le reste (`detector.py`, `pomodoro.py`, les cas d'usage...)
est de la logique pure, testable sans Qt.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import Future
from datetime import UTC, date, datetime, time, timedelta
from functools import partial

from PySide6.QtCore import QObject, QTimer, Signal

from modules.focus_guard import constants
from modules.focus_guard.adapters.groq_activity_classifier import GroqActivityClassifier
from modules.focus_guard.adapters.sqlite_activity_repository import SqliteActivityRepository
from modules.focus_guard.adapters.sqlite_work_list_repository import SqliteWorkListRepository
from modules.focus_guard.adapters.system_notifications_gateway import (
    system_notifications_gateway,
)
from modules.focus_guard.background import BackgroundRunner, run_in_thread
from modules.focus_guard.detector import (
    ActivityCategory,
    DistractionAlert,
    DistractionDetector,
    activity_key,
    activity_label,
    categorize,
    is_ignorable_window,
    is_lock_screen,
    is_within_work_hours,
    site_scope_label,
    work_key,
)
from modules.focus_guard.entities.activity_summary import (
    DailySummary,
    MonthlySummary,
    WeeklySummary,
)
from modules.focus_guard.entities.event_log import EventKind
from modules.focus_guard.mode import FocusMode
from modules.focus_guard.pomodoro import PomodoroPhase, PomodoroTimer
from modules.focus_guard.use_cases.activity_classifier import ActivityClassifier
from modules.focus_guard.use_cases.classify_activity import ClassifyActivity
from modules.focus_guard.use_cases.compute_daily_summary import ComputeDailySummary
from modules.focus_guard.use_cases.compute_monthly_summary import ComputeMonthlySummary
from modules.focus_guard.use_cases.compute_weekly_summary import ComputeWeeklySummary
from modules.focus_guard.use_cases.system_notification_controller import (
    SystemNotificationController,
)
from modules.focus_guard.use_cases.track_activity_time import TrackActivityTime
from modules.focus_guard.use_cases.verdict_cache_repository import VerdictCacheRepository
from modules.focus_guard.use_cases.work_list_repository import WorkListRepository
from modules.focus_guard.window_actions import (
    minimize_active_window,
    minimize_all_distracting_windows,
)
from modules.focus_guard.window_watcher import ActiveWindow, get_active_window
from shared.ai_client import connect_to_ai
from shared.ask_ai import AiError, AiProblem
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.use_cases.manage_consent import ConsentManager

# Jamais un titre de fenêtre ni un nom de site ici : ce journal n'est pas protégé, et ils
# disent ce que la personne lit. L'écran « Bilan » les montre.
logger = logging.getLogger(__name__)

# Phases sans travail attendu : `FINISHED` attend la réponse de l'utilisateur.
_REST_PHASES = (PomodoroPhase.SHORT_BREAK, PomodoroPhase.LONG_BREAK, PomodoroPhase.FINISHED)


class FocusGuard(QObject):
    """Surveille l'activité, déclenche des alertes et pilote le Pomodoro.

    Focus Guard (surveillance) et Pomodoro sont deux systèmes indépendants :
    la détection de distraction continue pendant la phase de travail (et
    hors Pomodoro), mais se suspend pendant une pause — une distraction
    pendant la pause est un comportement légitime.
    """

    alert_triggered = Signal(object)  # DistractionAlert
    # Deep Work vient de ranger une page déjà rangée la fois d'avant : peut-être une erreur.
    put_away_again = Signal(object)  # DistractionAlert
    work_list_changed = Signal()
    # Tout changement de phase, y compris démarrage (`WORK`) et arrêt (`IDLE`).
    pomodoro_phase_changed = Signal(object)  # PomodoroPhase
    mode_changed = Signal(object)  # FocusMode
    end_of_day_summary_triggered = Signal(object)  # DailySummary
    break_reminder_triggered = Signal(int)  # secondes de travail continu

    def __init__(
        self,
        *,
        track_activity_time: TrackActivityTime,
        compute_daily_summary: ComputeDailySummary,
        compute_weekly_summary: ComputeWeeklySummary,
        compute_monthly_summary: ComputeMonthlySummary,
        classify_activity: ClassifyActivity,
        work_list: WorkListRepository,
        window_provider: Callable[[], ActiveWindow | None] = get_active_window,
        now_provider: Callable[[], datetime] = datetime.now,
        notification_controller: SystemNotificationController | None = None,
        minimize_distraction: Callable[[], bool] = minimize_active_window,
        minimize_all_distracting: Callable[
            [Callable[[ActiveWindow], bool]], int
        ] = minimize_all_distracting_windows,
        verdict_cache: VerdictCacheRepository | None = None,
        run_in_background: BackgroundRunner = run_in_thread,
        parent: QObject | None = None,
    ) -> None:
        """Assemble l'orchestrateur à partir de ses cas d'usage (Dependency Inversion).

        Args:
            track_activity_time: Cas d'usage d'alimentation du bilan.
            compute_daily_summary: Cas d'usage de calcul du bilan du jour.
            compute_weekly_summary: Cas d'usage de calcul du bilan hebdomadaire.
            compute_monthly_summary: Cas d'usage de calcul du bilan mensuel.
            classify_activity: Cas d'usage d'arbitrage IA (niveau 2).
            work_list: Persistance de ce que l'utilisateur a marqué comme du travail.
            window_provider: Source de la fenêtre active (remplaçable en test).
            now_provider: Source de l'horodatage courant (remplaçable en test,
                même raison que `window_provider` — déterminisme sans Qt réel).
            notification_controller: Coupe/restaure les notifications
                système natives en Deep Work. `None` = l'implémentation
                réelle adaptée à l'OS courant (`system_notifications_gateway()`,
                défaut différé au corps de la fonction, pas à la signature,
                pour ne jamais toucher le registre/`gsettings` à l'import).
            minimize_distraction: Action déclenchée sur une distraction
                confirmée en Deep Work (remplaçable en test).
            minimize_all_distracting: Balayage de toutes les fenêtres
                distrayantes déjà ouvertes, déclenché une fois à l'entrée en
                Deep Work (remplaçable en test).
            verdict_cache: Persistance des verdicts IA (niveau 2) déjà rendus,
                par activité (`activity_key`) — survit aux redémarrages (remplaçable
                en test). `None` = `SqliteActivityRepository()` réelle (défaut
                différé au corps de la fonction, même raison que
                `notification_controller`).
            run_in_background: Exécute l'appel IA sans figer l'interface
                (synchrone en test).
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._track_activity_time = track_activity_time
        self._compute_daily_summary = compute_daily_summary
        self._compute_weekly_summary = compute_weekly_summary
        self._compute_monthly_summary = compute_monthly_summary
        self._classify_activity = classify_activity
        self._window_provider = window_provider
        self._now_provider = now_provider
        self._notification_controller = notification_controller or system_notifications_gateway()
        self._minimize_distraction = minimize_distraction
        self._minimize_all_distracting = minimize_all_distracting
        self._verdict_cache_repo = verdict_cache or SqliteActivityRepository()
        self._work_list_repo = work_list
        self._work_keys = work_list.load()
        self._run_in_background = run_in_background
        # Une seule demande de verdict IA à la fois : (fenêtre jugée, résultat à venir).
        self._pending_verdict: tuple[ActiveWindow, Future[bool | None]] | None = None
        # Par `activity_key` : secondes vues sur une fenêtre inconnue, en attente de son verdict.
        self._unresolved_s: dict[str, int] = {}
        self._verdict_retry_at: dict[str, datetime] = {}
        # Demandes faites à l'IA ce jour-là, et moment avant lequel ne plus rien lui demander.
        self._ai_day: date | None = None
        self._ai_requests = 0
        self._ai_stopped_until = datetime.min

        self._detector = DistractionDetector()
        self._pomodoro = PomodoroTimer()
        self._mode = FocusMode.MONITORING
        self._surveillance_override: bool | None = None
        self._last_poll_at: datetime | None = None
        self._last_tick_at: datetime | None = None
        self._notifications_suppressed = False
        self._office_hours_start_h = constants.WORK_HOURS_START_H
        self._office_hours_end_h = constants.WORK_HOURS_END_H
        self._popup_auto_close_ms = constants.POPUP_AUTO_DISMISS_MS
        self._end_of_day_summary_enabled = True
        # Jour vu avant la fin des horaires de bureau et pas encore récapitulé.
        self._open_workday: date | None = None
        self._break_reminder_enabled = True
        self._work_streak_started_at: datetime | None = None
        # Scope (libellé exact OU nom de site, voir `site_scope_label`) ->
        # instant d'expiration du mute (voir `snooze_alerts_for`).
        self._muted_until: dict[str, datetime] = {}
        self._last_alert_site_scope: str | None = None
        # Deep Work : début de la distraction à l'écran, et dernière comptée au bilan.
        self._on_screen_since: datetime | None = None
        self._put_away_label: str | None = None
        self._last_put_away_key: str | None = None

        self._timer = QTimer(self)
        self._timer.setInterval(constants.POLL_INTERVAL_MS)
        self._timer.timeout.connect(self._poll)

    def start(self) -> None:
        """Démarre la surveillance, dans le mode choisi (idempotent)."""
        if self.is_running:
            return
        self._timer.start()
        self._apply_mode()

    def stop(self) -> None:
        """Arrête la surveillance et rend ses notifications au système (idempotent).

        À appeler aussi à la fermeture de l'app : sans ça, quitter en Deep Work
        laissait les notifications du système coupées.
        """
        self._timer.stop()
        self._last_tick_at = None
        self._interrupt_observation()
        self._stop_pomodoro()
        self._set_notifications_suppressed(False)

    @property
    def is_running(self) -> bool:
        """Indique si la boucle de surveillance (`QTimer`) est active."""
        return self._timer.isActive()

    @property
    def is_watching(self) -> bool:
        """Indique si les distractions déclenchent une alerte en ce moment.

        Le temps peut être compté sans alerte (voir `_alerts_allowed`).
        """
        return self.is_running and self._alerts_allowed(self._now_provider())

    @property
    def mode(self) -> FocusMode:
        """Mode actif (`MONITORING`/`POMODORO`/`DEEP_WORK`)."""
        return self._mode

    @property
    def alert_threshold_s(self) -> int:
        """Secondes de distraction avant une alerte (ou le rangement, en Deep Work)."""
        if self._mode is FocusMode.DEEP_WORK:
            return constants.DISTRACTION_THRESHOLD_DEEP_WORK_S
        if self._mode is FocusMode.POMODORO:
            return min(
                constants.DISTRACTION_THRESHOLD_POMODORO_S,
                self._pomodoro.work_duration_s // constants.POMODORO_THRESHOLD_DIVISOR,
            )
        return constants.DISTRACTION_THRESHOLD_FREE_S

    @property
    def surveillance_override(self) -> bool | None:
        """Forçage manuel de la surveillance.

        `None` = automatique (alertes aux horaires de bureau en mode Libre, à
        toute heure en Pomodoro et en Deep Work), `True` = alertes même hors
        horaires, `False` = ni alerte ni temps compté, dans tous les cas.
        """
        return self._surveillance_override

    def set_surveillance_override(self, override: bool | None) -> None:
        """Force la surveillance active, inactive, ou revient à l'automatique.

        Args:
            override: `True`/`False` pour forcer, `None` pour revenir au
                comportement par défaut (voir `surveillance_override`).
        """
        self._surveillance_override = override
        if self.is_running:
            self._apply_deep_work()

    @property
    def office_hours(self) -> tuple[int, int]:
        """Plage horaire des alertes par défaut : `(heure_début, heure_fin)`.

        Ignorée tant que `surveillance_override` force un état, en Pomodoro et
        en Deep Work (voir `_alerts_allowed`).
        """
        return (self._office_hours_start_h, self._office_hours_end_h)

    def set_office_hours(self, start_h: int, end_h: int) -> None:
        """Change la plage horaire des alertes par défaut.

        Args:
            start_h: Heure de début, incluse (0-23).
            end_h: Heure de fin, exclue (0-23).

        Raises:
            ValueError: Si une heure est hors 0-23, ou si `start_h >= end_h`.
        """
        if not (0 <= start_h <= 23 and 0 <= end_h <= 23):
            raise ValueError(f"Heures hors plage 0-23 : start_h={start_h}, end_h={end_h}.")
        if start_h >= end_h:
            raise ValueError(f"start_h doit être < end_h (reçu {start_h}h-{end_h}h).")
        self._office_hours_start_h = start_h
        self._office_hours_end_h = end_h

    @property
    def pomodoro_durations_min(self) -> tuple[int, int, int]:
        """Durées courantes (minutes) : (travail, pause courte, pause longue)."""
        durations = self._pomodoro.phase_durations_s
        return (
            durations[PomodoroPhase.WORK] // 60,
            durations[PomodoroPhase.SHORT_BREAK] // 60,
            durations[PomodoroPhase.LONG_BREAK] // 60,
        )

    def set_pomodoro_durations(
        self, *, work_min: int, short_break_min: int, long_break_min: int
    ) -> None:
        """Change les durées des 3 phases Pomodoro (voir `PomodoroTimer.set_durations`).

        Raises:
            ValueError: Si une des 3 durées est inférieure à 1 minute.
        """
        self._pomodoro.set_durations(
            work_min=work_min, short_break_min=short_break_min, long_break_min=long_break_min
        )

    @property
    def pomodoro_cycles_setting(self) -> tuple[int, int]:
        """Réglage courant : (sessions par cycle, cycles enchaînés avant la question)."""
        return (self._pomodoro.sessions_per_cycle, self._pomodoro.cycles)

    def set_pomodoro_cycles(self, *, sessions_per_cycle: int, cycles: int) -> None:
        """Change le nombre de sessions par cycle et de cycles (voir `PomodoroTimer.set_cycles`).

        Raises:
            ValueError: Si une valeur est hors plage.
        """
        self._pomodoro.set_cycles(sessions_per_cycle=sessions_per_cycle, cycles=cycles)

    @property
    def popup_auto_close_ms(self) -> int:
        """Délai avant fermeture automatique d'une popup d'alerte/de phase, en millisecondes."""
        return self._popup_auto_close_ms

    def set_popup_auto_close_s(self, seconds: int) -> None:
        """Change le délai de fermeture automatique des popups (en secondes, borné 1-3600).

        Args:
            seconds: Nouveau délai, en secondes.

        Raises:
            ValueError: Si `seconds` est hors de la plage 1-3600 (1 h).
        """
        if not (1 <= seconds <= 3600):
            raise ValueError(f"Délai de fermeture hors plage 1-3600 s (reçu {seconds}).")
        self._popup_auto_close_ms = seconds * 1000

    @property
    def end_of_day_summary_enabled(self) -> bool:
        """Indique si le popup récapitulatif de fin de journée est activé."""
        return self._end_of_day_summary_enabled

    def set_end_of_day_summary_enabled(self, enabled: bool) -> None:
        """Active ou désactive le popup récapitulatif de fin de journée."""
        self._end_of_day_summary_enabled = enabled

    @property
    def break_reminder_enabled(self) -> bool:
        """Indique si le rappel de pause est activé."""
        return self._break_reminder_enabled

    def set_break_reminder_enabled(self, enabled: bool) -> None:
        """Active ou désactive le rappel de pause."""
        self._break_reminder_enabled = enabled

    @property
    def current_alert_label(self) -> str:
        """Libellé exact de l'alerte en cours (valide depuis un handler de `alert_triggered`)."""
        return self._detector.session.activity_label

    @property
    def current_alert_site_scope(self) -> str | None:
        """Scope "site" (ex. YouTube) de l'alerte en cours, ou `None` si non applicable.

        Même restriction d'usage que `current_alert_label` : à lire depuis
        un handler de `alert_triggered`, pas après coup (reflète la
        dernière alerte émise, pas l'état courant de la fenêtre active).
        """
        return self._last_alert_site_scope

    def snooze_alerts_for(self, scope: str, now: datetime | None = None) -> None:
        """Met en pause les alertes pour `scope` pendant `ALERT_SNOOZE_MINUTES`.

        `scope` est soit `current_alert_label` (ignorer cette app/fenêtre
        précise), soit `current_alert_site_scope` (ignorer tout le site) —
        les deux vivent dans le même dict, une seule mécanique de mute pour
        les deux granularités (DRY). N'affecte que le déclenchement visible
        de l'alerte (popup / minimisation Deep Work) : le temps continue
        d'être compté normalement dans le bilan (voir `_poll`).

        Args:
            scope: Le libellé ou le nom de site à mettre en pause.
            now: Horodatage de départ du mute (`now_provider()` par défaut).
        """
        self._muted_until[scope] = (now or self._now_provider()) + timedelta(
            minutes=constants.ALERT_SNOOZE_MINUTES
        )

    @property
    def work_list(self) -> tuple[str, ...]:
        """Pages et applis marquées « C'est du travail », par ordre alphabétique."""
        return tuple(sorted(self._work_keys, key=str.casefold))

    def mark_as_work(self, key: str) -> None:
        """Retient, sans limite de durée, qu'une page ou une appli est du travail.

        L'épisode en cours est oublié : il reposait sur cette erreur. Le temps
        déjà compté au bilan n'est pas réécrit.

        Args:
            key: Page ou appli concernée (`DistractionAlert.work_key`).
        """
        self._work_list_repo.add(key)
        self._work_keys.add(key)
        self._forget_distraction()
        self.work_list_changed.emit()

    def unmark_as_work(self, key: str) -> None:
        """Annule `mark_as_work` : Iris juge de nouveau cette page ou cette appli."""
        self._work_list_repo.remove(key)
        self._work_keys.discard(key)
        self.work_list_changed.emit()

    def _is_known_distraction(self, window: ActiveWindow) -> bool:
        """Distraction reconnue sans IA : interroger Groq pour chaque fenêtre serait excessif."""
        return (
            work_key(window) not in self._work_keys
            and categorize(window) is ActivityCategory.DISTRACTING
        )

    def _is_muted(self, scope: str, now: datetime) -> bool:
        expires_at = self._muted_until.get(scope)
        return expires_at is not None and now < expires_at

    def _cached_verdict(self, key: str) -> bool | None:
        """Dernier verdict IA (niveau 2) connu pour `key`, persisté (`VerdictCacheRepository`).

        Sans ce cache, rester sur LA MÊME fenêtre (ex. une vidéo YouTube
        regardée en entier) redemande un verdict à Groq à chaque fois que le
        seuil d'alerte est de nouveau franchi — observé : 3 appels Groq
        identiques pour le même titre de vidéo en une seule session (retour
        de Gaston, 2026-12-15). Persisté (pas seulement en mémoire) et sans
        expiration : une fenêtre déjà tranchée, même un autre jour ou après
        un redémarrage, ne redemande plus jamais de verdict (retour de
        Gaston, 2026-12-15 : "pas besoin de refaire un appel API"). Changer
        de vidéo/page change `key`, donc redemande naturellement un verdict
        frais — volontairement pas de cache "par site" (le site scope sert
        uniquement au mute, voir `site_scope_label`, pas à la classification :
        le contenu diffère d'une vidéo à l'autre sur un même site).

        Args:
            key: Nom complet de l'activité (`activity_key`).

        Returns:
            Le verdict mis en cache, ou `None` s'il n'y en a pas.
        """
        return self._verdict_cache_repo.get_cached_verdict(key)

    def _cache_verdict(self, key: str, verdict: bool) -> None:
        """Mémorise durablement un verdict IA frais pour `key`."""
        self._verdict_cache_repo.cache_verdict(key, verdict)

    def clear_verdict_cache(self) -> None:
        """Vide le cache de verdicts IA (réglage "Vider le cache", écran Réglages).

        Chaque fenêtre `UNKNOWN` redemandera un verdict frais à Groq à son
        prochain passage — n'affecte jamais les apps déjà tranchées au
        niveau 1 (`categorize()`), qui n'ont jamais touché ce cache.
        """
        self._verdict_cache_repo.clear_all_verdicts()
        self._verdict_retry_at.clear()

    def clear_history(self) -> None:
        """Efface tout l'historique : activité, alertes, journal et verdicts de l'IA.

        La liste « Pages et applis de travail » et les réglages restent : la
        personne les a choisis.

        Raises:
            sqlite3.Error: Effacement impossible, par exemple base occupée. La
                mémoire d'Iris est alors inchangée ; recommencer suffit.
        """
        self._track_activity_time.clear_history()
        self._interrupt_observation()
        # Une réponse encore attendue de l'IA parlerait d'une page oubliée.
        self._pending_verdict = None
        self._verdict_retry_at.clear()
        self._last_alert_site_scope = None
        self._last_put_away_key = None

    def set_mode(self, mode: FocusMode) -> None:
        """Change de mode actif, idempotent.

        Nettoie l'état du mode quitté avant d'appliquer le nouveau (ex. arrête
        le Pomodoro en cours si on quitte `POMODORO`, restaure les
        notifications Windows si on quitte `DEEP_WORK`). Module éteint, le mode
        est seulement retenu : il s'applique au prochain `start()`.

        Args:
            mode: Nouveau mode à appliquer.
        """
        if mode is self._mode:
            return
        self._stop_pomodoro()
        self._mode = mode
        if self.is_running:
            self._apply_mode()
        self.mode_changed.emit(mode)

    def _apply_mode(self) -> None:
        """Met en marche le mode courant : notifications, minuteur, rangement."""
        self._apply_deep_work()
        if self._mode is FocusMode.POMODORO:
            self._start_pomodoro()

    def _apply_deep_work(self) -> None:
        """Coupe les notifications et range les distractions, ou rend ses notifications au système.

        Surveillance forcée inactive : rien n'est coupé ni rangé. Sinon les notifications
        restaient coupées à chaque lancement, sous « Surveillance en pause ».
        """
        is_deep = self._mode is FocusMode.DEEP_WORK and self._surveillance_override is not False
        if is_deep == self._notifications_suppressed:
            return
        self._set_notifications_suppressed(is_deep)
        if is_deep:
            # Rangement immédiat de ce qui traîne déjà en arrière-plan (ex.
            # Steam, Xbox Game Bar) — pas seulement la fenêtre regardée au
            # moment d'une future alerte (retour de Gaston, 2026-12-15).
            self._last_put_away_key = None
            self._minimize_all_distracting(self._is_known_distraction)

    @property
    def pomodoro_phase(self) -> PomodoroPhase:
        """Phase Pomodoro courante (`IDLE` si le mode Pomodoro n'est pas actif)."""
        return self._pomodoro.phase

    @property
    def pomodoro_phase_duration_s(self) -> int:
        """Durée totale de la phase Pomodoro courante, en secondes."""
        return self._pomodoro.phase_duration_s

    @property
    def pomodoro_session(self) -> int:
        """Rang de la session de travail dans le cycle courant (0 si arrêté)."""
        return self._pomodoro.session

    @property
    def pomodoro_cycle(self) -> int:
        """Rang du cycle courant (0 si arrêté)."""
        return self._pomodoro.cycle

    def start_new_pomodoro_cycle(self) -> None:
        """Repart pour les cycles configurés, si le Pomodoro attend une réponse (`FINISHED`)."""
        if self._pomodoro.phase is PomodoroPhase.FINISHED:
            self._start_pomodoro()

    def pomodoro_remaining_s(self, now: datetime | None = None) -> int:
        """Secondes restantes dans la phase Pomodoro courante."""
        return self._pomodoro.remaining_s(now or self._now_provider())

    def daily_summary(self, day: date | None = None) -> DailySummary:
        """Bilan d'activité agrégé d'un jour (aujourd'hui par défaut)."""
        return self._compute_daily_summary.execute(day)

    def weekly_summary(self, end_day: date | None = None) -> WeeklySummary:
        """Bilan d'activité agrégé des 7 jours glissants se terminant à `end_day`."""
        return self._compute_weekly_summary.execute(end_day)

    def monthly_summary(self, end_day: date | None = None) -> MonthlySummary:
        """Bilan d'activité agrégé des 30 jours glissants se terminant à `end_day`."""
        return self._compute_monthly_summary.execute(end_day)

    @property
    def ai_consent_granted(self) -> bool:
        """Indique si la classification IA (niveau 2) est autorisée à contacter Groq."""
        return self._classify_activity.is_consent_granted()

    def set_ai_consent(self, *, granted: bool) -> None:
        """Accorde ou révoque le consentement de classification IA (niveau 2)."""
        self._classify_activity.set_consent(granted=granted)
        self._verdict_retry_at.clear()

    def poll_now(self) -> None:
        """Déclenche un cycle de surveillance immédiatement (hors `QTimer`, utile en test)."""
        self._poll()

    def _start_pomodoro(self) -> None:
        self._pomodoro.start(self._now_provider())
        self.pomodoro_phase_changed.emit(self._pomodoro.phase)

    def _stop_pomodoro(self) -> None:
        if self._pomodoro.phase is PomodoroPhase.IDLE:
            return
        self._pomodoro.stop()
        self.pomodoro_phase_changed.emit(self._pomodoro.phase)

    def _set_notifications_suppressed(self, suppressed: bool) -> None:
        # Appelé à chaque changement de mode : ne touche le système que si nécessaire.
        if suppressed == self._notifications_suppressed:
            return
        self._notifications_suppressed = suppressed
        if suppressed:
            self._notification_controller.suppress_all()
        else:
            self._notification_controller.restore()

    def _interrupt_observation(self) -> None:
        """Oublie l'épisode en cours après une interruption (arrêt, pause, hors plage, veille).

        Le temps écoulé pendant une interruption n'a été observé par personne :
        sans cette remise à zéro, le premier poll suivant l'attribuait en bloc
        à la fenêtre affichée à cet instant.
        """
        self._last_poll_at = None
        self._forget_distraction()
        self._work_streak_started_at = None
        self._unresolved_s.clear()

    def _forget_distraction(self) -> None:
        self._detector = DistractionDetector()
        self._on_screen_since = None
        self._put_away_label = None

    def _poll(self) -> None:
        now = self._now_provider()
        if self._last_tick_at is not None:
            if (now - self._last_tick_at).total_seconds() > constants.MAX_POLL_GAP_S:
                self._interrupt_observation()
        self._last_tick_at = now
        self._collect_verdict(now)
        # Le minuteur avance toujours, même surveillance forcée inactive.
        self._advance_pomodoro(now)
        alerts_allowed = self._alerts_allowed(now)
        forced_off = self._surveillance_override is False
        if not forced_off and self._pomodoro.phase not in _REST_PHASES:
            self._watch_window(now, alerts_allowed=alerts_allowed)
        else:
            self._interrupt_observation()
        # Après l'observation : ces messages passent derrière une alerte ou un
        # changement de phase survenus au même instant (voir `popups.py`).
        self._maybe_trigger_end_of_day_summary(now)
        self._maybe_trigger_break_reminder(now, alerts_allowed=alerts_allowed)

    def _watch_window(self, now: datetime, *, alerts_allowed: bool) -> None:
        """Compte le temps de la fenêtre active et déclenche, si besoin, l'alerte de distraction.

        Args:
            now: Horodatage courant.
            alerts_allowed: `False` pour seulement compter (voir `_alerts_allowed`).
        """
        window = self._window_provider()
        if window is not None and is_lock_screen(window):
            # Sinon un ordinateur verrouillé et laissé allumé ajoutait la nuit au bilan.
            self._interrupt_observation()
            return
        if window is not None and is_ignorable_window(window):
            # Vue utilitaire sans contenu observable (ex. popup "Picture-in-
            # picture" de Chrome/Edge quand on quitte un onglet vidéo pour un
            # autre) : on ignore le poll entièrement plutôt que de la
            # catégoriser, voir `constants.IGNORED_WINDOW_TITLES`.
            logger.info("Poll ignoré (fenêtre utilitaire sans contenu observable).")
            return
        label = activity_label(window) if window is not None else ""
        category = self._resolve_category(window)
        site_scope = site_scope_label(window) if window is not None else None
        elapsed_s = self._poll_elapsed_s(now)

        if alerts_allowed:
            self._detector.observe(window, category, now)
        else:
            # La soirée ne doit pas déclencher d'alerte dès la reprise des horaires.
            self._forget_distraction()
        self._track_activity_time.record(category, label, elapsed_s, now)
        if window is not None and category is ActivityCategory.UNKNOWN:
            key = activity_key(window)
            self._unresolved_s[key] = self._unresolved_s.get(key, 0) + elapsed_s
            self._request_verdict_if_due(window, now)

        # Une fenêtre inconnue sans verdict n'alerte jamais : rien ne prouve
        # que c'est une distraction.
        if window is None or not self._detector.is_distracted_now:
            self._on_screen_since = None
            self._put_away_label = None
            return
        # "Ignorer" côté popup (voir `snooze_alerts_for`) : ni popup/
        # minimisation, ni compteur d'alerte, ni entrée de journal — comme
        # si l'alerte n'avait jamais atteint ce stade. Le temps reste compté
        # normalement dans le bilan (déjà fait via `record()` plus haut).
        muted = self._is_muted(label, now) or (
            site_scope is not None and self._is_muted(site_scope, now)
        )
        if self._mode is FocusMode.DEEP_WORK:
            if not muted:
                self._put_distraction_away(window, label, now)
            return
        if not self._detector.should_alert(now, self.alert_threshold_s):
            return
        if muted:
            self._detector.record_silent_check(now)
            logger.info(
                "Alerte ignorée (mise en pause par l'utilisateur) : %d s de distraction.",
                self._detector.session.total_distracted_s(),
            )
            return
        alert_index = self._detector.session.alerts_sent
        self._detector.record_alert_sent(now)
        self._last_alert_site_scope = site_scope
        self._track_activity_time.record_event(
            EventKind.ALERT_SENT, self._detector.session.activity_label, now
        )
        self._show_alert(window, now, alert_index)

    def _put_distraction_away(self, window: ActiveWindow, label: str, now: datetime) -> None:
        """Minimise une distraction restée à l'écran (Deep Work), autant de fois qu'il le faut.

        Ni cooldown ni plafond, contrairement aux popups : rouvrir aussitôt la
        distraction suffisait à la garder à l'écran. Pas de popup non plus, elle
        interromprait l'utilisateur pour une action déjà faite — sauf si la même
        page revient : c'est peut-être du travail (`put_away_again`).

        Le délai repart après chaque rangement : une fenêtre rouverte entre deux
        polls doit aussi laisser le temps de changer d'onglet. Une fenêtre qui
        refuse de se réduire est donc retentée régulièrement, mais ne compte
        qu'une fois au bilan tant qu'elle reste à l'écran.

        Args:
            window: Distraction affichée.
            label: Son libellé.
            now: Horodatage courant.
        """
        if self._on_screen_since is None:
            self._on_screen_since = now
        on_screen_s = int((now - self._on_screen_since).total_seconds())
        if on_screen_s < self.alert_threshold_s:
            return
        self._minimize_distraction()
        self._on_screen_since = None
        # Avant le test suivant : rouvrir la page en moins d'un poll est le cas le plus courant.
        previous_key, self._last_put_away_key = self._last_put_away_key, work_key(window)
        if previous_key == self._last_put_away_key:
            self.put_away_again.emit(self._build_alert(window, level=0))
        if label == self._put_away_label:
            return
        self._put_away_label = label
        self._track_activity_time.record_event(EventKind.ALERT_SENT, label, now)
        self._track_activity_time.record_alert(now)
        logger.info(
            "Deep Work : distraction minimisée automatiquement, après %d s à l'écran.", on_screen_s
        )

    def _resolve_category(self, window: ActiveWindow | None) -> ActivityCategory:
        """Catégorie d'une fenêtre : choix de l'utilisateur, mots-clés, puis verdict IA connu."""
        if window is None:
            return ActivityCategory.UNKNOWN
        if work_key(window) in self._work_keys:
            return ActivityCategory.PRODUCTIVE
        category = categorize(window)
        if category is not ActivityCategory.UNKNOWN:
            return category
        verdict = self._cached_verdict(activity_key(window))
        if verdict is None:
            return category
        return ActivityCategory.DISTRACTING if verdict else ActivityCategory.PRODUCTIVE

    def _request_verdict_if_due(self, window: ActiveWindow, now: datetime) -> None:
        """Demande à l'IA, en arrière-plan, le verdict d'une fenêtre inconnue restée à l'écran.

        Demandé après quelques secondes (`AI_CLASSIFICATION_DELAY_S`), sans
        attendre le seuil d'alerte : sinon le bilan n'affichait rien de cette
        fenêtre pendant une heure. Le verdict est ensuite gardé (voir
        `_cached_verdict`), donc un seul appel par titre de fenêtre. Une fois les
        demandes du jour épuisées (`_may_ask_ai`), une fenêtre reste inconnue : ni
        alerte, ni temps au bilan.
        """
        if self._pending_verdict is not None:
            return
        if not self._may_ask_ai(now):
            # Sinon le temps d'aujourd'hui tomberait d'un bloc dans le bilan de demain.
            self._unresolved_s.clear()
            return
        key = activity_key(window)
        retry_at = self._verdict_retry_at.get(key)
        if retry_at is not None and now < retry_at:
            return
        # Le seuil d'alerte n'est plus court que dans les sessions raccourcies de `--fast`.
        if self._unresolved_s[key] < min(
            constants.AI_CLASSIFICATION_DELAY_S, self.alert_threshold_s
        ):
            return
        context = _build_classification_context(window, activity_label(window))
        ask = partial(self._classify_activity.confirm_verdict, context)
        if self.ai_consent_granted:
            self._ai_requests += 1
            if self._ai_requests == constants.AI_MAX_DAILY_REQUESTS:
                logger.info("Dernière demande à l'IA pour aujourd'hui.")
        self._pending_verdict = (window, self._run_in_background(ask))
        # Réponse parfois immédiate (IA non configurée, exécution synchrone).
        self._collect_verdict(now)

    def _may_ask_ai(self, now: datetime) -> bool:
        """Indique si Focus Guard peut encore faire une demande à l'IA aujourd'hui.

        Les demandes d'une personne sont comptées tous modules réunis : lire
        soixante pages ne doit pas priver les autres modules de l'IA.
        """
        if now.date() != self._ai_day:
            self._ai_day = now.date()
            # Relu dans le journal : relancer Iris ne redonne pas de demandes.
            self._ai_requests = self._track_activity_time.count_ai_verdicts(self._ai_day)
        return now >= self._ai_stopped_until and self._ai_requests < constants.AI_MAX_DAILY_REQUESTS

    def _record_refusal(self, error: AiError, now: datetime) -> None:
        """Rend une demande que l'IA n'a pas servie, et s'arrête si sa limite du jour est atteinte.

        Args:
            error: Raison donnée par l'IA.
            now: Horodatage courant.
        """
        self._ai_requests -= 1
        if error.problem is not AiProblem.LIMIT_REACHED:
            return
        if error.retry_after_s is not None and error.retry_after_s <= constants.AI_SHORT_WAIT_S:
            return
        self._ai_stopped_until = _next_utc_midnight(now)
        logger.info("Limite du jour de l'IA atteinte : plus aucune demande avant demain.")

    def _collect_verdict(self, now: datetime) -> None:
        """Applique la réponse de l'IA si elle est arrivée."""
        if self._pending_verdict is None:
            return
        window, future = self._pending_verdict
        if not future.done():
            return
        self._pending_verdict = None
        try:
            verdict = future.result()
        except AiError as error:
            self._record_refusal(error, now)
            verdict = None
        if verdict is None:
            # Indisponible (réseau, consentement, clé) : pas de nouvelle
            # demande pour ce titre avant un moment.
            self._verdict_retry_at[activity_key(window)] = now + timedelta(
                seconds=constants.ALERT_COOLDOWN_S
            )
            return
        self._apply_verdict(window, verdict, now)

    def _apply_verdict(self, window: ActiveWindow, verdict: bool, now: datetime) -> None:
        """Mémorise un verdict IA et rattrape au bilan le temps vu avant son arrivée.

        Un verdict légitime retire aussi ce temps du chrono d'alerte (voir
        `DistractionDetector.discount_confirmed_productive_s`) ; un verdict de
        distraction le conserve même si l'utilisateur change ensuite de fenêtre.

        Args:
            window: Fenêtre jugée, peut-être déjà quittée.
            verdict: `True` si c'est une distraction.
            now: Horodatage courant.
        """
        key, label = activity_key(window), activity_label(window)
        self._cache_verdict(key, verdict)
        category = ActivityCategory.DISTRACTING if verdict else ActivityCategory.PRODUCTIVE
        waiting_s = self._unresolved_s.pop(key, 0)
        self._track_activity_time.record(category, label, waiting_s, now)
        event_kind = (
            EventKind.AI_CONFIRMED_DISTRACTING if verdict else EventKind.AI_CONFIRMED_PRODUCTIVE
        )
        self._track_activity_time.record_event(event_kind, label, now)
        logger.info("Verdict IA compté au bilan : %s, %d s d'attente.", category.value, waiting_s)
        session = self._detector.session
        # Fenêtre déjà quittée : son temps non résolu est déjà sorti de l'épisode.
        if session.activity_key != key or not session.requires_ai_confirmation:
            return
        if verdict:
            self._detector.mark_current_app_confirmed_distracting()
        else:
            self._detector.discount_confirmed_productive_s(self._detector.unflushed_distracted_s())
        self._detector.mark_distracted_seconds_flushed()

    def _show_alert(self, window: ActiveWindow, now: datetime, alert_index: int) -> None:
        """Émet l'alerte visible par l'utilisateur (popup) et met à jour le bilan.

        Args:
            window: Distraction affichée.
            now: Horodatage de l'alerte.
            alert_index: Rang de cette alerte dans la session (voir
                `detector.build_alert_message`) — capturé avant
                `record_alert_sent()` pour que le 1er vrai rappel affiché
                utilise bien le ton "1er rappel", pas "2e".
        """
        alert = self._build_alert(window, level=min(alert_index, 2))
        self._track_activity_time.record_alert(now)
        logger.info(
            "Alerte Focus Guard déclenchée : niveau %d, %d s de distraction.",
            alert.level,
            alert.total_s,
        )
        self.alert_triggered.emit(alert)

    def _build_alert(self, window: ActiveWindow, *, level: int) -> DistractionAlert:
        session = self._detector.session
        # `total_distracted_s()`, pas `current_app_distracted_s()` : zapper
        # d'une distraction à l'autre (jeu -> YouTube) ne doit pas donner
        # l'impression que le compteur repart à zéro, seule une vraie pause
        # productive de `DISTRACTION_RECOVERY_S` efface l'épisode (résistant
        # au zapping, voir `DistractionDetector.observe`).
        return DistractionAlert(
            app_label=session.activity_label,
            site_scope=site_scope_label(window),
            work_key=work_key(window),
            total_s=session.total_distracted_s(),
            level=level,
        )

    def _alerts_allowed(self, now: datetime) -> bool:
        """Indique si une distraction peut déclencher une alerte à cet instant.

        Hors horaires de bureau, le mode Libre compte le temps sans rien
        afficher (demande de Gaston, 2026-12-25).
        """
        if self._surveillance_override is not None:
            return self._surveillance_override
        if self._mode is not FocusMode.MONITORING:
            # Pomodoro et Deep Work sont lancés exprès : ils agissent à toute heure.
            return True
        return is_within_work_hours(now, self._office_hours_start_h, self._office_hours_end_h)

    def _maybe_trigger_end_of_day_summary(self, now: datetime) -> None:
        """Émet `end_of_day_summary_triggered` quand l'heure de fin est franchie, Iris ouverte.

        Lancer Iris après la fin des horaires n'affiche rien : sans cette
        condition, le récapitulatif réapparaissait à chaque ouverture en soirée.
        """
        if now.hour < self._office_hours_end_h:
            self._open_workday = now.date()
            return
        if self._open_workday != now.date():
            return
        self._open_workday = None
        if self._end_of_day_summary_enabled:
            self.end_of_day_summary_triggered.emit(self.daily_summary(now.date()))

    def _maybe_trigger_break_reminder(self, now: datetime, *, alerts_allowed: bool) -> None:
        """Émet `break_reminder_triggered` après une période prolongée de travail sans pause.

        Récurrent, toutes les `constants.BREAK_REMINDER_INTERVAL_S`. Jamais
        pendant une distraction avérée (on ne conseille pas une pause à
        quelqu'un qu'on renvoie au travail) ; une distraction d'au moins
        `DISTRACTION_RECOVERY_S` vaut coupure et remet le chrono à zéro.
        Désactivé en mode Pomodoro, qui a déjà ses propres pauses.
        """
        if self._mode is FocusMode.POMODORO or not alerts_allowed:
            self._work_streak_started_at = None
            return
        if self._detector.is_distracted_now:
            if self._detector.session.total_distracted_s() >= constants.DISTRACTION_RECOVERY_S:
                self._work_streak_started_at = None
            return
        if self._work_streak_started_at is None:
            self._work_streak_started_at = now
            return
        streak_s = int((now - self._work_streak_started_at).total_seconds())
        if streak_s < constants.BREAK_REMINDER_INTERVAL_S:
            return
        self._work_streak_started_at = now
        if self._break_reminder_enabled:
            self.break_reminder_triggered.emit(streak_s)

    def _advance_pomodoro(self, now: datetime) -> None:
        if self._mode is not FocusMode.POMODORO:
            return
        if self._pomodoro.advance_if_elapsed(now):
            self.pomodoro_phase_changed.emit(self._pomodoro.phase)

    def _poll_elapsed_s(self, now: datetime) -> int:
        if self._last_poll_at is None:
            self._last_poll_at = now
            return 0
        # `round`, pas `int` : le `QTimer` tire souvent à 1,99 s, tronqué à 1 s.
        elapsed = round((now - self._last_poll_at).total_seconds())
        self._last_poll_at = now
        return max(0, elapsed)


def _next_utc_midnight(now: datetime) -> datetime:
    """Moment où le relais remet ses compteurs à zéro, à l'heure de ce PC."""
    tomorrow = now.astimezone(UTC).date() + timedelta(days=1)
    return datetime.combine(tomorrow, time.min, UTC).astimezone().replace(tzinfo=None)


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

    Racine de composition (ouvre l'accès optionnel à l'IA, instancie les
    adapters SQLite) — à appeler depuis `main.py`
    ou un script de test manuel, jamais depuis un autre module métier
    (Dependency Inversion : seule la racine de composition connaît les
    adapters concrets).

    Returns:
        Un `FocusGuard` prêt à être démarré (`start()`). La classification IA
        niveau 2 reste disponible même sans accès à l'IA : elle
        retombe alors silencieusement sur le niveau 1 (fail-open).
    """
    activity_repository = SqliteActivityRepository()
    consent_manager = ConsentManager(SqliteConsentRepository())

    classifier: ActivityClassifier | None = None
    client = connect_to_ai(constants.GROQ_TIMEOUT_S)
    if client is not None:
        classifier = GroqActivityClassifier(client)
    else:
        logger.info("Aucun accès à l'IA — classification IA niveau 2 indisponible.")

    notifications = system_notifications_gateway()
    # Un arrêt brutal en Deep Work a pu les laisser coupées.
    notifications.restore()

    return FocusGuard(
        track_activity_time=TrackActivityTime(activity_repository),
        compute_daily_summary=ComputeDailySummary(activity_repository),
        compute_weekly_summary=ComputeWeeklySummary(activity_repository),
        compute_monthly_summary=ComputeMonthlySummary(activity_repository),
        classify_activity=ClassifyActivity(consent_manager, classifier),
        work_list=SqliteWorkListRepository(),
        verdict_cache=activity_repository,
        notification_controller=notifications,
        parent=parent,
    )
