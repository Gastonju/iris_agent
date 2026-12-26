"""Tests des métiers : les reconnaître, les mesurer, dire ce qui ne se calcule pas."""

from __future__ import annotations

from decimal import Decimal

import pytest

from modules.portfolio.adapters.published_companies import (
    CompanyOrigin,
    UnreadableCompanies,
    read_origins,
    read_share_kinds,
)
from modules.portfolio.entities.accounting_standard import IFRS, US_GAAP
from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.metric import Metric, Status, Unit
from modules.portfolio.entities.quote import ShareKind
from modules.portfolio.entities.statement import Measure, Reason, Statement
from modules.portfolio.use_cases.calculate_metrics import calculate_metric
from modules.portfolio.use_cases.derive_amounts import find_amount
from modules.portfolio.use_cases.identify_business import identify_business
from modules.portfolio.use_cases.measure_company import describe_company, measure_company
from modules.portfolio.use_cases.metric_catalog import CATALOG
from modules.portfolio.use_cases.prepare_statements import prepare_history
from modules.portfolio.use_cases.sector_catalog import SECTOR_PROFILES, sector_profile
from modules.portfolio.use_cases.value_statement import value_statement
from tests._statements import TODAY, filed_quarters, filed_years, quoted

# Une banque : son argent rentre en intérêts, et elle ne dit pas ce qu'elle doit payer dans l'année.
_BANK = {
    "assets": 10_000.0,
    "equity_group": 1_000.0,
    "interest_revenue": 600.0,
    "net_interest_income": 300.0,
    "noninterest_income": 100.0,
    "noninterest_expense": 240.0,
    "loans": 6_000.0,
    "deposits": 8_000.0,
    "nonaccrual_loans": 30.0,
}
_BANK_BEFORE = {"assets": 9_000.0, "equity_group": 900.0}
_INSURER = {"assets": 5_000.0, "premiums_earned": 1_000.0, "claims": 700.0, "revenue": 1_100.0}
_SHOP = {
    "assets": 1_000.0,
    "current_assets": 500.0,
    "revenue": 2_000.0,
    "cost_of_revenue": 1_200.0,
    "inventory": 220.0,
    "receivables": 60.0,
    "research_development": 100.0,
    "stock_compensation": 40.0,
}
_SHOP_BEFORE = {"assets": 900.0, "inventory": 180.0, "receivables": 40.0}

_BANK_CODE, _INSURER_CODE, _BROKER_CODE, _LANDLORD_CODE = "6021", "6331", "6211", "6798"


def _statement(*years: dict[str, float], standard: str = US_GAAP.name) -> Statement:
    currency = "EUR" if standard == IFRS.name else "USD"
    filed = filed_years(*years, standard=standard, currency=currency)
    return prepare_history(filed, None, TODAY).years[0]


def _measured(metric: str, business: BusinessType, *years: dict[str, float]) -> Metric:
    definition = next(definition for definition in CATALOG if definition.id == metric)
    statement = _statement(*years)
    return calculate_metric(definition, statement, (statement,), business)


class TestBusiness:
    @pytest.mark.parametrize(
        ("sic", "expected"),
        [
            ("1311", BusinessType.ENERGY),
            ("2911", BusinessType.ENERGY),
            ("4922", BusinessType.ENERGY),
            ("3571", BusinessType.TECHNOLOGY),
            ("3674", BusinessType.TECHNOLOGY),
            ("7372", BusinessType.TECHNOLOGY),
            ("2834", BusinessType.MANUFACTURING),
            ("3711", BusinessType.MANUFACTURING),
            ("5331", BusinessType.RETAIL),
            ("5812", BusinessType.RETAIL),
            ("6331", BusinessType.INSURER),
            ("6512", BusinessType.REAL_ESTATE),
            ("6798", BusinessType.REAL_ESTATE),
            ("6411", BusinessType.OTHER),
            ("6770", BusinessType.OTHER),
            ("6794", BusinessType.OTHER),
            ("4512", BusinessType.OTHER),
            ("", BusinessType.UNKNOWN),
            ("n/a", BusinessType.UNKNOWN),
        ],
    )
    def test_code_of_the_american_regulator(self, sic: str, expected: BusinessType) -> None:
        assert identify_business(_statement({"assets": 100.0}), sic) is expected

    def test_a_bank_and_a_broker_are_told_apart_by_their_code(self) -> None:
        assert identify_business(_statement(_BANK), _BANK_CODE) is BusinessType.BANK
        assert (
            identify_business(_statement({"assets": 100.0}), _BROKER_CODE) is BusinessType.FINANCE
        )

    def test_a_french_bank_has_no_code_but_lives_on_interest(self) -> None:
        accounts = {"assets": 10_000.0, "interest_revenue": 400.0, "revenue": 500.0}
        assert identify_business(_statement(accounts, standard=IFRS.name)) is BusinessType.BANK

    def test_an_american_lender_without_deposits_is_not_a_bank(self) -> None:
        without = {name: value for name, value in _BANK.items() if name != "deposits"}
        assert identify_business(_statement(without)) is BusinessType.FINANCE
        assert identify_business(_statement(_BANK)) is BusinessType.BANK

    def test_an_insurer_without_code_earns_premiums(self) -> None:
        assert identify_business(_statement(_INSURER)) is BusinessType.INSURER

    def test_a_group_with_a_small_insurance_arm_is_not_an_insurer(self) -> None:
        """Un industriel range son bilan entre court et long terme ; un assureur, jamais."""
        mixed = _INSURER | {"current_assets": 900.0}
        assert identify_business(_statement(mixed)) is BusinessType.UNKNOWN

    def test_interest_on_spare_cash_does_not_make_a_bank(self) -> None:
        cash_rich = {"assets": 10_000.0, "interest_revenue": 400.0, "revenue": 5_000.0}
        assert identify_business(_statement(cash_rich)) is BusinessType.UNKNOWN

    def test_a_bank_code_contradicted_by_the_balance_sheet_is_not_trusted(self) -> None:
        old_code = _SHOP
        assert identify_business(_statement(old_code), _BANK_CODE) is BusinessType.UNKNOWN

    def test_a_broker_with_deposits_that_lives_on_interest_is_a_bank(self) -> None:
        assert identify_business(_statement(_BANK), _BROKER_CODE) is BusinessType.BANK

    def test_a_finance_code_on_an_ordinary_balance_sheet(self) -> None:
        assert identify_business(_statement(_SHOP), _BROKER_CODE) is BusinessType.OTHER

    def test_a_landlord_who_only_lends_owns_no_building(self) -> None:
        lender = {"assets": 10_000.0, "interest_revenue": 600.0}
        assert identify_business(_statement(lender), _LANDLORD_CODE) is BusinessType.FINANCE
        owner = {"assets": 10_000.0, "interest_revenue": 20.0, "revenue": 900.0}
        assert identify_business(_statement(owner), _LANDLORD_CODE) is BusinessType.REAL_ESTATE


