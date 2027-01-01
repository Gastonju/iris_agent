"""Tests de la tâche de nuit : cours d'Euronext, rapports français, fichiers communs."""

from __future__ import annotations

import gzip
import io
import json
import logging
import subprocess
import sys
import urllib.error
import zipfile
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from modules.portfolio.adapters.report_reader import ReportError
from modules.portfolio.entities.company_accounts import CompanyAccounts, Figure, FiscalPeriod
from modules.portfolio.entities.daily_price import DailyPrice, most_active
from scripts.market_data import (
    datasets,
    euronext_prices,
    french_accounts,
    publish,
    web,
)
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.datasets import EURONEXT_PRICES, SPARCERO_PRICES
from scripts.market_data.french_accounts import Filing
from scripts.market_data.publish import published_sources, write_accounts, write_prices
from scripts.market_data.run_report import SourceReport, Status

_TODAY = date(2026, 12, 25)
_TOTAL, _EQUINOR = "FR0000120271", "NO0010096985"
_COLUMNS = (
    "TradingDateTime,MifidInstrumentID,MifidPrice,MifidQuantity,MifidPriceNotation,MifidCurrency,"
    "MmtMarketMechanism,MmtModificationIndicator,MmtContributionToPrice,Venue,"
    "TradeUniqueIdentifier,PublicationDateTime"
)


def _trade(time: str, price: str, **changes: str) -> str:
    row = {
        "isin": _TOTAL,
        "quantity": "10",
        "notation": "MONE",
        "currency": "EUR",
        "mechanism": "1",
        "modification": "-",
        "contribution": "-",
        "venue": "XPAR",
        "number": "",
        "published": time,
        **changes,
    }
    return (
        f"2026-12-23T{time}Z,{row['isin']},{price},{row['quantity']},{row['notation']},"
        f"{row['currency']},{row['mechanism']},{row['modification']},{row['contribution']},"
        f"{row['venue']},{row['number']},2026-12-23T{row['published']}Z"
    )


def _archive_text(*trades: str, columns: str = _COLUMNS) -> str:
    return "\n".join(("(c) Euronext", columns, *trades)) + "\n"


def _archive(*trades: str, columns: str = _COLUMNS) -> io.BytesIO:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as files:
        files.writestr("Trades.csv", _archive_text(*trades, columns=columns))
    archive.seek(0)
    return archive


