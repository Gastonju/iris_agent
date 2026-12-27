"""Scénarios de bout en bout de Focus Guard, dans chaque mode et à chaque vitesse.

Ces tests décrivent ce que l'utilisateur voit, pas une fonction isolée : les
tests unitaires passaient tous alors qu'aucune alerte n'était possible en
Pomodoro avec `--fast`, ni sur l'accueil de YouTube (retour de Gaston, 2026-12-22).
"""

from __future__ import annotations

import logging
import random
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import groq
import httpx
import pytest
from PySide6.QtWidgets import QApplication

from modules.focus_guard import constants, popups
from modules.focus_guard.adapters.groq_activity_classifier import GroqActivityClassifier
from modules.focus_guard.detector import work_key
from modules.focus_guard.mode import FocusMode
from modules.focus_guard.pomodoro import PomodoroPhase
from modules.focus_guard.widgets import (
    CyclesFinishedNotification,
    DistractionNotification,
    InfoNotification,
    PutAwayNotification,
)
from modules.focus_guard.window_watcher import ActiveWindow
from tests._iris_simulation import (
    CODE,
    DISTRACTIONS,
    MORNING,
    PUT_AWAY_S,
    WORK,
    YOUTUBE_HOME,
    IrisSimulation,
    enable_fast_mode,
    press,
)

_REST = (PomodoroPhase.SHORT_BREAK, PomodoroPhase.LONG_BREAK, PomodoroPhase.FINISHED)
_HOUR = 3600
# Temps que met l'IA à juger un site inconnu, délai avant la question compris.
_FIRST_VERDICT_S = constants.AI_CLASSIFICATION_DELAY_S + 4
_WORK_BUTTON = "C'est du travail"

_Start = Callable[[], IrisSimulation]


def _simulation(tmp_path: Path) -> IrisSimulation:
    iris = IrisSimulation(tmp_path)
    iris.guard.set_surveillance_override(True)
    iris.connect_popups()
    return iris


