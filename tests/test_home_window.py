"""Tests de construction de l'écran d'accueil (pas de vérification visuelle)."""

import dataclasses
from collections.abc import Iterator
from datetime import date
from typing import Any, cast

import pytest
from PySide6.QtCore import QEvent, QMetaMethod, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QCloseEvent, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QWidget,
)

from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.launcher import home_window
from shared.launcher.home_window import (
    FOCUS_MODE_DEEP_WORK,
    FOCUS_MODE_MONITORING,
    FOCUS_MODE_POMODORO,
    MODULE_FILTER_LOCKED,
    OVERVIEW_PERIOD_WEEK,
    POMODORO_MAX_COUNT,
    SCREEN_CONSENTS,
    SCREEN_FOCUS_GUARD_DETAIL,
    SCREEN_HOME,
    SCREEN_MODULES,
    SCREEN_OVERVIEW,
    SCREEN_SETTINGS,
    SURVEILLANCE_OVERRIDE_AUTO,
    SURVEILLANCE_OVERRIDE_FORCED_ACTIVE,
    SURVEILLANCE_OVERRIDE_FORCED_INACTIVE,
    DailySummaryView,
    HomeWindow,
    RangeSummaryView,
)
from shared.launcher.module_catalog import (
    ARTICLE_READER_KEY,
    AUTONOMOUS_ACTIONS_KEY,
    EMAIL_COACH_KEY,
    PORTFOLIO_KEY,
    TUTOR_KEY,
    WRITING_COACH_KEY,
    build_catalog,
)
from shared.launcher.qml_accueil_widget import AccueilQmlWidget
from shared.launcher.qml_data_adapter import build_home_payload
from shared.launcher.qml_event_journal_widget import EventJournalQmlWidget
from shared.launcher.qml_sidebar_widget import SidebarQmlWidget
from shared.launcher.qml_title_bar_widget import TitleBarQmlWidget
from shared.launcher.widgets import ToggleSwitch
from shared.ui_theme.theme import DEFAULT_THEME_NAME, LIGHT, theme_manager

_NO_APPS = (("", "0 min", 0.0), ("", "0 min", 0.0), ("", "0 min", 0.0))

_CUSTOM_SUMMARY = DailySummaryView(
    focus_percent=42,
    focused_time_label="1 h 05",
    yesterday_focused_label="48 min",
    distracted_time_label="12 min",
    focused_seconds=65 * 60,
    distracted_seconds=12 * 60,
    pomodoro_session=2,
    pomodoro_sessions_per_cycle=8,
    minutes_to_break=5,
    hourly_bars=(),
    productive_apps=_NO_APPS,
    distractions=_NO_APPS,
    distraction_count=3,
)
_OTHER_CUSTOM_SUMMARY = DailySummaryView(
    focus_percent=90,
    focused_time_label="4 h 00",
    yesterday_focused_label="48 min",
    distracted_time_label="5 min",
    focused_seconds=4 * 3600,
    distracted_seconds=5 * 60,
    pomodoro_session=6,
    pomodoro_sessions_per_cycle=8,
    minutes_to_break=20,
    hourly_bars=(),
    productive_apps=_NO_APPS,
    distractions=_NO_APPS,
    distraction_count=1,
)
_SUMMARY_WITH_EVENTS = DailySummaryView(
    focus_percent=42,
    focused_time_label="1 h 05",
    yesterday_focused_label="48 min",
    distracted_time_label="12 min",
    focused_seconds=65 * 60,
    distracted_seconds=12 * 60,
    pomodoro_session=2,
    pomodoro_sessions_per_cycle=8,
    minutes_to_break=5,
    hourly_bars=(),
    productive_apps=_NO_APPS,
    distractions=_NO_APPS,
    distraction_count=1,
    events=(("14:32", "alert_sent", "Instagram"),),
)
_CUSTOM_RANGE_SUMMARY = RangeSummaryView(
    focus_percent=55,
    focused_time_label="10 h 00",
    distracted_time_label="2 h 00",
    distraction_count=8,
    day_bars=((date(2026, 12, 1), 0.5, "mid", "2 h 00"),),
    productive_apps=_NO_APPS,
    distractions=_NO_APPS,
)


@pytest.fixture(autouse=True)
def _reset_theme_and_language() -> Iterator[None]:
    """Remet thème et langue par défaut après chaque test (états globaux partagés)."""
    yield
    theme_manager.set_theme(DEFAULT_THEME_NAME)
    translator.set_language(DEFAULT_LANGUAGE)


def test_home_window_builds_without_error(qt_app: QApplication) -> None:
    """La fenêtre se construit sans lever d'exception et affiche le bon titre."""
    window = HomeWindow()

    assert "Iris" in window.windowTitle()


def test_home_window_lists_all_catalog_modules(qt_app: QApplication) -> None:
    """Chaque module du catalogue a une entrée correspondante dans la fenêtre."""
    window = HomeWindow()

    total_modules = sum(len(section.modules) for section in window._catalog)

    assert total_modules == 10


def test_the_welcome_does_not_name_the_developer(qt_app: QApplication) -> None:
    """Iris est donné à d'autres : aucun prénom écrit dans le code."""
    window = HomeWindow()
    shown = [label.text() for label in window.findChildren(QLabel)]
    assert "Bonjour" in shown
    assert not any("Gaston" in text for text in shown)


def test_a_module_already_active_is_not_offered_again(qt_app: QApplication) -> None:
    window = HomeWindow()
    assert "Email Coach" in window._upgrade_teaser()
    window._catalog = build_catalog({EMAIL_COACH_KEY})
    assert "Email Coach" not in window._upgrade_teaser()
    assert "Tutor" in window._upgrade_teaser()


def test_the_last_modules_to_come_are_all_named(qt_app: QApplication) -> None:
    """« et 1 autres modules » : il en reste trop peu pour les compter."""
    del qt_app
    window = HomeWindow()
    done = {
        *(WRITING_COACH_KEY, EMAIL_COACH_KEY, ARTICLE_READER_KEY, TUTOR_KEY, PORTFOLIO_KEY),
        AUTONOMOUS_ACTIONS_KEY,
    }
    window._catalog = build_catalog(done)
    names = [
        module.name
        for section in window._catalog
        for module in section.modules
        if not module.is_active
    ]
    assert window._upgrade_teaser() == f"Plus tard, avec Pro et Premium : {', '.join(names)}."
    window._catalog = build_catalog(done - {EMAIL_COACH_KEY, TUTOR_KEY})
    assert window._upgrade_teaser().endswith(f" et {len(names)} autres modules.")


