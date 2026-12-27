"""Tests de ce qu'Iris tire de la presse : l'attention, les événements, les titres, les noms."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from datetime import date, timedelta

import pytest

from modules.portfolio.adapters.published_news import UnreadableNews, read_news, write_news
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.news import (
    Event,
    Headline,
    NewsBook,
    Stage,
    Verdict,
    is_article_address,
)
from modules.portfolio.entities.trend import Topic
from modules.portfolio.use_cases.choose_headlines import choose_headlines
from modules.portfolio.use_cases.event_recipes import EXPECTED
from modules.portfolio.use_cases.find_names import find_names, short_name
from modules.portfolio.use_cases.measure_attention import (
    ALL_TITLES,
    find_stage,
    find_start,
    measure_months,
    measure_share,
    measure_usual,
)
from modules.portfolio.use_cases.measure_effects import _judge, measure_effects
from modules.portfolio.use_cases.measure_trends import Followed
from tests._ideas import LAST_DAY
from tests._news import READ_UNTIL, attention, counts, event, headline, news_book
from tests._statements import TODAY
from tests._trends import days, walk

_SUBJECT = "oil"


class TestAttention:
    """Une part de tous les titres, jamais un nombre brut."""

    def test_a_quiet_day_does_not_look_like_a_loss_of_interest(self) -> None:
        sunday = {date(2026, 12, 20): {ALL_TITLES: 100, _SUBJECT: 1}}
        monday = {date(2026, 12, 21): {ALL_TITLES: 1000, _SUBJECT: 10}}
        (first,), (second,) = sunday, monday
        assert measure_share(sunday, _SUBJECT, first, first) == 10.0
        assert measure_share(monday, _SUBJECT, second, second) == 10.0

    def test_nothing_read_is_not_zero(self) -> None:
        assert measure_share({}, _SUBJECT, TODAY, TODAY) is None
        assert measure_months({}, _SUBJECT, TODAY) == ()

    def test_the_usual_share_leaves_the_last_month_out(self) -> None:
        year = counts(_SUBJECT, usual=2, lately=50)
        assert measure_usual(year, _SUBJECT, READ_UNTIL) == 2.0
        months = measure_months(year, _SUBJECT, READ_UNTIL)
        assert len(months) == 13 and months[-1] == 50.0 and set(months[:-1]) == {2.0}

    @pytest.mark.parametrize(
        ("usual", "lately", "is_up", "expected"),
        [
            (1, 2, False, Stage.EMERGING),
            (3, 8, False, Stage.ACCELERATING),
            (3, 8, True, Stage.OVERHEATED),
            (10, 11, False, Stage.MAINSTREAM),
            # Beaucoup de bruit et un prix déjà haut, mais rien d'inhabituel.
            (10, 11, True, Stage.MAINSTREAM),
            (1, 1, False, Stage.STEADY),
            (8, 3, False, Stage.DECLINING),
            # Jamais cité avant : le rapport n'existe pas, et ce n'est pas une erreur.
            (0, 5, False, Stage.ACCELERATING),
            (0, 0, False, Stage.STEADY),
        ],
    )
    def test_the_stage(self, usual: int, lately: int, is_up: bool, expected: Stage) -> None:
        already_up = [_SUBJECT] if is_up else []
        found = find_stage(counts(_SUBJECT, usual, lately), _SUBJECT, READ_UNTIL, already_up)
        assert found is expected

    def test_a_handful_of_titles_is_only_chance(self) -> None:
        """Passer de deux à quatre titres en un mois ne dit rien."""
        year = {
            READ_UNTIL - timedelta(back): {ALL_TITLES: 50, _SUBJECT: int(back % 14 == 0)}
            for back in range(364)
        }
        for back in (1, 2):
            year[READ_UNTIL - timedelta(back)] = {ALL_TITLES: 50, _SUBJECT: 1}
        assert find_stage(year, _SUBJECT, READ_UNTIL, []) is Stage.STEADY

    def test_too_short_a_past_never_says_unusual(self) -> None:
        year = counts(_SUBJECT, usual=1, lately=90)
        recent = {day: found for day, found in year.items() if (READ_UNTIL - day).days < 120}
        assert measure_usual(recent, _SUBJECT, READ_UNTIL) is None
        assert find_stage(recent, _SUBJECT, READ_UNTIL, [_SUBJECT]) is Stage.STEADY


class TestStartOfAnEvent:
    def test_it_starts_with_its_first_week(self) -> None:
        year = counts(_SUBJECT, usual=0, lately=3, days_lately=21)
        assert find_start(year, _SUBJECT, READ_UNTIL) == READ_UNTIL - timedelta(20)

    def test_a_calm_week_does_not_restart_it(self) -> None:
        year = counts(_SUBJECT, usual=0, lately=3, days_lately=70)
        for back in range(14, 21):
            year[READ_UNTIL - timedelta(back)] = {ALL_TITLES: 1000}
        assert find_start(year, _SUBJECT, READ_UNTIL) == READ_UNTIL - timedelta(69)

    def test_an_event_nobody_speaks_of_this_week_is_over(self) -> None:
        year = counts(_SUBJECT, usual=5, lately=0, days_lately=7)
        assert find_start(year, _SUBJECT, READ_UNTIL) is None
        assert find_start({}, _SUBJECT, READ_UNTIL) is None

    def test_background_noise_is_not_a_start(self) -> None:
        """Un peu cité toute l'année, puis cinquante fois plus depuis vingt et un jours."""
        year = counts(_SUBJECT, usual=1, lately=50, days_lately=21)
        assert find_start(year, _SUBJECT, READ_UNTIL) == READ_UNTIL - timedelta(20)

    def test_an_event_that_lasted_most_of_the_year_keeps_its_start(self) -> None:
        year = counts(_SUBJECT, usual=0, lately=5, days_lately=280)
        assert find_start(year, _SUBJECT, READ_UNTIL) == READ_UNTIL - timedelta(279)

    def test_an_old_event_starts_a_year_ago_at_most(self) -> None:
        year = counts(_SUBJECT, usual=5, lately=5)
        assert find_start(year, _SUBJECT, READ_UNTIL) == READ_UNTIL - timedelta(363)


