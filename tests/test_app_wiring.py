"""L'application entière, démarrée par le vrai `main._start_app`.

Vérifie ce qu'aucun test isolé ne voit : que la fenêtre, le moteur, les popups et
les réglages enregistrés sont bien reliés entre eux.
"""

from __future__ import annotations

import argparse
import gc
import os
import sqlite3
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any, cast
from urllib.parse import unquote

import groq
import pytest
from PySide6.QtCore import QTime, QTimer
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QPushButton,
    QSpinBox,
    QTimeEdit,
    QWidget,
)

import main
from modules.article_reader import groq_reader
from modules.article_reader.article_reader import ArticleReader
from modules.article_reader.groq_reader import GroqReader
from modules.article_reader.notebook import Notebook as ReadingNotebook
from modules.article_reader.reading import ReadingMode
from modules.autonomous_actions.adapters.ai_interpreter import AiInterpreter
from modules.autonomous_actions.autonomous_actions import AutonomousActions
from modules.autonomous_actions.contact_accounts import ContactAccounts
from modules.autonomous_actions.hands_free import HandsFree
from modules.autonomous_actions.voice_request import VoiceRequest
from modules.autonomous_actions.wake_word import WakeWord
from modules.email_coach.email_coach import EmailCoach
from modules.finance_tracker.adapters.ledger_file import LedgerFile
from modules.finance_tracker.adapters.shop_guide import load_shop_guide
from modules.finance_tracker.finance_tracker import FinanceTracker
from modules.focus_guard.mode import FocusMode
from modules.focus_guard.pomodoro import PomodoroPhase
from modules.focus_guard.widgets import CyclesFinishedNotification, DistractionNotification
from modules.planner.planner_db import PlannerDb
from modules.portfolio.adapters.company_feed import CompanyFeed
from modules.portfolio.adapters.shared_feeds import SharedFeeds
from modules.portfolio.company_sheets import CompanySheets
from modules.portfolio.portfolio import Portfolio
from modules.tutor.course_draft import CourseDraft
from modules.tutor.notebook import Notebook
from modules.tutor.tutor import Tutor
from modules.writing_coach.writing_coach import WritingCoach
from shared import app_autostart
from shared.actions import Contact, NewEvent, NewTask, StepStatus
from shared.app_settings import SettingsStore
from shared.ask_ai import AiError
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher import home_window, onboarding_wizard
from shared.launcher.actions_ask_page import ACTIONS_AI_TITLE
from shared.launcher.actions_screen import ActionsScreen
from shared.launcher.actions_settings_page import HANDS_FREE_MICROPHONE
from shared.launcher.article_reader_screen import READING_AI_TITLE
from shared.launcher.finance_screen import FinanceScreen
from shared.launcher.home_window import (
    FOCUS_MODE_MONITORING,
    FOCUS_MODE_POMODORO,
    MARKET_DATA_TITLE,
    SCREEN_ARTICLE_READER_DETAIL,
    SCREEN_CONSENTS,
    SCREEN_FINANCE_DETAIL,
    SCREEN_FOCUS_GUARD_DETAIL,
    SCREEN_MODULES,
    SCREEN_TUTOR_DETAIL,
    SCREEN_WRITING_COACH_DETAIL,
    HomeWindow,
)
from shared.launcher.module_catalog import FINANCE_TRACKER_KEY, TUTOR_KEY, WRITING_COACH_KEY
from shared.launcher.onboarding_wizard import OnboardingWizard
from shared.launcher.widgets import ToggleSwitch
from shared.module_status import ModuleStatus
from shared.page_corner.page_corner import PageCorner
from shared.task_kind import TaskKind
from shared.text_selection.assistant import SelectionAssistant
from shared.text_selection.selection import DragGesture, Selection, SelectionReading
from shared.voice.ear import Ear
from shared.web_file import WebFile
from tests._actions import FakeDesktop, let_ai_finish
from tests._holdings import FakeVault
from tests._ideas import book, edition
from tests._iris_simulation import YOUTUBE_HOME, IrisSimulation, enable_fast_mode, press
from tests._portfolio import shown_button, shown_text
from tests._statements import TODAY
from tests._writing_coach_scene import wait_for
from tests.test_article_reader import FakeGroq, ManualExecutor

_Launch = Callable[..., tuple[IrisSimulation, HomeWindow]]
_TAX = Decimal("812.50")
_Replay = Callable[[HomeWindow], OnboardingWizard]


class _FakeTrayIcon:
    """Aucune icône ajoutée à la vraie barre des tâches pendant les tests."""

    def __init__(self, *args: object, **kwargs: object) -> None: ...

    def show(self) -> None: ...


class _NothingOutside:
    """Ni souris, ni sélection, ni PDF : les autres fenêtres de l'ordinateur sont invisibles."""

    def state(self) -> None: ...

    def prepare(self) -> None: ...

    def read(self, gesture: DragGesture) -> SelectionReading:
        del gesture
        return SelectionReading("")

    def foreground_window_id(self) -> int:
        return 0

    def foreground(self) -> None: ...

    def find_pdf(self, window: object) -> None: ...

    def read_text(self, pdf: object, cancelled: object) -> str:
        raise AssertionError("aucun PDF à lire")


@pytest.fixture
def desktop(monkeypatch: pytest.MonkeyPatch) -> FakeDesktop:
    """Note ce qu'Autonomous Actions ouvrirait."""
    fake = FakeDesktop()
    monkeypatch.setattr(main, "QtDesktop", lambda _start_call: fake)
    return fake


