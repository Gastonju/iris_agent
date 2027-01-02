"""Tests des rapports américains absents de la page de leur société, lus à part."""

from __future__ import annotations

import gzip
import io
import json
import zipfile
from collections.abc import Iterable, Mapping
from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.entities.company_accounts import Figure
from scripts.market_data import __main__ as job
from scripts.market_data import american_accounts, american_missing_reports, datasets, sec
from scripts.market_data.american_accounts import AmericanAccounts, download_accounts
from scripts.market_data.american_missing_reports import MissingFigure, MissingReports
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.datasets import InvalidDataset, check_dataset, family_of
from scripts.market_data.publish import published_missing_reports, write_missing_reports
from scripts.market_data.record_checks import READING
from scripts.market_data.run_report import SourceReport, Status
from scripts.market_data.web import DownloadError, MissingFileError

_TODAY = date(2026, 12, 25)
_CONTACT = "iris@example.com"
_M = 1_000_000
# Un groupe et sa filiale, cotés tous les deux, qui déposent un seul et même rapport.
_GROUP, _SUBSIDIARY = 1234, 5678
_BOTH = {_GROUP: ("GRP",), _SUBSIDIARY: ("SUB",)}
_NUMBER, _FILED = "0000001234-26-000007", "2026-11-05"
_PAGE = f"https://www.sec.gov/Archives/edgar/data/1234/000000123426000007/{_NUMBER}-index.htm"

_SPRING, _SUMMER = ("2026-04-01", "2026-06-30"), ("2026-07-01", "2026-09-30")
_LAST_SUMMER = ("2025-07-01", "2025-09-30")
# Exercice clos fin septembre : le dernier trimestre ne se lit que dans le rapport annuel.
_YEAR, _LAST_YEAR = ("2025-10-01", "2026-09-30"), ("2024-10-01", "2025-09-30")
_PERIODS = {
    "spring": _SPRING,
    "year": _YEAR,
    "last-year": _LAST_YEAR,
    "summer": _SUMMER,
    "last-summer": _LAST_SUMMER,
    "close": (None, "2026-09-30"),
    "cover": (None, "2026-10-30"),
}
_HEADER = """<?xml version="1.0"?>
<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
  xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:dei="http://xbrl.sec.gov/dei/2026"
  xmlns:us-gaap="http://fasb.org/us-gaap/2026" xmlns:own="http://example.com/20260930">
  <unit id="usd"><measure>iso4217:USD</measure></unit>
  <unit id="shares"><measure>shares</measure></unit>
  <unit id="each"><divide><unitNumerator><measure>iso4217:USD</measure></unitNumerator>
    <unitDenominator><measure>shares</measure></unitDenominator></divide></unit>"""
_LEGAL_ENTITY = (
    '<segment><xbrldi:explicitMember dimension="dei:LegalEntityAxis">own:SubsidiaryMember'
    "</xbrldi:explicitMember></segment>"
)


def _fact(
    tag: str, amount: float, period: str = "summer", *, part: bool = False, rounded: int = -6
) -> str:
    """Un chiffre du groupe ; avec `part`, celui de sa filiale."""
    name = tag if ":" in tag else f"us-gaap:{tag}"
    unit = "each" if "PerShare" in tag else "shares" if "Shares" in tag else "usd"
    context = f"{period}-part" if part else period
    return f'<{name} contextRef="{context}" unitRef="{unit}" decimals="{rounded}">{amount}</{name}>'


def _report(*facts: str, issuer: str = "0000001234", part_issuer: str = "") -> bytes:
    """Fichier de chiffres que la SEC tire d'un rapport déposé par un groupe et sa filiale."""
    contexts = []
    for name, (start, end) in _PERIODS.items():
        days = f"<startDate>{start}</startDate><endDate>{end}</endDate>"
        period = days if start else f"<instant>{end}</instant>"
        for suffix, who, segment in (
            ("", issuer, ""),
            ("-part", part_issuer or issuer, _LEGAL_ENTITY),
        ):
            written = f'<identifier scheme="http://www.sec.gov/CIK">{who}</identifier>'
            contexts.append(
                f'<context id="{name}{suffix}"><entity>{written if who else ""}{segment}</entity>'
                f"<period>{period}</period></context>"
            )
    return "".join([_HEADER, *contexts, *facts, "</xbrl>"]).encode()


