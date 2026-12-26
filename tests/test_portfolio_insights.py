"""Tests des anomalies, des tendances et des constats : règles, seuils, prudence des mots."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal

import pytest

from modules.portfolio.entities.accounting_standard import IFRS
from modules.portfolio.entities.anomaly import (
    AnomalyCheck,
    GrowsFaster,
    KeepsBelow,
    Outcome,
    Severity,
)
from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.insight import Direction, Insight, Trend
from modules.portfolio.entities.metric import Confidence
from modules.portfolio.entities.statement import Reason, Statement
from modules.portfolio.entities.wording import READINGS
from modules.portfolio.use_cases.anomaly_catalog import ANOMALIES
from modules.portfolio.use_cases.detect_anomalies import detect_anomalies
from modules.portfolio.use_cases.find_trends import find_trend
from modules.portfolio.use_cases.interpret_metrics import interpret
from modules.portfolio.use_cases.metric_catalog import CATALOG
from modules.portfolio.use_cases.prepare_statements import prepare_history
from tests._statements import TODAY, filed_quarters, filed_years, replay

# Rien ne bouge entre les deux exercices : aucune règle ne doit se déclencher.
_CALM = {
    "revenue": 1_000.0,
    "operating_profit": 200.0,
    "depreciation_amortization": 50.0,
    "net_income_group": 100.0,
    "eps_diluted": 1.0,
    "operating_cash_flow": 150.0,
    "capex": 50.0,
    "assets": 2_000.0,
    "equity_group": 800.0,
    "cash": 90.0,
    "goodwill": 400.0,
    "receivables": 100.0,
    "inventory": 100.0,
    "debt": 600.0,
}


def _years(*years: Mapping[str, float]) -> tuple[Statement, ...]:
    return prepare_history(filed_years(*years), None, TODAY).years


def _checks(**changes: float) -> dict[str, AnomalyCheck]:
    """Vérifications d'une société calme, dont seuls les chiffres de 2025 donnés ont changé."""
    found = detect_anomalies(_years({**_CALM, **changes}, _CALM))
    return {check.rule.id: check for check in found}


