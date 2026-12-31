"""Tests des signaux essayés sur le passé : chaque valeur attendue est calculée à la main."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.statement import Amount, Statement
from scripts.check_ideas.hypotheses import HYPOTHESES, PERIODS, Signal
from scripts.check_ideas.replay import Moment
from scripts.check_ideas.signals import measure_signals
from scripts.check_ideas.trial import Trial, rank, try_all
from scripts.check_ideas.verdict import COSTS
from tests._ideas import quarters

_M = 1_000_000
_DAY = date(2026, 12, 24)
# Un prix par semaine, de quoi couvrir plus d'un an.
_WEEKS = [_DAY - timedelta(7 * back) for back in range(56, -1, -1)]


def _prices(last: float = 60.0, high_day: date = date(2026, 3, 5)) -> dict[date, float]:
    """80 toute l'année, 100 pendant un mois autour de `high_day`, puis `last` à la fin."""
    prices = {
        day - timedelta(extra): 100.0 if abs((day - high_day).days) < 15 else 80.0
        for day in _WEEKS
        for extra in (1, 0)
    }
    return prices | {_DAY - timedelta(1): last, _DAY: last}


def _signals(
    now: Mapping[str, float | None] | None = None,
    year_ago: Mapping[str, float | None] | None = None,
    prices: Mapping[date, float] | None = None,
    jumps: tuple[PriceJump, ...] = (),
    just_before: Mapping[str, float | None] | None = None,
) -> dict[Signal, float]:
    history = quarters(now, year_ago, just_before=just_before)
    return measure_signals(history, prices or _prices(), jumps, _DAY)


