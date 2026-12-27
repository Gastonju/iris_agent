"""Tests de `modules/focus_guard/focus_guard.py` — l'orchestrateur `FocusGuard`."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from concurrent.futures import Future
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from modules.focus_guard import constants, focus_guard
from modules.focus_guard.adapters.sqlite_activity_repository import SqliteActivityRepository
from modules.focus_guard.adapters.sqlite_work_list_repository import SqliteWorkListRepository
from modules.focus_guard.background import BackgroundRunner
from modules.focus_guard.detector import ActivityCategory, DistractionAlert
from modules.focus_guard.entities.activity_summary import DailySummary
from modules.focus_guard.entities.event_log import EventKind
from modules.focus_guard.focus_guard import FocusGuard
from modules.focus_guard.mode import FocusMode
from modules.focus_guard.pomodoro import PomodoroPhase
from modules.focus_guard.use_cases.activity_classifier import ActivityClassifier
from modules.focus_guard.use_cases.activity_repository import ActivityRepository
from modules.focus_guard.use_cases.classify_activity import ClassifyActivity
from modules.focus_guard.use_cases.compute_daily_summary import ComputeDailySummary
from modules.focus_guard.use_cases.compute_monthly_summary import ComputeMonthlySummary
from modules.focus_guard.use_cases.compute_weekly_summary import ComputeWeeklySummary
from modules.focus_guard.use_cases.track_activity_time import TrackActivityTime
from modules.focus_guard.use_cases.verdict_cache_repository import VerdictCacheRepository
from modules.focus_guard.window_watcher import ActiveWindow
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from tests.test_focus_guard_activity import FakeActivityRepository

_WORK_HOUR = datetime(2026, 10, 15, 10, 0, 0)
_OUT_OF_HOURS = datetime(2026, 10, 15, 22, 0, 0)


def _run_now(task: Callable[[], bool | None]) -> Future[bool | None]:
    """Exécute l'appel IA tout de suite : pas de thread dans les tests."""
    future: Future[bool | None] = Future()
    future.set_result(task())
    return future


class _Clock:
    """Horloge contrôlable injectée comme `now_provider` dans les tests."""

    def __init__(self, start: datetime) -> None:
        self.current = start

    def __call__(self) -> datetime:
        return self.current

    def advance(self, seconds: int) -> None:
        self.current += timedelta(seconds=seconds)


class _WindowBox:
    """Fenêtre active contrôlable, injectée comme `window_provider` dans les tests."""

    def __init__(self, window: ActiveWindow | None) -> None:
        self.window = window

    def __call__(self) -> ActiveWindow | None:
        return self.window


class _FakeNotificationController:
    """Remplace `WindowsNotificationsGateway` en test — jamais de vrai registre touché."""

    def __init__(self) -> None:
        self.suppressed = False
        self.restore_calls = 0

    def suppress_all(self) -> None:
        self.suppressed = True

    def restore(self) -> None:
        self.suppressed = False
        self.restore_calls += 1


class _FakeMinimizer:
    """Remplace `minimize_active_window` en test — jamais de vraie fenêtre Win32 touchée."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> bool:
        self.calls += 1
        return True


class _FakeAllDistractingMinimizer:
    """Remplace `minimize_all_distracting_windows` en test — jamais de vrai `EnumWindows`."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, is_distracting: Callable[[ActiveWindow], bool]) -> int:
        self.calls += 1
        self.is_distracting = is_distracting
        return 0


class _FakeVerdictCacheRepository:
    """Remplace le port `VerdictCacheRepository` en test — jamais de vrai SQLite.

    Dict en mémoire : passer la MÊME instance à 2 `FocusGuard` simule la
    persistance entre deux démarrages (voir
    `test_verdict_cache_survives_a_focus_guard_restart`).
    """

    def __init__(self) -> None:
        self._verdicts: dict[str, bool] = {}

    def get_cached_verdict(self, label: str) -> bool | None:
        return self._verdicts.get(label)

    def cache_verdict(self, label: str, verdict: bool) -> None:
        self._verdicts[label] = verdict

    def clear_all_verdicts(self) -> None:
        self._verdicts.clear()


def _build_focus_guard(
    tmp_path: Path,
    *,
    clock: _Clock,
    window_box: _WindowBox,
    qt_app: QApplication,
    notification_controller: _FakeNotificationController | None = None,
    minimize_distraction: _FakeMinimizer | None = None,
    minimize_all_distracting: _FakeAllDistractingMinimizer | None = None,
    verdict_cache: VerdictCacheRepository | None = None,
    repository: ActivityRepository | None = None,
    classifier: ActivityClassifier | None = None,
    run_in_background: BackgroundRunner | None = None,
) -> FocusGuard:
    del qt_app  # nécessaire pour que FocusGuard (QObject) existe, pas utilisé directement
    repository = repository or FakeActivityRepository()
    consent_manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    return FocusGuard(
        track_activity_time=TrackActivityTime(repository),
        compute_daily_summary=ComputeDailySummary(repository),
        compute_weekly_summary=ComputeWeeklySummary(repository),
        compute_monthly_summary=ComputeMonthlySummary(repository),
        work_list=SqliteWorkListRepository(tmp_path / "work_list.db"),
        classify_activity=ClassifyActivity(consent_manager, classifier),
        window_provider=window_box,
        now_provider=clock,
        notification_controller=notification_controller or _FakeNotificationController(),
        minimize_distraction=minimize_distraction or _FakeMinimizer(),
        minimize_all_distracting=minimize_all_distracting or _FakeAllDistractingMinimizer(),
        verdict_cache=verdict_cache or _FakeVerdictCacheRepository(),
        run_in_background=run_in_background or _run_now,
    )


def _poll_through(guard: FocusGuard, clock: _Clock, seconds: int) -> None:
    """Fait passer `seconds` en pollant régulièrement, comme le `QTimer` réel.

    Un seul saut dans le temps serait traité comme une veille de l'ordinateur.
    """
    remaining = seconds
    while remaining > 0:
        step = min(remaining, constants.MAX_POLL_GAP_S)
        clock.advance(step)
        guard.poll_now()
        remaining -= step