class TestAnomalies:
    """Chaque règle se déclenche seule, au bon seuil, avec ses preuves."""

    def test_a_quiet_year(self) -> None:
        assert {check.outcome for check in _checks().values()} == {Outcome.CLEAR}
        assert len(_checks()) == len(
            [rule for rule in ANOMALIES if rule.id != ("margin_keeps_falling")]
        )

    @pytest.mark.parametrize(
        ("rule", "changes", "gap", "severity"),
        [
            # 1 000 de ventes et 20 % de marge, puis 1 100 et 18 %.
            ("revenue_up_margin_down", {"revenue": 1_100.0, "operating_profit": 198.0}, "0.02", 0),
            ("revenue_up_margin_down", {"revenue": 1_100.0, "operating_profit": 176.0}, "0.04", 1),
            ("revenue_up_margin_down", {"revenue": 1_100.0, "operating_profit": 110.0}, "0.1", 2),
            (
                "income_up_cash_down",
                {"net_income_group": 110.0, "eps_diluted": 1.1, "operating_cash_flow": 120.0},
                "0.2",
                0,
            ),
            ("debt_faster_than_ebitda", {"debt": 780.0}, "0.3", 1),
            ("goodwill_faster_than_assets", {"goodwill": 640.0}, "0.6", 2),
            ("receivables_faster_than_revenue", {"receivables": 110.0}, "0.1", 0),
            ("inventory_faster_than_revenue", {"inventory": 125.0}, "0.25", 1),
            ("eps_differs_from_income", {"eps_diluted": 1.06}, "0.06", 0),
        ],
    )
    def test_found(self, rule: str, changes: dict[str, float], gap: str, severity: int) -> None:
        checks = _checks(**changes)
        assert {name for name, c in checks.items() if c.outcome is Outcome.FOUND} == {rule}
        check = checks[rule]
        assert check.gap == Decimal(gap)
        assert check.severity is list(Severity)[severity]
        assert (check.end, check.compared_to) == (date(2025, 12, 31), date(2024, 12, 31))
        assert check.confidence in {Confidence.HIGH, Confidence.MEDIUM}
        for metric in check.evidence:
            assert metric.value is not None
            assert abs(replay(metric.formula, metric.inputs) - metric.value) < Decimal("1e-20")

    @pytest.mark.parametrize(
        ("rule", "changes"),
        [
            ("revenue_up_margin_down", {"revenue": 1_100.0, "operating_profit": 210.0}),
            ("receivables_faster_than_revenue", {"receivables": 109.0}),
            # Les ventes baissent plus que les créances : celles-ci ne montent pas.
            ("receivables_faster_than_revenue", {"receivables": 99.0, "revenue": 500.0}),
            ("debt_faster_than_ebitda", {"debt": 650.0}),
            ("eps_differs_from_income", {"eps_diluted": 1.04}),
        ],
    )
    def test_just_below_the_threshold(self, rule: str, changes: dict[str, float]) -> None:
        check = _checks(**changes)[rule]
        assert (check.outcome, check.gap, check.severity) == (Outcome.CLEAR, None, None)

    def test_a_tiny_line_that_doubles_says_nothing(self) -> None:
        small = {**_CALM, "inventory": 1.0}
        checks = detect_anomalies(_years({**small, "inventory": 5.0}, small))
        found = {check.rule.id: check.outcome for check in checks}
        assert found["inventory_faster_than_revenue"] is Outcome.CLEAR

    def test_not_checked_is_not_clear(self) -> None:
        without = {k: v for k, v in _CALM.items() if k != "inventory"}
        checks = {c.rule.id: c for c in detect_anomalies(_years(without, without))}
        check = checks["inventory_faster_than_revenue"]
        assert (check.outcome, check.reason) == (Outcome.NOT_CHECKED, Reason.MISSING_FIGURE)
        assert check.missing == ("inventory",)
        alone = {c.rule.id: c for c in detect_anomalies(_years(_CALM))}
        assert {c.outcome for name, c in alone.items() if name != "negative_free_cash_flow"} == {
            Outcome.NOT_CHECKED
        }

    def test_a_bank_is_not_judged_on_its_debt(self) -> None:
        checks = detect_anomalies(_years(_CALM, _CALM), BusinessType.BANK)
        reasons = {check.rule.id: check.reason for check in checks}
        assert reasons["debt_faster_than_ebitda"] is Reason.OTHER_BUSINESS

    def test_confidence_is_that_of_the_weakest_evidence(self) -> None:
        # Une dette longue seule est un montant approché.
        base = {k: v for k, v in _CALM.items() if k != "debt"} | {"noncurrent_debt": 600.0}
        checks = {
            c.rule.id: c for c in detect_anomalies(_years({**base, "noncurrent_debt": 900.0}, base))
        }
        check = checks["debt_faster_than_ebitda"]
        assert (check.outcome, check.confidence) == (Outcome.FOUND, Confidence.LOW)

    def test_without_statements_there_is_nothing_to_check(self) -> None:
        assert detect_anomalies(()) == ()


