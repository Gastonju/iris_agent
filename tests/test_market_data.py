"""Tests de la tâche de nuit : cours d'Euronext, rapports français, fichiers communs."""

from __future__ import annotations

import gzip
import io
import json
import logging
import urllib.error
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.adapters.esef_reader import EsefError
from modules.portfolio.entities.company_accounts import CompanyAccounts, Figure, FiscalYear
from modules.portfolio.entities.daily_price import DailyPrice, most_active
from scripts.market_data import __main__ as job
from scripts.market_data import euronext_prices, french_accounts, web
from scripts.market_data.french_accounts import CompanyReport, Filing
from scripts.market_data.publish import write_accounts, write_prices

_TODAY = date(2026, 12, 25)
_TOTAL, _EQUINOR = "FR0000120271", "NO0010096985"
_COLUMNS = (
    "TradingDateTime,MifidInstrumentID,MifidPrice,MifidQuantity,MifidPriceNotation,MifidCurrency,"
    "MmtMarketMechanism,MmtModificationIndicator,MmtContributionToPrice,Venue"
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
        **changes,
    }
    return (
        f"2026-12-23T{time}Z,{row['isin']},{price},{row['quantity']},{row['notation']},"
        f"{row['currency']},{row['mechanism']},{row['modification']},{row['contribution']},"
        f"{row['venue']}"
    )


def _archive(*trades: str, columns: str = _COLUMNS) -> io.BytesIO:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as files:
        files.writestr("Trades.csv", "\n".join(("(c) Euronext", columns, *trades)) + "\n")
    archive.seek(0)
    return archive


class TestEuronextPrices:
    """Le cours de clôture est la dernière transaction qui fait vraiment le prix."""

    def test_close_is_the_last_trade_even_if_lines_are_shuffled(self) -> None:
        prices = euronext_prices.read_trades_file(
            _archive(_trade("16:35:10", "52.5"), _trade("08:00:00", "50"), _trade("12:00:00", "99"))
        )
        assert prices == [DailyPrice(_TOTAL, date(2026, 12, 23), 52.5, "EUR", "XPAR", 2015.0)]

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
            prices, missing = euronext_prices.download_closing_prices(_TODAY)
        assert len(prices) == len(euronext_prices.FILES) - len(missing)
        assert missing == ["OSL EQUITIES", "OSL ETFS_FUNDS"]
        assert "Euronext OSL" in caplog.text

    def test_session_of_the_day_is_not_a_close(self, monkeypatch: pytest.MonkeyPatch) -> None:
        archive = _archive(_trade("10:00:00", "50")).getvalue()
        monkeypatch.setattr(euronext_prices, "download", lambda *_: io.BytesIO(archive))
        assert euronext_prices.download_closing_prices(date(2026, 12, 23)) == ([], [])
        assert euronext_prices.download_closing_prices(date(2026, 12, 24))[0]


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
    return CompanyAccounts("EUR", (FiscalYear(date(2025, 1, 1), end, figures),))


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

    def test_unexpected_answer_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(french_accounts, "download", lambda *_: io.BytesIO(b'{"error": 1}'))
        with pytest.raises(ValueError, match="illisible"):
            french_accounts.list_filings(date(2026, 1, 1))

    def test_older_report_is_used_when_the_newest_is_unusable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fake_read(content: io.BytesIO) -> CompanyAccounts:
            text = content.getvalue().decode()
            if "2026-06" in text:
                raise EsefError("traduction sans étiquettes")
            # Exercice pas encore fini : le contrôle doit le refuser.
            return _accounts(1, date(2026, 12, 31)) if "2026-05" in text else _accounts(7)

        monkeypatch.setattr(french_accounts, "download", lambda url, *_: io.BytesIO(url.encode()))
        monkeypatch.setattr(french_accounts, "read_esef", fake_read)
        filings = [_filing(date(2026, month, 1)) for month in (6, 5, 4)]
        (report,) = french_accounts.read_companies(filings, _TODAY)
        assert report.filing.published == date(2026, 4, 1)
        assert report.accounts == _accounts(7)


