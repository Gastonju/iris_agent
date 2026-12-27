"""Rapport annuel officiel ouvert par la personne : ce qui est gardé, calculé, montré ou refusé."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from modules.portfolio.adapters.report_reader import read_report
from modules.portfolio.company_dossier import build_own_dossier
from modules.portfolio.entities.company_accounts import CompanyAccounts, Figure
from modules.portfolio.entities.corporate_action import Verdict
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.lei import is_valid_lei
from modules.portfolio.entities.own_report import (
    OWN_FILE,
    OwnAccounts,
    ReportProblem,
    is_outdated,
)
from modules.portfolio.entities.price_history import PriceHistory, Split
from modules.portfolio.own_reports import OwnReports
from modules.portfolio.portfolio import Portfolio
from modules.portfolio.use_cases.add_report import ReportRefused, add_report, file_reports
from modules.portfolio.use_cases.quote_company import quote_from_history
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher.company_brief import write_company_brief
from shared.launcher.company_report import report_html
from shared.launcher.company_texts import CompanyTexts
from shared.launcher.own_report_card import REPORT_PROBLEMS, OwnReportCard
from shared.launcher.price_page import PricePage, Title
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import theme_manager
from tests._companies import APPLE_ISIN, COMPANIES
from tests._esef import report
from tests._holdings import UNTIL, WORLD, closes, price_book, wave
from tests._ideas import book, edition
from tests._portfolio import shown_button, shown_text, started_portfolio
from tests._securities import fund, receipt, securities_edition, share
from tests._statements import TODAY

VALMET, YARA = "FI4000074984", "NO0010208051"
VALMET_LEI, YARA_LEI = "213800D9O7FUQDH83V62", "213800WKOUWXWFJ5Z514"
_NAME = "Valmet Oyj"
_YEAR_END = date(2025, 12, 31)
_LATEST = date(2026, 5, 2)


def _accounts(*args: Any, **changes: Any) -> CompanyAccounts:
    return read_report(io.BytesIO(report(*args, **changes)))


def _company(accounts: CompanyAccounts) -> OwnAccounts:
    return OwnAccounts(VALMET, _NAME, (accounts,), is_verified=False)


def _add(
    known: OwnAccounts | None, accounts: CompanyAccounts, issuer: str = VALMET_LEI, **more: bool
) -> OwnAccounts:
    return add_report(known, _company(accounts), issuer, TODAY, **more)


# ─── Le numéro officiel ───────────────────────────────────────────────────────


class TestIssuer:
    """Le code écrit dans le rapport dit de quelle société il parle."""

    @pytest.mark.parametrize("code", [VALMET_LEI, YARA_LEI])
    def test_real_codes(self, code: str) -> None:
        assert is_valid_lei(code)
        assert not is_valid_lei(code.lower())
        assert not is_valid_lei(code[:-1])
        assert not is_valid_lei(code[1] + code[0] + code[2:])

    def test_it_is_read(self) -> None:
        assert _accounts(issuers=[VALMET_LEI]).issuer == VALMET_LEI

    @pytest.mark.parametrize(
        ("issuers", "scheme"),
        [
            ([], ""),
            ([VALMET_LEI, YARA_LEI], None),
            (["213800D9O7FUQDH83V26"], None),
            ([VALMET_LEI], "http://www.sec.gov/CIK"),
        ],
    )
    def test_a_doubtful_code_is_no_code(self, issuers: list[str], scheme: str | None) -> None:
        more = {} if scheme is None else {"scheme": scheme}
        assert _accounts(issuers=issuers, **more).issuer == ""


# ─── Ce qui est gardé ─────────────────────────────────────────────────────────


class TestAddReport:
    """Un rapport s'ajoute aux autres sans jamais mélanger deux sociétés en silence."""

    def test_a_first_report(self) -> None:
        own = _add(None, _accounts(issuers=[VALMET_LEI]))
        assert own.is_verified
        assert [period.end.year for period in own.reports[0].periods] == [2025, 2024]

    @pytest.mark.parametrize(
        ("order", "years"),
        [
            ((2025, 2024), [2025, 2024, 2023]),
            ((2024, 2025), [2025, 2024, 2023]),
            # Aucun exercice en commun : rien ne prouve que les deux se comparent.
            ((2025, 2023), [2025, 2024]),
            ((2025, 2023, 2024), [2025, 2024, 2023, 2022]),
        ],
    )
    def test_the_report_of_the_year_before_adds_a_year(
        self, order: tuple[int, ...], years: list[int]
    ) -> None:
        own = None
        for year in order:
            own = _add(own, _accounts(year))
        assert own is not None
        periods = file_reports(own.reports, TODAY).accounts.periods
        assert [period.end.year for period in periods] == years

    def test_the_same_year_is_replaced(self) -> None:
        corrected = _accounts(Revenue=2_600)
        own = _add(_add(None, _accounts()), corrected)
        assert own.reports == (corrected,)

    def test_only_a_few_reports_are_kept(self) -> None:
        own = None
        for year in range(2014, 2026):
            own = _add(own, _accounts(year))
        assert own is not None
        assert [known.periods[0].end.year for known in own.reports] == [*range(2025, 2019, -1)]

    @pytest.mark.parametrize("issuer", [VALMET_LEI, ""])
    def test_the_report_of_another_company_needs_a_confirmation(self, issuer: str) -> None:
        """Sans numéro officiel, c'est celui du premier rapport qui sert de référence."""
        known = None if issuer else _add(None, _accounts(issuers=[VALMET_LEI]), "")
        other = _accounts(2024, issuers=[YARA_LEI])
        with pytest.raises(ReportRefused) as refused:
            _add(known, other, issuer)
        assert refused.value.problem is ReportProblem.OTHER_COMPANY
        assert not _add(known, other, issuer, is_sure=True).is_verified

    def test_it_is_verified_only_when_every_report_says_so(self) -> None:
        silent = _add(None, _accounts(2024))
        assert not silent.is_verified
        assert not _add(silent, _accounts(issuers=[VALMET_LEI])).is_verified
        assert not _add(None, _accounts(issuers=[VALMET_LEI]), "").is_verified

    def test_figures_of_another_company_are_never_linked(self) -> None:
        """Même confirmé à tort, un autre rapport ne donne pas une fausse croissance."""
        own = _add(_add(None, _accounts()), _accounts(2024, size=7), is_sure=True)
        years = file_reports(own.reports, TODAY).accounts.periods
        assert [period.end.year for period in years] == [2025, 2024]

    @pytest.mark.parametrize(
        "changes", [{"Assets": 9_999}, {"year": 2026}, {"Assets": -5_000}], ids=str
    )
    def test_contradictions_are_refused(self, changes: dict[str, int]) -> None:
        accounts = _accounts(**changes)
        with pytest.raises(ReportRefused) as refused:
            _add(None, accounts)
        assert refused.value.problem is ReportProblem.INCOHERENT


