"""Tests de `shared/launcher/onboarding_wizard.py` (marqueur, pages, navigation, fermeture)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from shared.launcher import onboarding_wizard
from shared.launcher.module_catalog import build_catalog
from shared.launcher.onboarding_wizard import (
    OnboardingWizard,
    has_seen_onboarding,
    mark_onboarding_seen,
)

_EXPECTED_PAGE_COUNT = len(build_catalog()) + 2  # accueil + 1 par plan + clôture


class TestOnboardingMarker:
    def test_absent_marker_means_not_seen(self, tmp_path: Path) -> None:
        assert has_seen_onboarding(marker_path=tmp_path / "marker") is False

    def test_marking_seen_creates_the_marker_file(self, tmp_path: Path) -> None:
        marker_path = tmp_path / "marker"

        mark_onboarding_seen(marker_path=marker_path)

        assert marker_path.exists()
        assert has_seen_onboarding(marker_path=marker_path) is True


@pytest.fixture
def wizard(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> OnboardingWizard:
    """Une présentation réelle, dont le marqueur de fermeture reste isolé dans `tmp_path`."""
    del qt_app
    monkeypatch.setattr(onboarding_wizard, "app_data_dir", lambda: tmp_path)
    return OnboardingWizard()


class TestPages:
    def test_builds_one_page_per_plan_plus_welcome_and_closing(
        self, wizard: OnboardingWizard
    ) -> None:
        assert wizard._stack.count() == _EXPECTED_PAGE_COUNT

    def test_starts_on_the_first_page_with_next_as_the_label(
        self, wizard: OnboardingWizard
    ) -> None:
        assert wizard._stack.currentIndex() == 0
        assert wizard._next_button.text() == "Suivant"
        assert wizard._previous_button.isHidden() is True
        assert wizard._skip_button.isHidden() is False


class TestNavigation:
    def test_next_advances_the_stack(self, wizard: OnboardingWizard) -> None:
        wizard._go_next()
        assert wizard._stack.currentIndex() == 1

    def test_next_never_goes_past_the_last_page(self, wizard: OnboardingWizard) -> None:
        for _ in range(_EXPECTED_PAGE_COUNT + 3):
            wizard._go_next()
        assert wizard._stack.currentIndex() == _EXPECTED_PAGE_COUNT - 1

    def test_previous_never_goes_before_the_first_page(self, wizard: OnboardingWizard) -> None:
        wizard._go_previous()
        assert wizard._stack.currentIndex() == 0

    def test_last_page_shows_commencer_instead_of_suivant(self, wizard: OnboardingWizard) -> None:
        for _ in range(_EXPECTED_PAGE_COUNT - 1):
            wizard._go_next()
        assert wizard._next_button.text() == "Commencer"
        assert wizard._previous_button.isHidden() is False
        assert wizard._skip_button.isHidden() is True

    def test_going_back_from_the_last_page_restores_suivant_and_its_action(
        self, wizard: OnboardingWizard
    ) -> None:
        """Régression : le bouton restait connecté à `close` après un retour en arrière."""
        for _ in range(_EXPECTED_PAGE_COUNT - 1):
            wizard._go_next()
        wizard._go_previous()
        calls = []
        wizard.completed.connect(lambda: calls.append(1))

        assert wizard._next_button.text() == "Suivant"
        wizard._next_button.clicked.emit()

        assert calls == []
        assert wizard._stack.currentIndex() == _EXPECTED_PAGE_COUNT - 1


class TestClosing:
    def test_closing_marks_onboarding_seen(self, wizard: OnboardingWizard, tmp_path: Path) -> None:
        wizard.close()

        assert has_seen_onboarding(marker_path=tmp_path / onboarding_wizard._ONBOARDING_MARKER_NAME)

    def test_closing_emits_completed_exactly_once(self, wizard: OnboardingWizard) -> None:
        calls = []
        wizard.completed.connect(lambda: calls.append(1))

        wizard.close()
        wizard.close()

        assert len(calls) == 1

    def test_skip_button_closes_the_wizard(self, wizard: OnboardingWizard) -> None:
        calls = []
        wizard.completed.connect(lambda: calls.append(1))

        wizard._skip_button.clicked.emit()

        assert len(calls) == 1

    def test_commencer_on_the_last_page_closes_the_wizard(self, wizard: OnboardingWizard) -> None:
        for _ in range(_EXPECTED_PAGE_COUNT - 1):
            wizard._go_next()
        calls = []
        wizard.completed.connect(lambda: calls.append(1))

        wizard._next_button.clicked.emit()

        assert len(calls) == 1
