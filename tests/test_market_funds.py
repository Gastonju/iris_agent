"""Les grands indices, la nuit : ce qu'ils contiennent, leur prix, et les ETF qui les suivent."""

from __future__ import annotations

import csv
import gzip
import io
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import pytest

from modules.portfolio.adapters.published_contents import read_contents, write_contents
from modules.portfolio.adapters.published_histories import write_histories
from modules.portfolio.adapters.published_index_funds import read_index_funds
from modules.portfolio.adapters.published_rates import write_rates
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.fund_contents import ContentsBook, IndexContents
from modules.portfolio.entities.index_fund import IndexPrice
from scripts.market_data import __main__ as job
from scripts.market_data import fund_contents, index_funds, web
from scripts.market_data.datasets import (
    EXCHANGE_RATES,
    FUND_CONTENTS,
    HISTORIES,
    INDEX_FUNDS,
    SECURITIES,
    InvalidDataset,
    check_dataset,
)
from scripts.market_data.fund_contents import Fund, Known, read_report
from scripts.market_data.publish import read_json, write_json, write_securities
from scripts.market_data.run_report import SourceReport
from tests._companies import write_companies
from tests._funds import FUND_PAGE, code, contents_book, held, index_contents
from tests._holdings import APPLE, LVMH, NVIDIA, TOTAL, closes, price_book, wave
from tests._securities import fund as security
from tests._statements import TODAY

_SERIES = "S000035395"
_FUND = Fund(_SERIES)
_ALPHABET_A, _ALPHABET_C = "US02079K3059", "US02079K1079"
_TENCENT = "KYG875721634"
_NAMES = {
    APPLE: "Apple Inc.",
    NVIDIA: "NVIDIA Corp.",
    LVMH: "LVMH",
    _ALPHABET_A: "Alphabet Inc.",
    _ALPHABET_C: "Alphabet Inc. C",
    _TENCENT: "Tencent Holdings",
}


def _line(
    name: str = "Apple Inc",
    weight: float = 50.0,
    isin: str = APPLE,
    lei: str = "HWUPKR0MPOU8FGXBT394",
    currency: str = "USD",
    country: str = "US",
    kind: str = "EC",
) -> str:
    """Une ligne d'un rapport. `kind` vide : le rapport la range à part."""
    category = (
        f"<assetCat>{kind}</assetCat>"
        if len(kind) == 2
        else (f'<assetConditional assetCat="OTHER" desc="{kind}"/>')
    )
    money = (
        f"<curCd>{currency}</curCd>"
        if currency == "USD"
        else f'<currencyConditional curCd="{currency}" exchangeRt="1.1"/>'
    )
    return (
        f"<invstOrSec><name>{escape(name)}</name><lei>{lei}</lei><cusip>999999999</cusip>"
        f'<identifiers><isin value="{isin}"/></identifiers>{money}<pctVal>{weight}</pctVal>'
        f"{category}<invCountry>{country}</invCountry></invstOrSec>"
    )


def _report(*lines: str, series: str = _SERIES, day: str = "2026-08-31", head: str = "") -> bytes:
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>{head}'
        '<edgarSubmission xmlns="http://www.sec.gov/edgar/nport"><formData><genInfo>'
        f"<seriesName>iShares  MSCI World ETF</seriesName><seriesId>{series}</seriesId>"
        f"<repPdEnd>2026-08-31</repPdEnd><repPdDate>{day}</repPdDate></genInfo>"
        f"<invstOrSecs>{''.join(lines)}</invstOrSecs></formData></edgarSubmission>"
    ).encode()


def _read(*lines: str, fund: Fund = _FUND, homes: Mapping[str, str] | None = None) -> IndexContents:
    return read_report(_report(*lines), fund, FUND_PAGE, Known(_NAMES, dict(homes or {})), TODAY)


