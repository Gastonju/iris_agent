"""Cours de chaque semaine et taux de change : de la nuit jusqu'à la relecture par l'application."""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.adapters.published_histories import (
    UnreadableHistories,
    read_histories,
    write_histories,
)
from modules.portfolio.adapters.published_rates import UnreadableRates, read_rates, write_rates
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.daily_price import DailyPrice
from modules.portfolio.entities.price_history import HistoryBook, Split, friday_of
from modules.portfolio.entities.security import Security, SecurityKind
from modules.portfolio.use_cases.keep_weeks import keep_weeks
from scripts.market_data import histories, sparcero_prices
from scripts.market_data.datasets import EXCHANGE_RATES, HISTORIES
from scripts.market_data.manifest import InvalidDataset, check_dataset
from scripts.market_data.publish import (
    read_json,
    write_american_tickers,
    write_json,
    write_price_jumps,
    write_securities,
)
from scripts.market_data.run_report import SourceReport
from tests._holdings import APPLE, LVMH, TOTAL, UNTIL, WORLD, price_book
from tests._statements import TODAY

_WEEKS = tuple(date(2026, 12, 4) + timedelta(weeks=n) for n in range(3))
_Prices = Mapping[date, float]


def _days(start: date, *prices: float) -> dict[date, float]:
    """Un cours par jour ouvré."""
    found, day = {}, start
    for price in prices:
        found[day] = price
        day += timedelta(days=3 if day.weekday() == 4 else 1)
    return found


# ─── Un cours par semaine ─────────────────────────────────────────────────────


class TestKeepWeeks:
    def test_the_last_price_of_each_week_is_kept(self) -> None:
        # Du lundi 30 novembre au mardi 15 décembre 2026.
        prices = _days(date(2026, 11, 30), *map(float, range(100, 112)))
        known = keep_weeks(prices, (), _WEEKS)
        assert known.closes == (104, 109, 111)
        assert (known.day, known.price, known.splits) == (date(2026, 12, 15), 111, ())

    def test_a_week_without_a_trade_stays_empty(self) -> None:
        prices = {date(2026, 12, 2): 50.0, date(2026, 12, 17): 55.0}
        assert keep_weeks(prices, (), _WEEKS).closes == (50, None, 55)

    def test_a_proven_split_puts_old_prices_on_the_new_scale(self) -> None:
        prices = {**_days(date(2026, 12, 7), 1_000, 1_010), **_days(date(2026, 12, 9), 101, 102)}
        split = PriceJump(date(2026, 12, 8), date(2026, 12, 9), Verdict.SPLIT, 10, "sec")
        known = keep_weeks({date(2026, 12, 4): 990.0, **prices}, [split], _WEEKS)
        assert known.closes == (99, 102, None)
        assert known.splits == (Split(date(2026, 12, 9), 10),)
        assert known.broken_on is None

    def test_a_price_split_a_day_early_does_not_hide_the_weeks_before(self) -> None:
        prices = _days(date(2026, 12, 3), 980, 1_000, 101, 100, 102)
        split = PriceJump(date(2026, 12, 7), date(2026, 12, 8), Verdict.SPLIT, 10, "sec")
        known = keep_weeks(prices, [split], _WEEKS)
        assert (known.closes, known.broken_on) == ((100, 102, None), None)

    def test_a_reverse_split_works_the_other_way(self) -> None:
        split = PriceJump(date(2026, 12, 4), date(2026, 12, 7), Verdict.SPLIT, 0.1, "sec")
        known = keep_weeks({date(2026, 12, 4): 1.0, date(2026, 12, 7): 10.0}, [split], _WEEKS)
        assert known.closes == (10, 10, None)

    def test_an_unexplained_jump_hides_what_came_before(self) -> None:
        prices = {date(2026, 12, 4): 100.0, date(2026, 12, 11): 20.0, date(2026, 12, 18): 21.0}
        known = keep_weeks(prices, (), _WEEKS)
        assert (known.closes, known.broken_on) == ((None, 20, 21), date(2026, 12, 11))

    def test_a_real_move_of_the_market_is_kept(self) -> None:
        prices = {date(2026, 12, 4): 100.0, date(2026, 12, 11): 20.0}
        crash = PriceJump(date(2026, 12, 4), date(2026, 12, 11), Verdict.MARKET_MOVE)
        known = keep_weeks(prices, [crash], _WEEKS)
        assert (known.closes, known.broken_on, known.splits) == ((100, 20, None), None, ())

    def test_the_last_price_is_exact_and_the_weekly_ones_are_short(self) -> None:
        known = keep_weeks({date(2026, 12, 18): 123.456789}, (), _WEEKS)
        assert (known.price, known.closes[-1]) == (123.456789, 123.46)