def test_opening_a_module_tile_navigates_to_its_overview(qt_app: QApplication) -> None:
    """Ouvrir une tuile de module actif (catalogue Accueil, en QML) navigue vers "Bilan".

    Régression : ce bouton n'était câblé à rien (question de Gaston : "le
    bouton ouvrir est censé faire quoi ?"). Le bouton "Ouvrir" vit maintenant
    dans `AccueilContent.qml` : ce test déclenche directement son signal
    `moduleOpenRequested`, comme le ferait un vrai clic QML, pour vérifier
    que `HomeWindow` le relie toujours à la navigation (voir
    `qml_accueil_widget.AccueilQmlWidget.__init__`, paramètre `on_open_module`).
    `HomeWindow._navigate_from_qml` reporte la navigation d'un cran de boucle
    d'évènements (voir sa docstring) : `processEvents()` la laisse s'exécuter
    avant de vérifier l'écran actif.
    """
    window = HomeWindow()
    qml_widget = window.findChild(AccueilQmlWidget)
    assert qml_widget is not None
    root = qml_widget.rootObject()
    assert root is not None

    getattr(root, "moduleOpenRequested").emit("focus_guard")
    qt_app.processEvents()

    assert window._active_screen == SCREEN_OVERVIEW


def test_clicking_a_sidebar_nav_item_navigates_to_its_screen(qt_app: QApplication) -> None:
    """Cliquer une entrée de la sidebar (QML) navigue vers l'écran correspondant.

    La sidebar vit dans `Sidebar.qml` (`shared/launcher/qml_sidebar_widget.
    SidebarQmlWidget`) : ce test déclenche directement son signal
    `navRequested`, comme le ferait un vrai clic QML. `HomeWindow.
    _navigate_from_qml` reporte la navigation d'un cran de boucle
    d'évènements (voir sa docstring) : `processEvents()` la laisse
    s'exécuter avant de vérifier l'écran actif.
    """
    window = HomeWindow()
    sidebar_widget = window.findChild(SidebarQmlWidget)
    assert sidebar_widget is not None
    root = sidebar_widget.rootObject()
    assert root is not None

    getattr(root, "navRequested").emit(SCREEN_MODULES)
    qt_app.processEvents()

    assert window._active_screen == SCREEN_MODULES


def test_clicking_the_minimize_button_minimizes_the_window(qt_app: QApplication) -> None:
    """Cliquer le bouton réduire de la barre de titre (QML) réduit la fenêtre.

    La barre de titre vit dans `TitleBar.qml` (`shared/launcher.
    qml_title_bar_widget.TitleBarQmlWidget`) : QML n'a pas accès à la
    fenêtre top-level hôte, le clic appelle directement la méthode Python
    exposée en pont (`requestMinimize`), comme le ferait un vrai clic QML.
    """
    window = HomeWindow()
    window.show()
    title_bar = window.findChild(TitleBarQmlWidget)
    assert title_bar is not None

    title_bar.requestMinimize()

    assert window.isMinimized()


def test_clicking_the_maximize_button_toggles_between_maximized_and_restored(
    qt_app: QApplication,
) -> None:
    """Cliquer le bouton agrandir/restaurer bascule l'état réel et son icône QML."""
    window = HomeWindow()
    window.show()
    title_bar = window.findChild(TitleBarQmlWidget)
    assert title_bar is not None
    root = title_bar.rootObject()
    assert root is not None
    assert root.property("titleText") == "Iris"

    title_bar.requestMaximizeToggle()
    assert window.isMaximized()
    assert root.property("maximized") is True

    title_bar.requestMaximizeToggle()
    assert window.isMaximized() is False
    assert root.property("maximized") is False


def test_clicking_the_close_button_closes_the_window(qt_app: QApplication) -> None:
    """Cliquer le bouton fermer de la barre de titre (QML) ferme la fenêtre."""
    window = HomeWindow()
    title_bar = window.findChild(TitleBarQmlWidget)
    assert title_bar is not None

    title_bar.requestClose()

    assert window.isHidden()


def test_the_maximize_icon_resyncs_when_the_window_state_changes_without_the_button(
    qt_app: QApplication,
) -> None:
    """`showMaximized()` déclenché hors du bouton (Aero Snap...) resynchronise l'icône.

    Voir `HomeWindow.changeEvent` : sans ce relais, l'icône reste figée sur
    "agrandir" même une fois la fenêtre réellement agrandie.
    """
    window = HomeWindow()
    window.show()
    title_bar = window.findChild(TitleBarQmlWidget)
    assert title_bar is not None
    root = title_bar.rootObject()
    assert root is not None

    window.showMaximized()

    assert root.property("maximized") is True


def test_home_window_rebuilds_on_theme_change(qt_app: QApplication) -> None:
    """Changer de thème met à jour l'état de la fenêtre sans lever d'exception."""
    window = HomeWindow()

    theme_manager.set_theme("dark")

    assert window._theme.name == "dark"


def test_home_window_rebuilds_on_language_change(qt_app: QApplication) -> None:
    """Changer de langue traduit le titre de la fenêtre sans lever d'exception."""
    window = HomeWindow()

    translator.set_language("en")

    assert window.windowTitle() == "Iris — personal agent"


def test_home_window_navigates_to_settings_screen(qt_app: QApplication) -> None:
    """Naviguer vers "Réglages" change l'écran actif sans lever d'exception."""
    window = HomeWindow()
    assert window._active_screen == SCREEN_HOME

    window._navigate(SCREEN_SETTINGS)

    assert window._active_screen == SCREEN_SETTINGS


def _settings_toggles(window: HomeWindow) -> list[ToggleSwitch]:
    window._navigate(SCREEN_SETTINGS)
    return window.findChildren(ToggleSwitch)


def test_closing_the_window_hides_it_instead_of_quitting_by_default(
    qt_app: QApplication,
) -> None:
    """Fermer la fenêtre la masque (Iris continue en arrière-plan), sans callback injecté."""
    window = HomeWindow()
    event = QCloseEvent()

    window.closeEvent(event)

    assert event.isAccepted() is False
    assert window.isHidden()


def test_closing_the_window_quits_for_real_once_minimize_to_tray_is_disabled(
    qt_app: QApplication,
) -> None:
    window = HomeWindow()
    toggles = _settings_toggles(window)
    toggles[1].setChecked(False)
    toggles[1].toggled.emit(False)
    event = QCloseEvent()

    window.closeEvent(event)

    assert event.isAccepted() is True


def test_minimize_to_tray_change_is_reported_to_be_saved(qt_app: QApplication) -> None:
    seen: list[bool] = []
    window = HomeWindow(on_minimize_to_tray_toggled=seen.append)

    _settings_toggles(window)[1].toggled.emit(False)

    assert seen == [False]