class TestSignals:
    def test_the_high_is_that_of_the_whole_year(self) -> None:
        """Le tri, lui, ne regarde que six mois : il ne verrait pas ce plus haut de mars."""
        assert _signals()[Signal.NEAR_HIGH] == pytest.approx(0.6)
        two_years_ago = _prices(high_day=date(2025, 11, 27))
        assert _signals(prices=two_years_ago)[Signal.NEAR_HIGH] == pytest.approx(0.75)

    def test_a_split_is_not_a_fall_and_a_doubt_is_unknown(self) -> None:
        cut = {day: price / (2 if day >= _DAY else 1) for day, price in _prices(100.0).items()}
        split = PriceJump(_DAY - timedelta(1), _DAY, Verdict.SPLIT, 2.0)
        assert _signals(prices=cut, jumps=(split,))[Signal.NEAR_HIGH] == pytest.approx(1.0)
        doubt = replace(split, verdict=Verdict.UNKNOWN, ratio=1.0)
        assert Signal.NEAR_HIGH not in _signals(prices=cut, jumps=(doubt,))

    def test_growth_of_sales_assets_and_shares(self) -> None:
        found = _signals({"assets": 1_100 * _M, "diluted_shares": 10.5 * _M})
        assert found[Signal.SALES_GROWTH] == pytest.approx(160 / 100 - 1)
        assert found[Signal.ASSETS_GROWTH] == pytest.approx(0.1)
        assert found[Signal.NEW_SHARES] == pytest.approx(0.05)

    def test_without_an_average_this_quarter_the_one_before_says_the_new_shares(self) -> None:
        """Le quatrième trimestre n'a pas de moyenne : l'année entière n'en donne pas."""
        before = quarters({"diluted_shares": None}).quarters
        more = replace(before[1].amounts[Figure.DILUTED_SHARES], value=Decimal(11 * _M))
        second = replace(before[1], amounts={**before[1].amounts, Figure.DILUTED_SHARES: more})
        history = replace(quarters(), quarters=(before[0], second, *before[2:]))
        found = measure_signals(history, _prices(), (), _DAY)
        assert found[Signal.NEW_SHARES] == pytest.approx(0.1)

    def test_a_reverse_split_does_not_look_like_a_buyback(self) -> None:
        assert Signal.NEW_SHARES not in _signals({"diluted_shares": 1 * _M})

    def test_cash_against_the_value_on_the_stock_market(self) -> None:
        """Quatre fois 20 M$ encaissés, pour 10 millions d'actions à 60 $."""
        shares = {"shares_outstanding": 10 * _M}
        assert _signals(shares)[Signal.CASH_YIELD] == pytest.approx(80 / 600)

    def test_a_split_since_the_accounts_multiplies_the_shares(self) -> None:
        cut = {day: price / (2 if day >= _DAY else 1) for day, price in _prices().items()}
        split = PriceJump(_DAY - timedelta(1), _DAY, Verdict.SPLIT, 2.0)
        found = _signals({"shares_outstanding": 10 * _M}, prices=cut, jumps=(split,))
        assert found[Signal.CASH_YIELD] == pytest.approx(80 / 600)

    def test_an_absent_figure_is_absent_not_zero(self) -> None:
        found = _signals({"operating_cash_flow": None, "diluted_shares": None})
        assert Signal.CASH_YIELD not in found and Signal.ACCRUALS not in found
        assert Signal.GROSS_PROFIT not in found and Signal.PIOTROSKI not in found

    def test_gross_profit_and_uncashed_profit_over_twelve_months(self) -> None:
        """Le même chiffre quatre trimestres de suite, sinon les douze mois n'existent pas."""
        history = quarters()
        year = history.trailing_years[0]
        amounts = {
            **year.amounts,
            Figure.GROSS_PROFIT: _amount(year, 250 * _M),
            Figure.NET_INCOME: _amount(year, 50 * _M),
        }
        known = replace(year, amounts=amounts)
        found = measure_signals(replace(history, trailing_years=(known,)), _prices(), (), _DAY)
        assert found[Signal.GROSS_PROFIT] == pytest.approx(250 / 1_000)
        # 50 M$ gagnés mais 80 M$ encaissés, pour 1 000 M$ d'actif du début à la fin.
        assert found[Signal.ACCRUALS] == pytest.approx((50 - 80) / 1_000)
        # L'actif moyen, pas celui de la fin : 1 000 M$ aujourd'hui, 500 M$ douze mois plus tôt.
        assert year.opening is not None
        smaller = replace(year.opening.amounts[Figure.ASSETS], value=Decimal(500 * _M))
        opening = replace(year.opening, amounts={**year.opening.amounts, Figure.ASSETS: smaller})
        grown = replace(known, opening=opening)
        found = measure_signals(replace(history, trailing_years=(grown,)), _prices(), (), _DAY)
        assert found[Signal.ACCRUALS] == pytest.approx((50 - 80) / 750)

    def test_twelve_months_older_than_the_last_quarter_are_not_mixed_with_it(self) -> None:
        history = quarters()
        old = replace(history.trailing_years[0], end=history.quarters[1].end)
        found = measure_signals(replace(history, trailing_years=(old,)), _prices(), (), _DAY)
        assert not found.keys() & {Signal.CASH_YIELD, Signal.GROSS_PROFIT, Signal.ACCRUALS}


def _amount(year: Statement, value: float) -> Amount:
    return replace(year.amounts[Figure.OPERATING_CASH_FLOW], value=Decimal(value))


# ─── Le score de Piotroski ────────────────────────────────────────────────────

# Neuf points sur neuf, avec des ventes passées de 100 à 160 M$.
_NOW: dict[str, float] = {
    "net_income": 16 * _M,
    "gross_profit": 80 * _M,
    "current_assets": 300 * _M,
    "current_liabilities": 200 * _M,
    "long_term_debt": 100 * _M,
}
_YEAR_AGO: dict[str, float] = {
    "net_income": 5 * _M,
    "gross_profit": 40 * _M,
    "current_assets": 200 * _M,
    "current_liabilities": 200 * _M,
    "long_term_debt": 200 * _M,
}