@pytest.fixture(params=["25 min", "5 min", "60 min", "--fast 20", "--fast 10"])
def iris(
    request: pytest.FixtureRequest,
    qt_app: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> IrisSimulation:
    """Iris à chaque durée de session possible : réglages par défaut, extrêmes, et `--fast`."""
    del qt_app
    speed, _, value = str(request.param).partition(" ")
    if speed == "--fast":
        enable_fast_mode(monkeypatch, int(value))
        return _simulation(tmp_path)
    simulation = _simulation(tmp_path)
    simulation.guard.set_pomodoro_durations(
        work_min=int(speed), short_break_min=5, long_break_min=5
    )
    return simulation


@pytest.fixture
def normal_iris(qt_app: QApplication, tmp_path: Path) -> IrisSimulation:
    """Iris avec ses réglages d'origine."""
    del qt_app
    return _simulation(tmp_path)


# ─── Chaque distraction est signalée, dans chaque mode ──────────────────────


@pytest.mark.parametrize("window", DISTRACTIONS.values(), ids=DISTRACTIONS.keys())
def test_pomodoro_alerts_in_every_work_session(iris: IrisSimulation, window: ActiveWindow) -> None:
    iris.guard.set_pomodoro_cycles(sessions_per_cycle=2, cycles=1)
    iris.window = window
    iris.guard.set_mode(FocusMode.POMODORO)

    iris.run_until(
        lambda: iris.guard.pomodoro_phase is PomodoroPhase.LONG_BREAK, within_s=3 * _HOUR
    )

    first_break = next(shown.at for shown in iris.shown if shown.title == "Pause courte")
    assert [alert for alert in iris.alerts if alert.at < first_break], "1re session sans alerte"
    assert [alert for alert in iris.alerts if alert.at > first_break], "2e session sans alerte"
    assert all(alert.phase is PomodoroPhase.WORK for alert in iris.alerts)


@pytest.mark.parametrize("start_h", [3, 8, 19, 20, 23])
def test_pomodoro_alerts_at_any_hour_without_forcing_anything(
    qt_app: QApplication, tmp_path: Path, start_h: int
) -> None:
    """Réglages d'origine, horaires compris : à cheval sur 9 h, 20 h et minuit, et la nuit."""
    del qt_app
    iris = IrisSimulation(tmp_path, start=MORNING.replace(hour=start_h, minute=50))
    iris.connect_popups()
    iris.window = YOUTUBE_HOME
    iris.guard.set_mode(FocusMode.POMODORO)

    iris.run_until(
        lambda: iris.guard.pomodoro_phase is PomodoroPhase.LONG_BREAK, within_s=_HOUR * 3
    )

    breaks = [shown.at for shown in iris.shown if shown.title in ("Pause courte", "Pause longue")]
    assert len(breaks) == constants.POMODORO_SESSIONS_PER_CYCLE
    for previous, current in zip([iris.now.min, *breaks], breaks, strict=False):
        assert any(previous < alert.at < current for alert in iris.alerts), "session sans alerte"


@pytest.mark.parametrize("start_h", [3, 8, 19, 20, 23])
def test_deep_work_puts_distractions_away_at_any_hour_without_forcing_anything(
    qt_app: QApplication, tmp_path: Path, start_h: int
) -> None:
    """Réglages d'origine, horaires compris : avant et après 9 h, 20 h et minuit, et la nuit."""
    del qt_app
    iris = IrisSimulation(tmp_path, start=MORNING.replace(hour=start_h, minute=50))
    iris.connect_popups()
    iris.guard.set_mode(FocusMode.DEEP_WORK)
    iris.window = YOUTUBE_HOME
    iris.run(PUT_AWAY_S)
    assert iris.minimized == 1

    iris.run(20 * 60)
    assert iris.now.hour != start_h, "l'heure ronde n'est pas franchie : le test ne vérifie rien"
    iris.window = YOUTUBE_HOME
    iris.run(PUT_AWAY_S)

    assert iris.minimized == 2
    assert iris.alerts == []


@pytest.mark.parametrize("mode", [FocusMode.POMODORO, FocusMode.DEEP_WORK])
def test_the_evening_stays_quiet_once_back_in_free_mode(
    qt_app: QApplication, tmp_path: Path, mode: FocusMode
) -> None:
    """Quitter le Pomodoro ou Deep Work le soir rend la main aux horaires de surveillance."""
    del qt_app
    iris = IrisSimulation(tmp_path, start=MORNING.replace(hour=22))
    iris.connect_popups()
    iris.window = YOUTUBE_HOME
    iris.guard.set_mode(mode)
    iris.run(iris.guard.alert_threshold_s + 6)
    assert len(iris.alerts) + iris.minimized == 1

    iris.guard.set_mode(FocusMode.MONITORING)
    iris.window = YOUTUBE_HOME
    iris.run(1.25 * _HOUR)

    assert len(iris.alerts) + iris.minimized == 1


@pytest.mark.parametrize("window", DISTRACTIONS.values(), ids=DISTRACTIONS.keys())
def test_the_evening_is_counted_without_a_single_popup(
    qt_app: QApplication, tmp_path: Path, window: ActiveWindow
) -> None:
    """Mode Libre, de 21 h à 23 h 30 : tout le temps est au bilan, verdict de l'IA compris."""
    del qt_app
    iris = IrisSimulation(tmp_path, start=MORNING.replace(hour=21, minute=0))
    iris.connect_popups()
    iris.window = window
    iris.run(2.5 * _HOUR)

    assert iris.shown == []
    distracted_s = iris.guard.daily_summary(iris.now.date()).distracting_seconds
    assert distracted_s == pytest.approx(2.5 * _HOUR, abs=4)


def test_a_distraction_started_before_work_hours_gets_its_full_hour(
    qt_app: QApplication, tmp_path: Path
) -> None:
    """Sur YouTube depuis 7 h : la première alerte vient à 10 h, pas à 9 h pile."""
    del qt_app
    iris = IrisSimulation(tmp_path, start=MORNING.replace(hour=7, minute=0))
    iris.connect_popups()
    iris.window = YOUTUBE_HOME

    iris.run_until(lambda: bool(iris.alerts), within_s=4 * _HOUR)

    assert (iris.alerts[0].at.hour, iris.alerts[0].at.minute) == (10, 0)


@pytest.mark.parametrize("window", DISTRACTIONS.values(), ids=DISTRACTIONS.keys())
def test_free_mode_alerts_once_the_threshold_is_reached(
    iris: IrisSimulation, window: ActiveWindow
) -> None:
    iris.window = window
    iris.run(constants.DISTRACTION_THRESHOLD_FREE_S - 4)
    assert iris.alerts == []

    iris.run(12)

    assert len(iris.alerts) == 1


@pytest.mark.parametrize("window", DISTRACTIONS.values(), ids=DISTRACTIONS.keys())
def test_deep_work_puts_the_distraction_away_without_a_popup(
    iris: IrisSimulation, window: ActiveWindow
) -> None:
    iris.guard.set_mode(FocusMode.DEEP_WORK)
    iris.window = window

    # Un site inconnu attend d'abord le verdict de l'IA, une seule fois par titre.
    iris.run(PUT_AWAY_S + _FIRST_VERDICT_S)

    assert iris.minimized == 1
    assert iris.alerts == []


@pytest.mark.parametrize("window", DISTRACTIONS.values(), ids=DISTRACTIONS.keys())
def test_deep_work_puts_the_distraction_away_every_time_it_is_reopened(
    iris: IrisSimulation, window: ActiveWindow
) -> None:
    """Rouvrir aussitôt laissait la distraction 5 min, puis pour toujours après 3 rangements."""
    iris.guard.set_mode(FocusMode.DEEP_WORK)
    for opening in range(1, 21):
        iris.window = window
        iris.run(PUT_AWAY_S + (_FIRST_VERDICT_S if opening == 1 else 0))
        assert iris.minimized == opening, f"ouverture {opening} pas rangée"
        iris.run(4)

    assert iris.alerts == []
    assert iris.guard.daily_summary(iris.now.date()).alert_count == 20


def test_deep_work_leaves_time_to_switch_to_a_work_tab(normal_iris: IrisSimulation) -> None:
    """Rouvrir un navigateur resté sur YouTube pour rejoindre un onglet de travail."""
    iris = normal_iris
    iris.guard.set_mode(FocusMode.DEEP_WORK)
    for _ in range(20):
        iris.window = YOUTUBE_HOME
        iris.run(14)
        iris.window = WORK["page inconnue"]
        iris.run(10)

    assert iris.minimized == 0


def test_reopening_at_once_still_leaves_time_to_switch_tab(normal_iris: IrisSimulation) -> None:
    """Rouverte entre deux relevés, la fenêtre semblait n'avoir jamais été rangée."""
    iris = normal_iris
    iris.guard.set_mode(FocusMode.DEEP_WORK)
    iris.window = YOUTUBE_HOME
    iris.run_until(lambda: iris.minimized == 1, within_s=PUT_AWAY_S)

    iris.window = YOUTUBE_HOME
    iris.run(14)
    assert iris.minimized == 1

    iris.run_until(lambda: iris.minimized == 2, within_s=PUT_AWAY_S)


def test_each_distraction_behind_another_is_put_away_and_counted(
    normal_iris: IrisSimulation,
) -> None:
    iris = normal_iris
    iris.guard.set_mode(FocusMode.DEEP_WORK)
    for number, window in enumerate((YOUTUBE_HOME, DISTRACTIONS["Steam"]), start=1):
        iris.window = window
        iris.run_until(lambda expected=number: iris.minimized == expected, within_s=PUT_AWAY_S)

    assert iris.guard.daily_summary(iris.now.date()).alert_count == 2


def test_pomodoro_still_alerts_right_after_a_busy_deep_work(normal_iris: IrisSimulation) -> None:
    """Les rangements de Deep Work n'usent pas les alertes des autres modes."""
    iris = normal_iris
    iris.guard.set_mode(FocusMode.DEEP_WORK)
    for _ in range(5):
        iris.window = YOUTUBE_HOME
        iris.run(PUT_AWAY_S)
    assert iris.minimized == 5

    iris.guard.set_mode(FocusMode.POMODORO)
    iris.window = YOUTUBE_HOME
    iris.run(iris.guard.alert_threshold_s + 6)

    assert len(iris.alerts) == 1


@pytest.mark.parametrize("mode", list(FocusMode))
@pytest.mark.parametrize("window", WORK.values(), ids=WORK.keys())
def test_real_work_is_never_interrupted_by_an_alert(
    iris: IrisSimulation, window: ActiveWindow, mode: FocusMode
) -> None:
    iris.window = window
    iris.guard.set_mode(mode)

    # Le seuil le plus long du mode courant, dépassé d'un quart.
    iris.run(1.25 * constants.DISTRACTION_THRESHOLD_FREE_S + 20)

    assert iris.alerts == []
    assert iris.minimized == 0


def test_an_old_wrong_ai_verdict_no_longer_hides_youtube(
    qt_app: QApplication, tmp_path: Path
) -> None:
    """Cas exact de Gaston : verdict "légitime" enregistré pour l'accueil de YouTube."""
    del qt_app
    iris = IrisSimulation(tmp_path, verdicts={"YouTube - Google Chrome": False})
    iris.connect_popups()
    iris.window = YOUTUBE_HOME
    iris.guard.set_mode(FocusMode.POMODORO)

    iris.run(constants.DISTRACTION_THRESHOLD_POMODORO_S + 4)

    assert [alert.title for alert in iris.alerts] == ["Sur YouTube"]


def test_time_spent_on_the_break_never_counts_against_the_next_session(
    normal_iris: IrisSimulation,
) -> None:
    iris = normal_iris
    iris.guard.set_mode(FocusMode.POMODORO)
    iris.run_until(lambda: iris.guard.pomodoro_phase in _REST, within_s=_HOUR)
    iris.window = YOUTUBE_HOME
    iris.run_until(lambda: iris.guard.pomodoro_phase not in _REST, within_s=_HOUR)

    iris.run(constants.DISTRACTION_THRESHOLD_POMODORO_S - 10)
    assert iris.alerts == []
    iris.run(20)
    assert len(iris.alerts) == 1


# ─── Déroulé complet d'un Pomodoro ──────────────────────────────────────────


def test_default_pomodoro_announces_each_phase_with_its_exact_duration(
    normal_iris: IrisSimulation,
) -> None:
    iris = normal_iris
    iris.guard.set_mode(FocusMode.POMODORO)

    iris.run(3 * _HOUR)

    short, long = "5 min pour souffler avant de reprendre.", "15 min de vraie coupure, bien mérité."
    assert [(shown.title, shown.phrase) for shown in iris.shown] == [
        ("Pause courte", short),
        ("Au travail", "Session 2 sur 4 : 25 min de concentration."),
        ("Pause courte", short),
        ("Au travail", "Session 3 sur 4 : 25 min de concentration."),
        ("Pause courte", short),
        ("Au travail", "Session 4 sur 4 : 25 min de concentration."),
        ("Pause longue", long),
        ("Cycle terminé", "Bravo ! On repart pour un nouveau cycle ?"),
    ]


def test_fast_mode_announces_the_full_duration_too(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La capture de Gaston affichait "9 s" pour une pause de 10 s."""
    del qt_app
    enable_fast_mode(monkeypatch, 20)
    iris = _simulation(tmp_path)
    iris.guard.set_mode(FocusMode.POMODORO)

    iris.run(40)

    assert [shown.phrase for shown in iris.shown[:2]] == [
        "10 s pour souffler avant de reprendre.",
        "Session 2 sur 4 : 20 s de concentration.",
    ]


def _run_to_the_question(iris: IrisSimulation) -> None:
    iris.guard.set_mode(FocusMode.POMODORO)
    iris.run_until(lambda: iris.guard.pomodoro_phase is PomodoroPhase.FINISHED, within_s=30 * _HOUR)
    assert isinstance(iris.popups.current, CyclesFinishedNotification)


def test_the_question_waits_as_long_as_needed_and_nothing_restarts_alone(
    iris: IrisSimulation,
) -> None:
    _run_to_the_question(iris)
    question = iris.popups.current
    iris.window = YOUTUBE_HOME
    shown_before = len(iris.shown)

    iris.run(2 * _HOUR)

    assert iris.popups.current is question
    assert iris.guard.pomodoro_phase is PomodoroPhase.FINISHED
    assert len(iris.shown) == shown_before  # ni alerte, ni rappel pendant l'attente


def test_answering_new_cycle_starts_again_and_alerts_still_work(iris: IrisSimulation) -> None:
    _run_to_the_question(iris)

    press(iris.popups.current, "Nouveau cycle")

    assert iris.guard.mode is FocusMode.POMODORO
    assert (iris.guard.pomodoro_phase, iris.guard.pomodoro_session) == (PomodoroPhase.WORK, 1)
    iris.step()
    assert iris.open_popups == []
    iris.window = YOUTUBE_HOME
    iris.run_until(lambda: bool(iris.alerts), within_s=iris.guard.alert_threshold_s + 6)
    # Et la question revient à la fin de ce 2e cycle.
    iris.window = CODE
    iris.run_until(
        lambda: isinstance(iris.popups.current, CyclesFinishedNotification), within_s=30 * _HOUR
    )


def test_answering_stop_goes_back_to_free_mode(iris: IrisSimulation) -> None:
    _run_to_the_question(iris)

    press(iris.popups.current, "Arrêter")
    iris.step()

    assert iris.guard.mode is FocusMode.MONITORING
    assert iris.guard.pomodoro_phase is PomodoroPhase.IDLE
    assert iris.open_popups == []


@pytest.mark.parametrize(("sessions", "cycles"), [(4, 1), (4, 2), (2, 3), (1, 1), (12, 1)])
def test_the_question_comes_only_after_all_configured_cycles(
    normal_iris: IrisSimulation, sessions: int, cycles: int
) -> None:
    iris = normal_iris
    iris.guard.set_pomodoro_cycles(sessions_per_cycle=sessions, cycles=cycles)

    _run_to_the_question(iris)

    titles = [shown.title for shown in iris.shown]
    assert titles.count("Pause longue") == cycles
    assert titles.count("Pause courte") == cycles * (sessions - 1)
    assert titles[-1] == ("Cycle terminé" if cycles == 1 else f"{cycles} cycles terminés")
    question = iris.popups.current
    assert question is not None
    assert question._iris._value_text == str(sessions * cycles)


@pytest.mark.parametrize("mode", [FocusMode.MONITORING, FocusMode.DEEP_WORK])
def test_leaving_pomodoro_removes_its_popup(normal_iris: IrisSimulation, mode: FocusMode) -> None:
    iris = normal_iris
    _run_to_the_question(iris)

    iris.guard.set_mode(mode)

    assert iris.open_popups == []


def test_pausing_focus_guard_removes_the_question_and_resuming_starts_fresh(
    normal_iris: IrisSimulation,
) -> None:
    iris = normal_iris
    _run_to_the_question(iris)

    iris.guard.stop()
    assert iris.open_popups == []

    iris.guard.start()
    assert (iris.guard.pomodoro_phase, iris.guard.pomodoro_session) == (PomodoroPhase.WORK, 1)
    iris.guard.stop()


# ─── Une seule popup à la fois ──────────────────────────────────────────────


def test_a_starting_break_replaces_a_leftover_alert(normal_iris: IrisSimulation) -> None:
    """ "Retourne au travail" ne doit pas rester affiché pendant la pause."""
    iris = normal_iris
    iris.guard.set_popup_auto_close_s(3600)
    iris.window = YOUTUBE_HOME
    iris.guard.set_mode(FocusMode.POMODORO)

    iris.run_until(lambda: iris.guard.pomodoro_phase in _REST, within_s=_HOUR)

    assert iris.alerts
    assert [popup._title_label.text() for popup in iris.open_popups] == ["Pause courte"]


@pytest.mark.parametrize("start_h", [9, 21])
def test_break_reminder_in_deep_work_uses_the_common_capsule(
    qt_app: QApplication, tmp_path: Path, start_h: int
) -> None:
    """Le jour comme le soir : Deep Work est surveillé à toute heure."""
    del qt_app
    iris = IrisSimulation(tmp_path, start=MORNING.replace(hour=start_h))
    iris.connect_popups()
    iris.guard.set_mode(FocusMode.DEEP_WORK)

    iris.run(constants.BREAK_REMINDER_INTERVAL_S + 4)

    assert isinstance(iris.popups.current, InfoNotification)
    assert iris.shown[-1].title == "Fais une pause"
    assert "1 h 00" in iris.shown[-1].phrase


def test_break_reminder_never_covers_an_alert(normal_iris: IrisSimulation) -> None:
    iris = normal_iris
    iris.guard.set_popup_auto_close_s(3600)
    iris.window = YOUTUBE_HOME
    iris.run(constants.DISTRACTION_THRESHOLD_FREE_S + 4)
    alert = iris.popups.current
    assert isinstance(alert, DistractionNotification)

    iris.guard.break_reminder_triggered.emit(3600)

    assert iris.popups.current is alert


def test_end_of_day_summary_waits_for_the_answer_to_the_question(
    qt_app: QApplication, tmp_path: Path
) -> None:
    del qt_app
    iris = IrisSimulation(tmp_path, start=datetime(2026, 12, 21, 17, 30))
    iris.connect_popups()
    _run_to_the_question(iris)
    iris.run_until(lambda: iris.now.hour >= 20, within_s=5 * _HOUR)
    iris.run(10)
    assert isinstance(iris.popups.current, CyclesFinishedNotification)

    press(iris.popups.current, "Arrêter")
    iris.step()

    assert [popup._title_label.text() for popup in iris.open_popups] == ["Journée terminée"]


def test_summary_and_phase_change_at_the_same_instant_are_both_seen(
    qt_app: QApplication, tmp_path: Path
) -> None:
    del qt_app
    start = datetime(2026, 12, 21, 20, 0) - timedelta(minutes=constants.POMODORO_WORK_MIN)
    iris = IrisSimulation(tmp_path, start=start)
    iris.connect_popups()
    iris.guard.set_mode(FocusMode.POMODORO)

    iris.run(constants.POMODORO_WORK_MIN * 60 + 60)

    assert [shown.title for shown in iris.shown] == ["Pause courte", "Journée terminée"]
    assert iris.shown[1].at > iris.shown[0].at


@pytest.mark.parametrize("seed", range(12))
def test_a_messy_day_never_breaks_the_rules(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, seed: int
) -> None:
    """Journée tirée au hasard (sites, modes, réponses, pauses) : règles vraies à chaque instant."""
    del qt_app
    if seed % 2:
        enable_fast_mode(monkeypatch, 20)
    rng = random.Random(seed)  # noqa: S311 — tirage de test, pas de la cryptographie
    iris = IrisSimulation(tmp_path, start=MORNING)
    iris.guard.set_pomodoro_durations(work_min=5, short_break_min=1, long_break_min=2)
    iris.guard.set_pomodoro_cycles(sessions_per_cycle=2, cycles=1 + seed % 3)
    iris.connect_popups()
    monkeypatch.setattr(popups, "close_active_distraction", lambda: True)
    monkeypatch.setattr(popups, "minimize_active_window", lambda: True)
    monkeypatch.setattr(popups, "get_active_window", lambda: iris.window)
    windows = [*DISTRACTIONS.values(), *WORK.values(), None]
    modes = [FocusMode.POMODORO, FocusMode.POMODORO, FocusMode.MONITORING, FocusMode.DEEP_WORK]

    for _ in range(4000):
        roll = rng.random()
        if roll < 0.02:
            iris.window = rng.choice(windows)
        elif roll < 0.023:
            iris.guard.set_mode(rng.choice(modes))
        elif roll < 0.024:
            iris.guard.stop()
            iris.guard.start()
        elif roll < 0.05 and iris.open_popups:
            capsule = iris.open_popups[0]
            labels = {
                CyclesFinishedNotification: ["Nouveau cycle", "Arrêter"],
                DistractionNotification: [
                    "Reprendre le travail",
                    "Fermer la distraction",
                    _WORK_BUTTON,
                ],
                PutAwayNotification: [_WORK_BUTTON, "OK"],
                InfoNotification: ["OK"],
            }
            press(capsule, rng.choice(labels[type(capsule)]))
            # Sinon tout finit par être du travail, et plus rien n'est vérifié.
            for key in iris.guard.work_list[:-2]:
                iris.guard.unmark_as_work(key)
        alerts_before = len(iris.alerts)
        marked_as_work = iris.window is not None and work_key(iris.window) in iris.guard.work_list
        minimized_before = iris.minimized
        iris.step()

        if marked_as_work:
            assert len(iris.alerts) == alerts_before
            assert iris.minimized == minimized_before
        phase, open_popups = iris.guard.pomodoro_phase, iris.open_popups
        assert len(open_popups) <= 1
        if phase in _REST or iris.guard.mode is FocusMode.DEEP_WORK:
            assert len(iris.alerts) == alerts_before
        question_open = any(isinstance(p, CyclesFinishedNotification) for p in open_popups)
        assert question_open == (phase is PomodoroPhase.FINISHED)
        assert (iris.guard.mode is FocusMode.POMODORO) == (phase is not PomodoroPhase.IDLE)
    iris.guard.stop()
    assert iris.shown, "la journée simulée n'a rien déclenché : le test ne vérifie rien"


# ─── Boutons de l'alerte ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("window", "expected_calls"),
    [
        (YOUTUBE_HOME, 1),
        (DISTRACTIONS["vidéo YouTube"], 1),
        (DISTRACTIONS["Instagram"], 1),
        (CODE, 0),
        (None, 0),
    ],
)
@pytest.mark.parametrize(
    ("button", "action"),
    [
        ("Reprendre le travail", "minimize_active_window"),
        ("Fermer la distraction", "close_active_distraction"),
    ],
)
def test_alert_buttons_only_act_while_a_distraction_is_still_in_front(
    normal_iris: IrisSimulation,
    monkeypatch: pytest.MonkeyPatch,
    window: ActiveWindow | None,
    expected_calls: int,
    button: str,
    action: str,
) -> None:
    """ "Reprendre le travail" ne doit jamais minimiser l'éditeur où l'on est revenu."""
    calls: list[str] = []

    def _record(name: str) -> Callable[[], bool]:
        return lambda: calls.append(name) is None

    for name in ("minimize_active_window", "close_active_distraction"):
        monkeypatch.setattr(popups, name, _record(name))
    monkeypatch.setattr(popups, "get_active_window", lambda: window)
    iris = normal_iris
    iris.window = YOUTUBE_HOME
    iris.guard.set_mode(FocusMode.POMODORO)
    iris.run_until(lambda: bool(iris.alerts), within_s=_HOUR)

    press(iris.popups.current, button)

    assert calls == [action] * expected_calls


def test_ignoring_youtube_silences_it_for_the_chosen_time_only(normal_iris: IrisSimulation) -> None:
    iris = normal_iris
    iris.guard.set_pomodoro_durations(work_min=60, short_break_min=5, long_break_min=5)
    iris.window = YOUTUBE_HOME
    iris.guard.set_mode(FocusMode.POMODORO)
    iris.run_until(lambda: bool(iris.alerts), within_s=_HOUR)

    press(iris.popups.current, f"Ignorer {constants.ALERT_SNOOZE_MINUTES} min")
    iris.run(constants.ALERT_SNOOZE_MINUTES * 60 - 10)
    assert len(iris.alerts) == 1

    iris.run(constants.ALERT_COOLDOWN_S)
    assert len(iris.alerts) == 2


# ─── « C'est du travail » : corriger Iris une fois pour toutes ───────────────


def _alert_on(iris: IrisSimulation, window: ActiveWindow) -> None:
    """Fait apparaître l'alerte de Pomodoro sur `window`."""
    iris.window = window
    iris.guard.set_mode(FocusMode.POMODORO)
    alerts_before = len(iris.alerts)
    iris.run_until(lambda: len(iris.alerts) > alerts_before, within_s=_HOUR)


@pytest.mark.parametrize("window", DISTRACTIONS.values(), ids=DISTRACTIONS.keys())
def test_a_page_marked_as_work_is_never_reported_again(
    iris: IrisSimulation, window: ActiveWindow
) -> None:
    _alert_on(iris, window)

    press(iris.popups.current, _WORK_BUTTON)
    iris.guard.clear_verdict_cache()
    productive_before = iris.guard.daily_summary(iris.now.date()).productive_seconds
    for mode in FocusMode:
        iris.guard.set_mode(mode)
        iris.window = window
        iris.run(2 * iris.guard.alert_threshold_s + 60)

    assert len(iris.alerts) == 1
    assert iris.minimized == 0
    assert iris.guard.daily_summary(iris.now.date()).productive_seconds > productive_before


def test_work_choices_survive_a_restart(
    normal_iris: IrisSimulation, qt_app: QApplication, tmp_path: Path
) -> None:
    del qt_app
    _alert_on(normal_iris, YOUTUBE_HOME)
    press(normal_iris.popups.current, _WORK_BUTTON)
    normal_iris.guard.stop()

    restarted = _simulation(tmp_path)
    restarted.guard.set_mode(FocusMode.DEEP_WORK)
    restarted.window = YOUTUBE_HOME
    restarted.run(10 * PUT_AWAY_S)

    assert restarted.minimized == 0
    assert restarted.guard.work_list == ("YouTube - Google Chrome",)


def test_marking_one_page_leaves_the_rest_of_the_site_distracting(
    normal_iris: IrisSimulation,
) -> None:
    iris = normal_iris
    _alert_on(iris, DISTRACTIONS["vidéo YouTube"])
    press(iris.popups.current, _WORK_BUTTON)

    _alert_on(iris, YOUTUBE_HOME)

    assert len(iris.alerts) == 2


def test_a_notification_badge_does_not_undo_the_choice(normal_iris: IrisSimulation) -> None:
    """ "(3) YouTube" est la même page que "YouTube"."""
    iris = normal_iris
    _alert_on(iris, YOUTUBE_HOME)
    press(iris.popups.current, _WORK_BUTTON)

    iris.guard.set_mode(FocusMode.DEEP_WORK)
    iris.window = DISTRACTIONS["accueil YouTube, badge"]
    iris.run(10 * PUT_AWAY_S)

    assert iris.minimized == 0


def test_removing_a_page_from_the_list_makes_it_distracting_again(
    normal_iris: IrisSimulation, tmp_path: Path
) -> None:
    iris = normal_iris
    _alert_on(iris, YOUTUBE_HOME)
    press(iris.popups.current, _WORK_BUTTON)

    iris.guard.unmark_as_work("YouTube - Google Chrome")
    _alert_on(iris, YOUTUBE_HOME)

    assert len(iris.alerts) == 2
    assert iris.guard.work_list == ()
    assert _simulation(tmp_path).guard.work_list == ()  # retrait gardé au redémarrage


def _put_away(iris: IrisSimulation, window: ActiveWindow) -> None:
    """Ouvre `window` en Deep Work et attend qu'elle soit rangée."""
    iris.window = window
    before = iris.minimized
    iris.run_until(lambda: iris.minimized == before + 1, within_s=PUT_AWAY_S + _FIRST_VERDICT_S)


def _put_away_popups(iris: IrisSimulation) -> int:
    return sum(shown.kind == PutAwayNotification.__name__ for shown in iris.shown)


@pytest.mark.parametrize("window", DISTRACTIONS.values(), ids=DISTRACTIONS.keys())
def test_deep_work_asks_when_the_same_page_comes_back(
    iris: IrisSimulation, window: ActiveWindow
) -> None:
    """Sans popup, rien ne permettait de corriger Iris en Deep Work."""
    iris.guard.set_mode(FocusMode.DEEP_WORK)
    _put_away(iris, window)
    assert _put_away_popups(iris) == 0

    _put_away(iris, window)
    assert _put_away_popups(iris) == 1

    press(iris.popups.current, _WORK_BUTTON)
    iris.window = window
    iris.run(20 * PUT_AWAY_S)
    assert iris.minimized == 2


def test_deep_work_stays_silent_when_distractions_differ(normal_iris: IrisSimulation) -> None:
    iris = normal_iris
    iris.guard.set_mode(FocusMode.DEEP_WORK)
    for _ in range(3):
        _put_away(iris, YOUTUBE_HOME)
        _put_away(iris, DISTRACTIONS["Steam"])

    assert _put_away_popups(iris) == 0


def test_a_new_deep_work_session_starts_silent_again(normal_iris: IrisSimulation) -> None:
    iris = normal_iris
    iris.guard.set_mode(FocusMode.DEEP_WORK)
    _put_away(iris, YOUTUBE_HOME)
    iris.guard.set_mode(FocusMode.MONITORING)
    iris.guard.set_mode(FocusMode.DEEP_WORK)

    _put_away(iris, YOUTUBE_HOME)

    assert _put_away_popups(iris) == 0


def test_the_deep_work_question_never_covers_another_popup(normal_iris: IrisSimulation) -> None:
    iris = normal_iris
    iris.guard.set_popup_auto_close_s(60)
    iris.guard.set_mode(FocusMode.DEEP_WORK)
    for _ in range(2):
        _put_away(iris, YOUTUBE_HOME)
    first = iris.popups.current

    _put_away(iris, YOUTUBE_HOME)

    assert first is not None
    assert iris.popups.current is first
    assert _put_away_popups(iris) == 1


# ─── Demandes à l'IA : la limite du jour est commune à tous les modules ──────

# Ce que le relais accorde à une personne, tous modules réunis (`relay/worker.mjs`).
_RELAY_DAILY_REQUESTS = 50


def _pages(count: int) -> list[ActiveWindow]:
    return [
        ActiveWindow("chrome.exe", f"Chapitre {number} du cours - Google Chrome")
        for number in range(count)
    ]


def _read(iris: IrisSimulation, pages: list[ActiveWindow], *, seconds_each: int = 60) -> None:
    for page in pages:
        iris.window = page
        iris.run(seconds_each)


def _classifier(answer: Callable[[httpx.Request], httpx.Response]) -> GroqActivityClassifier:
    """Le vrai classifieur et le vrai client Groq, sans réseau."""
    transport = httpx.MockTransport(answer)
    return GroqActivityClassifier(
        groq.Groq(api_key="essai", max_retries=0, http_client=httpx.Client(transport=transport))
    )


def test_a_day_of_reading_leaves_the_ai_to_the_other_modules(normal_iris: IrisSimulation) -> None:
    """60 pages lues valaient 60 demandes, plus que ce qu'une personne a par jour."""
    iris = normal_iris

    _read(iris, _pages(60))

    # Moins de la moitié : le jour du relais et celui du PC ne changent pas à la même heure.
    assert 0 < len(iris.ai.asked) < _RELAY_DAILY_REQUESTS / 2
    # Sans réponse, une page reste inconnue : ni alerte, ni temps de distraction.
    summary = iris.guard.daily_summary(iris.now.date())
    assert summary.distracting_seconds == 0
    assert summary.productive_seconds == pytest.approx(60 * len(iris.ai.asked), abs=4)
    assert iris.alerts == []


def test_the_ai_is_asked_again_the_next_day_without_yesterdays_time(
    normal_iris: IrisSimulation,
) -> None:
    iris = normal_iris
    *read_today, last_page = _pages(40)
    _read(iris, read_today)
    _read(iris, [last_page], seconds_each=2 * _HOUR)
    asked_today = len(iris.ai.asked)
    assert not any(last_page.title in context for context in iris.ai.asked)

    iris.now += timedelta(days=1)
    _read(iris, [last_page])

    assert len(iris.ai.asked) == asked_today + 1
    assert iris.guard.daily_summary(iris.now.date()).productive_seconds <= 60


def test_restarting_iris_does_not_give_more_requests(
    normal_iris: IrisSimulation, tmp_path: Path
) -> None:
    first_pages, other_pages = _pages(60)[:30], _pages(60)[30:]
    _read(normal_iris, first_pages)

    restarted = IrisSimulation(tmp_path, start=normal_iris.now)
    restarted.connect_popups()
    restarted.repository.events_by_day = normal_iris.repository.events_by_day
    _read(restarted, other_pages)

    assert restarted.ai.asked == []


@pytest.mark.parametrize("mode", list(FocusMode))
def test_a_page_only_crossed_is_never_sent_to_the_ai(
    normal_iris: IrisSimulation, mode: FocusMode
) -> None:
    """Même juste après une distraction : Deep Work demandait alors dès le premier relevé."""
    iris = normal_iris
    iris.guard.set_mode(mode)
    iris.window = YOUTUBE_HOME
    iris.run(PUT_AWAY_S)

    _read(iris, _pages(20), seconds_each=8)

    assert iris.ai.asked == []


@pytest.mark.parametrize("retry_after", [{"retry-after": "30000"}, {}, {"retry-after": "demain"}])
def test_once_the_daily_limit_is_reached_nothing_is_asked_until_tomorrow(
    qt_app: QApplication, tmp_path: Path, retry_after: dict[str, str]
) -> None:
    del qt_app
    received: list[httpx.Request] = []

    def refuse(request: httpx.Request) -> httpx.Response:
        received.append(request)
        return httpx.Response(429, headers=retry_after, json={"error": {}})

    iris = IrisSimulation(tmp_path, classifier=_classifier(refuse))
    iris.connect_popups()

    _read(iris, _pages(10), seconds_each=600)
    assert len(received) == 1
    assert iris.alerts == []

    iris.now += timedelta(days=1)
    _read(iris, _pages(1))
    assert len(received) == 2


def test_a_short_pause_asked_by_the_ai_does_not_cost_the_whole_day(
    qt_app: QApplication, tmp_path: Path
) -> None:
    """Un autre module vient d'user la limite de la minute, pas celle du jour."""
    del qt_app
    received: list[httpx.Request] = []

    def refuse_once(request: httpx.Request) -> httpx.Response:
        received.append(request)
        if len(received) == 1:
            return httpx.Response(429, headers={"retry-after": "20"}, json={"error": {}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "NON"}}]})

    iris = IrisSimulation(tmp_path, classifier=_classifier(refuse_once))
    iris.connect_popups()

    _read(iris, _pages(3))

    assert len(received) == 3
    assert iris.guard.daily_summary(iris.now.date()).productive_seconds >= 100


