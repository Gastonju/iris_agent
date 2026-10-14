"""Tests du catalogue de modules de l'écran d'accueil."""

from shared.launcher.module_catalog import ModuleState, Plan, build_catalog


def test_build_catalog_returns_free_pro_premium_in_order() -> None:
    """Le catalogue expose toujours les sections dans l'ordre Free, Pro, Premium."""
    sections = build_catalog()

    assert [section.plan for section in sections] == [Plan.FREE, Plan.PRO, Plan.PREMIUM]


def test_build_catalog_matches_plan_grid_module_count() -> None:
    """Le nombre de modules par plan correspond à la grille de `projet.md` (3/4/3)."""
    sections = build_catalog()

    counts = {section.plan: len(section.modules) for section in sections}

    assert counts == {Plan.FREE: 3, Plan.PRO: 4, Plan.PREMIUM: 3}


def test_only_focus_guard_is_active() -> None:
    """Focus Guard est le seul module actif ; les autres sont "soon" ou "locked"."""
    sections = build_catalog()

    active_modules = [
        module.key
        for section in sections
        for module in section.modules
        if module.state is ModuleState.ACTIVE
    ]

    assert active_modules == ["focus_guard"]


def test_locked_modules_belong_to_pro_or_premium() -> None:
    """Seuls les modules Pro/Premium peuvent être verrouillés."""
    sections = build_catalog()

    for section in sections:
        for module in section.modules:
            if module.is_locked:
                assert section.plan in (Plan.PRO, Plan.PREMIUM)
