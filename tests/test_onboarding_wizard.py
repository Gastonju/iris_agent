"""Tests de `shared/launcher/onboarding_wizard.py` (marqueur, navigation QML, fermeture)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QObject
from PySide6.QtQuick import QQuickItem
from PySide6.QtWidgets import QApplication

from modules.focus_guard.constants import WORK_HOURS_END_H, WORK_HOURS_START_H
from shared import app_autostart
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.iris_memory.entities.consent import ConsentFeature, ConsentStatus
from shared.launcher import onboarding_wizard
from shared.launcher.onboarding_wizard import (
    OnboardingWizard,
    _build_modules_payload,
    has_seen_onboarding,
    mark_onboarding_seen,
)


class TestOnboardingMarker:
    def test_absent_marker_means_not_seen(self, tmp_path: Path) -> None:
        assert has_seen_onboarding(marker_path=tmp_path / "marker") is False

    def test_marking_seen_creates_the_marker_file(self, tmp_path: Path) -> None:
        marker_path = tmp_path / "marker"

        mark_onboarding_seen(marker_path=marker_path)

        assert marker_path.exists()
        assert has_seen_onboarding(marker_path=marker_path) is True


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
                {"writing_coach", "article_reader", "tutor"},
                ["focus_guard", "writing_coach", "tutor", "article_reader"],
            ),
            (set(), ["focus_guard"]),
        ],
    )
    def test_only_the_modules_of_this_system_are_ready(
        self, monkeypatch: pytest.MonkeyPatch, supported: set[str], expected: list[str]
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

    def test_go_to_step_never_goes_past_the_last_step(self, root: QQuickItem) -> None:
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
        self, root: QQuickItem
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
        getattr(screen, "selectModule")(9)

        getattr(screen, "advanceSelection")()

        assert screen.property("selectedIndex") == 0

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
    2: "emailCoachScene",
    3: "tutorScene",
    4: "articleReaderScene",
    5: "portfolioScene",
    6: "financeTrackerScene",
    7: "autonomousActionsScene",
    8: "meetingPrepScene",
    9: "callAssistantScene",
}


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


def _find_consent_screen(root: QQuickItem) -> QObject:
    """Instance chargée par le `Loader` de l'écran "Un réglage" (étape 2)."""
    item = root.findChild(QObject, "onboardingConsentScreen")
    assert item is not None
    return item


class TestConsentScreen:
    """Écran 3 : envoi à l'IA (Groq) expliqué, activé par défaut, refusable."""

    def test_yes_is_preselected_by_default(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(2)
        screen = _find_consent_screen(root)

        assert screen.property("choice") == "yes"

    def test_an_earlier_refusal_is_shown_when_coming_back(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(2)
        getattr(_find_consent_screen(root), "pick")("no")
        getattr(root, "goToStep")(3)

        getattr(root, "goToStep")(2)

        assert _find_consent_screen(root).property("choice") == "no"

    def test_choosing_yes_grants_the_consent(
        self, wizard: OnboardingWizard, root: QQuickItem
    ) -> None:
        getattr(root, "goToStep")(2)
        screen = _find_consent_screen(root)

        getattr(screen, "pick")("yes")

        assert wizard._consent_manager.is_granted(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION)

    def test_choosing_no_declines_the_consent(
        self, wizard: OnboardingWizard, root: QQuickItem
    ) -> None:
        getattr(root, "goToStep")(2)
        screen = _find_consent_screen(root)

        getattr(screen, "pick")("no")

        status = wizard._consent_manager.status(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION)
        assert status == ConsentStatus.DECLINED

    def test_continuing_without_touching_keeps_the_default(
        self, wizard: OnboardingWizard, root: QQuickItem
    ) -> None:
        getattr(root, "goToStep")(2)

        getattr(root, "goToStep")(root.property("stepCount") - 1)

        status = wizard._consent_manager.status(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION)
        assert status == ConsentStatus.UNDECIDED
        assert wizard._consent_manager.is_granted(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION)


def _find_ready_screen(root: QQuickItem) -> QObject:
    """Instance chargée par le `Loader` de l'écran "C'est prêt" (étape 3)."""
    item = root.findChild(QObject, "onboardingReadyScreen")
    assert item is not None
    return item


class TestReadyScreen:
    """Écran 4 : horaires, état de l'IA et interrupteur de démarrage (passation)."""

    def test_office_hours_come_from_the_constructor(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(3)
        screen = _find_ready_screen(root)

        assert screen.property("officeHoursStartH") == WORK_HOURS_START_H
        assert screen.property("officeHoursEndH") == WORK_HOURS_END_H

    def test_ai_is_announced_as_active_by_default(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(3)
        screen = _find_ready_screen(root)

        assert screen.property("aiEnabled") is True

    def test_ai_line_reflects_a_refusal(self, root: QQuickItem) -> None:
        getattr(root, "goToStep")(2)
        consent_screen = _find_consent_screen(root)
        getattr(consent_screen, "pick")("no")

        getattr(root, "goToStep")(3)
        screen = _find_ready_screen(root)

        assert screen.property("aiEnabled") is False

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
