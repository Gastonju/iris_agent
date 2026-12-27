"""Tests de la mesure des tendances la nuit : les frais, les cours, et ce qui est publié."""

from __future__ import annotations

import gzip
import io
import json
from collections.abc import Collection, Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.adapters.published_trends import read_trends
from modules.portfolio.adapters.shared_feeds import SharedFeeds
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.daily_price import DailyPrice
from modules.portfolio.entities.trend import Topic
from modules.portfolio.use_cases.track_ideas import WORLD_FUND
from scripts.market_data import sparcero_etfs, trends
from scripts.market_data.datasets import TRENDS, InvalidDataset, check_dataset
from scripts.market_data.publish import read_json, write_json
from scripts.market_data.run_report import SourceReport
from shared.web_file import WebFile
from tests._ideas import book, edition
from tests._statements import TODAY
from tests._trends import BRENT, rates, trend_book, walk

_KEY = "cle-secrete"
_WTI = "GB00B15KXV33"


class TestFees:
    """Le total des frais, ou rien : les seuls frais de gestion tromperaient."""

    @staticmethod
    def _read(
        monkeypatch: pytest.MonkeyPatch, content: object, isins: Collection[str] = (BRENT, _WTI)
    ) -> tuple[dict[str, float], SourceReport]:
        def download(url: str, host: str, _size: int, *, key: str, key_parameter: str) -> Any:
            assert url.startswith(f"https://{host}/") and host.endswith(".sparcero.com")
            assert (key, key_parameter) == (_KEY, "api_key") and _KEY not in url
            return io.BytesIO(json.dumps(content).encode())

        monkeypatch.setattr(sparcero_etfs, "download", download)
        report = SourceReport()
        return sparcero_etfs.download_fees(_KEY, isins, report), report

    @staticmethod
    def _entry(isin: str | None = BRENT, **fees: object) -> dict[str, Any]:
        return {"isin": isin, "fees": {name: {"value": value} for name, value in fees.items()}}

    def test_only_the_followed_products_are_kept(self, monkeypatch: pytest.MonkeyPatch) -> None:
        rows = [
            self._entry(expenseRatio=0.49),
            self._entry("IE00B4L5Y983", ter=0.2),
            {"name": "sans code"},
            self._entry(None, ter=0.1),
        ]
        fees, report = self._read(monkeypatch, {"entries": rows})
        assert fees == {BRENT: pytest.approx(0.0049)}
        assert report.coverage == {"products_expected": 2, "products_found": 1, "fees_known": 1}

    @pytest.mark.parametrize(
        ("fees", "expected"),
        [
            ({"totalExpenseRatio": 0.3, "managementFee": 0.1}, 0.003),
            ({"ter": 0.0, "totalExpenseRatio": 0.3}, 0.0),
            ({"ter": 49, "realOngoingCharges": 0.5}, 0.005),
            ({"managementFee": 0.1}, None),
            ({"ter": "0.3"}, None),
            ({"ter": None}, None),
            ({"ter": -0.1}, None),
            ({"ter": True}, None),
            ({}, None),
        ],
    )
    def test_which_fee_is_read(
        self, monkeypatch: pytest.MonkeyPatch, fees: Mapping[str, object], expected: float | None
    ) -> None:
        found, _ = self._read(monkeypatch, {"entries": [self._entry(**fees)]})
        assert found.get(BRENT) == (None if expected is None else pytest.approx(expected))

    @pytest.mark.parametrize(
        "content", [{}, [], {"entries": None}, {"entries": [3]}, {"entries": []}]
    )
    def test_another_format_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, content: object
    ) -> None:
        with pytest.raises(ValueError, match="Sparcero"):
            self._read(monkeypatch, content)