class TestStreaks:
    """Une situation qui dure se compte en périodes qui se suivent."""

    @staticmethod
    def _spending(*flows: float) -> AnomalyCheck:
        years = [{**_CALM, "operating_cash_flow": flow} for flow in flows]
        checks = {check.rule.id: check for check in detect_anomalies(_years(*years))}
        return checks["negative_free_cash_flow"]

    @pytest.mark.parametrize(
        ("flows", "outcome", "periods", "severity"),
        [
            ((10, 90, 10), Outcome.CLEAR, None, None),
            ((10, 10, 90), Outcome.FOUND, 2, Severity.LOW),
            ((10, 10, 10, 90), Outcome.FOUND, 3, Severity.MEDIUM),
            ((10, 10, 10, 10, 10), Outcome.FOUND, 5, Severity.HIGH),
            ((90, 10, 10, 10), Outcome.CLEAR, None, None),
        ],
    )
    def test_negative_free_cash_flow(
        self,
        flows: tuple[float, ...],
        outcome: Outcome,
        periods: int | None,
        severity: Severity | None,
    ) -> None:
        check = self._spending(*flows)
        assert (check.outcome, check.gap, check.severity) == (outcome, periods, severity)
        if periods:
            assert len(check.evidence) == periods
            assert check.compared_to == date(2026 - periods, 12, 31)

    def test_one_known_year_is_not_enough(self) -> None:
        check = self._spending(10)
        assert (check.outcome, check.reason) == (Outcome.NOT_CHECKED, Reason.NO_EARLIER_PERIOD)

    def test_a_margin_that_keeps_falling(self) -> None:
        def quarter(profit: float) -> dict[str, float]:
            return {"revenue": 100.0, "operating_profit": profit}

        def check(*profits: float) -> AnomalyCheck:
            history = prepare_history(None, filed_quarters(*map(quarter, profits)), TODAY)
            (only,) = detect_anomalies(history.quarters)
            return only

        # Trois trimestres à 18 % contre 20 % un an plus tôt.
        falling = check(18, 18, 18, 20, 20, 20, 20, 20)
        assert (falling.outcome, falling.gap) == (Outcome.FOUND, 3)
        assert falling.severity is Severity.LOW
        assert check(18, 18, 20, 20, 20, 20, 20, 20).outcome is Outcome.CLEAR
        # Une saison n'est pas une baisse : chaque trimestre se compare au même, un an avant.
        assert check(5, 20, 20, 20, 5, 20, 20, 20).outcome is Outcome.CLEAR
        assert check(18, 18).reason is Reason.NO_EARLIER_PERIOD


class TestTrends:
    """Une tendance demande trois périodes connues qui se suivent."""

    @staticmethod
    def _trend(*margins: float | None) -> Trend | None:
        years = [
            {"revenue": 100.0} | ({} if margin is None else {"operating_profit": margin})
            for margin in margins
        ]
        definition = next(d for d in CATALOG if d.id == "operating_margin")
        return find_trend(definition, _years(*years))

    @pytest.mark.parametrize(
        ("margins", "direction", "streak"),
        [
            ((14, 12, 10), Direction.RISING, 2),
            ((10, 12, 14, 16), Direction.FALLING, 3),
            ((14, 12, 13), Direction.MIXED, 1),
            ((16, 14, 12, 13), Direction.MIXED, 2),
            # Moins d'un demi-point n'est que du bruit.
            ((10.4, 10.2, 10), Direction.STABLE, 2),
        ],
    )
    def test_direction(self, margins: tuple[float, ...], direction: Direction, streak: int) -> None:
        trend = self._trend(*margins)
        assert trend is not None
        assert (trend.direction, trend.streak) == (direction, streak)
        assert [point.value for point in trend.points] == [
            Decimal(repr(margin)) / 100 for margin in margins
        ]

    def test_two_points_are_not_a_trend(self) -> None:
        assert self._trend(14, 12) is None

    def test_a_hole_ends_the_trend(self) -> None:
        assert self._trend(14, 12, None, 8) is None
        trend = self._trend(16, 14, 12, None, 20)
        assert trend is not None
        assert (len(trend.points), trend.direction) == (3, Direction.RISING)

    def test_another_content_ends_the_trend(self) -> None:
        # À partir de 2024, la dette compte une ligne de plus : elle ne se compare pas à 2023.
        long_only = {"assets": 1_000.0, "noncurrent_debt": 300.0}
        both = {**long_only, "short_term_debt": 200.0}
        definition = next(d for d in CATALOG if d.id == "debt_to_assets")
        assert find_trend(definition, _years(both, both, long_only)) is None