class TestEffects:
    """Une hypothèse n'est jamais cachée, même quand les prix disent le contraire."""

    _SINCE = LAST_DAY - timedelta(60)

    def _jump(self, prices: Mapping[date, float], size: float) -> dict[date, float]:
        """Le même prix, qui prend ou perd cette part en dix jours à partir du début."""
        return {
            day: price * (1 + size) ** min(max((day - self._SINCE).days, 0) / 10, 1.0)
            for day, price in prices.items()
        }

    def _followed(self, **moves: float) -> dict[Currency, Followed]:
        world = walk(1, 0.008)
        topics = {
            Topic(name): ("", self._jump(walk(seed, 0.01), size))
            for seed, (name, size) in enumerate(moves.items(), start=10)
        }
        return {Currency.EURO: Followed(world, topics)}

    def test_an_oil_crisis_has_winners_and_losers(self) -> None:
        followed = self._followed(oil=0.6, japan=-0.4, india=0.5, european_gas=0.0)
        effects = {e.topic: e for e in measure_effects(Event.OIL_ROUTE, self._SINCE, followed)}
        assert set(effects) == set(EXPECTED[Event.OIL_ROUTE])
        verdicts = {
            topic: effects[topic].moves[Currency.EURO].verdict
            for topic in (Topic.OIL, Topic.JAPAN, Topic.INDIA, Topic.EUROPEAN_GAS)
        }
        assert verdicts == {
            Topic.OIL: Verdict.AS_EXPECTED,
            Topic.JAPAN: Verdict.AS_EXPECTED,
            Topic.INDIA: Verdict.OPPOSITE,
            Topic.EUROPEAN_GAS: Verdict.UNCLEAR,
        }
        assert effects[Topic.OIL].rises and not effects[Topic.JAPAN].rises
        # Pas de prix : l'hypothèse reste, sans mesure.
        assert effects[Topic.KOREA].moves == {}

    def test_spending_on_ai_is_followed_beyond_the_chips(self) -> None:
        """La chaîne entière : les puces, les pays qui les fabriquent, l'électricité, le cuivre."""
        followed = self._followed(semiconductors=0.5, power_grids=0.4, uranium=-0.4, copper=0.0)
        effects = {e.topic: e for e in measure_effects(Event.AI_SPENDING, self._SINCE, followed)}
        assert set(effects) == {
            Topic.SEMICONDUCTORS,
            Topic.TAIWAN,
            Topic.KOREA,
            Topic.POWER_GRIDS,
            Topic.URANIUM,
            Topic.COPPER,
        }
        verdicts = {
            topic: effect.moves[Currency.EURO].verdict
            for topic, effect in effects.items()
            if effect.moves
        }
        # Un maillon qui baisse est montré comme les autres.
        assert verdicts == {
            Topic.SEMICONDUCTORS: Verdict.AS_EXPECTED,
            Topic.POWER_GRIDS: Verdict.AS_EXPECTED,
            Topic.URANIUM: Verdict.OPPOSITE,
            Topic.COPPER: Verdict.UNCLEAR,
        }

    @pytest.mark.parametrize(
        ("deviations", "expected"),
        [
            (0.9, Verdict.UNCLEAR),
            (1.5, Verdict.LEANS_EXPECTED),
            (-1.5, Verdict.LEANS_OPPOSITE),
            (1.99, Verdict.LEANS_EXPECTED),
            (2.0, Verdict.AS_EXPECTED),
            (-2.0, Verdict.OPPOSITE),
        ],
    )
    def test_two_deviations_to_conclude(self, deviations: float, expected: Verdict) -> None:
        """Le hasard dépasse un écart-type une fois sur trois."""
        assert _judge(deviations * 0.03, 0.03) is expected

    def test_rates_going_up_are_the_opposite_of_rates_going_down(self) -> None:
        cuts, hikes = EXPECTED[Event.RATE_CUTS], EXPECTED[Event.RATE_HIKES]
        assert cuts.keys() == hikes.keys()
        assert all(hikes[topic] is not rises for topic, rises in cuts.items())

    def test_the_oil_route_moves_european_gas(self) -> None:
        """Le gaz américain a baissé de 11 % pendant que l'européen doublait."""
        assert Topic.EUROPEAN_GAS in EXPECTED[Event.OIL_ROUTE]
        assert Topic.GAS not in EXPECTED[Event.OIL_ROUTE]

    def test_a_rising_market_proves_nothing(self) -> None:
        """Un prix qui monte exactement comme la bourse n'a pas réagi à l'événement."""
        world = self._jump(walk(1, 0.008), 0.3)
        oil = walk(2, 0.002, follows=world)
        followed = {Currency.EURO: Followed(world, {Topic.OIL: ("", oil)})}
        effects = measure_effects(Event.OIL_ROUTE, self._SINCE, followed)
        (move,) = [e.moves[Currency.EURO] for e in effects if e.topic is Topic.OIL]
        assert move.gain > 0.2 and move.verdict is Verdict.UNCLEAR

    def test_without_any_price(self) -> None:
        effects = measure_effects(Event.RATE_CUTS, self._SINCE, {})
        assert effects and all(effect.moves == {} for effect in effects)

    def test_too_few_prices_are_not_judged(self) -> None:
        few = days(40)
        prices = {day: 100.0 + rank for rank, day in enumerate(few)}
        followed = {Currency.EURO: Followed(prices, {Topic.OIL: ("", prices)})}
        effects = measure_effects(Event.OIL_ROUTE, few[5], followed)
        assert all(effect.moves == {} for effect in effects)

    def test_every_event_has_assumptions(self) -> None:
        assert set(EXPECTED) == set(Event) and all(EXPECTED.values())
        with_losers = {name for name, topics in EXPECTED.items() if not all(topics.values())}
        assert with_losers == set(Event) - {Event.AI_SPENDING}


