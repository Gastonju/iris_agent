"""Tests des comptes américains : grand fichier de la SEC, registre, rapports lus à part."""

from __future__ import annotations

import gzip
import io
import json
import zipfile
from datetime import date
from typing import Any

import pytest

from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.use_cases.find_splits import ShareCount
from modules.portfolio.use_cases.fiscal_years import consecutive_years
from scripts.market_data import american_accounts, sec
from scripts.market_data.american_accounts import read_companies
from scripts.market_data.american_splits import read_split_evidence
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import DownloadError
from tests._market_samples import DAMAGED_GZIP

_TODAY = date(2026, 12, 25)
_CIK = 1234
_Y2025, _Y2024 = ("2025-01-01", "2025-12-31"), ("2024-01-01", "2024-12-31")
_REPORT = "0000001234-26-000001"


# Ce que la SEC tire d'un rapport : les chiffres seuls, sans mise en page.
_FIGURES = """<?xml version="1.0"?>
<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
  xmlns:ifrs-full="https://xbrl.ifrs.org/taxonomy/2025-03-27/ifrs-full"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <context id="year"><period>
    <startDate>2025-04-01</startDate><endDate>2026-03-31</endDate></period></context>
  <context id="part"><entity><segment><explicitMember>Asia</explicitMember></segment></entity>
    <period><startDate>2025-04-01</startDate><endDate>2026-03-31</endDate></period></context>
  <context id="close"><period><instant>2026-03-31</instant></period></context>
  <unit id="yen"><measure>iso4217:JPY</measure></unit>
  <unit id="each"><divide><unitNumerator><measure>iso4217:JPY</measure></unitNumerator>
    <unitDenominator><measure>shares</measure></unitDenominator></divide></unit>
  <ifrs-full:ProfitLossAttributableToOwnersOfParent contextRef="year" unitRef="yen"
    decimals="-6">-3E8</ifrs-full:ProfitLossAttributableToOwnersOfParent>
  <ifrs-full:ProfitLossAttributableToOwnersOfParent contextRef="part" unitRef="yen"
    decimals="-6">5</ifrs-full:ProfitLossAttributableToOwnersOfParent>
  <ifrs-full:BasicEarningsLossPerShare contextRef="year" unitRef="each"
    decimals="2">-54.70</ifrs-full:BasicEarningsLossPerShare>
  <ifrs-full:Revenue contextRef="year" unitRef="yen" xsi:nil="true"/>
  <ifrs-full:Assets contextRef="close" unitRef="yen"
    decimals="-6">15683490000000</ifrs-full:Assets>
</xbrl>"""


def _row(value: float, period: tuple[str | None, str] = _Y2025, **changes: Any) -> dict[str, Any]:
    start, end = period
    row = {
        "end": end,
        "val": value,
        "accn": _REPORT,
        "form": "10-K",
        "filed": "2026-02-20",
        **changes,
    }
    return row if start is None else {"start": start, **row}


