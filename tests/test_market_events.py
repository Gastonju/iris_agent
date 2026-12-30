"""Déclarations des sociétés à la SEC : ce qui est lu, écarté, puis gardé d'une nuit à l'autre."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import IO, Any

import pytest

from modules.portfolio.adapters.published_filings import FILING_HISTORY
from modules.portfolio.entities.official_filing import OfficialFiling
from scripts.market_data import american_events, web
from scripts.market_data.american_events import list_filings, update_events
from scripts.market_data.datasets import (
    AMERICAN_EVENTS,
    FAMILIES,
    InvalidDataset,
    check_dataset,
)
from scripts.market_data.publish import read_json, write_json
from scripts.market_data.run_report import SourceReport, Status
from scripts.market_data.web import DownloadError
from tests._statements import TODAY

_NUMBER = "0000000012-26-000034"
_PAGE = f"https://www.sec.gov/Archives/edgar/data/12/000000001226000034/{_NUMBER}-index.htm"
_DAY = date(2026, 11, 20)
_Row = tuple[str, str, str]
_ROW = ("8-K", "2026-11-20", "2.05,9.01")


def _answer(*rows: _Row, company: int = 12) -> dict[str, Any]:
    """Réponse de la SEC : un tableau rangé par colonnes, dont Iris ne lit que quatre."""
    forms, days, items = zip(*rows, strict=True) if rows else ((), (), ())
    recent = {
        "form": [*forms],
        "filingDate": [*days],
        "items": [*items],
        "accessionNumber": [_NUMBER] * len(rows),
        "primaryDocument": ["d8k.htm"] * len(rows),
    }
    return {"cik": f"{company:010d}", "name": "Company", "filings": {"recent": recent}}


class _Sec:
    """La SEC, avec ses sociétés en panne et les adresses qu'on lui a demandées."""

    def __init__(self) -> None:
        self.down: set[int] = set()
        self.rows: tuple[_Row, ...] = (_ROW,)
        self.damaged: bytes = b""
        self.asked: list[tuple[str, str, str]] = []

    def download(self, url: str, host: str, _: int, contact: str = "") -> IO[bytes]:
        self.asked.append((url, host, contact))
        company = int(url.removesuffix(".json")[-10:])
        if company in self.down:
            raise DownloadError("panne")
        answer = json.dumps(_answer(*self.rows, company=company)).encode()
        return io.BytesIO(self.damaged or answer)


@pytest.fixture
def sec(monkeypatch: pytest.MonkeyPatch) -> _Sec:
    site = _Sec()
    monkeypatch.setattr(american_events, "download", site.download)
    return site


def _update(
    directory: Path, *companies: str, today: date = TODAY
) -> tuple[dict[str, tuple[OfficialFiling, ...]], SourceReport]:
    report = SourceReport()
    found = update_events("contact@example.com", directory, today, companies, report)
    return found, report


class TestList:
    """La liste des dépôts d'une société, telle que la SEC la donne."""

    def test_only_events_and_late_accounts_of_the_year_are_kept(self) -> None:
        first = TODAY - FILING_HISTORY
        content = _answer(
            _ROW,
            ("8-K/A", "2026-10-02", "4.02"),
            ("NT 10-Q", "2026-08-11", ""),
            ("NT 10-K/A", first.isoformat(), ""),
            ("8-K", (first - timedelta(1)).isoformat(), "1.03"),
            ("10-Q", "2026-11-05", ""),
            ("4", "2026-11-05", ""),
            # Pas de rubrique pour ce formulaire des groupes étrangers.
            ("6-K", "2026-11-05", ""),
        )
        assert list_filings(content, 12, TODAY) == (
            OfficialFiling(_DAY, "8-K", ("2.05", "9.01"), _PAGE),
            OfficialFiling(date(2026, 10, 2), "8-K/A", ("4.02",), _PAGE),
            OfficialFiling(date(2026, 8, 11), "NT 10-Q", (), _PAGE),
            OfficialFiling(first, "NT 10-K/A", (), _PAGE),
        )

    def test_a_company_that_declared_nothing(self) -> None:
        assert list_filings(_answer(), 12, TODAY) == ()

    @pytest.mark.parametrize(
        "content",
        [
            None,
            [],
            {},
            _answer(_ROW, company=13),
            _answer(("8-K", "2026-12-27", "2.05")),
            _answer(("8-K", "hier", "2.05")),
            _answer(("8-K", "2026-11-20", "<b>2.05</b>")),
            _answer(("NT 10-<script>", "2026-11-20", "")),
        ],
    )
    def test_a_list_that_cannot_be_trusted_is_refused(self, content: Any) -> None:
        with pytest.raises(ValueError):
            list_filings(content, 12, TODAY)

    @pytest.mark.parametrize("column", ["form", "filingDate", "items", "accessionNumber"])
    @pytest.mark.parametrize("value", [None, [], [None], ["8-K", "8-K"], [3]])
    def test_every_column_is_checked(self, column: str, value: object) -> None:
        content = _answer(_ROW)
        content["filings"]["recent"][column] = value
        with pytest.raises(ValueError):
            list_filings(content, 12, TODAY)


