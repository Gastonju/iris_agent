"""Simulation d'Iris de bout en bout : vrai `FocusGuard`, vraies popups, temps accéléré.

Seuls sont simulés ce que les tests ne peuvent pas toucher : l'heure, la fenêtre
active, l'IA et les notifications système. Les titres de fenêtres viennent de
l'usage réel (journal de Gaston), pas de titres idéaux inventés pour passer.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtWidgets import QPushButton

from modules.focus_guard import constants, pomodoro
from modules.focus_guard.adapters.sqlite_work_list_repository import SqliteWorkListRepository
from modules.focus_guard.capsule import Capsule
from modules.focus_guard.dev_fast_mode import apply_fast_test_overrides
from modules.focus_guard.focus_guard import FocusGuard
from modules.focus_guard.popups import PopupPresenter
from modules.focus_guard.use_cases.activity_classifier import ActivityClassifier
from modules.focus_guard.use_cases.classify_activity import ClassifyActivity
from modules.focus_guard.use_cases.compute_daily_summary import ComputeDailySummary
from modules.focus_guard.use_cases.compute_monthly_summary import ComputeMonthlySummary
from modules.focus_guard.use_cases.compute_weekly_summary import ComputeWeeklySummary
from modules.focus_guard.use_cases.track_activity_time import TrackActivityTime
from modules.focus_guard.widgets import DistractionNotification
from modules.focus_guard.window_watcher import ActiveWindow
from shared.ask_ai import AiError
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from tests.test_focus_guard_activity import FakeActivityRepository

MORNING = datetime(2026, 12, 21, 9, 30, 0)
_POLL_S = constants.POLL_INTERVAL_MS // 1000
_AI_ANSWER_DELAY_S = 2
# De quoi laisser Deep Work ranger une distraction : son délai, plus deux relevés.
PUT_AWAY_S = constants.DISTRACTION_THRESHOLD_DEEP_WORK_S + 2 * _POLL_S

CODE = ActiveWindow("Code.exe", "main.py - iris_agent - Visual Studio Code")
YOUTUBE_HOME = ActiveWindow("chrome.exe", "YouTube - Google Chrome")

DISTRACTIONS: dict[str, ActiveWindow] = {
    "accueil YouTube": YOUTUBE_HOME,
    "accueil YouTube, badge": ActiveWindow("chrome.exe", "(3) YouTube - Google Chrome"),
    "abonnements YouTube": ActiveWindow("chrome.exe", "Abonnements - YouTube - Google Chrome"),
    "vidéo YouTube": ActiveWindow(
        "chrome.exe", "Is there cheating in Japan? - YouTube - Google Chrome"
    ),
    "Instagram": ActiveWindow("chrome.exe", "Instagram - Google Chrome"),
    "Movix": ActiveWindow("chrome.exe", "Murder (2014) - Movix - Google Chrome"),
    "Crunchyroll": ActiveWindow("chrome.exe", "Crunchyroll: regarder des anime - Google Chrome"),
    "site inconnu": ActiveWindow("firefox.exe", "Série saison 2 épisode 4 — Mozilla Firefox"),
    "Steam": ActiveWindow("steam.exe", "Steam"),
}
WORK: dict[str, ActiveWindow] = {
    "VS Code": CODE,
    "Excel": ActiveWindow("EXCEL.EXE", "Netflix - valorisation.xlsx - Excel"),
    "documentaire YouTube": ActiveWindow(
        "chrome.exe", "The Thinking Game | Documentary - YouTube - Google Chrome"
    ),
    "page inconnue": ActiveWindow("chrome.exe", "Modèle de Black-Scholes - Google Chrome"),
}
_ENTERTAINING = ("cheating", "Série saison")


class _CautiousAi:
    """Répond comme la vraie IA : distraction seulement si le titre le dit clairement.

    Un titre générique ("YouTube - Google Chrome") est jugé légitime, comme dans le
    vrai cache de Gaston. Une IA de test qui répond toujours "distraction" cachait
    ce bug.
    """

    def __init__(self) -> None:
        self.asked: list[str] = []

    def is_distracting(self, context: str) -> bool | None:
        self.asked.append(context)
        return any(word in context for word in _ENTERTAINING)


class _Notifications:
    def suppress_all(self) -> None: ...

    def restore(self) -> None: ...


class _VerdictCache:
    def __init__(self, verdicts: dict[str, bool]) -> None:
        self._verdicts = verdicts

    def get_cached_verdict(self, label: str) -> bool | None:
        return self._verdicts.get(label)

    def cache_verdict(self, label: str, verdict: bool) -> None:
        self._verdicts[label] = verdict

    def clear_all_verdicts(self) -> None:
        self._verdicts.clear()


@dataclass(frozen=True)
class Shown:
    """Une popup apparue pendant la simulation (textes copiés : la capsule est ensuite détruite)."""

    kind: str
    title: str
    phrase: str
    at: datetime
    phase: pomodoro.PomodoroPhase


def press(capsule: Capsule | None, text: str) -> None:
    """Clique le bouton `text` d'une capsule."""
    assert capsule is not None, f"aucune popup affichée : impossible de cliquer {text!r}"
    buttons = {button.text(): button for button in capsule.findChildren(QPushButton)}
    buttons[text].click()


