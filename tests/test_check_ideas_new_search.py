"""Tests du nouveau tri essayé sur le passé : chaque valeur attendue est calculée à la main."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date, timedelta

import pytest

from scripts.check_ideas.hypotheses import Signal
from scripts.check_ideas.new_search import CHOICES, Choice
from scripts.check_ideas.new_trial import (
    sector_trends,
    succeeds,
    try_new_search,
    without_best_year,
)
from scripts.check_ideas.replay import Moment
from scripts.check_ideas.trial import Trial
from scripts.check_ideas.verdict import Result, measure

_DAY = date(2015, 3, 28)
_MONTHS = [date(year, month, 28) for year in range(2012, 2026) for month in (3, 9)]
_RESULTS = Signal.RESULTS_REACTION


def _moment(cik: int, day: date = _DAY, **changes: object) -> Moment:
    """Une société saine, en croissance, sans rien de connu sur son secteur ni ses résultats."""
    bought, sold = day + timedelta(1), day + timedelta(366)
    usual = Moment(cik, f"N{cik}", day, False, True, (), False, bought, sold, 0.0, False)
    sound = {"signals": {}, "sic": "3570", "is_sound": True}
    return replace(usual, **{**sound, **changes})  # type: ignore[arg-type]


class TestSectorTrend:
    def test_the_middle_of_the_others_never_its_own(self) -> None:
        """La 6 a doublé : pour elle, le milieu est 0,3 ; pour la 1, c'est 0,4."""
        found = [_moment(n, half_year=n / 10) for n in range(1, 6)] + [_moment(6, half_year=1.0)]
        trends = sector_trends(found)
        assert trends[6] == pytest.approx(0.3) and trends[1] == pytest.approx(0.4)

    def test_a_trade_with_too_few_others_is_read_more_widely(self) -> None:
        near = [_moment(n, sic="3571", half_year=0.1) for n in range(5)]
        far = [_moment(10 + n, sic="3590", half_year=0.5) for n in range(5)]
        other = [_moment(20 + n, sic="2834", half_year=-0.9) for n in range(5)]
        trends = sector_trends([*near, *far, *other])
        # Quatre autres sociétés seulement en 357 : les neuf autres en 35 répondent.
        assert trends[0] == pytest.approx(0.5) and trends[10] == pytest.approx(0.1)
        # Quatre autres en 283, et pas une de plus en 28 : inconnu, jamais zéro.
        assert 20 not in trends

    def test_the_closest_trade_answers_first(self) -> None:
        near = [_moment(n, sic="3571", half_year=0.1) for n in range(6)]
        far = [_moment(10 + n, sic="3590", half_year=0.5) for n in range(9)]
        assert sector_trends([*near, *far])[0] == pytest.approx(0.1)

    def test_an_unsure_price_or_an_unknown_trade_does_not_count(self) -> None:
        found = [_moment(n, half_year=0.1) for n in range(5)]
        unsure = _moment(5, half_year=None)
        no_trade = [_moment(10 + n, sic="", half_year=0.1) for n in range(9)]
        trends = sector_trends([*found, unsure, *no_trade])
        # La société au cours douteux connaît son secteur, mais ne compte pas pour les autres.
        assert set(trends) == {5}

    def test_a_bank_counts_in_its_sector_but_is_never_chosen(self) -> None:
        banks = [_moment(n, sic="6020", half_year=0.4, signals=None) for n in range(5)]
        shop = _moment(9, sic="6020", half_year=0.0)
        assert sector_trends([*banks, shop])[9] == pytest.approx(0.4)
        (trial,) = try_new_search([*banks, shop, *_sectors(_DAY)], {})[:1]
        assert trial.name == "S11" and trial.known == 1.0


def _sectors(day: date, first: int = 100) -> list[Moment]:
    """Dix secteurs de six sociétés, du plus mal au mieux orienté."""
    return [
        _moment(first + 10 * sector + n, day, sic=f"{20 + sector}00", half_year=sector / 10)
        for sector in range(10)
        for n in range(6)
    ]