class TestNight:
    """Aucun cours ne sort : seulement des évolutions et des liens."""

    @staticmethod
    def _prepare(
        monkeypatch: pytest.MonkeyPatch, directory: Path, missing: int = 0
    ) -> SourceReport:
        def download(
            key: str, isins: Collection[str], since: date, today: date, _report: SourceReport
        ) -> list[DailyPrice]:
            assert key == _KEY and today == TODAY
            # Un an compté depuis le dernier cours, même après un long week-end.
            assert since <= TODAY - timedelta(365 + 7 + 7)
            assert isins[0] == WORLD_FUND  # type: ignore[index]
            return [
                DailyPrice(isin, day, close, "EUR", "TGAT", 1_000.0)
                for seed, isin in enumerate(isins)
                if not 0 < seed <= missing
                for day, close in walk(seed).items()
            ]

        monkeypatch.setattr(trends, "download_prices", download)
        report = SourceReport()
        trends.prepare_trends(_KEY, directory, TODAY, report, rates(), {BRENT: 0.0049})
        return report

    def test_a_whole_night(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        report = self._prepare(monkeypatch, tmp_path)
        path = tmp_path / "trends.json.gz"
        check_dataset(path, TRENDS, TODAY)
        books = read_trends(read_json(path), TODAY)
        for currency, own in ((Currency.EURO, Topic.EURO), (Currency.DOLLAR, Topic.DOLLAR)):
            assert {found.topic for found in books[currency].trends} == set(Topic) - {own}
            assert report.coverage[f"{currency}_topics"] == len(Topic) - 1
            assert report.coverage[f"{currency}_absent"] == own
        (oil,) = (t for t in books[Currency.EURO].trends if t.topic is Topic.OIL)
        assert (oil.products[0].isin, oil.products[0].fee) == (BRENT, 0.0049)
        written = gzip.decompress(path.read_bytes()).decode()
        assert _KEY not in written and '"close"' not in written and '"prices"' not in written

    def test_too_many_missing_topics_keep_the_file_of_the_night_before(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        with pytest.raises(ValueError, match="sujets sans mesure"):
            self._prepare(monkeypatch, tmp_path, missing=30)
        assert not (tmp_path / "trends.json.gz").exists()

    def test_a_wrong_file_is_never_published(self, tmp_path: Path) -> None:
        path = write_json(tmp_path / TRENDS.file_name(), {"version": 1, "books": {}})
        with pytest.raises(InvalidDataset, match="devise absente"):
            check_dataset(path, TRENDS, TODAY)


class TestFeed:
    """Le fichier de la nuit, lu par l'application."""

    @staticmethod
    def _site(directory: Path) -> dict[str, bytes]:
        books = dict.fromkeys(Currency, trend_book())
        staged = edition(directory, book(), trends=books)
        return {path.name: path.read_bytes() for path in staged.iterdir()}

    @staticmethod
    def _feeds(directory: Path, site: Mapping[str, bytes]) -> SharedFeeds:
        def download(address: str, _max_bytes: int) -> WebFile | None:
            data = site.get(address.rpartition("/")[2])
            return None if data is None else WebFile(address, data)

        return SharedFeeds(directory, download)

    def test_the_file_is_read_and_kept(self, tmp_path: Path) -> None:
        site = self._site(tmp_path / "robot")
        received = self._feeds(tmp_path / "pc", site).refresh(TODAY).trends
        assert received is not None
        assert received.content == dict.fromkeys(Currency, trend_book())
        assert "Market data by Sparcero" in received.notices[0]
        assert "© 2026 Euronext N.V." in received.notices[1]
        assert received.notices[2:] == (
            "Source: ECB statistics.",
            "ETF data by Sparcero.",
            "Trends computed by Iris. Not investment advice.",
        )
        offline = self._feeds(tmp_path / "pc", {})
        assert offline.refresh(TODAY).trends is None
        assert offline.saved(TODAY).trends == received

    @pytest.mark.parametrize("name", ["sparcero_etfs", "ecb_rates", "sparcero_prices"])
    def test_nothing_is_shown_without_every_credit(self, tmp_path: Path, name: str) -> None:
        site = self._site(tmp_path / "robot")
        manifest = json.loads(site["manifest.json"])
        del manifest["sources"][name]
        site["manifest.json"] = json.dumps(manifest).encode()
        assert self._feeds(tmp_path / "pc", site).refresh(TODAY).trends is None
