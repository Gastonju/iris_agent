"""Tests du tri des idées : ce qui passe, ce qui écarte, et ce qui contredit."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import date, timedelta

import pytest

from modules.portfolio.entities.company_accounts import Figure, Rejection
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.idea import (
    Announcement,
    Candidate,
    Doubt,
    Idea,
    Listing,
    Obstacle,
    TradedPrice,
)
from modules.portfolio.entities.statement import StatementHistory
from modules.portfolio.use_cases.find_ideas import choose_ideas, find_ideas
from modules.portfolio.use_cases.follow_prices import (
    measure_decline,
    measure_gain,
    moves_together,
)
from modules.portfolio.use_cases.identify_theme import Theme, identify_theme
from modules.portfolio.use_cases.prepare_statements import prepare_history
from modules.portfolio.use_cases.read_guidance import Guidance, read_guidance
from tests._ideas import (
    APPLE,
    FILING,
    LAST_DAY,
    MICROSOFT,
    candidate,
    idea,
    listing,
    prices,
    quarters,
)
from tests._statements import TODAY, filed_quarters, filed_years

_M = 1e6


def _only(found: Candidate) -> Idea:
    (kept,) = find_ideas([found], TODAY).ideas
    return kept


def _obstacles(found: Candidate) -> set[Obstacle]:
    search = find_ideas([found], TODAY)
    assert search.steps.fallen == 1, search.steps
    assert bool(search.ideas) is not bool(search.steps.obstacles)
    return set(search.steps.obstacles)


def _doubts(history: StatementHistory) -> dict[Doubt, float | None]:
    return {a.doubt: a.value for a in _only(candidate(history=history)).arguments}


def _said(text: str, day: date = date(2026, 11, 4)) -> tuple[Announcement, ...]:
    return (Announcement(day, text, FILING),)


class TestFacts:
    """Une idée dit exactement ce que disent les comptes et les cours."""

    def test_every_fact_shown(self) -> None:
        found = _only(candidate())
        assert (found.growth, found.growth_before) == pytest.approx((0.6, 0.5))
        assert (found.margin, found.margin_before) == pytest.approx((0.2, 0.2))
        assert (found.revenue, found.currency) == (160 * _M, "USD")
        assert found.quarter_end == date(2026, 9, 30)
        assert (found.accounts_day, found.announcement_day) == (
            date(2026, 11, 5),
            date(2026, 11, 4),
        )
        assert (found.price_day, found.price) == (LAST_DAY, prices()[LAST_DAY].close)
        assert found.high_day <= date(2026, 10, 10)
        assert found.fall == pytest.approx(-0.4, abs=0.04)
        assert found.least_growth == pytest.approx(0.3)
        assert [a.doubt for a in found.arguments] == [Doubt.UNKNOWN_CAUSE]
        assert (found.guidance_raised, found.backlog_growth) == (False, None)

    def test_sources_are_the_official_pages(self) -> None:
        found = _only(candidate())
        assert found.accounts_source == "https://example.com/trimestre"
        assert found.announcement_source == FILING

    def test_support_of_the_management_and_of_the_orders(self) -> None:
        history = quarters({"order_backlog": 30 * _M}, {"order_backlog": 20 * _M})
        said = _said("Company raises full-year 2026 guidance")
        found = _only(candidate(history=history, announcements=said))
        assert found.guidance_raised
        assert found.backlog_growth == pytest.approx(0.5)

    def test_next_accounts_follow_the_legal_deadline(self) -> None:
        # Le prochain trimestre ferme l'année : la loi laisse alors trois mois, et non 45 jours.
        filed = filed_quarters(*({"revenue": 1.0} for _ in range(9)))
        years = filed_years({"revenue": 1.0})
        closing = replace(quarters(), years=prepare_history(years, filed, TODAY).years)
        assert _only(candidate(history=closing)).next_accounts_by == date(2027, 3, 30)
        earlier = replace(closing.years[0], end=date(2026, 6, 30))
        middle = replace(closing, years=(earlier,))
        assert _only(candidate(history=middle)).next_accounts_by == date(2027, 2, 13)
        # Sans exercice connu, la date la plus tardive : ne jamais annoncer un retard à tort.
        assert _only(candidate()).next_accounts_by == date(2027, 3, 30)


class TestSteps:
    """Chaque étape écarte les sociétés qu'elle doit écarter."""

    def _steps(self, found: Candidate, today: date = TODAY) -> tuple[int, int, int, int]:
        search = find_ideas([found], today)
        steps = search.steps
        return steps.examined, steps.growing, steps.fallen, len(search.ideas)

    def test_company_that_passes(self) -> None:
        assert self._steps(candidate()) == (1, 1, 1, 1)

    def test_nobody(self) -> None:
        search = find_ideas([], TODAY)
        assert (search.ideas, search.steps.examined) == ((), 0)

    @pytest.mark.parametrize(
        ("sales", "growing"), [((125,), 0), ((126,), 1)], ids=["25 %", "un peu plus"]
    )
    def test_growth_must_exceed_a_quarter(self, sales: tuple[float], growing: int) -> None:
        history = quarters(sales=(*sales, 110, 105, 100, 100, 100, 100, 100, 80))
        assert self._steps(candidate(history=history))[:2] == (1, growing)

    @pytest.mark.parametrize(("last", "fallen"), [(80.0, 0), (60.0, 1)])
    def test_fall_must_be_large(self, last: float, fallen: int) -> None:
        found = candidate(listings=(listing(last=last),))
        assert self._steps(found)[:3] == (1, 1, fallen)

    def test_small_company_is_left_out(self) -> None:
        small = quarters(sales=(24, 22, 20, 18, 15, 15, 15, 15, 12))
        assert self._steps(candidate(history=small))[0] == 0

    def test_old_quarter_is_left_out(self) -> None:
        # Le dernier trimestre a fini le 30 septembre : 150 jours plus tard, il ne compte plus.
        fresh = date(2026, 9, 30) + timedelta(150)
        moved = {day + (fresh - LAST_DAY): price for day, price in prices().items()}
        found = candidate(listings=(Listing("ABC", APPLE, moved),))
        assert self._steps(found, fresh)[0] == 1
        assert self._steps(found, fresh + timedelta(1))[0] == 0

    def test_price_older_than_a_week_is_left_out(self) -> None:
        assert self._steps(candidate(), LAST_DAY + timedelta(7))[0] == 1
        assert self._steps(candidate(), LAST_DAY + timedelta(8))[0] == 0

    def test_share_hardly_traded_in_europe_is_left_out(self) -> None:
        quiet = {day: replace(price, turnover=999.0) for day, price in prices().items()}
        assert self._steps(candidate(listings=(Listing("ABC", APPLE, quiet),)))[0] == 0

    def test_most_traded_share_gives_the_price(self) -> None:
        busy = {day: replace(price, turnover=9_000.0) for day, price in prices(2).items()}
        both = (listing(), Listing("XYZ", MICROSOFT, busy))
        for listings in (both, both[::-1]):
            found = _only(candidate(listings=listings))
            assert (found.ticker, found.isin) == ("XYZ", MICROSOFT)

    def test_other_currency_or_no_accounts(self) -> None:
        history = quarters()
        canadian = tuple(replace(q, currency="CAD") for q in history.quarters)
        assert self._steps(candidate(history=replace(history, quarters=canadian)))[0] == 0
        assert self._steps(candidate(history=StatementHistory()))[0] == 0
        assert self._steps(candidate(listings=()))[0] == 0

    def test_unexplained_jump_makes_the_fall_unknown(self) -> None:
        cut = {
            day: replace(price, close=price.close / (2 if day >= date(2026, 11, 2) else 1))
            for day, price in prices(last=100.0).items()
        }
        found = Listing("ABC", APPLE, cut)
        assert self._steps(candidate(listings=(found,)))[0] == 0
        split = PriceJump(date(2026, 10, 30), date(2026, 11, 2), Verdict.SPLIT, 2.0)
        # Une division d'actions n'est pas une chute.
        explained = replace(found, jumps=(split,))
        assert self._steps(candidate(listings=(explained,)))[:3] == (1, 1, 0)