class TestEuronextPrices:
    """Le cours de clôture est la dernière transaction qui fait vraiment le prix."""

    def test_close_is_the_last_trade_even_if_lines_are_shuffled(self) -> None:
        prices = euronext_prices.read_trades_file(
            _archive(_trade("16:35:10", "52.5"), _trade("08:00:00", "50"), _trade("12:00:00", "99"))
        )
        closing = datetime(2026, 12, 23, 16, 35, 10, tzinfo=UTC)
        assert prices == [
            DailyPrice(_TOTAL, date(2026, 12, 23), 52.5, "EUR", "XPAR", 2015.0, closing)
        ]

    @pytest.mark.parametrize(
        "changes",
        [
            {"mechanism": "4"},
            {"mechanism": "3"},
            {"contribution": "NPFT"},
            {"modification": "CANC"},
            {"notation": "PERC"},
        ],
    )
    def test_trade_that_does_not_make_the_price_is_ignored(self, changes: dict[str, str]) -> None:
        archive = _archive(_trade("10:00:00", "50"), _trade("16:59:00", "1", **changes))
        assert [price.close for price in euronext_prices.read_trades_file(archive)] == [50]

    def test_cancelled_trade_disappears_with_its_original(self) -> None:
        found = euronext_prices.read_trades_file(
            _archive(
                _trade("10:00:00", "50", number="1"),
                _trade("16:35:00", "99", number="2"),
                _trade("16:35:00", "99", number="2", modification="CANC", published="17:00:00"),
            )
        )
        assert [(price.close, price.turnover) for price in found] == [(50, 500)]

    def test_amended_trade_counts_once_with_its_latest_price(self) -> None:
        amended = {"number": "2", "modification": "AMND"}
        found = euronext_prices.read_trades_file(
            _archive(
                _trade("10:00:00", "50", number="1"),
                _trade("16:35:00", "99", number="2"),
                _trade("16:35:00", "52", published="17:30:00", **amended),
                _trade("16:35:00", "51", published="17:00:00", **amended),
            )
        )
        assert [(price.close, price.turnover) for price in found] == [(52, 1020)]

    def test_amended_then_cancelled_trade_disappears(self) -> None:
        found = euronext_prices.read_trades_file(
            _archive(
                _trade("10:00:00", "50", number="1"),
                _trade("16:35:00", "99", number="2"),
                _trade("16:35:00", "52", number="2", modification="AMND", published="17:00:00"),
                _trade("16:35:00", "52", number="2", modification="CANC", published="18:00:00"),
            )
        )
        assert [price.close for price in found] == [50]

    def test_same_number_on_another_share_is_another_trade(self) -> None:
        found = euronext_prices.read_trades_file(
            _archive(
                _trade("10:00:00", "50", number="1"),
                _trade("10:00:00", "384", number="1", isin=_EQUINOR, modification="CANC"),
            )
        )
        assert [price.close for price in found] == [50]

    def test_trade_written_twice_counts_once(self) -> None:
        twice = [_trade("10:00:00", "50", number="1")] * 2
        assert euronext_prices.read_trades_file(_archive(*twice))[0].turnover == 500

    @pytest.mark.parametrize(
        ("venue", "currency", "auction"),
        [
            ("XPAR", "EUR", "16:35:12"),
            ("XAMS", "EUR", "16:35:07"),
            ("XBRU", "EUR", "16:35:20"),
            ("XLIS", "EUR", "16:35:02"),
            ("XMSM", "EUR", "16:30:03"),
            ("XOSL", "NOK", "15:25:09"),
            ("MTAA", "EUR", "16:35:28"),
        ],
    )
    def test_closing_auction_makes_the_close_on_the_seven_exchanges(
        self, venue: str, currency: str, auction: str
    ) -> None:
        market = {"venue": venue, "currency": currency}
        (price,) = euronext_prices.read_trades_file(
            _archive(
                _trade("08:00:01", "48", **market),
                _trade("14:59:59", "49", **market),
                _trade(auction, "50.5", quantity="9000", **market),
                # Après la clôture : négocié de gré à gré, sans effet sur le cours.
                _trade("17:45:00", "12", mechanism="3", **market),
            )
        )
        assert (price.close, price.venue, price.currency) == (50.5, venue, currency)
        assert price.traded_at is not None
        assert f"{price.traded_at:%H:%M:%S}" == auction

    @pytest.mark.parametrize("currency", ["eur", "EURO", "", "E1R"])
    def test_unknown_currency_never_passes(self, currency: str) -> None:
        with pytest.raises(ValueError, match="illisibles"):
            euronext_prices.read_trades_file(_archive(_trade("10:00:00", "50", currency=currency)))

    def test_each_currency_and_exchange_has_its_own_close(self) -> None:
        archive = _archive(
            _trade("10:00:00", "50"),
            _trade("10:00:00", "55", currency="USD"),
            _trade("10:00:00", "384.1", isin=_EQUINOR, currency="NOK", venue="XOSL"),
        )
        found = {(p.currency, p.venue, p.close) for p in euronext_prices.read_trades_file(archive)}
        assert found == {("EUR", "XPAR", 50), ("USD", "XPAR", 55), ("NOK", "XOSL", 384.1)}

    def test_few_bad_lines_are_skipped_but_many_stop_everything(self) -> None:
        bad = _trade("10:00:00", "50", isin="FR0000120272")
        good = [_trade("10:00:00", "50")] * 200
        assert len(euronext_prices.read_trades_file(_archive(bad, *good))) == 1
        with pytest.raises(ValueError, match="illisibles"):
            euronext_prices.read_trades_file(_archive(bad, *good[:10]))

    @pytest.mark.parametrize("price", ["nan", "inf", "-1", "0", "abc"])
    def test_impossible_price_never_passes(self, price: str) -> None:
        with pytest.raises(ValueError, match="illisibles"):
            euronext_prices.read_trades_file(_archive(_trade("10:00:00", price)))

    def test_changed_format_is_refused(self) -> None:
        with pytest.raises(ValueError, match="colonnes absentes"):
            euronext_prices.read_trades_file(_archive(columns="Date,Price"))

    def test_one_closed_exchange_does_not_stop_the_others(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        def fake_download(url: str, *_: Any) -> io.BytesIO:
            if url.endswith("/OSL"):
                raise web.DownloadError("panne")
            return _archive(_trade("10:00:00", "50"))

        monkeypatch.setattr(euronext_prices, "download", fake_download)
        with caplog.at_level(logging.ERROR):
            report = SourceReport()
            prices = euronext_prices.download_closing_prices(_TODAY, report)
        assert len(prices) == len(euronext_prices.FILES) - len(report.problems)
        assert report.problems == ["OSL EQUITIES : panne", "OSL ETFS_FUNDS : panne"]
        assert report.status is Status.PARTIAL
        assert "Euronext OSL" in caplog.text

    def test_a_damaged_archive_does_not_stop_the_others(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        good = io.BytesIO()
        with zipfile.ZipFile(good, "w", zipfile.ZIP_DEFLATED) as files:
            files.writestr("Trades.csv", _archive_text(_trade("10:00:00", "50")))
        damaged = bytearray(good.getvalue())
        # Le contenu compressé suit l'en-tête : 30 octets, puis le nom du fichier.
        damaged[30 + len("Trades.csv")] = 0xFF

        def fake_download(url: str, *_: Any) -> io.BytesIO:
            return io.BytesIO(damaged if url.endswith("/OSL") else good.getvalue())

        monkeypatch.setattr(euronext_prices, "download", fake_download)
        report = SourceReport()
        prices = euronext_prices.download_closing_prices(_TODAY, report)
        assert len(report.problems) == 2 and all("OSL" in problem for problem in report.problems)
        assert len(prices) == len(euronext_prices.FILES) - 2

    def test_a_line_cut_short_does_not_lose_the_file(self) -> None:
        """La dernière d'un fichier coupé : ici, une annulation sans son heure de publication."""
        cancelled = _trade("16:35:00", "99", number="2", modification="CANC").rpartition(",")[0]
        found = euronext_prices.read_trades_file(
            _archive(
                _trade("10:00:00", "50", number="1"),
                _trade("16:35:00", "99", number="2"),
                cancelled,
            )
        )
        assert [price.close for price in found] == [50]

    def test_a_stray_quote_does_not_stop_the_others(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Rien ne le referme : le lecteur avale toute la suite du fichier, puis renonce."""
        trades = [_trade("10:00:00", "50")] * 2_000
        good = _archive(*trades).getvalue()
        spoiled = _archive(trades[0].replace(",50,", ',"50,'), *trades).getvalue()

        def fake_download(url: str, *_: Any) -> io.BytesIO:
            return io.BytesIO(spoiled if url.endswith("/OSL") else good)

        monkeypatch.setattr(euronext_prices, "download", fake_download)
        report = SourceReport()
        prices = euronext_prices.download_closing_prices(_TODAY, report)
        assert len(report.problems) == 2 and all("OSL" in problem for problem in report.problems)
        assert len(prices) == len(euronext_prices.FILES) - 2

    def test_session_of_the_day_is_not_a_close(self, monkeypatch: pytest.MonkeyPatch) -> None:
        archive = _archive(_trade("10:00:00", "50")).getvalue()
        monkeypatch.setattr(euronext_prices, "download", lambda *_: io.BytesIO(archive))
        report = SourceReport()
        assert euronext_prices.download_closing_prices(date(2026, 12, 23), report) == []
        assert euronext_prices.download_closing_prices(date(2026, 12, 24), report)
        assert report.problems == []


def test_most_active_exchange_is_kept() -> None:
    day = date(2026, 12, 23)
    small = DailyPrice(_TOTAL, day, 50.0, "EUR", "BGEM", 1_000)
    big = DailyPrice(_TOTAL, day, 50.1, "EUR", "XPAR", 9_000)
    dollars = DailyPrice(_TOTAL, day, 58.0, "USD", "XPAR", 10)
    assert most_active([small, big, dollars]) == [big, dollars]


def _row(isin: str = _TOTAL, suffix: str = "zip", published: str = "2026-04-01") -> dict[str, str]:
    return {
        "identificationsociete_iso_cd_isi": isin,
        "identificationsociete_iso_nom_soc": " TOTAL ",
        "informationdeposee_inf_dat_emt": f"{published}T10:00:00+00:00",
        "url_de_recuperation": f"https://fr.ftp.opendatasoft.com/{published}.{suffix}",
    }


def _filing(published: date, isin: str = _TOTAL) -> Filing:
    return Filing(isin, "TOTAL", published, f"https://fr.ftp.opendatasoft.com/{published}.zip")


def _accounts(net_income: float, end: date = date(2025, 12, 31)) -> CompanyAccounts:
    figures = {Figure.NET_INCOME: net_income}
    return CompanyAccounts("EUR", (FiscalPeriod(date(2025, 1, 1), end, figures),))


class TestFrenchAccounts:
    """Le dernier rapport dont les comptes tiennent debout, pour chaque société."""

    def test_list_follows_pages_and_drops_unusable_rows(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pages = [
            {"total_count": 101, "results": [_row(), _row(suffix="pdf"), _row("999999999999")]},
            {"total_count": 101, "results": [_row(_EQUINOR, "xbri")]},
        ]
        asked: list[str] = []

        def fake_download(url: str, *_: Any) -> io.BytesIO:
            asked.append(url)
            return io.BytesIO(json.dumps(pages[len(asked) - 1]).encode())

        monkeypatch.setattr(french_accounts, "download", fake_download)
        filings = french_accounts.list_filings(date(2026, 1, 1))
        assert [(f.isin, f.name) for f in filings] == [(_TOTAL, "TOTAL"), (_EQUINOR, "TOTAL")]
        assert ["offset=0" in asked[0], "offset=100" in asked[1]] == [True, True]

    @pytest.mark.parametrize(
        "answer",
        [
            {"error": 1},
            [],
            {"results": [None]},
            {"results": [[]]},
            {"results": [], "total_count": None},
            {"results": [], "total_count": "beaucoup"},
        ],
        ids=json.dumps,
    )
    def test_unexpected_answer_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, answer: Any
    ) -> None:
        content = json.dumps(answer).encode()
        monkeypatch.setattr(french_accounts, "download", lambda *_: io.BytesIO(content))
        with pytest.raises(ValueError, match="illisible"):
            french_accounts.list_filings(date(2026, 1, 1))

    def test_older_report_is_used_when_the_newest_is_unusable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fake_read(content: io.BytesIO) -> CompanyAccounts:
            text = content.getvalue().decode()
            if "2026-06" in text:
                raise ReportError("traduction sans étiquettes")
            # Exercice pas encore fini : le contrôle doit le refuser.
            return _accounts(1, date(2026, 12, 31)) if "2026-05" in text else _accounts(7)

        monkeypatch.setattr(french_accounts, "download", lambda url, *_: io.BytesIO(url.encode()))
        monkeypatch.setattr(french_accounts, "read_report", fake_read)
        filings = [_filing(date(2026, month, 1)) for month in (6, 5, 4)]
        (report,) = french_accounts.read_companies(filings, _TODAY, set(), SourceReport())
        assert (report.company, report.published) == (_TOTAL, date(2026, 4, 1))
        assert report.accounts == _accounts(7)


def _rows(path: Path) -> list[str]:
    """Lignes d'un fichier de cours, sans la provenance."""
    lines = gzip.decompress(path.read_bytes()).decode().splitlines()[1:]
    return [line.rsplit(",", 3)[0] for line in lines]


_GOOD = gzip.compress(b'{"a": 1}', mtime=0)


@pytest.mark.parametrize(
    "content",
    [_GOOD[:-9], _GOOD[:12] + b"\xff\xff" + _GOOD[14:], _GOOD[:-8] + bytes(8), b"abc", b""],
    ids=["coupé", "abîmé", "somme fausse", "autre chose", "vide"],
)
def test_damaged_file_of_a_past_night_is_an_ordinary_failure(
    tmp_path: Path, content: bytes
) -> None:
    """`ValueError` : la source est notée en panne, et la nuit continue."""
    path = tmp_path / datasets.SECURITIES.file_name()
    path.write_bytes(content)
    with pytest.raises(ValueError):
        publish.read_json(path)
    with pytest.raises(ValueError, match="abîmé|absent"):
        list(publish.read_rows(tmp_path, datasets.SECURITIES))


class TestLateFrenchReports:
    """Un rapport déposé en retard est rattrapé, un rapport déjà lu ne l'est pas deux fois."""

    def _read(
        self, monkeypatch: pytest.MonkeyPatch, known: set[str], broken: str = ""
    ) -> tuple[list[CompanyReport], list[str], SourceReport]:
        asked: list[str] = []

        def fake_download(url: str, *_: Any) -> io.BytesIO:
            asked.append(url)
            if broken and broken in url:
                raise web.DownloadError("panne")
            return io.BytesIO()

        monkeypatch.setattr(french_accounts, "download", fake_download)
        monkeypatch.setattr(french_accounts, "read_report", lambda _: _accounts(7))
        filings = [_filing(date(2026, 6, 1)), _filing(date(2026, 4, 1))]
        report = SourceReport()
        found = french_accounts.read_companies(filings, _TODAY, known, report)
        return found, asked, report

    def test_known_report_is_not_downloaded(self, monkeypatch: pytest.MonkeyPatch) -> None:
        known = {_filing(date(2026, 6, 1)).url}
        found, asked, report = self._read(monkeypatch, known)
        assert (found, asked) == ([], [])
        assert report.coverage["companies_already_known"] == 1

    def test_newer_report_than_the_known_one_is_read(self, monkeypatch: pytest.MonkeyPatch) -> None:
        found, asked, _ = self._read(monkeypatch, {_filing(date(2026, 4, 1)).url})
        assert [company.published for company in found] == [date(2026, 6, 1)]
        assert len(asked) == 1

    def test_failed_company_is_named(self, monkeypatch: pytest.MonkeyPatch) -> None:
        known = {_filing(date(2026, 4, 1)).url}
        found, _, report = self._read(monkeypatch, known, broken="2026-06")
        assert found == []
        assert report.rejected == {_TOTAL: "rapport du 2026-06-01 : panne"}
        assert report.status is Status.SUCCESS


class TestPublishedFiles:
    """Ce que chaque Iris télécharge."""

    def test_prices_have_one_file_per_month_and_never_change_for_nothing(
        self, tmp_path: Path
    ) -> None:
        price = DailyPrice(_EQUINOR, date(2026, 12, 23), 384.1, "NOK", "XOSL", 652_000_000.4)
        (path,) = write_prices([price], EURONEXT_PRICES, tmp_path)
        first = path.read_bytes()
        write_prices([price], EURONEXT_PRICES, tmp_path)
        assert path.name == "prices-euronext-2026-12.csv.gz"
        assert path.read_bytes() == first
        assert gzip.decompress(first).decode().splitlines() == [
            "isin,day,close,currency,venue,turnover,traded_at,source,kind",
            f"{_EQUINOR},2026-12-23,384.1,NOK,XOSL,652000000,,euronext_prices,last_trade",
        ]

    def test_exchange_missing_tonight_keeps_the_prices_of_last_night(self, tmp_path: Path) -> None:
        day = date(2026, 12, 23)
        paris = DailyPrice(_TOTAL, day, 50.1, "EUR", "XPAR", 9_000)
        milan = DailyPrice(_TOTAL, day, 50.0, "EUR", "BGEM", 1_000)
        oslo = DailyPrice(_EQUINOR, day, 384.1, "NOK", "XOSL", 5_000)
        write_prices([paris], EURONEXT_PRICES, tmp_path)
        (path,) = write_prices([milan, oslo], EURONEXT_PRICES, tmp_path)
        assert _rows(path) == [
            f"{_TOTAL},2026-12-23,50.1,EUR,XPAR,9000",
            f"{_EQUINOR},2026-12-23,384.1,NOK,XOSL,5000",
        ]

    def test_price_read_again_replaces_the_old_one_even_if_smaller(self, tmp_path: Path) -> None:
        day = date(2026, 12, 23)
        wrong = DailyPrice(_TOTAL, day, 99.0, "EUR", "XPAR", 9_000)
        fixed = DailyPrice(_TOTAL, day, 50.0, "EUR", "XPAR", 4_000)
        write_prices([wrong], EURONEXT_PRICES, tmp_path)
        (path,) = write_prices([fixed], EURONEXT_PRICES, tmp_path)
        assert _rows(path) == [f"{_TOTAL},2026-12-23,50.0,EUR,XPAR,4000"]

    def test_two_sources_never_share_a_file(self, tmp_path: Path) -> None:
        price = DailyPrice(_TOTAL, date(2026, 12, 23), 50.0, "EUR", "XPAR", 9_000)
        (ours,) = write_prices([price], EURONEXT_PRICES, tmp_path)
        (theirs,) = write_prices([price], SPARCERO_PRICES, tmp_path)
        assert ours.name != theirs.name
        assert "euronext" not in gzip.decompress(theirs.read_bytes()).decode()

    def test_accounts_of_past_nights_are_kept_and_never_go_back(self, tmp_path: Path) -> None:
        def write(isin: str, published: date, net_income: float) -> dict[str, Any]:
            report = CompanyReport(
                isin, "Société", published, "https://a.fr", _accounts(net_income)
            )
            path = write_accounts([report], tmp_path / "accounts.json.gz")
            return json.loads(gzip.decompress(path.read_bytes()))  # type: ignore[no-any-return]

        write(_TOTAL, date(2026, 4, 1), 1)
        write(_EQUINOR, date(2026, 4, 2), 2)
        write(_TOTAL, date(2026, 5, 1), 3)
        companies = write(_TOTAL, date(2026, 3, 1), 4)
        assert companies[_TOTAL]["periods"][0]["figures"] == {"net_income": 3}
        assert companies[_EQUINOR]["periods"][0]["figures"] == {"net_income": 2}

    def test_reports_of_past_nights_are_recognised(self, tmp_path: Path) -> None:
        path = tmp_path / "accounts-us.json.gz"
        assert published_sources(path) == set()
        for source in ("https://a.fr/1", "https://a.fr/2"):
            day = date(2026, 4, 1)
            accounts = replace(_accounts(1), standard="ifrs-full")
            write_accounts([CompanyReport(_TOTAL, "Société", day, source, accounts)], path)
        assert published_sources(path) == {"https://a.fr/2"}

    @pytest.mark.parametrize("missing", [("reading", "standard"), ("reading",), ()])
    def test_reports_read_by_an_older_version_are_read_again(
        self, tmp_path: Path, missing: tuple[str, ...]
    ) -> None:
        path = tmp_path / "accounts-us.json.gz"
        old = CompanyReport(_TOTAL, "Société", date(2026, 4, 1), "https://a.fr/1", _accounts(1))
        write_accounts([old], path)
        content = json.loads(gzip.decompress(path.read_bytes()))
        content[_TOTAL]["reading"] -= 1
        for field in missing:
            del content[_TOTAL][field]
        path.write_bytes(gzip.compress(json.dumps(content).encode()))
        assert published_sources(path) == set()
        # Relu, même s'il n'est pas plus récent, il remplace l'ancien.
        write_accounts([old], path)
        assert published_sources(path) == {"https://a.fr/1"}


class TestDownload:
    """Rien ne vient d'ailleurs que du site attendu, et rien n'est sans limite."""

    @pytest.mark.parametrize(
        "url",
        [
            "http://a.fr/x",
            "https://b.fr/x",
            "file:///C:/x",
            "https://a.fr.b.fr/x",
            "https://a.fr@b.fr",
        ],
    )
    def test_other_address_is_refused(self, url: str) -> None:
        with pytest.raises(web.DownloadError, match="adresse refusée"):
            web.download(url, "a.fr", 10)

    def test_too_big_or_redirected_file_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._answer(monkeypatch, "https://a.fr/x")
        assert web.download("https://a.fr/x", "a.fr", 100).read() == b"contenu"
        with pytest.raises(web.DownloadError, match="trop gros"):
            web.download("https://a.fr/x", "a.fr", 3)
        self._answer(monkeypatch, "https://ailleurs.fr/x")
        with pytest.raises(web.DownloadError, match="adresse refusée"):
            web.download("https://a.fr/x", "a.fr", 100)

    # 429 : le site demande de ralentir, il ne refuse pas. Un autre essai est donc utile.
    @pytest.mark.parametrize(("code", "attempts"), [(404, 1), (403, 1), (429, 4), (503, 4)])
    def test_only_a_breakdown_is_tried_again(
        self, monkeypatch: pytest.MonkeyPatch, code: int, attempts: int
    ) -> None:
        calls: list[str] = []

        def refuse(request: Any, **_: Any) -> None:
            calls.append(request.full_url)
            raise urllib.error.HTTPError(request.full_url, code, "", None, None)  # type: ignore[arg-type]

        _use_opener(monkeypatch, refuse)
        monkeypatch.setattr(web.time, "sleep", lambda _: None)
        with pytest.raises(web.DownloadError) as refusal:
            web.download("https://a.fr/x", "a.fr", 100)
        assert len(calls) == attempts
        # Un fichier absent n'est pas une panne : qui le demande peut vouloir faire la différence.
        assert isinstance(refusal.value, web.MissingFileError) is (code == 404)

    def test_contact_is_given_only_when_asked_for(self, monkeypatch: pytest.MonkeyPatch) -> None:
        agents: list[str] = []

        class Answer(io.BytesIO):
            url = "https://a.fr/x"
            headers: dict[str, str] = {}

        def answer(request: Any, **_: Any) -> Answer:
            agents.append(request.get_header("User-agent"))
            return Answer(b"contenu")

        _use_opener(monkeypatch, answer)
        web.download("https://a.fr/x", "a.fr", 100)
        web.download("https://a.fr/x", "a.fr", 100, "iris@example.com")
        assert agents == ["market-data-job/1.0", "market-data-job/1.0 iris@example.com"]

    @staticmethod
    def _answer(monkeypatch: pytest.MonkeyPatch, final_url: str) -> None:
        class Answer(io.BytesIO):
            url = final_url
            headers: dict[str, str] = {}

        _use_opener(monkeypatch, lambda *_, **__: Answer(b"contenu"))


def _use_opener(monkeypatch: pytest.MonkeyPatch, answer: Callable[..., Any]) -> None:
    """Remplace le réseau par cette réponse."""
    opener = SimpleNamespace(open=answer)
    monkeypatch.setattr(web.urllib.request, "build_opener", lambda *_: opener)


@pytest.mark.parametrize("module", ["scripts.market_data.__main__", "scripts.market_data.release"])
def test_the_night_starts_with_python_alone(module: str) -> None:
    """GitHub la lance sans rien installer : une bibliothèque de trop, et plus rien ne sort."""
    root = Path(__file__).resolve().parent.parent
    # `-S` cache les bibliothèques installées sur ce PC.
    started = subprocess.run(
        [sys.executable, "-S", "-c", f"import {module}"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert started.returncode == 0, started.stderr
