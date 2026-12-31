"""Tests du tri des idées : ce qui passe, ce qui écarte, et ce qui contredit."""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, timedelta
from itertools import pairwise

import pytest

from modules.portfolio.entities.company_accounts import Figure, Rejection
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.idea import (
    Announcement,
    Argument,
    Candidate,
    CompanyEvent,
    Doubt,
    EventKind,
    Idea,
    Listing,
    Market,
    Obstacle,
    SalesForecast,
    SearchSteps,
    Theme,
    TradedPrice,
)
from modules.portfolio.entities.official_filing import OfficialFiling
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.entities.statement import StatementHistory
from modules.portfolio.use_cases.count_bets import count_bets
from modules.portfolio.use_cases.expect_growth import price_of_cash
from modules.portfolio.use_cases.find_ideas import (
    choose_ideas,
    find_ideas,
    growing_and_fallen,
    has_fallen,
)
from modules.portfolio.use_cases.follow_prices import (
    Decline,
    measure_decline,
    measure_gain,
    moves_together,
)
from modules.portfolio.use_cases.identify_theme import identify_theme
from modules.portfolio.use_cases.prepare_statements import prepare_history
from modules.portfolio.use_cases.read_events import read_events
from modules.portfolio.use_cases.read_guidance import Guidance, read_guidance
from tests._ideas import (
    APPLE,
    FILING,
    LAST_DAY,
    MICROSOFT,
    candidate,
    filed,
    foreign,
    foreign_idea,
    idea,
    listing,
    prices,
    proven_idea,
    quarters,
)
from tests._statements import TODAY, filed_quarters, filed_years, quoted

_M = 1e6


def _only(found: Candidate) -> Idea:
    (kept,) = find_ideas([found], TODAY).ideas
    return kept


def _filed_on(quarter_out: date, year_end: date) -> StatementHistory:
    """Comptes sans défaut au 30 septembre 2026, sortis ce jour-là, avec un exercice connu.

    Le rapport de cet exercice est sorti 40 jours après sa fin.
    """
    known = quarters()
    (year,) = prepare_history(filed_years({"revenue": 1.0}), None, TODAY).years
    year_filing = replace(year.filing, published=year_end + timedelta(40))
    return replace(
        known,
        quarters=tuple(
            replace(q, filing=replace(q.filing, published=quarter_out)) for q in known.quarters
        ),
        years=(replace(year, end=year_end, filing=year_filing),),
    )


def _obstacles(found: Candidate) -> set[Obstacle]:
    search = find_ideas([found], TODAY)
    steps = search.steps[Market.AMERICAN]
    assert steps.fallen == 1, steps
    assert bool(search.ideas) is not bool(steps.obstacles)
    return set(steps.obstacles)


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
        assert found.period_end == date(2026, 9, 30)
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

    @pytest.mark.parametrize(
        ("quarter_out", "year_end", "expected", "limit"),
        [
            # Sortis 36 jours après leur trimestre, et le suivant finit 91 jours plus tard.
            (date(2026, 11, 5), date(2026, 6, 30), date(2027, 2, 4), date(2027, 2, 13)),
            # La veille du dernier jour que la loi laisse, puis ce jour : il ne dit rien de plus.
            (date(2026, 11, 13), date(2026, 6, 30), date(2027, 2, 12), date(2027, 2, 13)),
            (date(2026, 11, 14), date(2026, 6, 30), None, date(2027, 2, 13)),
            # Les prochains sont ceux de l'année : le dernier rapport annuel est sorti en 40 jours.
            (date(2026, 11, 5), date(2025, 12, 31), date(2027, 2, 8), date(2027, 3, 30)),
            # Les derniers étaient ceux de l'année : rien ne dit le délai d'un simple trimestre.
            (date(2026, 11, 5), date(2026, 9, 30), None, date(2027, 2, 13)),
        ],
        ids=["usual", "just in time", "last legal day", "yearly", "after the yearly ones"],
    )
    def test_next_accounts_are_expected_after_the_usual_delay(
        self, quarter_out: date, year_end: date, expected: date | None, limit: date
    ) -> None:
        found = _only(candidate(history=_filed_on(quarter_out, year_end)))
        assert (found.next_accounts_expected, found.next_accounts_by) == (expected, limit)

    def test_a_day_already_passed_is_no_longer_expected(self) -> None:
        history, due = _filed_on(date(2026, 11, 5), date(2026, 6, 30)), date(2027, 2, 4)
        for today, expected in ((due - timedelta(1), due), (due, None)):
            moved = {day + (today - LAST_DAY): price for day, price in prices().items()}
            listings = (Listing("ABC", APPLE, moved),)
            found = find_ideas([candidate(history=history, listings=listings)], today)
            assert found.ideas[0].next_accounts_expected == expected

    def test_a_share_that_fell_can_be_higher_than_a_year_ago(self) -> None:
        high = date(2026, 10, 1)
        rising = {
            day: replace(price, close=price.close * 0.4 ** (max(0, (high - day).days) / 281))
            for day, price in prices().items()
        }
        found = _only(candidate(listings=(Listing("ABC", APPLE, rising),)))
        year_ago = rising[LAST_DAY - timedelta(365)].close
        assert found.fall == pytest.approx(-0.4, abs=0.04)
        assert found.year_change == pytest.approx(found.price / year_ago - 1)
        assert found.year_change is not None and found.year_change > 0.4
        assert found.arguments[-1] == Argument(Doubt.STILL_HIGH, found.year_change)

    def test_the_change_over_a_year_is_exact_or_unknown(self) -> None:
        split = PriceJump(date(2026, 4, 1), date(2026, 4, 2), Verdict.SPLIT, 2.0)
        doubled = {
            day: replace(price, close=price.close * (1 if day >= split.first_new_day else 2))
            for day, price in prices().items()
        }
        known = _only(candidate()).year_change
        proven = Listing("ABC", APPLE, doubled, (split,))
        assert _only(candidate(listings=(proven,))).year_change == pytest.approx(known)
        # Rien n'explique ce saut : « au pire » n'est pas une réponse, et la chute reste juste.
        found = _only(candidate(listings=(replace(proven, jumps=()),)))
        assert (found.year_change, found.fall) == (None, _only(candidate()).fall)
        young = {day: p for day, p in prices().items() if day > LAST_DAY - timedelta(300)}
        assert _only(candidate(listings=(Listing("NEW", APPLE, young),))).year_change is None