@pytest.fixture
def launch(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, desktop: FakeDesktop
) -> Iterator[_Launch]:
    """Lance l'app comme `python main.py [--fast]`, sans rien toucher du vrai système."""
    del desktop
    started: list[tuple[IrisSimulation, QLocalServer]] = []
    coaches: list[WritingCoach | Tutor] = []
    readers: list[ArticleReader] = []
    # Le même coffre à chaque lancement, comme sur un vrai PC.
    vault = FakeVault()
    portfolios: list[Portfolio] = []
    actions: list[AutonomousActions] = []
    hands_free: list[HandsFree] = []
    build_actions = main.build_actions
    memory = SqliteConsentRepository(tmp_path / "iris_memory.db")
    monkeypatch.setattr(main, "SqliteConsentRepository", lambda: memory)
    monkeypatch.setattr(main, "app_data_dir", lambda: tmp_path)
    finances: list[FinanceTracker] = []
    monkeypatch.setattr(main, "SettingsStore", lambda: SettingsStore(tmp_path / "settings.json"))
    monkeypatch.setattr(main, "PlannerDb", lambda: PlannerDb(tmp_path / "planner.db"))
    monkeypatch.setattr(main, "restore_appearance", lambda settings: None)
    monkeypatch.setattr(main, "ensure_autostart_default_on_first_run", lambda: None)
    monkeypatch.setattr(main, "is_autostart_enabled", lambda: False)
    monkeypatch.setattr(main, "AppTrayIcon", _FakeTrayIcon)
    monkeypatch.setattr(main, "_SINGLE_INSTANCE_CHANNEL", f"iris-test-{os.getpid()}")
    monkeypatch.setattr(HomeWindow, "show", lambda self: None)
    monkeypatch.setattr(HomeWindow, "showMaximized", lambda self: None)

    def _build_writing_coach(settings: SettingsStore, _email_coach: EmailCoach) -> WritingCoach:
        consents = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
        coach = WritingCoach(settings, consents, create_reader=lambda: None)
        coaches.append(coach)
        return coach

    def _build_tutor(settings: SettingsStore, corner: PageCorner, ear: Ear) -> Tutor:
        consents = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
        notebook = Notebook(tmp_path / "tutor.db")
        tutor = Tutor(
            settings,
            consents,
            corner,
            create_reader=lambda: None,
            notebook=notebook,
            draft=CourseDraft(tmp_path, ear),
        )
        coaches.append(tutor)
        return tutor

    def _build_article_reader(settings: SettingsStore, corner: PageCorner) -> ArticleReader:
        consents = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
        outside = _NothingOutside()
        assistant = SelectionAssistant(lambda: None, pointer=outside, reader=outside)
        notebook = ReadingNotebook(tmp_path / "notes.db")
        readers.append(
            ArticleReader(
                settings,
                assistant,
                consents,
                corner,
                windows=outside,
                notebook=notebook,
                listen_to=lambda _reading: None,
            )
        )
        return readers[-1]

    def _build_portfolio(settings: SettingsStore) -> Portfolio:
        def download(address: str, max_bytes: int) -> WebFile | None:
            del max_bytes
            path = tmp_path / "online" / address.rpartition("/")[2]
            return WebFile(address, path.read_bytes()) if path.exists() else None

        portfolios.append(
            Portfolio(
                settings,
                SharedFeeds(tmp_path / "shared", download),
                run=lambda work: work(),
                today=lambda: TODAY,
                companies=CompanySheets(CompanyFeed(tmp_path / "companies", download)),
            )
        )
        return portfolios[-1]

    def _build_actions(*parts: Any) -> tuple[AutonomousActions, HandsFree]:
        built = build_actions(*parts)
        actions.append(built[0])
        hands_free.append(built[1])
        return built

    def _build_finance(settings: SettingsStore, *, load_guide: object) -> FinanceTracker:
        # Le vrai guide prend une seconde à lire : ici, seul compte qu'Iris donne le bon.
        assert load_guide is load_shop_guide
        file = LedgerFile(tmp_path / "finance", vault)
        finances.append(FinanceTracker(settings, file, lambda work: work(), lambda: TODAY))
        return finances[-1]

    def _launch(*, fast: bool = False) -> tuple[IrisSimulation, HomeWindow]:
        if fast:
            enable_fast_mode(monkeypatch, 20)
        iris = IrisSimulation(tmp_path)
        monkeypatch.setattr(main, "build_focus_guard", lambda: iris.guard)
        # Sans correcteur ni accès aux champs : seul le branchement est vérifié ici.
        monkeypatch.setattr(main, "build_writing_coach", _build_writing_coach)
        monkeypatch.setattr(main, "build_article_reader", _build_article_reader)
        monkeypatch.setattr(main, "build_tutor", _build_tutor)
        monkeypatch.setattr(main, "Portfolio", _build_portfolio)
        monkeypatch.setattr(main, "build_actions", _build_actions)
        monkeypatch.setattr(main, "FinanceTracker", _build_finance)
        args = argparse.Namespace(fast=fast, fast_seconds=20)
        window, _tray, server = main._start_app(qt_app, args)
        started.append((iris, server))
        iris.watch_popups()
        return iris, window

    yield _launch
    for iris, server in started:
        qt_app.aboutToQuit.disconnect(iris.guard.stop)
        iris.guard.stop()
        server.close()
    for module in (*coaches, *readers, *portfolios, *actions, *hands_free, *finances):
        qt_app.aboutToQuit.disconnect(module.stop)
        module.stop()