def _tags(**units: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    return {tag: {"units": rows} for tag, rows in units.items()}


def _archive(facts: dict[str, Any]) -> io.BytesIO:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as files:
        content = {"cik": _CIK, "entityName": "Company Inc.", "facts": facts}
        files.writestr(f"CIK{_CIK:010d}.json", json.dumps(content))
    return archive


def _read(facts: dict[str, Any]) -> CompanyReport | None:
    companies = {_CIK: ("CMP",), 99: ("GONE",)}
    accounts = read_companies(_archive(facts), companies, _TODAY, SourceReport())
    return accounts.years[0] if accounts.years else None


def _income(facts: dict[str, Any]) -> list[float | None]:
    report = _read(facts)
    assert report is not None
    return [year.figures.get(Figure.NET_INCOME_GROUP) for year in report.accounts.periods]


class TestReading:
    """Du fichier de la SEC aux comptes."""

    def test_figures_of_the_year_and_link_to_the_report(self) -> None:
        report = _read(
            {
                "us-gaap": _tags(
                    NetIncomeLoss={"USD": [_row(10), _row(8, _Y2024)]},
                    RevenueFromContractWithCustomerExcludingAssessedTax={"USD": [_row(90)]},
                    Revenues={"USD": [_row(100)]},
                    EarningsPerShareBasic={"USD/shares": [_row(1.5)]},
                    Assets={"USD": [_row(500, (None, "2025-12-31"))]},
                    LiabilitiesAndStockholdersEquity={"USD": [_row(500, (None, "2025-12-31"))]},
                )
            }
        )
        assert report is not None
        assert (report.company, report.name, report.tickers) == ("1234", "Company Inc.", ("CMP",))
        assert report.published == date(2026, 2, 20)
        assert report.source == (
            "https://www.sec.gov/Archives/edgar/data/1234/000000123426000001/"
            "0000001234-26-000001-index.htm"
        )
        latest, before = report.accounts.periods
        assert latest.figures == {
            Figure.REVENUE: 100,
            Figure.NET_INCOME_GROUP: 10,
            Figure.EPS_BASIC: 1.5,
            Figure.ASSETS: 500,
            Figure.EQUITY_AND_LIABILITIES: 500,
        }
        assert before.figures == {Figure.NET_INCOME_GROUP: 8}

    def test_foreign_group_keeps_its_own_currency(self) -> None:
        # Le dernier exercice est aussi traduit en dollars, pour la commodité du lecteur.
        report = _read(
            {
                "ifrs-full": _tags(
                    ProfitLossAttributableToOwnersOfParent={
                        "USD": [_row(3, form="20-F")],
                        "TWD": [_row(90, form="20-F"), _row(80, _Y2024, form="20-F")],
                    },
                    Revenue={"USD": [_row(9, form="20-F")], "TWD": [_row(270, form="20-F")]},
                )
            }
        )
        assert report is not None
        assert report.accounts.currency == "TWD"
        assert report.accounts.periods[0].figures[Figure.REVENUE] == 270

    def test_quarters_and_other_forms_are_ignored(self) -> None:
        rows = [
            _row(10),
            _row(3, ("2025-10-01", "2025-12-31")),
            _row(7, ("2025-01-01", "2025-09-30")),
            _row(99, ("2025-10-01", "2026-09-30"), form="10-Q", accn="0000001234-26-000009"),
        ]
        assert _income({"us-gaap": _tags(NetIncomeLoss={"USD": rows})}) == [10]

    def test_fees_of_a_bank_are_not_taken_for_its_revenue(self) -> None:
        facts = _tags(
            NetIncomeLoss={"USD": [_row(10)]},
            InterestAndDividendIncomeOperating={"USD": [_row(80)]},
            RevenueFromContractWithCustomerExcludingAssessedTax={"USD": [_row(5)]},
        )
        report = _read({"us-gaap": facts})
        assert report is not None
        assert report.accounts.periods[0].figures == {
            Figure.NET_INCOME_GROUP: 10,
            Figure.INTEREST_REVENUE: 80,
        }

    def test_total_sales_far_below_customer_sales_are_left_out(self) -> None:
        facts = _tags(
            NetIncomeLoss={"USD": [_row(10)]},
            Revenues={"USD": [_row(1)]},
            RevenueFromContractWithCustomerExcludingAssessedTax={"USD": [_row(95)]},
        )
        report = _read({"us-gaap": facts})
        assert report is not None
        assert Figure.REVENUE not in report.accounts.periods[0].figures

    def test_contradictory_figure_is_left_out(self) -> None:
        facts = _tags(
            NetIncomeLoss={"USD": [_row(10)]}, OperatingIncomeLoss={"USD": [_row(12), _row(13)]}
        )
        report = _read({"us-gaap": facts})
        assert report is not None
        assert Figure.OPERATING_PROFIT not in report.accounts.periods[0].figures

    @pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
    def test_figure_that_is_not_a_number_is_left_out(self, value: float) -> None:
        facts = _tags(NetIncomeLoss={"USD": [_row(10)]}, Revenues={"USD": [_row(value)]})
        report = _read({"us-gaap": facts})
        assert report is not None
        assert report.accounts.periods[0].figures == {Figure.NET_INCOME_GROUP: 10}


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("TOYOTA MOTOR CORP/", "TOYOTA MOTOR CORP"),
        ("CLOROX CO /DE/", "CLOROX CO"),
        ("Rivian Automotive, Inc. / DE", "Rivian Automotive, Inc."),
        ("LENNAR CORP /NEW/", "LENNAR CORP"),
        ("Troops, Inc. /Cayman Islands/", "Troops, Inc."),
        ("WELLS        FARGO & COMPANY/MN", "WELLS FARGO & COMPANY"),
        ("NOVAVAX,\xa0INC.", "NOVAVAX, INC."),
        ("Anheuser-Busch InBev SA/NV", "Anheuser-Busch InBev SA/NV"),
        ("NOVO NORDISK A/S", "NOVO NORDISK A/S"),
        ("Quad/Graphics,\xa0Inc.", "Quad/Graphics, Inc."),
        ("Cullen/Frost Bankers, Inc.", "Cullen/Frost Bankers, Inc."),
        ("/DE/", "/DE/"),
    ],
)
def test_a_name_loses_only_what_the_sec_added(written: str, shown: str) -> None:
    assert sec.tidy_name(written) == shown