class TestDates:
    """Le fichier ne dit pas quand il est sorti : la date retenue ne flatte jamais la fiche."""

    @pytest.mark.parametrize(
        ("known_on", "published"),
        [(TODAY, _LATEST), (date(2026, 3, 2), date(2026, 3, 2))],
    )
    def test_the_latest_day_allowed_by_law(self, known_on: date, published: date) -> None:
        filed = file_reports((_accounts(),), known_on)
        assert (filed.filing.published, filed.filing.source) == (published, OWN_FILE)

    @pytest.mark.parametrize(
        ("splits", "broken_on", "verdicts"),
        [
            ((), None, []),
            ((Split(date(2025, 6, 1), 2.0),), date(2025, 6, 1), []),
            ((Split(date(2026, 9, 1), 2.0),), None, [Verdict.SPLIT]),
            # Peut-être déjà comptée dans les comptes, peut-être pas.
            ((Split(date(2026, 3, 1), 2.0),), None, [Verdict.UNKNOWN]),
            ((), date(2026, 9, 1), [Verdict.UNKNOWN]),
        ],
    )
    def test_a_split_after_the_accounts(
        self, splits: tuple[Split, ...], broken_on: date | None, verdicts: list[Verdict]
    ) -> None:
        known = PriceHistory(UNTIL, 30.5, (30.5,), splits, broken_on)
        quote = quote_from_history(known, _YEAR_END, _LATEST)
        assert (quote.price, quote.currency, quote.day) == (Decimal("30.5"), "EUR", UNTIL)
        assert [jump.verdict for jump in quote.jumps or ()] == verdicts


