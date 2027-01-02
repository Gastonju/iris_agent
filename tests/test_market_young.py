"""Tests des jeunes sociétés, la nuit : ce qui est lu à la SEC et à Bruxelles, puis assemblé."""

from __future__ import annotations

import csv
import gzip
import io
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.adapters.published_young import read_young, write_young
from modules.portfolio.entities.listed_company import ListedCompany
from modules.portfolio.entities.young_company import Field, YoungBook
from modules.portfolio.use_cases.measure_arrival import Debut
from scripts.market_data import __main__ as job
from scripts.market_data import (
    datasets,
    european_startups,
    private_raises,
    sec,
    sources,
    stock_debuts,
    web,
    young_companies,
)
from scripts.market_data.datasets import YOUNG_COMPANIES, InvalidDataset, check_dataset
from scripts.market_data.private_raises import Raises
from scripts.market_data.publish import read_json, write_json, write_securities
from scripts.market_data.run_report import SourceReport
from scripts.market_data.stock_debuts import Registers
from tests._companies import FIGMA, FIGMA_ISIN, american, write_companies
from tests._statements import TODAY
from tests._young import RAISED_UNTIL, READ_ON, aided, arrival, filing_page, raised, young_book

Row = tuple[int, str, str, str]


@pytest.fixture
def report() -> SourceReport:
    return SourceReport()


# ─── Entrées en bourse ────────────────────────────────────────────────────────


def _register(*rows: Row) -> bytes:
    """Registre d'un trimestre : numéro, nom, formulaire et jour de chaque dépôt."""
    lines = [
        f"{cik}|{name}|{form}|{day}|edgar/data/{cik}/{cik:010d}-26-{rank:06d}.txt"
        for rank, (cik, name, form, day) in enumerate(rows, start=1)
    ]
    return gzip.compress("\n".join(["CIK|Company Name|Form Type|Date|Filename", *lines]).encode())


_NEW: tuple[Row, ...] = (
    (1, "ALPHA ROBOTICS INC", "8-A12B", "2026-06-10"),
    (1, "ALPHA ROBOTICS INC", "424B4", "2026-06-12"),
    (1, "ALPHA ROBOTICS INC", "10-Q", "2026-08-10"),
)


@pytest.fixture
def debuts(
    monkeypatch: pytest.MonkeyPatch, report: SourceReport
) -> Callable[[Sequence[Row]], Registers]:
    """Lit de faux registres : tout est dans le dernier, les autres sont vides."""
    monkeypatch.setattr(stock_debuts, "_FEWEST_REPORTING", 1)

    def read(rows: Sequence[Row]) -> Registers:
        def download(url: str, *_: Any) -> io.BytesIO:
            return io.BytesIO(_register(*(rows if "2026/QTR4" in url else ())))

        monkeypatch.setattr(stock_debuts, "download", download)
        return stock_debuts.read_registers("iris@example.com", TODAY, report)

    return read