def _row(
    amount: float,
    period: tuple[str | None, str],
    number: str = "0000001234-26-000004",
    filed: str = "2026-08-05",
    form: str = "10-Q",
) -> dict[str, Any]:
    start, end = period
    row = {"end": end, "val": amount, "accn": number, "form": form, "filed": filed}
    return row if start is None else {"start": start, **row}


def _facts(**tags: list[dict[str, Any]]) -> dict[str, Any]:
    """Page d'une société dans le grand fichier de la SEC."""
    units = {tag: {"shares" if "Shares" in tag else "USD": rows} for tag, rows in tags.items()}
    return {"us-gaap": {tag: {"units": found} for tag, found in units.items()}}


class _Edgar:
    """Fausse SEC : une page par société, un registre, et des dépôts. Note ce qu'on lui demande.

    Un dépôt est un fichier de chiffres, une panne, ou `None` s'il n'a aucun chiffre étiqueté.
    `listing` remplace la liste de ses fichiers.
    """

    def __init__(self) -> None:
        self.pages = {
            company: _facts(NetIncomeLoss=[_row(amount * _M, _SPRING)])
            for company, amount in ((_GROUP, 4), (_SUBSIDIARY, 1))
        }
        self.register = [self.line(_GROUP), self.line(_SUBSIDIARY)]
        self.deposits: dict[str, bytes | Exception | None] = {
            _NUMBER: _report(
                _fact("NetIncomeLoss", 5 * _M), _fact("NetIncomeLoss", 3 * _M, "last-summer")
            )
        }
        self.listing = b""
        self.asked: list[str] = []
        self.report = SourceReport()

    def add(self, company: int, number: str, content: bytes | Exception) -> None:
        """Ajoute une société, avec son propre rapport manquant."""
        self.pages[company] = _facts(NetIncomeLoss=[_row(4 * _M, _SPRING)])
        self.register.append(self.line(company, number))
        self.deposits[number] = content

    def share_a_year(self) -> None:
        """Le dépôt commun devient un rapport annuel : 20 millions pour le groupe."""
        self.register = [self.line(company, form="10-K") for company in _BOTH]
        self.deposits[_NUMBER] = _report(
            _fact("NetIncomeLoss", 20 * _M, "year"), _fact("NetIncomeLoss", 12 * _M, "last-year")
        )

    @staticmethod
    def line(company: int, number: str = _NUMBER, filed: str = _FILED, form: str = "10-Q") -> str:
        return f"{company}|COMPANY INC|{form}|{filed}|edgar/data/{company}/{number}.txt"

    def read(
        self,
        companies: Mapping[int, tuple[str, ...]] | None = None,
        known: Iterable[MissingFigure] = (),
        today: date = _TODAY,
    ) -> AmericanAccounts:
        """Lance la lecture d'une nuit."""
        self.asked, self.report = [], SourceReport()
        return download_accounts(
            _CONTACT, companies or {_GROUP: ("GRP",)}, today, set(), self.report, known
        )

    def download(self, url: str, host: str, _size: int, contact: str) -> io.BytesIO:
        assert (host, contact) == ("www.sec.gov", _CONTACT)
        *_, folder, name = url.split("/")
        if name == "master.gz":
            year, quarter = url.split("/")[-3:-1]
            lines = [line for line in self.register if self._quarter(line) == (year, quarter)]
            return io.BytesIO(gzip.compress("\n".join(lines).encode()))
        if name == "companyfacts.zip":
            return self._archive()
        self.asked.append(name)
        content = self.deposits[f"{folder[:10]}-{folder[10:12]}-{folder[12:]}"]
        if isinstance(content, Exception):
            raise content
        if name == "index.json":
            if self.listing:
                return io.BytesIO(self.listing)
            names = ["r.htm", *(["r_htm.xml"] if content is not None else [])]
            listing = {"directory": {"item": [{"name": name} for name in names]}}
            return io.BytesIO(json.dumps(listing).encode())
        assert name == "r_htm.xml" and content is not None
        return io.BytesIO(content)

    @staticmethod
    def _quarter(line: str) -> tuple[str, str]:
        year, month, _ = line.split("|")[3].split("-")
        return year, f"QTR{(int(month) + 2) // 3}"

    def _archive(self) -> io.BytesIO:
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as files:
            for company, facts in self.pages.items():
                content = {"cik": company, "entityName": "Company Inc.", "facts": facts}
                files.writestr(f"CIK{company:010d}.json", json.dumps(content))
        return archive