class TestInsights:
    """Un constat dit ce qui a changé, ce que cela veut dire, et avec quelles preuves."""

    @staticmethod
    def _insights(now: Mapping[str, float], before: Mapping[str, float]) -> dict[str, Insight]:
        found = interpret(_years({**_CALM, **now}, {**_CALM, **before}))
        return {insight.current.definition.id: insight for insight in found}

    def test_the_example_of_the_specification(self) -> None:
        insight = self._insights({"operating_profit": 185.0}, {"operating_profit": 152.0})[
            "operating_margin"
        ]
        assert insight.observation == (
            "Marge opérationnelle : augmente de 3,3 points, de 15,2 % à 18,5 %."
        )
        assert insight.interpretation == "L'activité rapporte plus pour chaque euro vendu."
        assert [(a.quantity, a.end.year, a.value) for a in insight.evidence] == [
            ("operating_profit", 2025, 185),
            ("revenue", 2025, 1_000),
            ("operating_profit", 2024, 152),
            ("revenue", 2024, 1_000),
        ]
        assert insight.limitations
        assert insight.confidence is Confidence.HIGH

    def test_numbers_are_written_in_french(self) -> None:
        text = self._insights({"operating_cash_flow": 1_500.0}, {})["cash_conversion"].observation
        assert (
            text
            == "Bénéfice encaissé : augmente de 1\u202f350,0 points, de 150,0 % à 1\u202f500,0 %."
        )
        assert "0,8 point," in (
            self._insights({"operating_profit": 192.0}, {})["operating_margin"].observation
        )
        down = self._insights({"operating_cash_flow": 10.0}, {})["free_cash_flow_margin"]
        assert down.observation.endswith("de 10,0 % à \u22124,0 %.")
        times = self._insights({"debt": 900.0}, {})["net_debt_to_ebitda"].observation
        assert times.endswith("augmente de 1,20, de 2,04 fois à 3,24 fois.")

    def test_nothing_to_say_about_a_stable_figure(self) -> None:
        assert self._insights({}, {}) == {}
        assert interpret(_years(_CALM)) == ()
        assert interpret(()) == ()

    def test_no_comparison_between_two_different_contents(self) -> None:
        long_only = {k: v for k, v in _CALM.items() if k != "debt"} | {"noncurrent_debt": 300.0}
        both = {**long_only, "short_term_debt": 400.0}
        found = {i.current.definition.id for i in interpret(_years(both, long_only))}
        assert "debt_to_assets" not in found

    def test_ifrs_companies_get_the_same_sentences(self) -> None:
        filed = filed_years({**_CALM, "operating_profit": 260.0}, _CALM, standard=IFRS.name)
        found = interpret(prepare_history(filed, None, TODAY).years)
        assert "operating_margin" in {insight.current.definition.id for insight in found}


class TestWording:
    """Ni cause affirmée, ni conseil."""

    _FORBIDDEN = re.compile(
        r"\b(achet|vend[rs]e? (?:l|vos|cette)|conseill|sous-évalu|surévalu|bon marché|opportunité|"
        r"fraude|prouve que|à cause de|parce que la société)",
        re.IGNORECASE,
    )
    _CAUTIOUS = ("peut indiquer", "est compatible avec", "à vérifier", "requiert", "sans doute")

    def test_no_advice_and_no_accusation(self) -> None:
        texts = [t for rule in ANOMALIES for t in (rule.name, rule.explanation, rule.limits)]
        texts += [text for pair in READINGS.values() for text in pair]
        for text in texts:
            assert not self._FORBIDDEN.search(text), text

    def test_every_explanation_stays_cautious(self) -> None:
        for rule in ANOMALIES:
            assert any(word in rule.explanation.lower() for word in self._CAUTIOUS), rule.id

    def test_every_rule_uses_known_metrics(self) -> None:
        known = {definition.id: definition for definition in CATALOG}
        assert len({rule.id for rule in ANOMALIES}) == len(ANOMALIES) == 9
        for rule in ANOMALIES:
            used = vars(rule.condition).values()
            names = {name for name in used if isinstance(name, str)}
            assert rule.metric in names <= known.keys()
            for name in names:
                assert rule.kinds <= known[name].kinds, (rule.id, name)
            assert list(rule.levels) == sorted(set(rule.levels))
            assert isinstance(rule.condition, KeepsBelow | GrowsFaster) or len(names) == 2
        assert READINGS.keys() <= known.keys()