class TestDebuts:
    """Deux documents, à quelques jours d'écart, et aucun rapport avant."""

    def test_a_listing_leaves_two_documents(
        self, debuts: Callable[[Sequence[Row]], Registers]
    ) -> None:
        (found,) = debuts(_NEW).debuts
        assert (found.company, found.day) == ("1", date(2026, 6, 12))
        assert found.page == sec.Deposit(1, "", "0000000001-26-000002", found.day).page

    @pytest.mark.parametrize(
        "rows",
        [
            pytest.param((_NEW[1], _NEW[2]), id="n'a pas demandé à être cotée"),
            pytest.param((_NEW[0], _NEW[2]), id="n'a pas de prospectus"),
            pytest.param(
                (*_NEW, (1, "ALPHA ROBOTICS INC", "10-K", "2025-03-01")), id="déjà cotée avant"
            ),
            pytest.param(
                tuple((cik, "ALPHA ACQUISITION CORP", form, day) for cik, _, form, day in _NEW),
                id="coquille vide",
            ),
            pytest.param(
                tuple((cik, name, form, "2024-12-20") for cik, name, form, _ in _NEW),
                id="plus de deux ans",
            ),
            pytest.param(
                (_NEW[1], (1, "ALPHA ROBOTICS INC", "8-A12B", "2026-09-30"), _NEW[2]),
                id="cotée des mois après",
            ),
        ],
    )
    def test_what_only_looks_like_one_is_left_out(
        self, debuts: Callable[[Sequence[Row]], Registers], rows: Sequence[Row]
    ) -> None:
        assert debuts(rows).debuts == ()

    def test_a_second_sale_of_shares_does_not_move_the_day(
        self, debuts: Callable[[Sequence[Row]], Registers]
    ) -> None:
        (found,) = debuts((*_NEW, (1, "ALPHA ROBOTICS INC", "424B4", "2026-11-02"))).debuts
        assert found.day == date(2026, 6, 12)

    def test_most_recent_first_and_who_is_listed_or_reports(
        self, debuts: Callable[[Sequence[Row]], Registers]
    ) -> None:
        later = tuple((7, "BETA", form, "2026-10-01") for form in ("8-A12B", "424B1"))
        old = (9, "OLD GIANT CORP", "10-K", "2025-02-01")
        found = debuts((*_NEW, *later, old))
        assert [debut.company for debut in found.debuts] == ["7", "1"]
        assert found.reporting == {1, 7, 9}

    def test_three_years_are_read_each_quarter_once(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport
    ) -> None:
        asked: list[str] = []

        def download(url: str, *_: Any) -> io.BytesIO:
            asked.append(url)
            return io.BytesIO(_register(*_NEW))

        monkeypatch.setattr(stock_debuts, "download", download)
        monkeypatch.setattr(stock_debuts, "_FEWEST_REPORTING", 1)
        stock_debuts.read_registers("iris@example.com", TODAY, report)
        quarters = [url.split("full-index/")[1].removesuffix("/master.gz") for url in asked]
        assert (quarters[0], quarters[-1]) == ("2023/QTR4", "2026/QTR4")
        assert len(quarters) == len(set(quarters)) == 13
        assert report.coverage["debuts"] == 1

    @pytest.mark.parametrize(
        ("today", "latest"),
        [
            (date(2027, 1, 2), "2026/QTR4"),
            # Férié un vendredi, puis le week-end : rien n'est déposé avant le 4 au soir.
            (date(2027, 1, 4), "2026/QTR4"),
            (date(2027, 1, 6), "2027/QTR1"),
        ],
    )
    def test_the_first_days_of_a_quarter_do_not_ask_for_it_yet(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport, today: date, latest: str
    ) -> None:
        asked: list[str] = []

        def download(url: str, *_: Any) -> io.BytesIO:
            asked.append(url)
            return io.BytesIO(_register(*_NEW))

        monkeypatch.setattr(stock_debuts, "download", download)
        monkeypatch.setattr(stock_debuts, "_FEWEST_REPORTING", 1)
        stock_debuts.read_registers("iris@example.com", today, report)
        assert latest in asked[-1]

    @pytest.mark.parametrize(
        "content",
        [b"<html>", gzip.compress(b"autre chose"), b"\x1f\x8b\x08"],
        ids=["page web", "autre chose", "coupé"],
    )
    def test_another_format_stops_the_step(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport, content: bytes
    ) -> None:
        monkeypatch.setattr(stock_debuts, "download", lambda *_: io.BytesIO(content))
        with pytest.raises(ValueError, match="registre"):
            stock_debuts.read_registers("iris@example.com", TODAY, report)


# ─── Levées de fonds ──────────────────────────────────────────────────────────

_SUBMISSION = {
    "ACCESSIONNUMBER": "0000000002-26-000001",
    "FILE_NUM": "021-1",
    "FILING_DATE": "09-SEP-2026",
    "TESTORLIVE": "LIVE",
}
_ISSUER = {
    "ACCESSIONNUMBER": "0000000002-26-000001",
    "IS_PRIMARYISSUER_FLAG": "YES",
    "CIK": "0000000002",
    "ENTITYNAME": "Bravo Fusion Inc.",
    "ENTITYTYPE": "Corporation",
    "STATEORCOUNTRY": "CA",
    "STATEORCOUNTRYDESCRIPTION": "CALIFORNIA",
    "YEAROFINC_VALUE_ENTERED": "2022",
}
_OFFERING = {
    "ACCESSIONNUMBER": "0000000002-26-000001",
    "INDUSTRYGROUPTYPE": "Other Energy",
    "ISEQUITYTYPE": "true",
    "TOTALAMOUNTSOLD": "25000000",
    "ISBUSINESSCOMBINATIONTRANS": "false",
}
Notice = tuple[dict[str, str], dict[str, str], dict[str, str]]


