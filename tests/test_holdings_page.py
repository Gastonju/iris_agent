"""Onglet « Ton portefeuille » : ce qu'il montre, ce qu'il ignore, et ce qu'on y tape."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit, QPushButton, QWidget

from modules.portfolio.entities.broker_statement import LineDoubt
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.fund_contents import ContentsBook
from modules.portfolio.entities.holding import Place, Purchase, Slice
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.price_history import HistoryBook, Split
from modules.portfolio.entities.risk import Light, ShockKind
from modules.portfolio.holdings import HoldingsState
from modules.portfolio.portfolio import Portfolio
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import (
    dashboard,
    fund_cards,
    holdings_brief,
    holdings_cards,
    holdings_form,
    holdings_import,
    holdings_page,
    risk_cards,
)
from shared.launcher.charts import Sparkline, ZoneBar
from shared.launcher.holdings_cards import PLACE_LABELS, SEVERAL_CURRENCIES, build_places_card
from shared.launcher.holdings_form import PurchaseForm, plain_number, typed_number
from shared.launcher.holdings_import import DOUBT_TEXTS, PROBLEM_TEXTS, StatementReview
from shared.launcher.holdings_page import STATE_TEXTS, HoldingsPage
from shared.launcher.ideas_page import CURRENCY_LABELS
from shared.launcher.overview_page import OverviewPage
from shared.launcher.portfolio_screen import PortfolioScreen
from shared.launcher.risk_cards import LIGHT_TEXTS, SHOCK_TEXTS, build_gauges
from shared.launcher.securities_page import DAILY_BET
from shared.launcher.todo_page import DateButton
from shared.launcher.widgets import ToggleSwitch
from shared.table_problem import FileProblem
from shared.ui_theme.theme import THEMES, theme_manager
from tests._economy import economy_book
from tests._funds import contents_book, held, index_contents
from tests._holdings import (
    APPLE,
    LVMH,
    NVIDIA,
    SP500,
    SP500_NAME,
    TOTAL,
    UNTIL,
    WORLD,
    WORLD_NAME,
    FakeVault,
    closes,
    fund,
    price_book,
    purchase,
    wave,
)
from tests._ideas import book, edition
from tests._portfolio import pick, shown_button, shown_text, started_portfolio, told_text
from tests._securities import securities_edition

Make = Callable[..., Portfolio]
_BOUGHT_ON = date(2025, 12, 19)
VALUE_CURVE = "Ta valeur, semaine après semaine"
GAIN_CURVE = "Ton gain, semaine après semaine"
WEEK_CURVE = "Ce que valaient tes titres d'aujourd'hui, ces dernières semaines"


def _prices() -> HistoryBook:
    """Le fonds Monde, un fonds américain, et trois sociétés sans lien entre elles."""
    return price_book(
        {
            WORLD: closes(wave(1)),
            SP500: closes(wave(1)),
            LVMH: closes(wave(2)),
            APPLE: closes(wave(3)),
            NVIDIA: closes(wave(4)),
        }
    )


@pytest.fixture
def make(qt_app: QApplication, tmp_path: Path) -> Iterator[Make]:
    """Construit un vrai module, avec ces achats et ces cours."""
    del qt_app
    made: list[Portfolio] = []

    def _make(
        *purchases: Purchase,
        prices: HistoryBook | None = None,
        received: bool = True,
        rates: Mapping[str, float] | None = None,
        vault: FakeVault | None = None,
        contents: ContentsBook | None = None,
    ) -> Portfolio:
        known = prices or _prices()
        units = {**dict.fromkeys(Currency, 1.25), "EUR": 1.0, "NOK": 11.5, **(rates or {})}
        files = edition(
            tmp_path / f"robot{len(made)}",
            book(),
            economy=economy_book(),
            prices=known,
            rates={week: units for week in known.weeks},
            contents=contents,
        )
        module = started_portfolio(
            tmp_path / f"pc{len(made)}",
            files if received else None,
            vault=vault,
            securities=securities_edition(tmp_path / f"list{len(made)}"),
        )
        made.append(module)
        if purchases:
            assert module.holdings.add(purchases)
        return module

    yield _make
    for module in made:
        module.stop()
    translator.set_language(DEFAULT_LANGUAGE)


def _page(module: Portfolio) -> HoldingsPage:
    return HoldingsPage(theme_manager.current, module, on_title=print)


def _settle() -> None:
    """Ce que fait l'application au tour de boucle suivant."""
    QApplication.processEvents()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _fields(form: PurchaseForm | StatementReview) -> list[QLineEdit]:
    return [field for field in form.findChildren(QLineEdit) if field.isVisibleTo(form)]