def test_autostart_toggle_reflects_the_provider(qt_app: QApplication) -> None:
    window = HomeWindow(autostart_enabled_provider=lambda: False)
    toggles = _settings_toggles(window)
    assert toggles[0].isChecked() is False


def test_toggling_autostart_calls_the_callback(qt_app: QApplication) -> None:
    calls: list[bool] = []
    window = HomeWindow(
        autostart_enabled_provider=lambda: False,
        on_autostart_toggled=calls.append,
    )
    toggles = _settings_toggles(window)

    toggles[0].setChecked(True)
    toggles[0].toggled.emit(True)

    assert calls == [True]


def _clear_cache_button(window: HomeWindow) -> QPushButton | None:
    window._navigate(SCREEN_SETTINGS)
    return next(
        (button for button in window.findChildren(QPushButton) if button.text() == "Vider"), None
    )


def test_clear_cache_row_is_hidden_without_a_callback(qt_app: QApplication) -> None:
    """Pas de bouton "Vider" sans `on_clear_cache` : rien à faire, pas de contrôle inutile."""
    window = HomeWindow()

    assert _clear_cache_button(window) is None


def test_clearing_the_cache_calls_the_callback_once_confirmed(
    qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(home_window, "confirm", lambda *_: True)
    calls = 0

    def _on_clear_cache() -> None:
        nonlocal calls
        calls += 1

    window = HomeWindow(on_clear_cache=_on_clear_cache)
    button = _clear_cache_button(window)
    assert button is not None

    button.click()

    assert calls == 1


def test_clearing_the_cache_does_nothing_if_not_confirmed(
    qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(home_window, "confirm", lambda *_: False)
    calls = 0

    def _on_clear_cache() -> None:
        nonlocal calls
        calls += 1

    window = HomeWindow(on_clear_cache=_on_clear_cache)
    button = _clear_cache_button(window)
    assert button is not None

    button.click()

    assert calls == 0


def _replay_onboarding_button(window: HomeWindow) -> QPushButton | None:
    window._navigate(SCREEN_SETTINGS)
    return next(
        (button for button in window.findChildren(QPushButton) if button.text() == "Revoir"), None
    )


def test_replay_onboarding_row_is_hidden_without_a_callback(qt_app: QApplication) -> None:
    """Pas de bouton "Revoir" sans `on_replay_onboarding` : rien à faire."""
    window = HomeWindow()

    assert _replay_onboarding_button(window) is None


def test_clicking_replay_onboarding_calls_the_callback(qt_app: QApplication) -> None:
    calls = 0

    def _on_replay_onboarding() -> None:
        nonlocal calls
        calls += 1

    window = HomeWindow(on_replay_onboarding=_on_replay_onboarding)
    button = _replay_onboarding_button(window)
    assert button is not None

    button.click()

    assert calls == 1


def test_home_window_navigate_to_same_screen_is_noop(qt_app: QApplication) -> None:
    """Naviguer vers l'écran déjà actif ne fait rien (pas de reconstruction inutile)."""
    window = HomeWindow()

    window._navigate(SCREEN_HOME)

    assert window._active_screen == SCREEN_HOME


def test_home_window_navigates_to_modules_screen(qt_app: QApplication) -> None:
    """Naviguer vers "Modules" change l'écran actif sans lever d'exception."""
    window = HomeWindow()

    window._navigate(SCREEN_MODULES)

    assert window._active_screen == SCREEN_MODULES


def test_home_window_module_filter_changes_without_error(qt_app: QApplication) -> None:
    """Changer le filtre de modules reconstruit l'écran sans lever d'exception."""
    window = HomeWindow()
    window._navigate(SCREEN_MODULES)

    window._set_module_filter(MODULE_FILTER_LOCKED)

    assert window._module_filter == MODULE_FILTER_LOCKED


def test_home_window_navigates_to_overview_screen(qt_app: QApplication) -> None:
    """Naviguer vers "Bilan" change l'écran actif sans lever d'exception."""
    window = HomeWindow()

    window._navigate(SCREEN_OVERVIEW)

    assert window._active_screen == SCREEN_OVERVIEW


def test_overview_screen_reflects_real_data_not_fabricated_categories(
    qt_app: QApplication,
) -> None:
    """L'écran "Bilan" reflète les vraies données du jour, pas des catégories fabriquées.

    Régression : "Par catégorie"/"Distractions interceptées" lisaient des
    constantes de présentation fixes (ex. "Développement", "Stream gaming")
    qui contredisaient les cartes du haut de l'écran (réelles, `self._summary`)
    — incohérence remontée par Gaston sur une vraie session (0 distraction
    affiché en haut, un journal de 4 distractions fabriquées en dessous).
    """
    summary = DailySummaryView(
        focus_percent=100,
        focused_time_label="17 min",
        yesterday_focused_label="48 min",
        distracted_time_label="0 min",
        focused_seconds=17 * 60,
        distracted_seconds=0,
        pomodoro_session=0,
        pomodoro_sessions_per_cycle=8,
        minutes_to_break=0,
        hourly_bars=(),
        productive_apps=(("VS Code", "17 min", 1.0), ("", "0 min", 0.0), ("", "0 min", 0.0)),
        distractions=_NO_APPS,
        distraction_count=0,
    )
    window = HomeWindow(summary_provider=lambda: summary)

    window._navigate(SCREEN_OVERVIEW)

    labels = [label.text() for label in window.findChildren(QLabel)]
    assert "Hier : 48 min" in labels
    assert "VS Code" in labels
    assert "Développement" not in labels
    assert "Stream gaming · 12 min" not in labels


def test_content_scroll_area_never_shows_a_horizontal_scrollbar(qt_app: QApplication) -> None:
    """Pas d'ascenseur horizontal : inutilisable au tactile (retour de Gaston, 2026-12-15)."""
    window = HomeWindow()

    scroll = window.findChild(QScrollArea)

    assert scroll is not None
    assert scroll.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff


def _wheel_event(angle_delta_y: int) -> QWheelEvent:
    """Construit un `QWheelEvent` vertical minimal, pour piloter `eventFilter`."""
    return QWheelEvent(
        QPointF(0, 0),
        QPointF(0, 0),
        QPoint(0, 0),
        QPoint(0, angle_delta_y),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )


def test_wheel_swallows_a_lone_reversed_tick_once_scrolled_to_the_bottom(
    qt_app: QApplication,
) -> None:
    """Le 1er delta inversé isolé en bordure est ignoré (retour de Gaston, 2026-12-17).

    Son trackpad envoie un seul `angleDelta` de signe opposé juste après
    avoir atteint le bas du contenu en poursuivant le geste — un artefact du
    pilote, pas un vrai changement de sens (voir `eventFilter`).
    """
    window = HomeWindow()
    scroll = window.findChild(QScrollArea)
    assert scroll is not None
    bar = scroll.verticalScrollBar()
    bar.setValue(bar.maximum())

    consumed = window.eventFilter(scroll.viewport(), _wheel_event(120))

    assert consumed is True
    assert bar.value() == bar.maximum()


def test_wheel_lets_a_confirmed_direction_change_through(qt_app: QApplication) -> None:
    """Un 2e delta du même sens confirme un vrai changement de direction."""
    window = HomeWindow()
    scroll = window.findChild(QScrollArea)
    assert scroll is not None
    bar = scroll.verticalScrollBar()
    bar.setValue(bar.maximum())

    window.eventFilter(scroll.viewport(), _wheel_event(120))
    consumed = window.eventFilter(scroll.viewport(), _wheel_event(120))

    assert consumed is False


def test_no_button_promises_what_iris_does_not_do(qt_app: QApplication) -> None:
    """Un bouton sans effet trompe la personne, surtout quand il promet d'effacer ses données."""
    window = HomeWindow()
    for screen in (SCREEN_HOME, SCREEN_SETTINGS, SCREEN_MODULES, SCREEN_CONSENTS):
        window._navigate(screen)
        deaf = [
            button.text()
            for button in window.findChildren(QPushButton)
            if button.isVisibleTo(window)
            and not button.isSignalConnected(QMetaMethod.fromSignal(button.clicked))
        ]
        assert deaf == [], screen


def test_clearing_the_history_asks_first(
    qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    answers = iter([False, True, True])
    results = iter([False, True])
    monkeypatch.setattr(home_window, "confirm", lambda *_, **__: next(answers))

    def clear() -> bool:
        calls.append("effacé")
        return next(results)

    window = HomeWindow(on_history_cleared=clear)
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)

    def click() -> list[str]:
        shown = [b for b in window.findChildren(QPushButton) if b.text() == "Effacer l'historique"]
        shown[-1].click()
        return [label.text() for label in window.findChildren(QLabel)]

    problem = "Iris n'a pas pu effacer l'historique. Réessaie dans un instant."
    assert problem not in click() and calls == []
    assert problem in click() and calls == ["effacé"]
    click()
    assert calls == ["effacé", "effacé"] and not window._is_history_stuck


def test_overview_screen_has_no_export_button(qt_app: QApplication) -> None:
    """Le bouton "Exporter" était purement décoratif (aucune génération réelle) — retiré."""
    window = HomeWindow()

    window._navigate(SCREEN_OVERVIEW)

    buttons = [button.text() for button in window.findChildren(QPushButton)]
    assert "Exporter" not in buttons


def test_event_journal_sends_the_full_untruncated_title_to_qml(qt_app: QApplication) -> None:
    """Le titre complet atteint le QML sans troncature côté Python.

    Régression : une fenêtre très étroite affichait une barre de défilement
    horizontale inutilisable au tactile (retour de Gaston, 2026-12-15) — la
    troncature visuelle (`elide: Text.ElideRight`) est maintenant la
    responsabilité d'`EventJournal.qml`, jamais celle de Python.
    """
    long_title = "A" * 200
    summary = DailySummaryView(
        focus_percent=42,
        focused_time_label="1 h 05",
        yesterday_focused_label="48 min",
        distracted_time_label="12 min",
        focused_seconds=65 * 60,
        distracted_seconds=12 * 60,
        pomodoro_session=2,
        pomodoro_sessions_per_cycle=8,
        minutes_to_break=5,
        hourly_bars=(),
        productive_apps=_NO_APPS,
        distractions=_NO_APPS,
        distraction_count=1,
        events=(("14:32", "alert_sent", long_title),),
    )
    window = HomeWindow(summary_provider=lambda: summary)

    window._navigate(SCREEN_OVERVIEW)

    journal_widget = window.findChild(EventJournalQmlWidget)
    assert journal_widget is not None
    root = journal_widget.rootObject()
    assert root is not None
    assert root.property("events")[0]["appLabel"] == long_title


def test_event_journal_shows_the_real_events_of_the_day(qt_app: QApplication) -> None:
    window = HomeWindow(summary_provider=lambda: _SUMMARY_WITH_EVENTS)

    window._navigate(SCREEN_OVERVIEW)

    journal_widget = window.findChild(EventJournalQmlWidget)
    assert journal_widget is not None
    root = journal_widget.rootObject()
    assert root is not None
    events = root.property("events")
    assert events[0]["time"] == "14:32"
    assert events[0]["appLabel"] == "Instagram"


def test_event_journal_shows_a_placeholder_when_there_is_nothing_to_show(
    qt_app: QApplication,
) -> None:
    window = HomeWindow(summary_provider=lambda: _CUSTOM_SUMMARY)  # events=() par défaut

    window._navigate(SCREEN_OVERVIEW)

    journal_widget = window.findChild(EventJournalQmlWidget)
    assert journal_widget is not None
    root = journal_widget.rootObject()
    assert root is not None
    assert root.property("events") == []
    assert root.property("emptyLabel") == "Aucun événement aujourd'hui."


def test_overview_week_tab_shows_the_real_weekly_data_not_the_daily_one(
    qt_app: QApplication,
) -> None:
    """Changer d'onglet doit remplacer les chiffres affichés, pas juste le filtre visuel."""
    window = HomeWindow(
        summary_provider=lambda: _CUSTOM_SUMMARY,
        weekly_summary_provider=lambda: _CUSTOM_RANGE_SUMMARY,
    )
    window._navigate(SCREEN_OVERVIEW)

    window._set_overview_period(OVERVIEW_PERIOD_WEEK)

    labels = [label.text() for label in window.findChildren(QLabel)]
    assert "10 h 00" in labels
    assert "1 h 05" not in labels


def test_event_journal_is_not_shown_outside_the_today_tab(qt_app: QApplication) -> None:
    window = HomeWindow(
        summary_provider=lambda: _SUMMARY_WITH_EVENTS,
        weekly_summary_provider=lambda: _CUSTOM_RANGE_SUMMARY,
    )
    window._navigate(SCREEN_OVERVIEW)

    window._set_overview_period(OVERVIEW_PERIOD_WEEK)

    assert window.findChild(EventJournalQmlWidget) is None


def test_home_window_navigates_to_consents_screen(qt_app: QApplication) -> None:
    """Naviguer vers "Consentements" change l'écran actif sans lever d'exception."""
    window = HomeWindow()

    window._navigate(SCREEN_CONSENTS)

    assert window._active_screen == SCREEN_CONSENTS


def test_consents_screen_does_not_list_purely_local_processing(qt_app: QApplication) -> None:
    """Le suivi local de la fenêtre active n'apparaît plus parmi les consentements.

    Régression : Gaston a demandé de ne pas afficher ce traitement comme un
    consentement puisque rien ne quitte le PC — seule la classification IA
    (Groq) en est un vrai.
    """
    window = HomeWindow()

    window._navigate(SCREEN_CONSENTS)

    labels = [label.text() for label in window.findChildren(QLabel)]
    assert "Suivi de la fenêtre active" not in labels


def test_home_window_navigates_to_focus_guard_detail_screen(qt_app: QApplication) -> None:
    """Naviguer vers le détail de Focus Guard change l'écran actif sans lever d'exception."""
    window = HomeWindow()

    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)

    assert window._active_screen == SCREEN_FOCUS_GUARD_DETAIL


def test_home_window_uses_placeholder_summary_without_provider(qt_app: QApplication) -> None:
    """Sans `summary_provider`, la fenêtre garde le gabarit de présentation."""
    window = HomeWindow()

    assert window._summary.distraction_count != _CUSTOM_SUMMARY.distraction_count


def test_home_window_uses_injected_summary_provider(qt_app: QApplication) -> None:
    """Avec `summary_provider`, la fenêtre affiche le vrai bilan dès la construction."""
    window = HomeWindow(summary_provider=lambda: _CUSTOM_SUMMARY)

    assert window._summary == _CUSTOM_SUMMARY


def test_home_window_refresh_live_data_pulls_latest_summary(qt_app: QApplication) -> None:
    """`_refresh_live_data` relit le provider (simule le tick du minuteur de rafraîchissement)."""
    summaries = [_CUSTOM_SUMMARY, _OTHER_CUSTOM_SUMMARY]
    window = HomeWindow(summary_provider=lambda: summaries.pop(0))
    assert window._summary == _CUSTOM_SUMMARY

    window._refresh_live_data()

    assert window._summary == _OTHER_CUSTOM_SUMMARY


def test_home_window_ai_consent_defaults_to_granted_without_provider(
    qt_app: QApplication,
) -> None:
    """Sans `ai_consent_provider`, la ligne de consentement IA reste affichée comme accordée."""
    window = HomeWindow()

    assert window._ai_consent_granted is True


def test_home_window_ai_consent_reflects_injected_provider(qt_app: QApplication) -> None:
    """Avec `ai_consent_provider`, la fenêtre reflète l'état réel du consentement."""
    window = HomeWindow(ai_consent_provider=lambda: False)

    assert window._ai_consent_granted is False


def test_home_window_toggling_ai_consent_calls_back_to_composition_root(
    qt_app: QApplication,
) -> None:
    """Basculer le consentement IA relaie le nouvel état au callback injecté."""
    received: list[bool] = []
    window = HomeWindow(ai_consent_provider=lambda: True, on_ai_consent_toggled=received.append)

    window._on_ai_consent_toggled(False)

    assert received == [False]
    assert window._ai_consent_granted is False


def test_home_window_focus_guard_running_defaults_to_true_without_provider(
    qt_app: QApplication,
) -> None:
    """Sans `focus_guard_running_provider`, Focus Guard est affiché comme actif."""
    window = HomeWindow()

    assert window._focus_guard_running is True


def test_home_window_focus_guard_running_reflects_injected_provider(
    qt_app: QApplication,
) -> None:
    """Avec le provider, la fenêtre reflète l'état réel (en pause ou non)."""
    window = HomeWindow(focus_guard_running_provider=lambda: False)

    assert window._focus_guard_running is False


def test_home_window_toggling_focus_guard_running_calls_back_to_composition_root(
    qt_app: QApplication,
) -> None:
    """Mettre Focus Guard en pause relaie le nouvel état au callback injecté."""
    received: list[bool] = []
    window = HomeWindow(
        focus_guard_running_provider=lambda: True,
        on_focus_guard_running_toggled=received.append,
    )

    window._on_focus_guard_running_toggled(False)

    assert received == [False]
    assert window._focus_guard_running is False


def test_home_window_focus_mode_defaults_to_monitoring_without_provider(
    qt_app: QApplication,
) -> None:
    """Sans `focus_mode_provider`, le mode affiché est "Libre" (monitoring)."""
    window = HomeWindow()

    assert window._focus_mode == FOCUS_MODE_MONITORING


def test_home_window_focus_mode_reflects_injected_provider(qt_app: QApplication) -> None:
    """Avec le provider, la fenêtre reflète le mode réel de Focus Guard."""
    window = HomeWindow(focus_mode_provider=lambda: FOCUS_MODE_DEEP_WORK)

    assert window._focus_mode == FOCUS_MODE_DEEP_WORK


def test_home_window_changing_focus_mode_calls_back_to_composition_root(
    qt_app: QApplication,
) -> None:
    """Changer de mode (sélecteur de l'écran détail) relaie le nouveau mode au callback."""
    received: list[str] = []
    window = HomeWindow(
        focus_mode_provider=lambda: FOCUS_MODE_MONITORING,
        on_focus_mode_changed=received.append,
    )

    window._on_focus_mode_changed(FOCUS_MODE_POMODORO)

    assert received == [FOCUS_MODE_POMODORO]
    assert window._focus_mode == FOCUS_MODE_POMODORO


def _toggle_after_label(window: HomeWindow, text: str) -> ToggleSwitch:
    """Trouve la `ToggleSwitch` associée au libellé `text` (ex. "Pomodoro").

    `_build_mode_toggles` place le libellé puis sa bascule côte à côte dans
    le même conteneur (nested `QHBoxLayout`, pas de `QWidget` intermédiaire),
    donc la bascule est le widget juste après son libellé parmi les enfants
    directs du conteneur commun — ancrage stable, indépendant des autres
    `ToggleSwitch` de l'écran (ex. pause/reprise de Focus Guard).
    """
    label = next(widget for widget in window.findChildren(QLabel) if widget.text() == text)
    parent = label.parentWidget()
    assert parent is not None
    siblings = parent.children()
    toggle = siblings[siblings.index(label) + 1]
    assert isinstance(toggle, ToggleSwitch)
    return toggle


def test_clicking_pomodoro_toggle_on_modules_screen_enables_pomodoro(
    qt_app: QApplication,
) -> None:
    """La bascule "Pomodoro" de la rangée Focus Guard (écran Modules) active `FOCUS_MODE_POMODORO`.

    Pas de bascule rapide dans la sidebar (retirée, 2026-12-13, retour de
    Gaston : "pas la peine de mettre le toggle deep work et pomodoro dans la
    sidebar") : la rangée Focus Guard de l'écran Modules, et l'écran détail,
    sont les 2 seuls endroits qui exposent ces bascules désormais, via
    `_build_mode_toggles` partagée (DRY). Ce sont de vraies `ToggleSwitch`
    (retour de Gaston, 2026-12-13 : "je veux des toggle"), pas des boutons
    pilule.
    """
    window = HomeWindow(focus_mode_provider=lambda: FOCUS_MODE_MONITORING)
    window._navigate(SCREEN_MODULES)
    pomodoro_toggle = _toggle_after_label(window, "Pomodoro")
    assert pomodoro_toggle.isChecked() is False

    pomodoro_toggle.toggled.emit(True)

    assert window._focus_mode == FOCUS_MODE_POMODORO


def test_toggling_off_the_active_mode_returns_to_monitoring(
    qt_app: QApplication,
) -> None:
    """Désactiver la bascule du mode déjà actif y revient (pas de 3e bouton "Libre" séparé)."""
    window = HomeWindow(focus_mode_provider=lambda: FOCUS_MODE_DEEP_WORK)
    window._navigate(SCREEN_MODULES)
    deep_work_toggle = _toggle_after_label(window, "Deep Work")
    assert deep_work_toggle.isChecked() is True

    deep_work_toggle.toggled.emit(False)

    assert window._focus_mode == FOCUS_MODE_MONITORING


# ─── Réglages (horaires de bureau, durées Pomodoro, fermeture auto popup) ──


def _settings_row_titled(window: HomeWindow, title: str) -> QWidget:
    """Trouve la ligne de réglage (titre + contrôle) dont le titre est `title`.

    Même raisonnement que `_toggle_after_label` : `build_settings_row` place
    le titre dans un `QVBoxLayout` imbriqué sans `QWidget` propre, donc son
    `parentWidget()` est directement la ligne entière (titre + description +
    contrôle), ce qui permet d'y chercher le(s) `QSpinBox` de CETTE ligne
    sans capter ceux des lignes voisines.
    """
    label = next(widget for widget in window.findChildren(QLabel) if widget.text() == title)
    row = label.parentWidget()
    assert row is not None
    return row


def test_editing_office_hours_calls_back_with_both_current_values(
    qt_app: QApplication,
) -> None:
    received: list[tuple[int, int]] = []
    window = HomeWindow(
        office_hours_provider=lambda: (9, 20),
        on_office_hours_changed=lambda start_h, end_h: received.append((start_h, end_h)),
    )
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    row = _settings_row_titled(window, "Horaires de bureau")
    start_spin, end_spin = row.findChildren(QSpinBox)

    start_spin.setValue(7)
    start_spin.editingFinished.emit()

    assert received == [(7, 20)]
    assert window._office_hours == (7, 20)


def test_editing_office_hours_to_an_invalid_combination_is_ignored(
    qt_app: QApplication,
) -> None:
    """start_h >= end_h (ex. pendant l'édition) ne relaie rien et ne change pas l'état."""
    received: list[tuple[int, int]] = []
    window = HomeWindow(
        office_hours_provider=lambda: (9, 20),
        on_office_hours_changed=lambda start_h, end_h: received.append((start_h, end_h)),
    )
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    row = _settings_row_titled(window, "Horaires de bureau")
    start_spin, _end_spin = row.findChildren(QSpinBox)

    start_spin.setValue(23)
    start_spin.editingFinished.emit()

    assert received == []
    assert window._office_hours == (9, 20)


def test_editing_pomodoro_durations_calls_back_with_all_three_current_values(
    qt_app: QApplication,
) -> None:
    received: list[tuple[int, int, int]] = []
    window = HomeWindow(
        pomodoro_durations_provider=lambda: (25, 5, 15),
        on_pomodoro_durations_changed=lambda work, short_break, long_break: received.append(
            (work, short_break, long_break)
        ),
    )
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    row = _settings_row_titled(window, "Durées Pomodoro")
    work_spin, short_break_spin, long_break_spin = row.findChildren(QSpinBox)

    work_spin.setValue(20)
    work_spin.editingFinished.emit()

    assert received == [(20, 5, 15)]
    assert window._pomodoro_durations == (20, 5, 15)


def test_editing_pomodoro_work_duration_below_5_minutes_is_rejected(
    qt_app: QApplication,
) -> None:
    """Retour de Gaston (2026-12-17) : le travail doit rester entre 5 et 60 min."""
    received: list[tuple[int, int, int]] = []
    window = HomeWindow(
        pomodoro_durations_provider=lambda: (25, 5, 15),
        on_pomodoro_durations_changed=lambda work, short_break, long_break: received.append(
            (work, short_break, long_break)
        ),
    )
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    row = _settings_row_titled(window, "Durées Pomodoro").parentWidget()
    assert row is not None
    work_spin, _short_break_spin, _long_break_spin = row.findChildren(QSpinBox)

    work_spin.setValue(3)
    work_spin.editingFinished.emit()

    assert received == []
    assert window._pomodoro_durations == (25, 5, 15)
    assert work_spin.value() == 25
    error_label = next(
        label
        for label in row.findChildren(QLabel)
        if "entre 5 et 60" in label.text() and not label.isHidden()
    )
    assert error_label.text() != ""


def test_editing_pomodoro_work_duration_above_60_minutes_is_rejected(
    qt_app: QApplication,
) -> None:
    window = HomeWindow(pomodoro_durations_provider=lambda: (25, 5, 15))
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    row = _settings_row_titled(window, "Durées Pomodoro")
    work_spin, _short_break_spin, _long_break_spin = row.findChildren(QSpinBox)

    work_spin.setValue(75)
    work_spin.editingFinished.emit()

    assert window._pomodoro_durations == (25, 5, 15)
    assert work_spin.value() == 25


def test_editing_pomodoro_break_longer_than_work_is_rejected(qt_app: QApplication) -> None:
    """Retour de Gaston (2026-12-17) : une pause ne peut pas dépasser le temps de travail."""
    window = HomeWindow(pomodoro_durations_provider=lambda: (25, 5, 15))
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    row = _settings_row_titled(window, "Durées Pomodoro")
    _work_spin, _short_break_spin, long_break_spin = row.findChildren(QSpinBox)

    long_break_spin.setValue(30)
    long_break_spin.editingFinished.emit()

    assert window._pomodoro_durations == (25, 5, 15)
    assert long_break_spin.value() == 15


def test_editing_pomodoro_cycles_calls_back_with_both_current_values(
    qt_app: QApplication,
) -> None:
    received: list[tuple[int, int]] = []
    window = HomeWindow(
        pomodoro_cycles_provider=lambda: (4, 1),
        on_pomodoro_cycles_changed=lambda sessions, cycles: received.append((sessions, cycles)),
    )
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    sessions_spin, cycles_spin = _settings_row_titled(window, "Cycles Pomodoro").findChildren(
        QSpinBox
    )
    assert (sessions_spin.value(), cycles_spin.value()) == (4, 1)

    cycles_spin.setValue(3)
    cycles_spin.editingFinished.emit()

    assert received == [(4, 3)]
    # Relues après la reconstruction de l'écran : la valeur ne revient pas en arrière.
    spins = _settings_row_titled(window, "Cycles Pomodoro").findChildren(QSpinBox)
    assert [spin.value() for spin in spins] == [4, 3]


def test_pomodoro_cycles_fields_refuse_out_of_range_values(qt_app: QApplication) -> None:
    """Mêmes bornes que `PomodoroTimer.set_cycles` : l'écran ne propose rien qu'il refuserait."""
    window = HomeWindow(pomodoro_cycles_provider=lambda: (4, 1))
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    for spin in _settings_row_titled(window, "Cycles Pomodoro").findChildren(QSpinBox):
        assert (spin.minimum(), spin.maximum()) == (1, POMODORO_MAX_COUNT)


def test_alert_threshold_shows_the_real_value(qt_app: QApplication) -> None:
    window = HomeWindow(alert_threshold_provider=lambda: "4 s")
    assert window._alert_threshold_label() == "4 s"


def test_scheduled_refreshes_are_merged_and_show_the_new_state(qt_app: QApplication) -> None:
    calls: list[None] = []
    mode = [FOCUS_MODE_POMODORO]

    def _summary() -> DailySummaryView:
        calls.append(None)
        return _CUSTOM_SUMMARY

    window = HomeWindow(summary_provider=_summary, focus_mode_provider=lambda: mode[0])
    calls.clear()
    mode[0] = FOCUS_MODE_MONITORING
    window.schedule_refresh()
    window.schedule_refresh()
    assert calls == []  # jamais pendant le traitement en cours

    qt_app.processEvents()

    assert len(calls) == 1
    assert window._focus_mode == FOCUS_MODE_MONITORING


@pytest.mark.parametrize(
    ("changes", "title", "hint"),
    [
        ({"pomodoro_phase": "idle"}, "Pomodoro inactif", "Choisis"),
        ({"pomodoro_phase": "work"}, "Pomodoro · session 2 sur 8", "Pause dans"),
        ({"pomodoro_phase": "long_break"}, "Pomodoro · session 2 sur 8", "Reprise dans"),
        (
            {"pomodoro_phase": "work", "pomodoro_cycle": 1, "pomodoro_cycles": 3},
            "Pomodoro · session 2 sur 8",
            "cycle 1 sur 3",
        ),
        ({"pomodoro_phase": "finished"}, "Pomodoro terminé", "nouveau cycle ou arrêt"),
    ],
)
def test_home_card_describes_every_pomodoro_state(
    changes: dict[str, Any], title: str, hint: str
) -> None:
    summary = dataclasses.replace(_CUSTOM_SUMMARY, **changes)
    payload = cast(dict[str, str], build_home_payload(summary, LIGHT)["summary"])
    assert payload["pomodoroTitle"] == title
    assert hint in payload["pomodoroHint"]


def test_editing_popup_auto_close_calls_back_with_the_new_value(
    qt_app: QApplication,
) -> None:
    received: list[int] = []
    window = HomeWindow(
        popup_auto_close_provider=lambda: 20,
        on_popup_auto_close_changed=received.append,
    )
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    row = _settings_row_titled(window, "Fermeture automatique du popup")
    (spin_box,) = row.findChildren(QSpinBox)

    spin_box.setValue(45)
    spin_box.editingFinished.emit()

    assert received == [45]
    assert window._popup_auto_close_s == 45


def test_end_of_day_summary_toggle_reflects_the_provider(qt_app: QApplication) -> None:
    window = HomeWindow(end_of_day_summary_enabled_provider=lambda: False)
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    row = _settings_row_titled(window, "Résumé de fin de journée")
    (toggle,) = row.findChildren(ToggleSwitch)
    assert toggle.isChecked() is False


def test_toggling_end_of_day_summary_calls_the_callback(qt_app: QApplication) -> None:
    received: list[bool] = []
    window = HomeWindow(
        end_of_day_summary_enabled_provider=lambda: True,
        on_end_of_day_summary_toggled=received.append,
    )
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    row = _settings_row_titled(window, "Résumé de fin de journée")
    (toggle,) = row.findChildren(ToggleSwitch)

    toggle.toggled.emit(False)

    assert received == [False]
    assert window._end_of_day_summary_enabled is False


def test_end_of_day_summary_row_shows_the_configured_office_hours_end_hour(
    qt_app: QApplication,
) -> None:
    """Reflète le vrai réglage d'horaires de bureau, pas une heure de fin figée."""
    window = HomeWindow(office_hours_provider=lambda: (9, 18))
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    row = _settings_row_titled(window, "Résumé de fin de journée")
    description = next(
        widget.text() for widget in row.findChildren(QLabel) if "18h" in widget.text()
    )
    assert "18h" in description


def test_break_reminder_toggle_reflects_the_provider(qt_app: QApplication) -> None:
    window = HomeWindow(break_reminder_enabled_provider=lambda: False)
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    row = _settings_row_titled(window, "Rappel de pause")
    (toggle,) = row.findChildren(ToggleSwitch)
    assert toggle.isChecked() is False


def test_toggling_break_reminder_calls_the_callback(qt_app: QApplication) -> None:
    received: list[bool] = []
    window = HomeWindow(
        break_reminder_enabled_provider=lambda: True,
        on_break_reminder_toggled=received.append,
    )
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    row = _settings_row_titled(window, "Rappel de pause")
    (toggle,) = row.findChildren(ToggleSwitch)

    toggle.toggled.emit(False)

    assert received == [False]
    assert window._break_reminder_enabled is False


# ─── Forçage manuel de la surveillance ──────────────────────────────────────


def test_surveillance_override_toggles_reflect_the_provider(qt_app: QApplication) -> None:
    window = HomeWindow(surveillance_override_provider=lambda: SURVEILLANCE_OVERRIDE_FORCED_ACTIVE)
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    active_toggle = _toggle_after_label(window, "Forcer active")
    inactive_toggle = _toggle_after_label(window, "Forcer inactive")
    assert active_toggle.isChecked() is True
    assert inactive_toggle.isChecked() is False


def test_enabling_forced_active_calls_the_callback(qt_app: QApplication) -> None:
    received: list[str] = []
    window = HomeWindow(
        surveillance_override_provider=lambda: SURVEILLANCE_OVERRIDE_AUTO,
        on_surveillance_override_changed=received.append,
    )
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    active_toggle = _toggle_after_label(window, "Forcer active")

    active_toggle.toggled.emit(True)

    assert received == [SURVEILLANCE_OVERRIDE_FORCED_ACTIVE]
    assert window._surveillance_override == SURVEILLANCE_OVERRIDE_FORCED_ACTIVE


def test_disabling_the_active_override_returns_to_automatic(qt_app: QApplication) -> None:
    """Désactiver la bascule du forçage déjà actif y revient (pas de 3e bouton "Auto" séparé)."""
    received: list[str] = []
    window = HomeWindow(
        surveillance_override_provider=lambda: SURVEILLANCE_OVERRIDE_FORCED_INACTIVE,
        on_surveillance_override_changed=received.append,
    )
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    inactive_toggle = _toggle_after_label(window, "Forcer inactive")

    inactive_toggle.toggled.emit(False)

    assert received == [SURVEILLANCE_OVERRIDE_AUTO]
    assert window._surveillance_override == SURVEILLANCE_OVERRIDE_AUTO


def test_the_focus_guard_tile_toggle_pauses_focus_guard(qt_app: QApplication) -> None:
    """L'interrupteur de la tuile basculait à l'écran sans rien arrêter."""
    toggled: list[bool] = []
    window = HomeWindow(on_focus_guard_running_toggled=toggled.append)
    qml_widget = window.findChild(AccueilQmlWidget)
    assert qml_widget is not None
    root = qml_widget.rootObject()
    assert root is not None

    getattr(root, "moduleToggled").emit("focus_guard", False)
    qt_app.processEvents()

    assert toggled == [False]


@pytest.mark.parametrize(
    ("running", "override", "expected"),
    [
        (True, "auto", "Temps compté · alertes dès 8h"),
        (True, "forced_inactive", "Surveillance en pause"),
        (False, "auto", "Surveillance en pause"),
    ],
)
def test_sidebar_says_whether_time_still_counts_without_alerts(
    qt_app: QApplication, running: bool, override: str, expected: str
) -> None:
    del qt_app
    window = HomeWindow(
        surveillance_active_provider=lambda: False,
        focus_guard_running_provider=lambda: running,
        surveillance_override_provider=lambda: override,
        office_hours_provider=lambda: (8, 18),
    )
    sidebar = window.findChild(SidebarQmlWidget)
    assert sidebar is not None
    root = sidebar.rootObject()
    assert root is not None

    assert root.property("surveillanceLabel") == expected


@pytest.mark.parametrize(
    ("mode", "expected"),
    [("monitoring", "8h–18h"), ("pomodoro", "Pomodoro"), ("deep_work", "Deep Work")],
)
def test_active_surveillance_names_the_period_it_really_covers(
    qt_app: QApplication, mode: str, expected: str
) -> None:
    del qt_app
    window = HomeWindow(
        surveillance_active_provider=lambda: True,
        office_hours_provider=lambda: (8, 18),
        focus_mode_provider=lambda: mode,
    )
    sidebar = window.findChild(SidebarQmlWidget)
    assert sidebar is not None
    root = sidebar.rootObject()
    assert root is not None

    assert root.property("surveillanceLabel") == f"Surveillance active · {expected}"


# ─── « Toujours du travail » (détail Focus Guard) ───────────────────────────


def test_work_list_shows_each_item_and_removes_only_the_clicked_one(qt_app: QApplication) -> None:
    del qt_app
    removed: list[str] = []
    window = HomeWindow(
        work_list_provider=lambda: ("Cours de maths - YouTube", "discord"),
        on_work_item_removed=removed.append,
    )
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)

    buttons = _settings_row_titled(window, "discord").findChildren(QPushButton)
    assert [button.text() for button in buttons] == ["Retirer"]
    buttons[0].click()

    assert removed == ["discord"]