def _notice(number: int = 1, **changes: str) -> Notice:
    """Une déclaration, où les champs nommés changent."""
    code = {"ACCESSIONNUMBER": f"0000000002-26-{number:06d}"}
    parts = [
        {**part, **code, **{key: value for key, value in changes.items() if key in part}}
        for part in (_SUBMISSION, _ISSUER, _OFFERING)
    ]
    return parts[0], parts[1], parts[2]


def _tsv(rows: Sequence[Mapping[str, str]], columns: Sequence[str]) -> str:
    text = io.StringIO()
    table = csv.DictWriter(text, columns, delimiter="\t", lineterminator="\n")
    table.writeheader()
    table.writerows(rows)
    return text.getvalue()


def _archive(files: Mapping[str, str]) -> bytes:
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return packed.getvalue()


def _quarter(notices: Sequence[Notice]) -> bytes:
    tables = zip(
        ("FORMDSUBMISSION", "ISSUERS", "OFFERING"),
        (_SUBMISSION, _ISSUER, _OFFERING),
        zip(*notices, strict=True) if notices else ((), (), ()),
        strict=True,
    )
    return _archive(
        {f"2026Q3_d/{name}.tsv": _tsv(rows, list(empty)) for name, empty, rows in tables}
    )


_LINKS = "".join(
    f'<a href="/files/structureddata/data/form-d-data-sets/{quarter}_d.zip">'
    for quarter in ("2026q3", "2026q2", "2026q1", "2025q4", "2025q3")
)

ReadRaises = Callable[..., Raises]


@pytest.fixture
def read_raises(monkeypatch: pytest.MonkeyPatch, report: SourceReport) -> ReadRaises:
    """Lit de fausses déclarations, toutes dans le dernier trimestre."""
    monkeypatch.setattr(private_raises, "_FEWEST_COMPANIES", 0)

    def read(*notices: Notice, reporting: frozenset[int] = frozenset()) -> Raises:
        def download(url: str, *_: Any) -> io.BytesIO:
            if not url.endswith(".zip"):
                return io.BytesIO(_LINKS.encode())
            return io.BytesIO(_quarter(notices if "2026q3" in url else ()))

        monkeypatch.setattr(private_raises, "download", download)
        return private_raises.read_raises("iris@example.com", reporting, report)

    return read