class TestHeadlines:
    """Peu de titres, tous différents, l'histoire principale d'abord."""

    @staticmethod
    def _found(*titles: str) -> list[Headline]:
        return [
            headline(title, site=f"site{rank}.com", address=f"https://site{rank}.com/a")
            for rank, title in enumerate(titles)
        ]

    def test_the_same_story_is_shown_once(self) -> None:
        found = self._found(
            "Oil prices jump after tanker attack near Hormuz",
            "Oil prices jump after tanker attack in Hormuz strait",
            "Refiners cut output as crude supply tightens",
        )
        shown = {h.title for h in choose_headlines(found)}
        assert len(shown) == 2 and "Refiners cut output as crude supply tightens" in shown

    def test_one_article_per_site(self) -> None:
        found = [
            headline("Crude prices climb on supply worries"),
            headline("Refinery workers begin strike over wages", address="https://reuters.com/b"),
        ]
        assert len(choose_headlines(found)) == 1

    def test_money_comes_before_anecdotes(self) -> None:
        found = self._found(
            "Man paints giant robot mural downtown",
            "Robot murals appear across downtown walls",
            "Robotics orders reach new high in factories",
        )
        assert choose_headlines(found, 1)[0].title.startswith("Robotics orders")

    def test_the_newest_is_first(self) -> None:
        old = headline("Crude inventories shrink", site="a.com", day=READ_UNTIL - timedelta(3))
        new = headline("Pipeline contract signed by ministers", site="b.com")
        assert [h.site for h in choose_headlines([old, new])] == ["b.com", "a.com"]
        assert choose_headlines([]) == ()


