"""Tests du tri hors des États-Unis : mêmes exigences, avec des comptes par semestre."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import date, timedelta

import pytest

from modules.portfolio.entities.company_accounts import Figure, Filing
from modules.portfolio.entities.idea import (
    Abroad,
    Announcement,
    Candidate,
    Doubt,
    Idea,
    Market,
    Obstacle,
    Region,
    SearchSteps,
    Theme,
)
from modules.portfolio.entities.statement import StatementHistory
from modules.portfolio.use_cases.find_ideas import choose_ideas, find_ideas
from tests._ideas import (
    FRENCH_DOCUMENT,
    LAST_DAY,
    candidate,
    foreign,
    foreign_idea,
    half_years,
    idea,
    listing,
    prices,
)
from tests._statements import TODAY

_M = 1e6
_RATES = {"EUR": 1.0, "JPY": 184.0, "CNY": 8.0}
_Changes = Mapping[Figure, float | None]


def _only(found: Candidate, today: date = TODAY) -> Idea:
    (kept,) = find_ideas([found], today, _RATES).ideas
    return kept


def _obstacles(history: StatementHistory) -> set[Obstacle]:
    search = find_ideas([foreign(history=history)], TODAY, _RATES)
    steps = search.steps[Market.WORLD]
    assert (steps.examined, steps.growing, steps.fallen) == (1, 1, 1), steps
    assert bool(search.ideas) is not bool(steps.obstacles)
    return set(steps.obstacles)


class TestFacts:
    """Une idée dit d'où elle vient, et ce qu'Iris ne sait pas d'elle."""

    def test_every_fact_shown(self) -> None:
        found = _only(foreign())
        assert (found.market, found.region) == (Market.WORLD, Region.EUROPE)
        assert (found.country, found.theme) == ("Germany", Theme.INDUSTRY)
        assert (found.revenue, found.currency) == (320 * _M, "EUR")
        assert (found.growth, found.growth_before) == pytest.approx((0.6, 0.45))
        assert (found.margin, found.margin_before) == pytest.approx((0.2, 0.2))
        assert (found.period_end, found.price_day) == (date(2026, 6, 30), LAST_DAY)

    def test_reading_day_is_never_passed_off_as_a_publication(self) -> None:
        found = _only(foreign())
        assert (found.accounts_day, found.accounts_source) == (None, "")
        assert (found.announcement_day, found.announcement_source) == (None, "")

    def test_official_document_gives_its_day_and_its_page(self) -> None:
        filing = Filing(date(2026, 9, 15), FRENCH_DOCUMENT)
        said = Announcement(date(2026, 10, 20), "", FRENCH_DOCUMENT)
        found = _only(foreign(history=half_years(filing=filing), announcements=(said,)))
        assert (found.accounts_day, found.accounts_source) == (filing.published, FRENCH_DOCUMENT)
        assert (found.announcement_day, found.announcement_source) == (said.day, FRENCH_DOCUMENT)

    def test_next_accounts_wait_for_the_slowest_deadline(self) -> None:
        # Le jour où l'exercice finit n'est pas connu : quatre mois après le semestre suivant.
        assert _only(foreign()).next_accounts_by == date(2027, 4, 30)


class TestDoubts:
    """Ce qu'Iris n'a pas pu vérifier est écrit à côté de l'idée."""

    def test_news_nobody_read_is_always_said(self) -> None:
        assert [a.doubt for a in _only(foreign()).arguments] == [Doubt.UNREAD_NEWS]
        assert [a.doubt for a in _only(candidate()).arguments] == [Doubt.UNKNOWN_CAUSE]

    @pytest.mark.parametrize("silent", ["now", "before"])
    def test_purchases_that_are_not_given_are_said(self, silent: str) -> None:
        unknown: dict[str, _Changes] = {silent: {Figure.ACQUISITIONS: None}}
        found = _only(foreign(history=half_years(**unknown)))  # type: ignore[arg-type]
        assert [a.doubt for a in found.arguments] == [Doubt.MAYBE_BOUGHT, Doubt.UNREAD_NEWS]

    def test_neighbours_count_even_without_accounts(self) -> None:
        """Les comptes d'une société qui n'a pas chuté ne sont pas demandés."""
        others = [foreign(str(n), n, history=StatementHistory()) for n in range(2, 6)]
        search = find_ideas([foreign(), *others], TODAY, _RATES)
        assert search.steps[Market.WORLD] == SearchSteps(5, 1, 1)
        assert search.ideas[0].arguments[0].doubt is Doubt.WHOLE_SECTOR
        elsewhere = Abroad(Region.EUROPE, "Germany", "Software", Theme.SOFTWARE)
        moved = [replace(others[0], abroad=elsewhere), *others[1:]]
        assert find_ideas([foreign(), *moved], TODAY, _RATES).ideas[0].arguments[0].value is None