class IrisSimulation:
    """Fait vivre Iris poll après poll, en fermant les popups comme leurs minuteurs."""

    def __init__(
        self,
        tmp_path: Path,
        *,
        start: datetime = MORNING,
        verdicts: dict[str, bool] | None = None,
        classifier: ActivityClassifier | None = None,
    ) -> None:
        self.now = start
        self.window: ActiveWindow | None = CODE
        self.minimized = 0
        self.shown: list[Shown] = []
        self.ai = _CautiousAi()
        self._ai_answers: list[tuple[datetime, Future[bool | None], Callable[[], bool | None]]] = []
        self._opened_at: dict[Capsule, datetime] = {}
        self.repository = repository = FakeActivityRepository()
        consent = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
        self.guard = FocusGuard(
            track_activity_time=TrackActivityTime(repository),
            compute_daily_summary=ComputeDailySummary(repository),
            compute_weekly_summary=ComputeWeeklySummary(repository),
            compute_monthly_summary=ComputeMonthlySummary(repository),
            classify_activity=ClassifyActivity(consent, classifier=classifier or self.ai),
            work_list=SqliteWorkListRepository(tmp_path / "work_list.db"),
            window_provider=lambda: self.window,
            now_provider=lambda: self.now,
            notification_controller=_Notifications(),
            minimize_distraction=self._minimize,
            minimize_all_distracting=lambda is_distracting: 0,
            verdict_cache=_VerdictCache(verdicts if verdicts is not None else {}),
            run_in_background=self._ask_ai,
        )

    def connect_popups(self) -> None:
        """Branche les vraies popups et démarre (déjà fait par `main` pour l'app entière)."""
        PopupPresenter(self.guard)
        self.guard.start()
        self.watch_popups()

    def watch_popups(self) -> None:
        """Note chaque popup affichée."""
        show = self.popups._show

        def _record_and_show(capsule: Capsule) -> None:
            self._opened_at[capsule] = self.now
            self.shown.append(
                Shown(
                    type(capsule).__name__,
                    capsule._title_label.text(),
                    capsule._phrase_label.text(),
                    self.now,
                    self.guard.pomodoro_phase,
                )
            )
            show(capsule)

        self.popups._show = _record_and_show  # type: ignore[method-assign]

    @property
    def popups(self) -> PopupPresenter:
        """Les popups branchées sur ce `FocusGuard`."""
        presenter = self.guard.findChild(PopupPresenter)
        assert isinstance(presenter, PopupPresenter), "popups non branchées"
        return presenter

    @property
    def open_popups(self) -> list[Capsule]:
        """Popups visibles (celles en train de se fermer ne comptent plus)."""
        return [capsule for capsule in self.popups._alive if not capsule.is_closing]

    @property
    def alerts(self) -> list[Shown]:
        """Alertes de distraction affichées jusqu'ici."""
        return [shown for shown in self.shown if shown.kind == DistractionNotification.__name__]

    def step(self) -> None:
        """Avance d'un poll (2 s), minuteurs des popups et réponses de l'IA compris."""
        self.now += timedelta(seconds=_POLL_S)
        for answer in [answer for answer in self._ai_answers if answer[0] <= self.now]:
            self._ai_answers.remove(answer)
            _, future, task = answer
            try:
                future.set_result(task())
            except AiError as error:
                future.set_exception(error)
        self._close_expired_popups()
        self.guard.poll_now()

    def run(self, seconds: float) -> None:
        """Laisse passer `seconds`."""
        end = self.now + timedelta(seconds=seconds)
        while self.now < end:
            self.step()

    def run_until(self, condition: Callable[[], bool], *, within_s: float) -> None:
        """Laisse passer le temps jusqu'à `condition`, qui doit arriver avant `within_s`."""
        deadline = self.now + timedelta(seconds=within_s)
        while not condition():
            assert self.now < deadline, f"rien ne s'est passé en {within_s} s"
            self.step()

    def _close_expired_popups(self) -> None:
        for capsule in list(self.popups._alive):
            lifetime_ms = capsule._auto_dismiss_ms
            if lifetime_ms is not None and self.now >= self._opened_at[capsule] + timedelta(
                milliseconds=lifetime_ms
            ):
                capsule.dismiss()
            if capsule.is_closing:
                capsule._finish_close()

    def _ask_ai(self, task: Callable[[], bool | None]) -> Future[bool | None]:
        future: Future[bool | None] = Future()
        due = self.now + timedelta(seconds=_AI_ANSWER_DELAY_S)
        self._ai_answers.append((due, future, task))
        return future

    def _minimize(self) -> bool:
        self.minimized += 1
        self.window = CODE
        return True


def enable_fast_mode(monkeypatch: pytest.MonkeyPatch, seconds: int) -> None:
    """Applique le vrai `--fast`, annulé à la fin du test."""
    for name in (
        "DISTRACTION_THRESHOLD_POMODORO_S",
        "DISTRACTION_THRESHOLD_FREE_S",
        "ALERT_COOLDOWN_S",
        "DISTRACTION_RECOVERY_S",
        "BREAK_REMINDER_INTERVAL_S",
    ):
        monkeypatch.setattr(constants, name, getattr(constants, name))
    for phase, duration in pomodoro._PHASE_DURATIONS_S.items():
        monkeypatch.setitem(pomodoro._PHASE_DURATIONS_S, phase, duration)
    apply_fast_test_overrides(seconds)
