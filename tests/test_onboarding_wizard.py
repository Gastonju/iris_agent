"""Tests de `shared/launcher/onboarding_wizard.py` (marqueur, navigation QML, fermeture)."""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QPointF, Qt
from PySide6.QtGui import QColor
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from modules.focus_guard.constants import WORK_HOURS_END_H, WORK_HOURS_START_H
from shared import app_autostart
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import (
    ENABLED_BY_DEFAULT,
    ConsentFeature,
    ConsentStatus,
)
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher import onboarding_wizard
from shared.launcher.ai_uses import AI_USES
from shared.launcher.module_catalog import (
    ARTICLE_READER_KEY,
    AUTONOMOUS_ACTIONS_KEY,
    EMAIL_COACH_KEY,
    FINANCE_TRACKER_KEY,
    PORTFOLIO_KEY,
    TUTOR_KEY,
    WRITING_COACH_KEY,
    build_catalog,
)
from shared.launcher.onboarding_wizard import (
    AI_STEP,
    OnboardingWizard,
    _build_modules_payload,
    first_step_to_show,
    has_seen_onboarding,
    mark_onboarding_seen,
)
from shared.ui_theme.theme import theme_manager


class TestOnboardingMarker:
    def test_absent_marker_means_not_seen(self, tmp_path: Path) -> None:
        assert has_seen_onboarding(marker_path=tmp_path / "marker") is False

    def test_marking_seen_creates_the_marker_file(self, tmp_path: Path) -> None:
        marker_path = tmp_path / "marker"

        mark_onboarding_seen(marker_path=marker_path)

        assert marker_path.exists()
        assert has_seen_onboarding(marker_path=marker_path) is True


_QML_DIR = Path(onboarding_wizard.__file__).parent / "qml"
_TRANSLATED = re.compile(r'Tr\.translate(?:Format)?\(\s*"([^"]+)"')
# Une longue phrase est écrite en morceaux : "début " + "fin".
_CUT_TEXT = re.compile(r'"\s*\+\s*"')
# Demandés là où ils servent : « Plug-ins », la connexion à la banque, le réglage « Hi Iris ».
_ASKED_ELSEWHERE = frozenset(
    {
        ConsentFeature.LINKED_APP_COMPANIES,
        ConsentFeature.LINKED_APP_PORTFOLIO_SHARES,
        ConsentFeature.BANK_CONNECTION,
        ConsentFeature.HANDS_FREE_MICROPHONE,
    }
)
_EVERY_MODULE = frozenset(
    {
        WRITING_COACH_KEY,
        EMAIL_COACH_KEY,
        ARTICLE_READER_KEY,
        TUTOR_KEY,
        PORTFOLIO_KEY,
        AUTONOMOUS_ACTIONS_KEY,
        FINANCE_TRACKER_KEY,
    }
)