def _varied() -> tuple[Purchase, ...]:
    """Mille euros : 400 dans un fonds Monde, 200 dans chacune de trois sociétés."""
    prices = _prices()
    price = {isin: known.price for isin, known in prices.histories.items()}
    return (
        fund(quantity=400 / price[WORLD], price=100.0, day=_BOUGHT_ON),
        purchase(LVMH, 200 / price[LVMH], name="LVMH", day=_BOUGHT_ON),
        purchase(APPLE, 200 / price[APPLE], name="Apple Inc.", day=_BOUGHT_ON),
        purchase(NVIDIA, 200 / price[NVIDIA], name="NVIDIA Corp.", day=None),
    )


# ─── Avant d'avoir un portefeuille ────────────────────────────────────────────


def test_an_empty_portfolio_says_what_it_would_bring_and_what_it_never_does(make: Make) -> None:
    said = shown_text(_page(make()))
    for text in (
        "un fichier CSV, Excel ou PDF avec les codes ISIN",
        "Tes achats sont chiffrés et ne quittent jamais ce PC.",
        "ne passe aucun ordre, et ne montre ton portefeuille à aucune IA",
    ):
        assert text in said, text


def test_prices_that_did_not_come_do_not_hide_that_purchases_are_safe(make: Make) -> None:
    module = make(purchase(), received=False)
    assert module.holdings.state is HoldingsState.NO_PRICES
    said = shown_text(_page(module))
    assert "Les cours ne sont pas arrivés" in said
    assert "Tes achats sont bien enregistrés." in said


def test_paused_then_switched_on_again(make: Make) -> None:
    module = make(purchase(name="LVMH"))
    page = _page(module)
    module.set_enabled(False)
    said = shown_text(page)
    assert "Portfolio est en pause" in said and "LVMH" not in said
    shown_button(page, "Activer").click()
    assert "LVMH" in shown_text(page)