def _toggle(window: QWidget, label: str) -> ToggleSwitch:
    """Interrupteur placé juste après le libellé `label`."""
    for candidate in window.findChildren(QLabel):
        parent = candidate.parentWidget()
        if candidate.text() != label or parent is None:
            continue
        siblings = [
            child for child in parent.children() if isinstance(child, QLabel | ToggleSwitch)
        ]
        following = siblings[siblings.index(candidate) + 1 :]
        if following and isinstance(following[0], ToggleSwitch):
            return following[0]
    raise AssertionError(f"interrupteur {label!r} introuvable")


@pytest.mark.parametrize("fast", [False, True], ids=["normal", "--fast"])
def test_turning_pomodoro_on_then_opening_youtube_shows_an_alert(
    launch: _Launch, fast: bool
) -> None:
    """Le parcours exact signalé par Gaston, du clic à la popup."""
    iris, window = launch(fast=fast)
    gc.collect()  # rien ne doit dépendre d'une référence oubliée
    window._navigate(SCREEN_MODULES)

    _toggle(window, "Pomodoro").toggled.emit(True)
    iris.window = YOUTUBE_HOME
    iris.run_until(lambda: bool(iris.alerts), within_s=iris.guard.alert_threshold_s + 6)

    assert iris.guard.mode is FocusMode.POMODORO
    assert isinstance(iris.popups.current, DistractionNotification)


def _reach_the_question(qt_app: QApplication, iris: IrisSimulation, window: HomeWindow) -> None:
    window._navigate(SCREEN_MODULES)
    _toggle(window, "Pomodoro").toggled.emit(True)
    # Sans vider la file ici, le rafraîchissement dû au changement de mode
    # masquerait celui, attendu, du changement de phase.
    qt_app.processEvents()
    iris.run_until(
        lambda: isinstance(iris.popups.current, CyclesFinishedNotification), within_s=600
    )
    qt_app.processEvents()


def test_answering_stop_switches_the_pomodoro_toggle_off(
    launch: _Launch, qt_app: QApplication
) -> None:
    iris, window = launch(fast=True)
    _reach_the_question(qt_app, iris, window)
    assert window._summary.pomodoro_phase == PomodoroPhase.FINISHED.value
    assert window._focus_mode == FOCUS_MODE_POMODORO

    press(iris.popups.current, "Arrêter")
    qt_app.processEvents()

    assert iris.guard.mode is FocusMode.MONITORING
    assert window._focus_mode == FOCUS_MODE_MONITORING
    assert _toggle(window, "Pomodoro").isChecked() is False


def test_answering_new_cycle_shows_the_first_session_again(
    launch: _Launch, qt_app: QApplication
) -> None:
    iris, window = launch(fast=True)
    _reach_the_question(qt_app, iris, window)

    press(iris.popups.current, "Nouveau cycle")
    qt_app.processEvents()

    summary = window._summary
    assert (summary.pomodoro_phase, summary.pomodoro_session) == (PomodoroPhase.WORK.value, 1)
    assert summary.pomodoro_sessions_per_cycle == 4
    assert _toggle(window, "Pomodoro").isChecked() is True


def _cycle_spins(window: HomeWindow) -> list[QSpinBox]:
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    label = next(
        label for label in window.findChildren(QLabel) if label.text() == "Cycles Pomodoro"
    )
    row = label.parentWidget()
    assert row is not None
    return row.findChildren(QSpinBox)


@pytest.mark.parametrize("fast", [False, True], ids=["normal", "--fast"])
def test_the_number_of_cycles_is_applied_and_kept_after_a_restart(
    launch: _Launch, fast: bool
) -> None:
    iris, window = launch(fast=fast)
    sessions_spin, cycles_spin = _cycle_spins(window)
    sessions_spin.setValue(2)
    cycles_spin.setValue(3)
    cycles_spin.editingFinished.emit()
    assert iris.guard.pomodoro_cycles_setting == (2, 3)

    restarted, new_window = launch()

    assert restarted.guard.pomodoro_cycles_setting == (2, 3)
    assert [spin.value() for spin in _cycle_spins(new_window)] == [2, 3]


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        (FocusMode.MONITORING, "1 h 00"),
        (FocusMode.POMODORO, "5 min"),
        (FocusMode.DEEP_WORK, "15 s"),
    ],
)
def test_the_displayed_alert_threshold_is_the_real_one(
    launch: _Launch, qt_app: QApplication, mode: FocusMode, expected: str
) -> None:
    iris, window = launch()
    iris.guard.set_mode(mode)
    qt_app.processEvents()
    assert window._alert_threshold_label() == expected


def test_short_sessions_lower_the_displayed_threshold_too(
    launch: _Launch, qt_app: QApplication
) -> None:
    iris, window = launch()
    window._on_pomodoro_durations_changed(5, 1, 5)
    iris.guard.set_mode(FocusMode.POMODORO)
    qt_app.processEvents()
    assert window._alert_threshold_label() == "1 min"


def _work_items(window: HomeWindow) -> dict[str, QPushButton]:
    """Lignes de « Toujours du travail » : élément affiché, bouton "Retirer"."""
    items = {}
    for button in window.findChildren(QPushButton):
        row = button.parentWidget()
        if button.text() == "Retirer" and row is not None:
            items[row.findChildren(QLabel)[0].text()] = button
    return items