class TestPublishedFiles:
    """Ce que chaque Iris télécharge."""

    def test_prices_have_one_file_per_day_and_never_change_for_nothing(
        self, tmp_path: Path
    ) -> None:
        price = DailyPrice(_EQUINOR, date(2026, 12, 23), 384.1, "NOK", "XOSL", 652_000_000.4)
        (path,) = write_prices([price], tmp_path)
        first = path.read_bytes()
        write_prices([price], tmp_path)
        assert path.name == "prices-2026-12-23.csv.gz"
        assert path.read_bytes() == first
        assert gzip.decompress(first).decode().splitlines() == [
            "isin,close,currency,venue,turnover",
            f"{_EQUINOR},384.1,NOK,XOSL,652000000",
        ]

    def test_exchange_missing_tonight_keeps_the_prices_of_last_night(self, tmp_path: Path) -> None:
        day = date(2026, 12, 23)
        paris = DailyPrice(_TOTAL, day, 50.1, "EUR", "XPAR", 9_000)
        milan = DailyPrice(_TOTAL, day, 50.0, "EUR", "BGEM", 1_000)
        oslo = DailyPrice(_EQUINOR, day, 384.1, "NOK", "XOSL", 5_000)
        write_prices([paris], tmp_path)
        (path,) = write_prices([milan, oslo], tmp_path)
        assert gzip.decompress(path.read_bytes()).decode().splitlines()[1:] == [
            f"{_TOTAL},50.1,EUR,XPAR,9000",
            f"{_EQUINOR},384.1,NOK,XOSL,5000",
        ]

    def test_accounts_of_past_nights_are_kept_and_never_go_back(self, tmp_path: Path) -> None:
        def write(isin: str, published: date, net_income: float) -> dict[str, Any]:
            report = CompanyReport(_filing(published, isin), _accounts(net_income))
            path = write_accounts([report], tmp_path)
            return json.loads(gzip.decompress(path.read_bytes()))  # type: ignore[no-any-return]

        write(_TOTAL, date(2026, 4, 1), 1)
        write(_EQUINOR, date(2026, 4, 2), 2)
        write(_TOTAL, date(2026, 5, 1), 3)
        companies = write(_TOTAL, date(2026, 3, 1), 4)
        assert companies[_TOTAL]["years"][0]["figures"] == {"net_income": 3}
        assert companies[_EQUINOR]["years"][0]["figures"] == {"net_income": 2}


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

    @pytest.mark.parametrize(("code", "attempts"), [(404, 1), (429, 1), (503, 3)])
    def test_only_a_breakdown_is_tried_again(
        self, monkeypatch: pytest.MonkeyPatch, code: int, attempts: int
    ) -> None:
        calls: list[str] = []

        def refuse(request: Any, **_: Any) -> None:
            calls.append(request.full_url)
            raise urllib.error.HTTPError(request.full_url, code, "", None, None)  # type: ignore[arg-type]

        monkeypatch.setattr(web.urllib.request, "urlopen", refuse)
        monkeypatch.setattr(web.time, "sleep", lambda _: None)
        with pytest.raises(web.DownloadError):
            web.download("https://a.fr/x", "a.fr", 100)
        assert len(calls) == attempts

    @staticmethod
    def _answer(monkeypatch: pytest.MonkeyPatch, final_url: str) -> None:
        class Answer(io.BytesIO):
            url = final_url

        monkeypatch.setattr(web.urllib.request, "urlopen", lambda *_, **__: Answer(b"contenu"))


class TestJob:
    """Une source en panne se voit, sans effacer ce que l'autre a donné."""

    @pytest.mark.parametrize(
        ("prices_ok", "missing", "accounts_ok", "code"),
        [
            (True, [], True, 0),
            (True, ["OSL EQUITIES"], True, 1),
            (True, [], False, 1),
            (False, [], True, 1),
        ],
    )
    def test_exit_code(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        prices_ok: bool,
        missing: list[str],
        accounts_ok: bool,
        code: int,
    ) -> None:
        price = DailyPrice(_TOTAL, date(2026, 12, 23), 50.0, "EUR", "XPAR", 1_000)
        report = CompanyReport(_filing(date(2026, 4, 1)), _accounts(7))

        def list_filings(_: date) -> list[Filing]:
            if not accounts_ok:
                raise web.DownloadError("panne")
            return [report.filing]

        monkeypatch.setattr(
            euronext_prices,
            "download_closing_prices",
            lambda _: ([price] if prices_ok else [], missing),
        )
        monkeypatch.setattr(french_accounts, "list_filings", list_filings)
        monkeypatch.setattr(french_accounts, "read_companies", lambda *_: [report])
        monkeypatch.setattr("sys.argv", ["market_data", str(tmp_path / "out")])
        assert job.main() == code
        files = {path.name for path in (tmp_path / "out").iterdir()}
        assert ("prices-2026-12-23.csv.gz" in files, "accounts.json.gz" in files) == (
            prices_ok,
            accounts_ok,
        )
        assert "Euronext N.V." in (tmp_path / "out" / "NOTICE.txt").read_text(encoding="utf-8")