class TestObstacles:
    """Une seule raison visible suffit, et un chiffre absent en est une."""

    @pytest.mark.parametrize(
        ("now", "year_ago", "expected"),
        [
            ({"diluted_shares": 11.1 * _M}, {}, Obstacle.DILUTION),
            # Un regroupement d'actions cacherait celles qui viennent d'être créées.
            ({"diluted_shares": 1.5 * _M}, {}, Obstacle.UNCLEAR_ACCOUNTS),
            ({"operating_cash_flow": -1.0}, {}, Obstacle.CASH_GOES_OUT),
            ({"operating_cash_flow": None}, {}, Obstacle.UNCLEAR_ACCOUNTS),
            ({"goodwill": 101 * _M}, {}, Obstacle.BOUGHT_GROWTH),
            ({"goodwill": 60 * _M}, {"goodwill": None}, Obstacle.BOUGHT_GROWTH),
            ({"assets": None}, {}, Obstacle.UNCLEAR_ACCOUNTS),
            ({"operating_profit": 28 * _M}, {}, Obstacle.FALLING_MARGIN),
            ({"operating_profit": None}, {}, Obstacle.UNCLEAR_ACCOUNTS),
            ({}, {"operating_profit": None}, Obstacle.UNCLEAR_ACCOUNTS),
            ({"order_backlog": 9 * _M}, {"order_backlog": 10 * _M}, Obstacle.FALLING_BACKLOG),
        ],
    )
    def test_one_reason(
        self,
        now: Mapping[str, float | None],
        year_ago: Mapping[str, float | None],
        expected: Obstacle,
    ) -> None:
        assert _obstacles(candidate(history=quarters(now, year_ago))) == {expected}

    @pytest.mark.parametrize(
        ("now", "year_ago"),
        [
            ({"diluted_shares": 11 * _M}, {}),
            ({"diluted_shares": 8 * _M}, {}),
            ({"goodwill": 100 * _M}, {}),
            ({"goodwill": None}, {"goodwill": None}),
            ({"operating_profit": 28.8 * _M}, {}),
            ({"order_backlog": 10 * _M}, {"order_backlog": 10 * _M}),
            ({"order_backlog": 10 * _M}, {}),
        ],
    )
    def test_just_inside_the_limits(
        self, now: Mapping[str, float | None], year_ago: Mapping[str, float | None]
    ) -> None:
        assert _obstacles(candidate(history=quarters(now, year_ago))) == set()

    def test_doubtful_goodwill_is_not_zero(self) -> None:
        history = quarters({"goodwill": None})
        rejected = {Figure.GOODWILL: Rejection.SELF_CONTRADICTED}
        latest = replace(history.quarters[0], rejected=rejected)
        doubtful = replace(history, quarters=(latest, *history.quarters[1:]))
        assert _obstacles(candidate(history=doubtful)) == {Obstacle.UNCLEAR_ACCOUNTS}

    def test_operating_loss(self) -> None:
        loss = quarters({"operating_profit": -1.0 * _M}, {"operating_profit": -5.0 * _M})
        assert _obstacles(candidate(history=loss)) == {Obstacle.OPERATING_LOSS}

    @pytest.mark.parametrize(
        ("before", "expected"),
        [(165, {Obstacle.SLOWING_GROWTH}), (162, set())],
        ids=["5 points", "2 points"],
    )
    def test_growth_that_slows_down(self, before: float, expected: set[Obstacle]) -> None:
        history = quarters(sales=(160, before, 140, 130, 100, 100, 100, 100, 80))
        assert _obstacles(candidate(history=history)) == expected

    def test_fourth_quarter_uses_the_share_count_of_the_one_before(self) -> None:
        rows = [
            {
                "revenue": amount * _M,
                "operating_profit": amount * _M / 5,
                "operating_cash_flow": _M,
                "assets": 1_000 * _M,
            }
            for amount in (160, 150, 140, 130, 100, 100, 100, 100, 80)
        ]
        for rank, shares in ((1, 13.0), (5, 10.0)):
            rows[rank]["diluted_shares"] = shares * _M
        history = prepare_history(None, filed_quarters(*rows), TODAY)
        assert _obstacles(candidate(history=history)) == {Obstacle.DILUTION}

    def test_extra_week_is_not_growth(self) -> None:
        rows = [
            {"revenue": amount * _M, "operating_profit": amount * _M / 5, "diluted_shares": _M}
            | {"operating_cash_flow": _M, "assets": 1_000 * _M}
            for amount in (160, 150, 140, 130, 100, 100, 100, 100, 80)
        ]
        history = prepare_history(None, filed_quarters(*rows, days=(98,)), TODAY)
        assert _obstacles(candidate(history=history)) == {Obstacle.UNCLEAR_ACCOUNTS}

    @pytest.mark.parametrize("sic", ["6022", "6331", "6211", "6798"])
    def test_businesses_without_sales(self, sic: str) -> None:
        assert _obstacles(candidate(sic=sic)) == {Obstacle.OTHER_BUSINESS}

    @pytest.mark.parametrize(
        ("announcements", "expected"),
        [
            ((), Obstacle.NO_ANNOUNCEMENT),
            (_said("Results", date(2026, 9, 30)), Obstacle.NO_ANNOUNCEMENT),
            (_said("Company lowers its full-year outlook"), Obstacle.LOWERED_GUIDANCE),
            # Annoncé avant les comptes, et effacé par une annonce plus récente : lu quand même.
            (
                (*_said("We are lowering our guidance", date(2026, 10, 10)), *_said("Results")),
                Obstacle.LOWERED_GUIDANCE,
            ),
            (_said("Preliminary results", date(2026, 12, 6)), Obstacle.NEWER_ANNOUNCEMENT),
        ],
    )
    def test_announcements(
        self, announcements: tuple[Announcement, ...], expected: Obstacle
    ) -> None:
        assert _obstacles(candidate(announcements=announcements)) == {expected}

    def test_every_reason_is_counted(self) -> None:
        both = candidate(history=quarters({"diluted_shares": 20 * _M, "goodwill": 500 * _M}))
        steps = find_ideas([both, candidate("2", history=quarters({"assets": None}))], TODAY).steps
        assert steps.obstacles == {
            Obstacle.DILUTION: 1,
            Obstacle.BOUGHT_GROWTH: 1,
            Obstacle.UNCLEAR_ACCOUNTS: 1,
        }


