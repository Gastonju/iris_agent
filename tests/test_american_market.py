"""Tests des cours américains et des annonces de résultats, devant une fausse SEC."""

from __future__ import annotations

import gzip
import io
import json
import zipfile
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from scripts.market_data import american_prices, american_results
from scripts.market_data.american_prices import ReferencePrice
from scripts.market_data.american_results import ReleaseDay
from scripts.market_data.announcement import read_announcement
from scripts.market_data.publish import (
    published_result_days,
    write_reference_prices,
    write_releases,
)
from scripts.market_data.run_report import SourceReport, Status
from scripts.market_data.web import DownloadError

_CONTACT = "iris@example.com"
_TODAY = date(2026, 12, 25)
_COMPANIES = {1234: ("CMP", "CMP-B"), 77: ("OTH",)}


def _half(*rows: str, header: str = "") -> bytes:
    header = header or "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE"
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as files:
        files.writestr("cnsfails.txt", "\n".join((header, *rows, "Trailer record count 9")))
    return content.getvalue()


class TestPrices:
    """Des cours en retard, mais datés du bon jour."""

    def _run(
        self, monkeypatch: pytest.MonkeyPatch, files: dict[str, bytes], since: date
    ) -> tuple[dict[str, list[tuple[str, str, float]]], bool]:
        def download(url: str, host: str, _size: int, contact: str) -> io.BytesIO:
            assert (host, contact) == ("www.sec.gov", _CONTACT)
            if url.endswith("/fails-deliver-data"):
                links = (f'<a href="/files/other/cnsfails{name}_0.zip">x</a>' for name in files)
                return io.BytesIO("".join(links).encode())
            assert url.startswith("https://www.sec.gov/files/other/cnsfails")
            return io.BytesIO(files[url.rsplit("cnsfails", 1)[1].removesuffix("_0.zip")])

        monkeypatch.setattr(american_prices, "download", download)
        self.report = SourceReport()
        found = american_prices.download_prices(
            _CONTACT, since, _TODAY, ["CMP", "CMP-B", "OTH"], self.report
        )
        self.tickers = found.tickers
        return {
            half: [(p.ticker, p.day.isoformat(), p.price) for p in prices]
            for half, prices in found.by_half.items()
        }, self.report.status is Status.SUCCESS

    def test_price_belongs_to_the_trading_day_before(self, monkeypatch: pytest.MonkeyPatch) -> None:
        files = {
            "202610a": _half("20261009|X|CMP|5|COMPANY|9.5", "20261014|X|CMP|5|COMPANY|9.9"),
            "202610b": _half(
                "20261015|X|CMP|5|COMPANY|10.5",
                "20261016|X|CMPB|5|COMPANY B|20",
                "20261016|X|UNKNOWN|5|OTHER|3",
                "20261019|X|CMP|5|COMPANY|.",
                "20261019|X|OTH|5|COMPANY|0",
            ),
        }
        found, _ = self._run(monkeypatch, files, date(2026, 10, 16))
        assert found == {
            "2026-10b": [("CMP", "2026-10-14", 10.5), ("CMP-B", "2026-10-15", 20.0)],
        }

    def test_two_days_a_year_banks_close_but_not_the_exchange(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        files = {
            "202609b": _half("20260930|X|CMP|5|COMPANY|1"),
            "202610a": _half("20261009|X|CMP|5|COMPANY|2", "20261013|X|CMP|5|COMPANY|3"),
            "202610b": _half("20261030|X|CMP|5|COMPANY|4"),
            "202611a": _half("20261110|X|CMP|5|COMPANY|5", "20261112|X|CMP|5|COMPANY|6"),
            "202611b": _half("20261125|X|CMP|5|COMPANY|7", "20261127|X|CMP|5|COMPANY|8"),
        }
        found, complete = self._run(monkeypatch, files, date(2026, 10, 2))
        days = {close: day for prices in found.values() for _, day, close in prices}
        assert days[3] == "2026-10-12"  # Columbus Day : cours du jour même.
        assert days[6] == "2026-11-11"  # Veterans Day.
        assert days[8] == "2026-11-25"  # Thanksgiving : bourse fermée le 26.
        assert complete

    def test_missing_half_is_an_error_only_once_it_is_late(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        files = {
            "202611a": _half("20261110|X|CMP|5|COMPANY|5"),
            "202611b": _half("20261116|X|CMP|5|COMPANY|6"),
        }
        found, complete = self._run(monkeypatch, files, date(2026, 11, 20))
        assert (list(found), complete) == (["2026-11b"], True)
        files["202610b"] = _half("20261030|X|CMP|5|COMPANY|4")
        del files["202611a"]
        found, complete = self._run(monkeypatch, files, date(2026, 11, 5))
        # Sans la première moitié de novembre, le début de la seconde n'a pas de date sûre.
        assert (found, complete) == ({}, False)

    @pytest.mark.parametrize("content", [b"<html>", _half(header="A|B|C|D|E|F"), _half(header="A")])
    def test_unexpected_file_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, content: bytes
    ) -> None:
        found, complete = self._run(monkeypatch, {"202610b": content}, date(2026, 11, 5))
        assert (found, complete) == ({}, False)

    def test_codes_link_the_ticker_to_the_european_prices(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        files = {
            "202611b": _half(
                "20261116|037833100|CMP|5|COMPANY|6",
                "20261116|G7997R103|OTH|5|FOREIGN COMPANY|6",
                "20261116|594918104|UNKNOWN|5|OTHER|6",
            )
        }
        self._run(monkeypatch, files, date(2026, 11, 20))
        assert self.tickers == {"US0378331005": "CMP", "CA0378331007": "CMP"}

    def test_page_without_any_file_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        with pytest.raises(ValueError, match="illisible"):
            self._run(monkeypatch, {}, date(2026, 11, 5))

    def test_published_file(self, tmp_path: Path) -> None:
        prices = [
            ReferencePrice("CMP", date(2026, 11, 16), 6.5),
            ReferencePrice("CMP", date(2026, 11, 13), 6.0),
        ]
        path = write_reference_prices("2026-11b", prices, tmp_path)
        assert path.name == "sec-ftd-prices-2026-11b.csv.gz"
        assert gzip.decompress(path.read_bytes()).decode().splitlines() == [
            "ticker,day,price,source,kind",
            "CMP,2026-11-13,6.0,sec_reference_prices,sec_reference",
            "CMP,2026-11-16,6.5,sec_reference_prices,sec_reference",
        ]


_PAGE = """<html><head><title>Document</title><style>p {color: red}</style></head><body>
<p>Exhibit 99.1</p><p>Company Reports Third Quarter 2026 Results</p>
<p>Raises Full Year Outlook</p>
<p>PARIS, Nov. 5, 2026 &#8211; Company Inc. today announced results for the quarter.</p>
<table><tr><td>&#8226;</td><td>Revenue of $90 million increased 25% from last year</td></tr>
<tr><td>Total</td><td>90.0</td><td>72.0</td></tr></table>
<p>The conference call and its webcast will start at 5 pm in New York</p>
<p>Fourth Quarter Outlook</p>
<ul><li>Revenue between $95 and $99 million</li><li>Non-GAAP margin near 20%</li></ul>
<p>Forward-Looking Statements</p><p>These words are only here for our lawyers, nothing more.</p>
</body></html>"""


class TestAnnouncement:
    """L'essentiel du communiqué, dans les mots de la société."""

    def test_headline_highlights_and_outlook(self) -> None:
        text = read_announcement(_PAGE.encode())
        assert text is not None
        assert text.headline == "Company Reports Third Quarter 2026 Results"
        assert text.highlights.splitlines() == [
            "PARIS, Nov. 5, 2026 – Company Inc. today announced results for the quarter.",
            "Revenue of $90 million increased 25% from last year",
        ]
        assert text.outlook.splitlines() == [
            "Revenue between $95 and $99 million",
            "Non-GAAP margin near 20%",
        ]

    def test_outlook_without_a_title_is_found_in_the_sentences(self) -> None:
        page = _PAGE.replace("Fourth Quarter Outlook", "The company expects 8% growth this year")
        text = read_announcement(page.encode())
        assert text is not None
        assert text.outlook == "The company expects 8% growth this year"

    def test_company_without_outlook(self) -> None:
        page = _PAGE.replace("Fourth Quarter Outlook", "Thank you")
        text = read_announcement(page.encode())
        assert text is not None
        assert text.outlook == ""

    def test_length_is_bounded(self) -> None:
        long = "<p>" + "Revenue increased again and again this quarter. " * 20 + "</p>"
        text = read_announcement(
            _PAGE.replace("<table>", long + long[3:-4] * 9 + "<table>").encode()
        )
        assert text is not None
        assert len(text.highlights) <= 3_000

    @pytest.mark.parametrize("page", [b"", b"\xff\xfe\x00", b"<p>Letter to our friends</p>"])
    def test_other_page_is_refused(self, page: bytes) -> None:
        assert read_announcement(page) is None


_HEADER = """<SEC-HEADER>
<ACCEPTANCE-DATETIME>20261105160512
<ITEMS>{item}
<ITEMS>9.01
<ASSIGNED-SIC>3674
</SEC-HEADER>
&lt;TYPE&gt;8-K
&lt;SEQUENCE&gt;1
&lt;FILENAME&gt;<a href="form.htm">form.htm</a>
&lt;DESCRIPTION&gt;8-K
&lt;TYPE&gt;{kind}
&lt;SEQUENCE&gt;2
&lt;FILENAME&gt;<a href="{file}">{file}</a>
&lt;DESCRIPTION&gt;RESULTS
"""


class TestResults:
    """Les annonces d'un jour, d'après le registre des dépôts."""

    def _run(
        self,
        monkeypatch: pytest.MonkeyPatch,
        header: Callable[[str], str],
        numbers: tuple[int, ...] = (1,),
        known: frozenset[date] = frozenset(),
        days: tuple[str, ...] = ("20261105",),
    ) -> list[ReleaseDay]:
        self.asked: list[str] = []

        def download(url: str, host: str, _size: int, contact: str) -> io.BytesIO:
            assert (host, contact) == ("www.sec.gov", _CONTACT)
            name = url.rsplit("/", 1)[1]
            self.asked.append(name)
            if name == "index.json":
                files = [f"{kind}.{day}.idx" for day in days for kind in ("master", "form")]
                items = [{"name": name} for name in files]
                return io.BytesIO(json.dumps({"directory": {"item": items}}).encode())
            if name.endswith(".idx"):
                day = name.split(".")[1]
                rows = [
                    f"{cik}|COMPANY|{form}|{day}|edgar/data/{cik}/0000001234-26-{n:06d}.txt"
                    for n in numbers
                    for cik, form in ((1234, "8-K"), (5, "8-K"), (77, "10-Q"))
                ]
                return io.BytesIO("\n".join(("CIK|...", *rows)).encode())
            if name.endswith("-index-headers.html"):
                return io.BytesIO(header(name).encode())
            return io.BytesIO(_PAGE.encode())

        monkeypatch.setattr(american_results, "download", download)
        since = date(2026, 11, 1)
        self.report = SourceReport()
        return list(
            american_results.download_releases(
                _CONTACT, _COMPANIES, since, _TODAY, known, self.report
            )
        )

    def test_release_with_its_source_hour_and_sector(self, monkeypatch: pytest.MonkeyPatch) -> None:
        header = _HEADER.format(item="2.02", kind="EX-99.1", file="release.htm")
        (found,) = self._run(monkeypatch, lambda _: header)
        (release,) = found.releases
        assert (found.day, found.missed) == (date(2026, 11, 5), ())
        assert (release.tickers, release.sector) == (("CMP", "CMP-B"), "3674")
        assert release.accepted == "20261105160512"
        assert release.deposit.page.endswith(
            "/1234/000000123426000001/0000001234-26-000001-index.htm"
        )
        assert release.text.headline == "Company Reports Third Quarter 2026 Results"
        assert "release.htm" in self.asked

    @pytest.mark.parametrize(
        ("item", "kind", "file"),
        [
            ("5.02", "EX-99.1", "release.htm"),
            ("2.02", "EX-10", "release.htm"),
            ("2.02", "EX-99.1", "release.pdf"),
            ("2.02", "EX-99.1", "../../release.htm"),
        ],
        ids=["autre sujet", "autre annexe", "autre format", "piège"],
    )
    def test_other_documents_are_not_downloaded(
        self, monkeypatch: pytest.MonkeyPatch, item: str, kind: str, file: str
    ) -> None:
        header = _HEADER.format(item=item, kind=kind, file=file)
        assert self._run(monkeypatch, lambda _: header) == [ReleaseDay(date(2026, 11, 5), ())]
        assert "release.htm" not in self.asked

    def test_known_or_older_days_are_not_read_again(self, monkeypatch: pytest.MonkeyPatch) -> None:
        found = self._run(
            monkeypatch,
            lambda _: "",
            known=frozenset({date(2026, 11, 5)}),
            days=("20261030", "20261105", "20261106"),
        )
        assert found == [ReleaseDay(date(2026, 11, 6), ())]

    def test_some_broken_pages_are_skipped_but_not_a_whole_day(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        good = _HEADER.format(item="2.02", kind="EX-99.1", file="release.htm")

        def header(name: str) -> str:
            if "000009" in name:
                return good
            raise DownloadError("réponse 403")

        (found,) = self._run(monkeypatch, header, numbers=(1, 2, 3, 4, 5, 9))
        assert len(found.releases) == 1
        assert found.missed == tuple(f"0000001234-26-{n:06d}" for n in range(1, 6))
        assert self.report.problems == ["2026-11-05 : 5 dépôts illisibles"]
        with pytest.raises(DownloadError):
            self._run(monkeypatch, header, numbers=(1, 2, 3, 4, 5, 6, 9))

    def test_short_failure_is_tried_again_after_the_others(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        good = _HEADER.format(item="2.02", kind="EX-99.1", file="release.htm")

        def header(name: str) -> str:
            if "000001" in name and sum("headers" in asked for asked in self.asked) == 1:
                raise DownloadError("réponse 502")
            return good

        (found,) = self._run(monkeypatch, header, numbers=(1, 2, 3))
        assert (len(found.releases), found.missed) == (3, ())
        assert self.report.problems == []

    def test_day_with_a_missing_release_is_read_again_the_next_night(self, tmp_path: Path) -> None:
        day = date(2026, 11, 5)
        path = write_releases(ReleaseDay(day, (), ("a",)), tmp_path)
        assert published_result_days(tmp_path) == set()
        # Une lecture moins complète ne remplace pas la première.
        write_releases(ReleaseDay(day, (), ("a", "b")), tmp_path)
        assert json.loads(gzip.decompress(path.read_bytes()))["2026-11-05"]["missed"] == ["a"]
        write_releases(ReleaseDay(day, ()), tmp_path)
        assert published_result_days(tmp_path) == {day}

    def test_published_file_marks_the_day_as_read(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        header = _HEADER.format(item="2.02", kind="EX-99.1", file="release.htm")
        (found,) = self._run(monkeypatch, lambda _: header)
        assert published_result_days(tmp_path) == set()
        path = write_releases(found, tmp_path)
        write_releases(ReleaseDay(date(2026, 11, 6), ()), tmp_path)
        assert path.name == "results-us-2026-11.json.gz"
        assert published_result_days(tmp_path) == {found.day, date(2026, 11, 6)}
        content = json.loads(gzip.decompress(path.read_bytes()))
        assert content["2026-11-06"] == {"missed": [], "releases": []}
        (row,) = content["2026-11-05"]["releases"]
        assert row["company"] == "1234"
        assert row["outlook"].startswith("Revenue between")
        assert row["source"].startswith("https://www.sec.gov/Archives/edgar/data/1234/")
