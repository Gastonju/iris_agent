"""La fiche d'une société : complète, honnête, et refaisable à partir d'elle seule."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.adapters.profile_export import export_profile
from modules.portfolio.entities.company_accounts import Filing, Rejection
from modules.portfolio.entities.metric import ENGINE_VERSION
from modules.portfolio.entities.profile import CompanyRecord, FinancialProfile
from modules.portfolio.entities.wording import REJECTIONS
from modules.portfolio.use_cases.build_financial_profile import build_financial_profile
from modules.portfolio.use_cases.prepare_statements import prepare_history
from tests._reference_reports import REPORTS, reference_record
from tests._statements import TODAY, evaluate, filed_quarters, filed_years, quoted

_SECTIONS = [
    "company_overview",
    "financial_statements",
    "profitability",
    "growth",
    "liquidity",
    "solvency",
    "cash_flow",
    "valuation",
    "historical_trends",
    "financial_insights",
    "data_quality",
]
_CATEGORIES = _SECTIONS[2:8]
_SHOP = {
    "revenue": 1_000.0,
    "operating_profit": 100.0,
    "net_income_group": 60.0,
    "eps_diluted": 0.6,
    "diluted_shares": 100.0,
    "shares_outstanding": 100.0,
    "assets": 800.0,
    "liabilities": 500.0,
    "equity": 300.0,
    "equity_group": 300.0,
    "operating_cash_flow": 90.0,
    "capex": 30.0,
}
_QUARTER = {"revenue": 250.0, "operating_profit": 25.0, "net_income_group": 15.0, "assets": 800.0}
_RETAIL = "5331"


def _record(**changes: Any) -> CompanyRecord:
    history = prepare_history(filed_years(*[_SHOP] * 4), None, TODAY)
    return replace(CompanyRecord("1", "Magasin", history, _RETAIL, quoted()), **changes)


def _profile(record: CompanyRecord | None = None, **changes: Any) -> FinancialProfile:
    profile = build_financial_profile(record or _record(**changes), TODAY)
    assert profile is not None
    return profile


def _metrics(exported: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["id"]: row for name in _CATEGORIES for row in exported[name]["metrics"]}


def _reference(company: str, day: date = TODAY) -> dict[str, Any]:
    profile = build_financial_profile(reference_record(company, day), day)
    assert profile is not None
    return export_profile(profile)


def _amounts(value: Any) -> Iterator[dict[str, Any]]:
    """Tous les montants du document, à toute profondeur."""
    if isinstance(value, list):
        for each in value:
            yield from _amounts(each)
    if isinstance(value, dict):
        if "nature" in value:
            yield value
        for each in value.values():
            yield from _amounts(each)


def _replay(row: dict[str, Any]) -> Decimal:
    """Refait un montant ou un indicateur avec ce que le document contient, et rien d'autre."""
    if not row.get("inputs"):
        return Decimal(row["value"])
    return evaluate(row["formula"], [_replay(each) for each in row["inputs"]])


class TestDocument:
    """Onze parties, faites de textes et d'entiers."""

    def test_eleven_sections_in_order(self) -> None:
        exported = export_profile(_profile())
        assert [name for name in exported if name in _SECTIONS] == _SECTIONS
        assert exported["engine_version"] == ENGINE_VERSION
        assert exported["calculated_on"] == TODAY.isoformat()
        assert "pas un conseiller financier" in exported["disclaimer"]

    def test_json_keeps_everything(self) -> None:
        exported = _reference("320193")
        text = json.dumps(exported, ensure_ascii=False, allow_nan=False)
        assert json.loads(text, parse_float=pytest.fail) == exported
        assert "E+" not in text

    def test_every_metric_is_there_with_or_without_a_value(self) -> None:
        for row in _metrics(export_profile(_profile())).values():
            assert (row["value"] is None) == (row["reason"] is not None)
            assert (row["value"] is None) == (row["confidence"] is None)
            assert (row["reason_text"] is None) == (row["reason"] is None)
            assert row["definition"]
            assert row["limits"]

    def test_a_missing_figure_is_never_zero(self) -> None:
        exported = export_profile(_profile())
        margin = _metrics(exported)["gross_margin"]
        assert (margin["value"], margin["status"]) == (None, "unavailable")
        assert [each["id"] for each in margin["missing"]] == ["gross_profit"]
        blocked = {row["id"]: row["blocks"] for row in exported["data_quality"]["missing_figures"]}
        assert "gross_margin" in blocked["gross_profit"]

    def test_the_same_calculation_gives_the_same_document(self) -> None:
        """L'ordre d'un ensemble change à chaque lancement de Python, pas celui de la fiche."""
        code = (
            "import json; from tests.test_portfolio_profile import _reference;"
            "print(json.dumps(_reference('63908')))"
        )
        root = Path(__file__).parents[1]
        found = {
            subprocess.run(
                [sys.executable, "-c", code],
                cwd=root,
                env={**os.environ, "PYTHONHASHSEED": seed},
                capture_output=True,
                check=True,
                timeout=60,
            ).stdout
            for seed in ("1", "2")
        }
        assert len(found) == 1

    def test_no_order_to_buy_or_sell(self) -> None:
        for report in REPORTS:
            exported = _reference(report.company)
            text = json.dumps(
                [exported["financial_insights"], exported["data_quality"]], ensure_ascii=False
            ).lower()
            for word in ("achète", "acheter l", "vends", "vendre l", "sous-évalué", "surévalué"):
                assert word not in text