# ─── La nuit ──────────────────────────────────────────────────────────────────


def _night(
    monkeypatch: pytest.MonkeyPatch,
    directory: Path,
    series: Mapping[str, _Prices],
    fewest: int = 1,
) -> SourceReport:
    """Lance l'étape devant de faux cours, demandés pour les titres de la liste officielle."""
    listed = [Security(isin, isin, SecurityKind.SHARE, None, 3) for isin in (*series, TOTAL)]
    write_securities(TODAY, listed, directory)

    def stream(
        key: str, isins: set[str], since: date, today: date, _report: SourceReport
    ) -> Iterator[list[DailyPrice]]:
        assert (key, today, isins) == ("cle", TODAY, {*series, TOTAL})
        # Trois ans d'historique, à partir d'un lundi.
        assert since.weekday() == 0 and (today - since).days // 7 == 156
        for isin, prices in series.items():
            yield [
                DailyPrice(isin, day, close, "EUR", "TGAT", 1_000.0)
                for day, close in sorted(prices.items())
            ]

    monkeypatch.setattr(histories, "stream_prices", stream)
    monkeypatch.setattr(histories, "_FEWEST_PRICED", fewest)
    report = SourceReport()
    histories.prepare_histories("cle", directory, TODAY, report)
    return report


class TestNight:
    def test_the_file_is_what_the_application_reads(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        series = {
            WORLD: _days(date(2026, 11, 30), *[100.0] * 19),
            APPLE: _days(date(2026, 12, 9), 20.0, 21.0, 22.0),
        }
        report = _night(monkeypatch, tmp_path, series)
        path = tmp_path / HISTORIES.file_name()
        assert check_dataset(path, HISTORIES, TODAY).records > 0
        book = read_histories(read_json(path), TODAY)
        # La dernière semaine connue est celle du jeudi 24 décembre.
        assert (book.until, book.weeks[0], book.weeks[-1]) == (
            date(2026, 12, 24),
            date(2026, 12, 4),
            date(2026, 12, 25),
        )
        assert set(book.histories) == {WORLD, APPLE}
        assert book.histories[APPLE].closes == (None, 22, None, None)
        assert report.coverage["weeks"] == 4

    def test_a_security_that_stopped_trading_leaves_the_file(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        series = {
            WORLD: {date(2026, 12, 23): 100.0},
            LVMH: {date(2026, 12, 9): 50.0},  # Quatorze jours avant : encore utile.
            APPLE: {date(2026, 12, 8): 20.0},
        }
        report = _night(monkeypatch, tmp_path, series)
        book = read_histories(read_json(tmp_path / HISTORIES.file_name()), TODAY)
        assert set(book.histories) == {WORLD, LVMH}
        assert report.coverage["securities_kept"] == 2

    def test_splits_proven_for_american_shares_are_used(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        jump = PriceJump(date(2026, 12, 11), date(2026, 12, 14), Verdict.SPLIT, 4, "sec")
        write_price_jumps({"AAPL": ("320193", [jump])}, tmp_path)
        write_american_tickers({APPLE: ("AAPL", "320193")}, TODAY, tmp_path)
        series = {
            WORLD: _days(date(2026, 12, 11), 100.0, 100.0),
            APPLE: _days(date(2026, 12, 11), 400.0, 100.0),
        }
        report = _night(monkeypatch, tmp_path, series)
        known = read_histories(read_json(tmp_path / HISTORIES.file_name()), TODAY).histories[APPLE]
        assert (known.closes, known.splits) == ((100, 100), (Split(date(2026, 12, 14), 4),))
        assert (report.coverage["splits"], report.coverage["broken"]) == (1, 0)

    @pytest.mark.parametrize("isin", [APPLE, WORLD])
    def test_too_few_prices_keep_the_file_of_the_night_before(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, isin: str
    ) -> None:
        # Sans le fonds Monde, ou avec un seul titre au lieu de deux.
        with pytest.raises(ValueError, match="cours de 1 titres seulement"):
            _night(monkeypatch, tmp_path, {isin: _days(date(2026, 12, 9), 20.0)}, fewest=2)
        assert not (tmp_path / HISTORIES.file_name()).exists()

    def test_without_the_official_list_nothing_is_asked(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="securities"):
            histories.prepare_histories("cle", tmp_path, TODAY, SourceReport())

    def test_exchanges_of_one_security_are_asked_together(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Séparées, la plus active ne pourrait plus être choisie."""
        monkeypatch.setattr(sparcero_prices, "_SERIES_AT_ONCE", 5)
        monkeypatch.setattr(sparcero_prices, "ALLOWED_VENUES", frozenset("21"))
        assert list(sparcero_prices._batches(["C", "A", "B", "A"])) == [
            [("A", "1"), ("A", "2"), ("B", "1"), ("B", "2")],
            [("C", "1"), ("C", "2")],
        ]


# ─── Le fichier des cours ─────────────────────────────────────────────────────


def _written() -> dict[str, Any]:
    prices = price_book({WORLD: [100.0, 101.0, 102.0], LVMH: [50.0]})
    content = write_histories(prices)
    content["histories"][WORLD][3] = [["2026-12-08", 2.0]]
    return json.loads(json.dumps(content))  # type: ignore[no-any-return]


def test_weekly_prices_come_back_exactly() -> None:
    prices = price_book({WORLD: [100.0, None, 102.0], LVMH: [50.0]})
    content = json.loads(json.dumps(write_histories(prices)))
    assert read_histories(content, TODAY) == prices
    # Les semaines vides du début ne prennent pas de place.
    assert content["histories"][LVMH][2] == [50.0]


def _change(*path: str | int, to: object) -> Callable[[dict[str, Any]], None]:
    def change(content: dict[str, Any]) -> None:
        place: Any = content
        for step in path[:-1]:
            place = place[step]
        place[path[-1]] = to

    return change


@pytest.mark.parametrize(
    "change",
    [
        _change("version", to=0),
        _change("until", to="2027-01-01"),
        _change("first_week", to="2026-12-03"),
        _change("weeks", to=4),
        _change("weeks", to=0),
        _change("weeks", to=10**9),
        _change("histories", to={}),
        _change("histories", "FR0000121015", to=["2026-12-18", 1, [], [], None]),
        _change("histories", LVMH, 0, to="2026-12-19"),
        _change("histories", LVMH, 1, to=0),
        _change("histories", LVMH, 1, to="50"),
        _change("histories", LVMH, 1, to=float("nan")),
        _change("histories", LVMH, 2, to=[1, 2, 3, 4]),
        _change("histories", LVMH, 2, to=[-1]),
        _change("histories", LVMH, 2, to=[float("inf")]),
        _change("histories", LVMH, 3, to=[["2026-12-08", 5_000]]),
        _change("histories", LVMH, 3, to=[["2026-12-08", 0]]),
        _change("histories", LVMH, to=["2026-12-18", 50]),
    ],
)
def test_one_impossible_price_refuses_the_whole_file(
    tmp_path: Path, change: Callable[[dict[str, Any]], None]
) -> None:
    content = _written()
    assert read_histories(content, TODAY).histories[WORLD].splits == (Split(date(2026, 12, 8), 2),)
    change(content)
    with pytest.raises(UnreadableHistories):
        read_histories(content, TODAY)
    # La nuit le refuse aussi, avec le même contrôle.
    path = tmp_path / HISTORIES.file_name()
    path.write_bytes(gzip.compress(json.dumps(content).encode()))
    with pytest.raises(InvalidDataset):
        check_dataset(path, HISTORIES, TODAY)


def test_a_price_is_alive_for_two_weeks() -> None:
    prices = price_book({WORLD: [1.0] * 4, LVMH: [1.0, 1.0, None, None], TOTAL: [1.0] + [None] * 3})
    assert [prices.is_alive(isin) for isin in (WORLD, LVMH, TOTAL, APPLE)] == [
        True,
        True,
        False,
        False,
    ]


def test_the_week_in_progress_is_not_a_full_one() -> None:
    weeks = tuple(friday_of(UNTIL) + timedelta(weeks=n) for n in (-1, 0))
    assert HistoryBook(UNTIL, weeks, {}).full_weeks == 2
    assert HistoryBook(UNTIL - timedelta(days=1), weeks, {}).full_weeks == 1


# ─── Les taux ─────────────────────────────────────────────────────────────────


def _rates(**changes: Sequence[float | None]) -> dict[date, dict[str, float]]:
    """Trois jours, vus par la nuit. Une devise que la BCE ne suivait pas encore est absente."""
    days = date(1999, 1, 4), date(2026, 12, 23), date(2026, 12, 24)
    series = {name: (1.0, 1.0, 1.0) for name in Currency} | changes
    found: dict[date, dict[str, float]] = {}
    for index, day in enumerate(days):
        values = {name: known[index] for name, known in series.items()}
        found[day] = {name: value for name, value in values.items() if value is not None}
    return found


def test_official_rates_are_published_without_any_change(tmp_path: Path) -> None:
    rates = _rates(USD=(1.1789, 1.17231, 1.1723), CNY=(None, 8.2, 8.25))
    path = write_json(tmp_path / EXCHANGE_RATES.file_name(), write_rates(rates))
    check_dataset(path, EXCHANGE_RATES, TODAY)
    book = read_rates(read_json(path), TODAY)
    assert book.rates["USD"] == (1.1789, 1.17231, 1.1723)
    assert book.rates["CNY"] == (None, 8.2, 8.25)
    assert "EUR" not in book.rates and book.currencies[0] == "EUR"


def test_a_currency_that_disappeared_is_not_published() -> None:
    assert "HRK" not in write_rates(_rates(HRK=(7.5, 7.5, None)))["rates"]


def test_a_rate_is_that_of_the_day_or_of_the_day_before_never_an_old_one() -> None:
    book = read_rates(write_rates(_rates(USD=(1.0, 1.25, 1.5), GBP=(0.5, 0.5, 0.75))), TODAY)
    assert book.change("EUR", "USD", date(2026, 12, 23)) == 1.25
    assert book.change("USD", "EUR", date(2026, 12, 23)) == 0.8
    # Un samedi prend le taux de la veille ; livre et dollar passent par l'euro.
    assert book.change("GBP", "USD", TODAY) == 2
    assert book.change("USD", "USD", date(1980, 1, 1)) == 1
    # Ni avant l'euro, ni au milieu d'un trou de plusieurs années.
    assert book.change("EUR", "USD", date(1998, 12, 31)) is None
    assert book.change("EUR", "USD", date(2010, 6, 1)) is None
    assert book.change("EUR", "XYZ", TODAY) is None


@pytest.mark.parametrize(
    "change",
    [
        _change("version", to=0),
        _change("days", to=[]),
        _change("days", 2, to="2027-01-01"),
        _change("days", 1, to="1999-01-04"),
        _change("rates", "USD", 1, to=0),
        _change("rates", "USD", 1, to=-1),
        _change("rates", "USD", 1, to="1.1"),
        _change("rates", "USD", 1, to=True),
        _change("rates", "USD", 2, to=None),
        _change("rates", "USD", to=[1.0]),
        _change("rates", "dollar", to=[1.0, 1.0, 1.0]),
        lambda content: content["rates"].pop("JPY"),
        lambda content: content.pop("days"),
    ],
)
def test_one_impossible_rate_refuses_the_whole_file(
    change: Callable[[dict[str, Any]], None],
) -> None:
    content = json.loads(json.dumps(write_rates(_rates())))
    read_rates(content, TODAY)
    change(content)
    with pytest.raises(UnreadableRates):
        read_rates(content, TODAY)
