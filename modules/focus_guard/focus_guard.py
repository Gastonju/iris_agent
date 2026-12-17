"""Orchestrateur Focus Guard : relie détection, Pomodoro, bilan et classification IA.

Pilote tout via un unique `QTimer` sur le thread Qt principal — décision du
projet : pas de thread séparé pour le polling. Reste la seule dépendance
PySide6 du module ; le reste (`detector.py`, `pomodoro.py`, les cas d'usage...)
est de la logique pure, testable sans Qt.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta

from PySide6.QtCore import QObject, QTimer, Signal

from modules.focus_guard import constants
from modules.focus_guard.adapters.groq_activity_classifier import GroqActivityClassifier
from modules.focus_guard.adapters.sqlite_activity_repository import SqliteActivityRepository
from modules.focus_guard.adapters.system_notifications_gateway import (
    system_notifications_gateway,
)
from modules.focus_guard.detector import (
    ActivityCategory,
    DistractionAlert,
    DistractionDetector,
    activity_label,
    categorize,
    is_ignorable_window,
    is_within_work_hours,
    site_scope_label,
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
from modules.focus_guard.window_actions import (
    minimize_active_window,
    minimize_all_distracting_windows,
)
from modules.focus_guard.window_watcher import ActiveWindow, get_active_window
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentStatus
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

    alert_triggered = Signal(object)  # DistractionAlert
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
        window_provider: Callable[[], ActiveWindow | None] = get_active_window,
        now_provider: Callable[[], datetime] = datetime.now,
        notification_controller: SystemNotificationController | None = None,
        minimize_distraction: Callable[[], bool] = minimize_active_window,
        minimize_all_distracting: Callable[[], int] = minimize_all_distracting_windows,
        verdict_cache: VerdictCacheRepository | None = None,
        parent: QObject | None = None,
    ) -> None:
        """Assemble l'orchestrateur à partir de ses cas d'usage (Dependency Inversion).

        Args:
            track_activity_time: Cas d'usage d'alimentation du bilan.
            compute_daily_summary: Cas d'usage de calcul du bilan du jour.
            compute_weekly_summary: Cas d'usage de calcul du bilan hebdomadaire.
            compute_monthly_summary: Cas d'usage de calcul du bilan mensuel.
            classify_activity: Cas d'usage d'arbitrage IA (niveau 2).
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
                par libellé de fenêtre — survit aux redémarrages (remplaçable
                en test). `None` = `SqliteActivityRepository()` réelle (défaut
                différé au corps de la fonction, même raison que
                `notification_controller`).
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

        self._detector = DistractionDetector()
        self._pomodoro = PomodoroTimer()
        self._mode = FocusMode.MONITORING
        self._surveillance_override: bool | None = None
        self._last_poll_at: datetime | None = None
        self._office_hours_start_h = constants.WORK_HOURS_START_H
        self._office_hours_end_h = constants.WORK_HOURS_END_H
        self._popup_auto_close_ms = constants.POPUP_AUTO_DISMISS_MS
        self._end_of_day_summary_enabled = True
        self._last_end_of_day_summary_date: date | None = None
        self._break_reminder_enabled = True
        self._work_streak_started_at: datetime | None = None
        # Scope (libellé exact OU nom de site, voir `site_scope_label`) ->
        # instant d'expiration du mute (voir `snooze_alerts_for`).
        self._muted_until: dict[str, datetime] = {}
        self._last_alert_site_scope: str | None = None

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
    def is_running(self) -> bool:
        """Indique si la boucle de surveillance (`QTimer`) est active."""
        return self._timer.isActive()

    @property
    def mode(self) -> FocusMode:
        """Mode actif (`MONITORING`/`POMODORO`/`DEEP_WORK`)."""
        return self._mode

    @property
    def surveillance_override(self) -> bool | None:
        """Forçage manuel de la surveillance.

        `None` = automatique (horaires de bureau), `True` = forcée active
        même hors horaires, `False` = forcée inactive même pendant les
        horaires de bureau.
        """
        return self._surveillance_override

    def set_surveillance_override(self, override: bool | None) -> None:
        """Force la surveillance active, inactive, ou revient à l'automatique.

        Args:
            override: `True`/`False` pour forcer, `None` pour revenir au
                comportement par défaut (horaires de bureau).
        """
        self._surveillance_override = override

    @property
    def office_hours(self) -> tuple[int, int]:
        """Plage horaire de surveillance par défaut : `(heure_début, heure_fin)`.

        Ignorée tant que `surveillance_override` force un état (voir
        `_should_run`) ; n'affecte jamais l'avancement du Pomodoro lui-même
        (seule la détection de distraction la respecte, voir `_poll`).
        """
        return (self._office_hours_start_h, self._office_hours_end_h)

    def set_office_hours(self, start_h: int, end_h: int) -> None:
        """Change la plage horaire de surveillance par défaut.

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

    def _is_muted(self, scope: str, now: datetime) -> bool:
        expires_at = self._muted_until.get(scope)
        return expires_at is not None and now < expires_at

    def _cached_verdict(self, label: str) -> bool | None:
        """Dernier verdict IA (niveau 2) connu pour `label`, persisté (`VerdictCacheRepository`).

        Sans ce cache, rester sur LA MÊME fenêtre (ex. une vidéo YouTube
        regardée en entier) redemande un verdict à Groq à chaque fois que le
        seuil d'alerte est de nouveau franchi — observé : 3 appels Groq
        identiques pour le même titre de vidéo en une seule session (retour
        de Gaston, 2026-12-15). Persisté (pas seulement en mémoire) et sans
        expiration : une fenêtre déjà tranchée, même un autre jour ou après
        un redémarrage, ne redemande plus jamais de verdict (retour de
        Gaston, 2026-12-15 : "pas besoin de refaire un appel API"). Changer
        de vidéo/page change `label`, donc redemande naturellement un verdict
        frais — volontairement pas de cache "par site" (le site scope sert
        uniquement au mute, voir `site_scope_label`, pas à la classification :
        le contenu diffère d'une vidéo à l'autre sur un même site).

        Args:
            label: Libellé exact de la fenêtre (`activity_label`).

        Returns:
            Le verdict mis en cache, ou `None` s'il n'y en a pas.
        """
        return self._verdict_cache_repo.get_cached_verdict(label)

    def _cache_verdict(self, label: str, verdict: bool) -> None:
        """Mémorise durablement un verdict IA frais pour `label`."""
        self._verdict_cache_repo.cache_verdict(label, verdict)

    def clear_verdict_cache(self) -> None:
        """Vide le cache de verdicts IA (réglage "Vider le cache", écran Réglages).

        Chaque fenêtre `UNKNOWN` redemandera un verdict frais à Groq à son
        prochain passage — n'affecte jamais les apps déjà tranchées au
        niveau 1 (`categorize()`), qui n'ont jamais touché ce cache.
        """
        self._verdict_cache_repo.clear_all_verdicts()

    def set_mode(self, mode: FocusMode) -> None:
        """Change de mode actif, idempotent.

        Nettoie l'état du mode quitté avant d'appliquer le nouveau (ex. arrête
        le Pomodoro en cours si on quitte `POMODORO`, restaure les
        notifications Windows si on quitte `DEEP_WORK`).

        Args:
            mode: Nouveau mode à appliquer.
        """
        if mode is self._mode:
            return
        if self._mode is FocusMode.POMODORO:
            self._pomodoro.stop()
        if self._mode is FocusMode.DEEP_WORK:
            self._notification_controller.restore()
        self._mode = mode
        if mode is FocusMode.POMODORO:
            self._pomodoro.start(self._now_provider())
        if mode is FocusMode.DEEP_WORK:
            self._notification_controller.suppress_all()
            # Rangement immédiat de ce qui traîne déjà en arrière-plan (ex.
            # Steam, Xbox Game Bar) — pas seulement la fenêtre regardée au
            # moment d'une future alerte (retour de Gaston, 2026-12-15).
            self._minimize_all_distracting()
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

    def monthly_summary(self, end_day: date | None = None) -> MonthlySummary:
        """Bilan d'activité agrégé des 30 jours glissants se terminant à `end_day`."""
        return self._compute_monthly_summary.execute(end_day)

    @property
    def ai_consent_granted(self) -> bool:
        """Indique si la classification IA (niveau 2) est autorisée à contacter Groq."""
        return self._classify_activity.is_consent_granted()

    @property
    def ai_consent_status(self) -> ConsentStatus:
        """État du consentement IA — accordé, refusé, ou jamais demandé."""
        return self._classify_activity.consent_status()

    def set_ai_consent(self, *, granted: bool) -> None:
        """Accorde ou révoque le consentement de classification IA (niveau 2)."""
        self._classify_activity.set_consent(granted=granted)

    def poll_now(self) -> None:
        """Déclenche un cycle de surveillance immédiatement (hors `QTimer`, utile en test)."""
        self._poll()

    def _poll(self) -> None:
        now = self._now_provider()
        self._maybe_trigger_end_of_day_summary(now)
        # Le Pomodoro avance toujours, peu importe les horaires de bureau :
        # c'est l'utilisateur qui décide de le lancer, pas la surveillance
        # anti-distraction. Seule cette dernière (ci-dessous) respecte
        # `_should_run` / `surveillance_override`.
        self._advance_pomodoro(now)
        on_break = self._pomodoro_on_break()
        should_run = self._should_run(now)
        self._maybe_trigger_break_reminder(
            now, pomodoro_active=self._mode is FocusMode.POMODORO, should_run=should_run
        )
        if on_break:
            return
        if not should_run:
            return

        window = self._window_provider()
        if window is not None and is_ignorable_window(window):
            # Vue utilitaire sans contenu observable (ex. popup "Picture-in-
            # picture" de Chrome/Edge quand on quitte un onglet vidéo pour un
            # autre) : on ignore le poll entièrement plutôt que de la
            # catégoriser, voir `constants.IGNORED_WINDOW_TITLES`.
            logger.info(
                "Poll ignoré (fenêtre utilitaire sans contenu observable) : %s.", window.title
            )
            return
        category = categorize(window) if window is not None else ActivityCategory.UNKNOWN
        label = activity_label(window) if window is not None else ""
        site_scope = site_scope_label(window) if window is not None else None
        elapsed_s = self._poll_elapsed_s(now)

        self._detector.observe(window, category, now)
        self._track_activity_time.record(category, label, elapsed_s, now)

        if not self._detector.should_alert(now, self._current_threshold_s()):
            return

        confirmed = True
        if self._detector.requires_ai_confirmation:
            verdict = self._cached_verdict(label)
            verdict_source = "depuis le cache"
            if verdict is None:
                context = _build_classification_context(window, label)
                verdict = self._classify_activity.confirm_verdict(context)
                verdict_source = "Groq"
                if verdict is not None:
                    self._cache_verdict(label, verdict)
            if verdict is not None:
                # Libellé inclus (contrairement au log générique de
                # `ClassifyActivity.confirm_verdict`) : sans lui, impossible
                # de savoir après coup SUR QUELLE fenêtre portait chaque
                # verdict (retour de Gaston, 2026-12-15 : alerte inexpliquée
                # après <10 s sur une nouvelle fenêtre, séquence des
                # verdicts précédents impossible à reconstituer).
                logger.info(
                    "Verdict IA (niveau 2, %s) : %s — %s.",
                    verdict_source,
                    "distraction" if verdict else "légitime",
                    label,
                )
            # Repli `False` (pas `default_if_unavailable` de `confirm()`) : un
            # verdict indisponible ne doit jamais déclencher d'alerte, voir le
            # commentaire juste en dessous.
            confirmed = False if verdict is None else verdict
            if verdict is not None:
                verdict_category = (
                    ActivityCategory.DISTRACTING if verdict else ActivityCategory.PRODUCTIVE
                )
                self._flush_classified_window_time(label, now, verdict_category)

        # Toujours enregistré, même si l'IA n'a pas confirmé : sans ça, le
        # cooldown/plafond ne s'applique jamais à une fenêtre ambiguë non
        # confirmée, et `_poll()` redemande une confirmation IA à CHAQUE
        # poll tant que le seuil reste dépassé (bug constaté : spam de
        # `ClassifyActivity.confirm()` toutes les `POLL_INTERVAL_MS`, qui
        # deviendrait un spam de l'API Groq dès qu'une clé est configurée).
        alert_index = self._detector.session.alerts_sent
        self._detector.record_alert_sent(now)
        if not confirmed:
            return
        # "Ignorer" côté popup (voir `snooze_alerts_for`) : ni popup/
        # minimisation, ni compteur d'alerte, ni entrée de journal — comme
        # si l'alerte n'avait jamais atteint ce stade. Le temps reste compté
        # normalement dans le bilan (déjà fait via `record()` plus haut).
        if self._is_muted(label, now) or (
            site_scope is not None and self._is_muted(site_scope, now)
        ):
            logger.info("Alerte ignorée (mise en pause par l'utilisateur) : %s.", label)
            return
        self._last_alert_site_scope = site_scope
        self._track_activity_time.record_event(
            EventKind.ALERT_SENT, self._detector.session.activity_label, now
        )
        if self._mode is FocusMode.DEEP_WORK:
            # Pas de popup en plus de l'action automatique : la distraction
            # est déjà traitée (fenêtre minimisée), une popup interromprait
            # l'utilisateur pour une action déjà faite — contraire à l'objectif
            # du mode (minimum d'interruptions). Reste comptée dans le bilan
            # (`record_alert`) pour que le nombre de distractions du jour
            # reste honnête.
            self._minimize_distraction()
            self._track_activity_time.record_alert(now)
            logger.info(
                "Deep Work : distraction minimisée automatiquement, popup supprimée (%s).",
                self._detector.session.activity_label,
            )
            return
        self._show_alert(now, alert_index)

    def _flush_classified_window_time(
        self, label: str, now: datetime, category: ActivityCategory
    ) -> None:
        """Remonte au bilan le temps `UNKNOWN` accumulé, une fois l'IA tranche (niveau 2).

        Sans ça, une fenêtre `UNKNOWN` qu'IA finit par trancher — ex.
        Instagram via Chrome, jamais matché par mot-clé niveau 1 car le
        titre de fenêtre affiche "Instagram", pas "instagram.com" — n'est
        jamais comptée ni dans `distracting_seconds` ni dans
        `productive_seconds`, alors que son alerte (si distraction) l'est
        bien (`alerts_sent`/`alert_count`, compteurs distincts) : "7
        distractions" affiché en haut, mais aucune ligne en dessous (retour
        de Gaston, 2026-12-13). Appelée uniquement avec un verdict IA réel
        (`confirm_verdict()` non-`None`) — jamais avec un repli
        "indisponible", pour ne jamais fabriquer du temps "productif"
        confirmé à partir d'une classification qui n'a en fait pas eu lieu.
        Voir `DistractionDetector.unflushed_distracted_s`. Journalise aussi
        le verdict dans le journal d'événements (écran "Bilan"), que du
        temps ait été rattrapé ou non. Si le verdict est `PRODUCTIVE`,
        retire aussi ce temps du chrono d'alerte de l'épisode en cours
        (`discount_confirmed_productive_s`) — sinon il reste compté comme
        distraction potentielle et s'additionne avec la distraction
        suivante (voir son docstring). Si le verdict est `DISTRACTING`,
        marque l'app comme confirmée (`mark_current_app_confirmed_distracting`)
        pour que son temps survive à un futur changement de fenêtre, comme
        une distraction niveau 1 (voir le retrait "fenêtre abandonnée" dans
        `DistractionDetector.observe`).

        Args:
            label: Libellé de l'application dont l'IA vient de trancher.
            now: Horodatage courant (détermine le jour/l'heure enregistrés).
            category: `DISTRACTING` ou `PRODUCTIVE` selon le verdict IA.
        """
        unflushed_s = self._detector.unflushed_distracted_s()
        if unflushed_s > 0:
            self._track_activity_time.record(category, label, unflushed_s, now)
            if category is ActivityCategory.PRODUCTIVE:
                self._detector.discount_confirmed_productive_s(unflushed_s)
        if category is ActivityCategory.DISTRACTING:
            self._detector.mark_current_app_confirmed_distracting()
        self._detector.mark_distracted_seconds_flushed()
        event_kind = (
            EventKind.AI_CONFIRMED_DISTRACTING
            if category is ActivityCategory.DISTRACTING
            else EventKind.AI_CONFIRMED_PRODUCTIVE
        )
        self._track_activity_time.record_event(event_kind, label, now)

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
        alert = DistractionAlert(
            app_label=session.activity_label,
            site_scope=self._last_alert_site_scope,
            total_s=session.total_distracted_s(),
            level=min(alert_index, 2),
        )
        self._track_activity_time.record_alert(now)
        logger.info("Alerte Focus Guard déclenchée : %s", session.activity_label)
        self.alert_triggered.emit(alert)

    def _should_run(self, now: datetime) -> bool:
        if self._surveillance_override is not None:
            return self._surveillance_override
        return is_within_work_hours(now, self._office_hours_start_h, self._office_hours_end_h)

    def _maybe_trigger_end_of_day_summary(self, now: datetime) -> None:
        """Émet `end_of_day_summary_triggered` une fois par jour, à la fin des horaires de bureau.

        Évalué avant tout retour anticipé de `_poll` (pause Pomodoro, hors
        horaires de bureau) : c'est justement le passage de l'heure de fin
        qui doit déclencher ce popup, pas un état où la surveillance
        tournerait encore. `self._last_end_of_day_summary_date` throttle à
        une fois par jour (même mécanique d'intention que le cooldown
        d'alerte, voir `DistractionDetector`) — indépendant de
        `surveillance_override`, qui ne concerne que la détection de
        distraction, pas ce récapitulatif.
        """
        if not self._end_of_day_summary_enabled:
            return
        if now.hour < self._office_hours_end_h:
            return
        if self._last_end_of_day_summary_date == now.date():
            return
        self._last_end_of_day_summary_date = now.date()
        self.end_of_day_summary_triggered.emit(self.daily_summary(now.date()))

    def _maybe_trigger_break_reminder(
        self, now: datetime, *, pomodoro_active: bool, should_run: bool
    ) -> None:
        """Émet `break_reminder_triggered` après une période prolongée sans pause.

        Récurrent (pas un popup unique) : se redéclenche toutes les
        `constants.BREAK_REMINDER_INTERVAL_S` tant qu'aucune pause n'est
        prise. `self._work_streak_started_at` (chrono de travail continu) est
        remis à zéro par l'absence de surveillance (`should_run` à `False`,
        ex. hors horaires de bureau, surveillance forcée inactive) — repartir
        d'un travail continu dans ce cas n'aurait pas de sens. Entièrement
        désactivé en mode Pomodoro (`pomodoro_active`), même pendant une
        longue phase de travail (durée personnalisée > 1 h) : le Pomodoro a
        déjà sa propre pacing (ses pauses), et l'utilisateur qui configure
        une session volontairement longue ne doit pas être interrompu par ce
        rappel séparé (retour de Gaston, 2026-12-16).
        """
        if pomodoro_active or not should_run:
            self._work_streak_started_at = None
            return
        if not self._break_reminder_enabled:
            return
        if self._work_streak_started_at is None:
            self._work_streak_started_at = now
            return
        streak_s = int((now - self._work_streak_started_at).total_seconds())
        if streak_s < constants.BREAK_REMINDER_INTERVAL_S:
            return
        self._work_streak_started_at = now
        self.break_reminder_triggered.emit(streak_s)

    def _advance_pomodoro(self, now: datetime) -> None:
        if self._mode is not FocusMode.POMODORO:
            return
        if self._pomodoro.advance_if_elapsed(now):
            self.pomodoro_phase_changed.emit(self._pomodoro.phase)

    def _pomodoro_on_break(self) -> bool:
        return self._mode is FocusMode.POMODORO and self._pomodoro.phase in _BREAK_PHASES

    def _current_threshold_s(self) -> int:
        if self._mode is FocusMode.DEEP_WORK:
            return constants.DISTRACTION_THRESHOLD_DEEP_WORK_S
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
        compute_monthly_summary=ComputeMonthlySummary(activity_repository),
        classify_activity=ClassifyActivity(consent_manager, classifier),
        verdict_cache=activity_repository,
        parent=parent,
    )