# ─── La fiche ─────────────────────────────────────────────────────────────────


Make = Callable[..., Portfolio]
_LIST = (
    replace(share(VALMET, _NAME, 44), issuer=VALMET_LEI),
    replace(share(YARA, "Yara International ASA", 42), issuer=YARA_LEI),
    share(APPLE_ISIN, "Apple Inc."),
    share("JP3633400001", "Toyota Motor Corp."),
    receipt("US9168872086", "Valmet Oyj (ADR)"),
    fund(WORLD, "iShares Core MSCI World UCITS ETF USD (Acc)"),
)


@pytest.fixture
def make(qt_app: QApplication, tmp_path: Path) -> Iterator[Make]:
    """Un vrai module, avec une année de cours, 50 € à la fin, et la liste officielle des titres."""
    del qt_app
    made: list[Portfolio] = []

    def _make(folder: str = "pc", history: Mapping[str, Any] | None = None) -> Portfolio:
        known = price_book({s.isin: [*closes(wave(n + 1))[:-1], 50.0] for n, s in enumerate(_LIST)})
        if history is not None:
            changed = replace(known.histories[VALMET], **history)
            known = replace(known, histories={**known.histories, VALMET: changed})
        units = {**dict.fromkeys(Currency, 1.25), "EUR": 1.0, "NOK": 11.5}
        online = edition(
            tmp_path / f"robot{len(made)}",
            book(),
            prices=known,
            rates={week: units for week in known.weeks},
            companies=COMPANIES,
        )
        module = started_portfolio(
            tmp_path / folder,
            online,
            securities=securities_edition(tmp_path / f"list{len(made)}", _LIST),
        )
        module.companies.open()
        module.securities.open()
        made.append(module)
        return module

    yield _make
    for module in made:
        module.stop()
    translator.set_language(DEFAULT_LANGUAGE)


def _file(folder: Path, content: bytes, name: str = "rapport.xhtml") -> Path:
    path = folder / name
    path.write_bytes(content)
    return path


def _open(module: Portfolio, path: Path, isin: str = VALMET, name: str = _NAME) -> OwnReports:
    reports = module.companies.own_reports
    reports.add(isin, name, path)
    return reports


def _document(module: Portfolio, isin: str = VALMET) -> Mapping[str, Any]:
    module.companies.show(isin)
    sheet = module.companies.sheet
    assert sheet is not None
    assert sheet.status is ModuleStatus.RUNNING
    return sheet.document