class TestDoubts:
    """Ce qui contredit l'idée est toujours là, le plus fort en premier."""

    def test_nothing_known_is_said_too(self) -> None:
        assert _doubts(quarters()) == {Doubt.UNKNOWN_CAUSE: None}

    def test_sales_that_only_come_back(self) -> None:
        found = _doubts(quarters(sales=(160, 150, 140, 130, 100, 100, 100, 100, 150)))
        assert found[Doubt.REBOUND] == pytest.approx(160 / 150 - 1)
        above = quarters(sales=(160, 150, 140, 130, 100, 100, 100, 100, 145))
        assert Doubt.REBOUND not in _doubts(above)

    @pytest.mark.parametrize(
        ("figure", "doubt"),
        [("receivables", Doubt.UNPAID_SALES), ("inventory", Doubt.PILING_STOCKS)],
    )
    def test_what_grows_faster_than_the_sales(self, figure: str, doubt: Doubt) -> None:
        assert _doubts(quarters({figure: 80 * _M}, {figure: 40 * _M}))[doubt] == 1.0
        assert doubt not in _doubts(quarters({figure: 80 * _M}, {figure: 44 * _M}))
        # Deux fois plus de presque rien ne dit rien.
        assert doubt not in _doubts(quarters({figure: 20 * _M}, {figure: 10 * _M}))

    @pytest.mark.parametrize(
        ("profit", "cash", "expected"),
        [
            (100.0, 100.0, 4.0),
            (100.0, 200.0, None),
            (-50.0, 100.0, "sans chiffre"),
            # Une société en perte qui a plus d'argent que de dettes ne doit rien.
            (-50.0, 600.0, None),
        ],
    )
    def test_debt(self, profit: float, cash: float, expected: float | str | None) -> None:
        year = {
            "revenue": 1_000.0,
            "operating_profit": profit,
            "depreciation_amortization": 0.0,
            "debt": 500.0,
            "cash": cash,
        }
        years = prepare_history(filed_years(year), None, TODAY).years
        found = _doubts(replace(quarters(), years=years, trailing_years=()))
        assert (Doubt.HEAVY_DEBT in found) is (expected is not None)
        if isinstance(expected, float):
            assert found[Doubt.HEAVY_DEBT] == expected

    def _with_neighbours(self, last: float, count: int, sic: str = "3672") -> list[Doubt]:
        steady = quarters(sales=(100,) * 9)
        others = [
            candidate(f"9{i}", sic=sic, history=steady, listings=(listing(seed=i, last=last),))
            for i in range(count)
        ]
        (found,) = find_ideas([candidate(), *others], TODAY).ideas
        return [argument.doubt for argument in found.arguments]

    def test_whole_sector(self) -> None:
        assert self._with_neighbours(60.0, 4) == [Doubt.WHOLE_SECTOR, Doubt.UNKNOWN_CAUSE]
        assert self._with_neighbours(95.0, 4) == [Doubt.UNKNOWN_CAUSE]
        # Trop peu de voisins, ou un autre métier, même proche : rien à en dire.
        assert self._with_neighbours(60.0, 4, "3822") == [Doubt.UNKNOWN_CAUSE]
        assert self._with_neighbours(60.0, 3) == [Doubt.UNKNOWN_CAUSE]
        assert self._with_neighbours(60.0, 4, "2834") == [Doubt.UNKNOWN_CAUSE]

    def test_strongest_first(self) -> None:
        history = quarters(
            {"receivables": 80 * _M, "inventory": 80 * _M},
            {"receivables": 40 * _M, "inventory": 40 * _M},
            sales=(160, 150, 140, 130, 100, 100, 100, 100, 150),
        )
        assert list(_doubts(history)) == [
            Doubt.REBOUND,
            Doubt.UNPAID_SALES,
            Doubt.PILING_STOCKS,
            Doubt.UNKNOWN_CAUSE,
        ]