@pytest.fixture
def edgar(monkeypatch: pytest.MonkeyPatch) -> _Edgar:
    site = _Edgar()
    for module in (american_accounts, sec):
        monkeypatch.setattr(module, "download", site.download)
    return site


def _profits(reports: Iterable[CompanyReport]) -> dict[str, list[float]]:
    """Bénéfice de chaque trimestre, du plus récent au plus ancien, en millions."""
    return {
        report.company: [
            period.figures[Figure.NET_INCOME_GROUP] / _M for period in report.accounts.periods
        ]
        for report in reports
    }


class TestReading:
    """Le rapport manquant complète la page de sa société, et elle seule."""

    def test_a_missing_report_gives_its_quarter(self, edgar: _Edgar) -> None:
        (report,) = edgar.read().quarters
        assert _profits([report]) == {"1234": [5, 4, 3]}
        assert report.accounts.periods[0].end == date(2026, 9, 30)
        assert (report.published, report.source) == (date(2026, 11, 5), _PAGE)
        assert edgar.asked == ["index.json", "r_htm.xml"]

    def test_the_figures_of_a_subsidiary_are_never_taken(self, edgar: _Edgar) -> None:
        edgar.deposits[_NUMBER] = _report(
            _fact("NetIncomeLoss", 2 * _M, part=True),
            _fact("NetIncomeLoss", 5 * _M),
            _fact("NetIncomeLoss", 2 * _M, part=True),
            _fact("OperatingIncomeLoss", 6 * _M, part=True),
            _fact("Assets", 70 * _M, "close", part=True),
        )
        (report,) = edgar.read().quarters
        assert report.accounts.periods[0].figures == {Figure.NET_INCOME_GROUP: 5 * _M}

    @pytest.mark.parametrize("companies", [_BOTH, dict(reversed(_BOTH.items()))])
    def test_a_listed_subsidiary_never_gets_the_accounts_of_its_group(
        self, edgar: _Edgar, companies: Mapping[int, tuple[str, ...]]
    ) -> None:
        found = edgar.read(companies)
        assert _profits(found.quarters) == {"1234": [5, 4, 3], "5678": [1]}
        assert found.of_others == {_PAGE.replace("/1234/", "/5678/")}
        # Un seul dépôt pour les deux : il n'est demandé qu'une fois.
        assert edgar.asked == ["index.json", "r_htm.xml"]

    def test_the_accounts_of_a_group_leave_the_page_of_its_subsidiary(self, edgar: _Edgar) -> None:
        # La SEC a rangé le dépôt commun chez la filiale : la page du groupe s'arrête au printemps.
        edgar.pages[_SUBSIDIARY] = _facts(
            NetIncomeLoss=[
                _row(1 * _M, _SPRING, "0000005678-26-000002"),
                _row(5 * _M, _SUMMER, _NUMBER, _FILED),
            ]
        )
        first = edgar.read(_BOTH)
        assert _profits(first.quarters) == {"1234": [5, 4, 3], "5678": [1]}
        # La filiale lue en premier : l'auteur du dépôt n'est connu qu'à partir de la nuit suivante.
        reversed_order = dict(reversed(_BOTH.items()))
        again = edgar.read(reversed_order, known=first.missing_reports)
        assert _profits(again.quarters) == {"1234": [5, 4, 3], "5678": [1]}

    @pytest.mark.parametrize("form", ["10-K", "10-KT"])
    def test_a_missing_annual_report_gives_its_year_and_the_last_quarter(
        self, edgar: _Edgar, form: str
    ) -> None:
        nine_months, older_year = ("2025-10-01", "2026-06-30"), ("2023-10-01", "2024-09-30")
        edgar.pages[_GROUP] = _facts(
            NetIncomeLoss=[
                _row(12 * _M, _LAST_YEAR, "0000001234-25-000009", "2025-11-18", "10-K"),
                _row(9 * _M, older_year, "0000001234-25-000009", "2025-11-18", "10-K"),
                _row(4 * _M, _SPRING),
                _row(15 * _M, nine_months),
            ]
        )
        edgar.register = [edgar.line(_GROUP, form=form)]
        edgar.deposits[_NUMBER] = _report(
            _fact("NetIncomeLoss", 20 * _M, "year"),
            _fact("NetIncomeLoss", 12 * _M, "last-year"),
            _fact("EarningsPerShareDiluted", 1.25, "year", rounded=2),
        )
        accounts = edgar.read()
        assert _profits(accounts.quarters) == {"1234": [5, 4]}
        (year,) = accounts.years
        assert (year.published, year.source) == (date(2026, 11, 5), _PAGE)
        # Le rapport d'avant le prolonge, comme pour un rapport du grand fichier.
        assert _profits([year]) == {"1234": [20, 12, 9]}
        assert year.accounts.periods[0].figures[Figure.EPS_DILUTED] == 1.25
        assert edgar.asked == ["index.json", "r_htm.xml"]

    def test_an_old_report_of_the_group_does_not_come_back_to_its_subsidiary(
        self, edgar: _Edgar
    ) -> None:
        edgar.share_a_year()
        known = edgar.read(_BOTH).missing_reports
        # Plus d'un an après, le registre ne cite plus ce rapport, mais il est toujours chez la
        # filiale, avec celui de l'année suivante.
        number, filed = "0000001234-27-000007", "2027-11-04"
        following = ("2026-10-01", "2027-09-30")
        edgar.register = [edgar.line(company, number, filed, "10-K") for company in _BOTH]
        edgar.deposits[number] = _report(_fact("NetIncomeLoss", 20 * _M, "year"))
        edgar.pages[_SUBSIDIARY] = _facts(
            NetIncomeLoss=[
                _row(20 * _M, _YEAR, _NUMBER, _FILED, "10-K"),
                _row(30 * _M, following, number, filed, "10-K"),
            ]
        )
        found = edgar.read(_BOTH, known=known, today=date(2027, 12, 20))
        assert [year.company for year in found.years] == ["1234"]

    def test_a_new_parent_company_keeps_the_report_of_the_one_it_replaces(
        self, edgar: _Edgar
    ) -> None:
        # Le dépôt porte encore le numéro de l'ancienne société, qui n'est plus cotée.
        parent = {_SUBSIDIARY: ("NEW",)}
        known = edgar.read(parent).missing_reports
        assert {figure.company for figure in known} == {"1234"}
        rows = [_row(4 * _M, _SPRING), _row(5 * _M, _SUMMER, _NUMBER, _FILED)]
        edgar.pages[_SUBSIDIARY] = _facts(NetIncomeLoss=rows)
        assert _profits(edgar.read(parent, known=known).quarters) == {"5678": [5, 4]}

    def test_a_report_read_in_vain_takes_nothing_away(self, edgar: _Edgar) -> None:
        edgar.deposits[_NUMBER] = None
        known = edgar.read(_BOTH).missing_reports
        rows = [_row(1 * _M, _SPRING), _row(5 * _M, _SUMMER, _NUMBER, _FILED)]
        edgar.pages[_SUBSIDIARY] = _facts(NetIncomeLoss=rows)
        found = edgar.read(_BOTH, known=known)
        assert _profits(found.quarters) == {"1234": [4], "5678": [5, 1]}

    @pytest.mark.parametrize(
        "changes",
        [
            {"number": "0000001234-26-000004"},
            {"form": "10-Q/A"},
            {"form": "NT 10-Q"},
            {"filed": "2026-12-24"},
            {"filed": "2025-10-01"},
            {"number": "../../x"},
        ],
        ids=["déjà dans la page", "correction", "retard", "trop neuf", "trop vieux", "piège"],
    )
    def test_other_reports_are_not_downloaded(self, edgar: _Edgar, changes: dict[str, str]) -> None:
        edgar.register = [edgar.line(_GROUP, **changes)]
        accounts = edgar.read()
        assert _profits(accounts.quarters) == {"1234": [4]}
        assert (edgar.asked, accounts.missing_reports) == ([], [])

    def test_an_older_missing_report_leaves_no_hole(self, edgar: _Edgar) -> None:
        winter = _row(7 * _M, ("2026-01-01", "2026-03-31"), "0000001234-26-000002", "2026-05-05")
        edgar.pages[_GROUP] = _facts(NetIncomeLoss=[winter])
        older = "0000001234-26-000004"
        edgar.register.append(edgar.line(_GROUP, older, "2026-08-05"))
        edgar.deposits[older] = _report(_fact("NetIncomeLoss", 4 * _M, "spring"))
        assert _profits(edgar.read().quarters) == {"1234": [5, 4, 7, 3]}
        assert edgar.asked == ["index.json", "r_htm.xml"] * 2