class TestCoverage:
    """Chaque société attendue se retrouve quelque part : lue, absente ou refusée."""

    def _report(self, facts: dict[str, Any]) -> SourceReport:
        report = SourceReport()
        read_companies(_archive(facts), {_CIK: ("CMP",), 99: ("GONE",)}, _TODAY, report)
        return report

    def test_companies_are_counted(self) -> None:
        report = self._report({"us-gaap": _tags(NetIncomeLoss={"USD": [_row(10)]})})
        assert report.coverage == {
            "companies_expected": 2,
            "companies_processed": 1,
            "companies_without_annual_report": 0,
            "companies_without_quarterly_report": 1,
        }
        assert report.rejected == {}

    def test_companies_without_data_are_named(self) -> None:
        report = self._report({"us-gaap": _tags(NetIncomeLoss={"USD": [_row(10)]})})
        assert report.absent == {
            "not_in_sec_file": ["99"],
            "without_annual_report": [],
            "without_quarterly_report": ["1234"],
        }
        absent = self._report({"dei": {}}).absent
        assert absent["without_annual_report"] == absent["without_quarterly_report"] == ["1234"]
        # La page publiée du manifeste reste courte : la liste est dans le rapport de qualité.
        assert "absent" not in report.summary()

    def test_refused_company_is_named_with_the_reason_of_its_latest_report(self) -> None:
        before = {"accn": "0000001234-25-000001", "filed": "2025-02-20"}
        facts = _tags(
            NetIncomeLoss={"USD": [_row(10), _row(8, _Y2024, **before)]},
            Assets={"USD": [_row(-1, (None, "2025-12-31")), _row(-1, (None, _Y2024[1]), **before)]},
        )
        reason = self._report({"us-gaap": facts}).rejected["1234"]
        assert "2025-12-31" in reason
        assert "négatif" in reason

    def test_unreadable_page_is_named(self) -> None:
        report = self._report({"us-gaap": {"NetIncomeLoss": {}}})
        assert report.rejected == {"1234": "page illisible (KeyError)"}