def _run_at_real_pace(guard: FocusGuard, clock: _Clock, seconds: int) -> None:
    """Comme `_poll_through`, au rythme exact du `QTimer` (Deep Work compte en secondes)."""
    tick_s = constants.POLL_INTERVAL_MS // 1000
    for _ in range(seconds // tick_s):
        clock.advance(tick_s)
        guard.poll_now()


def _distracting_window() -> ActiveWindow:
    return ActiveWindow(process_name="chrome.exe", title="Instagram.com")


def _productive_window() -> ActiveWindow:
    return ActiveWindow(process_name="Code.exe", title="Visual Studio Code")


def _ambiguous_window() -> ActiveWindow:
    return ActiveWindow(process_name="lejeu.exe", title="Un jeu quelconque")


class _FakeClassifier:
    """Classifieur factice : confirme toujours la distraction (niveau 2)."""

    def is_distracting(self, context: str) -> bool | None:
        del context
        return True


class _FakeProductiveClassifier:
    """Classifieur factice : tranche toujours que ce n'est PAS une distraction (niveau 2)."""

    def is_distracting(self, context: str) -> bool | None:
        del context
        return False


class _SequentialClassifier:
    """Classifieur factice : renvoie les verdicts donnés dans l'ordre, un par appel.

    Accepte `None` (classification indisponible/ratée) dans la séquence, pas
    seulement `True`/`False`.
    """

    def __init__(self, verdicts: list[bool | None]) -> None:
        self._verdicts = list(verdicts)

    def is_distracting(self, context: str) -> bool | None:
        del context
        return self._verdicts.pop(0)


class _CountingClassifier:
    """Classifieur factice : compte ses appels, renvoie toujours le même verdict."""

    def __init__(self, verdict: bool) -> None:
        self._verdict = verdict
        self.calls = 0

    def is_distracting(self, context: str) -> bool | None:
        del context
        self.calls += 1
        return self._verdict


# ─── Modes / Pomodoro ───────────────────────────────────────────────────────


def test_set_mode_to_pomodoro_starts_the_timer(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    assert guard.pomodoro_phase is PomodoroPhase.WORK


def test_leaving_pomodoro_mode_stops_the_timer(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    guard.set_mode(FocusMode.MONITORING)
    assert guard.pomodoro_phase is PomodoroPhase.IDLE


def test_set_mode_to_same_mode_is_a_noop(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    cycle_before = guard.pomodoro_cycle
    guard.set_mode(FocusMode.POMODORO)
    assert guard.pomodoro_cycle == cycle_before
    assert guard.pomodoro_phase is PomodoroPhase.WORK


# ─── Horaires de bureau ─────────────────────────────────────────────────────


def test_time_counts_outside_work_hours(tmp_path: Path, qt_app: QApplication) -> None:
    """À minuit, le compteur restait à zéro (retour de Gaston, 2026-12-25)."""
    clock = _Clock(_OUT_OF_HOURS)
    window_box = _WindowBox(_productive_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.poll_now()
    _poll_through(guard, clock, 60)
    window_box.window = _distracting_window()
    _poll_through(guard, clock, 30)

    summary = guard.daily_summary(_OUT_OF_HOURS.date())
    assert (summary.productive_seconds, summary.distracting_seconds) == (60, 30)
    assert not guard.is_watching


def test_a_locked_computer_left_on_counts_nothing(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_OUT_OF_HOURS)
    window_box = _WindowBox(_productive_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.poll_now()
    _poll_through(guard, clock, 60)
    window_box.window = ActiveWindow("LockApp.exe", "Écran de verrouillage par défaut de Windows")
    _poll_through(guard, clock, 3600)
    window_box.window = _productive_window()
    guard.poll_now()

    assert guard.daily_summary(_OUT_OF_HOURS.date()).tracked_seconds == 60


def test_poll_runs_outside_work_hours_with_override_true(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_OUT_OF_HOURS)
    window_box = _WindowBox(_productive_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.set_surveillance_override(True)
    guard.poll_now()
    clock.advance(10)
    guard.poll_now()
    assert guard.daily_summary(_OUT_OF_HOURS.date()).productive_seconds == 10


def test_poll_does_nothing_during_work_hours_with_override_false(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_productive_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.set_surveillance_override(False)
    guard.poll_now()
    clock.advance(10)
    guard.poll_now()
    assert guard.daily_summary(_WORK_HOUR.date()).productive_seconds == 0


def test_surveillance_override_none_returns_to_automatic_schedule(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_productive_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.set_surveillance_override(False)
    guard.set_surveillance_override(None)
    guard.poll_now()
    clock.advance(10)
    guard.poll_now()
    assert guard.daily_summary(_WORK_HOUR.date()).productive_seconds == 10


def test_pomodoro_advances_outside_work_hours_without_override(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Le Pomodoro n'est pas gardé par les horaires de bureau — seule la surveillance l'est."""
    clock = _Clock(_OUT_OF_HOURS)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    clock.advance(constants.POMODORO_WORK_MIN * 60)
    guard.poll_now()
    assert guard.pomodoro_phase is PomodoroPhase.SHORT_BREAK


@pytest.mark.parametrize(("override", "alerted"), [(None, True), (True, True), (False, False)])
def test_pomodoro_alerts_at_any_hour_unless_forced_off(
    tmp_path: Path, qt_app: QApplication, override: bool | None, alerted: bool
) -> None:
    """Un Pomodoro lancé le soir surveille aussi ; "Forcer inactive" garde le dernier mot."""
    clock = _Clock(_OUT_OF_HOURS)
    window_box = _WindowBox(_distracting_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.set_surveillance_override(override)
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)
    while clock.current < _OUT_OF_HOURS + timedelta(
        seconds=constants.DISTRACTION_THRESHOLD_POMODORO_S + 4
    ):
        clock.advance(2)
        guard.poll_now()
    assert bool(alerts) is alerted
    assert (guard.daily_summary(_OUT_OF_HOURS.date()).tracked_seconds > 0) is alerted


@pytest.mark.parametrize(("override", "put_away"), [(None, 1), (True, 1), (False, 0)])
def test_deep_work_minimizes_at_any_hour_unless_forced_off(
    tmp_path: Path, qt_app: QApplication, override: bool | None, put_away: int
) -> None:
    """Même règle que le Pomodoro : lancé exprès le soir, il range ; "Forcer inactive" l'arrête."""
    clock = _Clock(_OUT_OF_HOURS)
    minimizer = _FakeMinimizer()
    guard = _build_focus_guard(
        tmp_path,
        clock=clock,
        window_box=_WindowBox(_distracting_window()),
        qt_app=qt_app,
        minimize_distraction=minimizer,
    )
    guard.set_surveillance_override(override)
    guard.start()
    guard.set_mode(FocusMode.DEEP_WORK)
    guard.poll_now()
    _run_at_real_pace(guard, clock, constants.DISTRACTION_THRESHOLD_DEEP_WORK_S + 2)
    assert minimizer.calls == put_away
    assert guard.daily_summary(_OUT_OF_HOURS.date()).alert_count == put_away


# ─── Détection / bilan ──────────────────────────────────────────────────────


def test_poll_tracks_productive_time(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_productive_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.poll_now()
    clock.advance(30)
    guard.poll_now()
    assert guard.daily_summary(_WORK_HOUR.date()).productive_seconds == 30


def test_poll_suspends_detection_during_pomodoro_break(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    clock.advance(constants.POMODORO_WORK_MIN * 60)
    guard.poll_now()
    assert guard.pomodoro_phase is PomodoroPhase.SHORT_BREAK
    clock.advance(30)
    guard.poll_now()
    assert guard.daily_summary(_WORK_HOUR.date()).distracting_seconds == 0


def test_poll_emits_alert_once_threshold_reached(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=constants.DISTRACTION_THRESHOLD_FREE_S):
        clock.advance(2)
        guard.poll_now()
    assert len(alerts) == 1


def test_poll_emits_alert_once_threshold_reached_logs_an_event(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Chaque alerte envoyée doit aussi apparaître dans le journal du jour (écran "Bilan")."""
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=constants.DISTRACTION_THRESHOLD_FREE_S):
        clock.advance(2)
        guard.poll_now()

    events = guard.daily_summary(clock.current.date()).events
    assert len(events) == 1
    assert events[0].kind is EventKind.ALERT_SENT
    assert events[0].label == "Instagram"


def test_monthly_summary_is_wired_to_real_activity(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_productive_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.poll_now()
    _poll_through(guard, clock, 600)

    summary = guard.monthly_summary(clock.current.date())

    assert summary.productive_seconds == 600
    assert len(summary.daily_totals) == 30


def test_poll_alert_message_uses_total_time_not_reset_by_app_switch(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Zapper d'Instagram vers Netflix ne doit pas "réinitialiser" le compteur affiché.

    Seule une vraie pause productive de `DISTRACTION_RECOVERY_S` efface
    l'épisode (voir `DistractionDetector`) — changer d'app distrayante ne
    doit pas donner l'impression que le temps cumulé repart à zéro.
    """
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)

    guard.poll_now()
    switch_at = _WORK_HOUR + timedelta(seconds=constants.DISTRACTION_THRESHOLD_POMODORO_S - 60)
    while clock.current < switch_at:
        clock.advance(2)
        guard.poll_now()
    window_box.window = ActiveWindow(process_name="netflix.exe", title="Stranger Things")
    threshold_at = _WORK_HOUR + timedelta(seconds=constants.DISTRACTION_THRESHOLD_POMODORO_S)
    while clock.current < threshold_at:
        clock.advance(2)
        guard.poll_now()

    assert len(alerts) == 1
    assert alerts[0].total_s == constants.DISTRACTION_THRESHOLD_POMODORO_S


def test_ai_classification_is_on_by_default(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    assert guard.ai_consent_granted is True


def test_set_ai_consent_updates_state(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.set_ai_consent(granted=False)
    assert guard.ai_consent_granted is False


def test_ambiguous_window_never_alerts_without_ai_confirmation(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_ambiguous_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(
        seconds=constants.DISTRACTION_THRESHOLD_FREE_S * 2
    ):
        clock.advance(2)
        guard.poll_now()
    assert alerts == []


def test_ai_confirmed_unknown_distraction_is_counted_in_daily_summary(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Régression : une distraction UNKNOWN confirmée par l'IA doit compter dans le bilan.

    `TrackActivityTime` ignore volontairement `ActivityCategory.UNKNOWN` à
    chaque poll (coût IA disproportionné) — mais sans rattrapage, ce temps
    n'était jamais remonté, même une fois l'IA confirmée : "Distractions
    interceptées" affichait un compteur d'alertes non nul mais une liste
    vide (retour de Gaston, 2026-12-13). Voir
    `FocusGuard._apply_verdict`.
    """
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_ambiguous_window())
    repository = FakeActivityRepository()
    consent_manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    consent_manager.set_consent(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION, granted=True)
    guard = FocusGuard(
        track_activity_time=TrackActivityTime(repository),
        compute_daily_summary=ComputeDailySummary(repository),
        compute_weekly_summary=ComputeWeeklySummary(repository),
        compute_monthly_summary=ComputeMonthlySummary(repository),
        work_list=SqliteWorkListRepository(tmp_path / "work_list.db"),
        classify_activity=ClassifyActivity(consent_manager, classifier=_FakeClassifier()),
        window_provider=window_box,
        now_provider=clock,
        notification_controller=_FakeNotificationController(),
        minimize_distraction=_FakeMinimizer(),
        verdict_cache=_FakeVerdictCacheRepository(),
        run_in_background=_run_now,
    )
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=constants.DISTRACTION_THRESHOLD_FREE_S):
        clock.advance(2)
        guard.poll_now()

    summary = guard.daily_summary(clock.current.date())
    assert summary.distracting_seconds >= constants.DISTRACTION_THRESHOLD_FREE_S
    assert summary.top_distracting_apps != ()
    assert any(event.kind is EventKind.AI_CONFIRMED_DISTRACTING for event in summary.events)


def test_ai_confirmed_unknown_window_is_counted_as_productive(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Symétrique du test précédent : l'IA tranche "pas une distraction" (ex. cours sur YouTube).

    Même trou que la distraction (`TrackActivityTime` ignore `UNKNOWN` à
    chaque poll), côté opposé : sans rattrapage, ce temps ne comptait nulle
    part, ni en distraction ni en productif (retour de Gaston, 2026-12-13 :
    "oui corrige aussi"). Pas d'alerte ici — l'IA a tranché "productif".
    """
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_ambiguous_window())
    repository = FakeActivityRepository()
    consent_manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    consent_manager.set_consent(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION, granted=True)
    guard = FocusGuard(
        track_activity_time=TrackActivityTime(repository),
        compute_daily_summary=ComputeDailySummary(repository),
        compute_weekly_summary=ComputeWeeklySummary(repository),
        compute_monthly_summary=ComputeMonthlySummary(repository),
        work_list=SqliteWorkListRepository(tmp_path / "work_list.db"),
        classify_activity=ClassifyActivity(consent_manager, classifier=_FakeProductiveClassifier()),
        window_provider=window_box,
        now_provider=clock,
        notification_controller=_FakeNotificationController(),
        minimize_distraction=_FakeMinimizer(),
        verdict_cache=_FakeVerdictCacheRepository(),
        run_in_background=_run_now,
    )
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=constants.DISTRACTION_THRESHOLD_FREE_S):
        clock.advance(2)
        guard.poll_now()

    assert alerts == []
    summary = guard.daily_summary(clock.current.date())
    assert summary.productive_seconds >= constants.DISTRACTION_THRESHOLD_FREE_S
    assert summary.top_productive_apps != ()
    assert any(event.kind is EventKind.AI_CONFIRMED_PRODUCTIVE for event in summary.events)


# ─── Deep Work ──────────────────────────────────────────────────────────────


def test_deep_work_suppresses_the_interruptive_popup(tmp_path: Path, qt_app: QApplication) -> None:
    """Deep Work traite déjà la distraction (minimisation) : pas de popup en plus.

    Le bilan du jour compte quand même l'épisode (`alert_count`), sinon le
    nombre de distractions affiché sur l'écran "Bilan" sous-compterait tout
    ce qui se passe en Deep Work.
    """
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.start()
    guard.set_mode(FocusMode.DEEP_WORK)
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)
    _run_at_real_pace(guard, clock, constants.DISTRACTION_THRESHOLD_DEEP_WORK_S + 4)
    assert alerts == []
    assert guard.daily_summary(clock.current.date()).alert_count == 1


def test_entering_deep_work_suppresses_notifications(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    notification_controller = _FakeNotificationController()
    guard = _build_focus_guard(
        tmp_path,
        clock=clock,
        window_box=_WindowBox(None),
        qt_app=qt_app,
        notification_controller=notification_controller,
    )
    guard.start()
    guard.set_mode(FocusMode.DEEP_WORK)
    assert notification_controller.suppressed is True


def test_leaving_deep_work_restores_notifications(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    notification_controller = _FakeNotificationController()
    guard = _build_focus_guard(
        tmp_path,
        clock=clock,
        window_box=_WindowBox(None),
        qt_app=qt_app,
        notification_controller=notification_controller,
    )
    guard.start()
    guard.set_mode(FocusMode.DEEP_WORK)
    guard.set_mode(FocusMode.MONITORING)
    assert notification_controller.suppressed is False
    assert notification_controller.restore_calls == 1


def test_deep_work_minimizes_distraction_automatically(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    minimizer = _FakeMinimizer()
    guard = _build_focus_guard(
        tmp_path,
        clock=clock,
        window_box=window_box,
        qt_app=qt_app,
        minimize_distraction=minimizer,
    )
    guard.start()
    guard.set_mode(FocusMode.DEEP_WORK)
    guard.poll_now()
    _run_at_real_pace(guard, clock, 14)
    assert minimizer.calls == 0
    clock.advance(2)
    guard.poll_now()
    assert minimizer.calls == 1


def test_a_window_that_refuses_to_minimize_is_retried_but_counted_once(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Ex. jeu lancé en administrateur : sans ça, des centaines de distractions par heure."""
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    minimizer = _FakeMinimizer()
    guard = _build_focus_guard(
        tmp_path,
        clock=clock,
        window_box=window_box,
        qt_app=qt_app,
        minimize_distraction=minimizer,
    )
    guard.start()
    guard.set_mode(FocusMode.DEEP_WORK)
    _run_at_real_pace(guard, clock, 300)
    assert minimizer.calls >= 10
    assert guard.daily_summary(clock.current.date()).alert_count == 1

    window_box.window = _productive_window()
    _run_at_real_pace(guard, clock, 4)
    window_box.window = _distracting_window()
    _run_at_real_pace(guard, clock, 300)
    assert guard.daily_summary(clock.current.date()).alert_count == 2


def test_deep_work_respects_an_ignored_site(tmp_path: Path, qt_app: QApplication) -> None:
    """ "Ignorer" choisi sur une alerte vaut aussi en Deep Work, jusqu'à son expiration."""
    clock = _Clock(_WORK_HOUR)
    minimizer = _FakeMinimizer()
    guard = _build_focus_guard(
        tmp_path,
        clock=clock,
        window_box=_WindowBox(_distracting_window()),
        qt_app=qt_app,
        minimize_distraction=minimizer,
    )
    guard.snooze_alerts_for("Instagram", clock.current)
    guard.start()
    guard.set_mode(FocusMode.DEEP_WORK)
    _run_at_real_pace(guard, clock, constants.ALERT_SNOOZE_MINUTES * 60 - 4)
    assert minimizer.calls == 0
    _run_at_real_pace(guard, clock, constants.DISTRACTION_THRESHOLD_DEEP_WORK_S + 8)
    assert minimizer.calls > 0


@pytest.mark.parametrize("is_forced_first", [True, False])
def test_deep_work_forced_off_cuts_nothing_even_after_a_restart(
    tmp_path: Path, qt_app: QApplication, is_forced_first: bool
) -> None:
    """Sous « Surveillance en pause », les notifications restaient coupées à chaque lancement."""
    notifications, minimizer = _FakeNotificationController(), _FakeAllDistractingMinimizer()
    guard = _build_focus_guard(
        tmp_path,
        clock=_Clock(_WORK_HOUR),
        window_box=_WindowBox(None),
        qt_app=qt_app,
        notification_controller=notifications,
        minimize_all_distracting=minimizer,
    )
    guard.start()
    if is_forced_first:
        guard.set_surveillance_override(False)
    guard.set_mode(FocusMode.DEEP_WORK)
    guard.set_surveillance_override(False)
    assert notifications.suppressed is False
    guard.stop()
    guard.start()
    assert notifications.suppressed is False
    assert minimizer.calls == (0 if is_forced_first else 1)
    # La surveillance revient : Deep Work reprend, une seule fois.
    before = minimizer.calls
    guard.set_surveillance_override(None)
    guard.set_surveillance_override(True)
    assert notifications.suppressed is True
    assert minimizer.calls == before + 1


def test_forcing_the_surveillance_does_not_restart_the_pomodoro(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    clock.advance(300)
    remaining = guard.pomodoro_remaining_s()
    guard.set_surveillance_override(False)
    guard.set_surveillance_override(None)
    assert guard.pomodoro_remaining_s() == remaining


def test_entering_deep_work_minimizes_already_open_distracting_windows(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(None)
    all_distracting_minimizer = _FakeAllDistractingMinimizer()
    guard = _build_focus_guard(
        tmp_path,
        clock=clock,
        window_box=window_box,
        qt_app=qt_app,
        minimize_all_distracting=all_distracting_minimizer,
    )
    guard.start()
    guard.set_mode(FocusMode.DEEP_WORK)
    assert all_distracting_minimizer.calls == 1
    guard.set_mode(FocusMode.MONITORING)
    guard.set_mode(FocusMode.DEEP_WORK)
    assert all_distracting_minimizer.calls == 2


def test_entering_deep_work_spares_the_apps_marked_as_work(
    tmp_path: Path, qt_app: QApplication
) -> None:
    sweeper = _FakeAllDistractingMinimizer()
    guard = _build_focus_guard(
        tmp_path,
        clock=_Clock(_WORK_HOUR),
        window_box=_WindowBox(None),
        qt_app=qt_app,
        minimize_all_distracting=sweeper,
    )
    guard.mark_as_work("steam")

    guard.start()
    guard.set_mode(FocusMode.DEEP_WORK)

    assert sweeper.is_distracting(_distracting_window())
    assert not sweeper.is_distracting(ActiveWindow("steam.exe", "Steam"))
    assert not sweeper.is_distracting(_productive_window())
    assert not sweeper.is_distracting(_ambiguous_window())


def test_launching_iris_gives_back_notifications_cut_before_a_crash(
    tmp_path: Path, qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    del qt_app
    notifications = _FakeNotificationController()
    notifications.suppress_all()  # état laissé par un arrêt brutal en Deep Work
    activity = SqliteActivityRepository(tmp_path / "activity.db")
    consent = SqliteConsentRepository(tmp_path / "iris_memory.db")
    work_list = SqliteWorkListRepository(tmp_path / "work_list.db")
    monkeypatch.setattr(focus_guard, "system_notifications_gateway", lambda: notifications)
    monkeypatch.setattr(focus_guard, "SqliteActivityRepository", lambda: activity)
    monkeypatch.setattr(focus_guard, "SqliteConsentRepository", lambda: consent)
    monkeypatch.setattr(focus_guard, "SqliteWorkListRepository", lambda: work_list)
    monkeypatch.setattr(focus_guard, "connect_to_ai", lambda _timeout_s: None)

    focus_guard.build_focus_guard()

    assert notifications.suppressed is False


def test_monitoring_mode_never_auto_minimizes(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    minimizer = _FakeMinimizer()
    guard = _build_focus_guard(
        tmp_path,
        clock=clock,
        window_box=window_box,
        qt_app=qt_app,
        minimize_distraction=minimizer,
    )
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=constants.DISTRACTION_THRESHOLD_FREE_S):
        clock.advance(2)
        guard.poll_now()
    assert minimizer.calls == 0


# ─── Réglages (horaires de bureau, durées Pomodoro, fermeture auto popup) ──


def test_office_hours_defaults_to_constants(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    assert guard.office_hours == (constants.WORK_HOURS_START_H, constants.WORK_HOURS_END_H)


def test_set_office_hours_updates_the_property(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.set_office_hours(7, 15)
    assert guard.office_hours == (7, 15)


def test_set_office_hours_rejects_start_at_or_after_end(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    with pytest.raises(ValueError, match="start_h"):
        guard.set_office_hours(15, 7)
    with pytest.raises(ValueError, match="start_h"):
        guard.set_office_hours(9, 9)


def test_set_office_hours_rejects_hours_outside_0_23(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    with pytest.raises(ValueError, match="0-23"):
        guard.set_office_hours(9, 24)
    with pytest.raises(ValueError, match="0-23"):
        guard.set_office_hours(-1, 20)


def test_custom_office_hours_extend_surveillance_outside_default_range(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Un horaire personnalisé qui couvre 22h (hors 9h-20h par défaut) active bien la détection.

    Démarre 30 min avant `_OUT_OF_HOURS` pour laisser de la marge avant la
    borne de fin (23h, exclusive) : le seuil d'alerte (1h) doit être atteint
    bien avant, pas pile sur la borne.
    """
    start = _OUT_OF_HOURS - timedelta(minutes=30)
    clock = _Clock(start)
    window_box = _WindowBox(_distracting_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.set_office_hours(21, 23)
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)
    guard.poll_now()
    while clock.current < start + timedelta(seconds=constants.DISTRACTION_THRESHOLD_FREE_S):
        clock.advance(2)
        guard.poll_now()
    assert alerts != []


def test_pomodoro_durations_min_defaults_to_constants(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    assert guard.pomodoro_durations_min == (
        constants.POMODORO_WORK_MIN,
        constants.POMODORO_SHORT_BREAK_MIN,
        constants.POMODORO_LONG_BREAK_MIN,
    )


def test_set_pomodoro_durations_updates_the_property_and_next_cycle(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.set_pomodoro_durations(work_min=10, short_break_min=2, long_break_min=20)
    assert guard.pomodoro_durations_min == (10, 2, 20)
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    assert guard.pomodoro_remaining_s(clock.current) == 10 * 60


def test_set_pomodoro_durations_rejects_a_duration_below_one_minute(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    with pytest.raises(ValueError, match="minute"):
        guard.set_pomodoro_durations(work_min=0, short_break_min=5, long_break_min=15)


def test_popup_auto_close_ms_defaults_to_constant(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    assert guard.popup_auto_close_ms == constants.POPUP_AUTO_DISMISS_MS


def test_set_popup_auto_close_s_updates_the_property_in_milliseconds(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.set_popup_auto_close_s(30)
    assert guard.popup_auto_close_ms == 30_000


def test_set_popup_auto_close_s_rejects_values_outside_1_3600(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    with pytest.raises(ValueError, match="1-3600"):
        guard.set_popup_auto_close_s(0)
    with pytest.raises(ValueError, match="1-3600"):
        guard.set_popup_auto_close_s(3601)


# ─── Résumé de fin de journée (end_of_day_summary_triggered) ──────────────


def test_end_of_day_summary_enabled_defaults_to_true(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    assert guard.end_of_day_summary_enabled is True


def test_set_end_of_day_summary_enabled_updates_the_property(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.set_end_of_day_summary_enabled(False)
    assert guard.end_of_day_summary_enabled is False


def test_poll_emits_end_of_day_summary_once_office_hours_end(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(datetime(2026, 10, 15, constants.WORK_HOURS_END_H - 1, 59, 30))
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    summaries: list[DailySummary] = []
    guard.end_of_day_summary_triggered.connect(summaries.append)
    guard.poll_now()
    _poll_through(guard, clock, 30)
    assert len(summaries) == 1


def test_poll_does_not_emit_end_of_day_summary_before_office_hours_end(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)  # 10h, avant la fin par défaut (20h)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    summaries: list[DailySummary] = []
    guard.end_of_day_summary_triggered.connect(summaries.append)
    guard.poll_now()
    assert summaries == []


def test_poll_does_not_emit_end_of_day_summary_twice_the_same_day(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(datetime(2026, 10, 15, constants.WORK_HOURS_END_H - 1, 59, 30))
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    summaries: list[DailySummary] = []
    guard.end_of_day_summary_triggered.connect(summaries.append)
    guard.poll_now()
    _poll_through(guard, clock, 30)
    clock.advance(60 * 60)  # 1h plus tard, toujours après l'heure de fin
    guard.poll_now()
    assert len(summaries) == 1


def test_poll_emits_end_of_day_summary_again_the_next_day(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(datetime(2026, 10, 15, constants.WORK_HOURS_END_H - 1, 59, 30))
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    summaries: list[DailySummary] = []
    guard.end_of_day_summary_triggered.connect(summaries.append)
    guard.poll_now()
    _poll_through(guard, clock, 30)
    clock.current = datetime(2026, 10, 16, constants.WORK_HOURS_END_H - 1, 59, 30)
    guard.poll_now()
    _poll_through(guard, clock, 30)
    assert len(summaries) == 2


def test_poll_does_not_emit_end_of_day_summary_when_disabled(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(datetime(2026, 10, 15, constants.WORK_HOURS_END_H, 0, 0))
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.set_end_of_day_summary_enabled(False)
    summaries: list[DailySummary] = []
    guard.end_of_day_summary_triggered.connect(summaries.append)
    guard.poll_now()
    assert summaries == []


def test_end_of_day_summary_fires_even_when_surveillance_is_overridden_off(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Le récapitulatif de fin de journée ne dépend pas de `surveillance_override`.

    `surveillance_override=False` ne concerne que la détection de
    distraction (`_alerts_allowed`), pas ce popup, qui ne suit que l'heure de
    fin des horaires de bureau.
    """
    clock = _Clock(datetime(2026, 10, 15, constants.WORK_HOURS_END_H - 1, 59, 30))
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.set_surveillance_override(False)
    summaries: list[DailySummary] = []
    guard.end_of_day_summary_triggered.connect(summaries.append)
    guard.poll_now()
    _poll_through(guard, clock, 30)
    assert len(summaries) == 1


def test_end_of_day_summary_fires_even_during_a_pomodoro_break(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Évalué avant les retours anticipés de `_poll` (ex. pause Pomodoro en cours)."""
    start = datetime(2026, 10, 15, constants.WORK_HOURS_END_H - 1, 59, 0)
    clock = _Clock(start)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    summaries: list[DailySummary] = []
    guard.end_of_day_summary_triggered.connect(summaries.append)
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    guard.poll_now()
    clock.advance(constants.POMODORO_WORK_MIN * 60)
    guard.poll_now()
    assert guard.pomodoro_phase is PomodoroPhase.SHORT_BREAK
    assert len(summaries) == 1


def test_end_of_day_summary_uses_the_configured_office_hours_end_hour(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(datetime(2026, 10, 15, 14, 59, 30))
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.set_office_hours(7, 15)
    summaries: list[DailySummary] = []
    guard.end_of_day_summary_triggered.connect(summaries.append)
    guard.poll_now()
    _poll_through(guard, clock, 30)
    assert len(summaries) == 1


def test_no_end_of_day_summary_when_iris_is_opened_after_office_hours(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Ouvrir Iris le soir ne doit pas accueillir avec "Journée terminée"."""
    clock = _Clock(_OUT_OF_HOURS)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    summaries: list[DailySummary] = []
    guard.end_of_day_summary_triggered.connect(summaries.append)
    guard.poll_now()
    _poll_through(guard, clock, 120)
    assert summaries == []


# ─── Rappel de pause (break_reminder_triggered) ────────────────────────────


def test_break_reminder_enabled_defaults_to_true(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    assert guard.break_reminder_enabled is True


def test_set_break_reminder_enabled_updates_the_property(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.set_break_reminder_enabled(False)
    assert guard.break_reminder_enabled is False


def test_poll_does_not_emit_break_reminder_before_the_interval_elapses(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    reminders: list[int] = []
    guard.break_reminder_triggered.connect(reminders.append)
    guard.poll_now()
    clock.advance(constants.BREAK_REMINDER_INTERVAL_MIN * 60 - 1)
    guard.poll_now()
    assert reminders == []


def test_poll_emits_break_reminder_once_the_interval_elapses(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    reminders: list[int] = []
    guard.break_reminder_triggered.connect(reminders.append)
    guard.poll_now()
    _poll_through(guard, clock, constants.BREAK_REMINDER_INTERVAL_MIN * 60)
    assert reminders == [constants.BREAK_REMINDER_INTERVAL_MIN * 60]


def test_poll_emits_break_reminder_again_after_another_interval(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    reminders: list[int] = []
    guard.break_reminder_triggered.connect(reminders.append)
    guard.poll_now()
    _poll_through(guard, clock, 2 * constants.BREAK_REMINDER_INTERVAL_MIN * 60)
    assert len(reminders) == 2


def test_poll_does_not_emit_break_reminder_when_disabled(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.set_break_reminder_enabled(False)
    reminders: list[int] = []
    guard.break_reminder_triggered.connect(reminders.append)
    guard.poll_now()
    clock.advance(constants.BREAK_REMINDER_INTERVAL_MIN * 60)
    guard.poll_now()
    assert reminders == []


def test_break_reminder_streak_resets_during_a_pomodoro_break(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Une pause Pomodoro remet le chrono de travail continu à zéro.

    Sans ce reset, enchaîner des phases de travail Pomodoro séparées par
    des pauses finirait quand même par déclencher le rappel (la durée
    cumulée des phases de travail, pas la durée depuis la dernière pause,
    franchirait l'intervalle) — ce n'est pas le comportement voulu : le
    rappel sert à détecter l'ABSENCE de pause, pas le temps de travail total.
    """
    start = datetime(2026, 10, 15, 10, 0, 0)
    clock = _Clock(start)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    reminders: list[int] = []
    guard.break_reminder_triggered.connect(reminders.append)
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    for _ in range(3):
        clock.advance(constants.POMODORO_WORK_MIN * 60)
        guard.poll_now()
        assert guard.pomodoro_phase in (PomodoroPhase.SHORT_BREAK, PomodoroPhase.LONG_BREAK)
        clock.advance(constants.POMODORO_SHORT_BREAK_MIN * 60)
        guard.poll_now()
    assert reminders == []


def test_break_reminder_never_fires_during_a_long_pomodoro_work_phase(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Une session Pomodoro volontairement longue (> l'intervalle du rappel) n'est pas interrompue.

    Le rappel est désactivé pendant TOUT le mode Pomodoro (pas seulement
    pendant les pauses) : sans ça, un utilisateur qui configure une phase de
    travail de 90 min (> `BREAK_REMINDER_INTERVAL_MIN`, 60 min) recevrait
    quand même le rappel en plein milieu de sa phase de travail volontaire
    (retour de Gaston, 2026-12-16).
    """
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    guard.set_pomodoro_durations(work_min=90, short_break_min=5, long_break_min=15)
    reminders: list[int] = []
    guard.break_reminder_triggered.connect(reminders.append)
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    clock.advance(
        80 * 60
    )  # 80 min de travail : toujours dans la phase (90 min), déjà > l'intervalle
    guard.poll_now()
    assert guard.pomodoro_phase is PomodoroPhase.WORK
    assert reminders == []


def test_break_reminder_streak_resets_outside_work_hours(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=_WindowBox(None), qt_app=qt_app)
    reminders: list[int] = []
    guard.break_reminder_triggered.connect(reminders.append)
    guard.poll_now()
    clock.advance(constants.BREAK_REMINDER_INTERVAL_MIN * 60 - 60)
    guard.set_surveillance_override(False)
    guard.poll_now()
    guard.set_surveillance_override(None)
    clock.advance(60)
    guard.poll_now()
    assert reminders == []


# ─── Interruptions, distractions et notifications ──────────────────────────


def test_no_break_reminder_while_the_user_is_on_a_distraction(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Jamais "fais une pause" en même temps que "remets-toi au travail"."""
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    reminders: list[int] = []
    guard.break_reminder_triggered.connect(reminders.append)
    guard.poll_now()
    _poll_through(guard, clock, 2 * constants.BREAK_REMINDER_INTERVAL_MIN * 60)
    assert reminders == []


def test_a_computer_sleep_is_neither_counted_nor_a_work_streak(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_productive_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    reminders: list[int] = []
    guard.break_reminder_triggered.connect(reminders.append)
    guard.poll_now()
    clock.advance(3 * 60 * 60)
    guard.poll_now()
    assert guard.daily_summary(clock.current.date()).productive_seconds == 0
    assert reminders == []


def test_time_spent_while_stopped_is_not_counted(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_productive_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.poll_now()
    guard.stop()
    clock.advance(30)
    guard.poll_now()
    assert guard.daily_summary(clock.current.date()).productive_seconds == 0


def test_a_slightly_early_timer_tick_is_not_truncated(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_productive_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.poll_now()
    for _ in range(10):
        clock.current += timedelta(seconds=1.98)
        guard.poll_now()
    assert guard.daily_summary(clock.current.date()).productive_seconds == 20


def test_legitimate_verdicts_do_not_use_up_the_alerts(tmp_path: Path, qt_app: QApplication) -> None:
    """Trois fenêtres jugées légitimes désactivaient ensuite les alertes."""
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    detector = guard._detector
    detector.observe(_distracting_window(), ActivityCategory.DISTRACTING, clock.current)
    for _ in range(constants.MAX_ALERTS_PER_SESSION):
        detector.record_silent_check(clock.current)
    clock.advance(30)
    detector.observe(_distracting_window(), ActivityCategory.DISTRACTING, clock.current)
    assert detector.session.alerts_sent == 0
    detector.observe(
        ActiveWindow(process_name="netflix.exe", title="Netflix"),
        ActivityCategory.DISTRACTING,
        clock.current,
    )
    assert detector.should_alert(clock.current, threshold_s=1)


def test_stopping_focus_guard_in_deep_work_restores_notifications(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    controller = _FakeNotificationController()
    guard = _build_focus_guard(
        tmp_path,
        clock=clock,
        window_box=_WindowBox(None),
        qt_app=qt_app,
        notification_controller=controller,
    )
    guard.start()
    guard.set_mode(FocusMode.DEEP_WORK)
    guard.stop()
    assert controller.suppressed is False
    guard.start()
    assert controller.suppressed is True
    guard.stop()


@pytest.mark.parametrize("mode", [FocusMode.POMODORO, FocusMode.DEEP_WORK])
def test_a_mode_chosen_while_off_waits_until_the_module_is_back_on(
    tmp_path: Path, qt_app: QApplication, mode: FocusMode
) -> None:
    """Les notifications étaient coupées, et le minuteur figé, sans que rien ne surveille."""
    controller = _FakeNotificationController()
    sweeper = _FakeAllDistractingMinimizer()
    guard = _build_focus_guard(
        tmp_path,
        clock=_Clock(_WORK_HOUR),
        window_box=_WindowBox(None),
        qt_app=qt_app,
        notification_controller=controller,
        minimize_all_distracting=sweeper,
    )
    guard.start()
    guard.stop()

    guard.set_mode(mode)

    assert guard.mode is mode
    assert (controller.suppressed, sweeper.calls) == (False, 0)
    assert guard.pomodoro_phase is PomodoroPhase.IDLE

    guard.start()

    in_deep_work = mode is FocusMode.DEEP_WORK
    assert (controller.suppressed, sweeper.calls) == (in_deep_work, int(in_deep_work))
    assert (guard.pomodoro_phase is PomodoroPhase.WORK) is not in_deep_work

    guard.stop()

    assert controller.suppressed is False
    assert guard.pomodoro_phase is PomodoroPhase.IDLE


# ─── Ignorer les alertes (snooze, voir snooze_alerts_for) ──────────────────


def _youtube_window(video_title: str) -> ActiveWindow:
    return ActiveWindow(process_name="chrome.exe", title=f"{video_title} - YouTube")


def _build_focus_guard_with_ai(
    tmp_path: Path, *, window_box: _WindowBox, clock: _Clock
) -> FocusGuard:
    """Comme `_build_focus_guard`, mais avec l'IA (toujours "distraction") et le consentement
    accordé — nécessaire pour les fenêtres `UNKNOWN` (ex. YouTube, jamais matchée niveau 1)."""
    repository = FakeActivityRepository()
    consent_manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    consent_manager.set_consent(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION, granted=True)
    return FocusGuard(
        track_activity_time=TrackActivityTime(repository),
        compute_daily_summary=ComputeDailySummary(repository),
        compute_weekly_summary=ComputeWeeklySummary(repository),
        compute_monthly_summary=ComputeMonthlySummary(repository),
        work_list=SqliteWorkListRepository(tmp_path / "work_list.db"),
        classify_activity=ClassifyActivity(consent_manager, classifier=_FakeClassifier()),
        window_provider=window_box,
        now_provider=clock,
        notification_controller=_FakeNotificationController(),
        minimize_distraction=_FakeMinimizer(),
        verdict_cache=_FakeVerdictCacheRepository(),
        run_in_background=_run_now,
    )


def test_snooze_alerts_for_suppresses_the_next_alert_for_the_same_label(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=constants.DISTRACTION_THRESHOLD_FREE_S):
        clock.advance(2)
        guard.poll_now()
    assert len(alerts) == 1

    guard.snooze_alerts_for("Instagram", clock.current)
    clock.advance(constants.ALERT_COOLDOWN_S + 2)
    guard.poll_now()

    assert len(alerts) == 1
    assert guard.daily_summary(clock.current.date()).alert_count == 1


def test_snooze_does_not_affect_tracked_time_in_the_bilan(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """ "Ignorer" coupe seulement l'alerte visible — le temps réel reste compté."""
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=constants.DISTRACTION_THRESHOLD_FREE_S):
        clock.advance(2)
        guard.poll_now()
    guard.snooze_alerts_for("Instagram", clock.current)
    before = guard.daily_summary(clock.current.date()).distracting_seconds

    clock.advance(60)
    guard.poll_now()

    assert guard.daily_summary(clock.current.date()).distracting_seconds > before


def test_snooze_expires_after_alert_snooze_minutes(tmp_path: Path, qt_app: QApplication) -> None:
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_distracting_window())
    guard = _build_focus_guard(tmp_path, clock=clock, window_box=window_box, qt_app=qt_app)
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=constants.DISTRACTION_THRESHOLD_FREE_S):
        clock.advance(2)
        guard.poll_now()
    guard.snooze_alerts_for("Instagram", clock.current)

    _poll_through(guard, clock, constants.ALERT_SNOOZE_MINUTES * 60 + 4)

    assert len(alerts) == 2


def test_current_alert_label_and_site_scope_reflect_the_last_alert(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """YouTube : le libellé (titre vidéo) et le scope "site" doivent être distincts."""
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_youtube_window("Funny cats"))
    guard = _build_focus_guard_with_ai(tmp_path, window_box=window_box, clock=clock)
    seen: list[tuple[str, str | None]] = []
    guard.alert_triggered.connect(
        lambda _message: seen.append((guard.current_alert_label, guard.current_alert_site_scope))
    )
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=constants.DISTRACTION_THRESHOLD_FREE_S):
        clock.advance(2)
        guard.poll_now()

    assert seen == [("Funny cats - YouTube", "YouTube")]


def test_snoozing_a_site_scope_suppresses_alerts_across_different_video_titles(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Ignorer "YouTube" doit couper l'alerte même si la vidéo suivante a un titre différent."""
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_youtube_window("Funny cats"))
    guard = _build_focus_guard_with_ai(tmp_path, window_box=window_box, clock=clock)
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=constants.DISTRACTION_THRESHOLD_FREE_S):
        clock.advance(2)
        guard.poll_now()
    assert len(alerts) == 1

    guard.snooze_alerts_for("YouTube", clock.current)
    window_box.window = _youtube_window("A completely different video")
    clock.advance(constants.ALERT_COOLDOWN_S + 2)
    guard.poll_now()

    assert len(alerts) == 1


def test_confirmed_productive_time_does_not_inflate_the_next_alert_duration(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Régression : du temps confirmé légitime par l'IA ne doit pas s'additionner avec
    la distraction suivante dans le chrono d'alerte.

    Cas réel de Gaston (2026-12-15) : ~20 s de musique de concentration
    jugée légitime par l'IA, puis bascule sur Instagram — l'alerte
    affichait "40 secondes" alors qu'il venait d'arriver sur Instagram,
    parce que le temps "légitime" restait compté dans le chrono
    d'épisode (`DistractionDetector.accumulated_s`).
    """
    clock = _Clock(_WORK_HOUR)
    first_window = _youtube_window("Focus music")
    second_window = _ambiguous_window()
    window_box = _WindowBox(first_window)
    repository = FakeActivityRepository()
    consent_manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    consent_manager.set_consent(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION, granted=True)
    guard = FocusGuard(
        track_activity_time=TrackActivityTime(repository),
        compute_daily_summary=ComputeDailySummary(repository),
        compute_weekly_summary=ComputeWeeklySummary(repository),
        compute_monthly_summary=ComputeMonthlySummary(repository),
        work_list=SqliteWorkListRepository(tmp_path / "work_list.db"),
        classify_activity=ClassifyActivity(
            consent_manager, classifier=_SequentialClassifier([False, True])
        ),
        window_provider=window_box,
        now_provider=clock,
        notification_controller=_FakeNotificationController(),
        minimize_distraction=_FakeMinimizer(),
        verdict_cache=_FakeVerdictCacheRepository(),
        run_in_background=_run_now,
    )
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)

    # 1. Musique de concentration, confirmée légitime par l'IA -- pas d'alerte.
    guard.poll_now()
    threshold = constants.DISTRACTION_THRESHOLD_POMODORO_S
    while clock.current < _WORK_HOUR + timedelta(seconds=threshold):
        clock.advance(2)
        guard.poll_now()
    assert alerts == []

    # 2. Bascule immédiate vers une distraction confirmée -- un seul épisode
    # frais attendu, pas la somme avec le temps légitime précédent.
    window_box.window = second_window
    switch_at = clock.current
    while clock.current < switch_at + timedelta(seconds=threshold):
        clock.advance(2)
        guard.poll_now()

    assert len(alerts) == 1
    assert alerts[0].total_s == threshold


# ─── Cache du verdict IA (voir FocusGuard._cached_verdict) ─────────────────


def _build_focus_guard_with_counting_classifier(
    tmp_path: Path,
    *,
    window_box: _WindowBox,
    clock: _Clock,
    verdict: bool,
    verdict_cache: _FakeVerdictCacheRepository | None = None,
) -> tuple[FocusGuard, _CountingClassifier]:
    repository = FakeActivityRepository()
    consent_manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    consent_manager.set_consent(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION, granted=True)
    classifier = _CountingClassifier(verdict)
    guard = FocusGuard(
        track_activity_time=TrackActivityTime(repository),
        compute_daily_summary=ComputeDailySummary(repository),
        compute_weekly_summary=ComputeWeeklySummary(repository),
        compute_monthly_summary=ComputeMonthlySummary(repository),
        work_list=SqliteWorkListRepository(tmp_path / "work_list.db"),
        classify_activity=ClassifyActivity(consent_manager, classifier=classifier),
        window_provider=window_box,
        now_provider=clock,
        notification_controller=_FakeNotificationController(),
        minimize_distraction=_FakeMinimizer(),
        verdict_cache=verdict_cache or _FakeVerdictCacheRepository(),
        run_in_background=_run_now,
    )
    return guard, classifier


def test_staying_on_the_same_video_reuses_the_cached_ai_verdict(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Régression : 3 appels Groq identiques observés pour la même vidéo YouTube
    en une seule session (retour de Gaston, 2026-12-15) -- un seul appel réel
    doit suffire tant que le libellé (titre de la vidéo) ne change pas."""
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_youtube_window("Quiet jazz for deep concentration"))
    guard, classifier = _build_focus_guard_with_counting_classifier(
        tmp_path, window_box=window_box, clock=clock, verdict=False
    )
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    threshold = constants.DISTRACTION_THRESHOLD_POMODORO_S
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=3 * threshold):
        clock.advance(2)
        guard.poll_now()

    assert classifier.calls == 1


def test_switching_to_a_different_video_asks_the_ai_again(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Changer de vidéo change le libellé -- le cache ne doit pas réutiliser un
    verdict qui concernait un autre contenu (rabbit video vs. musique de concentration)."""
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_youtube_window("Quiet jazz for deep concentration"))
    guard, classifier = _build_focus_guard_with_counting_classifier(
        tmp_path, window_box=window_box, clock=clock, verdict=False
    )
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    threshold = constants.DISTRACTION_THRESHOLD_POMODORO_S
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=threshold):
        clock.advance(2)
        guard.poll_now()
    assert classifier.calls == 1

    window_box.window = _youtube_window("FUNNIEST rabbits compilation")
    switch_at = clock.current
    while clock.current < switch_at + timedelta(seconds=threshold):
        clock.advance(2)
        guard.poll_now()

    assert classifier.calls == 2


def test_cached_verdict_never_expires_even_long_after_the_first_call(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Un retour sur la même fenêtre, même bien plus tard, ne redemande jamais de verdict.

    Pas d'expiration par durée (contrairement à l'ancien cache en mémoire) --
    retour de Gaston, 2026-12-15 : "si on a déjà été dans une app, fenêtre...
    pas besoin de refaire un appel API". Mode par défaut (`MONITORING`), pas
    Pomodoro : une pause Pomodoro suspendrait la détection.
    """
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_youtube_window("Quiet jazz for deep concentration"))
    guard, classifier = _build_focus_guard_with_counting_classifier(
        tmp_path, window_box=window_box, clock=clock, verdict=False
    )
    threshold = constants.DISTRACTION_THRESHOLD_FREE_S
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=threshold):
        clock.advance(2)
        guard.poll_now()
    assert classifier.calls == 1

    clock.advance(10 * 24 * 60 * 60)  # 10 jours plus tard
    switch_at = clock.current
    while clock.current < switch_at + timedelta(seconds=threshold):
        clock.advance(2)
        guard.poll_now()

    assert classifier.calls == 1


def test_verdict_cache_survives_a_focus_guard_restart(tmp_path: Path, qt_app: QApplication) -> None:
    """Un verdict appris par une instance `FocusGuard` doit profiter à la suivante.

    Simule un redémarrage de l'app : même dépôt de cache (ici en mémoire,
    côté réel `SqliteActivityRepository` -- un seul fichier partagé), mais 2
    instances de `FocusGuard` distinctes. La 2e ne doit plus jamais appeler
    l'IA pour une fenêtre déjà tranchée par la 1re.
    """
    shared_cache = _FakeVerdictCacheRepository()
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_youtube_window("Quiet jazz for deep concentration"))
    threshold = constants.DISTRACTION_THRESHOLD_FREE_S

    first_guard, first_classifier = _build_focus_guard_with_counting_classifier(
        tmp_path, window_box=window_box, clock=clock, verdict=False, verdict_cache=shared_cache
    )
    first_guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=threshold):
        clock.advance(2)
        first_guard.poll_now()
    assert first_classifier.calls == 1

    second_guard, second_classifier = _build_focus_guard_with_counting_classifier(
        tmp_path, window_box=window_box, clock=clock, verdict=False, verdict_cache=shared_cache
    )
    switch_at = clock.current
    while clock.current < switch_at + timedelta(seconds=threshold):
        clock.advance(2)
        second_guard.poll_now()

    assert second_classifier.calls == 0


def test_clear_verdict_cache_forces_a_fresh_ai_call_on_the_next_poll(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Réglage "Vider le cache" (écran Réglages) : une fenêtre déjà connue redemande un verdict.

    Retour de Gaston, 2026-12-15 : "vider le cache" doit être une action
    explicite de l'utilisateur, pas une expiration automatique.
    """
    clock = _Clock(_WORK_HOUR)
    window_box = _WindowBox(_youtube_window("Quiet jazz for deep concentration"))
    guard, classifier = _build_focus_guard_with_counting_classifier(
        tmp_path, window_box=window_box, clock=clock, verdict=False
    )
    threshold = constants.DISTRACTION_THRESHOLD_FREE_S
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=threshold):
        clock.advance(2)
        guard.poll_now()
    assert classifier.calls == 1

    guard.clear_verdict_cache()

    switch_at = clock.current
    while clock.current < switch_at + timedelta(seconds=threshold):
        clock.advance(2)
        guard.poll_now()

    assert classifier.calls == 2


def test_abandoning_an_unconfirmed_window_does_not_inflate_the_next_alert(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Régression : alerte inexpliquée après <10 s sur une nouvelle fenêtre
    (retour de Gaston, 2026-12-15) -- causée par du temps `UNKNOWN` jamais
    tranché (ex. classification Groq indisponible) qui restait "en banque"
    une fois la fenêtre abandonnée pour une autre.
    """
    clock = _Clock(_WORK_HOUR)
    first_window = _youtube_window("Sign up or sign in")
    second_window = _youtube_window("FUNNIEST Rabbits compilation")
    window_box = _WindowBox(first_window)
    repository = FakeActivityRepository()
    consent_manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    consent_manager.set_consent(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION, granted=True)
    guard = FocusGuard(
        track_activity_time=TrackActivityTime(repository),
        compute_daily_summary=ComputeDailySummary(repository),
        compute_weekly_summary=ComputeWeeklySummary(repository),
        compute_monthly_summary=ComputeMonthlySummary(repository),
        # `None` : classification indisponible/ratée (timeout, réponse Groq
        # malformée) sur la 1re fenêtre -- reproduit exactement le cas réel.
        work_list=SqliteWorkListRepository(tmp_path / "work_list.db"),
        classify_activity=ClassifyActivity(
            consent_manager, classifier=_SequentialClassifier([None, True])
        ),
        window_provider=window_box,
        now_provider=clock,
        notification_controller=_FakeNotificationController(),
        minimize_distraction=_FakeMinimizer(),
        verdict_cache=_FakeVerdictCacheRepository(),
        run_in_background=_run_now,
    )
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)

    # 1. Fenêtre jamais tranchée (classification indisponible) -- pas d'alerte.
    guard.poll_now()
    threshold = constants.DISTRACTION_THRESHOLD_POMODORO_S
    while clock.current < _WORK_HOUR + timedelta(seconds=threshold):
        clock.advance(2)
        guard.poll_now()
    assert alerts == []

    # 2. Bascule vers une autre fenêtre -- quelques secondes seulement ne
    # doivent PAS suffire à alerter : le temps abandonné de la 1re fenêtre
    # ne doit plus compter.
    window_box.window = second_window
    switch_at = clock.current
    for _ in range(5):
        clock.advance(2)
        guard.poll_now()
    assert alerts == []

    # 3. Il faut un plein nouveau seuil sur la 2e fenêtre pour alerter, et la
    # durée annoncée doit refléter seulement son propre temps.
    while clock.current < switch_at + timedelta(seconds=threshold):
        clock.advance(2)
        guard.poll_now()

    assert len(alerts) == 1
    assert alerts[0].total_s == threshold


# ─── Fenêtres utilitaires ignorées (ex. popup Picture-in-Picture Chrome) ───


def test_picture_in_picture_window_does_not_block_the_next_alert(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Régression : bascule entre 2 onglets YouTube (jazz légitime -> popup
    flottante "Picture-in-picture" -> vidéo distrayante) ne doit ni consulter
    l'IA pour la popup PiP, ni empêcher/retarder l'alerte sur la vidéo
    suivante (retour de Gaston, 2026-12-15 : vidéo clairement distrayante
    jamais détectée après bascule d'onglet -- "Picture-in-picture" tranchée
    légitime par erreur et mise en cache, créant un angle mort permanent).
    """
    clock = _Clock(_WORK_HOUR)
    jazz_window = _youtube_window("quiet house jazz for deep concentration")
    pip_window = ActiveWindow(process_name="chrome.exe", title="Picture-in-picture")
    rabbits_window = _youtube_window("FUNNIEST Rabbits compilation")
    window_box = _WindowBox(jazz_window)
    repository = FakeActivityRepository()
    consent_manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    consent_manager.set_consent(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION, granted=True)
    guard = FocusGuard(
        track_activity_time=TrackActivityTime(repository),
        compute_daily_summary=ComputeDailySummary(repository),
        compute_weekly_summary=ComputeWeeklySummary(repository),
        compute_monthly_summary=ComputeMonthlySummary(repository),
        # 1er appel (jazz) : légitime. 2e (lapin) : distraction. Si la popup
        # PiP consultait l'IA par erreur, elle consommerait le verdict
        # "distraction" à la place du lapin (ou provoquerait un 3e appel
        # jamais fourni ici, `IndexError`).
        work_list=SqliteWorkListRepository(tmp_path / "work_list.db"),
        classify_activity=ClassifyActivity(
            consent_manager, classifier=_SequentialClassifier([False, True])
        ),
        window_provider=window_box,
        now_provider=clock,
        notification_controller=_FakeNotificationController(),
        minimize_distraction=_FakeMinimizer(),
        verdict_cache=_FakeVerdictCacheRepository(),
        run_in_background=_run_now,
    )
    guard.start()
    guard.set_mode(FocusMode.POMODORO)
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)
    threshold = constants.DISTRACTION_THRESHOLD_POMODORO_S

    # 1. Musique de concentration, confirmée légitime -- pas d'alerte.
    guard.poll_now()
    while clock.current < _WORK_HOUR + timedelta(seconds=threshold):
        clock.advance(2)
        guard.poll_now()
    assert alerts == []

    # 2. Bascule vers l'onglet du lapin -- Chrome affiche d'abord sa popup
    # flottante "Picture-in-picture" pendant quelques polls : rien ne doit
    # être compté ni classé pendant ce temps.
    window_box.window = pip_window
    for _ in range(5):
        clock.advance(2)
        guard.poll_now()
    assert alerts == []

    # 3. Le vrai onglet (vidéo du lapin) redevient au premier plan -- il
    # faut un plein seuil sur SA propre durée pour alerter, pas gonflée par
    # le temps passé sur la popup PiP.
    window_box.window = rabbits_window
    switch_at = clock.current
    while clock.current < switch_at + timedelta(seconds=threshold):
        clock.advance(2)
        guard.poll_now()

    assert len(alerts) == 1
    assert alerts[0].total_s == threshold


# ─── IA en arrière-plan ─────────────────────────────────────────────────────


class _HeldRunner:
    """Garde la réponse de l'IA en attente jusqu'à `answer()`, comme un réseau lent."""

    def __init__(self) -> None:
        self.asked = 0
        self._future: Future[bool | None] = Future()

    def __call__(self, task: Callable[[], bool | None]) -> Future[bool | None]:
        del task
        self.asked += 1
        self._future = Future()
        return self._future

    def answer(self, verdict: bool | None) -> None:
        self._future.set_result(verdict)


def _build_focus_guard_waiting_for_ai(
    tmp_path: Path, *, clock: _Clock, runner: _HeldRunner
) -> FocusGuard:
    repository = FakeActivityRepository()
    consent_manager = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    return FocusGuard(
        track_activity_time=TrackActivityTime(repository),
        compute_daily_summary=ComputeDailySummary(repository),
        compute_weekly_summary=ComputeWeeklySummary(repository),
        compute_monthly_summary=ComputeMonthlySummary(repository),
        work_list=SqliteWorkListRepository(tmp_path / "work_list.db"),
        classify_activity=ClassifyActivity(consent_manager, classifier=None),
        window_provider=_WindowBox(_ambiguous_window()),
        now_provider=clock,
        notification_controller=_FakeNotificationController(),
        minimize_distraction=_FakeMinimizer(),
        verdict_cache=_FakeVerdictCacheRepository(),
        run_in_background=runner,
    )


def test_a_slow_ai_answer_does_not_block_and_no_time_is_lost(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    runner = _HeldRunner()
    guard = _build_focus_guard_waiting_for_ai(tmp_path, clock=clock, runner=runner)
    guard.poll_now()

    _poll_through(guard, clock, 60)
    assert runner.asked == 1  # une seule demande tant que la réponse n'est pas là
    assert guard.daily_summary(clock.current.date()).distracting_seconds == 0

    runner.answer(True)
    clock.advance(2)
    guard.poll_now()

    assert guard.daily_summary(clock.current.date()).distracting_seconds == 62


def test_an_unknown_window_shows_in_the_summary_within_seconds(
    tmp_path: Path, qt_app: QApplication
) -> None:
    """Le verdict n'attend plus le seuil d'alerte (1 h en mode libre)."""
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard_with_ai(
        tmp_path, window_box=_WindowBox(_ambiguous_window()), clock=clock
    )
    guard.poll_now()

    for _ in range(5):
        clock.advance(2)
        guard.poll_now()

    assert guard.daily_summary(clock.current.date()).distracting_seconds == 10


def test_an_unavailable_ai_is_not_asked_again_at_every_poll(
    tmp_path: Path, qt_app: QApplication
) -> None:
    clock = _Clock(_WORK_HOUR)
    runner = _HeldRunner()
    guard = _build_focus_guard_waiting_for_ai(tmp_path, clock=clock, runner=runner)
    guard.poll_now()
    _poll_through(guard, clock, constants.AI_CLASSIFICATION_DELAY_S)
    runner.answer(None)

    _poll_through(guard, clock, 60)

    assert runner.asked == 1


# ─── Effacer l'historique ───────────────────────────────────────────────────

_FILM = ActiveWindow("chrome.exe", "Film du soir - Netflix")
_COURSE = ActiveWindow("chrome.exe", "Cours de finance - Google Chrome")


def test_clear_history_forgets_everything_but_the_work_list(
    tmp_path: Path, qt_app: QApplication
) -> None:
    repository = SqliteActivityRepository(tmp_path / "activity.db")
    clock = _Clock(_WORK_HOUR)
    today = _WORK_HOUR.date()
    guard = _build_focus_guard(
        tmp_path,
        clock=clock,
        window_box=_WindowBox(_FILM),
        qt_app=qt_app,
        repository=repository,
        verdict_cache=repository,
    )
    alerts: list[DistractionAlert] = []
    guard.alert_triggered.connect(alerts.append)
    guard.mark_as_work(_COURSE.title)
    repository.cache_verdict("Une page", True)
    _poll_through(guard, clock, constants.DISTRACTION_THRESHOLD_FREE_S + 60)
    assert len(alerts) == guard.daily_summary(today).alert_count == 1

    guard.clear_history()

    summary = guard.daily_summary(today)
    assert (summary.tracked_seconds, summary.alert_count, summary.events) == (0, 0, ())
    assert repository.get_cached_verdict("Une page") is None
    assert guard.work_list == (_COURSE.title,)
    # Ni le temps ni l'alerte de l'épisode effacé ne reviennent par la mémoire d'Iris.
    _poll_through(guard, clock, constants.ALERT_COOLDOWN_S + 60)
    assert guard.daily_summary(today).tracked_seconds <= constants.ALERT_COOLDOWN_S + 60
    assert len(alerts) == 1


def test_clear_history_drops_the_answer_still_expected_from_the_ai(
    tmp_path: Path, qt_app: QApplication
) -> None:
    repository = SqliteActivityRepository(tmp_path / "activity.db")
    clock = _Clock(_WORK_HOUR)
    answer: Future[bool | None] = Future()
    guard = _build_focus_guard(
        tmp_path,
        clock=clock,
        window_box=_WindowBox(_COURSE),
        qt_app=qt_app,
        repository=repository,
        verdict_cache=repository,
        run_in_background=lambda _task: answer,
    )
    _run_at_real_pace(guard, clock, 60)

    guard.clear_history()
    answer.set_result(True)
    guard.poll_now()

    assert repository.get_cached_verdict(_COURSE.title) is None
    assert guard.daily_summary(_WORK_HOUR.date()).events == ()


def test_clear_history_says_when_the_database_is_busy(
    tmp_path: Path, qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "activity.db"
    # Sans les 5 s pendant lesquelles SQLite attend que la base se libère.
    monkeypatch.setattr(
        SqliteActivityRepository, "_connect", lambda _self: sqlite3.connect(path, timeout=0)
    )
    repository = SqliteActivityRepository(path)
    clock = _Clock(_WORK_HOUR)
    guard = _build_focus_guard(
        tmp_path,
        clock=clock,
        window_box=_WindowBox(_FILM),
        qt_app=qt_app,
        repository=repository,
    )
    _run_at_real_pace(guard, clock, 20)
    other_program = sqlite3.connect(path)
    other_program.execute("BEGIN EXCLUSIVE")

    with pytest.raises(sqlite3.Error):
        guard.clear_history()

    other_program.close()
    assert guard.daily_summary(_WORK_HOUR.date()).distracting_seconds > 0