class TestChoice:
    """Trois idées au plus, jamais deux fois le même pari, et le même ordre pour tous."""

    def test_order(self) -> None:
        backlog = quarters({"order_backlog": 30 * _M}, {"order_backlog": 20 * _M})
        raised = _said("Raises full-year guidance")
        large = quarters(sales=tuple(2 * sale for sale in (160, 150, 140, 130, *(100,) * 5)))
        candidates = [
            candidate("plain", 1),
            candidate("large", 2, history=large),
            candidate("raised", 3, announcements=raised),
            candidate("both", 4, announcements=raised, history=backlog),
        ]
        expected = ["both", "raised", "large", "plain"]
        for given in (candidates, candidates[::-1]):
            assert [found.company for found in find_ideas(given, TODAY).ideas] == expected

    def test_shares_that_move_together_are_one_bet(self) -> None:
        twins = [candidate("1", 1), candidate("2", 1), candidate("3", 7)]
        found = {i.company: i.moves_with for i in find_ideas(twins, TODAY).ideas}
        assert found == {"1": ("2",), "2": ("1",), "3": ()}

    def test_shares_impossible_to_compare_are_one_bet(self) -> None:
        # Trop peu de jours en commun pour savoir : la prudence est de ne pas montrer les deux.
        short = Listing("NEW", MICROSOFT, prices(5, days=100))
        search = find_ideas([candidate("1", 1), candidate("2", listings=(short,))], TODAY)
        assert [found.moves_with for found in search.ideas] == [("2",), ("1",)]

    def test_three_at_most_and_different(self) -> None:
        ideas = [
            idea("1", moves_with=("2",)),
            idea("2", moves_with=("1", "3")),
            idea("3", moves_with=("2",)),
            idea("4"),
            idea("5"),
        ]
        assert [found.company for found in choose_ideas(ideas)] == ["1", "3", "4"]
        assert choose_ideas([]) == ()