class TestSplitEvidence:
    """Les déclarations qui prouvent une division, sans jamais coûter les comptes."""

    def test_ratios_and_numbers_of_shares(self) -> None:
        summer, half = ("2026-04-01", "2026-06-30"), ("2026-01-01", "2026-06-30")
        average = "WeightedAverageNumberOfDilutedSharesOutstanding"
        facts = {
            "us-gaap": _tags(
                StockholdersEquityNoteStockSplitConversionRatio1={
                    "pure": [_row(10, filed="2026-08-01"), _row(2, filed="2019-08-01")]
                },
                **{average: {"shares": [_row(99, half), _row(100, summer), _row(90, _Y2024)]}},
            ),
            "dei": _tags(
                EntityCommonStockSharesOutstanding={"shares": [_row(101, (None, "2026-02-10"))]}
            ),
        }
        evidence = read_split_evidence({"facts": facts})
        assert evidence.ratios == [(date(2026, 8, 1), 10)]
        filed = date(2026, 2, 20)
        assert evidence.shares == [
            [ShareCount(_REPORT, filed, date(2026, 2, 10), 101)],
            [ShareCount(_REPORT, filed, filed, 100)],
        ]

    def test_incomplete_rows_never_cost_the_accounts(self) -> None:
        ratio = "StockholdersEquityNoteStockSplitConversionRatio1"
        average = "WeightedAverageNumberOfDilutedSharesOutstanding"
        rows = {ratio: {"pure": [{"val": 1}]}, average: {"shares": [_row(5, (None, "2026-06-30"))]}}
        facts = {"us-gaap": _tags(NetIncomeLoss={"USD": [_row(10)]}, **rows)}
        evidence = read_split_evidence({"facts": facts})
        filed = date(2026, 2, 20)
        assert (evidence.ratios, evidence.shares[1]) == ([], [ShareCount(_REPORT, filed, filed, 5)])
        assert read_split_evidence({}).shares == [[], []]
        assert _income(facts) == [10]

    def test_every_report_of_the_same_day_is_kept_with_its_identity(self) -> None:
        day = (None, "2026-02-10")
        fixed = {"accn": "0000001234-26-000002", "form": "10-K/A", "filed": "2026-05-01"}
        rows = [_row(100, day), _row(100, day), _row(250, day, **fixed), _row(0, day)]
        facts = {"dei": _tags(EntityCommonStockSharesOutstanding={"shares": rows})}
        counted, _ = read_split_evidence({"facts": facts}).shares
        assert set(counted) == {
            ShareCount(_REPORT, date(2026, 2, 20), date(2026, 2, 10), 100),
            ShareCount(
                "0000001234-26-000002", date(2026, 5, 1), date(2026, 2, 10), 250, amended=True
            ),
        }

    def test_two_averages_of_the_same_period_are_both_kept(self) -> None:
        average = "WeightedAverageNumberOfDilutedSharesOutstanding"
        facts = {"us-gaap": _tags(**{average: {"shares": [_row(100), _row(900), _row(7, _Y2024)]}})}
        _, averages = read_split_evidence({"facts": facts}).shares
        assert sorted(count.number for count in averages) == [100, 900]

    def test_a_period_given_again_a_year_later_keeps_its_two_numbers(self) -> None:
        average = "WeightedAverageNumberOfDilutedSharesOutstanding"
        later = {"accn": "0000001234-27-000001", "filed": "2027-02-20"}
        rows = [_row(100), _row(1_000, **later), _row(1_010, ("2026-01-01", "2026-12-31"), **later)]
        evidence = read_split_evidence({"facts": {"us-gaap": _tags(**{average: {"shares": rows}})}})
        ((first, second),) = evidence.periods
        assert (first.filed, first.number) == (date(2026, 2, 20), 100)
        assert (second.filed, second.number) == (date(2027, 2, 20), 1_000)

    def test_report_without_its_number_is_not_a_proof(self) -> None:
        row = _row(100, (None, "2026-02-10"))
        del row["accn"]
        facts = {"dei": _tags(EntityCommonStockSharesOutstanding={"shares": [row]})}
        assert read_split_evidence({"facts": facts}).shares == [[], []]


