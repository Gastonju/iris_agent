"""Règles que le moteur respecte toujours, essayées sur des centaines de comptes tirés au hasard.

Les comptes viennent de Hypothesis, qui cherche exprès les cas pénibles : zéros, pertes, chiffres
absents, montants minuscules ou énormes.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from modules.portfolio.entities.accounting_standard import US_GAAP
from modules.portfolio.entities.anomaly import Outcome
from modules.portfolio.entities.company_accounts import (
    COUNTED_IN_SHARES,
    NEVER_NEGATIVE,
    PER_SHARE,
    Figure,
    FiledAccounts,
)
from modules.portfolio.entities.metric import Category, Metric, Status, Unit
from modules.portfolio.entities.statement import (
    APPROXIMATE,
    Amount,
    Measure,
    StatementHistory,
    StatementKind,
)
from modules.portfolio.use_cases.calculate_metrics import calculate_metric
from modules.portfolio.use_cases.derive_amounts import find_amount
from modules.portfolio.use_cases.detect_anomalies import detect_anomalies
from modules.portfolio.use_cases.interpret_metrics import interpret
from modules.portfolio.use_cases.metric_catalog import CATALOG, definitions_for
from modules.portfolio.use_cases.prepare_statements import prepare_history
from tests._statements import TODAY, filed_years, quoted, replay, valued

_FIGURES = sorted({*US_GAAP.flows, *US_GAAP.balances})
_RESULTS = {Status.CALCULATED, Status.ESTIMATED}
# Un calcul rejoué dans un autre ordre s'arrondit autrement, au vingt-huitième chiffre.
_LAST_DIGITS = Decimal("1e-18")


def _amounts(figure: Figure) -> st.SearchStrategy[float]:
    smallest = 0 if figure in NEVER_NEGATIVE else -(10**12)
    whole = st.integers(smallest, 10**12).map(float)
    return st.one_of(whole, st.sampled_from([0.0, 1.0, 0.5, 1e-3]), st.integers(1, 100).map(float))


_YEAR = st.fixed_dictionaries({}, optional={figure.value: _amounts(figure) for figure in _FIGURES})
_COMPANIES = st.lists(_YEAR, min_size=1, max_size=6)
_thorough = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def _history(years: list[dict[str, float]]) -> StatementHistory:
    return prepare_history(filed_years(*years), None, TODAY)


def _metrics(filed: FiledAccounts) -> list[Metric]:
    statements = prepare_history(filed, None, TODAY).years
    return [
        calculate_metric(definition, statements[0], statements)
        for definition in definitions_for(StatementKind.YEAR)
    ]


def _valued_metrics(years: list[dict[str, float]], price: Decimal) -> list[Metric]:
    statement = valued(quoted(str(price)), filed_years(*years))
    return [
        calculate_metric(definition, statement, (statement,))
        for definition in CATALOG
        if definition.category is Category.VALUATION
    ]


def _close(first: Decimal, second: Decimal) -> bool:
    return abs(first - second) <= _LAST_DIGITS * max(abs(first), abs(second), Decimal(1))


@_thorough
@given(_COMPANIES)
def test_a_result_or_a_reason_but_never_both(years: list[dict[str, float]]) -> None:
    for metric in _metrics(filed_years(*years)):
        assert (metric.value is not None) == (metric.status in _RESULTS)
        assert (metric.reason is None) == (metric.status in _RESULTS)
        assert (metric.status is Status.ESTIMATED) == (
            metric.value is not None and bool(metric.caveats & APPROXIMATE)
        )
        if metric.value is not None:
            assert metric.value.is_finite()
            assert metric.formula
            assert metric.inputs


@_thorough
@given(_COMPANIES)
def test_every_result_is_rebuilt_from_published_figures_only(
    years: list[dict[str, float]],
) -> None:
    published = {
        (Figure(name), 2025 - rank): Decimal(repr(value))
        for rank, figures in enumerate(years)
        for name, value in figures.items()
    }
    for metric in _metrics(filed_years(*years)):
        for amount in metric.inputs:
            for source in amount.sources():
                assert isinstance(source.quantity, Figure)
                assert published[source.quantity, source.end.year] == source.value
        if metric.value is not None:
            assert _close(replay(metric.formula, metric.inputs), metric.value)


@_thorough
@given(_COMPANIES)
def test_a_figure_that_disappears_never_leaves_the_same_result(
    years: list[dict[str, float]],
) -> None:
    for metric in _metrics(filed_years(*years)):
        if metric.value is None:
            continue
        used = {source.quantity for amount in metric.inputs for source in amount.sources()}
        without = [{k: v for k, v in figures.items() if Figure(k) not in used} for figures in years]
        statements = _history(without).years
        again = calculate_metric(metric.definition, statements[0], statements)
        if again.value is not None:
            # Un autre chemin existe peut-être, mais il n'a pas pu se servir des chiffres retirés.
            sources = {s.quantity for amount in again.inputs for s in amount.sources()}
            assert not sources & used


@_thorough
@given(_COMPANIES, st.sampled_from([10, 1_000, 10**6]))
def test_ratios_do_not_depend_on_the_currency_unit(
    years: list[dict[str, float]], factor: int
) -> None:
    def scaled(figures: dict[str, float]) -> dict[str, float]:
        return {
            name: value if Figure(name) in COUNTED_IN_SHARES else value * factor
            for name, value in figures.items()
        }

    larger = _metrics(filed_years(*map(scaled, years)))
    for metric, other in zip(_metrics(filed_years(*years)), larger, strict=True):
        assert (metric.status, metric.reason) == (other.status, other.reason)
        if metric.value is None or other.value is None:
            continue
        expected = metric.value * (factor if metric.definition.unit is Unit.MONEY else 1)
        # Un nombre à virgule multiplié par dix perd son dernier chiffre.
        assert abs(expected - other.value) <= Decimal("1e-9") * max(abs(expected), Decimal(1))


@_thorough
@given(_COMPANIES)
# Un compte à découvert, sans autre chiffre sur la trésorerie, puis avec.
@example([{"cash": -1.0, "noncurrent_debt": 0.0}])
@example([{"cash": -1.0, "cash_and_investments": 0.0, "noncurrent_debt": 0.0}])
def test_accounting_identities_hold(years: list[dict[str, float]]) -> None:
    (statement, *_) = _history(years).years
    found = {quantity: find_amount(statement, quantity) for quantity in Measure}
    values = {quantity: a.value for quantity, a in found.items() if isinstance(a, Amount)}
    raw = {Figure(name): Decimal(repr(value)) for name, value in years[0].items()}
    if Measure.FREE_CASH_FLOW in values:
        flow = raw[Figure.OPERATING_CASH_FLOW]
        assert values[Measure.FREE_CASH_FLOW] == flow - values[Measure.CAPITAL_EXPENDITURE]
    if Measure.EBITDA in values:
        gap = values[Measure.EBITDA] - raw[Figure.OPERATING_PROFIT]
        assert gap == raw[Figure.DEPRECIATION_AMORTIZATION]
    if Measure.NET_DEBT in values:
        treasury = raw[Figure.CASH] + raw.get(Figure.SHORT_TERM_INVESTMENTS, Decimal(0))
        if Figure.SHORT_TERM_INVESTMENTS not in raw:
            # Un seul chiffre pour les deux ne vaut que s'il comprend toute la trésorerie.
            treasury = max(treasury, raw.get(Figure.CASH_AND_INVESTMENTS, treasury))
        assert values[Measure.NET_DEBT] == values[Measure.TOTAL_DEBT] - treasury
    if Measure.INVESTED_CAPITAL in values:
        owed = values[Measure.NET_DEBT_WITH_LEASES]
        assert values[Measure.INVESTED_CAPITAL] == values[Measure.TOTAL_EQUITY] + owed


@_thorough
@given(_COMPANIES)
def test_dupont_always_gives_the_return_on_equity(years: list[dict[str, float]]) -> None:
    values = {metric.definition.id: metric.value for metric in _metrics(filed_years(*years))}
    names = ("net_margin", "asset_turnover", "equity_multiplier")
    factors = [value for name in names if (value := values[name]) is not None]
    whole = values["return_on_equity"]
    if len(factors) == len(names):
        assert whole is not None
        assert _close(factors[0] * factors[1] * factors[2], whole)


@_thorough
@given(_COMPANIES, st.decimals("0.01", 10_000, places=2))
def test_a_valuation_is_rebuilt_from_a_price_and_published_figures(
    years: list[dict[str, float]], price: Decimal
) -> None:
    for metric in _valued_metrics(years, price):
        assert (metric.value is None) == (metric.reason is not None)
        if metric.value is None:
            continue
        assert metric.value.is_finite()
        assert _close(replay(metric.formula, metric.inputs), metric.value)
        sources = [source for amount in metric.inputs for source in amount.sources()]
        assert all(isinstance(s.quantity, Figure) or s.value == price for s in sources)
        assert {s.end for s in sources if s.quantity is Measure.PRICE} == {date(2026, 12, 24)}
        # Un multiple n'a de sens que positif ; seul un rendement peut être négatif.
        if metric.definition.unit is not Unit.PERCENT and metric.definition.id != (
            "enterprise_value"
        ):
            assert metric.value >= 0


@_thorough
@given(_COMPANIES)
def test_every_finding_comes_with_its_evidence(years: list[dict[str, float]]) -> None:
    statements = _history(years).years
    for check in detect_anomalies(statements):
        assert (check.outcome is Outcome.NOT_CHECKED) == (check.reason is not None)
        assert (check.outcome is Outcome.FOUND) == (check.gap is not None)
        if check.gap is not None:
            assert check.gap.is_finite()
            assert check.gap >= check.rule.levels[0]
            assert check.severity and check.compared_to
            assert check.evidence and all(m.value is not None for m in check.evidence)
    for insight in interpret(statements):
        assert insight.current.value != insight.previous.value
        assert "nan" not in insight.observation.lower()
        assert insight.evidence == insight.current.inputs + insight.previous.inputs


def test_per_share_figures_are_the_only_ones_with_a_compound_unit() -> None:
    (statement,) = _history([{figure.value: 1.0 for figure in _FIGURES}]).years
    units = {figure: amount.unit for figure, amount in statement.amounts.items()}
    assert {figure for figure, unit in units.items() if unit == "USD/shares"} == PER_SHARE
    assert {figure for figure, unit in units.items() if unit == "shares"} == COUNTED_IN_SHARES
    assert len({definition.id for definition in CATALOG}) == len(CATALOG)