class TestObstacles:
    """Une seule raison suffit, et un chiffre absent en est une."""

    @pytest.mark.parametrize(
        ("now", "expected"),
        [
            # Ajouter les intérêts à une perte peut la changer en bénéfice.
            ({Figure.PRETAX_INCOME: -1.0}, Obstacle.OPERATING_LOSS),
            ({Figure.PRETAX_INCOME: None}, Obstacle.UNCLEAR_ACCOUNTS),
            ({Figure.OPERATING_PROFIT: 320 * _M * 0.17}, Obstacle.FALLING_MARGIN),
            ({Figure.OPERATING_CASH_FLOW: -1.0}, Obstacle.CASH_GOES_OUT),
            ({Figure.OPERATING_CASH_FLOW: None}, Obstacle.UNCLEAR_ACCOUNTS),
            ({Figure.SHARES_OUTSTANDING: 11.1 * _M}, Obstacle.DILUTION),
            ({Figure.ACQUISITIONS: 51 * _M}, Obstacle.BOUGHT_GROWTH),
            ({Figure.ASSETS: None}, Obstacle.UNCLEAR_ACCOUNTS),
        ],
        ids=lambda value: "" if isinstance(value, dict) else value.value,
    )
    def test_one_reason(self, now: _Changes, expected: Obstacle) -> None:
        assert _obstacles(half_years(now)) == {expected}

    @pytest.mark.parametrize(
        "now",
        [
            {Figure.PRETAX_INCOME: 0.0},
            {Figure.SHARES_OUTSTANDING: 11 * _M},
            {Figure.ACQUISITIONS: 50 * _M},
        ],
    )
    def test_just_inside_the_limits(self, now: _Changes) -> None:
        assert not _obstacles(half_years(now))

    def test_purchases_are_counted_over_a_whole_year(self) -> None:
        bought = {Figure.ACQUISITIONS: 26 * _M}
        assert _obstacles(half_years(bought, bought)) == {Obstacle.BOUGHT_GROWTH}
        assert not _obstacles(half_years(bought, year_ago=bought))

    def test_growth_that_slows_down(self) -> None:
        slower = half_years(sales=(320, 330, 200, 200, 160))
        assert _obstacles(slower) == {Obstacle.SLOWING_GROWTH}


class TestSteps:
    """Qui est étudié, et qui ne l'est pas."""

    @pytest.mark.parametrize(
        ("currency", "sales", "count"),
        [
            ("EUR", (320, 290, 200, 200, 160), 1),
            # Le même nombre de yens ne fait que 3,5 millions d'euros par an.
            ("JPY", (320, 290, 200, 200, 160), 0),
            ("JPY", (32_000, 29_000, 20_000, 20_000, 16_000), 1),
            # Une devise sans taux : sa taille ne peut pas être comparée.
            ("USD", (320, 290, 200, 200, 160), 0),
        ],
    )
    def test_size_is_compared_in_euros(
        self, currency: str, sales: tuple[float, ...], count: int
    ) -> None:
        found = foreign(history=half_years(currency=currency, sales=sales))
        search = find_ideas([found], TODAY, _RATES)
        assert (search.steps[Market.WORLD].fallen, len(search.ideas)) == (count, count)

    def test_half_year_stays_recent_until_the_next_one(self) -> None:
        # Un cours récent dans les deux cas : seul l'âge des comptes change.
        end = date(2026, 6, 30)
        for days, count in ((210, 1), (211, 0)):
            today = end + timedelta(days)
            shift = today - TODAY
            moved = {day + shift: price for day, price in prices().items()}
            found = foreign(listings=(replace(listing(), prices=moved),))
            assert len(find_ideas([found], today, _RATES).ideas) == count, days

    def test_share_that_has_not_fallen(self) -> None:
        calm = foreign(listings=(listing(last=75.0),))
        search = find_ideas([calm], TODAY, _RATES)
        assert search.steps[Market.WORLD] == SearchSteps(1, 0, 0)

    def test_each_market_is_counted_apart(self) -> None:
        search = find_ideas([candidate("1"), foreign("2", 2)], TODAY, _RATES)
        assert search.steps == {
            Market.AMERICAN: SearchSteps(1, 1, 1),
            Market.WORLD: SearchSteps(1, 1, 1),
        }
        assert {found.company for found in search.ideas} == {"1", "2"}

    def test_american_search_does_not_need_exchange_rates(self) -> None:
        search = find_ideas([candidate("1"), foreign("2", 2)], TODAY)
        assert [found.company for found in search.ideas] == ["1"]


class TestChoice:
    """Trois idées au plus, prises d'abord dans des parties du monde différentes."""

    @staticmethod
    def _chosen(*ideas: Idea) -> str:
        return "".join(shown.company for shown in choose_ideas(ideas))

    def test_one_per_part_of_the_world_first(self) -> None:
        american = [idea(str(n)) for n in range(1, 5)]
        asian, french = foreign_idea("5", region=Region.ASIA), foreign_idea("6")
        assert self._chosen(*american, asian, french) == "156"
        assert self._chosen(*american, asian) == "152"
        assert self._chosen(*american) == "123"

    def test_another_continent_is_not_always_another_bet(self) -> None:
        same = foreign_idea("3", region=Region.ASIA, moves_with=("1",))
        assert self._chosen(idea("1"), idea("2"), same) == "12"