class TestPiotroski:
    def test_the_nine_points(self) -> None:
        assert _signals(_NOW, _YEAR_AGO)[Signal.PIOTROSKI] == 9

    @pytest.mark.parametrize(
        ("change", "score"),
        [
            # En perte : plus de bénéfice, et plus de hausse.
            ({"net_income": -1 * _M}, 7),
            ({"net_income": 4 * _M}, 8),
            ({"net_income": 21 * _M}, 8),
            # Rien d'encaissé : ni trésorerie, ni bénéfice couvert.
            ({"operating_cash_flow": -1 * _M}, 7),
            ({"current_assets": 200 * _M}, 8),
            ({"gross_profit": 64 * _M}, 8),
            ({"long_term_debt": 200 * _M}, 8),
            ({"diluted_shares": 10.1 * _M}, 8),
        ],
    )
    def test_each_question_costs_its_own_points(
        self, change: dict[str, float], score: float
    ) -> None:
        assert _signals(_NOW | change, _YEAR_AGO)[Signal.PIOTROSKI] == score

    def test_sales_are_measured_against_the_assets_of_the_opening(self) -> None:
        """160 M$ pour 1 000 M$ font moins bien que 100 M$ pour 500 M$."""
        found = _signals(_NOW, _YEAR_AGO, just_before={"assets": 500 * _M})
        # Le bénéfice reste en hausse : 1,6 % contre 1,0 %.
        assert found[Signal.PIOTROSKI] == 8

    def test_no_debt_line_gives_no_point_but_does_not_block(self) -> None:
        now = {name: value for name, value in _NOW.items() if name != "long_term_debt"}
        assert _signals(now, _YEAR_AGO)[Signal.PIOTROSKI] == 8

    @pytest.mark.parametrize("missing", ["net_income", "gross_profit", "current_assets"])
    def test_a_missing_answer_makes_the_score_unknown(self, missing: str) -> None:
        now = {name: value for name, value in _NOW.items() if name != missing}
        assert Signal.PIOTROSKI not in _signals(now, _YEAR_AGO)


# ─── Les essais ───────────────────────────────────────────────────────────────

_MONTHS = [date(year, month, 28) for year in range(2012, 2026) for month in (3, 9)]


def _moment(
    cik: int,
    day: date,
    gain: float,
    signals: Mapping[Signal, float] | None,
    is_idea: bool = False,
) -> Moment:
    bought, sold = day + timedelta(1), day + timedelta(366)
    return Moment(
        cik, f"N{cik}", day, True, True, (), is_idea, bought, sold, gain, False, signals=signals
    )


def _market(
    gain: Callable[[int, date], float], signals: Callable[[int], Mapping[Signal, float]]
) -> list[Moment]:
    """Dix sociétés nouvelles chaque mois : aucune n'est écartée par « une fois par an »."""
    return [
        _moment(100 * month + rank, day, gain(rank, day), signals(rank))
        for month, day in enumerate(_MONTHS)
        for rank in range(10)
    ]


def _solid_signals(rank: int) -> dict[Signal, float]:
    known = {Signal.GROSS_PROFIT: rank or 99.0, Signal.NEW_SHARES: -(rank or 99.0)}
    return known | ({Signal.CASH_YIELD: float(rank)} if rank else {})


def _found(moments: Sequence[Moment]) -> dict[str, Trial]:
    return {trial.name: trial for trial in try_all(moments, {})}