class TestEvidence:
    """Un résultat se refait à partir de la fiche seule, jusqu'aux chiffres publiés."""

    @pytest.mark.parametrize("report", REPORTS, ids=lambda report: report.name)
    def test_every_result_is_replayed_from_the_document(self, report: Any) -> None:
        exported = _reference(report.company)
        shown = [row for row in _metrics(exported).values() if row["value"] is not None]
        assert len(shown) > 10
        for row in shown:
            found, expected = _replay(row), Decimal(row["value"])
            assert abs(found - expected) <= abs(expected) * Decimal("1e-20"), row["id"]

    def test_every_published_amount_names_its_report(self) -> None:
        found = list(_amounts(_reference("104169")))
        assert len(found) > 100
        for amount in found:
            if "inputs" in amount:
                assert amount["nature"] == "derived"
                assert amount["formula"]
            else:
                assert amount["tag"]
                assert date.fromisoformat(amount["published"]) <= TODAY
                assert amount["source"]

    def test_a_subtracted_quarter_is_not_called_reported(self) -> None:
        filed = filed_quarters(_QUARTER, _QUARTER)
        period = filed.accounts.periods[0]
        origins = {
            figure: replace(
                origin,
                whole=(date(2026, 1, 1), period.end),
                part=(date(2026, 1, 1), date(2026, 7, 1)),
            )
            for figure, origin in period.origins.items()
        }
        accounts = replace(
            filed.accounts, periods=(replace(period, origins=origins), filed.accounts.periods[1])
        )
        history = prepare_history(filed_years(_SHOP), replace(filed, accounts=accounts), TODAY)
        latest, before = export_profile(_profile(history=history))["financial_statements"][
            "quarters"
        ]
        assert {row["nature"] for row in latest["figures"]} == {"derived"}
        assert latest["figures"][0]["subtraction"]["minus"] == ["2026-01-01", "2026-07-01"]
        assert {row["nature"] for row in before["figures"]} == {"reported"}

    def test_a_refused_figure_says_why(self) -> None:
        assert REJECTIONS.keys() == set(Rejection)
        filed = filed_years(_SHOP, rejected=("cost_of_revenue",))
        history = prepare_history(filed, None, TODAY)
        exported = export_profile(_profile(history=history))
        (refused,) = exported["financial_statements"]["years"][0]["rejected"]
        assert refused["id"] == "cost_of_revenue"
        assert refused["reason_text"] == REJECTIONS[Rejection.SELF_CONTRADICTED]