def test_the_work_button_fills_a_list_the_user_can_edit(
    launch: _Launch, qt_app: QApplication
) -> None:
    """Du clic sur l'alerte à la liste des réglages, puis retrait, même après un redémarrage."""
    iris, window = launch()
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    assert _work_items(window) == {}
    iris.guard.set_mode(FocusMode.POMODORO)
    iris.window = YOUTUBE_HOME
    iris.run_until(lambda: bool(iris.alerts), within_s=iris.guard.alert_threshold_s + 6)
    qt_app.processEvents()

    press(iris.popups.current, "C'est du travail")
    qt_app.processEvents()
    assert list(_work_items(window)) == ["YouTube - Google Chrome"]

    restarted, new_window = launch()
    new_window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    _work_items(new_window)["YouTube - Google Chrome"].click()

    wait_for(qt_app, lambda: _work_items(new_window) == {})
    assert restarted.guard.work_list == ()


def test_the_history_is_erased_after_an_answer_and_a_failure_is_said(
    launch: _Launch, qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le bouton des réglages vide vraiment la base, et ne ment pas quand elle est occupée."""
    answers = [False, True, True]
    monkeypatch.setattr(home_window, "confirm", lambda *a, **k: answers.pop(0))
    iris, window = launch()
    iris.window = YOUTUBE_HOME

    def distracted_s() -> float:
        # Le jour de la simulation, pas celui où le test tourne.
        return iris.guard.weekly_summary(iris.now.date()).distracting_seconds

    iris.run_until(lambda: distracted_s() > 0, within_s=30)
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)

    def erase() -> str:
        next(
            button
            for button in window.findChildren(QPushButton)
            if button.text() == "Effacer l'historique" and button.isVisibleTo(window)
        ).click()
        qt_app.processEvents()
        labels = window.findChildren(QLabel)
        return "\n".join(label.text() for label in labels if label.isVisibleTo(window))

    erase()  # « Annuler »
    assert distracted_s() > 0
    assert "n'a pas pu effacer" not in erase()
    assert distracted_s() == 0

    def busy() -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(iris.guard, "clear_history", busy)
    assert "Iris n'a pas pu effacer l'historique. Réessaie dans un instant." in erase()


@pytest.mark.parametrize("mode", list(FocusMode))
def test_focus_guard_stays_off_in_the_chosen_mode_after_a_restart(
    launch: _Launch, mode: FocusMode
) -> None:
    iris, window = launch()
    window._on_focus_guard_running_toggled(False)
    window._on_focus_mode_changed(mode.value)
    assert iris.guard.is_running is False

    restarted, new_window = launch()

    assert (restarted.guard.is_running, restarted.guard.mode) == (False, mode)
    assert restarted.guard.pomodoro_phase is PomodoroPhase.IDLE
    assert (new_window._focus_guard_running, new_window._focus_mode) == (False, mode.value)

    new_window._on_focus_guard_running_toggled(True)
    back_on, _window = launch()

    assert (back_on.guard.is_running, back_on.guard.mode) == (True, mode)
    in_pomodoro = mode is FocusMode.POMODORO
    assert (back_on.guard.pomodoro_phase is PomodoroPhase.WORK) is in_pomodoro


def test_quit_closes_iris_even_with_two_windows_open(
    launch: _Launch, qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La première se cache au lieu de se fermer : Qt renonçait alors à quitter, sans rien dire."""
    icons: list[dict[str, Callable[[], None]]] = []

    class _TrayIcon(_FakeTrayIcon):
        def __init__(self, *args: object, **kwargs: Callable[[], None]) -> None:
            icons.append(kwargs)

    monkeypatch.setattr(main, "AppTrayIcon", _TrayIcon)
    _iris, window = launch()
    # Deux fenêtres qui se cachent : Qt les ferme dans un ordre imprévisible, et la première
    # suffisait à l'arrêter tant qu'une autre restait ouverte.
    other = HomeWindow(minimize_to_tray_on_close=True)
    window.setVisible(True)
    other.setVisible(True)
    still_running = 1
    too_late = QTimer(singleShot=True, interval=2000)
    too_late.timeout.connect(lambda: qt_app.exit(still_running))
    too_late.start()
    QTimer.singleShot(0, icons[-1]["on_quit"])

    status = qt_app.exec()
    too_late.stop()
    other.hide()

    assert status == 0


def test_quitting_iris_is_not_switching_focus_guard_off(launch: _Launch) -> None:
    iris, _window = launch()
    iris.guard.stop()  # ce que fait `aboutToQuit`

    restarted, _new_window = launch()

    assert restarted.guard.is_running is True


def test_a_mode_left_from_a_popup_does_not_come_back_after_a_restart(
    launch: _Launch, qt_app: QApplication
) -> None:
    iris, window = launch(fast=True)
    _reach_the_question(qt_app, iris, window)
    press(iris.popups.current, "Arrêter")

    restarted, _new_window = launch()

    assert restarted.guard.mode is FocusMode.MONITORING


@pytest.mark.parametrize("damaged", [None, "", "deep work", 3, True, ["pomodoro"], {"a": 1}])
def test_a_damaged_setting_starts_focus_guard_as_on_the_first_day(
    launch: _Launch, tmp_path: Path, damaged: object
) -> None:
    settings = SettingsStore(tmp_path / "settings.json")
    settings.set("focus_guard_enabled", damaged)
    settings.set("focus_mode", damaged)

    iris, _window = launch()

    assert (iris.guard.is_running, iris.guard.mode) == (True, FocusMode.MONITORING)


def _writing_coach(window: HomeWindow) -> WritingCoach:
    assert isinstance(window._writing_coach, WritingCoach)
    return window._writing_coach


def test_writing_coach_starts_with_iris_and_its_state_reaches_the_window(
    launch: _Launch, qt_app: QApplication
) -> None:
    _iris, window = launch()
    window._navigate(SCREEN_WRITING_COACH_DETAIL)
    wait_for(qt_app, lambda: _writing_coach(window).status is ModuleStatus.UNAVAILABLE)
    qt_app.processEvents()
    assert "Indisponible" in [label.text() for label in window.findChildren(QLabel)]


def test_writing_coach_stays_off_after_a_restart(launch: _Launch) -> None:
    _iris, window = launch()
    assert _writing_coach(window).status is not ModuleStatus.PAUSED
    window._navigate(SCREEN_WRITING_COACH_DETAIL)
    _toggle(window, "Module activé").toggled.emit(False)

    _restarted, new_window = launch()

    assert _writing_coach(new_window) is not _writing_coach(window)
    assert _writing_coach(new_window).status is ModuleStatus.PAUSED


def test_windows_modules_are_not_built_where_they_do_not_exist(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(main, "supported_modules", frozenset)
    settings = SettingsStore(tmp_path / "settings.json")
    assert main.build_writing_coach(settings, EmailCoach(settings)) is None
    assert main.build_article_reader(settings, PageCorner()) is None


def test_email_coach_works_through_writing_coach(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Les deux modules ne se connaissent pas : seul `main` les relie."""
    del qt_app
    repository = SqliteConsentRepository(tmp_path / "iris_memory.db")
    monkeypatch.setattr(main, "SqliteConsentRepository", lambda: repository)
    monkeypatch.setattr(main, "supported_modules", lambda: {WRITING_COACH_KEY})
    settings = SettingsStore(tmp_path / "settings.json")
    email_coach = EmailCoach(settings)
    coach = main.build_writing_coach(settings, email_coach)
    assert coach is not None
    assert coach._create_mail_check == email_coach.create_check
    assert email_coach._reader is coach


def test_the_tutor_is_started_and_its_changes_reach_the_window(
    launch: _Launch, qt_app: QApplication
) -> None:
    _iris, window = launch()
    tutor = window._tutor
    assert isinstance(tutor, Tutor)
    # Sans accès aux pages ici : le module le dit, et la fenêtre l'affiche.
    wait_for(qt_app, lambda: tutor.status is ModuleStatus.UNAVAILABLE)
    window._navigate(SCREEN_TUTOR_DETAIL)
    tutor.set_enabled(False)
    _restarted, new_window = launch()
    assert new_window._tutor is not None
    assert new_window._tutor.status is ModuleStatus.PAUSED


def test_reading_and_studying_share_one_pill(launch: _Launch) -> None:
    _iris, window = launch()
    assert isinstance(window._tutor, Tutor)
    assert window._tutor.corner is _article_reader(window).corner


def test_a_panel_can_open_the_settings_of_its_module_in_iris(
    launch: _Launch, monkeypatch: pytest.MonkeyPatch
) -> None:
    _iris, window = launch()
    shown: list[HomeWindow] = []
    monkeypatch.setattr(HomeWindow, "show", lambda self: shown.append(self))
    assert isinstance(window._tutor, Tutor)
    window._tutor.settings_requested.emit()
    assert window._active_screen == SCREEN_TUTOR_DETAIL
    _article_reader(window).settings_requested.emit()
    assert window._active_screen == SCREEN_ARTICLE_READER_DETAIL
    assert shown == [window, window]


def test_the_tutor_is_not_built_where_it_does_not_exist(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(main, "supported_modules", frozenset)
    settings = SettingsStore(tmp_path / "settings.json")
    assert main.build_tutor(settings, PageCorner(), Ear(tmp_path)) is None


def test_the_two_modules_that_listen_share_one_ear(launch: _Launch) -> None:
    """Deux oreilles prendraient deux gigaoctets de mémoire."""
    _iris, window = launch()
    ear = cast(VoiceRequest, _actions(window).voice)._ear
    assert cast(Tutor, window._tutor).room._draft._ear is ear


def test_the_real_tutor_listens_with_the_ear_it_is_given(
    qt_app: QApplication, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`launch` remplace `build_tutor` : ce branchement ne se verrait pas ailleurs."""
    del qt_app
    ear = Ear(tmp_path)
    monkeypatch.setattr(main, "Notebook", lambda: Notebook(tmp_path / "tutor.db"))
    monkeypatch.setattr(main, "supported_modules", lambda: {TUTOR_KEY})
    settings = SettingsStore(tmp_path / "settings.json")
    tutor = main.build_tutor(settings, PageCorner(), ear)
    assert tutor is not None and tutor.room._draft._ear is ear


def _article_reader(window: HomeWindow) -> ArticleReader:
    assert isinstance(window._article_reader, ArticleReader)
    return window._article_reader


def test_article_reader_starts_with_iris_and_stays_off_when_the_user_says_so(
    launch: _Launch,
) -> None:
    _iris, window = launch()
    assert _article_reader(window).status is ModuleStatus.RUNNING
    window._navigate(SCREEN_ARTICLE_READER_DETAIL)
    _toggle(window, "Module activé").toggled.emit(False)
    assert _article_reader(window).status is ModuleStatus.PAUSED

    _restarted, new_window = launch()

    assert _article_reader(new_window) is not _article_reader(window)
    assert _article_reader(new_window).status is ModuleStatus.PAUSED
    # Les autres modules n'ont pas bougé.
    assert _writing_coach(new_window).status is not ModuleStatus.PAUSED


def test_asking_for_market_files_is_shown_and_can_be_stopped_in_the_consents(
    launch: _Launch,
) -> None:
    _iris, window = launch()
    window._navigate(SCREEN_CONSENTS)
    assert _consent_toggle(window, MARKET_DATA_TITLE).isChecked()
    said = [label.text() for label in window.findChildren(QLabel)]
    assert any("GitHub voit l'adresse Internet de ton PC" in text for text in said)

    _consent_toggle(window, MARKET_DATA_TITLE).toggled.emit(False)

    assert window._portfolio is not None
    assert window._portfolio.status is ModuleStatus.PAUSED
    assert not _consent_toggle(window, MARKET_DATA_TITLE).isChecked()


def test_the_reading_agreement_can_be_withdrawn_in_the_consents(
    launch: _Launch, qt_app: QApplication
) -> None:
    _iris, window = launch()
    window._navigate(SCREEN_CONSENTS)
    assert not _consent_toggle(window, READING_AI_TITLE).isChecked()

    _article_reader(window).set_ai_consent(True)
    _article_reader(window).changed.emit()

    wait_for(qt_app, lambda: _consent_toggle(window, READING_AI_TITLE).isChecked())
    _consent_toggle(window, READING_AI_TITLE).toggled.emit(False)
    assert not _article_reader(window).ai_consent_granted


@pytest.fixture
def replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolated_autostart: dict[str, Any]
) -> Iterator[_Replay]:
    """Revoit la présentation depuis les réglages, avec les mêmes accords que les modules."""
    del isolated_autostart
    monkeypatch.setattr(onboarding_wizard, "IRIS_MEMORY_DB_PATH", tmp_path / "iris_memory.db")
    for module in (onboarding_wizard, app_autostart):
        monkeypatch.setattr(module, "app_data_dir", lambda: tmp_path)
    shown: list[OnboardingWizard] = []
    monkeypatch.setattr(OnboardingWizard, "show", lambda self: shown.append(self))

    def _replay(window: HomeWindow) -> OnboardingWizard:
        assert window._on_replay_onboarding_callback is not None
        window._on_replay_onboarding_callback()
        return shown[-1]

    yield _replay
    for wizard in shown:
        wizard.close()


@pytest.mark.parametrize("granted", [False, True])
def test_an_answer_in_the_presentation_goes_through_its_module(
    launch: _Launch, replay: _Replay, monkeypatch: pytest.MonkeyPatch, granted: bool
) -> None:
    """Lui seul sait arrêter une demande qui part en plusieurs fois."""
    _iris, window = launch()
    modules: dict[ConsentFeature, WritingCoach | ArticleReader | Tutor | AutonomousActions] = {
        ConsentFeature.CLOUD_WRITING: _writing_coach(window),
        ConsentFeature.CLOUD_READING: _article_reader(window),
        ConsentFeature.CLOUD_TUTORING: cast(Tutor, window._tutor),
        ConsentFeature.CLOUD_ACTIONS: _actions(window),
    }
    told: list[tuple[ConsentFeature, bool]] = []
    for feature, module in modules.items():
        monkeypatch.setattr(
            module,
            "set_ai_consent",
            lambda granted, feature=feature: told.append((feature, granted)),
        )
    wizard = replay(window)
    for feature in modules:
        wizard._consent_bridge.answer(feature.value, granted)
    assert told == [(feature, granted) for feature in modules]


def test_a_long_document_stops_when_the_agreement_is_withdrawn_in_the_presentation(
    launch: _Launch, replay: _Replay, monkeypatch: pytest.MonkeyPatch
) -> None:
    _iris, window = launch()
    reader = _article_reader(window)
    reader.set_ai_consent(True)
    wizard = replay(window)

    class _Withdrawing(FakeGroq):
        """L'accord est retiré pendant que l'IA lit la deuxième partie."""

        def _create(self, **request: Any) -> object:
            if len(self.requests) == 1:
                wizard._consent_bridge.answer(ConsentFeature.CLOUD_READING.value, False)
            return super()._create(**request)

    client = _Withdrawing({"headline": "Un rapport.", "points": []})
    monkeypatch.setattr(reader, "_make_reader", lambda: GroqReader(cast(groq.Groq, client)))
    monkeypatch.setattr(reader, "_reading_executor", ManualExecutor(immediate=True))
    text = "Une phrase du rapport. " * (groq_reader._CHUNK_CHARS // 5)
    reader._read_selection(ReadingMode.SUMMARY, Selection(text))
    # Les parties suivantes, et le tri, ne partent pas.
    assert len(client.requests) == 2
    assert not reader.panel.isVisible()


def test_an_idea_found_while_iris_is_running_is_announced(
    launch: _Launch, qt_app: QApplication, tmp_path: Path
) -> None:
    """Sans rien demander, et sans redémarrer."""
    _iris, window = launch()
    portfolio = window._portfolio
    assert isinstance(portfolio, Portfolio) and portfolio.status is ModuleStatus.STARTING

    def is_announced() -> bool:
        said = [label.text() for label in window.findChildren(QLabel)]
        return "Une nouvelle société à étudier" in said

    assert not is_announced()
    edition(tmp_path, book()).rename(tmp_path / "online")
    portfolio._ask()
    wait_for(qt_app, is_announced)

    _restarted, new_window = launch()
    assert new_window._portfolio is not portfolio
    assert new_window._portfolio is not None and new_window._portfolio.ideas == book().ideas


def _actions(window: HomeWindow) -> AutonomousActions:
    assert isinstance(window._actions, AutonomousActions)
    return window._actions


def test_an_evening_goes_from_the_voice_to_the_calendar(
    launch: _Launch, desktop: FakeDesktop, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Dite, relue, confirmée, puis notée : le parcours entier, par les boutons de la fenêtre."""
    day = date.today() + timedelta(days=2)
    table = {"place": "Chez Ada", "day": day.isoformat(), "time": "20:00", "people": 2}
    message = {"recipient": "Thomas", "text": "Table à 20 h !", "way": "whatsapp"}
    asked: list[str] = []

    def ask(_rules: str, text: str, _schema: object, **_: object) -> dict[str, Any]:
        asked.append(text)
        return {"cards": [{"type": "table", **table}, {"type": "message", **message}]}

    said: list[str] = []
    monkeypatch.setattr(VoiceRequest, "say", lambda _self, text: said.append(text))
    monkeypatch.setattr(main, "AiInterpreter", partial(AiInterpreter, ask=ask))
    _iris, window = launch()
    actions = _actions(window)
    window.open_module_settings("autonomous_actions")
    screen = window.findChildren(ActionsScreen)[-1]
    actions.keep_contact(Contact("Thomas", "+33612345678"))
    voice = cast(VoiceRequest, actions.voice)
    request = "réserve chez Ada après-demain à 20 h pour deux, et préviens Thomas"
    voice.heard.emit(request)
    let_ai_finish()
    assert asked == [] and actions.steps == ()

    actions.set_ai_consent(True)
    voice.heard.emit(request)
    let_ai_finish()
    assert request in asked[0] and "336" not in asked[0]
    assert desktop.opened == []
    shown_button(screen, "Confirmer et ouvrir Google Maps").click()
    shown_button(screen, "Confirmer et ouvrir WhatsApp").click()
    assert [unquote(address) for address in desktop.opened] == [
        "https://www.google.com/maps/search/?api=1&query=Chez Ada",
        "https://wa.me/33612345678?text=Table à 20 h !",
    ]
    calendar = window._calendar
    assert calendar is not None and calendar.events(day, day) == ()

    # Plus de place à 20 h : l'agenda reçoit l'heure vraiment réservée.
    clock = next(one for one in screen.findChildren(QTimeEdit) if one.isVisibleTo(screen))
    clock.setTime(QTime(21, 0))
    shown_button(screen, "C'est réservé").click()
    (event,) = calendar.events(day, day)
    assert (event.title, event.starts.hour) == ("Table : Chez Ada", 21)
    assert "Tout est prêt" not in shown_text(screen)
    shown_button(screen, "C'est envoyé").click()
    assert "Tout est prêt" in shown_text(screen)
    assert said == ["C'est prêt. Relis, puis confirme.", "Tout est prêt"]

    _restarted, new_window = launch()
    again = _actions(new_window)
    assert [past.title for past in again.history] == ["Message à Thomas", "Table : Chez Ada"]
    assert again.contacts == actions.contacts and again.steps == ()
    # Sous un autre nom, les carnets déjà écrits ne seraient plus lus.
    assert (tmp_path / "actions.txt").is_file()


def test_an_event_added_by_the_actions_shows_at_once_in_the_calendar(launch: _Launch) -> None:
    """La fenêtre et les actions se servent du même agenda : deux se marcheraient dessus."""
    _iris, window = launch()
    accounts, told = window._agenda_accounts, list[bool]()
    assert accounts is not None
    accounts.changed.connect(lambda: told.append(True))
    actions, event = _actions(window), NewEvent("Dentiste", day=date.today() + timedelta(days=2))
    assert actions.confirm(actions.add(event), event) and told


def test_the_agreement_is_read_again_just_before_a_request_leaves(
    launch: _Launch, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le dernier contrôle, juste avant l'IA, lit lui aussi le vrai accord."""
    asked: list[object] = []
    monkeypatch.setattr(
        main,
        "AiInterpreter",
        partial(AiInterpreter, ask=lambda *_, **__: asked.append(True) or {"cards": []}),
    )
    _iris, window = launch()
    actions = _actions(window)
    with pytest.raises(AiError):
        actions._create_interpreter("fr").read("réserve", (), datetime.now())
    assert asked == []
    actions.set_ai_consent(True)
    actions._create_interpreter("fr").read("réserve", (), datetime.now())
    assert asked == [True]


def test_a_confirmed_task_is_in_the_list_of_things_to_do(launch: _Launch) -> None:
    _iris, window = launch()
    task = NewTask("Rendre le devoir", TaskKind.HOMEWORK, date.today() + timedelta(days=2))
    step_id = _actions(window).add(task)
    todo = window._todo
    assert todo is not None and todo.all() == ()
    assert _actions(window).confirm(step_id, task)
    assert [(one.title, one.kind, one.due) for one in todo.all()] == [
        (task.title, task.kind, task.due)
    ]
    assert _actions(window).steps[0].status is StepStatus.DONE


def test_iris_asks_aloud_for_what_is_missing(
    launch: _Launch, monkeypatch: pytest.MonkeyPatch
) -> None:
    said: list[str] = []
    monkeypatch.setattr(VoiceRequest, "say", lambda _self, text: said.append(text))
    _iris, window = launch()
    _actions(window).replied.emit("Il me manque l'heure.")
    assert said == ["Il me manque l'heure."]


def test_actions_stay_off_after_a_restart(launch: _Launch) -> None:
    _iris, window = launch()
    assert _actions(window).status is ModuleStatus.RUNNING
    _actions(window).set_enabled(False)
    _restarted, new_window = launch()
    assert _actions(new_window) is not _actions(window)
    assert _actions(new_window).status is ModuleStatus.PAUSED


def test_the_agreement_of_the_actions_can_be_withdrawn_in_the_consents(
    launch: _Launch, qt_app: QApplication
) -> None:
    """Refusé au départ ; le retirer passe par le module, qui n'attend plus de réponse."""
    _iris, window = launch()
    window._navigate(SCREEN_CONSENTS)
    assert not _consent_toggle(window, ACTIONS_AI_TITLE).isChecked()
    _actions(window).set_ai_consent(True)
    wait_for(qt_app, lambda: _consent_toggle(window, ACTIONS_AI_TITLE).isChecked())
    forgotten = list[bool]()
    _actions(window).changed.connect(lambda: forgotten.append(True))
    _consent_toggle(window, ACTIONS_AI_TITLE).toggled.emit(False)
    assert not _actions(window).ai_consent_granted and forgotten


def test_the_window_follows_the_actions(launch: _Launch, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sans attendre son prochain passage, toutes les quelques secondes."""
    refreshed = list[bool]()

    def schedule_refresh(_window: HomeWindow) -> None:
        refreshed.append(True)

    monkeypatch.setattr(HomeWindow, "schedule_refresh", schedule_refresh)
    _iris, window = launch()
    refreshed.clear()
    _actions(window).set_enabled(False)
    assert refreshed


def test_closing_iris_closes_the_microphone(
    launch: _Launch, qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed = list[bool]()
    monkeypatch.setattr(VoiceRequest, "cancel", lambda _self: closed.append(True))
    launch()
    qt_app.aboutToQuit.emit()
    assert closed == [True]


def test_hi_iris_stays_silent_until_it_is_turned_on(
    launch: _Launch, qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Micro fermé au premier lancement, ouvert au suivant si la personne l'a demandé."""
    calls = list[str]()
    monkeypatch.setattr(WakeWord, "start", lambda _self: calls.append("start"))
    monkeypatch.setattr(WakeWord, "stop", lambda _self: calls.append("stop"))
    _iris, window = launch()
    assert calls == []
    listening = window._actions.hands_free
    assert listening is not None and not listening.is_on
    listening.set_on(True)
    assert calls == ["start"]
    launch()
    assert calls == ["start", "start"]
    # « Consentements » montre ce micro, et le ferme.
    window._navigate(SCREEN_CONSENTS)
    shown = "\n".join(label.text() for label in window.findChildren(QLabel))
    assert HANDS_FREE_MICROPHONE in shown
    window._on_hands_free_toggled(listening, False)
    assert not listening.is_on
    listening.set_on(True)
    # Fermer Iris ferme le micro.
    qt_app.aboutToQuit.emit()
    assert calls[-1] == "stop"


def test_contacts_of_an_account_are_the_ones_iris_calls(
    launch: _Launch, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un seul carnet : ce que le compte y range, « Hi Iris » et la fenêtre le voient aussitôt."""
    started = list[Callable[[], bool]]()
    monkeypatch.setattr(ContactAccounts, "start", lambda _self, is_on: started.append(is_on))
    _iris, window = launch()
    actions = _actions(window)
    (is_on,) = started
    assert is_on() and isinstance(actions.accounts, ContactAccounts)
    seen = list[bool]()
    actions.changed.connect(lambda: seen.append(True))
    accounts = actions.accounts
    martial = Contact("Martial Dupont", "+33612345678", source="google")
    assert accounts._keeper.keep_account_contacts("google", (martial,))
    accounts.changed.emit()
    assert seen and actions.contacts == (martial,)
    assert actions.call(martial)
    # Module éteint : le compte n'est plus relu.
    actions.set_enabled(False)
    assert not is_on()


def test_a_tax_to_pay_is_announced_on_the_home_page_without_its_amount(
    launch: _Launch, qt_app: QApplication
) -> None:
    """Entré dans le module, rappelé sur l'Accueil, encore là après un redémarrage."""
    _iris, window = launch()
    finance = window._finance
    assert isinstance(finance, FinanceTracker) and finance.status is ModuleStatus.RUNNING
    assert finance.save_due("Taxe foncière", TODAY + timedelta(days=2), "yearly", _TAX, "EUR")

    def said(shown: HomeWindow) -> str:
        return "\n".join(label.text() for label in shown.findChildren(QLabel))

    wait_for(qt_app, lambda: "Taxe foncière" in said(window))
    assert "812" not in said(window)
    window._navigate(SCREEN_FINANCE_DETAIL)
    assert window.findChildren(FinanceScreen)

    _restarted, new_window = launch()
    assert new_window._finance is not finance
    assert "Taxe foncière" in said(new_window)

    # Éteint, il ne rappelle plus rien, et ne garde rien en mémoire.
    new_window._on_tile_toggled(FINANCE_TRACKER_KEY, False)
    wait_for(qt_app, lambda: "Taxe foncière" not in said(new_window))
    assert new_window._finance is not None
    assert new_window._finance.status is ModuleStatus.PAUSED


def _consent_toggle(window: HomeWindow, title: str) -> ToggleSwitch:
    label = next(label for label in window.findChildren(QLabel) if label.text() == title)
    row = label.parentWidget()
    assert row is not None
    return row.findChildren(ToggleSwitch)[0]