class TestPrice:
    """Ce que son prix suppose : les chiffres de sa fiche, ou « inconnu »."""

    # Chaque trimestre : 20 M$ encaissés, 5 M$ d'équipements, 12 M$ de bénéfice.
    _RICHER = {"capex": 5 * _M, "net_income": 12 * _M}

    def _history(self, cash_of_the_past: float = 0.05, **figures: float | None) -> StatementHistory:
        """Une marge et un argent libre de 5 % des ventes par le passé, bien plus hauts ce jour."""
        past = (
            {
                "revenue": sales * _M,
                "operating_profit": sales * _M * 0.05,
                "operating_cash_flow": sales * _M * cash_of_the_past,
                "capex": 0.0,
            }
            for sales in (400, 360, 300)
        )
        # La dernière année est la somme de ses quatre trimestres, sinon elle est écartée.
        latest = {
            "revenue": 430 * _M,
            "operating_profit": 86 * _M,
            "operating_cash_flow": 80 * _M,
            "capex": 20 * _M,
        }
        steady = {
            **self._RICHER,
            "operating_cash_flow": 20 * _M,
            "diluted_shares": 10 * _M,
            "assets": 1_000 * _M,
            "goodwill": 50 * _M,
            **figures,
        }
        known = {name: value for name, value in steady.items() if value is not None}
        quarters = (
            {**known, "revenue": sales * _M, "operating_profit": sales * _M * 0.2}
            for sales in (160, 150, 140, 130, 100, 100, 100, 100, 80)
        )
        return prepare_history(filed_years(latest, *past), filed_quarters(*quarters), TODAY)

    def _paid(self, price: str, history: StatementHistory | None = None, **changes: object) -> Idea:
        """Idée d'une société dont l'action a ce prix."""
        base = candidate(history=history or self._history(), quote=quoted(price, one_share=True))
        found = replace(base, **changes)  # type: ignore[arg-type]
        return find_ideas([found], TODAY, quote_rates=RateBook((), {})).ideas[0]

    def test_an_unusual_year_is_said(self) -> None:
        # Les douze mois du prix, 60 M$ sur 580 M$ de ventes, et non le dernier exercice.
        assert self._paid("120").unusual_cash == pytest.approx(60 / 580 / 0.05)
        ordinary = self._paid("120", self._history(cash_of_the_past=0.1))
        assert ordinary.unusual_cash is None and ordinary.needed_growth is not None

    def test_a_missing_quarter_leaves_the_last_full_year(self) -> None:
        """La carte dira alors jusqu'à quel jour vont ces chiffres."""
        history = self._history()
        gap = replace(
            history,
            quarters=(*history.quarters[:3], *history.quarters[4:]),
            trailing_years=(),
        )
        found = self._paid("120", gap)
        assert (found.period_end, found.twelve_months_end) == (
            date(2026, 9, 30),
            date(2025, 12, 31),
        )
        assert found.free_cash_flow == 60 * _M

    def test_without_its_free_cash_its_earnings_are_used(self) -> None:
        found = self._paid("120", self._history(capex=None))
        assert found.is_from_profit and not self._paid("120").is_from_profit
        assert found.free_cash_flow is None
        # L'action vaut vingt-cinq fois ses bénéfices d'un an.
        assert found.needed_growth is not None
        assert price_of_cash(found.needed_growth, 0.09) == pytest.approx(25)

    def test_what_was_done_is_known_without_a_price(self) -> None:
        priced, unpriced = self._paid("120"), self._paid("120", quote=None)
        assert unpriced.needed_growth is None and priced.needed_growth is not None
        assert unpriced.actual_growth == priced.actual_growth is not None
        assert unpriced.actual_years == priced.actual_years == 3

    def test_the_card_says_the_same_as_the_company_sheet(self) -> None:
        found = self._paid("120")
        assert found.net_margin == pytest.approx(12 / 160)
        assert found.free_cash_flow == 60 * _M
        assert found.twelve_months_end == found.period_end
        assert found.cash_yield == pytest.approx(60 / 1_200)
        # L'action vaut vingt fois l'argent libre d'un an : la croissance trouvée doit le redonner.
        assert found.needed_growth is not None
        assert price_of_cash(found.needed_growth, 0.09) == pytest.approx(20)

    def test_everything_known_becomes_an_argument(self) -> None:
        """Le code du métier, l'annonce, les marges et les salaires arrivent jusqu'aux arguments."""
        found = self._paid(
            "400",
            self._history(stock_compensation=8 * _M),
            sic="3334",
            announcements=_said(
                "For the fourth quarter of 2026, the Company expects total revenue to be in the "
                "range of $150 million to $155 million."
            ),
        )
        assert found.forecast == SalesForecast(150 * _M, 155 * _M, 130 * _M)
        assert found.least_growth == pytest.approx(150 / 130 - 1)
        assert [argument.doubt for argument in found.arguments] == [
            Doubt.DEMANDING_PRICE,
            Doubt.GUIDED_SLOWDOWN,
            Doubt.COMMODITY_PRICE,
            Doubt.PEAK_MARGIN,
            Doubt.UNKNOWN_CAUSE,
            Doubt.PAID_IN_SHARES,
        ]

    def test_a_dearer_share_assumes_more(self) -> None:
        cheap, dear = self._paid("120"), self._paid("400")
        assert cheap.needed_growth is not None and dear.needed_growth is not None
        assert dear.needed_growth > cheap.needed_growth
        assert (cheap.actual_growth, cheap.actual_years) == (dear.actual_growth, dear.actual_years)

    def test_without_a_sure_price_nothing_is_guessed(self) -> None:
        found = self._paid("120")
        unknown = _only(candidate())
        assert (unknown.cash_yield, unknown.needed_growth) == (None, None)
        assert found.net_margin is not None and unknown.net_margin is None

    def test_what_the_middle_share_did_meanwhile(self) -> None:
        """Cinquante sociétés au moins : en dessous, le milieu ne dit rien de la bourse."""
        flat = {day: replace(price, close=100.0) for day, price in prices().items()}
        others = [
            candidate(str(n), listings=(Listing(f"T{n}", APPLE, flat),)) for n in range(2, 51)
        ]
        (found,) = find_ideas([candidate(), *others], TODAY).ideas
        assert found.market_change == 0.0
        (found,) = find_ideas([candidate(), *others[:-1]], TODAY).ideas
        assert found.market_change is None

    def test_the_others_are_measured_between_the_same_two_days(self) -> None:
        since = _only(candidate()).high_day
        steps = {
            day: replace(price, close=90.0 if day < since or day == LAST_DAY else 100.0)
            for day, price in prices().items()
        }
        others = [
            candidate(str(n), listings=(Listing(f"T{n}", APPLE, steps),)) for n in range(2, 52)
        ]
        (found,) = find_ideas([candidate(), *others], TODAY).ideas
        assert found.market_change == pytest.approx(-0.1)

    def test_a_price_that_jumped_for_no_known_reason_is_left_out(self) -> None:
        """Une action divisée sans qu'on le sache n'a pas perdu la moitié de sa valeur."""
        whole = {day: replace(price, close=100.0) for day, price in prices().items()}
        split = {
            day: replace(price, close=50.0 if day > date(2026, 10, 9) else 100.0)
            for day, price in prices().items()
        }
        others = [
            candidate(str(n), listings=(Listing(f"T{n}", APPLE, whole if n < 51 else split),))
            for n in range(2, 52)
        ]
        # Avec celle de l'idée, il reste cinquante actions, puis quarante-neuf.
        (found,) = find_ideas([candidate(), *others], TODAY).ideas
        assert found.market_change == 0.0
        (found,) = find_ideas([candidate(), *others[1:]], TODAY).ideas
        assert found.market_change is None