class TestChoiceOfTheReport:
    """Le rapport le plus récent dont les comptes tiennent."""

    def test_corrected_report_replaces_the_first_one(self) -> None:
        fixed = _row(11, accn="0000001234-26-000002", form="10-K/A", filed="2026-05-01")
        assert _income({"us-gaap": _tags(NetIncomeLoss={"USD": [_row(10), fixed]})}) == [11]

    def test_late_correction_of_an_older_year_does_not_win(self) -> None:
        old = _row(8, _Y2024, accn="0000001234-26-000002", form="10-K/A", filed="2026-05-01")
        assert _income({"us-gaap": _tags(NetIncomeLoss={"USD": [_row(10), old]})}) == [10]

    def test_incoherent_report_gives_way_to_the_one_before(self) -> None:
        before = {"accn": "0000001234-25-000001", "filed": "2025-02-20"}
        facts = _tags(
            NetIncomeLoss={"USD": [_row(10), _row(8, _Y2024, **before)]},
            EarningsPerShareBasic={"USD/shares": [_row(-1)]},
        )
        assert _income({"us-gaap": facts}) == [8]

    def test_profit_of_common_shares_is_enough_to_know_the_year(self) -> None:
        facts = _tags(NetIncomeLossAvailableToCommonStockholdersBasic={"USD": [_row(10)]})
        report = _read({"us-gaap": facts})
        assert report is not None
        assert report.accounts.periods[0].figures == {Figure.NET_INCOME_COMMON: 10}

    def test_preferred_shareholders_can_take_more_than_the_profit(self) -> None:
        facts = _tags(
            NetIncomeLoss={"USD": [_row(10)]},
            NetIncomeLossAvailableToCommonStockholdersBasic={"USD": [_row(-2)]},
            EarningsPerShareBasic={"USD/shares": [_row(-0.1)]},
        )
        assert _income({"us-gaap": facts}) == [10]

    @pytest.mark.parametrize(
        "facts",
        [
            {},
            {"dei": {}},
            {"us-gaap": {"NetIncomeLoss": {}}},
            {"us-gaap": _tags(NetIncomeLoss={"USD": [{"form": "10-K"}]})},
            {"us-gaap": _tags(NetIncomeLoss={"USD": [_row(1, ("2020-01-01", "2020-12-31"))]})},
        ],
        ids=["vide", "sans comptes", "sans unités", "ligne incomplète", "société disparue"],
    )
    def test_unusable_company_is_skipped(self, facts: dict[str, Any]) -> None:
        assert _read(facts) is None

    _BEFORE = {"accn": "0000001234-25-000001", "filed": "2025-02-20"}

    def test_older_years_come_from_the_older_reports(self) -> None:
        year_2023 = ("2023-01-01", "2023-12-31")
        rows = [
            _row(10),
            _row(8, _Y2024),
            _row(8, _Y2024, **self._BEFORE),
            _row(7, year_2023, **self._BEFORE),
        ]
        report = _read({"us-gaap": _tags(NetIncomeLoss={"USD": rows})})
        assert report is not None
        assert [y.figures[Figure.NET_INCOME_GROUP] for y in report.accounts.periods] == [10, 8, 7]
        oldest = report.accounts.periods[2].filing
        assert oldest is not None
        assert oldest.published == date(2025, 2, 20)
        assert oldest.source.endswith("0000001234-25-000001-index.htm")

    def test_older_year_that_no_longer_holds_together_is_left_out(self) -> None:
        # Privé du bénéfice des actions ordinaires, l'exercice 2023 contredit son bénéfice par
        # action.
        year_2023 = ("2023-01-01", "2023-12-31")
        facts = _tags(
            NetIncomeLoss={
                "USD": [
                    _row(10),
                    _row(8, _Y2024),
                    _row(8, _Y2024, **self._BEFORE),
                    _row(7, year_2023, **self._BEFORE),
                ]
            },
            NetIncomeLossAvailableToCommonStockholdersBasic={
                "USD": [
                    _row(9, _Y2024),
                    _row(5, _Y2024, **self._BEFORE),
                    _row(-1, year_2023, **self._BEFORE),
                ]
            },
            EarningsPerShareBasic={
                "USD/shares": [
                    _row(0.5, _Y2024),
                    _row(0.5, _Y2024, **self._BEFORE),
                    _row(-0.1, year_2023, **self._BEFORE),
                ]
            },
        )
        assert _income({"us-gaap": facts}) == [10, 8]