class TestRaises:
    """Une déclaration dit qui a reçu combien, et rien d'autre."""

    def test_startup_funding_is_what_the_company_declared(self, read_raises: ReadRaises) -> None:
        found = read_raises(_notice())
        (company,) = found.companies
        assert company == raised(
            amount=25e6, page=filing_page("2"), day=date(2026, 9, 9), founded=2022
        )
        assert found.until == date(2026, 9, 9)

    def test_a_corrected_notice_replaces_the_first_one(self, read_raises: ReadRaises) -> None:
        """Sinon une levée de 25 puis 40 millions en ferait 65."""
        corrected = _notice(2, FILING_DATE="20-SEP-2026", TOTALAMOUNTSOLD="40000000")
        (company,) = read_raises(_notice(), corrected).companies
        assert (company.amount, company.day) == (40e6, date(2026, 9, 20))

    def test_two_sales_of_one_company_add_up(self, read_raises: ReadRaises) -> None:
        other = _notice(2, FILE_NUM="021-2", TOTALAMOUNTSOLD="6000000")
        (company,) = read_raises(_notice(TOTALAMOUNTSOLD="5000000"), other).companies
        assert company.amount == 11e6

    @pytest.mark.parametrize(
        "changes",
        [
            {"TOTALAMOUNTSOLD": "9999999"},
            {"TOTALAMOUNTSOLD": "beaucoup"},
            {"TOTALAMOUNTSOLD": "nan"},
            {"ISEQUITYTYPE": "false"},
            {"ISBUSINESSCOMBINATIONTRANS": "true"},
            {"ENTITYTYPE": "Limited Partnership"},
            {"ENTITYNAME": "Bravo Growth Fund Inc."},
            {"INDUSTRYGROUPTYPE": "Pooled Investment Fund"},
            {"IS_PRIMARYISSUER_FLAG": "NO"},
            {"TESTORLIVE": "TEST"},
            {"FILING_DATE": "hier"},
        ],
        ids=lambda changes: "=".join(*changes.items()),
    )
    def test_what_is_not_a_company_raising_money_is_left_out(
        self, read_raises: ReadRaises, changes: dict[str, str]
    ) -> None:
        good = _notice(9, CIK="3", FILE_NUM="021-9", ENTITYNAME="Good Inc.")
        assert [c.name for c in read_raises(good, _notice(**changes)).companies] == ["Good Inc."]

    def test_a_listed_company_is_not_a_private_one(self, read_raises: ReadRaises) -> None:
        assert read_raises(_notice(), reporting=frozenset({2})).companies == ()

    @pytest.mark.parametrize(
        ("code", "description", "expected"),
        [
            ("NY", "NEW YORK", "United States"),
            ("A6", "ONTARIO, CANADA", "Canada"),
            ("X0", "UNITED KINGDOM", "United Kingdom"),
            ("M5", "KOREA, REPUBLIC OF", "South Korea"),
        ],
    )
    def test_countries_are_named_as_everywhere_else(
        self, read_raises: ReadRaises, code: str, description: str, expected: str
    ) -> None:
        notice = _notice(STATEORCOUNTRY=code, STATEORCOUNTRYDESCRIPTION=description)
        assert read_raises(notice).companies[0].country == expected

    @pytest.mark.parametrize("year", ["", "1066", "2031", "deux mille"])
    def test_an_impossible_year_is_an_unknown_one(self, read_raises: ReadRaises, year: str) -> None:
        assert read_raises(_notice(YEAROFINC_VALUE_ENTERED=year)).companies[0].founded is None

    @pytest.mark.parametrize(
        ("page", "archive", "reason"),
        [
            (b"<html>", b"", "page"),
            (_LINKS.encode(), b"<html>", "archive"),
            (_LINKS.encode(), _archive({"OFFERING.tsv": "a\tb\n"}), "table"),
            (
                _LINKS.encode(),
                _archive(
                    {f"{n}.tsv": "a\tb\n" for n in ("FORMDSUBMISSION", "ISSUERS", "OFFERING")}
                ),
                "colonnes",
            ),
        ],
        ids=["page", "archive", "sans tables", "autres colonnes"],
    )
    def test_another_format_stops_the_step(
        self,
        monkeypatch: pytest.MonkeyPatch,
        report: SourceReport,
        page: bytes,
        archive: bytes,
        reason: str,
    ) -> None:
        monkeypatch.setattr(
            private_raises,
            "download",
            lambda url, *_: io.BytesIO(archive if url.endswith(".zip") else page),
        )
        with pytest.raises(ValueError, match=reason):
            private_raises.read_raises("iris@example.com", frozenset(), report)

    def test_far_fewer_companies_than_usual_stop_the_step(
        self, monkeypatch: pytest.MonkeyPatch, read_raises: ReadRaises
    ) -> None:
        monkeypatch.setattr(private_raises, "_FEWEST_COMPANIES", 2)
        with pytest.raises(ValueError, match="1 sociétés seulement"):
            read_raises(_notice())


# ─── Sociétés aidées par l'Union ──────────────────────────────────────────────

_PROJECT = {
    "id": "101000001",
    "status": "SIGNED",
    "title": "SECRET TITLE",
    "fundingScheme": "HORIZON-EIC-ACC-BF",
    "ecSignatureDate": "2026-05-30",
    "ecMaxContribution": "2499999,5",
}
_OWNER = {
    "projectID": "101000001",
    "organisationID": "900",
    "name": "CHARLIE SANTE SAS",
    "country": "FR",
    "role": "coordinator",
    "activityType": "PRC",
}
_PATHS = (
    "social sciences/economics and business",
    "medical and health sciences/clinical medicine",
)
Project = tuple[dict[str, str], dict[str, str], Sequence[str]]


def _project(number: int = 1, paths: Sequence[str] = _PATHS, **changes: str) -> Project:
    code = str(101_000_000 + number)
    return (
        {**_PROJECT, **{k: v for k, v in changes.items() if k in _PROJECT}, "id": code},
        {**_OWNER, **{k: v for k, v in changes.items() if k in _OWNER}, "projectID": code},
        paths,
    )