class TestReport:
    def test_shares_of_one_company_are_put_together(self) -> None:
        google = {"name": "ALPHABET INC", "lei": "5493006MHB84DD0ZWV18"}
        found = _read(
            _line(weight=48),
            _line(weight=30, isin=_ALPHABET_A, **google),
            _line(weight=22, isin=_ALPHABET_C, **google),
        )
        assert found.companies == 2
        alphabet, apple = found.largest
        assert (alphabet.name, alphabet.weight) == ("Alphabet Inc.", 0.52)
        assert alphabet.isins == (_ALPHABET_A, _ALPHABET_C)
        assert (apple.name, apple.weight) == ("Apple Inc.", 0.48)
        assert (found.fund, found.day, found.page) == (
            "iShares MSCI World ETF",
            date(2026, 8, 31),
            FUND_PAGE,
        )

    def test_waiting_money_and_futures_are_left_out(self) -> None:
        found = _read(
            _line(weight=95),
            _line("BlackRock Cash Funds", 4.0, isin="US0000000000", kind="STIV"),
            _line("S&P 500 FUTURE", 0.5, isin="", kind="DE"),
            _line("EURO", 0.5, isin="", kind="currency"),
        )
        # Les parts sont celles des actions seules : elles font toujours cent.
        assert [(company.name, company.weight) for company in found.largest] == [("Apple Inc.", 1)]

    def test_receipts_filed_apart_are_shares_too(self) -> None:
        found = _read(_line(weight=60), _line("Sberbank", 40, "", "N/A", kind="ADR"))
        assert [company.name for company in found.largest] == ["Apple Inc.", "Sberbank"]

    def test_no_american_number_is_ever_published(self) -> None:
        """Le CUSIP appartient à une société qui le vend. L'ISIN gardé est celui de l'ESMA."""
        found = _read(_line(weight=60), _line("Unlisted Corp", 40, "US0846707026", "X" * 20))
        assert found.largest[1].isins == ()
        text = str(write_contents(ContentsBook({"msci-world": found})))
        for secret in ("999999999", "HWUPKR0MPOU8FGXBT394", "US0846707026"):
            assert secret not in text

    def test_currencies_come_from_each_line(self) -> None:
        found = _read(
            _line(weight=70),
            _line("LVMH", 30, LVMH, "IOG4E947OATN0KJYSD45", currency="EUR", country="FR"),
        )
        assert found.currencies == {"USD": 0.7, "EUR": 0.3}
        assert found.countries == {"US": 0.7, "FR": 0.3}


class TestCountry:
    """Une adresse aux Caïmans ne dit pas où une société travaille."""

    _TENCENT_LINE = _line(
        "Tencent Holdings Ltd", 100, _TENCENT, "254900N4SLUMW4XUYY11", "HKD", "KY"
    )

    def test_a_haven_is_not_a_country(self) -> None:
        assert _read(self._TENCENT_LINE).countries == {"": 1.0}

    def test_an_index_of_one_country_tells_it(self) -> None:
        assert _read(self._TENCENT_LINE, homes={_TENCENT: "CN"}).countries == {"CN": 1.0}
        assert _read(self._TENCENT_LINE, fund=Fund(_SERIES, "CN")).countries == {"CN": 1.0}

    def test_a_company_sold_in_euros_there_really_is_there(self) -> None:
        ryanair = _line("Ryanair", 100, "IE00BYTBXV33", "635400BR2ROC1FVEBQ56", "EUR", "IE")
        assert _read(ryanair).countries == {"IE": 1.0}


class TestRefused:
    @pytest.mark.parametrize(
        ("content", "reason"),
        [
            (_report(_line(weight=100), series="S000000001"), "autre fonds"),
            (_report(_line(weight=100), day="2027-08-31"), "daté"),
            (_report(_line(weight=50)), "50.0 % d'actions seulement"),
            (_report(_line(weight=100), _line(weight=20)), "120.0 %"),
            (_report(_line(weight=100))[:-20], "illisible"),
            (_report(_line(weight=100), head="<!DOCTYPE a>"), "inattendue"),
            (_report(_line(weight=100)).decode().encode("utf-16"), "inattendue"),
            (b"<html>maintenance</html>", "autre fonds"),
        ],
    )
    def test_a_report_that_is_not_the_right_one(self, content: bytes, reason: str) -> None:
        with pytest.raises(ValueError, match=reason):
            read_report(content, _FUND, FUND_PAGE, Known(_NAMES, {}), TODAY)

    @pytest.mark.parametrize("weight", ["nan", "inf", "-1e9"])
    def test_an_impossible_weight_is_not_counted(self, weight: str) -> None:
        strange = _line("Étrange", 7.5).replace("7.5", weight)
        assert _read(_line(weight=100), strange).companies == 1


