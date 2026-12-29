"""Tests des cours frais : bonne bourse, bons jours, et une clé qui ne fuit pas."""

from __future__ import annotations

import gzip
import io
import json
import urllib.error
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from modules.portfolio.entities.daily_price import DailyPrice
from scripts.market_data import sparcero_prices, web
from scripts.market_data.run_report import SourceReport, Status
from tests._market_samples import DAMAGED_GZIP

_KEY = "cle-de-test"
_APPLE, _OTHER = "US0378331005", "US5949181045"
_SINCE, _TODAY = date(2026, 12, 21), date(2026, 12, 24)


def _moment(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp())


def _history(*candles: list[Any], venue: str = "XMIL", currency: str = "EUR") -> dict[str, Any]:
    return {
        "operatingVenue": venue,
        "isin": _APPLE,
        "currency": currency,
        "candles": [[_moment(day), *rest] for day, *rest in candles],
    }


class TestPrices:
    """Un seul cours par jour : celui de la bourse où il s'échange le plus d'argent."""

    def _run(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *series: dict[str, Any],
        venues: tuple[str, ...] = ("XMIL", "TGAT"),
        fields: tuple[str, ...] = ("t", "c", "v"),
        isins: tuple[str, ...] = (_APPLE,),
    ) -> list[DailyPrice]:
        self.asked: list[list[str]] = []
        last = {isin: {venue: {"EUR": {"p": 1, "t": 1}} for venue in venues} for isin in isins} | {
            "DE0007164600": {"XMIL": {"EUR": {"p": 1, "t": 1}}}
        }

        def download(url: str, host: str, _size: int, *, key: str) -> io.BytesIO:
            assert (host, key) == ("mifid.sparcero.com", _KEY)
            assert _KEY not in url
            if url.endswith("last-prices.json.gz"):
                return io.BytesIO(gzip.compress(json.dumps(last).encode()))
            question = parse_qs(urlsplit(url).query)
            assert (question["from"], question["to"]) == (["2026-12-21"], ["2026-12-24"])
            self.asked.append(question["pairs"][0].split(","))
            return io.BytesIO(json.dumps({"fields": fields, "series": series}).encode())

        monkeypatch.setattr(sparcero_prices, "download", download)
        self.report = SourceReport()
        return sparcero_prices.download_prices(_KEY, [*isins, _OTHER], _SINCE, _TODAY, self.report)

    def _asked_venues(self) -> set[str]:
        return {pair.split(":")[0] for pairs in self.asked for pair in pairs}

    def test_most_active_exchange_wins_each_day(self, monkeypatch: pytest.MonkeyPatch) -> None:
        prices = self._run(
            monkeypatch,
            _history(["2026-12-22", 320.5, 10], ["2026-12-23", 321.0, 50]),
            _history(["2026-12-22", 320.7, 90], ["2026-12-23", 321.4, 20], venue="TGAT"),
        )
        assert [(p.day.day, p.close, p.venue, p.turnover) for p in prices] == [
            (22, 320.7, "TGAT", 28863.0),
            (23, 321.0, "XMIL", 16050.0),
        ]
        venues = sorted(sparcero_prices.ALLOWED_VENUES)
        assert self.asked == [[f"{venue}:{isin}" for isin in (_APPLE, _OTHER) for venue in venues]]

    def test_share_that_did_not_trade_for_four_days_keeps_its_last_price(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Le lendemain de Noël, la liste des derniers prix est presque vide.
        prices = self._run(monkeypatch, _history(["2026-12-21", 320.5, 10]), venues=())
        assert [(price.isin, price.day.day) for price in prices] == [(_APPLE, 21)]
        assert self.report.status is Status.SUCCESS
        assert self.report.coverage["series_expected"] == 0
        assert self.report.coverage["securities_priced"] == 1

    def test_a_night_that_runs_late_does_not_miss_what_only_traded_today(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Le 28 décembre 2026, GitHub a lancé la nuit à 13 h, bourses ouvertes : 63 titres échangés
        # pour la première fois ce jour-là ont semblé manquer, et la nuit a fini en rouge.
        prices = self._run(monkeypatch, _history(["2026-12-24", 320.5, 10]), venues=("XMIL",))
        assert prices == []
        assert self.report.status is Status.SUCCESS
        assert self.report.coverage["series_missing"] == 0

    def test_the_running_session_is_ignored_before_any_check(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Personne n'a vu comment Sparcero date une séance en cours : elle ne doit rien casser."""
        prices = self._run(
            monkeypatch,
            _history(["2026-12-22", 320.5, 10], ["2026-12-24T13:05:17", 330.0, 4]),
            _history(["2026-12-24", None, 4], ["2026-12-24T09:00:02", -1, 4], venue="TGAT"),
        )
        assert [(price.day.day, price.close) for price in prices] == [(22, 320.5)]
        assert self.report.status is Status.SUCCESS
        assert self.report.coverage["series_missing"] == 0
        assert self.report.coverage["observations_rejected"] == 0

    def test_only_real_trading_days_are_kept(self, monkeypatch: pytest.MonkeyPatch) -> None:
        candles = (
            ["2026-12-19", 1, 5],  # samedi
            ["2026-12-21", 2, 0],  # aucun échange
            ["2026-12-22", None, None],
            ["2026-12-23", 3, 5],
            ["2026-12-24", 4, 5],  # séance en cours
        )
        assert [p.close for p in self._run(monkeypatch, _history(*candles))] == [3]

    def test_day_without_a_trade_never_gets_the_price_of_another_day(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        candles = (["2026-12-21", 320.5, 10], ["2026-12-22", 320.5, 0], ["2026-12-23", None, 0])
        prices = self._run(monkeypatch, _history(*candles), venues=("XMIL",))
        assert [p.day.day for p in prices] == [21]
        assert self.report.coverage["days_without_trade"] == 2
        assert self.report.coverage["observations_rejected"] == 0

    @pytest.mark.parametrize(
        "wrong",
        [[0, 5], [-3, 5], [None, 5], ["3", 5], [True, 5], [3, -5], [3, "5"], [float("inf"), 5]],
        ids=str,
    )
    def test_price_and_volume_are_checked_separately(
        self, monkeypatch: pytest.MonkeyPatch, wrong: list[Any]
    ) -> None:
        good = [["2026-12-22", 3, 5]] * 200
        prices = self._run(monkeypatch, _history(["2026-12-21", *wrong], *good), venues=("XMIL",))
        assert {p.day.day for p in prices} == {22}
        assert self.report.coverage["observations_rejected"] == 1

    def test_many_impossible_prices_stop_everything(self, monkeypatch: pytest.MonkeyPatch) -> None:
        with pytest.raises(ValueError, match="impossibles"):
            self._run(monkeypatch, _history(["2026-12-21", -1, 5], ["2026-12-22", 3, 5]))

    def test_moment_that_is_not_a_session_day_is_refused(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        series = _history(*[["2026-12-22", 3, 5]] * 200)
        series["candles"].append([_moment("2026-12-23") + 3_600, 4, 5])
        assert {p.close for p in self._run(monkeypatch, series, venues=("XMIL",))} == {3}

    def test_incomplete_answer_is_used_but_reported(self, monkeypatch: pytest.MonkeyPatch) -> None:
        prices = self._run(monkeypatch, _history(["2026-12-22", 3, 5]))
        assert len(prices) == 1
        assert self.report.status is Status.PARTIAL
        assert self.report.problems == ["1 séries absentes de la réponse"]
        assert self.report.coverage["series_expected"] == 2
        assert self.report.coverage["series_missing"] == 1
        assert self.report.coverage["last_day"] == "2026-12-22"

    def test_day_with_missing_trades_comes_from_another_exchange(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        busy = _history(["2026-12-22", 320.7, 90], ["2026-12-23", 321.4, 90], venue="TGAT")
        quiet = _history(["2026-12-22", 320.5, 10])
        marked = {"incomplete_days": ["2026-12-22", "2026-12-23"]}
        assert self._run(monkeypatch, busy | marked, quiet) == [
            DailyPrice(_APPLE, date(2026, 12, 22), 320.5, "EUR", "XMIL", 3205.0)
        ]
        assert self.report.coverage["days_incomplete"] == 2

    @pytest.mark.parametrize("days", [None, ["22/12/2026"], [20_261_222]], ids=str)
    def test_unreadable_list_of_missing_days_stops_everything(
        self, monkeypatch: pytest.MonkeyPatch, days: Any
    ) -> None:
        series = _history(["2026-12-22", 3, 5]) | {"incomplete_days": days}
        with pytest.raises(ValueError, match=r"illisible|isoformat"):
            self._run(monkeypatch, series)

    @pytest.mark.parametrize(("missing", "status"), [(2, Status.SUCCESS), (3, Status.PARTIAL)])
    def test_a_few_silent_securities_are_not_a_failure(
        self, monkeypatch: pytest.MonkeyPatch, missing: int, status: Status
    ) -> None:
        venues = tuple(f"V{n:03d}" for n in range(200))
        answer = [_history(["2026-12-22", 3, 5], venue=venue) for venue in venues[missing:]]
        monkeypatch.setattr(sparcero_prices, "ALLOWED_VENUES", frozenset(venues))
        monkeypatch.setattr(sparcero_prices, "_SERIES_AT_ONCE", 200)
        self._run(monkeypatch, *answer, venues=venues)
        assert self.report.coverage["series_received"] == 200 - missing
        assert self.report.status is status

    def test_other_currency_and_private_deals_are_left_out(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        dollars = _history(["2026-12-22", 350, 5], currency="USD")
        assert self._run(monkeypatch, dollars, venues=("XMIL", "XOFF", "SINT")) == []
        assert self._asked_venues() == sparcero_prices.ALLOWED_VENUES
        assert not {"XOFF", "SINT"} & sparcero_prices.ALLOWED_VENUES

    def test_exchange_that_forbids_or_charges_redistribution_is_never_asked(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # gettex, Xetra, Francfort, Stuttgart, Vienne, Lang & Schwarz, Cboe : voir DATA_LICENSES.md.
        others = ("XMUN", "XETR", "XFRA", "XSTU", "XWBO", "LSSI", "CEUX")
        answer = _history(["2026-12-22", 3, 5], venue="XAMS")
        prices = self._run(monkeypatch, answer, venues=(*others, "XAMS"))
        assert self._asked_venues() == sparcero_prices.ALLOWED_VENUES
        assert len(prices) == 1
        assert not sparcero_prices.ALLOWED_VENUES & set(others)

    def test_answer_beside_the_question_is_never_published(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Une bourse qui interdit la redistribution, puis une société jamais demandée.
        closed = _history(["2026-12-22", 9, 500], venue="XETR")
        stranger = _history(["2026-12-22", 9, 500]) | {"isin": "FR0000120271"}
        prices = self._run(monkeypatch, _history(["2026-12-22", 3, 5]), closed, stranger)
        assert {(price.isin, price.venue) for price in prices} == {(_APPLE, "XMIL")}
        assert self.report.coverage["series_received"] == 1

    def test_every_exchange_read_has_its_terms_in_the_documentation(self) -> None:
        page = Path(__file__).parent.parent / "DATA_LICENSES.md"
        licences = page.read_text(encoding="utf-8")
        assert all(f"`{venue}`" in licences for venue in sparcero_prices.ALLOWED_VENUES)

    def test_long_list_is_asked_in_several_parts(self, monkeypatch: pytest.MonkeyPatch) -> None:
        venues = sorted(sparcero_prices.ALLOWED_VENUES)
        isins = tuple(f"US{n:010d}" for n in range(50))
        self._run(monkeypatch, isins=isins)
        assert [len(pairs) for pairs in self.asked] == [96, 96, 96, 18]
        # Les bourses d'un titre restent ensemble : la plus active se choisit dans une réponse.
        shared = {pair.split(":")[1] for pair in self.asked[0]}
        assert shared.isdisjoint(pair.split(":")[1] for pair in self.asked[1])
        wanted = {f"{venue}:{isin}" for venue in venues for isin in (*isins, _OTHER)}
        assert sorted(pair for pairs in self.asked for pair in pairs) == sorted(wanted)

    def test_unexpected_answer_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        with pytest.raises(ValueError, match="inattendues"):
            self._run(monkeypatch, fields=("t", "o", "v"))
        with pytest.raises(ValueError, match="illisible"):
            self._run(monkeypatch, {"currency": "EUR"})

    @pytest.mark.parametrize("answer", [b"<html>", DAMAGED_GZIP], ids=["page web", "abîmé"])
    def test_a_damaged_list_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, answer: bytes
    ) -> None:
        monkeypatch.setattr(sparcero_prices, "download", lambda *_, **__: io.BytesIO(answer))
        with pytest.raises(ValueError, match="illisibles"):
            sparcero_prices.download_prices(_KEY, [_APPLE], _SINCE, _TODAY, SourceReport())


class TestKey:
    """La clé part dans l'en-tête, vers un seul site."""

    def test_key_is_in_the_header_and_redirections_are_refused(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        requests: list[urllib.request.Request] = []

        class Answer(io.BytesIO):
            url = "https://a.fr/x"
            headers: dict[str, str] = {}

        class Opener:
            def open(self, request: urllib.request.Request, **_: Any) -> Answer:
                requests.append(request)
                return Answer(b"contenu")

        def build_opener(*handlers: Any) -> Opener:
            (handler,) = (handler() for handler in handlers)
            for address in ("https://b.fr", "https://a.fr/y"):
                assert handler.redirect_request(request, None, 302, "", {}, address) is None
            return Opener()

        request = urllib.request.Request("https://a.fr/x")
        monkeypatch.setattr(web.urllib.request, "build_opener", build_opener)
        assert web.download("https://a.fr/x", "a.fr", 100, key=_KEY).read() == b"contenu"
        (request,) = requests
        assert request.get_header("Authorization") == f"Bearer {_KEY}"
        assert _KEY not in request.full_url

    def test_refused_key_never_appears_in_the_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        class Opener:
            def open(self, request: urllib.request.Request, **_: Any) -> None:
                raise urllib.error.HTTPError(request.full_url, 401, "", None, None)  # type: ignore[arg-type]

        monkeypatch.setattr(web.urllib.request, "build_opener", lambda *_: Opener())
        with pytest.raises(web.DownloadError) as caught:
            web.download("https://a.fr/x", "a.fr", 100, key=_KEY)
        assert _KEY not in f"{caught.value!r} {caught.value.__cause__!r}"