def _csv(rows: Sequence[Mapping[str, str]], columns: Sequence[str]) -> str:
    text = io.StringIO()
    table = csv.DictWriter(text, columns, delimiter=";", quoting=csv.QUOTE_ALL)
    table.writeheader()
    table.writerows(rows)
    return "\ufeff" + text.getvalue()


ReadStartups = Callable[..., tuple[Any, ...]]


@pytest.fixture
def read_startups(monkeypatch: pytest.MonkeyPatch, report: SourceReport) -> ReadStartups:
    """Lit un faux registre de projets."""
    monkeypatch.setattr(european_startups, "_FEWEST_COMPANIES", 0)

    def read(*projects: Project, listed: Sequence[str] = ()) -> tuple[Any, ...]:
        sciences = [
            {"projectID": project["id"], "euroSciVocPath": path}
            for project, _, paths in projects
            for path in paths
        ]
        files = {
            "project.csv": _csv([project for project, _, _ in projects], list(_PROJECT)),
            "organization.csv": _csv([owner for _, owner, _ in projects], list(_OWNER)),
            "euroSciVoc.csv": _csv(sciences, ["projectID", "euroSciVocPath"]),
        }
        monkeypatch.setattr(european_startups, "download", lambda *_: io.BytesIO(_archive(files)))
        return european_startups.read_startups(listed, TODAY, report)

    return read


class TestStartups:
    """Seuls des faits sont gardés : les textes des projets restent aux sociétés."""

    def test_only_facts_are_kept(self, read_startups: ReadStartups) -> None:
        (found,) = read_startups(_project())
        assert found == aided("CHARLIE SANTE SAS", amount=2_499_999.5)
        assert "SECRET" not in str(found)

    @pytest.mark.parametrize(
        "changes",
        [
            {"fundingScheme": "HORIZON-RIA"},
            {"status": "TERMINATED"},
            {"ecSignatureDate": "2023-12-01"},
            {"ecSignatureDate": ""},
            {"ecMaxContribution": "0"},
            {"role": "participant"},
            {"activityType": "HES"},
        ],
        ids=lambda changes: "=".join(*changes.items()),
    )
    def test_the_rest_is_left_out(
        self, read_startups: ReadStartups, changes: dict[str, str]
    ) -> None:
        good = _project(2, name="GOOD", organisationID="901")
        assert [c.name for c in read_startups(good, _project(**changes))] == ["GOOD"]

    def test_a_listed_company_has_nothing_to_do_here(self, read_startups: ReadStartups) -> None:
        assert read_startups(_project(), listed=["Charlie Sante S.A."]) == ()

    def test_a_company_helped_twice_appears_once(self, read_startups: ReadStartups) -> None:
        later = _project(2, ecSignatureDate="2026-10-01", ecMaxContribution="1000000")
        (found,) = read_startups(later, _project())
        assert (found.day, found.amount) == (date(2026, 10, 1), 1e6)

    @pytest.mark.parametrize(
        ("paths", "expected"),
        [
            (("natural sciences/computer and information sciences/ai",), Field.TECHNOLOGY),
            (("engineering and technology/environmental biotechnology",), Field.ENERGY),
            (("engineering and technology/materials engineering",), Field.INDUSTRY),
            (("agricultural sciences/animal science",), Field.AGRICULTURE),
            (("social sciences/law",), Field.OTHER),
            ((), Field.OTHER),
        ],
    )
    def test_its_field_comes_from_the_classification(
        self, read_startups: ReadStartups, paths: Sequence[str], expected: Field
    ) -> None:
        assert read_startups(_project(paths=paths))[0].field is expected

    @pytest.mark.parametrize(
        ("content", "reason"),
        [
            (b"<html>", "abîmée"),
            (_archive({"other.csv": ""}), "absent"),
            (_archive({"project.csv": "a;b\n"}), "colonnes"),
        ],
        ids=["page", "sans projets", "autres colonnes"],
    )
    def test_another_format_stops_the_step(
        self, monkeypatch: pytest.MonkeyPatch, report: SourceReport, content: bytes, reason: str
    ) -> None:
        monkeypatch.setattr(european_startups, "download", lambda *_: io.BytesIO(content))
        with pytest.raises(ValueError, match=reason):
            european_startups.read_startups([], TODAY, report)