# ─── La nuit ──────────────────────────────────────────────────────────────────


class Night:
    """Une nuit devant une fausse SEC."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.asked: list[str] = []
        self.down: set[str] = set()
        self.reports: dict[str, bytes] = {}
        self.publish("2026-08-31")

    def publish(self, day: str) -> None:
        """Chaque fonds dépose son rapport de ce jour."""
        self.day = day
        for fund in fund_contents.FUNDS.values():
            self.reports[fund.series] = _report(_line(weight=100), series=fund.series, day=day)

    def download(self, url: str, *_: Any) -> io.BytesIO:
        self.asked.append(url)
        series = url.partition("CIK=")[2].partition("&")[0]
        if series:
            if series in self.down:
                raise web.DownloadError("panne")
            number = int(series[1:])
            deposit = self.day.replace("-", "").rjust(18, "0")
            folder = f"https://www.sec.gov/Archives/edgar/data/{number}/{deposit}/"
            page = f"{folder}0000000000-26-000001-index.htm"
            link = f"<filing-href>{page}</filing-href>" if series in self.reports else ""
            return io.BytesIO(f"<feed>{link}</feed>".encode())
        return io.BytesIO(self.reports[f"S{int(url.split('/')[-3]):09d}"])

    def run(self, today: date = TODAY) -> tuple[Mapping[str, IndexContents], SourceReport]:
        report = SourceReport()
        fund_contents.update_contents("iris@example.com", self.directory, today, report)
        return read_contents(read_json(self.path), today).indexes, report

    @property
    def path(self) -> Path:
        return self.directory / FUND_CONTENTS.file_name()


@pytest.fixture
def night(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Night:
    made = Night(tmp_path)
    monkeypatch.setattr(fund_contents, "download", made.download)
    buffer = io.StringIO()
    table = csv.writer(buffer)
    table.writerow(SECURITIES.columns)
    for isin, name in _NAMES.items():
        row = {"isin": isin, "name": name, "kind": "share"}
        table.writerow([row.get(column, "") for column in SECURITIES.columns])
    (tmp_path / SECURITIES.file_name()).write_bytes(gzip.compress(buffer.getvalue().encode()))
    return made


class TestNight:
    def test_every_index_is_read_the_first_time(self, night: Night) -> None:
        found, report = night.run()
        assert set(found) == set(fund_contents.FUNDS)
        assert (report.problems, report.coverage["read_tonight"]) == ([], len(found))
        check_dataset(night.path, FUND_CONTENTS, TODAY)

    def test_nothing_is_asked_again_before_the_next_report(self, night: Night) -> None:
        night.run()
        night.asked.clear()
        night.run(date(2026, 8, 31) + timedelta(140))
        assert night.asked == []

    def test_the_same_report_is_not_downloaded_twice(self, night: Night) -> None:
        before, _ = night.run()
        night.asked.clear()
        found, report = night.run(date(2026, 8, 31) + timedelta(141))
        assert found == before
        assert len(night.asked) == len(found)
        assert report.coverage["read_tonight"] == 0

    def test_a_missing_index_keeps_the_one_of_the_night_before(self, night: Night) -> None:
        before, _ = night.run()
        night.down = {fund_contents.FUNDS["msci-world"].series}
        found, report = night.run(date(2026, 8, 31) + timedelta(200))
        assert found["msci-world"] == before["msci-world"]
        assert report.problems == ["msci-world : panne"]

    def test_an_index_nobody_reports_any_more_disappears(self, night: Night) -> None:
        night.run()
        # Tous les fonds ont déposé un nouveau rapport, sauf celui qui ne répond plus.
        night.publish("2027-06-30")
        night.down = {fund_contents.FUNDS["msci-world"].series}
        found, report = night.run(date(2026, 8, 31) + timedelta(331))
        assert "msci-world" not in found and len(found) == len(fund_contents.FUNDS) - 1
        assert report.rejected == {"msci-world": "aucun rapport récent"}

    def test_a_site_that_is_down_is_left_alone(self, night: Night) -> None:
        night.down = set(night.reports)
        with pytest.raises(ValueError, match="aucun indice"):
            night.run()
        assert len(night.asked) == 3
        assert not night.path.exists()

    def test_a_damaged_file_is_read_again_from_the_start(self, night: Night) -> None:
        night.run()
        write_json(night.path, {"version": 1, "book": {"indexes": {}}})
        found, report = night.run()
        assert report.coverage["read_tonight"] == len(found) == len(fund_contents.FUNDS)

    def test_the_list_of_securities_is_needed(self, night: Night) -> None:
        (night.directory / SECURITIES.file_name()).unlink()
        with pytest.raises(ValueError, match="absent"):
            night.run()
        assert night.asked == []

    def test_no_contact_no_question(
        self, night: Night, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("SEC_CONTACT", " ")
        with pytest.raises(ValueError, match="SEC_CONTACT"):
            job._update_fund_contents(job._Night(TODAY, TODAY, TODAY, tmp_path), SourceReport())
        assert night.asked == []


def test_a_wrong_file_is_never_published(tmp_path: Path) -> None:
    path = tmp_path / FUND_CONTENTS.file_name()
    write_json(path, write_contents(contents_book()))
    check_dataset(path, FUND_CONTENTS, TODAY)
    broken = ContentsBook({"msci-world": index_contents(held("A", 0.7), held("B", 0.6))})
    write_json(path, write_contents(broken))
    with pytest.raises(InvalidDataset):
        check_dataset(path, FUND_CONTENTS, TODAY)


class TestCompareIndexFunds:
    """La comparaison des ETF, faite avec les fichiers que la nuit vient de préparer."""

    @staticmethod
    def _night(directory: Path, name: str = "Amundi S&P 500 UCITS ETF") -> None:
        """Quatre ETF, et les vrais comptes de quelques sociétés à un cours inventé."""
        listed = [security(code(n), name) for n in range(4)]
        prices = price_book({fund.isin: closes(wave(1)) for fund in listed})
        units = {**dict.fromkeys(Currency, 1.25), "EUR": 1.0}
        unknown = held("Inconnue Inc.", 0.1, "US", NVIDIA)
        indexes = {
            "sp-500": index_contents(held("Apple Inc.", 0.9, "US", APPLE), unknown),
            "msci-france": index_contents(held("TotalEnergies SE", 0.9, "FR", TOTAL), unknown),
            "nasdaq-100": index_contents(held("Apple Inc.", 0.7, "US", APPLE), unknown),
        }
        write_companies(directory)
        write_securities(date(2026, 12, 18), listed, directory)
        for family, content in (
            (HISTORIES, write_histories(prices)),
            (EXCHANGE_RATES, write_rates({week: units for week in prices.weeks})),
            (FUND_CONTENTS, write_contents(ContentsBook(indexes))),
        ):
            write_json(directory / family.file_name(), content)

    def test_from_the_files_of_the_night(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(index_funds, "_FEWEST", 4)
        self._night(tmp_path)
        report = SourceReport()
        index_funds.prepare_index_funds(tmp_path, TODAY, report)
        written = tmp_path / INDEX_FUNDS.file_name()
        check_dataset(written, INDEX_FUNDS, TODAY)
        book = read_index_funds(read_json(written), TODAY)
        assert (book.until, set(book.funds)) == (date(2026, 12, 18), {code(n) for n in range(4)})
        # Apple : 300 €, soit 375 $, pour 8,98 $ de bénéfice par action. TotalEnergies : 50 €, soit
        # 62,50 $, pour 5,78 $. Les sociétés connues ne font que 70 % du troisième indice.
        assert book.prices == {
            "sp-500": IndexPrice(41.8, 0.9),
            "msci-france": IndexPrice(10.8, 0.9),
        }
        assert report.coverage == {
            "funds": 4,
            "compared": 4,
            "hidden_hedges": 0,
            "priced_indexes": 2,
        }

    def test_too_few_funds_leave_the_file_of_the_night_before(self, tmp_path: Path) -> None:
        self._night(tmp_path)
        with pytest.raises(ValueError, match="4 ETF reconnus seulement"):
            index_funds.prepare_index_funds(tmp_path, TODAY, SourceReport())
        assert not (tmp_path / INDEX_FUNDS.file_name()).exists()