class TestSteps:
    """Chaque étape écarte les sociétés qu'elle doit écarter."""

    def _steps(self, found: Candidate, today: date = TODAY) -> tuple[int, int, int, int]:
        search = find_ideas([found], today)
        steps = search.steps.get(Market.AMERICAN, SearchSteps())
        return steps.examined, steps.growing, steps.fallen, len(search.ideas)

    def test_company_that_passes(self) -> None:
        assert self._steps(candidate()) == (1, 1, 1, 1)

    def test_nobody(self) -> None:
        search = find_ideas([], TODAY)
        assert (search.ideas, search.steps) == ((), {})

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

    def test_a_purchase_made_during_the_quarter_of_a_year_ago_counts(self) -> None:
        """Comme Sterling en 2026 : les ventes d'il y a un an n'avaient qu'un mois de ce rachat."""
        bought = {"goodwill": 101 * _M}
        history = quarters(bought, bought, just_before={"goodwill": 50 * _M})
        assert _obstacles(candidate(history=history)) == {Obstacle.BOUGHT_GROWTH}
        at_the_limit = quarters(bought, bought, just_before={"goodwill": 51 * _M})
        assert _obstacles(candidate(history=at_the_limit)) == set()

    @pytest.mark.parametrize("opening", [{"goodwill": None, "assets": None}, None])
    def test_an_unknown_opening_proves_no_purchase(
        self, opening: Mapping[str, float | None] | None
    ) -> None:
        """Comme Progyny en 2020 : arrivée en bourse depuis, elle n'avait rien racheté."""
        steady = {"goodwill": 101 * _M}
        history = quarters(steady, steady, just_before=opening)
        if opening is None:
            before = replace(history.quarters[4], opening=None)
            history = replace(
                history, quarters=(*history.quarters[:4], before, *history.quarters[5:])
            )
        assert _obstacles(candidate(history=history)) == set()

    def test_a_doubtful_opening_proves_no_purchase(self) -> None:
        steady = {"goodwill": 101 * _M}
        history = quarters(steady, steady, just_before={"goodwill": None})
        assert _obstacles(candidate(history=history)) == {Obstacle.BOUGHT_GROWTH}
        before = history.quarters[4]
        assert before.opening is not None
        opening = replace(before.opening, rejected={Figure.GOODWILL: Rejection.SELF_CONTRADICTED})
        doubtful = (*history.quarters[:4], replace(before, opening=opening), *history.quarters[5:])
        assert _obstacles(candidate(history=replace(history, quarters=doubtful))) == set()

    def test_a_loss_of_value_does_not_hide_a_later_purchase(self) -> None:
        """Il y a un an, 60 M$ d'anciens rachats ont été effacés, puis un nouveau est venu."""
        history = quarters(
            {"goodwill": 101 * _M}, {"goodwill": 40 * _M}, just_before={"goodwill": 100 * _M}
        )
        assert _obstacles(candidate(history=history)) == {Obstacle.BOUGHT_GROWTH}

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

    @pytest.mark.parametrize(
        ("filing", "expected"),
        [
            # Même longtemps avant la chute.
            (filed(date(2026, 1, 5), "1.03", "9.01"), {Obstacle.BANKRUPTCY}),
            (filed(date(2026, 1, 5), "3.01"), {Obstacle.LISTING_NOTICE}),
            (filed(date(2026, 1, 5), "2.02", "4.02"), {Obstacle.UNRELIABLE_ACCOUNTS}),
            (filed(date(2026, 1, 5), "4.02", form="8-K/A"), {Obstacle.UNRELIABLE_ACCOUNTS}),
            (filed(date(2026, 11, 6), form="NT 10-Q"), {Obstacle.LATE_ACCOUNTS}),
            (filed(date(2026, 11, 6), form="NT 10-K"), {Obstacle.LATE_ACCOUNTS}),
            # Les comptes en retard sont sortis depuis, au plus tard ce jour-là.
            (filed(date(2026, 11, 5), form="NT 10-Q"), set()),
            (filed(date(2026, 11, 6), "1.02", "2.04", "2.05", "2.06", "4.01", "5.02"), set()),
        ],
    )
    def test_official_filings(self, filing: OfficialFiling, expected: set[Obstacle]) -> None:
        known = _filed_on(date(2026, 11, 5), date(2025, 12, 31))
        announcements = _said("Results", date(2026, 11, 5))
        found = candidate(history=known, announcements=announcements, filings=(filing,))
        assert _obstacles(found) == expected

    def test_every_reason_is_counted(self) -> None:
        both = candidate(history=quarters({"diluted_shares": 20 * _M, "goodwill": 500 * _M}))
        unclear = candidate("2", history=quarters({"assets": None}))
        steps = find_ideas([both, unclear], TODAY).steps
        assert steps[Market.AMERICAN].obstacles == {
            Obstacle.DILUTION: 1,
            Obstacle.BOUGHT_GROWTH: 1,
            Obstacle.UNCLEAR_ACCOUNTS: 1,
        }