# ─── Assemblage ───────────────────────────────────────────────────────────────


def _publish(directory: Path, book: YoungBook) -> None:
    write_json(directory / YOUNG_COMPANIES.file_name(), write_young(book))


def _published(directory: Path, today: date = TODAY) -> YoungBook:
    return read_young(read_json(directory / YOUNG_COMPANIES.file_name()), today)


class TestAssembly:
    """Une source en panne garde sa liste d'avant, mais pas pour toujours."""

    def test_each_list_replaces_its_own(self, tmp_path: Path, report: SourceReport) -> None:
        fresh = arrival("7", name="New Inc.")
        young_companies.prepare_young_companies(
            tmp_path, TODAY, report, young_book(), (fresh,), None, ()
        )
        assert _published(tmp_path) == young_book(arrivals=(fresh,))
        assert report.coverage == {"arrivals": 1, "raised": 1, "aided": 1}

    def test_new_raises_come_with_their_date(self, tmp_path: Path, report: SourceReport) -> None:
        raises = Raises((raised("Other Inc.", 4),), date(2026, 12, 20))
        young_companies.prepare_young_companies(
            tmp_path, TODAY, report, young_book(), (), raises, (aided("Autre", 5),)
        )
        found = _published(tmp_path)
        assert (found.raised, found.raised_until) == (raises.companies, raises.until)
        assert (found.aided[0].name, found.aided_read_on) == ("Autre", TODAY)

    @pytest.mark.parametrize(
        ("today", "arrivals", "raised_count", "aided_count"),
        [
            (date(2027, 1, 22), 1, 1, 1),
            (date(2027, 1, 23), 0, 1, 1),
            (READ_ON + timedelta(91), 0, 1, 0),
        ],
    )
    def test_a_source_long_gone_loses_its_list(
        self,
        tmp_path: Path,
        report: SourceReport,
        today: date,
        arrivals: int,
        raised_count: int,
        aided_count: int,
    ) -> None:
        young_companies.prepare_young_companies(tmp_path, today, report, young_book(), (), None, ())
        found = _published(tmp_path, today)
        assert (len(found.arrivals), len(found.raised), len(found.aided)) == (
            arrivals,
            raised_count,
            aided_count,
        )
        assert (found.aided_read_on is None) is (aided_count == 0)

    def test_nothing_left_publishes_nothing(self, tmp_path: Path, report: SourceReport) -> None:
        with pytest.raises(ValueError, match="aucune jeune société"):
            young_companies.prepare_young_companies(
                tmp_path,
                RAISED_UNTIL + timedelta(300),
                report,
                young_book(),
                (),
                None,
                (),
            )
        assert not (tmp_path / YOUNG_COMPANIES.file_name()).exists()

    def test_the_list_of_the_night_before_is_read_again(self, tmp_path: Path) -> None:
        assert young_companies.known_companies(tmp_path, TODAY) == YoungBook()
        _publish(tmp_path, young_book())
        assert young_companies.known_companies(tmp_path, TODAY) == young_book()

    def test_an_unreadable_one_does_not_block_every_night_after(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        write_json(tmp_path / YOUNG_COMPANIES.file_name(), {"version": 0, "book": {}})
        assert young_companies.known_companies(tmp_path, TODAY).is_empty
        assert "illisibles" in caplog.text

    def test_the_european_list_is_read_once_a_week(self) -> None:
        book = young_book(aided_read_on=TODAY - timedelta(6))
        assert not young_companies.must_read_startups(book, TODAY)
        assert young_companies.must_read_startups(book, TODAY + timedelta(1))
        assert young_companies.must_read_startups(YoungBook(), TODAY)

    def test_the_file_is_read_whole_before_it_is_published(self, tmp_path: Path) -> None:
        _publish(tmp_path, young_book())
        path = tmp_path / YOUNG_COMPANIES.file_name()
        assert check_dataset(path, YOUNG_COMPANIES, TODAY).records > 0
        _publish(tmp_path, young_book(raised=(raised(amount=-5.0),)))
        with pytest.raises(InvalidDataset, match="montant impossible"):
            check_dataset(path, YOUNG_COMPANIES, TODAY)


class TestArrivals:
    """Seules les sociétés dont Iris a les comptes et un cours en Europe sont mesurées."""

    def test_figures_come_from_the_files_of_the_night(self, tmp_path: Path) -> None:
        write_companies(tmp_path, [american(FIGMA, FIGMA_ISIN, "20")])
        debuts = [
            Debut("999", date(2026, 3, 1), filing_page("999")),
            Debut(FIGMA, date(2025, 7, 31), filing_page(FIGMA)),
        ]
        (found,) = young_companies.measure_arrivals(tmp_path, debuts, TODAY)
        assert (found.company, found.isin, found.price) == (FIGMA, FIGMA_ISIN, 20.0)
        assert found.sales == 1_055_788_000
        # Sans les cours de chaque semaine, le reste se mesure quand même.
        assert found.change is None

    def test_a_company_without_a_price_is_left_out(self, tmp_path: Path) -> None:
        known = replace(american(FIGMA, FIGMA_ISIN), quotes={})
        assert isinstance(known, ListedCompany)
        write_companies(tmp_path, [known, american("320193", "US0378331005")])
        debuts = [Debut(FIGMA, date(2025, 7, 31), filing_page(FIGMA))]
        assert young_companies.measure_arrivals(tmp_path, debuts, TODAY) == ()


class TestNight:
    """Les trois lectures, puis l'assemblage, avec une source en panne à la fois."""

    def _run(self, directory: Path, monkeypatch: pytest.MonkeyPatch, down: str = "") -> job._Night:
        def source(name: str, answer: Any) -> Callable[..., Any]:
            def read(*_: Any) -> Any:
                if name == down:
                    raise web.DownloadError("panne")
                return answer

            return read

        registers = Registers((Debut("7", date(2026, 6, 1), filing_page("7")),), frozenset({1}))
        fresh = (arrival("7", name="New Inc."),)
        raises = Raises((raised("New Raise Inc.", 8),), date(2026, 12, 1))
        startups = (aided("New Startup", 8),)
        for module, name, fake in (
            (stock_debuts, "read_registers", source("registers", registers)),
            (private_raises, "read_raises", source("raises", raises)),
            (european_startups, "read_startups", source("startups", startups)),
            (young_companies, "measure_arrivals", source("arrivals", fresh)),
        ):
            monkeypatch.setattr(module, name, fake)
        monkeypatch.setenv("SEC_CONTACT", "iris@example.com")
        write_securities(TODAY, [], directory)
        _publish(directory, young_book(aided_read_on=TODAY - timedelta(8)))
        night = job._Night(TODAY, TODAY, TODAY, directory)
        job._update_young_companies(night)
        return night

    @pytest.mark.parametrize(
        ("down", "names"),
        [
            ("", ("New Inc.", "New Raise Inc.", "New Startup")),
            ("registers", ("Alpha Robotics Inc.", "Bravo Fusion Inc.", "New Startup")),
            ("raises", ("New Inc.", "Bravo Fusion Inc.", "New Startup")),
            ("startups", ("New Inc.", "New Raise Inc.", "Charlie Santé SAS")),
        ],
    )
    def test_a_source_down_keeps_only_its_own_list(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, down: str, names: tuple[str, ...]
    ) -> None:
        self._run(tmp_path, monkeypatch, down)
        found = _published(tmp_path)
        assert (found.arrivals[0].name, found.raised[0].name, found.aided[0].name) == names

    def test_yesterday_s_prices_are_never_shown_as_today_s(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Sans le répertoire de cette nuit, les entrées en bourse restent telles quelles."""
        absent = job._Night.absent
        monkeypatch.setattr(
            job._Night,
            "absent",
            lambda night, inputs: (
                "company_directory"
                if sources.COMPANY_DIRECTORY in inputs
                else absent(night, inputs)
            ),
        )
        night = self._run(tmp_path, monkeypatch)
        assert _published(tmp_path).arrivals == young_book().arrivals
        problems = night.reports[sources.YOUNG_COMPANIES.name].problems
        assert problems == ["entrées en bourse non mesurées : company_directory"]


def test_its_family_is_completed_from_the_edition_before() -> None:
    """Sinon une source en panne une nuit perdrait sa liste."""
    assert datasets.YOUNG_COMPANIES.completed
    assert datasets.YOUNG_COMPANIES in datasets.FAMILIES