@pytest.fixture(autouse=True)
def _every_module(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mêmes modules sur les trois systèmes : certains n'existent que sous Windows."""
    monkeypatch.setattr(onboarding_wizard, "supported_modules", lambda: _EVERY_MODULE)


class TestFirstStep:
    """Quand montrer la présentation, et par quel écran commencer."""

    @pytest.fixture
    def show(self, tmp_path: Path) -> Callable[[], int | None]:
        return lambda: first_step_to_show(
            marker_path=tmp_path / "marker", db_path=tmp_path / "iris_memory.db"
        )

    def test_the_very_first_launch_shows_everything(self, show: Callable[[], int | None]) -> None:
        assert show() == 0

    def test_a_new_ai_use_is_asked_once_after_an_update(
        self, show: Callable[[], int | None], tmp_path: Path
    ) -> None:
        mark_onboarding_seen(marker_path=tmp_path / "marker")
        assert show() == AI_STEP

        for feature in ConsentFeature:
            _consents(tmp_path).set_consent(feature, granted=False)
        assert show() is None

    def test_nothing_is_asked_for_a_module_this_system_does_not_have(
        self,
        show: Callable[[], int | None],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(onboarding_wizard, "supported_modules", frozenset)
        mark_onboarding_seen(marker_path=tmp_path / "marker")
        assert show() is None


def _consents(folder: Path) -> ConsentManager:
    return ConsentManager(SqliteConsentRepository(folder / "iris_memory.db"))


class TestModulesPayload:
    """`_build_modules_payload()` reste la seule source pour l'écran "Les modules"."""

    def test_flat_list_has_every_catalog_module_indexed_in_order(self) -> None:
        payload = _build_modules_payload()

        flat_modules = payload["modules"]
        assert isinstance(flat_modules, list)
        assert len(flat_modules) == 10
        assert [module["index"] for module in flat_modules] == list(range(10))

    @pytest.mark.parametrize(
        ("supported", "expected"),
        [
            (
                _EVERY_MODULE,
                [
                    "focus_guard",
                    "writing_coach",
                    "portfolio",
                    "email_coach",
                    "tutor",
                    "article_reader",
                    "finance_tracker",
                    "autonomous_actions",
                ],
            ),
            (frozenset(), ["focus_guard"]),
        ],
    )
    def test_only_the_modules_of_this_system_are_ready(
        self, monkeypatch: pytest.MonkeyPatch, supported: frozenset[str], expected: list[str]
    ) -> None:
        monkeypatch.setattr(onboarding_wizard, "supported_modules", lambda: supported)
        flat_modules = _build_modules_payload()["modules"]

        ready_keys = [module["key"] for module in flat_modules if module["ready"]]

        assert ready_keys == expected

    def test_groups_reference_the_same_module_dicts_as_the_flat_list(self) -> None:
        payload = _build_modules_payload()

        flat_modules = payload["modules"]
        grouped_modules = [module for group in payload["groups"] for module in group["modules"]]

        assert grouped_modules == flat_modules
        assert all(a is b for a, b in zip(grouped_modules, flat_modules, strict=True))


@pytest.fixture
def wizard(
    qt_app: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_autostart: dict[str, object],
) -> OnboardingWizard:
    """Présentation réelle, isolée (marqueur, consentements, autostart, animations)."""
    del qt_app, isolated_autostart
    monkeypatch.setattr(onboarding_wizard, "app_data_dir", lambda: tmp_path)
    # `ensure_autostart_default_on_first_run` (appelé par `OnboardingWizard.__init__`)
    # lit `app_autostart.app_data_dir` séparément du sien (voir `onboarding_wizard.app_data_dir`
    # ci-dessus) : jamais le vrai dossier de données, même marqueur dédié.
    monkeypatch.setattr(app_autostart, "app_data_dir", lambda: tmp_path)
    # Jamais le vrai réglage système "Effets d'animation" (`SystemParametersInfoW` sous
    # Windows) : les runners CI `windows-latest` l'ont désactivé par défaut, ce qui fait
    # échouer à coup sûr tout test qui suppose les animations activées par défaut — voir
    # `test_skips_the_entrance_animation_when_the_system_disables_it` pour le cas `False`,
    # testé séparément avec son propre `OnboardingWizard`.
    monkeypatch.setattr(onboarding_wizard, "animations_enabled", lambda: True)
    return OnboardingWizard(
        db_path=tmp_path / "iris_memory.db",
        office_hours=(WORK_HOURS_START_H, WORK_HOURS_END_H),
    )


@pytest.fixture
def root(wizard: OnboardingWizard) -> QQuickItem:
    """Racine QML de la présentation (`shared/launcher/qml/Onboarding.qml`)."""
    item = wizard._quick_widget.rootObject()
    assert item is not None
    return item


@pytest.fixture
def answered(wizard: OnboardingWizard) -> None:
    """Toutes les questions sur l'IA ont une réponse : la visite peut aller au bout."""
    for use in AI_USES:
        wizard._consent_bridge.answer(use.feature.value, True)


class TestShell:
    def test_window_has_the_expected_fixed_size(self, wizard: OnboardingWizard) -> None:
        assert wizard.size().width() == onboarding_wizard.WIZARD_WIDTH
        assert wizard.size().height() == onboarding_wizard.WIZARD_HEIGHT

    def test_starts_on_the_first_of_four_steps(self, root: QQuickItem) -> None:
        assert root.property("currentStep") == 0
        assert root.property("stepCount") == 4


class TestNavigation:
    def test_primary_action_advances_a_step(self, root: QQuickItem) -> None:
        getattr(root, "primaryAction")()

        assert root.property("currentStep") == 1

    def test_go_previous_never_goes_before_the_first_step(self, root: QQuickItem) -> None:
        getattr(root, "goPrevious")()

        assert root.property("currentStep") == 0

    def test_go_to_step_never_goes_past_the_last_step(
        self, answered: None, root: QQuickItem
    ) -> None:
        getattr(root, "goToStep")(99)

        assert root.property("currentStep") == 3

    def test_go_to_step_never_goes_before_the_first_step(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(-5)

        assert root.property("currentStep") == 0

    def test_going_back_then_forward_restores_the_previous_step(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(2)
        getattr(root, "goPrevious")()

        assert root.property("currentStep") == 1

    def test_primary_action_on_an_intermediate_step_does_not_emit_finished(
        self, root: QQuickItem
    ) -> None:
        calls: list[int] = []
        getattr(root, "finished").connect(lambda: calls.append(1))
        getattr(root, "goToStep")(1)

        getattr(root, "primaryAction")()

        assert calls == []
        assert root.property("currentStep") == 2

    def test_primary_action_on_the_last_step_emits_finished_without_advancing(
        self, answered: None, root: QQuickItem
    ) -> None:
        calls: list[int] = []
        getattr(root, "goToStep")(3)
        getattr(root, "finished").connect(lambda: calls.append(1))

        getattr(root, "primaryAction")()

        assert len(calls) == 1
        assert root.property("currentStep") == 3


class TestLanguage:
    """`apply_language` reconstruit tout le QML, seul moyen de relire les traductions."""

    @pytest.fixture(autouse=True)
    def _reset_language(self) -> Iterator[None]:
        yield
        translator.set_language(DEFAULT_LANGUAGE)

    def test_switching_language_updates_the_translator(self, wizard: OnboardingWizard) -> None:
        wizard.apply_language("en")

        assert translator.language == "en"

    def test_switching_to_an_unsupported_language_is_ignored(
        self, wizard: OnboardingWizard
    ) -> None:
        wizard.apply_language("xx")

        assert translator.language == DEFAULT_LANGUAGE

    def test_switching_language_rebuilds_the_qml_root(self, wizard: OnboardingWizard) -> None:
        original_root = wizard._quick_widget.rootObject()

        wizard.apply_language("en")

        assert wizard._quick_widget.rootObject() is not original_root

    def test_switching_language_preserves_the_current_step(self, wizard: OnboardingWizard) -> None:
        original_root = wizard._quick_widget.rootObject()
        assert original_root is not None
        original_root.setProperty("currentStep", 2)

        wizard.apply_language("en")

        new_root = wizard._quick_widget.rootObject()
        assert new_root is not None
        assert new_root.property("currentStep") == 2


def _find_discover_screen(root: QQuickItem) -> QObject:
    """Instance chargée par le `Loader` de l'écran "Découvrir" (étape 0)."""
    item = root.findChild(QObject, "onboardingDiscoverScreen")
    assert item is not None
    return item


class TestDiscoverScreen:
    def test_loads_on_the_first_step_with_animations_enabled_by_default(
        self, root: QQuickItem
    ) -> None:
        screen = _find_discover_screen(root)

        assert screen.property("animationsEnabled") is True

    def test_is_not_loaded_once_navigated_away_from_the_first_step(self, root: QQuickItem) -> None:
        """Le `Loader` ne garde qu'une scène à la fois (passation, section "Technique").

        `screen.parentItem()` plutôt que `findChild(...) is None` juste
        après : le `Loader` détache l'ancien élément tout de suite, mais ne
        le détruit (`deleteLater`) qu'au prochain passage de la boucle
        d'évènements — l'objet Python reste donc momentanément vivant et
        retrouvable, sans être affiché pour autant.
        """
        screen = _find_discover_screen(root)

        getattr(root, "goToStep")(1)

        assert screen.parentItem() is None

    def test_skips_the_entrance_animation_when_the_system_disables_it(
        self,
        qt_app: QApplication,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        isolated_autostart: dict[str, object],
    ) -> None:
        del qt_app, isolated_autostart
        monkeypatch.setattr(onboarding_wizard, "app_data_dir", lambda: tmp_path)
        monkeypatch.setattr(app_autostart, "app_data_dir", lambda: tmp_path)
        monkeypatch.setattr(onboarding_wizard, "animations_enabled", lambda: False)

        wizard = OnboardingWizard(
            db_path=tmp_path / "iris_memory.db",
            office_hours=(WORK_HOURS_START_H, WORK_HOURS_END_H),
        )
        wizard_root = wizard._quick_widget.rootObject()
        assert wizard_root is not None
        screen = _find_discover_screen(wizard_root)

        assert screen.property("animationsEnabled") is False
        assert screen.property("clock") == screen.property("endClock")


@pytest.mark.parametrize(("supported", "shown"), [({"tutor"}, True), (set(), False)])
def test_the_welcome_screen_only_promises_what_works_here(
    qt_app: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_autostart: dict[str, object],
    supported: set[str],
    shown: bool,
) -> None:
    """L'écran ne parlait que de Focus Guard (retour de Gaston, 2026-12-25)."""
    del qt_app, isolated_autostart
    monkeypatch.setattr(onboarding_wizard, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(app_autostart, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(onboarding_wizard, "supported_modules", lambda: supported)
    wizard = OnboardingWizard(db_path=tmp_path / "iris_memory.db", office_hours=(9, 20))
    root = wizard._quick_widget.rootObject()
    assert root is not None

    lines = _find_discover_screen(root).property("lines").toVariant()

    titles = [line["title"] for line in lines]
    assert ("Il t'aide là où tu travailles" in titles) is shown
    assert titles[0] == "Il veille sur ta concentration"
    assert "Il garde tes échéances en vue" in titles


def _find_modules_screen(root: QQuickItem) -> QObject:
    """Instance chargée par le `Loader` de l'écran "Les modules" (étape 1)."""
    item = root.findChild(QObject, "onboardingModulesScreen")
    assert item is not None
    return item


class TestModulesScreen:
    def test_is_not_loaded_on_the_first_step(self, root: QQuickItem) -> None:
        assert root.findChild(QObject, "onboardingModulesScreen") is None

    def test_loads_on_the_second_step_with_the_first_module_selected(
        self, root: QQuickItem
    ) -> None:
        getattr(root, "goToStep")(1)

        screen = _find_modules_screen(root)
        assert screen.property("selectedIndex") == 0

    def test_select_module_updates_the_selected_index(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(1)
        screen = _find_modules_screen(root)

        getattr(screen, "selectModule")(3)

        assert screen.property("selectedIndex") == 3

    def test_advance_selection_moves_to_the_next_module(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(1)
        screen = _find_modules_screen(root)

        getattr(screen, "advanceSelection")()

        assert screen.property("selectedIndex") == 1

    def test_advance_selection_wraps_around_after_the_last_module(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(1)
        screen = _find_modules_screen(root)
        getattr(screen, "selectModule")(max(_SCENE_OBJECT_NAME_BY_INDEX))

        getattr(screen, "advanceSelection")()

        assert screen.property("selectedIndex") == 0

    def test_a_chosen_module_gets_its_full_time(self, root: QQuickItem) -> None:
        """Le compte à rebours du module d'avant coupait son animation."""
        getattr(root, "goToStep")(1)
        screen = _find_modules_screen(root)
        timer = screen.findChild(QObject, "advanceTimer")
        assert timer is not None
        timer.setProperty("running", False)

        getattr(screen, "selectModule")(3)

        assert timer.property("running") is True

    def test_current_reflects_the_selected_module(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(1)
        screen = _find_modules_screen(root)

        getattr(screen, "selectModule")(0)

        current = screen.property("current")
        assert current["key"] == "focus_guard"
        assert current["ready"] is True


_SCENE_OBJECT_NAME_BY_INDEX = {
    0: "focusGuardScene",
    1: "writingCoachScene",
    2: "portfolioScene",
    3: "emailCoachScene",
    4: "tutorScene",
    5: "articleReaderScene",
    6: "financeTrackerScene",
    7: "autonomousActionsScene",
    8: "meetingPrepScene",
    9: "callAssistantScene",
}


def test_every_text_of_the_presentation_exists_in_english() -> None:
    """Une phrase oubliée s'afficherait en français au milieu de l'anglais."""
    shown = {
        text
        for screen in _QML_DIR.glob("*.qml")
        if screen.name.endswith("Scene.qml") or screen.name.startswith("Onboarding")
        for text in _TRANSLATED.findall(_CUT_TEXT.sub("", screen.read_text(encoding="utf-8")))
    }
    shown |= {
        text
        for section in build_catalog(_EVERY_MODULE)
        for module in section.modules
        for text in (module.tagline, module.long_description)
    }

    assert len(shown) > 100
    assert sorted(shown - set(_EN_TRANSLATIONS)) == []


class TestModuleScenes:
    """Chaque module du catalogue a sa propre scène (passation, "Terminé quand")."""

    @pytest.mark.parametrize(("index", "object_name"), sorted(_SCENE_OBJECT_NAME_BY_INDEX.items()))
    def test_module_loads_its_own_scene(
        self, root: QQuickItem, index: int, object_name: str
    ) -> None:
        getattr(root, "goToStep")(1)
        screen = _find_modules_screen(root)

        getattr(screen, "selectModule")(index)

        assert screen.findChild(QObject, object_name) is not None

    def test_selecting_a_module_unloads_the_previous_scene(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(1)
        screen = _find_modules_screen(root)
        getattr(screen, "selectModule")(0)
        previous_scene = screen.findChild(QObject, "focusGuardScene")
        assert previous_scene is not None

        getattr(screen, "selectModule")(1)

        assert previous_scene.parentItem() is None

    def test_portfolio_shows_the_figures_it_draws_and_what_speaks_against_them(
        self, root: QQuickItem
    ) -> None:
        """Les pourcentages écrits sont ceux des barres, et les arguments contre sont là."""
        getattr(root, "goToStep")(1)
        screen = _find_modules_screen(root)
        getattr(screen, "selectModule")(2)
        scene = screen.findChild(QObject, "portfolioScene")
        assert scene is not None

        sales, prices = (scene.property(name).toVariant() for name in ("sales", "prices"))
        said = _said(scene)
        assert f"+{sales[-1] / sales[0] - 1:.0%}".replace("%", " % en un an") in said
        fall = 1 - prices[-1] / max(prices)
        assert f"−{fall:.0%}".replace("%", " % depuis son plus haut") in said
        assert {"Exemple fictif", "Les arguments contre"} <= said
        assert "Et le risque de ton portefeuille, les tendances, l'actualité et l'économie." in said

    def test_finance_says_in_red_by_how_much_a_budget_is_exceeded(self, root: QQuickItem) -> None:
        """Comme le module. « Dépassé de 18 € » se lisait aussi « un budget de 18 € »."""
        getattr(root, "goToStep")(1)
        screen = _find_modules_screen(root)
        getattr(screen, "selectModule")(6)
        items = _shown_items(_visible_item(screen, "financeTrackerScene"))

        colors = {str(item.property("text")): item.property("color") for item in items}
        assert "Sorties : 18 € de plus que ton budget." in colors
        assert colors["118 € sur 100 €"] == QColor(theme_manager.current.red)


def _said(parent: QObject) -> set[str]:
    """Tous les textes affichés sous `parent`."""
    return {
        str(text) for item in parent.findChildren(QQuickItem) if (text := item.property("text"))
    }


def _shown_items(parent: QQuickItem) -> Iterator[QQuickItem]:
    """Ce qui est affiché sous `parent`. `findChild` ne voit pas les lignes d'un `Repeater`."""
    waiting = [parent]
    while waiting:
        item = waiting.pop()
        yield item
        waiting += item.childItems()


def _visible_item(parent: QQuickItem, name: str) -> QQuickItem:
    """L'élément affiché qui porte ce nom."""
    for item in _shown_items(parent):
        if item.objectName() == name:
            return item
    raise AssertionError(f"{name} introuvable")


def _find_use(root: QQuickItem, feature: ConsentFeature) -> QQuickItem:
    """Ligne d'un module à l'écran « L'IA »."""
    return _visible_item(root, f"aiUse_{feature.value}")


def _click(wizard: OnboardingWizard, item: QQuickItem) -> None:
    """Vrai clic de souris au milieu de `item`."""
    wizard.show()
    # Les lignes ne prennent leur place qu'au premier affichage.
    QApplication.processEvents()
    middle = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    QTest.mouseClick(
        wizard._quick_widget, Qt.MouseButton.LeftButton, pos=middle.toPoint(), delay=20
    )


def _answer(wizard: OnboardingWizard, feature: ConsentFeature, name: str) -> None:
    """Répond « yes » ou « no » à une question, amenée à l'écran comme avec la touche Tab."""
    root = wizard._quick_widget.rootObject()
    assert root is not None
    choice = _visible_item(_find_use(root, feature), name)
    wizard.show()
    wizard.activateWindow()
    wizard._quick_widget.setFocus()
    choice.forceActiveFocus()
    _click(wizard, choice)


def _settle() -> None:
    """Laisse les lignes prendre leur hauteur, puis la liste défiler."""
    for _ in range(4):
        QApplication.processEvents()


def _is_in_view(root: QQuickItem, line: QQuickItem) -> bool:
    """La question est tout entière dans la partie visible de la liste."""
    view = _visible_item(root, "aiUses")
    top = line.mapToItem(view, QPointF()).y()
    return top >= 0 and top + line.height() <= view.height()


class TestAiScreen:
    """Écran 3 : l'accord pour l'IA, demandé une fois pour tous les modules."""

    @pytest.fixture(autouse=True)
    def _on_the_ai_screen(self, root: QQuickItem, monkeypatch: pytest.MonkeyPatch) -> None:
        # Sans animation : une question est à sa place dès qu'elle est demandée.
        monkeypatch.setattr(onboarding_wizard, "animations_enabled", lambda: False)
        root.setProperty("animationsEnabled", False)
        getattr(root, "goToStep")(AI_STEP)

    @pytest.fixture
    def _too_small(self, wizard: OnboardingWizard) -> None:
        """La liste ne tient pas : un module de plus, ou des lettres plus larges."""
        wizard.setFixedSize(wizard.width(), 420)
        wizard.show()
        _settle()

    @pytest.mark.usefixtures("_too_small")
    def test_each_question_comes_into_view_when_the_list_is_too_long(
        self, wizard: OnboardingWizard, root: QQuickItem
    ) -> None:
        """Une question cachée laisserait « Continuer » éteint, sans dire pourquoi."""
        button = _visible_item(root, "primaryButton")
        asked = [one.feature for one in AI_USES if one.feature not in ENABLED_BY_DEFAULT]
        last = _find_use(root, asked[-1])
        assert len(asked) > 2 and not _is_in_view(root, last)
        for feature in asked:
            _settle()
            line = _find_use(root, feature)
            assert _is_in_view(root, line) and not button.isEnabled()
            _click(wizard, _visible_item(line, "no"))
            assert line.property("answer") == "no"
        assert button.isEnabled()

    @pytest.mark.usefixtures("_too_small")
    def test_a_new_question_is_in_view_at_once(self, wizard: OnboardingWizard) -> None:
        """Après une mise à jour, seule la dernière question est sans réponse."""
        for one in AI_USES[:-1]:
            wizard._consent_bridge.answer(one.feature.value, True)
        wizard.apply_language(DEFAULT_LANGUAGE)
        _settle()
        root = wizard._quick_widget.rootObject()
        assert root is not None
        assert _is_in_view(root, _find_use(root, AI_USES[-1].feature))
        assert not _is_in_view(root, _find_use(root, AI_USES[0].feature))

    @pytest.mark.usefixtures("_too_small")
    def test_the_tab_key_never_goes_to_a_hidden_question(
        self, wizard: OnboardingWizard, root: QQuickItem
    ) -> None:
        wizard.activateWindow()
        wizard._quick_widget.setFocus()
        lines = [_find_use(root, one.feature) for one in AI_USES]
        choices = {one: [_visible_item(one, "yes"), _visible_item(one, "no")] for one in lines}
        reached = []
        for _ in range(3 * len(lines)):
            QTest.keyClick(wizard._quick_widget, Qt.Key.Key_Tab)
            _settle()
            for line, buttons in choices.items():
                if any(button.hasActiveFocus() for button in buttons):
                    assert _is_in_view(root, line)
                    reached.append(line)
        assert set(reached) == set(lines)

    def test_every_module_that_uses_the_ai_is_listed(self, wizard: OnboardingWizard) -> None:
        shown = wizard._consent_bridge.aiUses()
        names = ["Focus Guard", "Writing Coach", "Tutor", "Article Reader", "Autonomous Actions"]
        assert [use["name"] for use in shown] == names
        assert all(use["sends"] and use["icon"] for use in shown)

    def test_every_consent_has_its_line(self) -> None:
        """Un module qui envoie des données sans le dire ici serait un oubli grave."""
        shown = {use.feature for use in AI_USES}
        assert shown == set(ConsentFeature) - _ASKED_ELSEWHERE
        # Personne n'y a répondu : elles restent refusées.
        assert _ASKED_ELSEWHERE.isdisjoint(ENABLED_BY_DEFAULT)

    def test_only_what_is_on_by_default_has_an_answer(self, root: QQuickItem) -> None:
        focus = _find_use(root, ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION)
        assert focus.property("answer") == "yes"
        assert _find_use(root, ConsentFeature.CLOUD_WRITING).property("answer") == ""

    def test_the_visit_stops_until_there_is_an_answer(
        self, wizard: OnboardingWizard, root: QQuickItem
    ) -> None:
        button = _visible_item(root, "primaryButton")
        assert not button.isEnabled()
        getattr(root, "goToStep")(3)
        assert root.property("currentStep") == AI_STEP
        getattr(root, "goPrevious")()
        assert root.property("currentStep") == 1
        assert button.isEnabled()

        getattr(root, "goToStep")(AI_STEP)
        for feature in (
            ConsentFeature.CLOUD_WRITING,
            ConsentFeature.CLOUD_TUTORING,
            ConsentFeature.CLOUD_ACTIONS,
        ):
            _answer(wizard, feature, "no")
            assert not button.isEnabled()
        _answer(wizard, ConsentFeature.CLOUD_READING, "yes")
        assert button.isEnabled()
        _click(wizard, button)
        assert root.property("currentStep") == 3

    @pytest.mark.parametrize("feature", [use.feature for use in AI_USES])
    @pytest.mark.parametrize("granted", [True, False])
    def test_a_click_saves_the_answer_of_that_module_only(
        self,
        wizard: OnboardingWizard,
        root: QQuickItem,
        tmp_path: Path,
        feature: ConsentFeature,
        granted: bool,
    ) -> None:
        _answer(wizard, feature, "yes" if granted else "no")
        assert _find_use(root, feature).property("answer") == ("yes" if granted else "no")

        saved = _consents(tmp_path)
        assert saved.is_granted(feature) is granted
        others = set(ConsentFeature) - {feature}
        assert {saved.status(other) for other in others} == {ConsentStatus.UNDECIDED}

    def test_each_answer_is_announced_even_after_a_change_of_language(
        self, wizard: OnboardingWizard
    ) -> None:
        """Un module déjà en marche doit l'apprendre : lui seul peut arrêter ce qui est en route."""
        told: list[tuple[ConsentFeature, bool]] = []
        wizard.ai_consent_answered.connect(lambda *answer: told.append(answer))
        reading = ConsentFeature.CLOUD_READING
        _answer(wizard, reading, "no")
        assert told == [(reading, False)]

        try:
            wizard.apply_language("en")
            _answer(wizard, reading, "yes")
        finally:
            translator.set_language(DEFAULT_LANGUAGE)
        assert told == [(reading, False), (reading, True)]

    def test_an_earlier_refusal_is_shown_when_coming_back(
        self, answered: None, wizard: OnboardingWizard, root: QQuickItem
    ) -> None:
        wizard._consent_bridge.answer(ConsentFeature.CLOUD_WRITING.value, False)
        getattr(root, "goToStep")(3)
        getattr(root, "goToStep")(AI_STEP)

        assert _find_use(root, ConsentFeature.CLOUD_WRITING).property("answer") == "no"
        focus = _find_use(root, ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION)
        assert focus.property("answer") == "yes"

    def test_closing_without_an_answer_means_no(
        self, wizard: OnboardingWizard, tmp_path: Path
    ) -> None:
        """Sinon Iris redemanderait à chaque lancement."""
        wizard.close()
        saved = _consents(tmp_path)
        assert saved.status(ConsentFeature.CLOUD_WRITING) is ConsentStatus.DECLINED
        focus = saved.status(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION)
        assert focus is ConsentStatus.UNDECIDED

    def test_every_text_exists_in_english(self, wizard: OnboardingWizard) -> None:
        in_french = [use["sends"] for use in wizard._consent_bridge.aiUses()]
        translator.set_language("en")
        try:
            in_english = [use["sends"] for use in wizard._consent_bridge.aiUses()]
        finally:
            translator.set_language(DEFAULT_LANGUAGE)
        assert set(in_french).isdisjoint(in_english)


def _find_ready_screen(root: QQuickItem) -> QObject:
    """Instance chargée par le `Loader` de l'écran "C'est prêt" (étape 3)."""
    item = root.findChild(QObject, "onboardingReadyScreen")
    assert item is not None
    return item


class TestReadyScreen:
    """Écran 4 : horaires, modules aidés par l'IA et interrupteur de démarrage."""

    @pytest.fixture(autouse=True)
    def _questions_answered(self, answered: None) -> None:
        """Sans réponse sur l'IA, cet écran ne s'ouvre pas."""

    def test_office_hours_come_from_the_constructor(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(3)
        screen = _find_ready_screen(root)

        assert screen.property("officeHoursStartH") == WORK_HOURS_START_H
        assert screen.property("officeHoursEndH") == WORK_HOURS_END_H

    @pytest.mark.parametrize(
        ("writing", "focus", "expected"),
        [
            (True, True, "L'IA (Groq) aide : Focus Guard, Writing Coach."),
            (False, True, "L'IA (Groq) aide : Focus Guard."),
            (False, False, "Tout reste sur ton PC, sans IA."),
        ],
    )
    def test_the_helped_modules_are_announced(
        self,
        wizard: OnboardingWizard,
        root: QQuickItem,
        writing: bool,
        focus: bool,
        expected: str,
    ) -> None:
        answer = wizard._consent_bridge.answer
        answer(ConsentFeature.CLOUD_TUTORING.value, False)
        answer(ConsentFeature.CLOUD_READING.value, False)
        answer(ConsentFeature.CLOUD_ACTIONS.value, False)
        answer(ConsentFeature.CLOUD_WRITING.value, writing)
        answer(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION.value, focus)
        getattr(root, "goToStep")(3)
        assert _find_ready_screen(root).property("aiLine") == expected

    @pytest.mark.skipif(
        sys.platform == "darwin",
        reason=(
            "macOS n'a pas encore de vraie implémentation d'autostart "
            "(_MacAutostartGateway est un no-op volontaire, toujours "
            "désactivé — voir test_app_autostart_platform_guard.py)."
        ),
    )
    def test_autostart_toggle_starts_checked_after_the_first_run_default(
        self, root: QQuickItem
    ) -> None:
        getattr(root, "goToStep")(3)
        screen = _find_ready_screen(root)
        toggle = screen.findChild(QObject, "autostartToggle")
        assert toggle is not None

        assert toggle.property("checked") is True

    def test_toggling_autostart_writes_the_real_setting(
        self, wizard: OnboardingWizard, root: QQuickItem
    ) -> None:
        del wizard
        getattr(root, "goToStep")(3)
        screen = _find_ready_screen(root)
        toggle = screen.findChild(QObject, "autostartToggle")
        assert toggle is not None

        getattr(toggle, "flip")()

        assert app_autostart.is_autostart_enabled() is False


class TestClosing:
    def test_closing_marks_onboarding_seen(self, wizard: OnboardingWizard, tmp_path: Path) -> None:
        wizard.close()

        assert has_seen_onboarding(marker_path=tmp_path / onboarding_wizard._ONBOARDING_MARKER_NAME)

    def test_closing_emits_completed_exactly_once(self, wizard: OnboardingWizard) -> None:
        calls: list[int] = []
        wizard.completed.connect(lambda: calls.append(1))

        wizard.close()
        wizard.close()

        assert len(calls) == 1

    def test_qml_finished_signal_closes_the_window(
        self, wizard: OnboardingWizard, root: QQuickItem
    ) -> None:
        """Le bouton fermer et "Commencer" sur le dernier écran passent tous deux par là."""
        calls: list[int] = []
        wizard.completed.connect(lambda: calls.append(1))

        getattr(root, "finished").emit()

        assert len(calls) == 1