def _history(change: Callable[[int, int, Moment], Moment]) -> list[Moment]:
    """Les mêmes dix secteurs chaque mois, avec des sociétés nouvelles à chaque fois."""
    return [
        change(index // 6, index % 6, moment)
        for month, day in enumerate(_MONTHS)
        for index, moment in enumerate(_sectors(day, 1_000 * (month + 1)))
    ]


def _found(moments: Sequence[Moment]) -> dict[str, Trial]:
    return {trial.name: trial for trial in try_new_search(moments, {})}


class TestChoices:
    def test_the_best_fifth_of_the_sectors_is_bought(self) -> None:
        moments = _history(lambda sector, _, m: replace(m, gain=0.3 if sector >= 8 else 0.0))
        trial = _found(moments)["S11"]
        assert trial.whole.count == 12 * len(_MONTHS)
        assert trial.whole.lead == pytest.approx(0.24) and trial.is_kept

    def test_sound_accounts_a_good_sector_and_a_good_reaction_are_all_needed(self) -> None:
        """Dans chaque secteur : la 4 et la 5 ont bien réagi, mais la 5 a un obstacle."""

        def change(sector: int, n: int, moment: Moment) -> Moment:
            return replace(moment, signals={_RESULTS: float(n >= 4)}, is_sound=n != 5)

        found = _found(_history(change))
        # Rang de la réaction : 40 bonnes sur 60, donc 0,83 pour elles et 0,33 pour les autres.
        assert found["R4"].whole.count == 5 * len(_MONTHS) == found["R3"].whole.count

    def test_only_confirmed_growth_needs_growing_sales(self) -> None:
        def change(sector: int, n: int, moment: Moment) -> Moment:
            return replace(moment, signals={_RESULTS: n}, grew=n == 5)

        found = _found(_history(change))
        assert found["R4"].whole.count == 3 * 5 * len(_MONTHS)
        assert found["R3"].whole.count == 5 * len(_MONTHS)

    def test_an_unknown_reaction_is_neither_chosen_nor_a_benchmark(self) -> None:
        """La 0, dont la réaction est inconnue, a tout perdu : elle n'avantage pas les autres."""

        def change(sector: int, n: int, moment: Moment) -> Moment:
            return replace(moment, signals={_RESULTS: n} if n else {}, gain=0.0 if n else -1.0)

        trial = _found(_history(change))["R4"]
        assert trial.known == pytest.approx(5 / 6)
        assert trial.whole.lead == pytest.approx(1 / 6)
        assert trial.judged is not None and trial.judged.lead == pytest.approx(0)
        assert not trial.is_kept

    def test_unclear_accounts_are_neither_chosen_nor_a_benchmark(self) -> None:
        """Comptes illisibles pour la 0, qui a tout perdu ; obstacle visible pour la 1."""

        def change(sector: int, n: int, moment: Moment) -> Moment:
            sound = None if n == 0 else n != 1
            return replace(moment, signals={_RESULTS: 1.0}, is_sound=sound, gain=0.0 if n else -1.0)

        found = _found(_history(change))
        for name in ("R3", "R4"):
            assert found[name].known == pytest.approx(5 / 6)
            judged = found[name].judged
            assert judged is not None and judged.lead == pytest.approx(0)

    def test_every_choice_is_explained(self) -> None:
        assert set(CHOICES) == set(Choice)


def _result(
    lead: float = 0.05, low: float = 0.01, years: tuple[float, ...] = (0.05, 0.05), count: int = 100
) -> Result:
    by_year = {2015 + n: (share, count // len(years)) for n, share in enumerate(years)}
    return Result(count, 0.0, 0.0, lead, low, 0.1, 0.5, 0.0, 0.0, by_year, 0.0)


def _trial(judged: Result | None, *periods: Result | None) -> Trial:
    """Face au hasard, tout va bien : seul le résultat à armes égales peut faire échouer."""
    good = _result()
    return Trial("R4", 1.0, good, (good, good), judged, periods or (good, good), good)


class TestSuccess:
    def test_the_four_conditions_together(self) -> None:
        assert succeeds(_trial(_result()))

    @pytest.mark.parametrize(
        "trial",
        [
            _trial(None),
            _trial(_result(count=98)),
            _trial(_result(low=0.0)),
            _trial(_result(), _result(), _result(lead=-0.01)),
            _trial(_result(), None, _result()),
            _trial(_result(years=(0.2, -0.01))),
            _trial(_result(years=(0.2,))),
        ],
        ids=[
            "rien de comparable",
            "trop peu d'achats",
            "marge qui touche zéro",
            "période en retard",
            "période sans achat",
            "une seule bonne année",
            "une seule année",
        ],
    )
    def test_each_condition_refuses_alone(self, trial: Trial) -> None:
        assert not succeeds(trial)

    def test_years_that_win_and_lose_in_turn_prove_nothing(self) -> None:
        """En avance sur les deux périodes et sans la meilleure année, mais quatre ans sur 14."""
        good = {2013, 2015, 2020, 2022}
        moments = _history(
            lambda sector, _, m: replace(
                m, gain=(0.9 if m.day.year in good else -0.25) if sector >= 8 else 0.0
            )
        )
        trial = _found(moments)["S11"]
        assert trial.judged is not None and all(p and p.lead > 0 for p in trial.judged_periods)
        assert (without_best_year(trial.judged) or 0) > 0 and trial.judged.low < 0
        assert not trial.is_kept

    @pytest.mark.parametrize(("companies", "is_kept"), [(4, True), (3, False)])
    def test_below_a_hundred_purchases_nothing_succeeds(
        self, companies: int, is_kept: bool
    ) -> None:
        """28 mois : quatre achats par mois en font 112, trois en font 84."""

        def change(sector: int, n: int, moment: Moment) -> Moment:
            is_chosen = sector == 9 and n < companies
            return replace(moment, signals={_RESULTS: n}, is_sound=is_chosen, gain=0.2 * is_chosen)

        # Le rang de la réaction ne garde que les trois dernières : elles sont mises à égalité.
        moments = [replace(m, signals={_RESULTS: 1.0}) for m in _history(change)]
        trial = _found(moments)["R4"]
        assert trial.whole.count == companies * len(_MONTHS) and trial.is_kept is is_kept

    def test_the_year_removed_is_the_one_that_brought_the_most(self) -> None:
        """Deux achats à +10 % rapportent plus qu'un seul à +15 %."""
        gains = ((1, 2015, 0.10), (2, 2015, 0.10), (3, 2016, 0.15), (4, 2017, -0.05))
        bought = [_moment(cik, date(year, 3, 28), gain=gain) for cik, year, gain in gains]
        result = measure(bought, lambda _: -0.005)
        assert result is not None and without_best_year(result) == pytest.approx(0.05)
        alone = measure(bought[:2], lambda _: 0.0)
        assert alone is not None and without_best_year(alone) is None