class TestTrial:
    def test_equal_values_share_the_middle_rank(self) -> None:
        assert rank({1: 5.0, 2: 1.0, 3: 5.0, 4: 9.0}) == {2: 0.125, 1: 0.5, 3: 0.5, 4: 0.875}
        assert rank({}) == {}

    def test_the_best_fifth_against_every_company_of_the_month(self) -> None:
        """Deux sociétés sur dix ont gagné 30 %, les autres rien : 30 - 6 = 24 points d'avance."""
        moments = _market(
            lambda rank, _: 0.3 if rank >= 8 else 0.0, lambda rank: {Signal.CASH_YIELD: rank}
        )
        trial = _found(moments)["S3"]
        assert trial.whole.count == 2 * len(_MONTHS)
        assert trial.whole.lead == pytest.approx(0.24)
        assert trial.whole.gain == pytest.approx(0.3 - COSTS)
        assert trial.known == 1.0 and trial.is_kept

    @pytest.mark.parametrize(
        ("signal", "is_high"),
        [
            (Signal.NEAR_HIGH, True),
            (Signal.SALES_GROWTH, True),
            (Signal.CASH_YIELD, True),
            (Signal.GROSS_PROFIT, True),
            (Signal.ACCRUALS, False),
            (Signal.ASSETS_GROWTH, False),
            (Signal.NEW_SHARES, False),
            (Signal.RESULTS_REACTION, True),
            (Signal.PIOTROSKI, True),
        ],
    )
    def test_the_side_written_in_advance_is_bought(self, signal: Signal, is_high: bool) -> None:
        moments = _market(
            lambda rank, _: 0.3 if (rank >= 8 if is_high else rank < 2) else 0.0,
            lambda rank: {signal: rank},
        )
        assert _found(moments)[signal].whole.lead == pytest.approx(0.24)

    def test_a_signal_everyone_shares_is_no_choice(self) -> None:
        """Toutes au rang du milieu : personne n'est dans le meilleur cinquième."""
        moments = _market(lambda rank, _: 0.1, lambda _: {Signal.CASH_YIELD: 1.0})
        assert "S3" not in _found(moments)

    def test_costs_are_the_same_on_both_sides(self) -> None:
        moments = _market(lambda rank, _: 0.1, lambda rank: {Signal.CASH_YIELD: rank})
        trial = _found(moments)["S3"]
        assert trial.whole.lead == pytest.approx(0) and not trial.is_kept

    def test_both_periods_must_be_ahead(self) -> None:
        first, last = PERIODS[1]
        moments = _market(
            lambda rank, day: (-0.1 if first <= day.year <= last else 0.5) if rank >= 8 else 0.0,
            lambda rank: {Signal.CASH_YIELD: rank},
        )
        trial = _found(moments)["S3"]
        early, late = trial.periods
        assert early is not None and early.lead == pytest.approx(0.4)
        assert late is not None and late.lead == pytest.approx(-0.08)
        assert trial.whole.lead > 0 and not trial.is_kept

    def test_a_signal_no_study_found_again_is_never_kept(self) -> None:
        moments = _market(
            lambda rank, _: 0.3 if rank >= 8 else 0.0,
            lambda rank: {Signal.SALES_GROWTH: rank, Signal.INSIDER_PURCHASE: rank >= 8},
        )
        found = _found(moments)
        assert found["S2"].whole.lead == found["S9"].whole.lead == pytest.approx(0.24)
        assert not found["S2"].is_kept and not found["S9"].is_kept

    def test_an_unknown_signal_is_not_a_bad_one(self) -> None:
        """Le classement ne porte que sur les sociétés connues ; le hasard, lui, les compte."""
        moments = _market(
            lambda rank, _: 0.1 * (rank >= 5),
            lambda rank: {Signal.CASH_YIELD: rank} if rank >= 5 else {},
        )
        trial = _found(moments)["S3"]
        assert trial.known == 0.5
        assert trial.whole.count == len(_MONTHS)
        # Cinq points d'avance, rien qu'en ayant des comptes complets : entre elles, zéro.
        assert trial.whole.lead == pytest.approx(0.05)
        assert trial.judged is not None and trial.judged.lead == pytest.approx(0)
        assert [part and pytest.approx(part.lead) for part in trial.judged_periods] == [0, 0]

    def test_banks_are_not_compared(self) -> None:
        moments = _market(lambda rank, _: 0.1, lambda rank: {Signal.CASH_YIELD: rank})
        banks = [_moment(9_000 + month, day, 9.0, None) for month, day in enumerate(_MONTHS)]
        assert _found([*moments, *banks])["S3"].whole.lead == pytest.approx(0)

    def test_one_purchase_per_company_and_per_year(self) -> None:
        moments = [
            _moment(rank, day, 0.0, {Signal.CASH_YIELD: rank})
            for day in _MONTHS
            for rank in range(10)
        ]
        # Mars, puis mars de l'année suivante : jamais septembre.
        assert _found(moments)["S3"].whole.count == 2 * len(_MONTHS) / 2