class TestSameChecks:
    """Un chiffre incertain reste inconnu, comme pour les rapports du grand fichier."""

    def test_the_most_precise_figure_wins_and_a_contradiction_gives_none(
        self, edgar: _Edgar
    ) -> None:
        edgar.deposits[_NUMBER] = _report(
            _fact("NetIncomeLoss", 5 * _M),
            _fact("Revenues", 40 * _M),
            _fact("Revenues", 40_123_000, rounded=-3),
            _fact("OperatingIncomeLoss", 6 * _M),
            _fact("OperatingIncomeLoss", 9 * _M),
            _fact("RevenueRemainingPerformanceObligation", 80 * _M, "close"),
        )
        (report,) = edgar.read().quarters
        assert report.accounts.periods[0].figures == {
            Figure.NET_INCOME_GROUP: 5 * _M,
            Figure.REVENUE: 40_123_000,
            Figure.ORDER_BACKLOG: 80 * _M,
        }

    @pytest.mark.parametrize(("first_page", "is_kept"), [(100 * _M, False), (199 * _M, True)])
    def test_a_number_of_shares_that_its_own_report_contradicts_is_left_out(
        self, edgar: _Edgar, first_page: float, is_kept: bool
    ) -> None:
        edgar.deposits[_NUMBER] = _report(
            _fact("NetIncomeLoss", 5 * _M),
            _fact("CommonStockSharesOutstanding", 200 * _M, "close", rounded=0),
            _fact("WeightedAverageNumberOfDilutedSharesOutstanding", 102 * _M, rounded=0),
            _fact("dei:EntityCommonStockSharesOutstanding", first_page, "cover", rounded=0),
        )
        (report,) = edgar.read().quarters
        figures = report.accounts.periods[0].figures
        assert figures[Figure.DILUTED_SHARES] == 102 * _M
        assert (Figure.SHARES_OUTSTANDING in figures) is is_kept


