"""Tests de l'onglet « Jeunes sociétés » : des faits datés, et jamais un classement au mérite."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QPushButton

from modules.portfolio.entities.young_company import Field, RedFlag, YoungBook
from modules.portfolio.portfolio import Portfolio
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import young_page
from shared.launcher.company_page import CompanyPage
from shared.launcher.portfolio_screen import PortfolioScreen
from shared.launcher.young_page import (
    FIELD_LABELS,
    FLAG_LABELS,
    FLAG_TEXTS,
    YoungPage,
    flag_text,
)
from shared.ui_theme.theme import THEMES, theme_manager
from tests._companies import APPLE, APPLE_ISIN, american
from tests._ideas import book, edition, idea
from tests._portfolio import pick, shown_button, shown_text, started_portfolio, told_text
from tests._young import aided, arrival, filing_page, raised, young_book

Make = Callable[..., Portfolio]


@pytest.fixture
def make(qt_app: QApplication, tmp_path: Path) -> Iterator[Make]:
    """Construit un vrai module, avec les sociétés demandées déjà reçues."""
    del qt_app
    made: list[Portfolio] = []

    def _make(young: YoungBook | None, received: bool = True) -> Portfolio:
        files = edition(
            tmp_path / f"robot{len(made)}",
            book(ideas=(idea(),)),
            young=young,
            companies=[american(APPLE, APPLE_ISIN)],
        )
        module = started_portfolio(tmp_path / f"pc{len(made)}", files if received else None)
        made.append(module)
        return module

    yield _make
    for module in made:
        module.stop()
    translator.set_language(DEFAULT_LANGUAGE)


def _page(module: Portfolio, opened: list[str] | None = None) -> YoungPage:
    return YoungPage(
        theme_manager.current, module, on_company=(opened if opened is not None else []).append
    )


class TestArrivals:
    def test_each_figure_has_its_unit_and_its_date(self, make: Make) -> None:
        said = shown_text(_page(make(young_book())))
        for text in (
            "Alpha Robotics Inc.",
            "Technologie · prospectus du 12 juin 2026",
            "209 M USD\n▲ +45 % en un an",
            "10 M USD",
            "16,82 €\n▼ −15 % depuis juin 2026",
            "Comptes au 30 septembre 2026, sur 3 mois. Cours du 23 décembre 2026.",
            "Prospectus officiel",
        ):
            assert text in said, text

    def test_losses_are_a_minimum_because_some_are_unknown(self, make: Make) -> None:
        arrivals = (arrival(), arrival("2", profit=-5e6), arrival("3", profit=None))
        said = shown_text(_page(make(young_book(arrivals=arrivals))))
        assert "Entrées en bourse\n3\ndont au moins 1 en perte" in said

    def test_an_unknown_figure_is_said_to_be_unknown(self, make: Make) -> None:
        only = arrival(sales=None, growth=None, profit=None, change=None, change_since=None)
        said = shown_text(_page(make(young_book(arrivals=(only,)))))
        assert said.count("inconnu\n") == 2
        assert "% en un an" not in said and "depuis juin" not in said

    def test_no_sales_at_all_is_a_plain_zero(self, make: Make) -> None:
        page = _page(make(young_book(arrivals=(arrival(sales=0.0, growth=None),))))
        assert "Ventes\n0\n" in shown_text(page) and "Aucune vente\n" in shown_text(page)
        assert "Elle n'a rien vendu sur cette période." in told_text(page)

    def test_warnings_are_written_out(self, make: Make) -> None:
        troubled = arrival(growth=-0.2, profit=-30e6, cash_months=8.7, price_to_sales=62.4)
        page = _page(make(young_book(arrivals=(troubled,))))
        short = ("Ventes en baisse", "Perd de l'argent", "Argent pour 8 mois")
        assert set((*short, "Vaut 62 ans de ventes")) <= set(shown_text(page).splitlines())
        for text in (
            "Ses ventes baissent.",
            "Elle perd de l'argent.",
            "À ce rythme, son argent disponible tient 8 mois.",
            "Elle vaut 62 années de ventes.",
        ):
            assert text in told_text(page), text

    @pytest.mark.parametrize(
        ("months", "expected"),
        [(0.3, "moins de deux mois"), (1.99, "moins de deux mois"), (2.0, "tient 2 mois")],
    )
    def test_cash_is_never_rounded_up(self, months: float, expected: str) -> None:
        assert expected in flag_text("short_cash", arrival(cash_months=months))

    def test_the_day_early_shareholders_can_sell_is_said_before_it_comes(self, make: Make) -> None:
        soon = arrival(day=date(2026, 7, 31))
        page = _page(make(young_book(arrivals=(soon,))))
        said = "Premiers actionnaires souvent libres de vendre vers le"
        assert f"{said} 27 janvier 2027. La vraie date est dans le prospectus." in shown_text(page)
        assert "180 jours après l'entrée en bourse" in told_text(page)
        # Entrée le 12 juin : ce jour est passé.
        assert said not in shown_text(_page(make(young_book())))

    def test_its_sheet_opens_only_when_there_is_one(self, make: Make) -> None:
        opened: list[str] = []
        page = _page(make(young_book(arrivals=(arrival(APPLE),))), opened)
        shown_button(page, "Voir sa fiche").click()
        assert opened == [APPLE]
        for without in (arrival(APPLE, has_sheet=False), arrival("999")):
            page = _page(make(young_book(arrivals=(without,))))
            assert "Voir sa fiche" not in {b.text() for b in page.findChildren(QPushButton)}
        why = "La fiche complète d'une société vient quand elle a publié un an de comptes."
        assert why in told_text(page)


class TestPrivateCompanies:
    def test_startup_funding_is_shown_apart_without_guessing_the_rest(self, make: Make) -> None:
        """Levée de fonds connue, ventes et valeur inconnues, et rien à acheter en bourse."""
        page = _page(make(young_book()))
        said, told = shown_text(page), told_text(page)
        for text in (
            "Leurs ventes et leur valeur ne sont pas publiques : Iris ne les devine pas.",
            "Déclarations jusqu'au 30 septembre 2026.",
        ):
            assert text in told, text
        raising = said[said.index("Elles ont levé des fonds") : said.index("L'Europe les aide")]
        for text in (
            "Pas en bourse : leurs actions ne s'achètent pas chez un courtier.",
            "Bravo Fusion Inc.\n1,3 Md USD",
            "États-Unis · Énergie et environnement · créée en 2022",
            "Déclaration · 9 septembre 2026",
        ):
            assert text in raising, text
        assert "Résultat" not in raising and "Dernier cours" not in raising
        assert "Alpha Robotics" not in raising

    def test_the_european_list_says_who_chose_them(self, make: Make) -> None:
        page = _page(make(young_book()))
        said = shown_text(page)
        assert "Aidées par l'Europe\n1\nchoisies par un jury" in said
        assert "choisies par un jury de l'Union européenne" in told_text(page)
        assert "2,5 M EUR\nFrance · Santé\nPage du projet · 30 mai 2026" in said

    def test_an_unknown_country_or_year_leaves_no_hole(self, make: Make) -> None:
        only = raised(country="", founded=None)
        said = shown_text(_page(make(young_book(raised=(only,)))))
        assert "Bravo Fusion Inc.\n1,3 Md USD\nÉnergie et environnement\n" in said

    def test_a_name_is_never_read_as_code(self, make: Make) -> None:
        name = '<a href="https://example.com">Clique</a>'
        page = _page(make(young_book(raised=(raised(name),), arrivals=())))
        texts = [label.text() for label in page.findChildren(QLabel)]
        assert name in texts
        shown = next(label for label in page.findChildren(QLabel) if label.text() == name)
        assert shown.textFormat() == Qt.TextFormat.PlainText


class TestLists:
    def test_a_long_list_comes_piece_by_piece(self, make: Make) -> None:
        many = tuple(raised(f"Company {n:02}", n) for n in range(1, 31))
        page = _page(make(young_book(raised=many)))
        said = shown_text(page)
        assert "Company 06" in said and "Company 07" not in said
        shown_button(page, "Voir 20 sociétés de plus").click()
        assert "Company 26" in shown_text(page) and "Company 27" not in shown_text(page)
        shown_button(page, "Voir 4 sociétés de plus").click()
        assert "Company 30" in shown_text(page)
        assert not any("de plus" in b.text() for b in _visible_buttons(page))

    def test_one_field_for_the_three_lists(self, make: Make) -> None:
        page = _page(make(young_book()))
        pick(page, "Domaine", "Santé")
        said = shown_text(page)
        assert "Charlie Santé SAS" in said
        assert "Alpha Robotics" not in said and "Bravo Fusion" not in said
        assert said.count("Aucune société de ce domaine dans cette liste.") == 2
        pick(page, "Domaine", "Tous les domaines")
        assert "Alpha Robotics" in shown_text(page)

    def test_only_the_fields_that_exist_are_offered(self, make: Make) -> None:
        page = _page(make(young_book()))
        choices = {action.text() for menu in page.findChildren(QMenu) for action in menu.actions()}
        assert choices == {"Tous les domaines", "Technologie", "Énergie et environnement", "Santé"}

    def test_a_field_that_disappears_overnight_is_forgotten(self, make: Make) -> None:
        module = make(young_book())
        page = _page(module)
        pick(page, "Domaine", "Santé")
        page._field = "agriculture"
        module.changed.emit()
        assert "Alpha Robotics" in shown_text(page)


def _visible_buttons(page: YoungPage) -> list[QPushButton]:
    return [button for button in page.findChildren(QPushButton) if button.isVisibleTo(page)]


class TestNothingToShow:
    def test_nothing_received(self, make: Make) -> None:
        said = shown_text(_page(make(None)))
        assert "Pas encore de jeunes sociétés" in said and "Il réessaiera tout seul" in said

    def test_still_starting(self, make: Make) -> None:
        module = make(None, received=False)
        module._has_asked = False
        assert "Iris va chercher les jeunes sociétés…" in shown_text(_page(module))

    def test_paused_then_switched_on_from_the_page(self, make: Make) -> None:
        module = make(young_book())
        page = _page(module)
        module.set_enabled(False)
        assert "Iris ne va plus chercher les jeunes sociétés." in shown_text(page)
        shown_button(page, "Activer").click()
        assert "Alpha Robotics Inc." in shown_text(page)


def test_the_warning_and_the_sources_are_always_there(make: Make) -> None:
    said = shown_text(_page(make(young_book())))
    for text in (
        "Sur 9 195 entrées en bourse américaines de 1975 à 2021, 60 % valaient moins trois ans "
        "après leur premier jour (étude de Jay Ritter, université de Floride).",
        "Une levée de fonds prouve que quelqu'un y a cru, pas que la société réussira.",
        "Aucune liste n'est rangée de la meilleure à la moins bonne.",
        "Il manque les entrées en bourse en Europe et en Asie",
        "European start-ups: CORDIS, © European Union. Facts selected and reorganised by Iris.",
        "Market data by Sparcero.",
        "Source: ECB statistics.",
    ):
        assert text in said, text
    # Trois fichiers de la SEC, une seule mention.
    assert said.count("U.S. Securities and Exchange Commission") == 1


def test_the_sheet_of_a_young_company_leads_back_to_the_list(make: Make) -> None:
    module = make(young_book(arrivals=(arrival(APPLE),)))
    screen = PortfolioScreen(theme_manager.current, module, lambda: None)
    shown_button(screen, "Jeunes sociétés").click()
    shown_button(screen, "Voir sa fiche").click()
    assert any(page.isVisibleTo(screen) for page in screen.findChildren(CompanyPage))
    shown_button(screen, "← Retour").click()
    assert any(page.isVisibleTo(screen) for page in screen.findChildren(YoungPage))


def test_every_code_has_a_text() -> None:
    """Un code sans texte ferait tomber la page le jour où il apparaît."""
    assert set(FIELD_LABELS) == set(Field)
    assert set(FLAG_TEXTS) == set(FLAG_LABELS) == set(RedFlag)


def test_every_text_of_the_page_is_translated() -> None:
    texts = {"Jeunes sociétés", young_page._ALMOST_NO_CASH, young_page._ALMOST_NO_CASH_LABEL}
    for node in ast.walk(ast.parse(inspect.getsource(young_page))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
            texts |= {
                part.value
                for part in ast.walk(node.args[0])
                if isinstance(part, ast.Constant) and isinstance(part.value, str)
            }
    for labels in (FIELD_LABELS, FLAG_TEXTS, FLAG_LABELS):
        texts |= set(labels.values())
    assert len(texts) > 40
    assert texts <= set(_EN_TRANSLATIONS), texts - set(_EN_TRANSLATIONS)


@pytest.mark.parametrize("theme_name", sorted(THEMES))
def test_the_page_in_english_in_every_theme(make: Make, theme_name: str) -> None:
    translator.set_language("en")
    module = make(young_book())
    said = shown_text(YoungPage(THEMES[theme_name], module, on_company=lambda _: None))
    for text in ("60% were worth less", "209m USD", "€16.82", "founded in 2022", "France · Health"):
        assert text in said, text
    assert "Santé\n" not in said and "sociétés" not in said


def test_links_only_open_the_official_page(make: Make) -> None:
    page = _page(make(young_book(aided=(aided(),))))
    links = "".join(label.text() for label in page.findChildren(QLabel) if label.isVisibleTo(page))
    for address in (
        filing_page("1"),
        filing_page("2"),
        "https://cordis.europa.eu/project/id/101000001",
        "https://site.warrington.ufl.edu/ritter/files/IPOs-long-run-returns-on-IPOs.pdf",
    ):
        assert f'href="{address}"' in links
    assert links.count("href=") == 4