class TestSectorMetrics:
    @pytest.mark.parametrize(
        ("metric", "business", "years", "expected"),
        [
            ("efficiency_ratio", BusinessType.BANK, (_BANK,), "0.6"),
            ("loans_to_deposits", BusinessType.BANK, (_BANK,), "0.75"),
            ("nonaccrual_loans_ratio", BusinessType.BANK, (_BANK,), "0.005"),
            ("loss_ratio", BusinessType.INSURER, (_INSURER,), "0.7"),
            ("inventory_turnover", BusinessType.RETAIL, (_SHOP, _SHOP_BEFORE), "6"),
            ("receivables_turnover", BusinessType.RETAIL, (_SHOP, _SHOP_BEFORE), "40"),
            ("research_intensity", BusinessType.TECHNOLOGY, (_SHOP,), "0.05"),
            ("stock_compensation_ratio", BusinessType.TECHNOLOGY, (_SHOP,), "0.02"),
        ],
    )
    def test_formula(
        self,
        metric: str,
        business: BusinessType,
        years: tuple[dict[str, float], ...],
        expected: str,
    ) -> None:
        assert _measured(metric, business, *years).value == Decimal(expected)

    def test_interest_margin_uses_the_average_balance_sheet(self) -> None:
        found = _measured("net_interest_income_to_assets", BusinessType.BANK, _BANK, _BANK_BEFORE)
        assert found.value == Decimal(300) / Decimal(9_500)

    @pytest.mark.parametrize(
        ("metric", "missing"),
        [
            ("efficiency_ratio", "noninterest_income"),
            ("loans_to_deposits", "deposits"),
            ("nonaccrual_loans_ratio", "nonaccrual_loans"),
        ],
    )
    def test_a_missing_figure_is_named(self, metric: str, missing: str) -> None:
        without = {name: value for name, value in _BANK.items() if name != missing}
        found = _measured(metric, BusinessType.BANK, without)
        assert (found.value, found.reason) == (None, Reason.MISSING_FIGURE)
        assert missing in found.missing

    @pytest.mark.parametrize(
        ("metric", "business"),
        [
            ("efficiency_ratio", BusinessType.RETAIL),
            ("loans_to_deposits", BusinessType.FINANCE),
            ("nonaccrual_loans_ratio", BusinessType.INSURER),
            ("loss_ratio", BusinessType.BANK),
            ("inventory_turnover", BusinessType.BANK),
            ("research_intensity", BusinessType.INSURER),
            ("current_ratio", BusinessType.FINANCE),
        ],
    )
    def test_other_businesses_are_left_out(self, metric: str, business: BusinessType) -> None:
        everything = _BANK | _INSURER | _SHOP
        assert _measured(metric, business, everything).status is Status.NOT_APPLICABLE

    def test_banking_income_adds_two_published_lines(self) -> None:
        found = find_amount(_statement(_BANK), Measure.BANKING_INCOME)
        assert found.value == 400  # type: ignore[union-attr]
        assert [part.quantity for part in found.parts] == [  # type: ignore[union-attr]
            "net_interest_income",
            "noninterest_income",
        ]


