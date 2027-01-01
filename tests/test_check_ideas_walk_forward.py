"""Tests du tri qui n'apprend que du passé : chaque valeur attendue est calculée à la main."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date, timedelta

import pytest

from scripts.check_ideas.hypotheses import Signal
from scripts.check_ideas.replay import Moment
from scripts.check_ideas.trial import Trial
from scripts.check_ideas.verdict import Result, measure
from scripts.check_ideas.walk_forward import (
    CANDIDATES,
    after_all_tries,
    is_beyond_luck,
    learn,
    try_walk_forward,
)

_DAYS = [date(year, month, 28) for year in range(2012, 2026) for month in (3, 9)]
_GOOD, _BAD = Signal.NEAR_HIGH, Signal.GROSS_PROFIT
_COMPANIES = 20


def _moment(cik: int, day: date, **changes: object) -> Moment:
    bought, sold = day + timedelta(1), day + timedelta(366)
    usual = Moment(cik, f"N{cik}", day, False, True, (), False, bought, sold, 0.0, False)
    return replace(usual, **{"signals": {}, **changes})  # type: ignore[arg-type]


def _history(change: Callable[[int, Moment], Moment], days: Sequence[date] = _DAYS) -> list[Moment]:
    """Vingt sociétés nouvelles à chaque date. La 19 est la mieux classée pour `_GOOD`."""
    return [
        change(n, _moment(1_000 * (index + 1) + n, day, signals={_GOOD: n, _BAD: -n}))
        for index, day in enumerate(days)
        for n in range(_COMPANIES)
    ]


def _best_gain(n: int, moment: Moment) -> Moment:
    """Les quatre mieux classées gagnent 50 %, les autres rien."""
    return replace(moment, gain=0.5 if n >= 16 else 0.0)


def _found(moments: Sequence[Moment]) -> dict[str, Trial]:
    return {trial.name: trial for trial in try_walk_forward(moments, {})}


class TestLearning:
    def test_only_replicated_signals_and_the_sector_can_be_kept(self) -> None:
        assert CANDIDATES == ("S1", "S3", "S4", "S5", "S6", "S7", "S8", "S10", "S11")

    def test_a_criterion_is_kept_only_when_it_was_ahead(self) -> None:
        kept = learn(_history(_best_gain))
        assert list(kept) == list(range(2016, 2026)) and set(kept.values()) == {("S1",)}

    def test_a_result_still_unknown_on_the_first_of_january_is_not_used(self) -> None:
        """Tout s'inverse pour les achats de septembre 2015 : connus fin 2016, pas avant."""
        turn = date(2015, 9, 28)

        def change(n: int, moment: Moment) -> Moment:
            if moment.day < turn:
                return _best_gain(n, moment)
            return replace(moment, gain=50.0 if n < 4 else 0.0)

        kept = learn(_history(change))
        assert kept[2016] == ("S1",) and kept[2017] == ("S4",)

    def test_a_year_that_taught_nothing_buys_nothing(self) -> None:
        assert try_walk_forward(_history(lambda _, m: m), {}) == []
        assert try_walk_forward([], {}) == []


class TestPurchases:
    def test_only_the_years_it_has_not_seen_are_judged(self) -> None:
        found = _found(_history(_best_gain))["R5"]
        # Quatre sociétés sur vingt, deux fois par an, pendant dix ans.
        assert found.whole.count == 4 * 2 * 10 and set(found.whole.by_year) == set(
            range(2016, 2026)
        )
        # Elles gagnent 50 %, la moyenne des vingt est de 10 %.
        assert found.whole.lead == pytest.approx(0.4)

    def test_ten_companies_at_most_the_best_first(self) -> None:
        found = _found(_history(_best_gain))["R6"]
        assert found.whole.count == 10 * 2 * 10
        # Quatre des dix gagnent 50 % : 20 % en moyenne, contre 10 % au hasard.
        assert found.whole.lead == pytest.approx(0.1)

    def test_an_unknown_rank_counts_as_the_middle_one(self) -> None:
        """Deux critères gardés. Sans le second, la 19 passe derrière celles qui ont les deux."""

        def change(n: int, moment: Moment) -> Moment:
            signals = {_GOOD: n, Signal.CASH_YIELD: n}
            if n == 19 and moment.day.year >= 2016:
                del signals[Signal.CASH_YIELD]
            return replace(_best_gain(n, moment), signals=signals)

        moments = _history(change)
        assert set(learn(moments).values()) == {("S1", "S3")}
        # La 19 : (0,975 + 0,5) / 2 = 0,74. La 15 : (0,775 + 0,816) / 2 = 0,80. La 19 n'est donc
        # plus parmi les quatre premières : trois achats sur quatre gagnent.
        assert _found(moments)["R5"].whole.gain == pytest.approx(0.375 - 0.005)

    def test_a_company_with_too_few_known_criteria_is_not_judged(self) -> None:
        def change(n: int, moment: Moment) -> Moment:
            signals = {_GOOD: n, Signal.CASH_YIELD: n, Signal.NEW_SHARES: -n}
            if n == 19 and moment.day.year >= 2016:
                signals = {_GOOD: n}
            return replace(_best_gain(n, moment), signals=signals)

        found = _found(_history(change))["R5"]
        assert found.known == pytest.approx(19 / 20)

    def test_a_bank_is_never_bought(self) -> None:
        banks = [_moment(900_000 + n, _DAYS[-1], signals=None, gain=9.0) for n in range(9)]
        usual = _history(_best_gain)
        assert _found([*usual, *banks]) == _found(usual)


def _trial(name: str, chance: float) -> Trial:
    by_year = {2016: (0.05, 100), 2020: (0.05, 100)}
    good = Result(200, 0.1, 0.1, 0.05, 0.01, 0.1, 0.5, 0.0, 0.0, by_year, chance)
    return Trial(name, 1.0, good, (good, good), good, (good, good), None)


class TestLuck:
    def test_the_more_is_tried_the_surer_it_must_be(self) -> None:
        # Sept recettes essayées : 0,7 % en vaut 4,9, et 0,8 % en vaut 5,6.
        assert is_beyond_luck(_trial("R5", 0.007)) and not is_beyond_luck(_trial("R5", 0.008))
        # Onze signaux, et jamais plus que la certitude.
        assert after_all_tries(_trial("S8", 0.01)) == pytest.approx(0.11)
        assert after_all_tries(_trial("R0", 0.9)) == 1.0

    def test_without_the_four_other_conditions_luck_is_not_enough(self) -> None:
        trial = _trial("R5", 0.0)
        assert trial.judged is not None
        few = replace(trial, judged=replace(trial.judged, count=99))
        assert is_beyond_luck(trial) and not is_beyond_luck(few)
        assert after_all_tries(replace(trial, judged=None)) == 1.0

    def test_the_chance_is_the_share_of_draws_without_any_lead(self) -> None:
        """Deux années, l'une à +10 et l'autre à −30 : trois tirages sur quatre sont perdants."""
        good, bad = date(2015, 3, 28), date(2016, 6, 28)
        bought = [_moment(1, good, gain=0.105), _moment(2, bad, gain=-0.295)]
        result = measure(bought, lambda _: 0.0)
        assert result is not None and result.chance == pytest.approx(0.75, abs=0.02)
        sure = measure(bought[:1], lambda _: 0.0)
        assert sure is not None and sure.chance == 0.0