class TestNight:
    """Une panne de la SEC ne fait perdre ni la nuit, ni ce qui était déjà lu."""

    def test_one_request_for_each_company(self, sec: _Sec, tmp_path: Path) -> None:
        found, report = _update(tmp_path, "320193", "12")
        assert sec.asked == [
            (f"https://data.sec.gov/submissions/CIK{number}.json", "data.sec.gov", contact)
            for number, contact in (
                ("0000000012", "contact@example.com"),
                ("0000320193", "contact@example.com"),
            )
        ]
        assert found["12"] == (OfficialFiling(_DAY, "8-K", ("2.05", "9.01"), _PAGE),)
        assert set(found) == {"12", "320193"}
        path = tmp_path / AMERICAN_EVENTS.file_name()
        assert check_dataset(path, AMERICAN_EVENTS, TODAY).records == 2
        assert "contact@example.com" not in json.dumps(read_json(path))
        assert report.status is Status.SUCCESS
        assert report.coverage == {"companies_expected": 2, "companies_read": 2}

    def test_nothing_to_read(self, sec: _Sec, tmp_path: Path) -> None:
        found, report = _update(tmp_path)
        assert (found, sec.asked, [*tmp_path.iterdir()]) == ({}, [], [])
        assert report.status is Status.SUCCESS

    def test_one_list_missing_keeps_the_reading_of_a_recent_night(
        self, sec: _Sec, tmp_path: Path
    ) -> None:
        before, _ = _update(tmp_path, "12")
        sec.down, sec.rows = {12, 13}, ()
        found, report = _update(tmp_path, "12", "13", "14", today=TODAY + timedelta(7))
        assert found == {**before, "14": ()}
        assert report.status is Status.PARTIAL
        assert report.problems == ["2 listes illisibles, dont société 12 : panne"]
        assert report.coverage["companies_read"] == 1
        # Une semaine plus tard, un évènement récent pourrait manquer sans que rien ne le dise.
        found, _ = _update(tmp_path, "12", "14", today=TODAY + timedelta(8))
        assert found == {"14": ()}
        path = tmp_path / AMERICAN_EVENTS.file_name()
        assert check_dataset(path, AMERICAN_EVENTS, TODAY + timedelta(8)).records == 1

    def test_a_company_out_of_the_search_stays_in_the_file_for_a_week(
        self, sec: _Sec, tmp_path: Path
    ) -> None:
        _update(tmp_path, "12")
        found, _ = _update(tmp_path, "13", today=TODAY + timedelta(1))
        assert set(found) == {"12", "13"}
        assert len(sec.asked) == 2

    def test_the_sec_down_is_not_asked_a_hundred_times(self, sec: _Sec, tmp_path: Path) -> None:
        companies = [str(number) for number in range(1, 101)]
        sec.down = {*range(1, 101)}
        found, report = _update(tmp_path, *companies)
        assert (found, len(sec.asked)) == ({}, 6)
        assert report.status is Status.FAILED
        assert [*tmp_path.iterdir()] == []

    @pytest.mark.parametrize(
        "damaged",
        [
            b"[" * 200_000,
            b'{"cik": 1e999}',
            b"<html>Too many requests</html>",
            json.dumps(_answer(("8-K", "<img src=x>" * 99, ""))).encode(),
        ],
        ids=["sans fond", "sans fin", "page", "date"],
    )
    def test_an_absurd_answer_costs_only_its_company_and_is_never_quoted(
        self, sec: _Sec, tmp_path: Path, damaged: bytes
    ) -> None:
        sec.damaged = damaged
        found, report = _update(tmp_path, "12")
        assert (found, report.status) == ({}, Status.FAILED)
        (problem,) = report.problems
        assert problem.startswith("société 12 : ")
        assert len(problem) < 200 and "<" not in problem

    def test_a_damaged_file_of_the_night_before_is_read_again(
        self, sec: _Sec, tmp_path: Path
    ) -> None:
        path = tmp_path / AMERICAN_EVENTS.file_name()
        filing = {"day": "0001-01-01", "form": "8-K", "items": [], "source": _PAGE}
        for damaged in ({"read_on": "2026-12-25"}, {"read_on": "0001-01-01", "filings": [filing]}):
            write_json(path, {"12": damaged})
            found, report = _update(tmp_path, "13")
            assert set(found) == {"13"}
            assert report.status is Status.SUCCESS

    def test_its_family_is_completed_and_may_shrink(self) -> None:
        """Sinon une panne perdrait la dernière lecture, et une bourse en hausse la publication."""
        assert AMERICAN_EVENTS in FAMILIES
        assert AMERICAN_EVENTS.completed and AMERICAN_EVENTS.may_shrink

    def test_the_sec_is_never_asked_too_fast(self) -> None:
        """Dix demandes par seconde au plus, pour tous ses sites réunis."""
        assert web._SPACING_S[american_events.HOST] >= 0.2


class TestFile:
    """Le fichier est relu en entier avant d'être publié."""

    @pytest.mark.parametrize(
        "change",
        [
            lambda content: content.update({"012": content.pop("12")}),
            lambda content: content["12"].update(read_on="2026-12-27"),
            lambda content: content["12"].update(filings=None),
            lambda content: content["12"]["filings"][0].update(day="2026-12-27"),
            lambda content: content["12"]["filings"][0].update(day="2025-12-25"),
            lambda content: content["12"]["filings"][0].update(form="10-K"),
            lambda content: content["12"]["filings"][0].update(items=["5"]),
            lambda content: content["12"]["filings"][0].update(source="https://example.com"),
            lambda content: content["12"]["filings"][0].pop("items"),
        ],
    )
    def test_wrong_content_is_never_published(
        self, sec: _Sec, tmp_path: Path, change: Callable[[dict[str, Any]], object]
    ) -> None:
        del sec
        _update(tmp_path, "12")
        path = tmp_path / AMERICAN_EVENTS.file_name()
        content = read_json(path)
        change(content)
        write_json(path, content)
        with pytest.raises(InvalidDataset):
            check_dataset(path, AMERICAN_EVENTS, TODAY)
