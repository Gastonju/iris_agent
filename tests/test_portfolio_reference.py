"""Le moteur face à dix-sept vrais rapports annuels, recalculés sans lui.

Les valeurs attendues partent des chiffres imprimés, avec une arithmétique écrite ici : si le moteur
et ses propres tests se trompaient ensemble, cette comparaison le montrerait.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date
from decimal import Decimal
from functools import cache

import pytest

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.metric import Metric, Status
from modules.portfolio.entities.profile import CompanyRecord
from modules.portfolio.entities.statement import Amount, Measure, StatementHistory
from modules.portfolio.use_cases.build_financial_profile import build_financial_profile
from modules.portfolio.use_cases.derive_amounts import find_amount
from tests._reference_reports import (
    ABSENT,
    EXPLAINED,
    REPORTS,
    Report,
    reference_entries,
    reference_record,
)

_READ_ON = date(2026, 12, 26)
_MILLION = 1_000_000
# Les chiffres imprimés sont arrondis au million, et le bénéfice par action au centime.
_ROUNDING = Decimal("0.005")
_SHOWN = {Status.CALCULATED, Status.ESTIMATED}


@cache
def _record(company: str) -> CompanyRecord:
    return reference_record(company, _READ_ON)


@cache
def _measured(company: str) -> dict[str, Metric]:
    # La période mesurée ici est l'exercice : l'échantillon n'a pas de trimestres.
    profile = build_financial_profile(_record(company), _READ_ON)
    assert profile is not None
    return {metric.definition.id: metric for metric in profile.metrics}


def _price(report: Report) -> Decimal:
    quote = _record(report.company).quote
    assert quote is not None
    return quote.price


def _growth(report: Report, figure: str) -> Decimal:
    return report.value(figure) / report.value(figure, 1) - 1


def _return_on_equity(report: Report) -> Decimal:
    owned = (report.value("common_equity") + report.value("common_equity", 1)) / 2
    return report.value("income") / owned


def _market_cap(report: Report) -> Decimal:
    assert report.shares is not None
    return _price(report) * Decimal(report.shares) * _MILLION


_RECALCULATED: dict[str, Callable[[Report], Decimal]] = {
    "revenue_growth": lambda report: _growth(report, "revenue"),
    "eps_growth": lambda report: _growth(report, "eps"),
    "operating_margin": lambda report: report.value("operating") / report.value("revenue"),
    "net_margin": lambda report: report.value("income") / report.value("revenue"),
    "return_on_equity": _return_on_equity,
    "free_cash_flow": lambda report: (
        (report.value("operating_cash") - report.value("investment")) * _MILLION
    ),
    "market_cap": _market_cap,
    "price_to_earnings": lambda report: _price(report) / report.value("eps"),
    "price_to_book": lambda report: (
        _market_cap(report) / (report.value("common_equity") * _MILLION)
    ),
}
_NEEDED = {"operating_margin": "operating", "free_cash_flow": "operating_cash"}
_PRINTED = {
    "revenue": Figure.REVENUE,
    "operating": Figure.OPERATING_PROFIT,
    "income": Measure.COMMON_INCOME,
    "common_equity": Measure.COMMON_EQUITY,
    "operating_cash": Figure.OPERATING_CASH_FLOW,
    "investment": Measure.CAPITAL_EXPENDITURE,
    "eps": Figure.EPS_DILUTED,
}
_CASES = [
    pytest.param(report, metric, id=f"{report.name}-{metric}")
    for report in REPORTS
    for metric in _RECALCULATED
    if _NEEDED.get(metric, "revenue") in report.figures
]


def _gap(found: Decimal, expected: Decimal) -> Decimal:
    return abs(found - expected) / abs(expected)


@pytest.mark.parametrize("report", REPORTS, ids=lambda report: report.name)
def test_figures_are_the_printed_ones(report: Report) -> None:
    statements = _record(report.company).history.years[:2]
    assert statements[0].end == date.fromisoformat(report.end)
    for figure, wanted in _PRINTED.items():
        if figure not in report.figures:
            continue
        for years_ago, statement in enumerate(statements):
            found = find_amount(statement, wanted)
            if not isinstance(found, Amount):
                names = {figure, "free_cash_flow" if figure == "investment" else figure}
                assert any((report.name, name) in ABSENT for name in names), figure
                continue
            scale = 1 if figure == "eps" else _MILLION
            assert _gap(found.value, report.value(figure, years_ago) * scale) < _ROUNDING, figure


@pytest.mark.parametrize(("report", "metric"), _CASES)
def test_metrics_match_a_calculation_made_without_the_engine(report: Report, metric: str) -> None:
    found = _measured(report.company)[metric]
    case = report.name, metric
    if case in ABSENT:
        assert found.value is None
        assert found.reason is not None
        return
    assert found.value is not None, found.reason
    gap = _gap(found.value, _RECALCULATED[metric](report))
    if case not in EXPLAINED:
        assert gap < _ROUNDING
        return
    largest, _ = EXPLAINED[case]
    # Un écart connu reste sous sa limite, et n'est jamais présenté comme un calcul exact.
    assert _ROUNDING < gap < Decimal(largest)
    assert found.status is Status.ESTIMATED


def test_every_known_gap_is_really_used() -> None:
    checked = {(case.values[0].name, case.values[1]) for case in _CASES}  # type: ignore[attr-defined]
    figures = {(report.name, figure) for report in REPORTS for figure in report.figures}
    assert ABSENT.keys() <= checked | figures
    assert EXPLAINED.keys() <= checked


def test_the_sample_covers_very_different_companies() -> None:
    standards = {reference_entries()[report.company]["entry"]["standard"] for report in REPORTS}
    assert standards == {"us-gaap", "ifrs-full"}
    profiles = [build_financial_profile(_record(r.company), _READ_ON) for r in REPORTS]
    businesses = {profile.company.business for profile in profiles if profile}
    assert businesses >= {
        BusinessType.BANK,
        BusinessType.INSURER,
        BusinessType.REAL_ESTATE,
        BusinessType.MANUFACTURING,
        BusinessType.TECHNOLOGY,
        BusinessType.ENERGY,
    }
    assert any(report.value("income") < 0 for report in REPORTS)
    assert any(report.value("common_equity") < 0 for report in REPORTS)


def test_ratios_printed_by_the_companies_themselves() -> None:
    """Ce que des sociétés impriment déjà calculé, à l'arrondi de leur rapport."""
    printed = {
        ("18230", "operating_margin"): "0.165",
        ("63908", "operating_margin"): "0.461",
        ("93410", "return_on_equity"): "0.073",
        ("104169", "return_on_assets"): "0.082",
        ("19617", "efficiency_ratio"): "0.52",
        ("FR0000120321", "gross_margin"): "0.743",
    }
    for (company, metric), expected in printed.items():
        found = _measured(company)[metric]
        assert found.status in _SHOWN
        assert found.value is not None
        assert round(found.value, len(expected) - 2) == Decimal(expected), (company, metric)


def test_a_company_with_a_single_year_has_no_growth() -> None:
    record = _record(REPORTS[0].company)
    history = StatementHistory(years=record.history.years[:1])
    profile = build_financial_profile(replace(record, history=history), _READ_ON)
    assert profile is not None
    measured = {metric.definition.id: metric for metric in profile.metrics}
    assert measured["revenue_growth"].value is None
    assert measured["net_margin"].value is not None
