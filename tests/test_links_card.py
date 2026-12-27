"""Tests des liens vérifiés de l'onglet « Tendances »."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.trend import KnownLink, LinkCheck, LinkState, Topic
from modules.portfolio.portfolio import Portfolio
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import links_card
from shared.launcher.links_card import LINK_REASONS, VERDICTS, figure_texts, verdict_text
from shared.launcher.trends_page import TrendsPage, unrest_text
from shared.ui_theme.theme import THEMES, theme_manager
from tests._ideas import book, edition
from tests._portfolio import shown_button, shown_text, started_portfolio, told_text
from tests._statements import TODAY
from tests._trends import link_check, trend_book

Make = Callable[..., Portfolio]


@pytest.fixture
def make(qt_app: QApplication, tmp_path: Path) -> Iterator[Make]:
    """Construit un vrai module, avec les liens demandés déjà reçus."""
    del qt_app
    made: list[Portfolio] = []

    def _make(*checks: LinkCheck, **changes: object) -> Portfolio:
        books = dict.fromkeys(Currency, trend_book(checks=checks, **changes))
        files = edition(tmp_path / f"robot{len(made)}", book(), trends=books)
        module = started_portfolio(tmp_path / f"pc{len(made)}", files, today=TODAY)
        made.append(module)
        return module

    yield _make
    for module in made:
        module.stop()
    translator.set_language(DEFAULT_LANGUAGE)


def _links(module: Portfolio) -> TrendsPage:
    page = TrendsPage(theme_manager.current, module, on_product=print)
    shown_button(page, "Liens vérifiés").click()
    return page


def test_each_link_says_what_to_think_of_it_without_a_click(make: Make) -> None:
    said = shown_text(_links(make(link_check())))
    for text in (
        "Ce qu'on lit partout, vérifié",
        "Deux prix qui bougent ensemble ne disent pas lequel entraîne l'autre.",
        "Pétrole · Dollar canadien",
        "Surtout la monnaie",
        "Il se voit en EUR (0,54), presque plus en USD (0,22) : c'est surtout la monnaie qui "
        "bouge.",
    ):
        assert text in said, text
    assert "Le Canada vend beaucoup de pétrole." not in said
    # Les sujets eux-mêmes sont ailleurs : la carte reste courte.
    assert "Pour comparer : le fonds Monde" not in said


def test_the_detail_gives_every_measure_and_another_explanation(make: Make) -> None:
    page = _links(make(link_check()))
    shown_button(page, "Détail").click()
    said = shown_text(page)
    for text in (
        "Le Canada vend beaucoup de pétrole.",
        "Les taux d'intérêt du Canada et des États-Unis pèsent aussi sur cette monnaie.",
        "Sur un an : 0,54, et la vraie force est sans doute entre 0,37 et 0,68.",
        "Six derniers mois : 0,57. Trois derniers mois : 0,64.",
        "Sans les journées extrêmes : 0,44. 86 périodes de trois jours. Mesuré en USD : 0,22.",
        "Aucun des deux n'annonce ce que fera l'autre.",
    ):
        assert text in said, text
    shown_button(page, "Fermer").click()
    assert "Les mesures" not in shown_text(page)


@pytest.mark.parametrize("state", LinkState)
def test_every_verdict_is_readable(make: Make, state: LinkState) -> None:
    check = link_check(state=state, strength=-0.31, low=-0.5, high=-0.1, before=-0.62)
    text = verdict_text(check, "EUR", "USD")
    assert "{" not in text and "−0," in text
    assert text in shown_text(_links(make(check)))


def test_what_moved_first_is_said_with_its_limit() -> None:
    texts = figure_texts(link_check(ahead=Topic.OIL, elsewhere=None), "Pétrole", "USD")
    assert "« Pétrole » a bougé avant l'autre" in texts[1]
    assert texts[1].endswith("Rien ne dit que cela continuera.")
    assert "Mesuré en" not in texts[0]


def test_no_link_measured_is_said(make: Make) -> None:
    assert "Aucun lien n'a pu être mesuré cette nuit." in shown_text(_links(make()))


@pytest.mark.parametrize(
    ("unrest", "text"),
    [
        (1.4, "agitée : ses mouvements sont 1,4 fois plus grands que sur l'année."),
        (1.0, "bouge comme d'habitude."),
        (0.7, "est plus calme que d'habitude."),
    ],
)
def test_a_calm_or_agitated_market_is_said(make: Make, unrest: float, text: str) -> None:
    assert unrest_text(unrest).endswith(text)
    page = TrendsPage(theme_manager.current, make(link_check(), unrest=unrest), on_product=print)
    assert text in told_text(page)


def test_every_link_and_every_state_has_its_words() -> None:
    assert LINK_REASONS.keys() == set(KnownLink)
    assert VERDICTS.keys() == set(LinkState)


def test_every_text_is_translated() -> None:
    tree = ast.parse(inspect.getsource(links_card))
    called = {
        node.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "tr"
        and isinstance(node.args[0], ast.Constant)
    }
    stored = {text for texts in (*LINK_REASONS.values(), *VERDICTS.values()) for text in texts}
    assert not (called | stored) - _EN_TRANSLATIONS.keys()


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("language", ["fr", "en"])
def test_it_opens_in_every_theme_and_language(make: Make, theme: str, language: str) -> None:
    translator.set_language(language)
    page = TrendsPage(THEMES[theme], make(link_check(ahead=Topic.OIL)), on_product=print)
    shown_button(page, "Liens vérifiés" if language == "fr" else "Checked links").click()
    shown_button(page, "Détail" if language == "fr" else "Details").click()
    expected = {"fr": "Le Canada vend beaucoup de pétrole.", "en": "Canada sells a lot of oil."}
    assert expected[language] in shown_text(page)