class TestPrices:
    """Une chute ou un gain mesuré est juste, ou absent."""

    @staticmethod
    def _series(*closes: float) -> dict[date, float]:
        first = LAST_DAY - timedelta(len(closes) - 1)
        return {first + timedelta(index): close for index, close in enumerate(closes)}

    def test_one_wrong_price_does_not_invent_a_fall(self) -> None:
        found = measure_decline(self._series(*[100.0] * 40, 135.0, *[100.0] * 40), ())
        assert found is not None
        assert (found.high, found.fall) == (100.0, 0.0)

    def test_highest_price_is_not_below_the_last_one(self) -> None:
        found = measure_decline(self._series(*[100.0] * 70, 101.0, 102.0), ())
        assert found is not None
        assert (found.price, found.high, found.fall) == (102.0, 102.0, 0.0)

    def test_too_few_prices(self) -> None:
        assert measure_decline(self._series(*[100.0] * 59), ()) is None
        assert measure_decline(self._series(*[100.0] * 60), ()) is not None
        assert measure_decline({}, ()) is None

    def test_older_high_is_forgotten(self) -> None:
        found = measure_decline(self._series(*[130.0] * 20, *[100.0] * 184), ())
        assert found is not None
        assert found.high == 100.0

    def test_gain_between_two_days(self) -> None:
        series = self._series(100.0, 105.0, 110.0, 120.0)
        first = min(series)
        found = measure_gain(series, (), first, first + timedelta(2))
        assert found is not None
        assert (found.day, found.value) == (first + timedelta(2), pytest.approx(0.1))

    def test_gain_uses_the_nearest_earlier_price_of_the_week(self) -> None:
        series = {date(2026, 12, 1): 100.0, date(2026, 12, 11): 110.0}
        found = measure_gain(series, (), date(2026, 12, 8), date(2026, 12, 13))
        assert found is not None
        assert (found.day, found.value) == (date(2026, 12, 11), pytest.approx(0.1))
        assert measure_gain(series, (), date(2026, 12, 9), date(2026, 12, 13)) is None
        assert measure_gain(series, (), date(2026, 12, 1), date(2026, 12, 19)) is None

    def test_gain_across_a_split(self) -> None:
        series = self._series(100.0, 100.0, 55.0)
        days = sorted(series)
        split = PriceJump(days[1], days[2], Verdict.SPLIT, 2.0)
        found = measure_gain(series, (split,), days[0], days[2])
        assert found is not None
        assert found.value == pytest.approx(0.1)
        assert measure_gain(series, (), days[0], days[2]) is None

    def test_two_months_without_prices_are_not_one_step(self) -> None:
        # Les deux actions ont pris 30 % pendant le trou : un hasard, pas un lien.
        first, second = (
            {
                day: price.close * (1.3 if day > date(2026, 6, 1) else 1)
                for day, price in prices(seed).items()
                if not date(2026, 4, 1) <= day <= date(2026, 6, 1)
            }
            for seed in (1, 7)
        )
        found = moves_together((first, ()), (second, ()))
        assert found is not None
        assert abs(found) < 0.4

    def test_correlation(self) -> None:
        def closes(seed: int) -> dict[date, float]:
            return {day: price.close for day, price in prices(seed).items()}

        same = moves_together((closes(1), ()), (closes(1), ()))
        assert same == pytest.approx(1.0)
        other = moves_together((closes(1), ()), (closes(7), ()))
        assert other is not None
        assert abs(other) < 0.4
        assert moves_together((closes(1), ()), (dict(list(closes(7).items())[-60:]), ())) is None
        flat = dict.fromkeys(closes(1), 100.0)
        assert moves_together((closes(1), ()), (flat, ())) is None
        assert moves_together((closes(1), ()), ({}, ())) is None