class TestCompanyNames:
    """Mieux vaut manquer un article que d'en attribuer un à la mauvaise société."""

    @pytest.mark.parametrize(
        ("official", "expected"),
        [
            ("APPLIED OPTOELECTRONICS, INC.", ("applied", "optoelectronics")),
            ("The Boeing Company", ("boeing",)),
            ("Airbus S.E.", ("airbus",)),
            ("Heineken N.V.", ("heineken",)),
            ("Moët & Chandon SA", ("moët", "chandon")),
            ("Group Holdings Ltd", ()),
        ],
    )
    def test_the_name_as_the_press_writes_it(self, official: str, expected: tuple[str]) -> None:
        assert short_name(official) == expected

    def test_an_ordinary_word_is_never_searched(self) -> None:
        titles = [
            "Celsius drinks recalled",
            "Record heat reaches 45 celsius in Spain",
            "Airbus wins a large order",
            "Why airlines love Airbus planes",
            "Airbusses are not a thing",
        ]
        names = {"1": "Celsius Holdings, Inc.", "2": "Airbus SE", "3": "Gap Inc.", "4": "Boeing Co"}
        assert find_names(names, {}, titles) == {}
        told = [f"{title} as shares jump" for title in titles]
        assert find_names(names, {}, told) == {"2": (told[2], told[3])}

    @pytest.mark.parametrize(
        ("name", "ticker", "other", "stock"),
        [
            ("Oppenheimer Holdings Inc.", "OPY", "Oppenheimer wins seven Oscars", "Q3 profit"),
            ("Oshkosh Corp", "OSK", "Snow closes schools in Oshkosh", "raises its guidance"),
            ("Cohen Inc", "COHN", "Cohen testifies before the committee", "(NYSE: COHN)"),
            ("Viking Holdings Ltd", "VIK", "Viking grave found in Norway", "stock slides"),
            ("Orion S.A.", "OEC", "Orion capsule circles the Moon", "CEO steps down"),
        ],
    )
    def test_a_one_word_name_counts_only_when_the_title_is_about_stocks(
        self, name: str, ticker: str, other: str, stock: str
    ) -> None:
        good = f"{name.split()[0]} {stock}"
        assert find_names({"1": name}, {"1": ticker}, [other, good]) == {"1": (good,)}

    def test_a_name_must_be_whole_and_look_like_a_name(self) -> None:
        names = {"1": "Rocket Lab Corp"}
        titles = ["Fire in a lab", "Rocket Lab launches again", "Rocket Labs grow"]
        assert find_names(names, {}, titles) == {"1": ("Rocket Lab launches again",)}


@pytest.mark.parametrize(
    ("address", "is_safe"),
    [
        ("https://www.reuters.com/markets/oil-1", True),
        ("https://reuters.com/a", True),
        ("http://reuters.com/a", False),
        ("https://reuters.com.evil.com/a", False),
        ("https://evilreuters.com/a", False),
        ("https://user@reuters.com/a", False),
        ("https://reuters.com:8443/a", False),
        ("https://reuters.com:x/a", False),
        ("javascript:alert(1)//reuters.com", False),
        ("file:///C:/reuters.com", False),
        ("https://reuters.com/a b", False),
        ("https://reuters.com/\n", False),
        ("https://rеuters.com/a", False),
        ("", False),
    ],
)
def test_only_plain_addresses_of_the_site_can_be_opened(address: str, is_safe: bool) -> None:
    assert is_article_address(address, "reuters.com") is is_safe


class TestPublishedFile:
    """Une valeur impossible, une adresse douteuse, et tout le fichier est refusé."""

    def test_what_is_written_is_read_back(self) -> None:
        book = news_book(companies={"1": (headline(),)})
        assert read_news(json.loads(json.dumps(write_news(book))), TODAY) == book

    def test_a_week_without_any_event_is_fine(self) -> None:
        assert read_news(write_news(news_book(events=())), TODAY).events == ()

    @pytest.mark.parametrize(
        "book",
        [
            news_book(read_until=TODAY + timedelta(1)),
            news_book(titles=0),
            news_book(attention=()),
            news_book(attention=(attention(), attention())),
            news_book(attention=(attention(share=1001.0),)),
            news_book(attention=(attention(share=math.nan),)),
            news_book(attention=(attention(months=()),)),
            news_book(attention=(attention(headlines=(headline(address="http://reuters.com/"),)),)),
            news_book(attention=(attention(headlines=(headline(title=" "),)),)),
            news_book(attention=(attention(headlines=(headline(day=READ_UNTIL - timedelta(7)),)),)),
            news_book(attention=(attention(headlines=(headline(),) * 6),)),
            news_book(events=(event(), event())),
            news_book(events=(event(headlines=()),)),
            news_book(events=(event(since=READ_UNTIL + timedelta(1)),)),
            news_book(events=(event(since=READ_UNTIL - timedelta(400)),)),
            news_book(companies={"1": ()}),
        ],
    )
    def test_a_damaged_file_is_refused(self, book: NewsBook) -> None:
        with pytest.raises(UnreadableNews):
            read_news(write_news(book), TODAY)

    @pytest.mark.parametrize("content", [None, [], {}, {"version": 1, "book": {}}, {"version": 1}])
    def test_another_form_is_refused(self, content: object) -> None:
        with pytest.raises(UnreadableNews):
            read_news(content, TODAY)