class TestTime:
    """Une fiche à une date ne connaît rien de ce qui est sorti après."""

    def test_no_accounts_no_profile(self) -> None:
        empty = _record(history=prepare_history(filed_years(_SHOP), None, date(2026, 1, 15)))
        assert build_financial_profile(empty, date(2026, 1, 15)) is None

    def test_the_accounts_of_that_day(self) -> None:
        filed = filed_years(_SHOP, {**_SHOP, "revenue": 900.0}, _SHOP)
        latest, *older = filed.accounts.periods
        early = Filing(date(2025, 2, 20), "https://example.com/2024")
        periods = (latest, *(replace(period, filing=early) for period in older))
        filed = replace(filed, accounts=replace(filed.accounts, periods=periods))
        day = date(2025, 12, 1)
        record = _record(history=prepare_history(filed, None, day), quote=quoted())
        profile = build_financial_profile(record, day)
        assert profile is not None
        exported = export_profile(profile)
        dates = exported["data_quality"]["dates"]
        assert (dates["period_end"], dates["published"]) == ("2024-12-31", "2025-02-20")
        # Le cours de décembre 2026 n'existe pas encore non plus.
        assert _metrics(exported)["market_cap"]["reason"] == "no_price"
        assert exported["company_overview"]["price"] is None
        assert dates["price"] is None

    def test_a_price_older_than_the_accounts_uses_the_accounts_before(self) -> None:
        filed = filed_years({**_SHOP, "eps_diluted": 0.5}, _SHOP)
        latest, before = filed.accounts.periods
        early = Filing(date(2025, 2, 20), "https://example.com/2024")
        periods = (latest, replace(before, filing=early))
        filed = replace(filed, accounts=replace(filed.accounts, periods=periods))
        history = prepare_history(filed, None, TODAY)
        quote = quoted("12", day=date(2026, 1, 5))
        found = _metrics(export_profile(_profile(history=history, quote=quote)))
        assert found["price_to_earnings"]["value"] == "20"
        assert found["price_to_earnings"]["end"] == "2024-12-31"
        assert found["net_margin"]["end"] == "2025-12-31"

    def test_yearly_metrics_stay_on_the_fiscal_year(self) -> None:
        history = prepare_history(filed_years(*[_SHOP] * 4), filed_quarters(*[_QUARTER] * 5), TODAY)
        exported = export_profile(_profile(history=history))
        assert exported["company_overview"]["period"]["kind"] == "trailing_year"
        found = _metrics(exported)
        assert found["net_margin"]["end"] == "2026-09-30"
        assert found["revenue_growth_3y"]["end"] == "2025-12-31"
        assert exported["profitability"]["latest_quarter"]
        assert _metrics(export_profile(_profile()))["revenue_growth_3y"]["value"] == "0"

    def test_a_newer_quarter_that_could_not_be_used_is_said(self) -> None:
        """Tesla : ses trimestres de 2026 sont connus, mais pas le dernier de 2025."""
        years = filed_years(*[_SHOP] * 2)
        quarters = filed_quarters(*[_QUARTER] * 5)
        whole = export_profile(_profile(history=prepare_history(years, quarters, TODAY)))
        assert whole["data_quality"]["dates"]["newer_period_end"] is None
        periods = quarters.accounts.periods
        holed = replace(quarters, accounts=replace(quarters.accounts, periods=periods[:2]))
        late = export_profile(_profile(history=prepare_history(years, holed, TODAY)))
        assert late["company_overview"]["period"]["end"] == "2025-12-31"
        assert late["data_quality"]["dates"]["newer_period_end"] == "2026-09-30"

    def test_the_same_balance_sheet_is_commented_once(self) -> None:
        richer = {"assets": 800.0, "liabilities": 400.0, "current_assets": 300.0}
        before = {"assets": 800.0, "liabilities": 400.0, "current_assets": 200.0}
        rows = [
            {**_QUARTER, **(richer if rank < 4 else before), "current_liabilities": 100.0}
            for rank in range(8)
        ]
        history = prepare_history(None, filed_quarters(*rows), TODAY)
        exported = export_profile(_profile(history=history))["financial_insights"]
        found = [row["metric"] for row in exported["observations"]]
        assert found.count("current_ratio") == 1


class TestPeers:
    """La société parmi ses semblables."""

    def test_none_given_none_shown(self) -> None:
        assert export_profile(_profile())["financial_insights"]["peers"] is None

    def test_only_the_same_activity_and_never_itself(self) -> None:
        record = _record()
        others = [
            record,
            *(_record(company=str(n), name=f"Magasin {n}") for n in range(2, 6)),
            _record(company="9", name="Usine", sic="3711"),
            _record(company="10", name="Vide", history=prepare_history(None, None, TODAY)),
        ]
        profile = build_financial_profile(record, TODAY, others)
        assert profile is not None
        peers = export_profile(profile)["financial_insights"]["peers"]
        assert {row["company"] for row in peers["companies"]} == {"2", "3", "4", "5"}
        margins = next(row for row in peers["metrics"] if row["id"] == "net_margin")
        assert margins["value"] == margins["peers"]["median"] == "0.06"
        multiples = next(row for row in peers["metrics"] if row["id"] == "price_to_earnings")
        assert multiples["peers"]["count"] == 4