class TestEvents:
    """Une rubrique dit de quoi parle une déclaration, jamais si c'est grave."""

    _SINCE = date(2026, 10, 1)

    def _kinds(self, *filings: OfficialFiling) -> list[tuple[EventKind, date]]:
        return [(event.kind, event.day) for event in read_events(filings, self._SINCE)]

    def test_the_latest_of_each_kind_the_most_recent_first(self) -> None:
        first, second, third = (date(2026, month, 1) for month in (10, 11, 12))
        found = self._kinds(
            filed(first, "2.05", "2.06"),
            filed(third, "5.02", "9.01"),
            filed(second, "2.05", "2.04"),
            filed(first - timedelta(1), "4.01"),
        )
        assert found == [
            (EventKind.LEADERSHIP, third),
            (EventKind.RESTRUCTURING, second),
            (EventKind.DEBT_DUE, second),
            (EventKind.IMPAIRMENT, first),
        ]

    def test_a_contract_replaced_the_same_day_is_not_lost(self) -> None:
        day = date(2026, 11, 2)
        assert self._kinds(filed(day, "1.01", "1.02", "2.03")) == []
        ended = [(EventKind.ENDED_CONTRACT, day)]
        assert self._kinds(filed(day, "1.02")) == ended
        # Un autre contrat, signé un autre jour, ne le remplace pas.
        assert self._kinds(filed(day, "1.02"), filed(day + timedelta(1), "1.01")) == ended

    def test_a_correction_is_not_a_new_event(self) -> None:
        """Le cas de Comfort Systems : déclaré le 22 octobre, corrigé le 18 décembre."""
        first, corrected = date(2026, 10, 22), date(2026, 12, 18)
        correction = filed(corrected, "4.01", form="8-K/A")
        assert self._kinds(correction, filed(first, "4.01")) == [(EventKind.NEW_AUDITOR, first)]
        # Déclaré avant la chute, il n'en est pas la raison.
        assert self._kinds(correction, filed(self._SINCE - timedelta(1), "4.01")) == []
        replaced = filed(first, "1.01", "1.02")
        assert self._kinds(replaced, filed(corrected, "1.02", form="8-K/A")) == []

    def test_an_event_during_the_fall_is_an_argument(self) -> None:
        day = date(2026, 12, 1)
        found = _only(candidate(filings=(filed(day, "4.01"),)))
        assert found.high_day < day
        assert found.events == (CompanyEvent(EventKind.NEW_AUDITOR, day, FILING),)
        assert Argument(Doubt.DECLARED_EVENT) in found.arguments
        assert Doubt.UNKNOWN_CAUSE in {argument.doubt for argument in found.arguments}
        before = _only(candidate(filings=(filed(found.high_day - timedelta(1), "4.01"),)))
        assert before.events == ()
        assert Argument(Doubt.DECLARED_EVENT) not in before.arguments

    def test_a_change_among_the_leaders_is_only_a_fact(self) -> None:
        found = _only(candidate(filings=(filed(date(2026, 12, 1), "5.02"),)))
        assert [event.kind for event in found.events or ()] == [EventKind.LEADERSHIP]
        assert Argument(Doubt.DECLARED_EVENT) not in found.arguments

    def test_not_read_is_not_nothing(self) -> None:
        assert _only(candidate()).events is None
        assert _only(candidate(filings=())).events == ()

    def test_only_the_growing_and_fallen_american_companies_are_asked(self) -> None:
        dilution = quarters({"diluted_shares": 20 * _M})
        known = [
            candidate("1"),
            # Écartée ensuite pour une autre raison : ce sont les étapes qui le diront.
            candidate("2", history=dilution),
            candidate("3", listings=(listing(last=90.0),)),
            candidate("4", history=quarters(sales=(110, 110, 110, 110, 100, 100, 100, 100, 80))),
            candidate("5", listings=()),
            # La SEC ne la connaît pas.
            foreign("DE0007164600"),
        ]
        assert growing_and_fallen(known, TODAY) == {"1", "2"}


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
    """Dix au plus, toutes avec leurs preuves, par ordre alphabétique : jamais un classement."""

    def test_order(self) -> None:
        backlog = quarters({"order_backlog": 30 * _M}, {"order_backlog": 20 * _M})
        raised = _said("Raises full-year guidance")
        candidates = [
            candidate("1", 1, name="beta"),
            candidate("2", 2, name="Alpha", announcements=raised, history=backlog),
            candidate("3", 3, name="Gamma", announcements=raised),
        ]
        for given in (candidates, candidates[::-1]):
            found = find_ideas(given, TODAY).ideas
            assert [shown.name for shown in found] == ["Alpha", "beta", "Gamma"]

    def test_shares_that_move_together_are_one_bet(self) -> None:
        twins = [candidate("1", 1), candidate("2", 1), candidate("3", 7)]
        found = {i.company: i.moves_with for i in find_ideas(twins, TODAY).ideas}
        assert found == {"1": ("2",), "2": ("1",), "3": ()}

    def test_shares_impossible_to_compare_are_one_bet(self) -> None:
        # Trop peu de jours en commun pour savoir : la prudence est de ne pas montrer les deux.
        short = Listing("NEW", MICROSOFT, prices(5, days=100))
        search = find_ideas([candidate("1", 1), candidate("2", listings=(short,))], TODAY)
        assert [found.moves_with for found in search.ideas] == [("2",), ("1",)]

    @pytest.mark.parametrize(("link", "together"), [(0.399, ()), (0.4, ()), (0.401, ("2",))])
    def test_the_same_bet_starts_above_its_limit(
        self, monkeypatch: pytest.MonkeyPatch, link: float, together: tuple[str, ...]
    ) -> None:
        name = "modules.portfolio.use_cases.find_ideas.moves_together"
        monkeypatch.setattr(name, lambda *_: link)
        search = find_ideas([candidate("1", 1), candidate("2", 7)], TODAY)
        assert next(i for i in search.ideas if i.company == "1").moves_with == together

    def test_ten_at_most_the_latest_accounts_then_by_name(self) -> None:
        first = date(2026, 11, 1)
        ideas = [
            idea(str(n), name=f"Company {chr(76 - n)}", accounts_day=first + timedelta(n % 12))
            for n in range(12)
        ]
        shown = choose_ideas(ideas)
        # Les deux comptes les plus anciens sont laissés, et l'ordre est celui des noms.
        assert [found.name[-1] for found in shown] == list("ABCDEFGHIJ")
        assert choose_ideas(reversed(ideas)) == shown
        assert choose_ideas([]) == ()

    def test_two_that_move_together_are_both_shown(self) -> None:
        # En choisir une serait la dire meilleure que l'autre : la page dit que c'est un seul pari.
        twins = (idea("1", moves_with=("2",)), idea("2", moves_with=("1",)))
        assert choose_ideas(twins) == twins

    @pytest.mark.parametrize(
        "doubts",
        [
            (Doubt.UNKNOWN_CAUSE,),
            (Doubt.UNREAD_NEWS,),
            (Doubt.MAYBE_BOUGHT, Doubt.UNREAD_NEWS),
            (Doubt.UNKNOWN_CAUSE, Doubt.NEEDS_UPDATE),
        ],
    )
    def test_not_knowing_is_not_an_argument(self, doubts: tuple[Doubt, ...]) -> None:
        vague = tuple(Argument(doubt) for doubt in doubts)
        assert choose_ideas([idea(arguments=vague)]) == ()
        real = (Argument(Doubt.PILING_STOCKS, 0.9), *vague)
        assert len(choose_ideas([idea(arguments=real)])) == 1

    def test_a_company_without_its_official_document_is_not_shown(self) -> None:
        real = (Argument(Doubt.WHOLE_SECTOR, -0.4),)
        assert choose_ideas([foreign_idea(arguments=real)]) == ()
        shown = proven_idea()
        assert choose_ideas([shown]) == (shown,)

    def test_what_is_traded_in_a_day(self) -> None:
        found = _only(candidate())
        assert found.traded_a_day == 5_000.0


