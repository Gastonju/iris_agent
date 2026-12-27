"""Les sociétés publiées par la tâche de nuit, relues par l'application, et leur fiche."""

from __future__ import annotations

import json
from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

from modules.portfolio.adapters.company_feed import (
    CompanyFeed,
    UnreadableCompany,
    gather_company,
)
from modules.portfolio.adapters.published_accounts import UnreadableAccounts
from modules.portfolio.adapters.published_groups import (
    UnreadableGroup,
    group_of,
    read_member,
    same_business,
    write_member,
)
from modules.portfolio.adapters.published_quotes import (
    UnreadableDirectory,
    read_directory,
    write_directory,
)
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.listed_company import ListedCompany
from modules.portfolio.entities.rate_book import RateBook
from shared.module_status import ModuleStatus
from tests._companies import (
    APPLE,
    APPLE_ISIN,
    COMPANIES,
    FIGMA,
    FIGMA_ISIN,
    JPMORGAN_ISIN,
    LOREAL,
    MICROSOFT,
    MICROSOFT_ISIN,
    QUOTED_ON,
    RATES,
    TOTAL,
    CompanyBench,
    group_files,
    quote,
)
from tests._reference_reports import reference_entries
from tests._statements import TODAY


def _through_a_file(content: Any) -> Any:
    return json.loads(json.dumps(content))


class TestGroups:
    """Les comptes américains, rangés par grand métier."""

    @pytest.mark.parametrize(
        ("sic", "group"), [("3571", "35"), ("7372", "73"), ("100", "01"), ("", "00")]
    )
    def test_the_first_two_digits_name_the_group(self, sic: str, group: str) -> None:
        assert group_of(sic) == group

    def test_a_company_comes_back_as_it_was(self) -> None:
        content = _through_a_file(group_files(COMPANIES)["35"])
        record = read_member(APPLE, content, TODAY)
        assert (record.name, record.sic, record.quote) == ("Apple Inc.", "3571", None)
        assert record.history.years[0].end == date(2026, 9, 26)

    def test_a_report_published_later_does_not_exist_yet(self) -> None:
        content = group_files(COMPANIES)["35"]
        assert read_member(APPLE, content, TODAY).history.years
        assert not read_member(APPLE, content, date(2020, 1, 1)).history.years

    @pytest.mark.parametrize(
        "spoil",
        [
            lambda entry: entry.pop("sic"),
            lambda entry: entry.update(sic=3571),
            lambda entry: entry.update(years=None),
        ],
    )
    def test_a_damaged_company_is_refused(self, spoil: Callable[[dict[str, Any]], object]) -> None:
        content = deepcopy(group_files(COMPANIES)["35"])
        spoil(content[APPLE])
        with pytest.raises(UnreadableGroup):
            read_member(APPLE, content, TODAY)

    def test_an_absent_company_and_damaged_accounts_are_refused(self) -> None:
        content = deepcopy(group_files(COMPANIES)["35"])
        with pytest.raises(UnreadableGroup):
            read_member("1", content, TODAY)
        content[APPLE]["years"]["published"] = "hier"
        with pytest.raises(UnreadableAccounts):
            read_member(APPLE, content, TODAY)

    def test_companies_are_alike_when_they_have_the_same_code(self) -> None:
        content = {
            "1": write_member("7372", None, None),
            "2": write_member("7372", None, None),
            "3": write_member("7371", None, None),
            "4": write_member("", None, None),
            "5": write_member("", None, None),
        }
        assert same_business("1", content) == ("2",)
        # Deux métiers inconnus ne sont pas le même métier.
        assert same_business("4", content) == ()


