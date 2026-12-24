"""Tests du catalogue de modules de l'écran d'accueil."""

import sys

import pytest

from shared.launcher.module_catalog import (
    TUTOR_KEY,
    WRITING_COACH_KEY,
    ModuleState,
    Plan,
    build_catalog,
    supported_modules,
)


def test_build_catalog_returns_free_pro_premium_in_order() -> None:
    """Le catalogue expose toujours les sections dans l'ordre Free, Pro, Premium."""
    sections = build_catalog({WRITING_COACH_KEY, TUTOR_KEY})

    assert [section.plan for section in sections] == [Plan.FREE, Plan.PRO, Plan.PREMIUM]


def test_build_catalog_matches_plan_grid_module_count() -> None:
    """Le nombre de modules par plan correspond à la grille de `projet.md` (2/4/4)."""
    sections = build_catalog({WRITING_COACH_KEY, TUTOR_KEY})

    counts = {section.plan: len(section.modules) for section in sections}

    assert counts == {Plan.FREE: 2, Plan.PRO: 4, Plan.PREMIUM: 4}


@pytest.mark.parametrize(
    ("platform", "expected"),
    [("win32", ["focus_guard", "writing_coach", "tutor"]), ("linux", ["focus_guard"])],
)
def test_only_the_modules_that_exist_are_active(
    monkeypatch: pytest.MonkeyPatch, platform: str, expected: list[str]
) -> None:
    """Les autres sont "soon" ou "locked", Writing Coach et Tutor aussi hors de Windows."""
    monkeypatch.setattr(sys, "platform", platform)
    sections = build_catalog(supported_modules())

    active_modules = [
        module.key
        for section in sections
        for module in section.modules
        if module.state is ModuleState.ACTIVE
    ]

    assert active_modules == expected


def test_locked_modules_belong_to_pro_or_premium() -> None:
    """Seuls les modules Pro/Premium peuvent être verrouillés."""
    sections = build_catalog({WRITING_COACH_KEY, TUTOR_KEY})

    for section in sections:
        for module in section.modules:
            if module.is_locked:
                assert section.plan in (Plan.PRO, Plan.PREMIUM)


def test_every_module_has_a_long_description() -> None:
    """La présentation de première ouverture a un texte complet pour chaque module."""
    sections = build_catalog({WRITING_COACH_KEY, TUTOR_KEY})

    for section in sections:
        for module in section.modules:
            assert module.long_description.strip() != ""


def test_autonomous_actions_description_requires_confirmation() -> None:
    """Le texte ne doit plus prétendre agir "en toute autonomie" (règle de confirmation)."""
    sections = build_catalog({WRITING_COACH_KEY, TUTOR_KEY})

    autonomous = next(
        module
        for section in sections
        for module in section.modules
        if module.key == "autonomous_actions"
    )

    assert "autonomie" not in autonomous.tagline.lower()
    assert "autonomie" not in autonomous.long_description.lower()
    assert "confirmation" in autonomous.long_description.lower()