def _metric(document: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    found: Mapping[str, Any] = next(
        metric
        for part in document.values()
        if isinstance(part, Mapping)
        for metric in part.get("metrics", ())
        if metric["id"] == name
    )
    return found


class TestSheet:
    """La fiche faite avec ce fichier."""

    def test_a_company_becomes_known(self, make: Make, tmp_path: Path) -> None:
        module = make()
        assert not module.companies.knows(VALMET)
        reports = _open(module, _file(tmp_path, report(issuers=[VALMET_LEI])))
        assert module.companies.knows(VALMET)
        assert reports.years(VALMET) == (_YEAR_END, date(2024, 12, 31))
        document = _document(module)
        assert document["own_report"] == {"is_verified": True, "is_outdated": False}
        assert document["company_overview"]["name"] == _NAME
        # 250 millions de bénéfice, 25 € par action : dix millions d'actions à 50 €.
        assert float(_metric(document, "market_cap")["value"]) == pytest.approx(500_000_000)
        assert float(_metric(document, "price_to_earnings")["value"]) == pytest.approx(2)
        assert "market" in document

    def test_the_official_archive_works_too(self, make: Make, tmp_path: Path) -> None:
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as files:
            files.writestr("reports/valmet.xhtml", report())
        module = make()
        _open(module, _file(tmp_path, archive.getvalue(), "rapport.zip"))
        assert module.companies.knows(VALMET)

    def test_the_price_is_turned_into_the_currency_of_the_accounts(
        self, make: Make, tmp_path: Path
    ) -> None:
        module = make()
        _open(module, _file(tmp_path, report(currency="NOK")), YARA, "Yara International ASA")
        # Un euro vaut 11,50 couronnes d'essai.
        value = _metric(_document(module, YARA), "market_cap")["value"]
        assert float(value) == pytest.approx(5_750_000_000)

    def test_old_accounts_are_never_compared_with_a_recent_price(
        self, make: Make, tmp_path: Path
    ) -> None:
        module = make()
        reports = _open(module, _file(tmp_path, report(2023)))
        document = _document(module)
        assert document["own_report"]["is_outdated"]
        assert _metric(document, "market_cap")["value"] is None
        assert _metric(document, "price_to_earnings")["value"] is None
        assert _metric(document, "net_margin")["value"] is not None
        assert (document["market"]["moves"], document["market"]["usual_multiple"]) == ([], None)
        texts = CompanyTexts(document)
        assert "Un rapport plus récent est déjà sorti" in texts.period
        assert texts.facts()[0][1:] == ("–", "comptes trop anciens")
        # Le rapport récent règle tout.
        reports.add(VALMET, _NAME, _file(tmp_path, report(2025)))
        document = _document(module)
        assert _metric(document, "market_cap")["value"] is not None
        assert "Un rapport plus récent" not in CompanyTexts(document).period

    @pytest.mark.parametrize(
        ("today", "expected"), [(date(2027, 5, 2), False), (date(2027, 5, 3), True)]
    )
    def test_the_next_report_is_out_at_the_latest(self, today: date, expected: bool) -> None:
        assert is_outdated(_YEAR_END, today) is expected

    def test_without_prices_there_is_still_a_sheet(self) -> None:
        own = _add(None, _accounts())
        dossier = build_own_dossier(own, TODAY, None, (Currency.EURO, None))
        assert dossier is not None
        assert dossier.document["company_overview"]["price"] is None
        assert "market" not in dossier.document

    def test_a_doubtful_split_gives_no_value(self, make: Make, tmp_path: Path) -> None:
        module = make(history={"splits": (Split(date(2026, 3, 2), 2.0),)})
        _open(module, _file(tmp_path, report()))
        assert _metric(_document(module), "market_cap")["value"] is None

    def test_a_proven_split_is_counted(self, make: Make, tmp_path: Path) -> None:
        module = make(history={"splits": (Split(date(2026, 9, 1), 2.0),)})
        _open(module, _file(tmp_path, report()))
        value = _metric(_document(module), "market_cap")["value"]
        assert float(value) == pytest.approx(1_000_000_000)

    def test_no_date_is_announced_for_the_next_report(self, make: Make, tmp_path: Path) -> None:
        module = make()
        _open(module, _file(tmp_path, report()))
        document = _document(module)
        assert "Prochains comptes" not in " ".join(CompanyTexts(document).study.ahead())

    def test_iris_accounts_come_before_an_opened_report(self, make: Make, tmp_path: Path) -> None:
        module = make()
        _open(module, _file(tmp_path, report()), APPLE_ISIN, "Apple Inc.")
        assert "own_report" not in _document(module, APPLE_ISIN)

    def test_the_sheet_says_where_the_figures_come_from(self, make: Make, tmp_path: Path) -> None:
        module = make()
        path = _file(tmp_path, report())
        reports = _open(module, path)
        texts = CompanyTexts(_document(module))
        assert texts.report == ""
        assert "lu dans le rapport que tu as ouvert" in texts.period
        assert "n'a pas pu vérifier" in texts.period
        reports.add(VALMET, _NAME, _file(tmp_path, report(issuers=[VALMET_LEI])))
        document = _document(module)
        assert "est bien celui de cette société" in CompanyTexts(document).period
        for written in (
            report_html(CompanyTexts(document), ()),
            write_company_brief(document, ())[0],
        ):
            assert "un fichier ouvert sur ce PC" in written
            assert OWN_FILE not in written
            assert "publiés le" not in written


# ─── Ce PC ────────────────────────────────────────────────────────────────────


class TestFolder:
    """Les comptes restent sur ce PC, et survivent à Iris."""

    def test_they_are_still_there_the_next_day(self, make: Make, tmp_path: Path) -> None:
        path = _file(tmp_path, report(issuers=[VALMET_LEI]))
        first = _open(make(), path).find(VALMET)
        path.unlink()
        assert first is not None
        assert make().companies.own_reports.find(VALMET) == first
        assert first.reports[0].periods[0].origins[Figure.REVENUE].tag == "Revenue"

    def test_they_can_be_removed(self, make: Make, tmp_path: Path) -> None:
        module = make()
        reports = _open(module, _file(tmp_path, report()))
        reports.remove(VALMET)
        assert not module.companies.knows(VALMET)
        assert make().companies.own_reports.find(VALMET) is None

    @pytest.mark.parametrize(
        "spoil",
        [
            lambda row: row.update(isin="FI4000074985"),
            lambda row: row.update(reports=[]),
            lambda row: row.update(is_verified="oui"),
            lambda row: row["reports"][0]["periods"][0]["figures"].update(assets=1.0),
        ],
    )
    def test_a_damaged_copy_is_left_out(
        self, tmp_path: Path, qt_app: QApplication, spoil: Callable[[dict[str, Any]], None]
    ) -> None:
        del qt_app
        reports = OwnReports(tmp_path, run=lambda work: work(), today=lambda: TODAY)
        for isin in (VALMET, YARA):
            reports.add(isin, _NAME, _file(tmp_path, report()))
        path = tmp_path / "own_reports.json"
        rows = json.loads(path.read_text("utf-8"))
        spoil(rows[0])
        path.write_text(json.dumps(rows), "utf-8")
        again = OwnReports(tmp_path)
        assert again.find(VALMET) is None
        assert again.find(YARA) is not None

    def test_a_disk_that_refuses_is_said(
        self, qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        del qt_app
        reports = OwnReports(tmp_path, run=lambda work: work(), today=lambda: TODAY)
        monkeypatch.setattr(reports._file, "save", lambda _: False)
        reports.add(VALMET, _NAME, _file(tmp_path, report()))
        assert reports.problem(VALMET) == ReportProblem.NOT_SAVED
        assert reports.find(VALMET) is None

    @pytest.mark.parametrize("content", [b"%PDF-1.7", b"", b"<html/>", b"PK\x03\x04abime"])
    def test_something_else_is_refused(
        self, qt_app: QApplication, tmp_path: Path, content: bytes
    ) -> None:
        del qt_app
        reports = OwnReports(tmp_path, run=lambda work: work(), today=lambda: TODAY)
        reports.add(VALMET, _NAME, _file(tmp_path, content))
        assert reports.problem(VALMET) == ReportProblem.UNREADABLE
        assert reports.problem(YARA) is None
        assert not reports.is_reading(VALMET)

    def test_an_unexpected_error_does_not_block_the_next_try(
        self, qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        del qt_app

        def broken(_: object) -> CompanyAccounts:
            raise MemoryError

        reports = OwnReports(tmp_path, run=lambda work: work(), today=lambda: TODAY)
        path = _file(tmp_path, report())
        with monkeypatch.context() as patch:
            patch.setattr("modules.portfolio.own_reports.read_report", broken)
            with pytest.raises(MemoryError):
                reports.add(VALMET, _NAME, path)
        assert reports.problem(VALMET) == ReportProblem.UNREADABLE
        reports.add(VALMET, _NAME, path)
        assert reports.find(VALMET) is not None

    def test_two_reports_are_not_read_at_once(self, qt_app: QApplication, tmp_path: Path) -> None:
        del qt_app
        waiting: list[Callable[[], None]] = []
        reports = OwnReports(tmp_path, run=waiting.append, today=lambda: TODAY)
        path = _file(tmp_path, report())
        reports.add(VALMET, _NAME, path)
        assert reports.is_reading(VALMET)
        reports.add(YARA, _NAME, path)
        assert len(waiting) == 1
        waiting.pop()()
        assert reports.find(VALMET) is not None
        assert reports.find(YARA) is None


# ─── La page ──────────────────────────────────────────────────────────────────


def _nothing() -> None:
    return None


def _page(module: Portfolio, isin: str = VALMET, kind: str = "share") -> PricePage:
    title = Title(isin, _NAME, kind, "kept" if kind == "fund" else None)
    return PricePage(theme_manager.current, module, title, on_back=_nothing, on_company=_nothing)


def _has_card(page: QWidget) -> bool:
    return any(card.isVisibleTo(page) for card in page.findChildren(OwnReportCard))


class TestPage:
    """De quoi ouvrir le fichier, là où les comptes manquent."""

    @pytest.mark.parametrize(
        ("isin", "kind", "is_shown"),
        [
            (VALMET, "share", True),
            # Iris a déjà ses comptes, le pays n'a pas ce fichier, ou ce n'est pas une action.
            (APPLE_ISIN, "share", False),
            ("JP3633400001", "share", False),
            ("US9168872086", "receipt", False),
            (WORLD, "fund", False),
        ],
    )
    def test_only_where_it_can_help(self, make: Make, isin: str, kind: str, is_shown: bool) -> None:
        assert _has_card(_page(make(), isin, kind)) is is_shown

    def test_from_the_file_to_the_accounts(
        self, make: Make, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = _page(make())
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: ("", ""))
        shown_button(page, "Ouvrir son rapport annuel").click()
        assert "Iris n'a pas les comptes de cette société" in shown_text(page)
        path = _file(tmp_path, report(issuers=[VALMET_LEI]))
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
        shown_button(page, "Ouvrir son rapport annuel").click()
        assert "Exercices lus : 2025, 2024." in shown_text(page)
        assert shown_button(page, "Voir ses comptes")
        older = _file(tmp_path, report(2024), "ancien.xhtml")
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(older), ""))
        shown_button(page, "Ouvrir un autre rapport").click()
        assert "Exercices lus : 2025, 2024, 2023." in shown_text(page)
        shown_button(page, "Retirer").click()
        assert shown_button(page, "Ouvrir son rapport annuel")

    def test_the_wrong_company_is_kept_only_when_confirmed(
        self, make: Make, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        module = make()
        page = _page(module)
        path = _file(tmp_path, report(issuers=[YARA_LEI]))
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
        shown_button(page, "Ouvrir son rapport annuel").click()
        assert "n'est pas celui de cette société" in shown_text(page)
        assert not module.companies.knows(VALMET)
        shown_button(page, "C'est la bonne société : le garder").click()
        assert module.companies.knows(VALMET)
        assert "n'est pas celui de cette société" not in shown_text(page)
        assert "n'a pas pu vérifier" in CompanyTexts(_document(module)).period

    def test_a_pdf_is_explained(
        self, make: Make, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = _page(make())
        path = _file(tmp_path, b"%PDF-1.7", "rapport.zip")
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(path), ""))
        shown_button(page, "Ouvrir son rapport annuel").click()
        assert "pas le PDF" in shown_text(page)

    def test_every_problem_has_a_sentence_in_both_languages(self) -> None:
        assert {problem.value for problem in ReportProblem} == REPORT_PROBLEMS.keys()
        assert all(text in _EN_TRANSLATIONS for text in REPORT_PROBLEMS.values())

    def test_the_delay_is_the_one_of_the_law(self) -> None:
        assert _LATEST - _YEAR_END == timedelta(days=122)