@pytest.mark.parametrize("reason", ["offline", "limit", "refused"])
def test_a_request_the_ai_never_served_is_not_counted(
    qt_app: QApplication, tmp_path: Path, reason: str
) -> None:
    """Une matinée sans réseau, ou sans accord, n'use pas les demandes de l'après-midi."""
    del qt_app
    received: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        if in_trouble and reason == "offline":
            raise httpx.ConnectError("sans réseau", request=request)
        if in_trouble:
            return httpx.Response(429, headers={"retry-after": "20"}, json={"error": {}})
        received.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "NON"}}]})

    iris = IrisSimulation(tmp_path, classifier=_classifier(answer))
    iris.connect_popups()
    morning, afternoon = _pages(60)[:30], _pages(60)[30:]
    in_trouble = True
    iris.guard.set_ai_consent(granted=reason != "refused")
    _read(iris, morning)
    assert received == []

    in_trouble = False
    iris.guard.set_ai_consent(granted=True)
    _read(iris, afternoon)

    assert len(received) == constants.AI_MAX_DAILY_REQUESTS


# ─── Un verdict par page, même quand deux titres commencent pareil ───────────

_SAME_START = "Compte rendu complet de la conférence annuelle des passionnés, "
_LONG_DISTRACTION = ActiveWindow("chrome.exe", f"{_SAME_START}Série saison 2 - Google Chrome")
_LONG_WORK = ActiveWindow("chrome.exe", f"{_SAME_START}Black-Scholes - Google Chrome")