def test_empty_work_list_only_explains_the_button(qt_app: QApplication) -> None:
    del qt_app
    window = HomeWindow()
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)

    assert _settings_row_titled(window, "Pages et applis de travail") is not None
    assert "Retirer" not in [button.text() for button in window.findChildren(QPushButton)]


def test_a_very_long_page_title_is_cut_but_removed_entirely(qt_app: QApplication) -> None:
    del qt_app
    title = "Cours " + "très " * 100 + "long - YouTube"
    removed: list[str] = []
    window = HomeWindow(work_list_provider=lambda: (title,), on_work_item_removed=removed.append)
    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
    button = next(b for b in window.findChildren(QPushButton) if b.text() == "Retirer")

    shown = next(
        label.text() for label in window.findChildren(QLabel) if label.text().startswith("Cours ")
    )
    button.click()

    assert shown.endswith("…")
    assert removed == [title]


def test_work_list_section_is_translated(qt_app: QApplication) -> None:
    del qt_app
    translator.set_language("en")
    try:
        window = HomeWindow(work_list_provider=lambda: ("discord",))
        window._navigate(SCREEN_FOCUS_GUARD_DETAIL)
        texts = [label.text() for label in window.findChildren(QLabel)]
        buttons = [button.text() for button in window.findChildren(QPushButton)]
    finally:
        translator.set_language(DEFAULT_LANGUAGE)

    assert "Pages et applis de travail" not in texts
    assert "Retirer" not in buttons