class TestMemory:
    """Un rapport lu une fois n'est plus demandé, et rien ne recule."""

    def test_a_report_is_never_asked_twice(self, edgar: _Edgar) -> None:
        first = edgar.read(_BOTH)
        assert edgar.report.coverage["missing_reports_read"] == 1
        second = edgar.read(_BOTH, known=first.missing_reports)
        assert edgar.asked == []
        assert second == first

    def test_a_report_that_enters_or_leaves_the_big_file_changes_nothing(
        self, edgar: _Edgar
    ) -> None:
        first = edgar.read()
        before = edgar.pages[_GROUP]
        after = _facts(
            NetIncomeLoss=[
                _row(4 * _M, _SPRING),
                _row(5 * _M, _SUMMER, _NUMBER, _FILED),
                _row(3 * _M, _LAST_SUMMER, _NUMBER, _FILED),
            ]
        )
        for page in (after, before):
            edgar.pages[_GROUP] = page
            again = edgar.read(known=first.missing_reports)
            assert again.quarters == first.quarters
            assert (edgar.asked, again.missing_reports) == ([], first.missing_reports)
        company = {"facts": deepcopy(after)}
        known = MissingReports(_CONTACT, (), first.missing_reports)
        known.complete(_GROUP, company, json.dumps(company).encode())
        assert company == {"facts": after}

    def test_the_next_report_leaves_no_hole_behind(self, edgar: _Edgar) -> None:
        known = edgar.read().missing_reports
        number, filed = "0000001234-27-000002", "2027-02-05"
        winter = _row(6 * _M, ("2026-10-01", "2026-12-31"), number, filed)
        edgar.pages[_GROUP] = _facts(NetIncomeLoss=[_row(4 * _M, _SPRING), winter])
        edgar.register.append(edgar.line(_GROUP, number, filed))
        found = edgar.read(known=known, today=date(2027, 2, 20))
        assert _profits(found.quarters) == {"1234": [6, 5, 4, 3]}
        assert edgar.asked == []

    def test_a_newer_reading_asks_again_without_losing_the_older_one(self, edgar: _Edgar) -> None:
        first = edgar.read()
        older = [figure._replace(reading="1") for figure in first.missing_reports]
        content, edgar.deposits[_NUMBER] = edgar.deposits[_NUMBER], DownloadError("panne")
        failed = edgar.read(known=older)
        assert (failed.quarters, failed.missing_reports) == (first.quarters, older)
        edgar.deposits[_NUMBER] = content
        assert edgar.read(known=older) == first
        assert edgar.asked == ["index.json", "r_htm.xml"]

    def test_the_file_gives_back_what_it_was_given(self, edgar: _Edgar, tmp_path: Path) -> None:
        edgar.add(77, "0000000077-26-000001", _report())
        figures = edgar.read({_GROUP: ("GRP",), 77: ("SEV",)}).missing_reports
        assert [figure.tag for figure in figures] == ["NetIncomeLoss", "NetIncomeLoss", ""]
        path = write_missing_reports(figures, tmp_path)
        content = path.read_bytes()
        family = family_of(path.name)
        # L'édition suivante le rapporte, et l'application ne l'ouvre jamais.
        assert family is not None and family.completed and family.night_only
        assert check_dataset(path, family, _TODAY).records == 3
        assert published_missing_reports(tmp_path) == figures
        assert write_missing_reports(figures, tmp_path).read_bytes() == content

    def test_a_column_added_by_a_later_version_is_ignored(
        self, edgar: _Edgar, tmp_path: Path
    ) -> None:
        figures = edgar.read().missing_reports
        path = write_missing_reports(figures, tmp_path)
        lines = gzip.decompress(path.read_bytes()).decode().splitlines()
        path.write_bytes(gzip.compress("\n".join(f"{line},plus" for line in lines).encode()))
        assert published_missing_reports(tmp_path) == figures

    def test_a_damaged_file_is_refused(self, edgar: _Edgar, tmp_path: Path) -> None:
        assert published_missing_reports(tmp_path) == []
        path = write_missing_reports(edgar.read().missing_reports, tmp_path)
        whole = gzip.decompress(path.read_bytes()).decode()
        for old, new in (("1234,", "x,"), ("2026-11-05", "hier"), (f",{READING}\n", "\n")):
            assert old in whole
            path.write_bytes(gzip.compress(whole.replace(old, new).encode()))
            with pytest.raises(InvalidDataset):
                check_dataset(path, datasets.AMERICAN_MISSING_REPORTS, _TODAY)
        path.write_bytes(path.read_bytes()[:-9])
        with pytest.raises(ValueError, match="abîmé"):
            published_missing_reports(tmp_path)

    def test_the_night_keeps_what_it_read(self, edgar: _Edgar, tmp_path: Path) -> None:
        year = _row(12 * _M, ("2025-01-01", "2025-12-31"), "0000001234-26-000001", form="10-K")
        edgar.pages[_GROUP] = _facts(NetIncomeLoss=[_row(4 * _M, _SPRING), year])
        night = job._Night(_TODAY, _TODAY, _TODAY, tmp_path)
        report = SourceReport()
        contents = []
        for asked in (["index.json", "r_htm.xml"], []):
            edgar.asked = []
            job._update_american_accounts(night, _CONTACT, {_GROUP: ("GRP",)}, {}, report)
            assert edgar.asked == asked
            contents.append({path.name: path.read_bytes() for path in tmp_path.iterdir()})
        assert contents[0] == contents[1]
        assert contents[0].keys() == {
            "accounts-us.json.gz",
            "quarters-us.json.gz",
            "missing-reports-us.csv.gz",
        }
        published = json.loads(gzip.decompress(contents[1]["quarters-us.json.gz"]))["1234"]
        assert (published["periods"][0]["end"], published["source"]) == ("2026-09-30", _PAGE)

    @pytest.mark.parametrize("companies", [_BOTH, dict(reversed(_BOTH.items()))])
    def test_the_year_of_a_group_does_not_stay_under_the_name_of_its_subsidiary(
        self, edgar: _Edgar, tmp_path: Path, companies: Mapping[int, tuple[str, ...]]
    ) -> None:
        # Le lendemain du dépôt, la SEC l'a rangé chez la filiale, et il est trop neuf pour être lu.
        edgar.share_a_year()
        edgar.pages[_SUBSIDIARY] = _facts(
            NetIncomeLoss=[
                _row(2 * _M, _LAST_YEAR, "0000005678-25-000009", "2025-11-18", "10-K"),
                _row(20 * _M, _YEAR, _NUMBER, _FILED, "10-K"),
            ]
        )
        profits = []
        for day in (6, 8, 9):
            today = date(2026, 11, day)
            night = job._Night(today, today, today, tmp_path)
            job._update_american_accounts(night, _CONTACT, companies, {}, SourceReport())
            path = tmp_path / datasets.AMERICAN_ACCOUNTS.file_name()
            published = json.loads(gzip.decompress(path.read_bytes()))["5678"]
            profits.append(published["periods"][0]["figures"]["net_income_group"] / _M)
        assert (profits[0], profits[-1]) == (20, 2)

    def test_nothing_read_apart_writes_no_file(self, edgar: _Edgar, tmp_path: Path) -> None:
        # Un tableau sans ligne serait refusé, et la nuit finirait en rouge.
        year = _row(12 * _M, ("2025-01-01", "2025-12-31"), "0000001234-26-000001", form="10-K")
        edgar.pages[_GROUP] = _facts(NetIncomeLoss=[_row(4 * _M, _SPRING), year])
        edgar.register = []
        night = job._Night(_TODAY, _TODAY, _TODAY, tmp_path)
        job._update_american_accounts(night, _CONTACT, {_GROUP: ("GRP",)}, {}, SourceReport())
        names = {path.name for path in tmp_path.iterdir()}
        assert names == {"accounts-us.json.gz", "quarters-us.json.gz"}