class TestRecipes:
    def test_today_is_the_current_sort_and_is_never_kept(self) -> None:
        moments = [
            _moment(100 * month + rank, day, 0.5 * (rank < 5), {}, is_idea=rank < 5)
            for month, day in enumerate(_MONTHS)
            for rank in range(10)
        ]
        trial = _found(moments)["R0"]
        assert trial.whole.count == 5 * len(_MONTHS) and trial.whole.lead == pytest.approx(0.25)
        assert not trial.is_kept

    def test_solid_takes_the_best_average_of_three_ranks(self) -> None:
        """La société 9 est première partout. La 0 l'est aussi, mais son cash est inconnu."""
        trial = _found(_market(lambda rank, _: 0.1 * (rank == 9), _solid_signals))["R1"]
        # Neuf sociétés jugées : seules la 8 et la 9 dépassent les quatre cinquièmes.
        assert trial.whole.count == 2 * len(_MONTHS)
        assert trial.known == pytest.approx(0.9)
        assert trial.whole.lead == pytest.approx(0.05 - 0.01)

    @pytest.mark.parametrize("worst", [Signal.CASH_YIELD, Signal.GROSS_PROFIT, Signal.NEW_SHARES])
    def test_each_of_the_three_ranks_counts(self, worst: Signal) -> None:
        """Dernière sur un seul des trois, la société 9 sort du meilleur cinquième."""
        last = 99.0 if worst is Signal.NEW_SHARES else -99.0

        def signals(rank: int) -> dict[Signal, float]:
            return _solid_signals(rank) | ({worst: last} if rank == 9 else {})

        trial = _found(_market(lambda rank, _: 0.1 * (rank == 9), signals))["R1"]
        assert trial.whole.lead < 0

    def test_guarded_is_an_idea_in_both_better_halves(self) -> None:
        moments = [
            _moment(
                100 * month + rank,
                day,
                0.0,
                {Signal.CASH_YIELD: rank, Signal.GROSS_PROFIT: (rank + 3) % 10},
                is_idea=rank != 6,
            )
            for month, day in enumerate(_MONTHS)
            for rank in range(10)
        ]
        # Cash : 5 à 9. Marge : 2 à 6. Les deux : 5 et 6, mais 6 n'est pas une idée.
        assert _found(moments)["R2"].whole.count == len(_MONTHS)

    @pytest.mark.parametrize(("companies", "is_kept"), [(4, True), (3, False)])
    def test_too_few_purchases_are_not_judged(self, companies: int, is_kept: bool) -> None:
        """28 mois : quatre par mois font 112 achats, trois en font 84."""
        moments = [
            _moment(
                100 * month + rank,
                day,
                0.3 * (rank >= 20 - companies),
                {Signal.CASH_YIELD: rank, Signal.GROSS_PROFIT: rank},
                is_idea=rank >= 20 - companies,
            )
            for month, day in enumerate(_MONTHS)
            for rank in range(20)
        ]
        trial = _found(moments)["R2"]
        assert trial.whole.count == companies * len(_MONTHS)
        assert trial.whole.lead > 0 and trial.is_kept is is_kept

    def test_every_hypothesis_has_one_name(self) -> None:
        assert [hypothesis.signal for hypothesis in HYPOTHESES] == list(Signal)
