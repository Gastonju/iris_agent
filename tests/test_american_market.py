"""Tests des cours américains et des annonces de résultats, devant une fausse SEC."""

from __future__ import annotations

import gzip
import io
import json
import zipfile
from collections.abc import Callable, Collection, Mapping
from datetime import date, timedelta
from pathlib import Path

import pytest

from modules.portfolio.entities.quote import ShareKind
from scripts.market_data import american_companies, american_prices, american_results
from scripts.market_data.american_companies import CompanyProfile
from scripts.market_data.american_prices import ReferencePrice
from scripts.market_data.american_results import EarningsRelease, ReleaseDay
from scripts.market_data.american_share_kinds import share_kind
from scripts.market_data.announcement import Announcement, read_announcement
from scripts.market_data.datasets import (
    AMERICAN_COMPANIES,
    AMERICAN_RELEASES,
    AMERICAN_SHARE_KINDS,
    check_dataset,
)
from scripts.market_data.publish import (
    published_companies_day,
    published_result_days,
    write_american_companies,
    write_reference_prices,
    write_releases,
    write_share_kinds,
)
from scripts.market_data.record_checks import filing_number
from scripts.market_data.run_report import SourceReport, Status
from scripts.market_data.sec import Deposit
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
        self.kinds = found.kinds
        self.without_isin = found.without_isin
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

    def test_coverage_is_measured_over_every_expected_security(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        files = {
            "202611a": _half("20261113|X|CMP|5|COMPANY|9"),
            "202611b": _half(
                "20261116|X|CMP|5|COMPANY|10",
                "20261117|X|CMP|5|COMPANY|11",
                "20261117|X|CMPB|5|COMPANY B|20",
                "20261118|X|UNKNOWN|5|OTHER|3",
            ),
        }
        self._run(monkeypatch, files, date(2026, 11, 20))
        # Trois titres sur trois séances ; le troisième, sans aucun prix, compte aussi.
        assert self.report.coverage == {
            "securities_expected": 3,
            "securities_observed": 2,
            "halves_read": 1,
            "sessions": 3,
            "security_sessions_observed": 3,
            "security_sessions_possible": 9,
            "security_sessions_ambiguous": 0,
            "coverage_of_expected_universe": 0.333,
            "last_day": "2026-11-16",
        }

    def test_latest_line_says_what_a_title_is(self, monkeypatch: pytest.MonkeyPatch) -> None:
        files = {
            "202611a": _half("20261113|123456789|CMP|5|COMPANY SPONSORED ADR|9"),
            "202611b": _half(
                "20261117|G23456789|CMP|5|COMPANY SPONSORED ADR|9",
                "20261116|123456789|CMP|5|COMPANY SPONSORED ADR|9",
                "20261117|123456789|CMPB|5|COMPANY PLC|9",
            ),
        }
        self._run(monkeypatch, files, date(2026, 11, 20))
        day = date(2026, 11, 17)
        assert self.kinds == {"CMP": (ShareKind.SHARE, day), "CMP-B": (ShareKind.UNCLEAR, day)}

    def test_nothing_read_is_a_coverage_of_zero(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._run(monkeypatch, {"202611b": b"<html>"}, date(2026, 11, 20))
        coverage = self.report.coverage
        assert coverage["coverage_of_expected_universe"] == 0
        assert (coverage["securities_expected"], coverage["securities_observed"]) == (3, 0)

    def test_two_prices_for_the_same_day_leave_it_empty(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Le jour d'une division, l'ancien et le nouveau titre portent le même code.
        files = {
            "202611a": _half("20261113|X|CMP|5|COMPANY|9"),
            "202611b": _half(
                "20261116|X|CMP|5|COMPANY|10",
                "20261116|Y|CMP|5|COMPANY NEW|100",
                "20261117|X|CMP|5|COMPANY|101",
                "20261117|Y|CMP|5|COMPANY NEW|101",
            ),
        }
        found, _ = self._run(monkeypatch, files, date(2026, 11, 20))
        assert found == {"2026-11b": [("CMP", "2026-11-16", 101.0)]}
        assert self.report.coverage["security_sessions_ambiguous"] == 1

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

    @pytest.mark.parametrize(
        "content",
        [b"<html>", _half(header="A|B|C|D|E|F"), _half(header="A")],
        ids=["page", "autres colonnes", "une colonne"],
    )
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

    def test_titles_numbered_abroad_are_left_to_another_source(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Un numéro à lettre ne donne pas d'ISIN. Un titre peut en changer : le dernier compte."""
        files = {
            "202611a": _half("20261113|G23456789|CMPB|5|COMPANY PLC|9"),
            "202611b": _half(
                "20261116|037833100|CMP|5|COMPANY INC|6",
                "20261117|594918104|CMPB|5|COMPANY INC|9",
                "20261118|G7997R103|OTH|5|OTHER PLC|6",
                "20261117|123456789|OTH|5|OTHER PLC ADR|6",
                "20261118|G00000001|UNKNOWN|5|STRANGER PLC|6",
            ),
        }
        self._run(monkeypatch, files, date(2026, 11, 20))
        assert self.without_isin == {"OTH"}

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


class TestShareKinds:
    """Une action se multiplie par un nombre d'actions, un certificat non."""

    @pytest.mark.parametrize(
        ("code", "description", "kind"),
        [
            # Vrais libellés de novembre 2026, coupés à trente lettres par la SEC.
            ("037833100", "APPLE INC;COM NPV", ShareKind.SHARE),
            ("780259305", "ROYAL DUTCH SHELL PLC SPONS. A", ShareKind.CERTIFICATE),
            ("80105N105", "SANOFI-ADR", ShareKind.CERTIFICATE),
            ("88031M109", "TENARIS S.A. ADS (EA REPTG 2 O", ShareKind.CERTIFICATE),
            ("000000000", "ONECONNECT FINL TECH AMERICAN ", ShareKind.CERTIFICATE),
            ("000000000", "MEDIROM HEALTHCARE AMER DEP SH", ShareKind.CERTIFICATE),
            ("000000000", "NEW ENGLAND RLTY L.P. DEP RECP", ShareKind.CERTIFICATE),
            ("98887Q104", "ZAI LAB LTD", ShareKind.UNCLEAR),
            ("084670702", "BERKSHIRE HATHWY INC(HLDG CO)B", ShareKind.UNCLEAR),
            # Un numéro à lettre l'emporte sur un nom trompeur.
            ("N07059210", "ASML HOLDING NV NY REG SHS NEW", ShareKind.SHARE),
            ("G00085101", "ADS TEC ENERGY PLC", ShareKind.SHARE),
            # Un mot qui en contient un autre ne compte pas.
            ("000000000", "LEADSTONE GROUP", ShareKind.UNCLEAR),
            ("", "", ShareKind.UNCLEAR),
        ],
    )
    def test_real_descriptions(self, code: str, description: str, kind: ShareKind) -> None:
        assert share_kind(code, description) is kind

    def test_file_never_holds_the_protected_number(self, tmp_path: Path) -> None:
        day = date(2026, 11, 17)
        write_share_kinds({"B": (ShareKind.SHARE, day), "A": (ShareKind.UNCLEAR, day)}, tmp_path)
        later = day + timedelta(1)
        path = write_share_kinds({"A": (ShareKind.CERTIFICATE, later)}, tmp_path)
        rows = gzip.decompress(path.read_bytes()).decode().splitlines()
        assert rows == ["ticker,kind,last_seen", "A,certificate,2026-11-18", "B,share,2026-11-17"]
        assert check_dataset(path, AMERICAN_SHARE_KINDS, _TODAY).records == 2


_COLUMNS = ("adsh", "cik", "name", "sic", "countryba", "countryinc", "form", "filed")


def _reports(*rows: tuple[str, ...], columns: tuple[str, ...] = _COLUMNS) -> bytes:
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as files:
        files.writestr("sub.txt", "\n".join("\t".join(row) for row in (columns, *rows)))
        files.writestr("num.txt", "ignoré")
    return content.getvalue()


def _filing(cik: str, sic: str, home: str, office: str, filed: str) -> tuple[str, ...]:
    # Les noms contiennent parfois un guillemet seul, qui ne ferme rien.
    return ("0001", cik, 'LA "SOCIÉTÉ', sic, office, home, "10-K", filed)


class TestCompanies:
    """Le métier et le pays de chaque société, un trimestre à la fois."""

    def _run(
        self,
        monkeypatch: pytest.MonkeyPatch,
        files: dict[str, bytes],
        last_day: date | None = None,
        today: date = _TODAY,
    ) -> list[tuple[int, str, str]]:
        self.asked: list[str] = []
        folder = "/files/dera/data/financial-statement-data-sets/"

        def download(url: str, host: str, _size: int, contact: str) -> io.BytesIO:
            assert (host, contact) == ("www.sec.gov", _CONTACT)
            if url.endswith("/financial-statement-data-sets"):
                return io.BytesIO("".join(f'<a href="{folder}{q}.zip">' for q in files).encode())
            quarter = url.removeprefix(f"https://www.sec.gov{folder}").removesuffix(".zip")
            self.asked.append(quarter)
            return io.BytesIO(files[quarter])

        monkeypatch.setattr(american_companies, "download", download)
        self.report = SourceReport()
        found = american_companies.download_profiles(_CONTACT, last_day, today, self.report)
        self.found = found
        return [(p.cik, p.sic, p.country) for p in found]

    def test_latest_report_wins_and_office_replaces_a_missing_country(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        files = {
            "2026q3": _reports(
                _filing("1", "7372", "US", "US", "20260801"),
                _filing("1", "3571", "US", "US", "20260701"),
                _filing("2", "6021", "", "GB", "20260801"),
                _filing("3", "", "US", "US", "20260801"),
                _filing("4", "", "", "", "20260801"),
                _filing("5", "73", "France", "", "20260801"),
                _filing("x", "7372", "US", "US", "20260801"),
                _filing("6", "7372", "US", "US", "demain"),
            ),
            "2026q2": _reports(_filing("2", "6022", "GB", "GB", "20260501")),
        }
        assert self._run(monkeypatch, files) == [
            (2, "6021", "GB"),
            (1, "7372", "US"),
            (3, "", "US"),
        ]
        assert self.asked == ["2026q2", "2026q3"]
        assert self.report.status is Status.SUCCESS
        assert self.report.coverage == {"quarters_read": 2, "newest_quarter": "2026q3"}

    def test_only_new_quarters_are_downloaded(self, monkeypatch: pytest.MonkeyPatch) -> None:
        one = _reports(_filing("1", "7372", "US", "US", "20260801"))
        files = {f"{year}q{number}": one for year in (2024, 2025) for number in range(1, 5)}
        self._run(monkeypatch, files, today=date(2026, 3, 1))
        assert self.asked == ["2024q4", "2025q1", "2025q2", "2025q3", "2025q4"]
        self._run(monkeypatch, files, last_day=date(2025, 9, 30), today=date(2026, 3, 1))
        assert self.asked == ["2025q4"]
        assert self._run(monkeypatch, files, last_day=date(2025, 10, 1)) == []
        assert self.asked == []

    def test_unreadable_quarter_is_read_again_later(self, monkeypatch: pytest.MonkeyPatch) -> None:
        good = _reports(_filing("1", "7372", "US", "US", "20260201"))
        for bad in (b"<html>", _reports(columns=("cik", "sic")), _half("x")):
            files = {"2026q1": good, "2026q2": bad, "2026q3": good}
            assert self._run(monkeypatch, files) == [(1, "7372", "US")]
            # Le troisième trimestre attend : sinon, le deuxième serait oublié.
            assert self.asked == ["2026q1", "2026q2"]
            assert self.report.problems == ["trimestre 2026q2 illisible"]

    def test_late_quarter_and_empty_page_are_noted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        files = {"2026q2": _reports(_filing("1", "7372", "US", "US", "20260501"))}
        self._run(monkeypatch, files, today=date(2026, 11, 20))
        assert self.report.problems == []
        self._run(monkeypatch, files, today=date(2026, 12, 25))
        assert self.report.problems == ["aucun trimestre après 2026q2"]
        with pytest.raises(ValueError, match="illisible"):
            self._run(monkeypatch, {})

    def test_file_is_completed_and_never_goes_back(self, tmp_path: Path) -> None:
        assert published_companies_day(tmp_path) is None
        first = [
            CompanyProfile(20, "7372", "US", date(2026, 8, 1)),
            CompanyProfile(3, "", "FR", date(2026, 7, 1)),
        ]
        write_american_companies(first, tmp_path)
        older = [
            CompanyProfile(20, "6021", "GB", date(2026, 2, 1)),
            CompanyProfile(3, "2834", "FR", date(2026, 7, 1)),
        ]
        path = write_american_companies(older, tmp_path)
        assert gzip.decompress(path.read_bytes()).decode().splitlines() == [
            "company,sic,country,filed",
            "3,2834,FR,2026-07-01",
            "20,7372,US,2026-08-01",
        ]
        assert published_companies_day(tmp_path) == date(2026, 8, 1)
        assert check_dataset(path, AMERICAN_COMPANIES, _TODAY).records == 2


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
        known: Mapping[date, Collection[str]] | None = None,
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
                _CONTACT, _COMPANIES, since, _TODAY, known or {}, self.report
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
            known={date(2026, 11, 5): ()},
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

    def test_only_the_unread_filings_of_a_known_day_are_read_again(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        good = _HEADER.format(item="2.02", kind="EX-99.1", file="release.htm")
        second, gone = "0000001234-26-000002", "0000001234-26-000099"
        (found,) = self._run(
            monkeypatch,
            lambda _: good,
            numbers=(1, 2, 3),
            known={date(2026, 11, 5): (second, gone)},
        )
        assert [release.deposit.number for release in found.releases] == [second]
        assert [name for name in self.asked if "headers" in name] == [
            f"{second}-index-headers.html"
        ]
        # Un dépôt que le registre ne cite plus reste à retrouver : il n'est pas oublié.
        assert found.missed == (gone,)
        assert self.report.problems == ["2026-11-05 : 1 dépôts illisibles"]

    def test_published_file_marks_the_day_as_read(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        header = _HEADER.format(item="2.02", kind="EX-99.1", file="release.htm")
        (found,) = self._run(monkeypatch, lambda _: header)
        assert published_result_days(tmp_path) == {}
        path = write_releases(found, tmp_path)
        write_releases(ReleaseDay(date(2026, 11, 6), ()), tmp_path)
        assert path.name == "results-us-2026-11.json.gz"
        assert published_result_days(tmp_path) == {found.day: (), date(2026, 11, 6): ()}
        content = json.loads(gzip.decompress(path.read_bytes()))
        assert content["2026-11-06"] == {"missed": [], "releases": []}
        (row,) = content["2026-11-05"]["releases"]
        assert row["company"] == "1234"
        assert row["outlook"].startswith("Revenue between")
        assert row["source"].startswith("https://www.sec.gov/Archives/edgar/data/1234/")


class TestRecovery:
    """Nuit après nuit, chaque dépôt se suit séparément."""

    _DAY = date(2026, 11, 5)

    @staticmethod
    def _number(filing: int) -> str:
        return f"0000001234-26-{filing:06d}"

    def _release(self, filing: int, headline: str = "Results") -> EarningsRelease:
        deposit = Deposit(1234, "COMPANY", self._number(filing), self._DAY)
        text = Announcement(headline, "Revenue increased 25%", "")
        return EarningsRelease(deposit, ("CMP",), "20261105160512", "3674", text)

    def _night(
        self, directory: Path, read: Collection[int] = (), missed: Collection[int] = ()
    ) -> tuple[list[int], list[int]]:
        """Écrit une nuit, puis rend les dépôts publiés et ceux qui restent à lire."""
        found = ReleaseDay(
            self._DAY, tuple(map(self._release, read)), tuple(map(self._number, missed))
        )
        path = write_releases(found, directory)
        assert check_dataset(path, AMERICAN_RELEASES, _TODAY).records == 1
        day = json.loads(gzip.decompress(path.read_bytes()))[self._DAY.isoformat()]
        assert published_result_days(directory) == {self._DAY: tuple(day["missed"])}
        numbers = [filing_number(row["source"]) for row in day["releases"]]
        assert numbers == sorted(set(numbers))
        return [int(number[-6:]) for number in numbers], [int(n[-6:]) for n in day["missed"]]

    def test_successive_nights_recover_different_filings(self, tmp_path: Path) -> None:
        assert self._night(tmp_path, read=(3,), missed=(1, 2, 4)) == ([3], [1, 2, 4])
        assert self._night(tmp_path, read=(2,), missed=(1, 4)) == ([2, 3], [1, 4])
        # Cette nuit-ci, un autre dépôt réussit ; ceux d'avant restent.
        assert self._night(tmp_path, read=(4,), missed=(1,)) == ([2, 3, 4], [1])
        assert self._night(tmp_path, missed=(1,)) == ([2, 3, 4], [1])
        assert self._night(tmp_path, read=(1,)) == ([1, 2, 3, 4], [])

    def test_filing_already_read_is_never_lost_nor_asked_again(self, tmp_path: Path) -> None:
        self._night(tmp_path, read=(1, 2), missed=(3,))
        # Une nuit bien pire que la première ne lui enlève rien.
        assert self._night(tmp_path, missed=(1, 2, 3)) == ([1, 2], [3])
        assert self._night(tmp_path, read=(3,), missed=(1, 2)) == ([1, 2, 3], [])

    def test_filing_without_any_release_is_settled(self, tmp_path: Path) -> None:
        self._night(tmp_path, read=(1,), missed=(2, 3))
        # Le deuxième a été lu : il n'annonçait aucun résultat. Seul le troisième manque encore.
        assert self._night(tmp_path, missed=(3,)) == ([1], [3])

    def test_refused_release_stays_to_be_read(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sound = self._release
        with monkeypatch.context() as patch:
            patch.setattr(self, "_release", lambda n: sound(n, "" if n == 2 else "Results"))
            assert self._night(tmp_path, read=(1, 2)) == ([1], [2])
        assert self._night(tmp_path, read=(2,)) == ([1, 2], [])

    def test_other_days_of_the_month_are_left_alone(self, tmp_path: Path) -> None:
        self._night(tmp_path, read=(1,), missed=(2,))
        other = date(2026, 11, 6)
        path = write_releases(ReleaseDay(other, (), (self._number(7),)), tmp_path)
        days = json.loads(gzip.decompress(path.read_bytes()))
        assert len(days[self._DAY.isoformat()]["releases"]) == 1
        assert published_result_days(tmp_path) == {
            self._DAY: (self._number(2),),
            other: (self._number(7),),
        }