_PROFIT = _fact("NetIncomeLoss", 5 * _M)


class TestFailures:
    """Ni un rapport vide ni une panne ne coûtent le reste de la source."""

    @pytest.mark.parametrize(
        "content",
        [
            None,
            MissingFileError("réponse 404"),
            _report(_PROFIT, issuer=""),
            _report(_PROFIT, part_issuer="0000005678"),
            _report(_PROFIT, issuer="0000000000"),
            _report(_PROFIT, issuer="0000009999"),
            _report(_fact("NetIncomeLoss", 2 * _M, part=True)),
            _report(_fact("own:NetIncomeLoss", 5 * _M)),
            b"<xbrl><5></xbrl>",
        ],
        ids=[
            "sans chiffres étiquetés",
            "dépôt retiré",
            "société non dite",
            "deux sociétés",
            "numéro impossible",
            "autre société",
            "filiale seule",
            "étiquettes maison",
            "mal écrit",
        ],
    )
    def test_a_report_with_nothing_to_take_is_read_only_once(
        self, edgar: _Edgar, tmp_path: Path, content: bytes | Exception | None
    ) -> None:
        edgar.deposits[_NUMBER] = content
        first = edgar.read()
        assert _profits(first.quarters) == {"1234": [4]}
        assert (edgar.report.status, edgar.report.problems) == (Status.SUCCESS, [])
        assert edgar.asked[0] == "index.json"
        path = write_missing_reports(first.missing_reports, tmp_path)
        assert check_dataset(path, datasets.AMERICAN_MISSING_REPORTS, _TODAY).records == 1
        assert edgar.read(known=first.missing_reports) == first
        assert edgar.asked == []

    @pytest.mark.parametrize(
        ("content", "listing"),
        [
            (DownloadError("panne"), b""),
            (None, b"<html>refus</html>"),
            (None, b"[]"),
            (None, b"[" * 99_999),
        ],
        ids=["panne", "liste absente", "autre liste", "liste sans fin"],
    )
    def test_a_failure_costs_nothing_else_and_is_tried_again(
        self, edgar: _Edgar, content: bytes | Exception | None, listing: bytes
    ) -> None:
        good, edgar.deposits[_NUMBER] = edgar.deposits[_NUMBER], content
        edgar.listing = listing
        first = edgar.read(_BOTH)
        assert _profits(first.quarters) == {"1234": [4], "5678": [1]}
        assert edgar.report.status is Status.PARTIAL
        assert f"1 rapports américains non lus, dont {_NUMBER}" in edgar.report.problems[0]
        # Le même dépôt, au nom de la filiale, n'est pas redemandé dans la même nuit.
        assert edgar.asked.count("index.json") == 1
        edgar.deposits[_NUMBER], edgar.listing = good, b""
        second = edgar.read(_BOTH, known=first.missing_reports)
        assert _profits(second.quarters) == {"1234": [5, 4, 3], "5678": [1]}

    def test_an_annual_report_with_nothing_to_take_is_asked_only_once(self, edgar: _Edgar) -> None:
        edgar.register = [edgar.line(_GROUP, form="10-K")]
        edgar.deposits[_NUMBER] = None
        known = edgar.read().missing_reports
        assert edgar.asked == ["index.json"]
        edgar.read(known=known)
        assert edgar.asked == []

    def test_an_annual_report_left_for_the_next_night_is_not_read_another_way(
        self, edgar: _Edgar, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(american_missing_reports, "_MOST_REPORTS", 0)
        edgar.share_a_year()
        assert (edgar.read(_BOTH).years, edgar.asked) == ([], [])

    def test_it_stops_when_the_sec_no_longer_answers(self, edgar: _Edgar) -> None:
        companies = {company: ("CMP",) for company in range(10, 18)}
        for company in companies:
            edgar.add(company, f"{company:010d}-26-000001", DownloadError("panne"))
        found = edgar.read(companies)
        assert edgar.asked == ["index.json"] * 6
        assert [*_profits(found.quarters).values()] == [[4]] * 8
        assert edgar.report.coverage["missing_reports_read"] == 0
        assert edgar.report.coverage["missing_reports_expected"] == 8

    def test_a_night_reads_only_so_many_reports(
        self, edgar: _Edgar, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(american_missing_reports, "_MOST_REPORTS", 2)
        companies = {company: ("CMP",) for company in (11, 12, 13)}
        for company in companies:
            report = _report(_fact("NetIncomeLoss", 5 * _M), issuer=f"{company:010d}")
            edgar.add(company, f"{company:010d}-26-000001", report)
        known: list[MissingFigure] = []
        for complete in (2, 3):
            found = edgar.read(companies, known=known)
            known = found.missing_reports
            assert [*_profits(found.quarters).values()].count([5, 4]) == complete
            # Ce n'est pas une panne : la nuit suivante prend la suite.
            assert edgar.report.status is Status.SUCCESS
        assert edgar.asked == ["index.json", "r_htm.xml"]