class TestDirectory:
    """Où sont les comptes de chaque société, et ses cours."""

    def test_it_comes_back_as_it_was(self) -> None:
        jumps = (PriceJump(date(2026, 6, 9), date(2026, 6, 10), Verdict.SPLIT, 10.0, "sec"),)
        split = ListedCompany("1", "35", {"US67066G1040": quote("12.5", jumps=jumps)})
        written = (*COMPANIES, split)
        directory = read_directory(_through_a_file(write_directory(written, RATES)), TODAY)
        assert tuple(directory.companies.values()) == written
        assert directory.rates.change("EUR", "USD", QUOTED_ON) == 1.25

    def test_a_company_is_found_by_its_title_or_its_number(self) -> None:
        directory = read_directory(write_directory(COMPANIES, RATES), TODAY)
        by_title, by_number = directory.find(APPLE_ISIN), directory.find(APPLE)
        assert by_title is by_number is not None
        assert directory.find("US0000000000") is None

    def test_a_french_company_without_a_price_is_still_found(self) -> None:
        quiet = ListedCompany(TOTAL, "fr", {})
        directory = read_directory(write_directory([quiet], RATES), TODAY)
        assert directory.find(TOTAL) == quiet

    @pytest.mark.parametrize(
        "spoil",
        [
            lambda content: content.update(version=0),
            lambda content: content.update(companies={}),
            lambda content: content["companies"].update({"abc": ["35", []]}),
            lambda content: content["companies"].update({"012": ["35", []]}),
            lambda content: content["companies"][APPLE].__setitem__(0, "../x"),
            lambda content: content["companies"][APPLE][1][0].__setitem__(0, "US0378331006"),
            lambda content: content["companies"][APPLE][1][0].__setitem__(1, -5),
            lambda content: content["companies"][APPLE][1][0].__setitem__(1, True),
            lambda content: content["companies"][APPLE][1][0].__setitem__(1, float("nan")),
            lambda content: content["companies"][APPLE][1][0].__setitem__(2, "2026-12-27"),
            lambda content: content["companies"][APPLE][1][0].__setitem__(3, "guess"),
            lambda content: content["companies"][APPLE][1][0].__setitem__(4, ""),
            lambda content: content["companies"][APPLE][1][0].__setitem__(5, 1),
            lambda content: content["companies"][APPLE][1][0].pop(),
            lambda content: content["companies"].update({"9": content["companies"][APPLE]}),
        ],
    )
    def test_one_impossible_line_refuses_it_all(
        self, spoil: Callable[[dict[str, Any]], object]
    ) -> None:
        content = _through_a_file(write_directory(COMPANIES, RATES))
        spoil(content)
        with pytest.raises(UnreadableDirectory):
            read_directory(content, TODAY)

    @pytest.mark.parametrize("content", [None, [], {}, "x", {"version": 1}])
    def test_something_else_is_refused(self, content: object) -> None:
        with pytest.raises(UnreadableDirectory):
            read_directory(content, TODAY)


class TestRatesDay:
    """Le jour des taux est dit avec la fiche : c'est celui qui a servi."""

    _BOOK = RateBook((date(2026, 12, 18), date(2026, 12, 21)), {"USD": (1.1, 1.2)})

    @pytest.mark.parametrize(
        ("day", "used"),
        [
            (date(2026, 12, 21), date(2026, 12, 21)),
            (date(2026, 12, 20), date(2026, 12, 18)),
            (date(2026, 12, 17), None),
            (date(2027, 1, 30), None),
        ],
    )
    def test_a_holiday_takes_the_day_before(self, day: date, used: date | None) -> None:
        assert self._BOOK.published_on(day) == used
        assert (self._BOOK.change("EUR", "USD", day) is None) is (used is None)


class TestGathering:
    """Une société, ses semblables, et leurs cours."""

    def _gather(self, code: str, companies: tuple[ListedCompany, ...] = COMPANIES) -> Any:
        directory = read_directory(write_directory(companies, RATES), TODAY)
        company = directory.find(code)
        assert company is not None
        accounts = group_files(companies)[company.group]
        return gather_company(company, code, accounts, directory, TODAY)

    def test_the_price_is_turned_into_the_currency_of_the_accounts(self) -> None:
        found = self._gather(APPLE_ISIN)
        rate = found.record.rate
        assert float(found.record.quote.price) == 300
        assert (rate.base, rate.target, float(rate.rate)) == ("EUR", "USD", 1.25)
        assert (rate.day, rate.source) == (QUOTED_ON, "ecb_rates")

    def test_alike_companies_come_with_their_prices(self) -> None:
        found = self._gather(MICROSOFT_ISIN)
        (other,) = found.others
        assert (other.company, float(other.quote.price)) == (FIGMA, 20)
        assert other.rate is not None

    def test_french_companies_are_compared_with_one_another(self) -> None:
        found = self._gather(TOTAL)
        assert found.record.rate is not None  # TotalEnergies publie en dollars.
        assert [other.company for other in found.others] == [LOREAL]
        assert found.others[0].rate is None

    def test_the_title_asked_for_gives_the_price(self) -> None:
        other_isin = "US67066G1040"
        both = replace(COMPANIES[0], quotes={APPLE_ISIN: quote("300"), other_isin: quote("290")})
        prices = {
            code: float(self._gather(code, (both,)).record.quote.price)
            for code in (APPLE_ISIN, other_isin, APPLE)
        }
        assert prices == {APPLE_ISIN: 300, other_isin: 290, APPLE: 300}

    def test_without_a_price_there_is_still_a_company(self) -> None:
        quiet = replace(COMPANIES[4], quotes={})
        found = self._gather(TOTAL, (quiet,))
        assert (found.record.quote, found.record.rate) == (None, None)

    def test_missing_accounts_are_said(self) -> None:
        directory = read_directory(write_directory(COMPANIES, RATES), TODAY)
        for code in (APPLE, TOTAL):
            company = directory.companies[code]
            with pytest.raises(UnreadableCompany):
                gather_company(company, code, {}, directory, TODAY)


