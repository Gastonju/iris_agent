"""Tests du tri qui n'apprend que du passé : chaque valeur attendue est calculée à la main."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date, timedelta

import pytest

from scripts.check_ideas.hypotheses import Signal
from scripts.check_ideas.new_trial import succeeds
from scripts.check_ideas.replay import Moment
from scripts.check_ideas.trial import Trial
from scripts.check_ideas.verdict import Result, measure
from scripts.check_ideas.walk_forward import (
    CANDIDATES,
    after_all_tries,
    is_beyond_luck,
    learn,
    luck,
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


def _turning(n: int, moment: Moment) -> Moment:
    """Tout s'inverse pour les achats faits à partir de septembre 2015."""
    if moment.day < date(2015, 9, 28):
        return _best_gain(n, moment)
    return replace(moment, gain=50.0 if n < 4 else 0.0)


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
        kept = learn(_history(_turning))
        assert kept[2016] == ("S1",) and kept[2017] == ("S4",)

    def test_a_month_teaches_only_once_its_last_result_is_known(self) -> None:
        """Septembre 2014 dit l'inverse du reste. Une société n'est vendue que le 1er janvier."""
        month = date(2014, 9, 28)

        def change(n: int, moment: Moment) -> Moment:
            if moment.day != month:
                return _best_gain(n, moment)
            sold = date(2016, 1, 1) if n == 10 else moment.sold
            return replace(moment, gain=50.0 if n < 4 else 0.0, sold=sold)

        kept = learn(_history(change))
        assert kept[2016] == ("S1",) and kept[2017] == ("S4",)

    def test_only_the_best_fifth_says_if_a_criterion_works(self) -> None:
        """La meilleure moitié gagne, mais pas les quatre premières."""
        kept = learn(_history(lambda n, m: replace(m, gain=0.5 if 10 <= n < 16 else 0.0)))
        assert set(kept.values()) == {()}

    def test_a_criterion_is_compared_where_it_is_known(self) -> None:
        """Connu pour dix sociétés qui gagnent toutes, et un peu moins pour les mieux classées."""

        def change(n: int, moment: Moment) -> Moment:
            if n < 10:
                return replace(moment, signals={})
            return replace(moment, signals={_GOOD: n}, gain=0.4 if n >= 18 else 0.5)

        assert set(learn(_history(change)).values()) == {()}

    def test_a_company_teaches_once_a_year(self) -> None:
        """Les mêmes sociétés reviennent en septembre : seul l'achat de mars compte."""

        def change(n: int, moment: Moment) -> Moment:
            gain = (0.5 if moment.day.month == 9 else -0.1) if n >= 16 else 0.0
            return replace(moment, cik=n, gain=gain)

        assert set(learn(_history(change)).values()) == {("S4",)}

    def test_banks_count_in_the_trend_of_a_sector_but_not_in_its_rank(self) -> None:
        """Cinq secteurs de quatre sociétés, dont seules les banques disent la tendance."""

        def change(n: int, moment: Moment) -> Moment:
            return replace(_best_gain(n, moment), signals={}, sic=f"{n // 4}00", half_year=0.0)

        def banks(day: date, sector: int, count: int) -> list[Moment]:
            usual = _moment(0, day, signals=None, sic=f"{sector}00", half_year=sector / 10)
            first = 900_000 + 1_000 * sector
            return [replace(usual, cik=first + rank) for rank in range(count)]

        moments = _history(change)
        # Le secteur 9 n'a que des banques : classées avec les autres, elles prendraient le haut.
        for day in _DAYS:
            moments += [bank for sector in range(5) for bank in banks(day, sector, 9)]
            moments += banks(day, 9, 60)
        assert set(learn(moments).values()) == {("S11",)}
        assert _found(moments)["R5"].whole.gain == pytest.approx(0.5 - 0.005)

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

    def test_each_year_is_bought_with_what_was_known_before_it(self) -> None:
        """En 2016, le tri suit encore S1, qui ne marche plus. Il ne change qu'en 2017."""
        by_year = _found(_history(_turning))["R5"].whole.by_year
        assert by_year[2016][0] == pytest.approx(-10) and by_year[2017][0] == pytest.approx(40)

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

    def test_half_of_the_criteria_is_enough_to_be_among_the_ten(self) -> None:
        """La 17 : (0,875 + 0,5) / 2 = 0,69, septième. Avec zéro au lieu de 0,5, elle sortirait."""

        def change(n: int, moment: Moment) -> Moment:
            signals = {_GOOD: n, Signal.CASH_YIELD: n}
            if n == 17 and moment.day.year >= 2016:
                del signals[Signal.CASH_YIELD]
            return replace(_best_gain(n, moment), signals=signals)

        assert _found(_history(change))["R6"].whole.gain == pytest.approx(0.2 - 0.005)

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
        assert after_all_tries("S8", 0.01) == pytest.approx(0.11)
        assert after_all_tries("R0", 0.9) == 1.0

    def test_the_fifth_condition_alone_can_refuse_a_trial(self) -> None:
        """Neuf bonnes années et une deux fois pire : sûr pour un essai, pas pour sept."""

        def change(n: int, moment: Moment) -> Moment:
            sign = -2 if moment.day.year == 2020 else 1
            return replace(moment, gain=sign * 0.4 if n >= 16 else 0.0)

        refused = _found(_history(change))["R6"]
        assert succeeds(refused) and not refused.is_kept
        assert _found(_history(_best_gain))["R6"].is_kept

    def test_luck_counts_every_year_turned_around(self) -> None:
        """+20 et +10 : des sommes 30, 10, -10 et -30, une seule est aussi bonne."""
        judged = _trial("R5", 0.0).judged
        assert judged is not None
        assert luck(replace(judged, by_year={2016: (0.1, 200), 2017: (0.1, 100)})) == 0.25
        # Une seule année ne prouve rien, même très bonne.
        assert luck(replace(judged, by_year={2016: (0.9, 200)})) == 0.5

    def test_without_the_four_other_conditions_luck_is_not_enough(self) -> None:
        trial = _trial("R5", 0.0)
        assert trial.judged is not None
        few = replace(trial, judged=replace(trial.judged, count=99))
        assert is_beyond_luck(trial) and not is_beyond_luck(few)
        assert not is_beyond_luck(replace(trial, judged=None))

    def test_the_chance_is_the_share_of_draws_without_any_lead(self) -> None:
        """Deux années, l'une à +10 et l'autre à −30 : trois tirages sur quatre sont perdants."""
        good, bad = date(2015, 3, 28), date(2016, 6, 28)
        bought = [_moment(1, good, gain=0.105), _moment(2, bad, gain=-0.295)]
        result = measure(bought, lambda _: 0.0)
        assert result is not None and result.chance == pytest.approx(0.75, abs=0.02)
        sure = measure(bought[:1], lambda _: 0.0)
        assert sure is not None and sure.chance == 0.0