class TestSectorProfiles:
    @pytest.mark.parametrize("business", list(BusinessType))
    def test_a_profile_only_names_metrics_that_apply(self, business: BusinessType) -> None:
        catalog = {definition.id: definition for definition in CATALOG}
        for metric in sector_profile(business).metrics:
            assert business in catalog[metric].businesses, metric

    def test_a_missing_indicator_is_never_calculated_elsewhere(self) -> None:
        calculated = {definition.id for definition in CATALOG}
        for profile in SECTOR_PROFILES.values():
            for each in profile.missing:
                assert each.id not in calculated
                assert each.name and each.why

    def test_each_business_of_the_specification_has_its_profile(self) -> None:
        assert set(SECTOR_PROFILES) == set(BusinessType) - {
            BusinessType.OTHER,
            BusinessType.UNKNOWN,
        }


class TestMeasureCompany:
    def test_every_metric_of_a_year_is_there(self) -> None:
        found = measure_company(_statement(_SHOP), business=BusinessType.RETAIL)
        assert found.keys() == {d.id for d in CATALOG if _statement(_SHOP).kind in d.kinds}
        assert found["efficiency_ratio"].status is Status.NOT_APPLICABLE

    def test_a_quarter_has_fewer_metrics(self) -> None:
        quarter = prepare_history(None, filed_quarters(_SHOP), TODAY).quarters[0]
        assert "inventory_turnover" not in measure_company(quarter)

    def test_a_price_older_than_the_last_accounts_goes_with_the_accounts_before(self) -> None:
        """Seuls les multiples suivent l'ancienne période ; les autres gardent les comptes neufs."""
        accounts = {"revenue": 100.0, "equity_group": 50.0, "net_income_group": 10.0}
        shares = {"shares_outstanding": 10.0, "diluted_shares": 10.0, "eps_diluted": 1.0}
        history = prepare_history(
            filed_years(accounts | {"net_income_group": 20.0}, accounts | shares), None, TODAY
        )
        recent, before = history.years
        valued = value_statement(before, quoted("20"), TODAY, None, history.years)
        found = measure_company(recent, history.years, valued=valued)
        assert found["net_margin"].value == Decimal("0.2")
        assert found["price_to_sales"].value == Decimal(2)

    @pytest.mark.parametrize(
        ("accounts", "sic", "size"),
        [(_BANK, _BANK_CODE, 10_000), (_INSURER, _INSURER_CODE, 5_000), (_SHOP, "5331", 2_000)],
    )
    def test_size_is_what_counts_in_that_business(
        self, accounts: dict[str, float], sic: str, size: int
    ) -> None:
        assert describe_company("1", "Société", _statement(accounts), sic).size == size

    def test_a_company_without_sales_has_no_size(self) -> None:
        assert describe_company("1", "Société", _statement({"assets": 5.0})).size is None


class TestPublishedCompanies:
    def test_origins(self) -> None:
        rows = [
            {"company": "320193", "sic": "3571", "country": "US", "filed": "2026-10-30"},
            {"company": "1287750", "sic": "", "country": "US", "filed": "2026-10-28"},
        ]
        assert read_origins(rows) == {
            "320193": CompanyOrigin("3571", "US"),
            "1287750": CompanyOrigin("", "US"),
        }

    def test_share_kinds(self) -> None:
        rows = [{"ticker": "AAPL", "kind": "share", "last_seen": "2026-12-14"}]
        assert read_share_kinds(rows) == {"AAPL": ShareKind.SHARE}

    @pytest.mark.parametrize("row", [{"company": "1", "sic": "1"}, {"sic": "1", "country": "US"}])
    def test_a_damaged_company_file_is_refused(self, row: dict[str, str]) -> None:
        with pytest.raises(UnreadableCompanies):
            read_origins([row])

    @pytest.mark.parametrize("row", [{"ticker": "A"}, {"ticker": "A", "kind": "bond"}])
    def test_a_damaged_title_file_is_refused(self, row: dict[str, str]) -> None:
        with pytest.raises(UnreadableCompanies):
            read_share_kinds([row])

    @pytest.mark.parametrize(
        ("kind", "country", "expected"),
        [
            (ShareKind.SHARE, "NL", True),
            (ShareKind.UNCLEAR, "US", True),
            (ShareKind.UNCLEAR, "CA", True),
            (ShareKind.UNCLEAR, "TW", False),
            (ShareKind.UNCLEAR, "", False),
            (ShareKind.CERTIFICATE, "US", False),
        ],
    )
    def test_one_title_is_one_share(self, kind: ShareKind, country: str, expected: bool) -> None:
        assert kind.is_one_share(country) is expected


def test_sector_metrics_are_never_plain_amounts() -> None:
    """Un montant ne se compare pas d'une société à l'autre."""
    names = {metric for profile in SECTOR_PROFILES.values() for metric in profile.metrics}
    amounts = {d.id for d in CATALOG if d.id in names and d.unit is Unit.MONEY}
    assert amounts == {"working_capital", "free_cash_flow", "net_debt"}