@pytest.fixture
def bench(qt_app: QApplication, tmp_path: Path) -> CompanyBench:
    del qt_app
    return CompanyBench(tmp_path)


class TestSheets:
    """La fiche demandée, sans bloquer la fenêtre."""

    def test_nothing_is_read_before_it_is_opened(self, bench: CompanyBench) -> None:
        bench.publish()
        assert not bench.waiting and not bench.asked
        assert not bench.sheets.knows(APPLE_ISIN)
        assert bench.sheets.sheet is None

    def test_the_directory_says_which_companies_have_a_sheet(self, bench: CompanyBench) -> None:
        sheets = bench.opened()
        assert sheets.knows(APPLE_ISIN) and sheets.knows(APPLE) and sheets.knows(TOTAL)
        assert not sheets.knows("IE00B4L5Y983")
        assert bench.changes == 1

    def test_a_sheet_is_prepared_then_shown(self, bench: CompanyBench) -> None:
        sheets = bench.opened()
        sheets.show(APPLE_ISIN)
        assert sheets.sheet is not None
        assert (sheets.sheet.status, sheets.sheet.document) == (ModuleStatus.STARTING, {})
        bench.work()
        sheet = sheets.sheet
        assert (sheet.code, sheet.status) == (APPLE_ISIN, ModuleStatus.RUNNING)
        overview = sheet.document["company_overview"]
        assert overview["name"] == "Apple Inc."
        assert overview["price"]["value"] == "300"
        joined = "\n".join(sheet.notices)
        assert "EDGAR" in joined and "Sparcero" in joined and "ECB statistics" in joined

    def test_the_site_never_learns_which_company_is_read(self, bench: CompanyBench) -> None:
        """Il ne voit que le métier : Microsoft et Figma demandent le même fichier."""
        sheets = bench.opened()
        bench.asked.clear()
        for code in (MICROSOFT_ISIN, FIGMA_ISIN):
            sheets.show(code)
            bench.work()
        joined = " ".join(bench.asked)
        assert "accounts-us-73" in joined
        assert not any(text in joined for text in (MICROSOFT, FIGMA, MICROSOFT_ISIN, FIGMA_ISIN))
        assert sum("accounts-us-73" in name for name in bench.asked) == 1

    def test_an_unknown_company_has_no_sheet(self, bench: CompanyBench) -> None:
        sheets = bench.opened()
        sheets.show("IE00B4L5Y983")
        assert not bench.waiting
        assert sheets.sheet is not None and sheets.sheet.status is ModuleStatus.UNAVAILABLE

    def test_before_the_directory_there_is_no_sheet(self, bench: CompanyBench) -> None:
        bench.sheets.show(APPLE_ISIN)
        assert bench.sheets.sheet is not None
        assert bench.sheets.sheet.status is ModuleStatus.UNAVAILABLE

    def test_offline_the_copy_of_this_pc_is_enough(self, bench: CompanyBench) -> None:
        bench.opened().show(APPLE_ISIN)
        bench.work()
        bench.files, bench.today = {}, TODAY + timedelta(days=1)
        sheets = bench.restart()
        sheets.open()
        bench.work()
        for code, status in (
            (APPLE_ISIN, ModuleStatus.RUNNING),
            # Ce métier-là n'a jamais été téléchargé.
            (MICROSOFT_ISIN, ModuleStatus.UNAVAILABLE),
        ):
            sheets.show(code)
            bench.work()
            assert sheets.sheet is not None and sheets.sheet.status is status

    def test_the_first_sheet_asked_never_replaces_the_second(self, bench: CompanyBench) -> None:
        sheets = bench.opened()
        sheets.show(APPLE_ISIN)
        sheets.show(TOTAL)
        first, second = bench.waiting
        bench.waiting.clear()
        second()
        first()
        assert sheets.sheet is not None
        assert (sheets.sheet.code, sheets.sheet.status) == (TOTAL, ModuleStatus.RUNNING)

    def test_it_says_what_others_did_only_when_that_is_known(self, bench: CompanyBench) -> None:
        sheets = bench.opened()
        for code, told in (
            (APPLE_ISIN, True),
            (MICROSOFT_ISIN, True),
            # Ses dirigeants n'ont jamais rien déclaré : « aucun achat » serait une invention.
            (JPMORGAN_ISIN, False),
            (FIGMA_ISIN, False),
            (TOTAL, False),
        ):
            sheets.show(code)
            bench.work()
            assert sheets.sheet is not None and sheets.sheet.status is ModuleStatus.RUNNING
            assert ("insiders" in sheets.sheet.document) is told, code
            assert ("holders" in sheets.sheet.document) is (code in (APPLE_ISIN, FIGMA_ISIN))
        sheets.show(APPLE_ISIN)
        bench.work()
        assert sheets.sheet.document["holders"]["managers"] == 6161
        assert sheets.sheet.document["insiders"] == {
            "since": "2026-10-01",
            "until": "2026-12-23",
            "buyers": {"people": 2, "value": 1_400_000, "planned": 0.0},
            "sellers": {"people": 1, "value": 40_000_000, "planned": 0.75},
            "source": (
                "https://www.sec.gov/cgi-bin/browse-edgar"
                "?action=getcompany&CIK=320193&type=4&owner=only"
            ),
        }

    def test_what_others_did_joins_a_sheet_already_open(self, bench: CompanyBench) -> None:
        bench.publish()
        late = {
            name: data
            for name, data in bench.files.items()
            if name.startswith(("insider-trades", "big-holders"))
        }
        assert len(late) == 2
        for name in late:
            del bench.files[name]
        bench.sheets.open()
        bench.work()
        bench.sheets.show(APPLE_ISIN)
        bench.work()
        assert bench.sheets.sheet is not None
        assert not {"insiders", "holders"} & bench.sheets.sheet.document.keys()
        # Le lendemain, le fichier est là.
        bench.files |= late
        bench.today += timedelta(days=1)
        bench.sheets.open()
        bench.work()
        assert {"insiders", "holders"} <= bench.sheets.sheet.document.keys()

    def test_a_company_without_accounts_yet_is_unavailable(self, bench: CompanyBench) -> None:
        """Le jour d'avant son premier rapport, une société cotée n'a rien à montrer."""
        sheets = bench.opened()
        directory = sheets._directory
        assert directory is not None
        sheets._today = lambda: date(2020, 1, 1)
        sheets.show(APPLE_ISIN)
        bench.work()
        assert sheets.sheet is not None and sheets.sheet.status is ModuleStatus.UNAVAILABLE

    def test_damaged_accounts_say_so_and_a_later_try_works(
        self, bench: CompanyBench, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sheets = bench.opened()

        def broken(*_: object) -> None:
            raise UnreadableCompany("abîmée")

        with monkeypatch.context() as patch:
            patch.setattr("modules.portfolio.company_dossier.gather_company", broken)
            sheets.show(APPLE_ISIN)
            bench.work()
        assert sheets.sheet is not None and sheets.sheet.status is ModuleStatus.UNAVAILABLE
        sheets.show(APPLE_ISIN)
        bench.work()
        assert sheets.sheet.status is ModuleStatus.RUNNING

    def test_the_directory_is_asked_once_a_day(self, bench: CompanyBench) -> None:
        sheets = bench.opened()
        sheets.open()
        assert not bench.waiting
        bench.today += timedelta(days=1)
        sheets.open()
        sheets.open()
        assert len(bench.waiting) == 1

    def test_a_failed_download_can_be_tried_again(self, bench: CompanyBench) -> None:
        bench.sheets.open()
        bench.work()
        assert not bench.sheets.knows(APPLE)
        bench.opened()
        assert bench.sheets.knows(APPLE)

    def test_an_unexpected_error_does_not_block_the_next_try(
        self, bench: CompanyBench, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        feed = bench.sheets._feed.directory

        def broken(_today: date) -> None:
            raise RuntimeError

        with monkeypatch.context() as patch:
            patch.setattr(feed, "refresh", broken)
            bench.sheets.open()
            with pytest.raises(RuntimeError):
                bench.work()
        assert bench.opened().knows(APPLE)

    def test_by_default_it_reads_the_folder_of_iris(self, tmp_path: Path) -> None:
        feed = CompanyFeed(tmp_path, lambda *_: None)
        assert feed.accounts("35").saved(TODAY) is None
        assert feed.directory.refresh(TODAY) is None
        assert list(tmp_path.iterdir()) == []


def test_every_reference_company_has_a_sheet(qt_app: QApplication, tmp_path: Path) -> None:
    """Banque, assurance, immobilier, pétrole, perte : chaque métier passe d'un bout à l'autre."""
    del qt_app
    bench = CompanyBench(tmp_path)
    everyone = [
        ListedCompany(company, "fr" if company.startswith("FR") else group_of(row["industry"]), {})
        for company, row in reference_entries().items()
    ]
    bench.publish(everyone)
    bench.sheets.open()
    bench.work()
    for known in everyone:
        bench.sheets.show(known.company)
        bench.work()
        sheet = bench.sheets.sheet
        assert sheet is not None and sheet.status is ModuleStatus.RUNNING, known.company
        assert sheet.document["company_overview"]["price"] is None