class TestBets:
    """Dix sociétés qui montent et baissent ensemble ne font pas dix paris."""

    _HEAVY = quarters({"receivables": 90 * _M}, {"receivables": 40 * _M})

    @staticmethod
    def _closes(seed: int) -> dict[date, float]:
        return {day: price.close for day, price in prices(seed).items()}

    @staticmethod
    def _alone(part: int) -> dict[date, float]:
        """Cours qui ne bouge que pendant sa partie de l'année, quand les autres sont calmes."""
        days = list(prices())
        return {
            day: 102.0 if back // 90 == part and back // 3 % 2 else 100.0
            for back, day in zip(reversed(range(len(days))), days, strict=True)
        }

    def _moves(self, seed: int, skipped: int) -> list[float]:
        """Variations sur un an, trois jours à la fois, sans les tout derniers jours."""
        year = [p for day, p in self._closes(seed).items() if day >= LAST_DAY - timedelta(365)]
        kept = year[::-1][skipped::3][::-1]
        return [math.log(after / before) for before, after in pairwise(kept)]

    def test_twins_are_one_bet_and_strangers_are_as_many_as_they_are(self) -> None:
        assert count_bets([(self._closes(1), ())] * 8) == 1.0
        strangers = [(self._alone(part), ()) for part in range(3)]
        assert count_bets(strangers) == 3.0

    def test_two_shares_follow_the_written_formula(self) -> None:
        """Leurs mouvements chacune de son côté, face à ceux d'un même montant mis sur les deux."""
        cuts = [(self._moves(1, skipped), self._moves(7, skipped)) for skipped in range(3)]

        def spread(share: float) -> float:
            """Écart-type d'un mélange, une moyenne des trois façons de découper l'année."""
            mixes = [
                [share * a + (1 - share) * b for a, b in zip(*cut, strict=True)] for cut in cuts
            ]
            return math.sqrt(statistics.fmean(statistics.pvariance(mix) for mix in mixes))

        expected = ((spread(1) + spread(0)) / 2 / spread(0.5)) ** 2
        assert 1.2 < expected < 1.8
        assert count_bets([(self._closes(seed), ()) for seed in (1, 7)]) == round(expected, 1)

    def test_the_figure_does_not_jump_from_one_day_to_the_next(self) -> None:
        """Avec une seule façon de découper l'année, il passait de 1,5 à 1,9 le lendemain."""
        shares = [self._closes(seed) for seed in (1, 7)]
        found = {
            count_bets([({d: p for d, p in s.items() if d <= last}, ()) for s in shares])
            for last in (LAST_DAY - timedelta(back) for back in range(7))
        }
        assert found == {1.7}

    def test_prices_that_cannot_be_compared_give_no_figure(self) -> None:
        known = (self._closes(1), ())
        crash = {
            day: price * (0.5 if day > date(2026, 6, 1) else 1)
            for day, price in self._closes(7).items()
        }
        short = dict(list(self._closes(7).items())[-60:])
        assert count_bets([]) is None and count_bets([known]) is None
        for unknown in (crash, short, {}):
            assert count_bets([known, (unknown, ())]) is None

    def test_only_the_companies_shown_are_counted(self) -> None:
        twins = [candidate(str(n), 1, history=self._HEAVY) for n in range(3)]
        # La quatrième n'a pas d'argument précis contre elle : elle est suivie, pas montrée.
        search = find_ideas([*twins, candidate("4", 7)], TODAY)
        assert (len(search.ideas), len(choose_ideas(search.ideas)), search.bets) == (4, 3, 1.0)
        shown = find_ideas([*twins, candidate("4", 7, history=self._HEAVY)], TODAY)
        assert shown.bets is not None and 1 < shown.bets < 2
        assert find_ideas([candidate("4", 7)], TODAY).bets is None
        assert find_ideas([], TODAY).bets is None

    def test_an_eleventh_company_is_not_counted(self) -> None:
        """Ses comptes sont aussi récents, mais son nom vient après : elle n'est pas montrée."""
        names = [*map(str, range(9)), "80", "9"]
        found = [candidate(n, 7 if n == "9" else 1, history=self._HEAVY) for n in names]
        search = find_ideas(found, TODAY)
        assert "9" not in {idea.company for idea in choose_ideas(search.ideas)}
        assert (len(search.ideas), search.bets) == (11, 1.0)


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

    def test_a_fall_across_an_unexplained_jump_is_not_an_idea(self) -> None:
        # Une division non prouvée, ou un vrai krach : dans le doute, aucune chute n'est annoncée.
        series = self._series(*[100.0] * 70, *[50.0] * 70)
        assert measure_decline(series, ()) is None
        days = sorted(series)
        crash = PriceJump(days[69], days[70], Verdict.MARKET_MOVE)
        found = measure_decline(series, (crash,))
        assert found is not None
        assert found.fall == pytest.approx(-0.5)
        assert moves_together((series, (crash,)), (series, ())) is None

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
        assert (found.value, found.is_worst_case) == (pytest.approx(0.1), False)

    def test_a_collapse_nobody_explains_still_counts(self) -> None:
        # +10 %, puis −60 % en un jour : se taire laisserait croire à +10 %.
        series = self._series(100.0, 110.0, 44.0, 45.0)
        days = sorted(series)
        found = measure_gain(series, (), days[0], days[3])
        assert found is not None
        assert (found.day, found.value) == (days[3], pytest.approx(-0.55))
        assert found.is_worst_case
        proven = PriceJump(days[1], days[2], Verdict.MARKET_MOVE)
        sure = measure_gain(series, (proven,), days[0], days[3])
        assert sure is not None
        assert (sure.value, sure.is_worst_case) == (pytest.approx(-0.55), False)
        unknown = PriceJump(days[1], days[2], Verdict.UNKNOWN)
        assert measure_gain(series, (unknown,), days[0], days[3]) == found

    def test_a_leap_nobody_explains_does_not_count(self) -> None:
        # +10 %, puis +60 % en un jour (peut-être un regroupement d'actions), puis +5 %.
        series = self._series(100.0, 110.0, 176.0, 184.8)
        days = sorted(series)
        found = measure_gain(series, (), days[0], days[3])
        assert found is not None
        assert (found.value, found.is_worst_case) == (pytest.approx(0.155), True)
        proven = PriceJump(days[1], days[2], Verdict.MARKET_MOVE)
        sure = measure_gain(series, (proven,), days[0], days[3])
        assert sure is not None
        assert (sure.value, sure.is_worst_case) == (pytest.approx(0.848), False)

    def test_a_large_move_that_is_not_a_jump_is_sure(self) -> None:
        series = self._series(100.0, 72.0, 53.0)
        found = measure_gain(series, (), min(series), max(series))
        assert found is not None
        assert (found.value, found.is_worst_case) == (pytest.approx(-0.47), False)

    def test_a_day_in_the_middle_of_a_split_is_skipped(self) -> None:
        # La division est prouvée, mais pas son jour exact : le cours du milieu ne se lit pas.
        series = self._series(100.0, 50.0, 55.0)
        days = sorted(series)
        split = PriceJump(days[0], days[2], Verdict.SPLIT, 2.0)
        found = measure_gain(series, (split,), days[0], days[2])
        assert found is not None
        assert (found.value, found.is_worst_case) == (pytest.approx(0.1), False)
        assert measure_gain(series, (split,), days[1], days[2]) is None

    @pytest.mark.parametrize(("price", "expected"), [(70.01, False), (70.0, True), (69.99, True)])
    def test_thirty_per_cent_lost_is_enough(self, price: float, expected: bool) -> None:
        assert has_fallen(Decline(LAST_DAY, price, LAST_DAY, 100.0)) is expected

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
            "we expect demand to remain tempered until the outlook for farm income improves",
            "Adjusting EPS guidance to reflect lower interest expense and higher margins",
            "we no longer provide quarterly free cash flow guidance",
            "takes a long view; the economic forecast is missing",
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
            "The Company revised its full-year outlook downward",
            "no longer expects to achieve its previously issued full-year 2026 guidance",
            "is no longer expecting growth and no longer expects to meet that target",
            "Management trimmed its full-year outlook",
            "even as we moderate our revenue outlook",
            "EPS is expected to be lower than the prior guidance range",
            "Updated 2026 guidance to reflect near-term headwinds",
            "updating our full-year outlook to reflect softer sales trends",
            "The Company is pausing its full-year outlook given the uncertain environment",
            "Management tempers its fiscal 2026 forecast",
            "We have tempered our outlook for the second half",
            "Full-year guidance was downgraded to reflect market conditions",
            "Downgrades its annual forecast",
            "Third-quarter sales fell short of our guidance",
            "We now believe results will come in short of the outlook we shared in May",
            "Revenue missed our guidance for the quarter",
            "has rescinded its 2026 guidance",
            "We are pulling back our full-year outlook",
            "scaling back our growth outlook for the year",
            "walked back its 2026 guidance",
            "brings down its full-year outlook",
            "we took down our fourth quarter forecast",
            "a more cautious outlook for the fourth quarter",
            "led by a more conservative outlook for the holidays",
            "Our 2026 guidance is on hold",
            "Softens its outlook for the year",
            "revising our full-year 2026 revenue outlook to reflect lower, near-term volume "
            "expectations, and increasing the midpoint of our margin guidance",
            "refining its full-year 2026 revenue guidance to primarily reflect lower third quarter "
            "book-and-ship revenue",
            "Free cash flow is now expected to be slightly positive, compared to prior guidance of "
            "more than $50 million",
        ],
    )
    def test_lowered(self, text: str) -> None:
        assert read_guidance(["Raises guidance", text]) is Guidance.LOWERED

    @pytest.mark.parametrize(
        "text",
        [
            "Adjusted EPS guidance updated to $21.00 to $21.50 compared to the prior range of "
            "$23.00 to $24.00.",
            "is updating its guidance for full-year 2026 revenue to $3.09 billion from the "
            "previous range of $3.18 billion to $3.22 billion, representing 5.1% growth",
            "adjusted its EBITDA forecast to $603 million to $607 million, down from the previous "
            "$615 million to $625 million.",
            "now expects revenue of $4.0 billion, down from its prior expectation of $4.5 billion",
            "Net sales are estimated between $950 million and $1.0 billion (previously $1.1 to "
            "$1.2 billion).",
            "expects 2026 revenue of $590 million, or 14% growth, compared to prior guidance of "
            "$620 million",
            "Free cash flow of $460 million (previous outlook $600 million)",
            "organic growth is now expected to be 1.6% to 2.0%, down from the prior range of 2.0% "
            "to 4.0%",
            "Gross margin is expected to move 170 to 220 basis points versus the prior expectation "
            "of 220 to 270 basis points",
            "Full-year revenue is now expected between 400 and 420, down from 450 to 470.",
            "We now anticipate sales of $1.2 billion to $1.3 billion, down from $1.45 billion",
        ],
    )
    def test_lowered_in_figures(self, text: str) -> None:
        assert read_guidance(["Raises guidance", text]) is Guidance.LOWERED

    @pytest.mark.parametrize(
        "text",
        [
            "expects revenue to be at the low end of the range of $35 million to $38 million.",
            "earnings likely to land toward the lower end of our initial ranges",
            "services growth expected to be at or below the low end of that range",
            "now expects adjusted EBITDA to finish in the lower half of the prior guidance range",
            "expects full-year EBITDA to be below the low end of its previously given range",
            "we are narrowing our guidance to the lower half of the range",
            "narrows its full-year revenue outlook toward the low end",
        ],
    )
    def test_low_end_of_the_range(self, text: str) -> None:
        assert read_guidance(["Raises guidance", text]) is Guidance.LOWERED

    @pytest.mark.parametrize(
        "text",
        [
            "Reports Third Quarter Results and Revises Full-Year 2026 Guidance",
            "Full-Year 2026 Outlook Revised Across Railcar Deliveries",
            "resulting in a revision to our full-year 2026 revenue outlook",
            "the company is revising its guidance for the fiscal year",
        ],
    )
    def test_revised_without_saying_it_goes_up(self, text: str) -> None:
        assert read_guidance([text]) is Guidance.LOWERED
        assert read_guidance([text, "Raises full-year guidance"]) is Guidance.RAISED

    @pytest.mark.parametrize(
        "text",
        [
            # Plus haut, inchangé, ou à peine resserré.
            "Revenue guidance of $43.0 billion to $43.3 billion, compared to prior guidance of "
            "$42.3 billion to $42.8 billion",
            "Revising 2026 revenue guidance to $48.0 - $48.5 million, compared to the previous "
            "guidance range of $47.5 - $48.5 million",
            "narrowing EPS guidance to $3.10-$3.16, the midpoint of the original $3.08-$3.18 range",
            "revenue up from prior guidance of $1,818 million by $37 million to $1,855 million",
            "sales of $1.4 billion in 2025, and above the previous guidance range of $1.5 billion",
            "revenue expected at $2.32-2.35 billion, versus prior expectations of $2.31-2.37 "
            "billion",
            "increasing expected revenue by $37 million to $1,855 million, compared to prior "
            "guidance of $1,818 million",
            "expects EBITDA of $300 million and revenue of $590 million, versus prior revenue "
            "guidance of $585 million",
            # Moins de dépenses, moins de pertes : ce n'est pas une mauvaise nouvelle.
            "Operating expenses expected at $92 million, compared to prior guidance of $95 million",
            "Tax rate of approximately 18% versus prior guidance of approximately 18.5%",
            "expects a loss of $1.0 million, from the prior range of $3.0 million",
            "expects EBITDA of $(10.0) million, compared to prior guidance of $(14.5) million",
            "expects EBITDA of ($10.0 million), compared to prior guidance of ($14.5 million)",
            "sales expected to be down 1%, versus prior guidance of down 2%",
            "expects leverage at the low end of the range",
            "Capital expenditures are now expected to be $92 million, down from $95 million",
            "narrowing our capital expenditure guidance to the low end of the range",
            "sales are now expected to decline 2%, down from 5%",
            # Le passé, une date, un renvoi, ou deux choses sans rapport.
            "expects sales of $10 million, down from $12 million in the previous quarter",
            "Expected sales of $10 million, versus the previous year's $12 million",
            "now expects sales of $1.0 million, down from $1.2 million in 2025",
            "Expects data in 2026 and gives its initial 2027 outlook",
            "expects cash of $12 million, prior to the $15 million range announced",
            "expects a $4 million deal under the previous $90 million range",
            "Spring sales were $9 million. We still expect our original $10 million",
            "won a $20 million contract after an initial $25 million award",
            # Le bas de la fourchette, mais pas comme prévision.
            "expects to be profitable even at the lower end of its revenue guidance",
            "not expected to be at the low end or high end of the range",
            "raising the low end of our range",
            # « Révisé », mais pas à la baisse, ou pas une prévision.
            "revises upwards 2026 guidance",
            "guidance revised: net sales guidance increased",
            "undertakes no obligation to update or revise this outlook",
            "an outlook revision to Stable from Negative by Fitch",
            "guidance reflects the revised definition of Adjusted EBITDA",
            # Une prévision mise à jour, puis une gêne déjà connue : aucun sens annoncé.
            "updated its 2026 guidance, which includes the ratings headwind",
            "Updated 2026 guidance to reflect strong demand",
        ],
    )
    def test_not_a_bad_news(self, text: str) -> None:
        assert read_guidance([text]) is Guidance.UNSAID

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