class TestGuidance:
    """Phrases lues dans de vraies annonces : la mention affichée doit être vraie à chaque fois."""

    @pytest.mark.parametrize(
        "text",
        [
            "Raises Full Year 2026 Financial Guidance, and Increases Quarterly Dividend by 12%",
            "we are once again raising our full-year outlook.",
            "Increased 2026 Revenue Guidance Range to $20.6 billion - $21.0 billion",
            "STRENGTHENS EARNINGS OUTLOOK",
            "Raising Low-End of Full Year 2026 Financial Guidance Ranges",
        ],
    )
    def test_raised(self, text: str) -> None:
        assert read_guidance([text]) is Guidance.RAISED

    @pytest.mark.parametrize(
        "text",
        [
            "Meeting increased customer demand with strong service; mixed economic forecast.",
            "First Quarter Revenue Increased 51% From Prior Year, Exceeding Guidance Range",
            "third-quarter performance increases our confidence in the full-year outlook",
            "increases the risks to the outlook that we have provided",
            "will result in increased production levels over time, supporting a strong outlook",
            "Increased 2026 disposition volume guidance to a new range",
            "Raises 2026 capital expenditure guidance",
            "reaffirms its full-year outlook",
            "Sales increased 12%.\nOutlook",
            "",
        ],
    )
    def test_not_said(self, text: str) -> None:
        assert read_guidance([text]) is Guidance.UNSAID

    @pytest.mark.parametrize(
        "text",
        [
            "we are lowering our full-year adjusted operating income and free cash flow guidance.",
            "the Company has withdrawn its previously issued guidance",
            "Third quarter revenue was below the low end of our guidance",
            "2026 product sales guidance lowered as launch ramps more gradually",
            "has suspended its full year 2026 financial guidance.",
            # Les deux à la fois : la mauvaise nouvelle l'emporte.
            "Raises 2026 margin outlook. The Company is reducing its revenue outlook.",
        ],
    )
    def test_lowered(self, text: str) -> None:
        assert read_guidance(["Raises guidance", text]) is Guidance.LOWERED

    def test_table_below_is_not_a_bad_news(self) -> None:
        text = "See the table below for our guidance. Raises full-year guidance."
        assert read_guidance([text]) is Guidance.RAISED


@pytest.mark.parametrize(
    ("sic", "theme"),
    [
        ("3674", Theme.ELECTRONICS),
        ("3559", Theme.ELECTRONICS),
        ("7372", Theme.SOFTWARE),
        ("2834", Theme.HEALTH),
        ("3841", Theme.HEALTH),
        ("1311", Theme.ENERGY),
        ("4911", Theme.ENERGY),
        ("1700", Theme.INDUSTRY),
        ("3334", Theme.MATERIALS),
        ("2844", Theme.CONSUMER),
        ("5331", Theme.CONSUMER),
        ("4512", Theme.TRANSPORT),
        ("4813", Theme.MEDIA),
        ("6798", Theme.OTHER),
        ("", Theme.OTHER),
        ("36x4", Theme.OTHER),
    ],
)
def test_theme(sic: str, theme: Theme) -> None:
    assert identify_theme(sic) is theme


def test_price_is_the_one_of_the_last_day() -> None:
    assert prices()[LAST_DAY] == TradedPrice(pytest.approx(60.0), 5_000.0)  # type: ignore[arg-type]