def test_two_pages_with_the_same_start_each_get_their_own_verdict(
    normal_iris: IrisSimulation,
) -> None:
    assert len(_SAME_START) > constants.ACTIVITY_LABEL_MAX_LENGTH
    iris = normal_iris
    _read(iris, [_LONG_DISTRACTION, _LONG_WORK])

    summary = iris.guard.daily_summary(iris.now.date())
    assert len(iris.ai.asked) == 2
    assert summary.distracting_seconds == pytest.approx(60, abs=4)
    assert summary.productive_seconds == pytest.approx(60, abs=4)


def test_a_page_not_judged_yet_never_inherits_the_alert_of_a_similar_one(
    normal_iris: IrisSimulation,
) -> None:
    iris = normal_iris
    iris.guard.set_mode(FocusMode.DEEP_WORK)
    iris.window = _LONG_DISTRACTION
    iris.run_until(lambda: iris.minimized == 1, within_s=_HOUR)
    iris.window = _LONG_DISTRACTION
    iris.run(4)
    iris.guard.set_ai_consent(granted=False)

    iris.window = _LONG_WORK
    iris.run(5 * PUT_AWAY_S)

    assert iris.minimized == 1


@pytest.mark.parametrize(
    ("window", "saved_as", "asked"),
    [
        (WORK["page inconnue"], "Modèle de Black-Scholes - Google Chrome", 0),
        # Rangé sous un titre coupé : rien ne dit de quelle page il parlait.
        (_LONG_WORK, f"{_SAME_START[:59]}…", 1),
    ],
)
def test_verdicts_already_kept_still_count_when_they_name_one_page(
    qt_app: QApplication, tmp_path: Path, window: ActiveWindow, saved_as: str, asked: int
) -> None:
    del qt_app
    iris = IrisSimulation(tmp_path, verdicts={saved_as: True})
    iris.connect_popups()

    _read(iris, [window])

    assert len(iris.ai.asked) == asked


