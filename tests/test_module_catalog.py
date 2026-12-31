"""Tests du catalogue de modules de l'écran d'accueil."""

import sys

import pytest

from scripts.market_data.sources import SOURCES
from shared.launcher.module_catalog import (
    ARTICLE_READER_KEY,
    AUTONOMOUS_ACTIONS_KEY,
    EMAIL_COACH_KEY,
    FINANCE_TRACKER_KEY,
    PORTFOLIO_KEY,
    TUTOR_KEY,
    WRITING_COACH_KEY,
    ModuleState,
    Plan,
    build_catalog,
    supported_modules,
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


def test_build_catalog_returns_free_pro_premium_in_order() -> None:
    """Le catalogue expose toujours les sections dans l'ordre Free, Pro, Premium."""
    sections = build_catalog(_EVERY_MODULE)

    assert [section.plan for section in sections] == [Plan.FREE, Plan.PRO, Plan.PREMIUM]


def test_build_catalog_matches_plan_grid_module_count() -> None:
    """Le nombre de modules par plan correspond à la grille de `projet.md` (3/3/4)."""
    sections = build_catalog(_EVERY_MODULE)

    counts = {section.plan: len(section.modules) for section in sections}

    assert counts == {Plan.FREE: 3, Plan.PRO: 3, Plan.PREMIUM: 4}


@pytest.mark.parametrize(
    ("platform", "expected"),
    [
        (
            "win32",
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
        ("darwin", ["focus_guard", "portfolio", "finance_tracker", "autonomous_actions"]),
        ("linux", ["focus_guard", "portfolio", "finance_tracker", "autonomous_actions"]),
    ],
)
def test_only_the_modules_that_exist_are_active(
    monkeypatch: pytest.MonkeyPatch, platform: str, expected: list[str]
) -> None:
    """Les autres sont "soon" ou "locked"."""
    monkeypatch.setattr(sys, "platform", platform)
    sections = build_catalog(supported_modules())

    active_modules = [
        module.key
        for section in sections
        for module in section.modules
        if module.state is ModuleState.ACTIVE
    ]

    assert active_modules == expected


def test_a_finished_module_is_not_sold_where_it_does_not_work() -> None:
    """Hors de Windows, Article Reader est « Bientôt », pas « Débloque avec Pro »."""
    modules = {m.key: m for section in build_catalog(frozenset()) for m in section.modules}
    assert modules["article_reader"].is_soon


def test_prices_that_nobody_may_sell_stay_in_the_free_plan() -> None:
    """Euronext et Sparcero prêtent leurs cours à condition que personne ne paie pour les voir."""
    assert any(source.free_use_only for source in SOURCES), "à revoir : tout est vendable"
    plans = {m.key: m.plan for section in build_catalog(_EVERY_MODULE) for m in section.modules}
    assert plans[PORTFOLIO_KEY] is Plan.FREE


def test_locked_modules_belong_to_pro_or_premium() -> None:
    """Seuls les modules Pro/Premium peuvent être verrouillés."""
    sections = build_catalog(_EVERY_MODULE)

    for section in sections:
        for module in section.modules:
            if module.is_locked:
                assert section.plan in (Plan.PRO, Plan.PREMIUM)


def test_every_module_has_a_long_description() -> None:
    """La présentation de première ouverture a un texte complet pour chaque module."""
    sections = build_catalog(_EVERY_MODULE)

    for section in sections:
        for module in section.modules:
            assert module.long_description.strip() != ""


def test_portfolio_says_it_is_not_a_financial_adviser() -> None:
    """Le texte de la présentation ne promet ni conseil ni gain."""
    modules = {m.key: m for section in build_catalog(_EVERY_MODULE) for m in section.modules}
    assert "Iris n'est pas un conseiller financier." in modules["portfolio"].long_description


def test_autonomous_actions_description_requires_confirmation() -> None:
    """Le texte ne doit plus prétendre agir "en toute autonomie" (règle de confirmation)."""
    sections = build_catalog(_EVERY_MODULE)

    autonomous = next(
        module
        for section in sections
        for module in section.modules
        if module.key == "autonomous_actions"
    )

    assert "autonomie" not in autonomous.tagline.lower()
    assert "autonomie" not in autonomous.long_description.lower()
    assert "confirmation" in autonomous.long_description.lower()