class TestQuarters:
    """Les trimestres, tirés de la même page que les comptes annuels."""

    def _quarters(self, *rows: dict[str, Any]) -> list[CompanyReport]:
        facts = {"us-gaap": _tags(NetIncomeLoss={"USD": list(rows)})}
        return read_companies(_archive(facts), {_CIK: ("CMP",)}, _TODAY, SourceReport()).quarters

    def test_source_is_the_report_that_announced_the_quarter(self) -> None:
        summer = ("2026-07-01", "2026-09-30")
        first = _row(5, summer, form="10-Q", accn="0000001234-26-000007", filed="2026-11-05")
        again = _row(5, summer, form="8-K", accn="0000001234-26-000008", filed="2026-12-05")
        (report,) = self._quarters(_row(10), again, first)
        assert report.published == date(2026, 11, 5)
        assert report.source.endswith("0000001234-26-000007-index.htm")
        assert [p.figures for p in report.accounts.periods] == [{Figure.NET_INCOME_GROUP: 5}]

    def test_figure_published_before_its_period_ends_is_a_typing_error(self) -> None:
        summer = ("2026-07-01", "2026-09-30")
        new = _row(5, summer, form="10-Q", accn="0000001234-26-000007", filed="2026-11-05")
        facts = {
            "us-gaap": _tags(
                NetIncomeLoss={"USD": [new]},
                # Une échéance de dette, écrite en 2020 comme une situation à cette date.
                LongTermDebt={"USD": [_row(3, (None, "2026-09-30"), filed="2020-11-05")]},
            )
        }
        companies = {_CIK: ("CMP",)}
        (report,) = read_companies(_archive(facts), companies, _TODAY, SourceReport()).quarters
        assert report.published == date(2026, 11, 5)
        assert report.accounts.periods[0].figures == {Figure.NET_INCOME_GROUP: 5}

    @pytest.mark.parametrize("form", ["DEF 14A", "PRER14A", "DEFM14A", "DEF 14C"])
    def test_pay_table_of_the_annual_meeting_is_not_an_account(self, form: str) -> None:
        # Le même jour que le rapport annuel, avec des millions pris pour des milliers.
        parts = [
            _row(value, (start, end), form="10-Q", filed="2025-11-05")
            for value, start, end in (
                (2, "2025-01-01", "2025-03-31"),
                (2, "2025-04-01", "2025-06-30"),
                (3, "2025-07-01", "2025-09-30"),
                (7, "2025-01-01", "2025-09-30"),
            )
        ]
        summer = _row(5, ("2026-07-01", "2026-09-30"), form="10-Q", filed="2026-11-05")
        (report,) = self._quarters(*parts, summer, _row(10), _row(10_000, form=form))
        by_end = {p.end: p.figures[Figure.NET_INCOME_GROUP] for p in report.accounts.periods}
        assert by_end[date(2025, 12, 31)] == 3

    def test_diluted_shares_of_zero_are_an_empty_box(self) -> None:
        summer = ("2026-07-01", "2026-09-30")
        shares = "WeightedAverageNumberOfDilutedSharesOutstanding"
        new = {"form": "10-Q", "filed": "2026-11-05"}
        facts = {
            "us-gaap": _tags(
                NetIncomeLoss={"USD": [_row(5, summer, **new)]},
                **{shares: {"shares": [_row(0, summer, **new)]}},
            )
        }
        companies = {_CIK: ("CMP",)}
        (report,) = read_companies(_archive(facts), companies, _TODAY, SourceReport()).quarters
        assert report.accounts.periods[0].figures == {Figure.NET_INCOME_GROUP: 5}

    def test_company_that_stopped_publishing_is_left_out(self) -> None:
        old = _row(5, ("2026-01-01", "2026-03-31"), form="10-Q", filed="2026-05-05")
        assert self._quarters(old) == []