# ─── Iris elle-même ──────────────────────────────────────────────────────────


def test_every_window_of_iris_counts_as_one_app(normal_iris: IrisSimulation) -> None:
    """Retour de Gaston (2026-12-27) : Iris deux fois dans le bilan, une par langue."""
    iris = normal_iris
    titles = ("Iris — agent personnel", "Iris — personal agent", "Iris — Question 1", "Tutor")
    for title in titles:
        iris.window = ActiveWindow(constants.IRIS_PROCESS_NAME, title)
        iris.run(60)

    apps = iris.guard.daily_summary(iris.now.date()).top_productive_apps

    assert [app.label for app in apps] == ["Iris"]
    # À 2 s près : le premier relevé n'a pas de précédent.
    assert apps[0].seconds == pytest.approx(60 * len(titles), abs=2)
    assert iris.ai.asked == [], "le titre d'une fenêtre d'Iris n'a rien à faire chez l'IA"


# ─── Journal du programme : aucun titre, aucun site ──────────────────────────


@pytest.mark.parametrize("mode", list(FocusMode))
@pytest.mark.parametrize("window", DISTRACTIONS.values(), ids=DISTRACTIONS.keys())
def test_the_log_never_names_what_was_on_screen(
    normal_iris: IrisSimulation,
    caplog: pytest.LogCaptureFixture,
    mode: FocusMode,
    window: ActiveWindow,
) -> None:
    caplog.set_level(logging.DEBUG)
    iris = normal_iris
    iris.guard.set_mode(mode)
    iris.window = window
    if mode is FocusMode.DEEP_WORK:
        iris.run_until(lambda: iris.minimized == 1, within_s=_HOUR)
    else:
        iris.run_until(lambda: bool(iris.alerts), within_s=2 * _HOUR)
        press(iris.popups.current, f"Ignorer {constants.ALERT_SNOOZE_MINUTES} min")
        iris.run(2 * constants.ALERT_COOLDOWN_S)
    iris.window = ActiveWindow("chrome.exe", "Picture-in-picture")
    iris.run(4)

    names = ("YouTube", "Instagram", "Movix", "Crunchyroll", "Steam", "Picture-in-picture")
    for private in (window.title, *names, "cheating", "Série saison"):
        assert private.lower() not in caplog.text.lower()
    assert "istraction" in caplog.text, "rien n'est noté : le test ne vérifie rien"