def test_a_lost_key_erases_nothing_without_an_answer(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    vault = FakeVault()
    module = make(purchase(), vault=vault)
    vault.secrets.clear()
    module.holdings._purchases = None
    module.holdings.open()
    page = _page(module)
    assert "rien n'a été effacé" in shown_text(page)
    answers = iter((False, True))
    monkeypatch.setattr(holdings_page, "confirm", lambda *_, **__: next(answers))
    shown_button(page, "Recommencer un portefeuille vide").click()
    assert module.holdings.state is HoldingsState.LOCKED
    shown_button(page, "Recommencer un portefeuille vide").click()
    assert module.holdings.state is HoldingsState.EMPTY
    assert "Importer un relevé" in {
        found.text() for found in page.findChildren(QPushButton) if found.isVisibleTo(page)
    }


# ─── Ce qu'il montre ──────────────────────────────────────────────────────────


def test_value_gain_risk_and_what_is_not_counted(make: Make) -> None:
    module = make(*_varied())
    page = _page(module)
    said, told = shown_text(page), told_text(page)
    review = module.holdings.review
    assert review is not None and review.risk is not None
    assert "1 000 €" in said.splitlines()
    for text in (
        "placés les mêmes jours dans un fonds Monde vaudraient",
        "Vert jusqu'à 25 % du risque, orange jusqu'à 40 %.",
    ):
        assert text in told, text
    for text in (
        "Depuis tes achats\n−0,3 %\n▼ −3,21 €\nSans les dividendes ni les frais.",
        "Cette semaine\n−0,6 %\ndepuis le 11 décembre 2026",
        "Face au fonds Monde\n−0,48 €\n▼ −0,1 %\nTes dividendes n'y sont pas comptés",
        # Trois sociétés et un fonds qui ne suivent pas les mêmes ondes : 1 / (0,4² + 3 x 0,2²).
        "4 lignes mesurées, qui bougent comme 3,6 paris indépendants.",
        "Quand un fonds Monde bouge de 10 %, il bouge d'environ 4,0 %.",
        "Une mauvaise semaine\n−6,00 €\nUne semaine sur vingt, il aurait perdu plus que cela",
        "Bourses du monde : −20 %",
        "environ −80 €",
        "Risque mesuré du",
        "Le passé ne dit pas ce qui va arriver.",
        "Ceci n'est pas un conseil.",
        "convertis par Iris au taux officiel du jour.",
        "Market data by Sparcero.",
        "Source: ECB statistics.",
    ):
        assert text in said, text
    # Trois voyants, dont le texte dit la même chose que la couleur.
    assert said.splitlines().count("Bien") == 3


def test_a_date_that_is_missing_is_said_not_guessed(make: Make) -> None:
    bought = purchase(APPLE, name="Apple Inc.", currency="USD", day=None)
    page = _page(make(bought))
    said = shown_text(page)
    note = "Gain non compté ici, faute de date d'achat pour convertir le prix payé : Apple Inc."
    assert note in said
    assert "Depuis tes achats\n–" in said and "Pour comparer" not in told_text(page)
    assert "Il faut la date de tes achats pour comparer." in said


def test_an_american_fund_bought_in_euros_shows_the_dollar(make: Make) -> None:
    said = shown_text(_page(make(fund(SP500, SP500_NAME)))).splitlines()
    names = said[said.index("Par monnaie") : said.index("Ton risque")]
    assert "Dollar américain" in names and "Euro" not in names
    assert "États-Unis" in names
    # Le reste de la page ne nomme pas de société : il n'y en a pas.
    assert "Tu n'as que des fonds : aucune société ne pèse trop à elle seule." in said


def test_the_part_of_the_currency_is_told_apart(make: Make, tmp_path: Path) -> None:
    prices = _prices()
    module = make(purchase(APPLE, 10, price=100.0, name="Apple Inc."), prices=prices)
    # Le dollar passe de 1 à 1,25 pour un euro après l'achat : relu comme une nouvelle édition.
    weeks = {
        week: {
            **dict.fromkeys(Currency, 1.0),
            "USD": 1.0 if week <= _BOUGHT_ON else 1.25,
        }
        for week in prices.weeks
    }
    files = edition(tmp_path / "suite", book(), prices=prices, rates=weeks)
    other = started_portfolio(tmp_path / "autre", files)
    other.holdings.add(module.holdings.purchases)
    page = _page(other)
    shown_button(page, "Achats").click()
    said = shown_text(page)
    other.stop()
    review = other.holdings.review
    assert review is not None
    gain = review.valuation.lines[0].gain
    assert gain is not None and gain.from_exchange is not None and gain.from_price is not None
    assert gain.from_exchange < 0 < gain.from_price
    assert "de sa monnaie (Dollar américain)." in said


def test_a_split_and_a_jump_ask_to_check_the_statement(make: Make) -> None:
    prices = _prices()
    known = prices.histories[APPLE]
    split = replace(known, splits=(Split(date(2026, 6, 10), 4),))
    broken = replace(prices.histories[LVMH], broken_on=date(2026, 6, 10))
    prices = replace(prices, histories={**prices.histories, APPLE: split, LVMH: broken})
    entered = date(2026, 1, 5)
    said = shown_text(
        _page(
            make(
                purchase(APPLE, name="Apple Inc.", entered_on=entered),
                purchase(LVMH, name="LVMH"),
                prices=prices,
            )
        )
    )
    assert "une ancienne vaut 4 nouvelles" in said
    assert "un saut que rien n'explique le 10 juin 2026" in said


def test_a_security_without_a_price_is_named_out_of_the_total(make: Make) -> None:
    said = shown_text(_page(make(purchase(LVMH), purchase(TOTAL, name="TotalEnergies SE"))))
    assert "Sans cours récent, donc hors du total : TotalEnergies SE" in said
    assert "Pas de cours" in said


def test_young_securities_give_no_risk_rather_than_a_doubtful_one(make: Make) -> None:
    prices = price_book({WORLD: closes(wave(1)), LVMH: closes(wave(2)[:20])})
    said = shown_text(_page(make(purchase(LVMH), prices=prices)))
    assert "Pas assez de recul pour mesurer le risque" in said
    assert "paris indépendants" not in said and "Sharpe" not in said


def test_what_is_left_out_of_the_risk_is_named(make: Make) -> None:
    prices = price_book({WORLD: closes(wave(1)), LVMH: closes(wave(2)[:20])})
    said = shown_text(_page(make(fund(quantity=9), purchase(LVMH, name="LVMH"), prices=prices)))
    assert "laissés hors de la mesure du risque : LVMH. Elle porte sur 90 % de ton argent." in said


def test_the_losses_say_how_little_they_rest_on(make: Make) -> None:
    said = told_text(_page(make(*_varied())))
    assert "C'est une seule période : une autre, plus agitée" in said
    assert "reposent sur les 4 pires semaines seulement" in said


def test_the_margin_of_the_reward_says_what_it_assumes(make: Make) -> None:
    said = told_text(_page(make(*_varied())))
    assert "95 fois sur 100" in said
    assert "suppose des semaines qui ne dépendent pas l'une de l'autre" in said


def test_a_fund_made_for_a_single_day_is_pointed_out_before_and_after_the_purchase(
    make: Make,
) -> None:
    bet = "Xtrackers S&P 500 2x Leveraged Daily Swap UCITS ETF"
    assert DAILY_BET in shown_text(_page(make(fund(SP500, bet, quantity=1))))
    assert DAILY_BET not in shown_text(_page(make(fund(SP500, SP500_NAME, quantity=1))))
    form = _open_form(_page(make()), "2x leveraged")
    assert DAILY_BET not in shown_text(form)
    shown_button(form, "Choisir").click()
    assert DAILY_BET in shown_text(form)


def test_the_reward_says_when_it_may_be_chance_and_when_it_is_unknown(make: Make) -> None:
    module = make(*_varied())
    page = PortfolioScreen(theme_manager.current, module, lambda: None)
    shown_button(page, "Ton portefeuille").click()
    said = shown_text(page)
    assert "Le tien : −0,62" in said and "Fonds Monde : −0,33" in said
    assert "L'écart avec le fonds Monde peut n'être que du hasard." in said
    assert "95 fois sur 100" in said
    pick(page, "Devise", "Franc suisse")
    said = told_text(page)
    assert "1 250 CHF" in said
    assert "en euros et en dollars seulement" in said and "95 fois sur 100" not in said


# ─── Corriger et retirer ──────────────────────────────────────────────────────


def test_purchases_open_under_their_security_and_can_be_corrected(make: Make) -> None:
    module = make(purchase(LVMH, 2, 612.3, name="LVMH"))
    page = _page(module)
    assert "612,30 €" not in shown_text(page)
    shown_button(page, "Achats").click()
    assert "2 à 612,30 €, le 19 décembre 2025" in shown_text(page)
    shown_button(page, "Corriger").click()
    (form,) = page.findChildren(PurchaseForm)
    quantity, price = _fields(form)
    assert (quantity.text(), price.text()) == ("2", "612,3")
    quantity.setText("3,5")
    # Des cours qui arrivent n'effacent pas ce qui est tapé.
    module.changed.emit()
    assert quantity.text() == "3,5"
    shown_button(form, "Enregistrer").click()
    (kept,) = module.holdings.purchases
    assert (kept.quantity, kept.price, kept.day) == (3.5, 612.3, _BOUGHT_ON)
    assert "3,5 à 612,30 €" in shown_text(page)


def test_a_purchase_is_removed_only_after_an_answer(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = make(purchase(LVMH, name="LVMH"))
    page = _page(module)
    shown_button(page, "Achats").click()
    asked: list[str] = []
    answers = iter((False, True))

    def confirm(_parent: object, _title: str, question: str, *_: str, **__: bool) -> bool:
        asked.append(question)
        return next(answers)

    monkeypatch.setattr(holdings_page, "confirm", confirm)
    shown_button(page, "Retirer").click()
    assert len(module.holdings.purchases) == 1
    shown_button(page, "Retirer").click()
    assert module.holdings.state is HoldingsState.EMPTY
    assert asked[0].startswith("Iris oubliera cet achat de LVMH.")


# ─── Ajouter à la main ────────────────────────────────────────────────────────


def _open_form(page: HoldingsPage, text: str) -> PurchaseForm:
    shown_button(page, "Ajouter un achat").click()
    (form,) = page.findChildren(PurchaseForm)
    (search,) = _fields(form)
    search.setText(text)
    search.returnPressed.emit()
    return form


def test_a_purchase_is_added_from_its_name(make: Make) -> None:
    module = make()
    page = _page(module)
    form = _open_form(page, "apple")
    assert "Action d'une société · US0378331005" in shown_text(form)
    shown_button(form, "Choisir").click()
    quantity, price = _fields(form)
    quantity.setText("1 000")
    price.setText("180.25")
    pick(form, "Devise payée", "USD")
    shown_button(form, "Enregistrer").click()
    (kept,) = module.holdings.purchases
    assert (kept.isin, kept.name, kept.kind) == (APPLE, "Apple Inc.", "share")
    assert (kept.quantity, kept.price, kept.currency, kept.day) == (1_000, 180.25, "USD", None)
    assert "Apple Inc." in shown_text(page)
    _settle()
    assert page.findChildren(PurchaseForm) == []


def test_the_date_is_asked_only_when_it_is_known(make: Make) -> None:
    module = make()
    form = _open_form(_page(module), "apple")
    shown_button(form, "Choisir").click()
    assert "Inconnue" in shown_text(form)
    (switch,) = form.findChildren(ToggleSwitch)
    QTest.mouseClick(switch, Qt.MouseButton.LeftButton)
    assert "Inconnue" not in shown_text(form)
    for field in _fields(form):
        field.setText("1")
    (day,) = form.findChildren(DateButton)
    day.date = UNTIL
    shown_button(form, "Enregistrer").click()
    (kept,) = module.holdings.purchases
    assert kept.day == UNTIL


@pytest.mark.parametrize(
    ("quantity", "price"), [("", "10"), ("0", "10"), ("deux", "10"), ("1", "-3"), ("1", "")]
)
def test_an_impossible_number_is_not_saved(make: Make, quantity: str, price: str) -> None:
    module = make()
    form = _open_form(_page(module), "apple")
    shown_button(form, "Choisir").click()
    for field, text in zip(_fields(form), (quantity, price), strict=True):
        field.setText(text)
    shown_button(form, "Enregistrer").click()
    assert "Vérifie les nombres" in shown_text(form)
    assert module.holdings.purchases == ()


def test_a_vault_that_refuses_is_said(make: Make) -> None:
    vault = FakeVault()
    module = make(vault=vault)
    vault.is_answering = False
    form = _open_form(_page(module), "apple")
    shown_button(form, "Choisir").click()
    for field in _fields(form):
        field.setText("1")
    shown_button(form, "Enregistrer").click()
    assert "Ton PC a refusé d'enregistrer" in shown_text(form)
    assert module.holdings.purchases == ()


def test_the_effect_of_a_purchase_is_shown_without_saving_it(make: Make) -> None:
    module = make(purchase(LVMH, 1, name="LVMH"))
    form = _open_form(_page(module), "apple")
    shown_button(form, "Choisir").click()
    for field in _fields(form):
        field.setText("1")
    shown_button(form, "Voir l'effet sur le risque").click()
    said = shown_text(form)
    assert "Avec cet achat, sans rien enregistrer :" in said
    assert "Paris vraiment différents : 1,0 aujourd'hui, 2,0 après." in said
    assert "Part du risque de la ligne la plus lourde : 100 % aujourd'hui, 50 % après." in said
    # Des chiffres, jamais un avis.
    assert not any(word in said.lower() for word in ("achète", "vends", "conseille", "devrais"))
    assert len(module.holdings.purchases) == 1


def test_nothing_found_points_to_the_code(make: Make) -> None:
    form = _open_form(_page(make()), "zzzz")
    assert "Le plus sûr est le code ISIN" in shown_text(form)
    shown_button(form, "Annuler").click()


# ─── Importer un relevé ───────────────────────────────────────────────────────


def _choose(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))


def test_only_checked_lines_of_a_statement_are_saved(
    make: Make, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "releve.csv"
    path.write_text(
        "Libellé;Code ISIN;Quantité;PRU;Devise\n"
        f"AMUNDI WORLD;LU1681043599;12;431,25;EUR\nTTE;{TOTAL};50;53,1;\n"
        "OBLIGATION;FR0013508470;3;;EUR\n",
        encoding="utf-8",
    )
    _choose(monkeypatch, path)
    module = make()
    page = _page(module)
    shown_button(page, "Importer un relevé").click()
    (review,) = page.findChildren(StatementReview)
    said = shown_text(review)
    assert "Rien n'est encore enregistré." in said
    # Le vrai nom vient de la liste officielle, pas du relevé.
    assert "TotalEnergies SE · FR0000120271" in said
    assert "Le relevé ne dit pas en quelle devise : vérifie-la." in said
    assert "Titre absent de la liste d'Iris" in said
    assert "Iris n'a pas retrouvé tous les nombres : complète-les." in said
    kept = [s for s in review.findChildren(ToggleSwitch) if "Garder" in s.accessibleName()]
    assert [switch.isChecked() for switch in kept] == [True, False, False]
    assert module.holdings.purchases == ()
    shown_button(review, "Enregistrer les lignes cochées").click()
    (saved,) = module.holdings.purchases
    assert (saved.isin, saved.quantity, saved.price, saved.kind) == (
        "LU1681043599",
        12,
        431.25,
        "fund",
    )
    assert (module.holdings.statement, module.holdings.file_problem) == (None, None)


def test_a_line_checked_without_its_numbers_blocks_the_whole_statement(
    make: Make, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "releve.csv"
    path.write_text(
        f"ISIN;Quantité;PRU;Devise\n{LVMH};3;612,3;EUR\n{TOTAL};;;EUR\n{APPLE};2;;USD\n"
    )
    _choose(monkeypatch, path)
    module = make()
    page = _page(module)
    shown_button(page, "Importer un relevé").click()
    (review,) = page.findChildren(StatementReview)
    kept = [s for s in review.findChildren(ToggleSwitch) if "Garder" in s.accessibleName()]
    for switch in kept:
        switch.setChecked(False)
    shown_button(review, "Enregistrer les lignes cochées").click()
    assert "Coche au moins une ligne." in shown_text(review)
    for switch in kept:
        switch.setChecked(True)
    shown_button(review, "Enregistrer les lignes cochées").click()
    assert "Vérifie les nombres" in shown_text(review)
    assert module.holdings.purchases == ()
    shown_button(review, "Annuler").click()
    assert module.holdings.statement is None


def test_a_file_that_gives_nothing_says_what_to_do(
    make: Make, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "depenses.csv"
    path.write_text("Nom;Montant\nLoyer;700\n")
    _choose(monkeypatch, path)
    page = _page(make())
    shown_button(page, "Importer un relevé").click()
    said = shown_text(page)
    assert "Ce relevé ne se lit pas" in said and "Aucun code ISIN dans ce fichier." in said


def test_closing_the_file_window_does_nothing(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: ("", ""))
    module = make()
    shown_button(_page(module), "Importer un relevé").click()
    assert not module.holdings.is_reading_file


# ─── Partout ailleurs ─────────────────────────────────────────────────────────


def _overview(module: Portfolio) -> OverviewPage:
    return OverviewPage(theme_manager.current, module, on_open=print, on_search=print)


def _small_curves(page: QWidget) -> dict[str, tuple[float, ...]]:
    """Chaque petite courbe affichée, sous ce qu'elle dit montrer."""
    return {
        found.accessibleName(): tuple(found._values)
        for found in page.findChildren(Sparkline)
        if found.isVisibleTo(page)
    }


class TestSmallCurves:
    """Une petite courbe finit sur le gros chiffre au-dessus d'elle, ou n'est pas montrée."""

    @pytest.mark.parametrize("build", [_page, _overview], ids=["portefeuille", "ensemble"])
    def test_they_end_on_their_figure(
        self, make: Make, build: Callable[[Portfolio], QWidget]
    ) -> None:
        module = make(purchase(LVMH, 2, 90.0, name="LVMH"), purchase(APPLE, 1, 50.0))
        review = module.holdings.review
        assert review is not None
        valuation, curves = review.valuation, _small_curves(build(module))
        assert curves[VALUE_CURVE][-1] == pytest.approx(valuation.value)
        assert curves[GAIN_CURVE][-1] == pytest.approx(valuation.gain / valuation.cost)
        assert curves[WEEK_CURVE][-1] == pytest.approx(valuation.value)
        assert curves[WEEK_CURVE][-2] == pytest.approx(
            valuation.value / (1 + (valuation.week_change or 0.0))
        )

    @pytest.mark.parametrize("build", [_page, _overview], ids=["portefeuille", "ensemble"])
    def test_a_purchase_they_miss_hides_them_and_is_said(
        self, make: Make, build: Callable[[Portfolio], QWidget]
    ) -> None:
        page = build(make(*_varied()))
        assert not {VALUE_CURVE, GAIN_CURVE} & set(_small_curves(page))
        assert "Cette courbe finit à 800 €, sur 1 000 € : un achat sans date" in shown_text(page)

    def test_nothing_is_said_when_nothing_is_missing(self, make: Make) -> None:
        assert "Cette courbe finit à" not in shown_text(_page(make(purchase(LVMH))))

    @pytest.mark.parametrize("build", [_page, _overview], ids=["portefeuille", "ensemble"])
    def test_a_share_received_for_free(
        self, make: Make, build: Callable[[Portfolio], QWidget]
    ) -> None:
        free = purchase(LVMH, 1, 0.0, name="LVMH")
        said = shown_text(build(make(free)))
        assert "Depuis tes achats\n–" in said and "faute de date" not in said
        # Un achat payé ensuite : les semaines d'avant n'ont pas de gain en pourcentage.
        later = purchase(LVMH, 1, 100.0, name="LVMH", day=date(2026, 3, 6))
        page = build(make(free, later))
        curve = _small_curves(page)[GAIN_CURVE]
        assert "Depuis tes achats\n+" in shown_text(page)
        assert len(curve) == (UNTIL - date(2026, 3, 6)).days // 7 + 1

    def test_a_free_share_next_to_a_paid_one(self, make: Make) -> None:
        # Elle n'entre pas dans le gain, mais elle est dans la courbe : les deux se contrediraient.
        page = _page(make(purchase(LVMH, 1, 0.0), purchase(APPLE, 1, 90.0)))
        curves = _small_curves(page)
        assert VALUE_CURVE in curves and GAIN_CURVE not in curves

    def test_the_last_weeks_do_not_jump_with_a_purchase(self, make: Make) -> None:
        added = purchase(LVMH, 50, 100.0, day=UNTIL - timedelta(days=3))
        page = _page(make(purchase(LVMH, 1, 100.0), added))
        weeks = _small_curves(page)[WEEK_CURVE]
        assert max(weeks) < 1.1 * min(weeks)


class TestMissingPrices:
    """Ce qu'Iris n'a pas est écrit en clair, jamais compté pour zéro."""

    @pytest.mark.parametrize("build", [_page, _overview], ids=["portefeuille", "ensemble"])
    def test_without_any_price_there_is_no_value(
        self, make: Make, build: Callable[[Portfolio], QWidget]
    ) -> None:
        said = shown_text(build(make(purchase(TOTAL, name="TotalEnergies SE"))))
        assert "Valeur\n–\nAucun de tes titres n'a de cours récent." in said
        assert "0 €" not in said and "Par titre" not in said and "Ton risque" not in said
        assert "Sans cours récent, donc hors du total : TotalEnergies SE" in said

    @pytest.mark.parametrize("build", [_page, _overview], ids=["portefeuille", "ensemble"])
    def test_old_prices_are_said(self, make: Make, build: Callable[[Portfolio], QWidget]) -> None:
        module = make(purchase(LVMH))
        note = "Iris n'a reçu aucun cours depuis le 18 décembre 2026"
        assert note not in shown_text(build(module))
        module.holdings._today = lambda: UNTIL + timedelta(days=11)
        assert note in shown_text(build(module))


def test_a_long_list_opens_in_one_click(make: Make) -> None:
    codes = [code for code in (f"FR{rank:010d}" for rank in range(120)) if is_valid_isin(code)]
    assert len(codes) == 12
    prices = price_book({WORLD: closes(wave(1)), **{code: closes(wave(2)) for code in codes}})
    page = _page(make(*(purchase(code, name=f"Titre {code}") for code in codes), prices=prices))
    assert shown_text(page).count("Quantité : ") == 10
    shown_button(page, "Voir les 12 titres").click()
    assert shown_text(page).count("Quantité : ") == 12


def test_both_parts_of_the_origin_of_the_risk_are_about_the_same_money(make: Make) -> None:
    # NVIDIA est trop jeune pour être mesurée : son argent ne compte dans aucune des deux parts.
    prices = price_book(
        {
            WORLD: closes(wave(1)),
            LVMH: closes(wave(2)),
            APPLE: closes(wave(3)),
            NVIDIA: closes(wave(4)[:20]),
        }
    )
    price = {isin: known.price for isin, known in prices.histories.items()}
    bought = (purchase(code, 100 / price[code], name=code) for code in (LVMH, APPLE, NVIDIA))
    said = shown_text(_page(make(*bought, prices=prices)))
    assert said.count("50 % pour 50 %") == 2


def test_small_places_are_counted_together(qt_app: QApplication) -> None:
    del qt_app
    shares = {"world": 0.99, "europe": 0.004, "asia": 0.004, "emerging": 0.002}
    places = tuple(Slice(Place(code), share) for code, share in shares.items())
    valuation = SimpleNamespace(places=places)
    said = shown_text(build_places_card(theme_manager.current, valuation))  # type: ignore[arg-type]
    assert "Monde entier\n99 %" in said and "Les autres\n1 %" in said and "Europe" not in said


@pytest.mark.parametrize(("bets", "light"), [(1.6, Light.AMBER), (1.6, Light.RED)])
def test_the_scale_of_the_bets_never_contradicts_its_light(
    make: Make, bets: float, light: Light
) -> None:
    review = make(*_varied()).holdings.review
    assert review is not None and review.risk is not None
    risk = replace(review.risk, bets=bets, diversification=light)
    row = build_gauges(theme_manager.current, review.valuation, risk)
    limits = [found._limits for found in row.findChildren(ZoneBar)][1]
    # Avec surtout des fonds, le voyant reste orange : il n'y a pas non plus de zone rouge.
    assert (limits[1] > bets) is (light is Light.RED)


def test_the_overview_shows_the_value_and_the_three_lights(make: Make) -> None:
    said = shown_text(_overview(make(*_varied())))
    assert "1 000 €" in said
    for text in (
        "Poids des sociétés\n14 %\nBien",
        "Diversification\n3,6 sur 4\nBien",
        "Mouvements\n0,40 fois\nBien",
    ):
        assert text in said, text


def test_the_overview_names_what_its_total_leaves_out(make: Make) -> None:
    owned = make(purchase(LVMH), purchase(TOTAL, name="TotalEnergies SE"))
    said = shown_text(_overview(owned))
    assert "Sans cours récent, donc hors du total : TotalEnergies SE" in said


def test_ideas_do_not_depend_on_what_is_owned(make: Make) -> None:
    without, owner = make(), make(*_varied())
    assert owner.ideas == without.ideas
    assert owner.trends == without.trends


@pytest.mark.parametrize("theme_name", sorted(THEMES))
def test_in_english_in_every_theme(make: Make, theme_name: str) -> None:
    translator.set_language("en")
    page = HoldingsPage(THEMES[theme_name], make(*_varied()), on_title=print)
    said = shown_text(page)
    for text in (
        "€1,000",
        "4 lines measured, moving like 3.6 independent bets.",
        "By currency\nUS dollar",
        "One week in twenty, it would have lost more than this",
        "World stock markets: −20%",
        "This is not advice.",
        WORLD_NAME,
    ):
        assert text in said, text


class TestOpenedFunds:
    """Ce que la personne possède vraiment, une fois ses fonds ouverts."""

    def test_each_company_with_the_ways_it_is_owned(self, make: Make) -> None:
        module = make(*_varied(), contents=contents_book())
        page = _page(module)
        said = shown_text(page)
        assert "Ce que tu possèdes vraiment (estimation)" in said
        # 200 € en direct sur 1 000, et 20 % des 400 € du fonds Monde.
        assert "NVIDIA Corp.\n20,0 % en direct et à travers un fonds\n28,0 %" in said
        assert "Source: U.S. Securities and Exchange Commission (EDGAR)." in said
        # Un seul fonds : rien à comparer.
        assert "Tes fonds se ressemblent-ils ?" not in said

    @pytest.mark.parametrize(
        ("name", "expected", "is_warned"),
        [
            (SP500_NAME, f"{WORLD_NAME} et {SP500_NAME} : au moins 50 % en commun.", False),
            (
                "Amundi MSCI World UCITS ETF Acc",
                f"{WORLD_NAME} et Amundi MSCI World UCITS ETF Acc suivent le même indice.",
                True,
            ),
        ],
    )
    def test_funds_that_look_alike(
        self, make: Make, name: str, expected: str, is_warned: bool
    ) -> None:
        module = make(fund(quantity=2), fund(SP500, name), contents=contents_book())
        said = shown_text(_page(module))
        assert expected in said
        assert ("presque identiques" in said) is is_warned

    def test_two_nearly_identical_funds_are_said_to_be(self, make: Make) -> None:
        book_ = ContentsBook({"msci-world": index_contents(held("Apple Inc.", 0.9, "US", APPLE))})
        module = make(
            fund(), fund(SP500, "Vanguard FTSE Developed World UCITS ETF"), contents=book_
        )
        said = shown_text(_page(module))
        assert "autour de 90 % en commun" in said
        assert "avoir les deux n'étale pas plus ton risque" in said

    def test_a_fund_that_could_not_be_opened_is_named(self, make: Make) -> None:
        module = make(fund(), fund(SP500, "Fonds sans indice connu"), contents=contents_book())
        said = shown_text(_page(module))
        assert "Contenu inconnu, donc non compté : Fonds sans indice connu. Soit 50 %" in said

    def test_without_the_file_the_page_is_as_before(self, make: Make) -> None:
        said = shown_text(_page(make(*_varied())))
        assert "Ce que tu possèdes vraiment" not in said
        assert "Par endroit" in said

    def test_a_long_list_of_currencies_is_cut(self, make: Make) -> None:
        codes = ("USD", "EUR", "JPY", "GBP", "CHF", "CAD", "AUD", "HKD")
        shares = dict(zip(codes, (0.3, 0.2, 0.15, 0.1, 0.09, 0.07, 0.05, 0.04), strict=True))
        book_ = ContentsBook({"msci-world": index_contents(currencies=shares)})
        said = shown_text(_page(make(fund(), contents=book_)))
        assert "Franc suisse\n9 %\nAutres monnaies\n16 %" in said
        assert "Dollar canadien" not in said


def test_every_code_has_a_text() -> None:
    """Un code sans texte ferait tomber la page le jour où il apparaît."""
    assert set(PLACE_LABELS) == set(Place)
    assert set(LIGHT_TEXTS) == set(Light)
    assert set(SHOCK_TEXTS) == set(ShockKind)
    assert set(PROBLEM_TEXTS) == set(FileProblem)
    assert set(DOUBT_TEXTS) == set(LineDoubt)
    shown_elsewhere = {HoldingsState.LOCKED, HoldingsState.EMPTY, HoldingsState.READY}
    assert set(STATE_TEXTS) == set(HoldingsState) - shown_elsewhere


def test_every_text_is_translated() -> None:
    texts = {
        *(holdings_page.DISCLAIMER, SEVERAL_CURRENCIES),
        *(holdings_form.IMPOSSIBLE, holdings_form.REFUSED),
        *(text for texts in STATE_TEXTS.values() for text in texts if text),
        *(LIGHT_TEXTS | PLACE_LABELS | SHOCK_TEXTS | PROBLEM_TEXTS | CURRENCY_LABELS).values(),
        *DOUBT_TEXTS.values(),
        *fund_cards._OTHER_CURRENCIES.values(),
    }
    sources = (dashboard, holdings_brief, holdings_cards, risk_cards)
    for source in (*sources, fund_cards, holdings_page, holdings_form, holdings_import):
        for node in ast.walk(ast.parse(inspect.getsource(source))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
                (argument,) = node.args
                if isinstance(argument, ast.Constant):
                    texts.add(argument.value)
    assert texts - set(_EN_TRANSLATIONS) == set()


def test_numbers_are_typed_as_people_write_them(qt_app: QApplication) -> None:
    del qt_app
    typed = {text: typed_number(text) for text in ("1 234,5", "12.75", " 3 ", "1,2,3", "-1", "1e9")}
    assert typed == {
        "1 234,5": 1_234.5,
        "12.75": 12.75,
        " 3 ": 3,
        "1,2,3": None,
        "-1": None,
        "1e9": None,
    }
    assert [plain_number(value) for value in (None, 2.0, 0.123456, 1_030.5)] == [
        "",
        "2",
        "0,123456",
        "1030,5",
    ]