class TestFiles:
    """Les deux fichiers de la SEC."""

    def test_list_groups_the_tickers_of_a_company(self) -> None:
        content = {
            "fields": ["cik", "name", "ticker", "exchange"],
            "data": [[7, "A", "AA", "NYSE"], [8, "B", "BB", None], [7, "A", "AAB", "NYSE"]],
        }
        assert sec.read_companies(content) == {7: ("AA", "AAB"), 8: ("BB",)}

    @pytest.mark.parametrize("content", [[], {}, {"fields": ["cik"], "data": []}, None])
    def test_unexpected_list_is_refused(self, content: Any) -> None:
        with pytest.raises(ValueError, match="is not in list|illisible"):
            sec.read_companies(content)

    def test_broken_archive_is_refused(self) -> None:
        with pytest.raises(ValueError, match="abîmée"):
            read_companies(io.BytesIO(b"<html>refus</html>"), {}, _TODAY, SourceReport())


class TestMissingReports:
    """Les rapports absents du grand fichier, retrouvés dans le registre des dépôts."""

    _CONTACT = "iris@example.com"
    _LATE = "0000001234-26-000007"
    _PAGE = f"https://www.sec.gov/Archives/edgar/data/1234/000000123426000007/{_LATE}-index.htm"

    def _run(
        self,
        monkeypatch: pytest.MonkeyPatch,
        register: list[str],
        known: set[str] | None = None,
        listing: str = '{"directory": {"item": [{"name": "a.htm"}, {"name": "a_htm.xml"}]}}',
    ) -> tuple[list[CompanyReport], list[str]]:
        """Lance la lecture complète devant une fausse SEC. Rend aussi ce qui a été demandé."""
        asked: list[str] = []

        def download(url: str, host: str, _size: int, contact: str) -> io.BytesIO:
            assert (host, contact) == ("www.sec.gov", self._CONTACT)
            name = url.rsplit("/", 1)[1]
            asked.append(name)
            if name == "master.gz":
                quarter = "|".join(url.split("/")[-3:-1])
                lines = [line for line in register if self._quarter(line) == quarter]
                return io.BytesIO(gzip.compress("\n".join(("CIK|...", *lines)).encode()))
            if name.endswith(".zip"):
                return _archive({"us-gaap": _tags(NetIncomeLoss={"USD": [_row(10)]})})
            if name == "a_htm.xml":
                return io.BytesIO(_FIGURES.encode())
            if name == "index.json":
                if not listing:
                    raise DownloadError("panne")
                return io.BytesIO(listing.encode())
            raise AssertionError(name)

        for module in (american_accounts, sec):
            monkeypatch.setattr(module, "download", download)
        self.report = SourceReport()
        accounts = american_accounts.download_accounts(
            self._CONTACT, {_CIK: ("CMP",)}, _TODAY, known or set(), self.report
        )
        return accounts.years, asked

    @staticmethod
    def _quarter(line: str) -> str:
        year, month, _ = line.split("|")[3].split("-")
        return f"{year}|QTR{(int(month) + 2) // 3}"

    def _line(self, number: str = _LATE, form: str = "20-F", filed: str = "2026-06-10") -> str:
        return f"1234|COMPANY INC|{form}|{filed}|edgar/data/1234/{number}.txt"

    @pytest.mark.parametrize("register", [b"<html>", DAMAGED_GZIP], ids=["page web", "abîmé"])
    def test_a_damaged_register_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, register: bytes
    ) -> None:
        def download(url: str, *_: Any) -> io.BytesIO:
            if url.endswith("master.gz"):
                return io.BytesIO(register)
            return _archive({"us-gaap": _tags(NetIncomeLoss={"USD": [_row(10)]})})

        monkeypatch.setattr(american_accounts, "download", download)
        with pytest.raises(ValueError, match="registre de la SEC illisible"):
            american_accounts.download_accounts(
                self._CONTACT, {_CIK: ("CMP",)}, _TODAY, set(), SourceReport()
            )

    @pytest.mark.parametrize(
        ("today", "latest"), [(date(2027, 1, 4), "2026/QTR4"), (date(2027, 1, 6), "2027/QTR1")]
    )
    def test_the_first_days_of_a_quarter_do_not_ask_for_its_register(
        self, monkeypatch: pytest.MonkeyPatch, today: date, latest: str
    ) -> None:
        asked: list[str] = []

        def download(url: str, *_: Any) -> io.BytesIO:
            asked.append("/".join(url.split("/")[-3:-1]))
            if url.endswith("master.gz"):
                return io.BytesIO(gzip.compress(b""))
            return _archive({"us-gaap": _tags(NetIncomeLoss={"USD": [_row(10)]})})

        monkeypatch.setattr(american_accounts, "download", download)
        american_accounts.download_accounts(
            self._CONTACT, {_CIK: ("CMP",)}, today, set(), SourceReport()
        )
        assert [name for name in asked if "QTR" in name][-1] == latest

    def test_missing_report_is_read_on_its_own(self, monkeypatch: pytest.MonkeyPatch) -> None:
        reports, asked = self._run(monkeypatch, [self._line()])
        assert asked.count("master.gz") == 5
        assert [report.published for report in reports] == [date(2026, 2, 20), date(2026, 6, 10)]
        late = reports[1]
        assert (late.company, late.tickers, late.source) == ("1234", ("CMP",), self._PAGE)
        assert late.accounts.currency == "JPY"
        assert late.accounts.periods[0].figures == {
            Figure.NET_INCOME_GROUP: -300_000_000,
            Figure.EPS_BASIC: -54.7,
            Figure.ASSETS: 15_683_490_000_000,
        }

    @pytest.mark.parametrize(
        "changes",
        [
            {"number": _REPORT},
            {"form": "20-F/A"},
            {"filed": "2026-12-24"},
            {"filed": "2025-10-01"},
            {"number": "../../x"},
        ],
        ids=["déjà dans le fichier", "correction", "trop neuf", "trop vieux", "piège"],
    )
    def test_other_deposits_are_not_downloaded(
        self, monkeypatch: pytest.MonkeyPatch, changes: dict[str, str]
    ) -> None:
        reports, asked = self._run(monkeypatch, [self._line(**changes)])
        assert len(reports) == 1
        assert "index.json" not in asked

    def test_a_quarterly_report_never_gives_annual_accounts(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Il est lu, mais pour ses trimestres : voir `test_american_missing_reports`.
        reports, _ = self._run(monkeypatch, [self._line(form="10-Q")])
        assert [report.published for report in reports] == [date(2026, 2, 20)]
        assert self.report.coverage["read_one_by_one_expected"] == 0

    def test_only_the_latest_report_is_read_and_only_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        older = self._line("0000001234-26-000005", filed="2026-01-15")
        _, asked = self._run(monkeypatch, [self._line(), older])
        assert asked.count("index.json") == 1
        _, asked = self._run(monkeypatch, [self._line(), older], known={self._PAGE})
        assert "index.json" not in asked

    @pytest.mark.parametrize(
        "listing",
        ["", "{}", "[]", '{"directory": {"item": [{"name": "a.htm"}, {"name": "../b_htm.xml"}]}}'],
        ids=["panne", "sans dossier", "autre format", "sans chiffres"],
    )
    def test_unreadable_report_does_not_stop_the_others(
        self, monkeypatch: pytest.MonkeyPatch, listing: str
    ) -> None:
        reports, asked = self._run(monkeypatch, [self._line()], listing=listing)
        assert len(reports) == 1
        assert "a_htm.xml" not in asked


class TestFiscalYears:
    """Reconnaître les exercices parmi toutes les périodes d'un rapport."""

    def test_only_years_that_follow_each_other_are_kept(self) -> None:
        def day(text: str) -> date:
            return date.fromisoformat(text)

        years = [
            (day("2024-12-29"), day("2026-01-03")),
            (day("2023-12-31"), day("2024-12-28")),
        ]
        others = [
            (day("2025-04-01"), day("2026-01-03")),  # neuf mois, même fin
            (day("2025-01-01"), day("2025-06-30")),  # premier semestre
            (day("2020-05-05"), day("2026-01-03")),  # depuis la création
            (day("2021-01-01"), day("2021-12-31")),  # exercice isolé
        ]
        assert consecutive_years([*others, *years]) == years
        assert consecutive_years([]) == []
