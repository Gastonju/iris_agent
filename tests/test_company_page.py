"""Tests de la fiche d'une société : ses phrases, sa page, et le rapport à enregistrer."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from modules.portfolio.adapters.profile_export import (
    DISCLAIMER,
    export_holders,
    export_insiders,
    export_profile,
)
from modules.portfolio.entities import wording
from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.currency import Currency
from modules.portfolio.portfolio import Portfolio
from modules.portfolio.use_cases.anomaly_catalog import ANOMALIES
from modules.portfolio.use_cases.build_financial_profile import build_financial_profile
from modules.portfolio.use_cases.metric_catalog import CATALOG
from modules.portfolio.use_cases.sector_catalog import sector_profile
from modules.portfolio.use_cases.sum_up_insiders import sum_up_insiders
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.company_texts import COMPANY_TEXTS
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import company_page, company_report, company_study, company_texts
from shared.launcher.company_page import CompanyPage
from shared.launcher.company_report import report_html, save_report
from shared.launcher.company_study import VoiceTexts
from shared.launcher.company_texts import CATEGORY_LABELS, DASH, CompanyTexts
from shared.launcher.ideas_page import IdeasPage, big_money, percent
from shared.launcher.overview_page import IDEAS
from shared.launcher.portfolio_screen import PortfolioScreen
from shared.launcher.securities_page import SecuritiesPage
from shared.ui_theme.theme import THEMES, theme_manager
from tests._companies import (
    APPLE,
    APPLE_ISIN,
    COMPANIES,
    FIGMA,
    JPMORGAN,
    JPMORGAN_ISIN,
    MICROSOFT,
    MICROSOFT_ISIN,
    TOTAL,
    CompanyBench,
    holder_book,
    insider_book,
)
from tests._ideas import book, edition, idea
from tests._portfolio import shown_button, shown_text, started_portfolio
from tests._reference_reports import reference_record
from tests._securities import securities_edition
from tests._statements import TODAY

_AIR_FRANCE, _RIVIAN, _SHELL = "FR001400J770", "1874178", "1306965"


def _document(company: str = APPLE, **changes: Any) -> dict[str, Any]:
    profile = build_financial_profile(reference_record(company, TODAY), TODAY)
    assert profile is not None
    return export_profile(profile) | changes


def _plain(text: str) -> str:
    return text.replace("\xa0", " ").replace("\u202f", " ")


@pytest.fixture(autouse=True)
def _french_again() -> Iterator[None]:
    yield
    translator.set_language(DEFAULT_LANGUAGE)


# ─── Les phrases ──────────────────────────────────────────────────────────────


def _told(company: str = APPLE) -> dict[str, Any]:
    known = sum_up_insiders(insider_book(), company)
    assert known is not None
    return _document(insiders=export_insiders(known, company))


def _held(company: str) -> VoiceTexts:
    (voice,) = CompanyTexts(
        _document(holders=export_holders(holder_book(), company))
    ).study.voices()
    return voice


class TestTexts:
    def test_what_insiders_bought_and_sold(self) -> None:
        (voice,) = CompanyTexts(_told()).study.voices()
        period, bought, sold = map(_plain, voice.sentences)
        assert period == "Du 1er octobre 2026 au 23 décembre 2026, d'après leurs déclarations :"
        assert bought == (
            "2 dirigeants ou administrateurs ont acheté des actions, pour ≈ 1,4 M USD."
        )
        assert sold == (
            "Un dirigeant ou administrateur en a vendu, pour ≈ 40 M USD. "
            "Part prévue à l'avance par un calendrier : 75 %."
        )

    def test_no_trade_is_said_and_silence_is_not(self) -> None:
        (voice,) = CompanyTexts(_told(MICROSOFT)).study.voices()
        _, bought, sold = voice.sentences
        assert (bought, sold) == (
            "Aucun dirigeant ni administrateur n'a acheté d'actions.",
            "Aucun n'en a vendu.",
        )
        assert CompanyTexts(_document()).study.voices() == ()

    def test_what_big_funds_hold_and_changed(self) -> None:
        held, moved = map(_plain, _held(APPLE).sentences)
        assert held == (
            "Au 30 septembre 2026, 6 161 grands gérants de fonds déclaraient en détenir, pour "
            "≈ 3 153,0 Md USD en tout. Les plus gros : BLACKROCK, INC. (≈ 385,0 Md USD), "
            "<b>Petit</b> (≈ 2,0 M USD)."
        )
        assert moved == (
            "En trois mois, 2 521 en ont pris davantage et 3 284 ont réduit leur part. Nombre "
            "d'actions qu'ils détiennent ensemble : −2,0 %."
        )

    def test_a_share_that_is_not_the_same_any_more_is_not_compared(self) -> None:
        assert "Iris ne compare pas avec le précédent" in _held(FIGMA).sentences[1]

    def test_who_the_company_is(self) -> None:
        texts = CompanyTexts(_document())
        assert texts.name == "Apple Inc."
        assert texts.subtitle == "Technologie · comptes en USD · normes comptables américaines"
        assert "26 septembre 2026" in texts.period
        assert texts.report.startswith("https://www.sec.gov/")

    def test_a_sheet_behind_its_latest_quarter_says_so(self) -> None:
        document = _document()
        assert "en retard" not in CompanyTexts(document).period
        document["data_quality"]["dates"]["newer_period_end"] = "2026-12-20"
        texts = CompanyTexts(document)
        assert "ses chiffres jusqu'au 20 décembre 2026" in texts.period
        assert "jusqu&#x27;au 20 décembre 2026" in report_html(texts, ())

    def test_a_french_net_debt_is_shown_as_approximate(self) -> None:
        texts = CompanyTexts(_document(_AIR_FRANCE))
        (debt,) = (row for row in texts.category("solvency") if row.name == "Dette nette")
        assert debt.value.startswith("≈ ")
        assert "placements à court terme ne sont pas repérables" in debt.note

    def test_a_french_company_does_not_claim_a_business(self) -> None:
        texts = CompanyTexts(_document(TOTAL))
        assert not texts.has_known_business
        assert texts.subtitle == "Comptes en USD · normes comptables internationales"

    def test_the_four_figures_to_know_first(self) -> None:
        price, value, sales, profit = CompanyTexts(_document()).facts()
        assert [_plain(text) for text in price] == [
            "Dernier cours",
            "358,54 $",
            "le 27 novembre 2026",
        ]
        # Un prix de référence de la SEC n'est pas un cours de clôture : la valeur est approchée.
        assert (_plain(value[1]), value[2]) == ("≈ 5 210,4 Md USD", "valeur approchée")
        assert _plain(sales[1]) == "478,8 Md USD"
        assert _plain(profit[1]) == "132,2 Md USD"

    def test_without_a_price_nothing_is_invented(self) -> None:
        document = _document()
        document["company_overview"]["price"] = None
        assert CompanyTexts(document).facts()[0] == ("Dernier cours", DASH, "aucun récent")

    def test_the_figures_of_its_business_come_first(self) -> None:
        bank = [row.name for row in CompanyTexts(_document(JPMORGAN)).angle("activity")]
        assert bank[0] == "Coefficient d'exploitation" and "Marge brute" not in bank
        factory = [row.name for row in CompanyTexts(_document()).angle("activity")]
        assert "Marge brute" in factory and "Coefficient d'exploitation" not in factory
        assert len(factory) == len(set(factory))

    def test_each_angle_has_its_own_figures(self) -> None:
        texts = CompanyTexts(_document())
        angles = [[row.name for row in texts.angle(a)] for a in ("activity", "health", "price")]
        assert "Dette nette / EBITDA" in angles[1] and "Cours / bénéfice (PER)" in angles[2]
        every = [name for angle in angles for name in angle]
        assert len(every) == len(set(every))

    def test_what_is_ahead_names_what_iris_cannot_see(self) -> None:
        checks, *_, blind = CompanyTexts(_document(_RIVIAN)).ahead()
        assert checks.startswith("Points à vérifier dans ses comptes : ")
        assert "Iris ne voit ni ses parts de marché" in blind

    def test_what_makes_no_sense_in_a_business_is_not_listed(self) -> None:
        document = _document(JPMORGAN)
        hidden = {
            metric["name"]
            for category in CATEGORY_LABELS
            for metric in document[category]["metrics"]
            if metric["status"] == "not_applicable"
        }
        texts = CompanyTexts(document)
        shown = {row.name for category in CATEGORY_LABELS for row in texts.category(category)}
        assert hidden and not hidden & shown

    def test_a_missing_figure_is_a_dash_and_says_why(self) -> None:
        rows = [
            row
            for company in (APPLE, _RIVIAN, _SHELL, TOTAL)
            for category in CATEGORY_LABELS
            for row in CompanyTexts(_document(company)).category(category)
        ]
        missing = [row for row in rows if row.value == DASH]
        assert missing and all(row.note for row in missing)
        assert any(row.note.startswith("Absent des comptes publiés : ") for row in missing)

    def test_an_approximate_figure_is_marked_and_says_why(self) -> None:
        rows = [
            row
            for company in (APPLE, _SHELL, TOTAL, _AIR_FRANCE)
            for category in CATEGORY_LABELS
            for row in CompanyTexts(_document(company)).category(category)
        ]
        approximate = [row for row in rows if row.value.startswith("≈ ")]
        assert approximate and all(row.note for row in approximate)

    @pytest.mark.parametrize(
        ("value", "unit", "currency", "expected"),
        [
            ("0.1234", "percent", None, "12,3 %"),
            ("-0.05", "points", None, "−5,0 pts"),
            ("0.021", "points", None, "+2,1 pts"),
            ("12.34", "times", None, "12,3 fois"),
            ("1.254", "times", None, "1,25 fois"),
            ("-2500000000", "money", "USD", "−2,5 Md USD"),
        ],
    )
    def test_each_unit_is_written_its_own_way(
        self, value: str, unit: str, currency: str | None, expected: str
    ) -> None:
        assert _plain(company_texts._write(value, unit, currency)) == expected

    def test_small_sums_keep_a_decimal(self) -> None:
        shown = [_plain(big_money(amount, "EUR")) for amount in (3.46e6, 34.6e6, 3.46e9)]
        assert shown == ["3,5 M EUR", "35 M EUR", "3,5 Md EUR"]

    def test_changes_say_which_way_is_better(self) -> None:
        changes = CompanyTexts(_document()).year_changes()
        by_name = {change.title.partition(" : ")[0]: change.is_better for change in changes}
        assert by_name["Marge opérationnelle"] is True
        # Moins de dette est d'ordinaire bon signe, moins d'investissement ne dit rien tout seul.
        assert by_name["Dette / actif"] is True
        assert by_name["Poids des investissements"] is None

    def test_warnings_come_with_what_tempers_them(self) -> None:
        texts = CompanyTexts(_document(_RIVIAN))
        found = texts.warnings()
        assert found and all(w.title and w.reading and w.limits for w in found)
        assert f"Points signalés : {len(found)}." in texts.checks_text()

    def test_years_go_from_the_oldest_to_the_latest(self) -> None:
        years, rows = CompanyTexts(_document()).years()
        assert years == sorted(years) and years[-1] == "2026" and len(years) <= 5
        sales = dict(rows)["Ventes"]
        assert _plain(sales[-1]) == "478,8 Md USD" and len(sales) == len(years)

    def test_what_is_drawn_and_what_is_written_are_the_same_amounts(self) -> None:
        texts = CompanyTexts(_document())
        drawn = texts.yearly_amounts()
        assert [(amount.title, list(amount.texts)) for amount in drawn] == texts.years()[1]
        for amount in drawn:
            assert len(amount.years) == len(amount.amounts) == len(amount.texts)
            for value, text in zip(amount.amounts, amount.texts, strict=True):
                assert text == (DASH if value is None else big_money(value, "USD"))

    def test_a_year_in_another_currency_is_not_put_beside_the_others(self) -> None:
        document = deepcopy(_document())
        count = len(CompanyTexts(document).years()[0])
        document["financial_statements"]["years"][-1]["currency"] = "EUR"
        assert len(CompanyTexts(document).years()[0]) == min(count, 5) - (count <= 5)

    def test_no_comparable_company_is_said(self) -> None:
        assert "Aucune société comparable" in CompanyTexts(_document()).peers_text()

    def test_an_unknown_business_is_the_reason_for_no_comparison(self) -> None:
        assert "ne disent pas son métier" in CompanyTexts(_document(TOTAL)).peers_text()

    def test_limits_name_what_public_files_never_hold(self) -> None:
        joined = "\n".join(CompanyTexts(_document(JPMORGAN)).limits())
        assert "Ratio CET1 : " in joined

    def test_another_version_is_refused(self) -> None:
        with pytest.raises(ValueError, match="version"):
            CompanyTexts(_document(format_version=2))


# ─── La page ──────────────────────────────────────────────────────────────────


@pytest.fixture
def bench(qt_app: QApplication, tmp_path: Path) -> CompanyBench:
    del qt_app
    return CompanyBench(tmp_path)


def _page(bench: CompanyBench, code: str = APPLE_ISIN) -> CompanyPage:
    sheets = bench.opened()
    page = CompanyPage(theme_manager.current, sheets, code, on_back=lambda: None)
    bench.work()
    return page


class TestPage:
    def test_it_waits_then_shows_everything(self, bench: CompanyBench) -> None:
        sheets = bench.opened()
        page = CompanyPage(theme_manager.current, sheets, APPLE_ISIN, on_back=lambda: None)
        assert "Iris prépare la fiche…" in shown_text(page)
        bench.work()
        said = shown_text(page)
        for text in (
            "Apple Inc.",
            "300,00 €",
            "La société sous cinq angles",
            "1. Son activité",
            "5. Ce qui peut changer",
            "Ce que son prix raconte",
            "Iris n'a pas de cours récent de cette action.",
            "Ce que font ses dirigeants",
            "Voir leurs déclarations",
            "Ce que font les grands fonds",
            "BLACKROCK, INC.",
            "Voir les listes officielles",
            "Ce qui s'améliore",
            "Ce qui se dégrade",
            "À vérifier dans les comptes",
            "Ses derniers exercices",
            "Iris n'est pas un conseiller financier.",
            "Market data by Sparcero",
            "EDGAR",
            "ECB statistics",
        ):
            assert text in said, text
        assert "Iris prépare la fiche…" not in said
        assert "Un dirigeant vend pour bien des raisons" in said

    def test_prices_join_the_sheet_when_they_arrive(self, bench: CompanyBench) -> None:
        bench.opened()
        bench.give_prices()
        page = CompanyPage(theme_manager.current, bench.sheets, APPLE_ISIN, on_back=lambda: None)
        bench.work()
        said = shown_text(page)
        assert "Depuis son plus haut du" in said and "Depuis un an, elle s'est payée" in said
        assert "Pire baisse : −50 %" in said
        assert "Cours d'essai" in said

    def test_a_move_is_drawn_with_the_numbers_it_is_told_with(self, bench: CompanyBench) -> None:
        bench.opened()
        bench.give_prices()
        bench.sheets.show(APPLE_ISIN)
        bench.work()
        assert bench.sheets.sheet is not None
        study = CompanyTexts(bench.sheets.sheet.document).study
        drawn, told = study.drawn_moves(), study.moves()
        assert drawn and len(drawn) == len(told)
        for move, sentence in zip(drawn, told, strict=True):
            assert sentence.startswith(move.since) and sentence.endswith(move.reading)
            for _, change, text in move.parts:
                assert _plain(text).startswith(_plain(percent(change, signed=True)))
                # « a baissé de 12 % » : le sens est dit par un mot, pas par un signe.
                assert percent(abs(change)).lstrip("+") in sentence

    def test_another_currency_changes_the_whole_story(self, bench: CompanyBench) -> None:
        bench.opened()
        bench.give_prices()
        page = CompanyPage(theme_manager.current, bench.sheets, APPLE_ISIN, on_back=lambda: None)
        bench.work()
        assert "En un an, en EUR" in shown_text(page)
        bench.currency = Currency.DOLLAR
        bench.sheets.refresh()
        # La fiche d'avant reste affichée pendant le calcul.
        assert "En un an, en EUR" in shown_text(page)
        bench.work()
        assert "En un an, en USD" in shown_text(page)

    def test_a_late_sheet_never_replaces_a_newer_one(self, bench: CompanyBench) -> None:
        bench.opened()
        bench.give_prices()
        bench.sheets.show(APPLE_ISIN)
        ask, without_prices = bench.waiting
        bench.waiting.clear()
        ask()
        without_prices()
        assert bench.sheets.sheet is not None and "market" not in bench.sheets.sheet.document
        bench.work()
        assert "market" in bench.sheets.sheet.document
        without_prices()
        assert "market" in bench.sheets.sheet.document

    def test_the_official_report_is_one_click_away(self, bench: CompanyBench) -> None:
        links = [label.text() for label in _labels(_page(bench)) if "<a href" in label.text()]
        assert any('href="https://www.sec.gov/Archives/' in text for text in links)

    def test_each_family_of_figures_has_its_button(self, bench: CompanyBench) -> None:
        page = _page(bench)
        for label, expected in (
            ("Dette", "Dette / capitaux propres"),
            ("Prix en bourse", "Cours / bénéfice (PER)"),
            ("Trésorerie", "Trésorerie libre"),
        ):
            shown_button(page, label).click()
            assert expected in shown_text(page)
            assert shown_button(page, label).isChecked()

    def test_similar_companies_are_named(self, bench: CompanyBench) -> None:
        said = shown_text(_page(bench, MICROSOFT_ISIN))
        assert "Ses semblables : FIGMA, INC. Certaines sont plus de dix fois" in said
        assert "Moins de huit sociétés comparables" in said

    def test_a_missing_sheet_can_be_asked_again(self, bench: CompanyBench) -> None:
        sheets = bench.opened()
        online = dict(bench.files)
        bench.files = {name: data for name, data in online.items() if "accounts-us" not in name}
        page = CompanyPage(theme_manager.current, sheets, APPLE_ISIN, on_back=lambda: None)
        bench.work()
        assert "Pas de fiche pour l'instant" in shown_text(page)
        bench.files = online
        shown_button(page, "Réessayer").click()
        bench.work()
        assert "Apple Inc." in shown_text(page)

    def test_a_newer_format_asks_to_update_iris(
        self, bench: CompanyBench, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(company_texts, "_FORMAT_VERSION", 0)
        assert "Mets Iris à jour" in shown_text(_page(bench))

    def test_the_sheet_of_another_company_is_never_shown(self, bench: CompanyBench) -> None:
        page = _page(bench)
        bench.sheets.show(JPMORGAN_ISIN)
        bench.work()
        assert "JPMORGAN" not in shown_text(page)

    def test_a_name_is_never_read_as_a_web_page(self, bench: CompanyBench) -> None:
        page = _page(bench)
        sheet = bench.sheets.sheet
        assert sheet is not None
        document = deepcopy(dict(sheet.document))
        document["company_overview"]["name"] = "<b>Apple</b><img src=x>"
        texts = CompanyTexts(document)
        assert "&lt;b&gt;Apple" in report_html(texts, ())
        header = page._header(texts, sheet)
        (label,) = (each for each in _labels(header) if "<img" in each.text())
        assert label.textFormat() is label.textFormat().PlainText


def test_what_insiders_did_in_english(bench: CompanyBench) -> None:
    translator.set_language("en")
    said = shown_text(_page(bench))
    for text in (
        "What its insiders are doing",
        "What big funds are doing",
        "6,161 big fund managers reported holding some, worth ≈ 3,153.0bn USD in all.",
        "Number of shares they hold together: −2.0%.",
        "2 officers or directors bought shares, for ≈ 1.4m USD.",
        "75%",
    ):
        assert text in said, text
    assert "dirigeant" not in said


def _labels(widget: QWidget) -> list[Any]:
    from PySide6.QtWidgets import QLabel

    return [label for label in widget.findChildren(QLabel) if label.isVisibleTo(widget)]


@pytest.mark.parametrize("theme_name", sorted(THEMES))
def test_the_page_in_english_in_every_theme(bench: CompanyBench, theme_name: str) -> None:
    translator.set_language("en")
    sheets = bench.opened()
    page = CompanyPage(THEMES[theme_name], sheets, JPMORGAN_ISIN, on_back=lambda: None)
    bench.work()
    said = shown_text(page)
    for text in ("Bank", "Efficiency ratio", "What is improving", "€250.00", "CET1 ratio: "):
        assert text in said, text
    leftovers = [french for french in COMPANY_TEXTS if len(french) > 20 and french in said]
    assert not leftovers


# Ce qu'il reste à une page dans une fenêtre de 980 px. Les tests n'ont pas de police : les largeurs
# des textes y sont imposées.
_ROOM = 664


def test_the_two_lists_of_changes_go_one_under_the_other_in_a_small_window(
    bench: CompanyBench,
) -> None:
    page = _page(bench)
    titles = ("Ce qui s'améliore", "Ce qui se dégrade")
    cards = [label.parentWidget() for label in _labels(page) if label.text() in titles]
    assert len(cards) == 2
    for card in cards:
        card.setMinimumWidth(374)
    assert cards[0].parentWidget().minimumSizeHint().width() <= _ROOM


def test_five_years_of_accounts_fit_in_a_small_window(bench: CompanyBench) -> None:
    table = QWidget()
    grid = _page(bench)._grid(QVBoxLayout(table), ["2022", "2023", "2024", "2025", "2026"])
    grid.addWidget(QLabel(), 1, 0)
    for label in table.findChildren(QLabel):
        label.setMinimumWidth(70)  # un montant courant, comme « −20m USD »
    assert table.minimumSizeHint().width() <= _ROOM - 40  # moins les marges de la carte


# ─── Le rapport à enregistrer ─────────────────────────────────────────────────


class TestReport:
    def test_it_says_the_same_as_the_page(self) -> None:
        texts = CompanyTexts(_document())
        html = report_html(texts, ("Source : X",))
        assert all(label in html for label in ("Rentabilité", "Dette", "Prix en bourse"))
        assert texts.disclaimer.replace("'", "&#x27;") in html
        assert "Source : X" in html and texts.report in html
        assert "Fiche calculée par Iris le " in html

    def test_what_insiders_did_is_in_it_when_it_is_known(self) -> None:
        told = report_html(CompanyTexts(_told()), ())
        assert "Ce que font ses dirigeants" in told and "action=getcompany&amp;CIK=320193" in told
        assert "Ce que font ses dirigeants" not in report_html(CompanyTexts(_document()), ())

    def test_the_name_of_a_fund_is_never_read_as_a_web_page(self) -> None:
        texts = CompanyTexts(_document(holders=export_holders(holder_book(), APPLE)))
        assert "&lt;b&gt;Petit&lt;/b&gt;" in report_html(texts, ())

    def test_a_pdf_is_written(self, qt_app: QApplication, tmp_path: Path) -> None:
        del qt_app
        path = tmp_path / "Apple Inc.pdf"
        path.write_bytes(b"ancien")
        assert save_report(CompanyTexts(_document()), (), path)
        assert path.read_bytes().startswith(b"%PDF-")
        assert [found.name for found in tmp_path.iterdir()] == [path.name]

    def test_a_failed_write_keeps_the_old_file(
        self, qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        del qt_app
        path = tmp_path / "rapport.pdf"
        path.write_bytes(b"ancien")
        texts = CompanyTexts(_document())
        assert not save_report(texts, (), tmp_path / "absent" / "rapport.pdf")
        # Un disque plein : rien d'écrit, ou un début de fichier.
        for written in (b"", b"%PDF-1.4\n1 0 obj"):
            monkeypatch.setattr(
                company_report, "_print", lambda *args, w=written: args[2].write_bytes(w)
            )
            assert not save_report(texts, (), path)
        assert path.read_bytes() == b"ancien"
        assert [found.name for found in tmp_path.iterdir()] == [path.name]

    @pytest.mark.parametrize(
        ("chosen", "said"),
        [
            ("rapport.pdf", "Enregistré"),
            ("absent/rapport.pdf", "Impossible d'écrire ce fichier"),
            ("", "Enregistrer en PDF"),
        ],
    )
    def test_the_button_asks_where_and_says_what_happened(
        self,
        bench: CompanyBench,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        chosen: str,
        said: str,
    ) -> None:
        proposed: list[str] = []

        def ask(_parent: QWidget, _title: str, path: str, _kinds: str) -> tuple[str, str]:
            proposed.append(Path(path).name)
            return (str(tmp_path / chosen) if chosen else "", "")

        monkeypatch.setattr(QFileDialog, "getSaveFileName", ask)
        page = _page(bench)
        button = shown_button(page, "Enregistrer en PDF")
        button.click()
        assert button.text() == said
        assert proposed == ["Apple Inc.pdf"]


# ─── Comment on y arrive ──────────────────────────────────────────────────────


@pytest.fixture
def module(qt_app: QApplication, tmp_path: Path) -> Iterator[Portfolio]:
    del qt_app
    found = book(ideas=(idea(APPLE, isin=APPLE_ISIN), idea("2")))
    files = edition(tmp_path / "robot", found, companies=COMPANIES)
    made = started_portfolio(
        tmp_path / "pc", files, securities=securities_edition(tmp_path / "titles")
    )
    yield made
    made.stop()


def _shows(screen: QWidget, kind: type[QWidget]) -> bool:
    return any(page.isVisibleTo(screen) for page in screen.findChildren(kind))


class TestWay:
    def test_from_an_idea_and_back(self, module: Portfolio) -> None:
        screen = PortfolioScreen(theme_manager.current, module, lambda: None)
        shown_button(screen, IDEAS).click()
        shown_button(screen, "Voir la liste").click()
        buttons = [
            button
            for button in screen.findChildren(QPushButton)
            if button.text() == "Voir sa fiche" and button.isVisibleTo(screen)
        ]
        # L'autre idée porte sur une société dont les comptes ne sont pas là.
        assert len(buttons) == 1
        buttons[0].click()
        assert _shows(screen, CompanyPage) and not _shows(screen, IdeasPage)
        assert "Apple Inc." in shown_text(screen)
        shown_button(screen, "← Retour").click()
        assert _shows(screen, IdeasPage) and not _shows(screen, CompanyPage)
        # La liste est restée ouverte : la personne reprend là où elle en était.
        assert shown_button(screen, "Voir sa fiche")

    def test_from_a_search_which_is_still_there_on_the_way_back(self, module: Portfolio) -> None:
        screen = PortfolioScreen(theme_manager.current, module, lambda: None)
        shown_button(screen, "Actions et ETF").click()
        search = next(page for page in screen.findChildren(SecuritiesPage))
        search._field.setText("apple")
        search._field.returnPressed.emit()
        button = shown_button(screen, "Voir sa fiche")
        assert button.accessibleName() == "Voir la fiche de Apple Inc."
        button.click()
        assert _shows(screen, CompanyPage)
        shown_button(screen, "← Retour").click()
        fields = [p._field.text() for p in screen.findChildren(SecuritiesPage)]
        assert fields[-1] == "apple"
        assert shown_button(screen, "Voir sa fiche")

    def test_an_etf_has_no_sheet(self, module: Portfolio) -> None:
        screen = PortfolioScreen(theme_manager.current, module, lambda: None)
        shown_button(screen, "Actions et ETF").click()
        search = next(page for page in screen.findChildren(SecuritiesPage))
        search._field.setText("msci world")
        search._field.returnPressed.emit()
        assert "MSCI World" in shown_text(screen)
        assert "Voir sa fiche" not in {b.text() for b in search.findChildren(QPushButton)}


# ─── Rien d'oublié en anglais ─────────────────────────────────────────────────


def test_every_text_of_the_page_is_translated() -> None:
    texts = {*CATEGORY_LABELS.values(), *(title for title, _ in company_texts._YEARLY_FIGURES)}
    study = company_study
    for known in (study._MOVES, study._FALL_CAUSES, study._RISE_CAUSES, study._RANGES):
        texts.update(known.values())
    texts |= {*study._NEEDS.values(), *study._NO_EXPECTATION.values(), study._BOTH}
    texts |= {"Depuis son plus haut du {day}", "Depuis le {day}"}
    texts |= {sentence for side in study._INSIDERS.values() for sentence in side}
    for source in (company_page, company_report, company_study, company_texts):
        for node in ast.walk(ast.parse(inspect.getsource(source))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
                (argument,) = node.args
                if isinstance(argument, ast.Constant):
                    texts.add(argument.value)
    assert len(texts) > 50
    assert texts - set(_EN_TRANSLATIONS) == set()


def _engine_texts() -> Iterator[str]:
    """Tout ce que le moteur peut écrire dans une fiche."""
    for metric in CATALOG:
        yield from (metric.name, metric.meaning)
    for rule in ANOMALIES:
        yield from (rule.name, rule.explanation, rule.limits)
    for business in BusinessType:
        for missing in sector_profile(business).missing:
            yield from (missing.name, missing.why)
    for known in (
        wording.BUSINESS_NAMES,
        wording.REASONS,
        wording.CAVEATS,
        wording.PEER_CAVEATS,
        wording.QUANTITY_NAMES,
    ):
        yield from known.values()
    for readings in wording.READINGS.values():
        yield from readings
    yield DISCLAIMER


def test_every_text_of_the_engine_is_translated() -> None:
    """Un indicateur ajouté sans sa traduction s'afficherait en français dans une fiche anglaise."""
    wanted = set(_engine_texts())
    assert wanted - set(COMPANY_TEXTS) - set(_EN_TRANSLATIONS) == set()
    assert set(COMPANY_TEXTS) - wanted == set(), "traductions qui ne servent plus"
    assert not set(COMPANY_TEXTS) & set(_EN_TRANSLATIONS)