# ─── Reconstruction sans flash (retour de Gaston, 2026-12-24) ────────────────


class _WindowSpy(QObject):
    """Note les fenêtres de premier niveau qui s'affichent."""

    def __init__(self) -> None:
        super().__init__()
        self.shown: list[str] = []

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show and isinstance(watched, QWidget) and watched.isWindow():
            self.shown.append(type(watched).__name__)
        return False


@pytest.fixture
def shown_window(qt_app: QApplication) -> Iterator[HomeWindow]:
    """Fenêtre affichée pour Qt, mais jamais à l'écran."""
    window = HomeWindow()
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()
    qt_app.processEvents()
    yield window
    window.hide()


def test_two_rebuilds_in_a_row_never_open_a_second_window(
    qt_app: QApplication, shown_window: HomeWindow
) -> None:
    """Le contenu retiré avant d'être affiché s'ouvrait seul, avec un cadre « python »."""
    spy = _WindowSpy()
    qt_app.installEventFilter(spy)
    try:
        shown_window._rebuild()
        shown_window._rebuild()
        qt_app.processEvents()
    finally:
        qt_app.removeEventFilter(spy)

    assert spy.shown == []


def test_the_new_content_is_visible_as_soon_as_it_is_rebuilt(shown_window: HomeWindow) -> None:
    """Affiché plus tard, il laissait voir le fond nu de la fenêtre pendant un instant."""
    shown_window._rebuild()

    assert shown_window.centralWidget().isVisible()
