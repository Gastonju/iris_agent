"""Tests du bilan des idées et de son fichier : rien ne s'efface, rien d'incomplet ne passe."""

from __future__ import annotations

import csv
import gzip
import io
import json
from collections.abc import Callable, Collection, Mapping
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.adapters.published_ideas import (
    VERSION,
    UnreadableIdeas,
    read_books,
    read_stop,
    write_books,
)
from modules.portfolio.adapters.published_quotes import write_directory
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.idea import (
    Argument,
    Candidate,
    ChangeRange,
    CompanyEvent,
    Doubt,
    EventKind,
    Idea,
    IdeaBook,
    IdeaSearch,
    Listing,
    Market,
    Obstacle,
    Region,
    SalesForecast,
    SearchSteps,
    Theme,
    TrackedIdea,
    TradedPrice,
)
from modules.portfolio.entities.listed_company import ListedCompany
from modules.portfolio.entities.official_filing import OfficialFiling
from modules.portfolio.use_cases.find_ideas import find_ideas
from modules.portfolio.use_cases.track_ideas import WORLD_FUND, judge, update_book
from scripts.market_data import __main__ as night_job
from scripts.market_data import datasets, ideas
from scripts.market_data.publish import read_json, write_json
from scripts.market_data.run_report import SourceReport, Status
from tests._companies import RATES, quote
from tests._ideas import (
    APPLE,
    FILING,
    FRENCH_DOCUMENT,
    LAST_DAY,
    MICROSOFT,
    NEW_FIELDS,
    book,
    candidate,
    filed,
    first_version,
    foreign,
    foreign_idea,
    idea,
    listing,
    prices,
    quarters,
    tracked,
)
from tests._statements import TODAY

_NOTHING = IdeaSearch((), {})
# Une société inventée, cotée à New York et enregistrée en Irlande.
_IRISH = "IE00TEST0000"
_FUND = {TODAY - timedelta(back): 100.0 + (0.1 * (60 - back)) for back in range(61)}


def _update(
    before: IdeaBook | None,
    *candidates: Candidate,
    today: date = TODAY,
    fund: dict[date, float] | None = None,
) -> IdeaBook:
    search = find_ideas(candidates, today)
    return update_book(before, search, candidates, _FUND if fund is None else fund, today)


def _with_forecast() -> Idea:
    """Une idée dont Iris connaît tout : ce que suppose son prix, et ce que prévoit sa direction."""
    return idea(
        net_margin=0.08,
        free_cash_flow=1.0e8,
        cash_yield=0.02,
        needed_growth=0.21,
        actual_growth=0.09,
        actual_years=5,
        forecast=SalesForecast(120.0, 130.0, 100.0),
        market_change=-0.03,
        neighbours=ChangeRange(-0.36, -0.28),
        events=(CompanyEvent(EventKind.RESTRUCTURING, date(2026, 11, 20), FILING),),
        arguments=(
            Argument(Doubt.DEMANDING_PRICE, 0.21),
            Argument(Doubt.DECLARED_EVENT),
            Argument(Doubt.NEIGHBOURS_FELL, -0.28),
            Argument(Doubt.GUIDED_SLOWDOWN, 0.3),
            Argument(Doubt.UNKNOWN_CAUSE),
        ),
    )


def _followed(
    before: TrackedIdea, found: Candidate | None = None, today: date = TODAY
) -> TrackedIdea:
    known = [found or candidate(), candidate("other")]
    after = update_book(book(tracked=(before,)), _NOTHING, known, _FUND, today)
    (followed,) = after.tracked
    return followed


class TestTracking:
    """Chaque idée est figée à sa sortie, puis suivie un an."""

    def test_first_night(self) -> None:
        found = _update(None, candidate())
        (first,) = found.tracked
        assert (found.searched_on, found.prices_until) == (TODAY, LAST_DAY)
        assert (first.found_on, first.price_day, first.measured_on) == (TODAY, LAST_DAY, LAST_DAY)
        assert (first.price, first.gain, first.fund_gain) == (found.ideas[0].price, 0.0, 0.0)
        assert (first.growth, first.held) == (pytest.approx(0.6), None)

    def test_its_threshold_is_fixed_the_first_night(self) -> None:
        """Une prévision qui change ensuite ne doit pas déplacer le but."""
        found = idea(forecast=SalesForecast(145.0, 150.0, 100.0))
        first = update_book(None, IdeaSearch((found,), {}), [candidate()], _FUND, TODAY)
        assert first.tracked[0].least_growth == pytest.approx(0.45)
        lower = replace(found, forecast=SalesForecast(105.0, 110.0, 100.0))
        next_day = TODAY + timedelta(1)
        second = update_book(first, IdeaSearch((lower,), {}), [candidate()], _FUND, next_day)
        assert [known.least_growth for known in second.tracked] == [pytest.approx(0.45)]

    def test_an_idea_already_tracked_keeps_its_old_rule(self) -> None:
        before = book(tracked=(tracked(),))
        found = idea(forecast=SalesForecast(145.0, 150.0, 100.0))
        after = update_book(before, IdeaSearch((found,), {}), [candidate()], _FUND, TODAY)
        assert [known.least_growth for known in after.tracked] == [None]

    def test_every_idea_is_tracked_even_those_not_shown(self) -> None:
        # Sans argument précis contre elle, une société n'est pas montrée. Elle est suivie.
        heavy = quarters({"receivables": 90 * 1e6}, {"receivables": 40 * 1e6})
        found = _update(None, candidate("1"), candidate("2", history=heavy))
        assert [(idea.company, idea.among_first) for idea in found.tracked] == [
            ("1", False),
            ("2", True),
        ]

    def test_the_number_of_different_bets_goes_with_the_list_of_the_day(self) -> None:
        heavy = quarters({"receivables": 90 * 1e6}, {"receivables": 40 * 1e6})
        twins = [candidate(str(n), history=heavy) for n in range(3)]
        first = _update(None, *twins)
        assert first.bets == 1.0
        assert _update(first, twins[0]).bets is None

    def test_same_company_is_not_counted_twice_in_a_year(self) -> None:
        first = _update(None, candidate())
        again = _update(first, candidate())
        assert again.tracked == first.tracked
        old = replace(first.tracked[0], found_on=TODAY - timedelta(365))
        year_later = _update(replace(first, tracked=(old,)), candidate())
        assert [idea.found_on for idea in year_later.tracked] == [old.found_on, TODAY]

    def test_nothing_ever_disappears(self) -> None:
        gone = tracked("gone")
        found = _update(book(tracked=(gone,)), candidate())
        assert found.tracked[0] == gone
        assert len(found.tracked) == 2

    def test_price_and_fund_are_measured_between_the_same_days(self) -> None:
        start = date(2026, 12, 1)
        found = _followed(tracked(price_day=start, found_on=start, gain=0.0, fund_gain=None))
        closes = {day: price.close for day, price in candidate().listings[0].prices.items()}
        assert found.measured_on == LAST_DAY
        assert found.gain == pytest.approx(closes[LAST_DAY] / closes[start] - 1)
        assert found.fund_gain == pytest.approx(_FUND[LAST_DAY] / _FUND[start] - 1)
        assert found.lead == pytest.approx(found.gain - (found.fund_gain or 0))

    def test_measure_stops_after_a_year(self) -> None:
        # Trouvée il y a 370 jours : les cinq derniers jours ne comptent pas.
        start = TODAY - timedelta(370)
        found = _followed(tracked(price_day=start, found_on=start, fund_gain=None))
        assert start + timedelta(358) <= found.measured_on <= start + timedelta(365)

    @pytest.mark.parametrize(
        "change",
        [
            lambda c: replace(c, listings=()),
            lambda c: replace(c, listings=(listing(MICROSOFT),)),
        ],
        ids=["plus cotée", "autre titre"],
    )
    def test_share_that_is_gone_keeps_its_last_result(
        self, change: Callable[[Candidate], Candidate]
    ) -> None:
        before = tracked(gain=-0.9)
        after = _followed(before, change(candidate()))
        assert (after.gain, after.fund_gain, after.measured_on) == (-0.9, 0.02, LAST_DAY)

    def test_night_without_the_fund_keeps_the_last_comparison(self) -> None:
        before = tracked()
        search = IdeaSearch((), {})
        after = update_book(book(tracked=(before,)), search, [candidate()], {}, TODAY)
        assert after.tracked == (before,)

    @staticmethod
    def _after_a_jump(factor: float, *jumps: PriceJump, stop: bool = False) -> Candidate:
        """Cours stables à 100 jusqu'au 10 décembre, multipliés ce jour-là, ou arrêtés."""
        crash = date(2026, 12, 10)
        series = {
            day: TradedPrice(100.0 * (factor if day >= crash else 1.0), 5_000.0)
            for day in candidate().listings[0].prices
            if not (stop and day >= crash)
        }
        return candidate(listings=(replace(listing(jumps=jumps), prices=series),))

    @pytest.mark.parametrize(("factor", "gain"), [(0.4, -0.6), (1.6, 0.0)])
    def test_unexplained_jump_is_read_at_worst(self, factor: float, gain: float) -> None:
        """Une action qui perd 60 % en un jour ne garde pas son ancien résultat."""
        before = tracked(gain=0.1, price=100.0, measured_on=date(2026, 12, 9))
        found = _followed(before, self._after_a_jump(factor))
        assert (found.gain, found.measured_on) == (pytest.approx(gain), LAST_DAY)
        assert (found.is_worst_case, found.is_stale) == (True, False)
        assert found.fund_gain == pytest.approx(_FUND[LAST_DAY] / _FUND[before.price_day] - 1)

    def test_proof_found_later_corrects_the_result(self) -> None:
        doubtful = _followed(tracked(), self._after_a_jump(0.5))
        assert (doubtful.gain, doubtful.is_worst_case) == (pytest.approx(-0.5), True)
        split = PriceJump(date(2026, 12, 9), date(2026, 12, 10), Verdict.SPLIT, 2.0)
        corrected = _followed(doubtful, self._after_a_jump(0.5, split))
        assert (corrected.gain, corrected.is_worst_case) == (pytest.approx(0.0), False)

    def test_prices_that_stopped_are_said(self) -> None:
        before = tracked(gain=0.3, measured_on=date(2026, 12, 9))
        stopped = self._after_a_jump(1.0, stop=True)
        for found in (_followed(before, stopped), _followed(before, candidate(listings=()))):
            assert (found.gain, found.measured_on) == (0.3, date(2026, 12, 9))
            assert found.is_stale
        # Une semaine sans cours arrive avec les jours fériés : ce n'est pas encore un arrêt.
        assert not _followed(before, stopped, date(2026, 12, 16)).is_stale
        assert _followed(before, stopped, date(2026, 12, 17)).is_stale
        assert not _followed(replace(before, is_stale=True)).is_stale

    def test_share_gone_after_its_year_has_a_full_result(self) -> None:
        start = TODAY - timedelta(400)
        ended = tracked(found_on=start, price_day=start, measured_on=start + timedelta(364))
        assert not _followed(ended, candidate(listings=())).is_stale
        early = replace(ended, measured_on=start + timedelta(300))
        assert _followed(early, candidate(listings=())).is_stale

    def test_split_of_the_fund_is_not_a_crash(self) -> None:
        # Lue comme une chute, elle donnerait 50 points d'avance à toutes les idées.
        halved = {
            day: price / (2 if day >= date(2026, 12, 10) else 1) for day, price in _FUND.items()
        }
        before = tracked()
        after = update_book(book(tracked=(before,)), _NOTHING, [candidate()], halved, TODAY)
        assert after.tracked == (before,)

    def test_answer_comes_from_the_very_next_quarter(self) -> None:
        # Le tri portait sur le trimestre d'il y a six mois : la réponse est celui d'après.
        history = quarters()
        asked, answer = history.quarters[2], history.quarters[1]
        found = _followed(tracked(period_end=asked.end))
        assert found.next_period_end == answer.end
        assert found.next_growth == pytest.approx(0.5)
        assert found.held is True
        frozen = replace(found, next_growth=0.1)
        assert _followed(frozen).next_growth == 0.1
        assert frozen.held is False

    def test_unknown_growth_is_not_an_answer(self) -> None:
        history = quarters(year_ago={"revenue": None})
        found = _followed(tracked(period_end=history.quarters[1].end), candidate(history=history))
        assert (found.next_period_end, found.held) == (history.quarters[0].end, None)

    def test_growth_holds_at_what_was_said_the_day_the_idea_came_out(self) -> None:
        """Une idée d'avant ce seuil garde la règle qu'elle avait : la moitié de sa hausse."""
        promised = tracked(growth=0.6, least_growth=0.4)
        assert replace(promised, next_growth=0.4).held is True
        assert replace(promised, next_growth=0.39).held is False
        assert replace(promised, next_growth=0.39, least_growth=None).held is True
        assert promised.held is None

    def test_sales_right_at_the_bottom_of_the_forecast_hold(self) -> None:
        """Le même chiffre, calculé de deux façons, n'est pas en dessous de lui-même."""
        assert tracked(least_growth=0.1 + 0.2, next_growth=0.3).held is True

    def test_the_forecast_replaces_half_the_growth(self) -> None:
        assert idea(growth=0.6).least_growth == 0.3
        told = idea(growth=0.6, forecast=SalesForecast(145, 150, 100))
        assert told.least_growth == pytest.approx(0.45)

    def test_growth_holds_at_half_its_strength(self) -> None:
        assert tracked(growth=0.6, next_growth=0.3).held is True
        assert tracked(growth=0.6, next_growth=0.29).held is False


class TestRecord:
    """Le bilan compte tout, et dit quand les idées ne servent à rien."""

    def _old(self, number: int, gain: float) -> list[TrackedIdea]:
        start = TODAY - timedelta(365)
        return [
            tracked(str(i), found_on=start, price_day=start, gain=gain, fund_gain=0.1)
            for i in range(number)
        ]

    def test_counts(self) -> None:
        found = judge(
            [
                *self._old(1, 0.3),
                *self._old(1, 0.0),
                tracked(next_growth=0.5),
                tracked(next_growth=0.1),
                tracked(fund_gain=None),
            ],
            TODAY,
        )
        assert (found.issued, found.answered, found.held) == (5, 2, 1)
        # Seules celles qui ont un an entier sont jugées sur leur cours.
        assert (found.judged, found.ahead) == (2, 1)
        assert found.lead == pytest.approx((0.2 - 0.1) / 2)

    def test_uncertain_results_count_and_are_said(self) -> None:
        # Les retirer cacherait surtout des ratés.
        sure, *others = self._old(3, -0.5)
        doubtful = [replace(others[0], is_worst_case=True), replace(others[1], is_stale=True)]
        found = judge([sure, *doubtful, tracked(is_stale=True)], TODAY)
        assert (found.judged, found.uncertain) == (3, 2)
        assert found.lead == pytest.approx(-0.6)
        assert judge([sure], TODAY).uncertain == 0

    def test_empty(self) -> None:
        found = judge((), TODAY)
        assert (found.issued, found.judged, found.lead, found.failed) == (0, 0, None, False)

    @pytest.mark.parametrize(
        ("number", "gain", "failed"),
        [(20, 0.05, True), (20, 0.1, True), (20, 0.15, False), (19, 0.05, False)],
    )
    def test_failure(self, number: int, gain: float, failed: bool) -> None:
        assert judge(self._old(number, gain), TODAY).failed is failed


class TestFile:
    """Le fichier est relu comme n'importe quel fichier téléchargé."""

    @staticmethod
    def _content(found: IdeaBook) -> dict[str, Any]:
        """Un bilan tel qu'il est écrit dans le fichier, prêt à être abîmé."""
        text = json.dumps(write_books({Currency.EURO: found}), allow_nan=False)
        content: dict[str, Any] = json.loads(text)["books"]["EUR"]
        return content

    @staticmethod
    def _read(content: object, today: date) -> IdeaBook:
        return read_books({"version": VERSION, "books": {"EUR": content}}, today)[Currency.EURO]

    def test_round_trip(self) -> None:
        uncertain = tracked("3", is_worst_case=True, is_stale=True)
        many = (tracked(), tracked("2", next_growth=0.2, fund_gain=None), uncertain)
        full = book(tracked=many, bets=1.6)
        assert self._read(self._content(full), TODAY) == full
        found = _update(None, candidate())
        official = replace(found, ideas=(replace(found.ideas[0], accounts_source=FILING),))
        assert self._read(self._content(official), TODAY) == official
        empty = book(ideas=(), tracked=())
        assert self._read(self._content(empty), TODAY) == empty

    def test_ideas_from_abroad(self) -> None:
        steps = {Market.AMERICAN: SearchSteps(1, 1, 1), Market.WORLD: SearchSteps(9, 2, 4)}
        found = book(steps=steps, ideas=(foreign_idea(),))
        assert self._read(self._content(found), TODAY) == found
        known = {"accounts_day": date(2026, 9, 15), "accounts_source": FRENCH_DOCUMENT}
        french = replace(found, ideas=(foreign_idea(**known),))
        assert self._read(self._content(french), TODAY) == french

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            # Un document sans date, une date sans document, ou un lien d'un autre pays.
            ("accounts_source", FRENCH_DOCUMENT),
            ("accounts_day", "2026-09-15"),
            ("announcement_day", "2026-09-15"),
            ("arguments", []),
            ("region", 3),
            ("market", None),
        ],
    )
    def test_idea_from_abroad_that_must_not_be_shown(self, field: str, value: object) -> None:
        content = self._content(book(ideas=(foreign_idea(),)))
        content["ideas"][0][field] = value
        with pytest.raises(UnreadableIdeas):
            self._read(content, TODAY)

    @pytest.mark.parametrize("page", [FILING, "https://example.com/rapport.pdf"])
    def test_link_from_abroad_is_the_official_site(self, page: str) -> None:
        content = self._content(book(ideas=(foreign_idea(),)))
        content["ideas"][0] |= {"accounts_day": "2026-09-15", "accounts_source": page}
        with pytest.raises(UnreadableIdeas, match="source inattendue"):
            self._read(content, TODAY)

    def test_american_idea_never_goes_without_its_documents(self) -> None:
        content = self._content(book())
        content["ideas"][0] |= {"accounts_day": None, "accounts_source": ""}
        with pytest.raises(UnreadableIdeas, match="source manquante"):
            self._read(content, TODAY)

    def test_a_past_growth_and_its_length_go_together(self) -> None:
        for growth, years in ((None, 5), (0.09, None)):
            wrong = replace(idea(), actual_growth=growth, actual_years=years)
            with pytest.raises(UnreadableIdeas, match="durée inconnue"):
                self._read(self._content(book(ideas=(wrong,))), TODAY)

    def test_what_the_price_and_the_management_say(self) -> None:
        told = book(ideas=(_with_forecast(),), tracked=(tracked(least_growth=0.21),))
        assert self._read(self._content(told), TODAY) == told

    def test_an_edition_from_before_these_fields_is_read(self) -> None:
        """Le fichier déjà en ligne ne dit rien de l'année, de la date attendue, ni des paris."""
        content = json.loads(json.dumps(write_books({Currency.EURO: book(bets=1.6)})))
        old = content["books"]["EUR"]
        del content["stopped_on"], old["bets"]
        for name in NEW_FIELDS:
            del old["ideas"][0][name]
        del old["tracked"][0]["least_growth"]
        assert read_stop(content, TODAY) is None
        expected = book(ideas=(idea(**NEW_FIELDS),), bets=None)
        assert read_books(content, TODAY) == {Currency.EURO: expected}

    @pytest.mark.parametrize("stopped_on", ["2027-01-01", "hier", 3, True])
    def test_a_wrong_stop_is_refused(self, stopped_on: object) -> None:
        content = write_books({Currency.EURO: book()}) | {"stopped_on": stopped_on}
        with pytest.raises(UnreadableIdeas):
            read_books(content, TODAY)

    def test_first_version_keeps_every_idea(self) -> None:
        """Les idées publiées avant la recherche hors des États-Unis restent dans le bilan."""
        answered = tracked("2", next_period_end=LAST_DAY, next_growth=0.4)
        before = idea(**NEW_FIELDS)
        now = book(tracked=(tracked(), answered), ideas=(before,))
        old = first_version(now)
        assert read_books(old, TODAY) == {Currency.EURO: now}
        assert now.ideas[0].region is Region.UNITED_STATES
        with pytest.raises(UnreadableIdeas):
            read_books(old | {"version": 2}, TODAY)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("arguments", []),
            ("arguments", [{"doubt": 3, "value": None}]),
            ("accounts_source", "https://example.com/rapport"),
            ("announcement_source", "javascript:alert(1)"),
            ("announcement_source", FILING + '" onclick="x'),
            ("price_day", None),
            ("price_day", "2026-12-27"),
            ("accounts_day", "2026-09-01"),
            ("price", 0),
            ("price", 101.0),
            ("price", "60"),
            ("price", True),
            ("growth", float("inf")),
            ("name", "A" * 201),
            ("name", 12),
            ("guidance_raised", 1),
            ("isin", "US0378331006"),
            ("moves_with", "12"),
            ("year_change", -1.0),
            ("year_change", float("nan")),
            ("year_change", "0.2"),
            # Le jour du tri, puis le lendemain de la limite légale.
            ("next_accounts_expected", "2026-12-26"),
            ("next_accounts_expected", "2027-03-31"),
            ("next_accounts_expected", "bientôt"),
            ("needed_growth", -1.0),
            ("market_change", -1.0),
            ("neighbours", {"low": -1.0, "high": -0.3}),
            ("neighbours", {"low": -0.3, "high": -0.4}),
            ("neighbours", {"low": -0.3}),
            ("neighbours", -0.3),
            ("events", [{"kind": "impairment", "day": "2026-11-20", "source": "https://a.com"}]),
            # La veille du plus haut, puis le lendemain du tri.
            ("events", [{"kind": "impairment", "day": "2026-09-29", "source": FILING}]),
            ("events", [{"kind": "impairment", "day": "2026-12-27", "source": FILING}]),
            ("events", [{"kind": "impairment", "day": "2026-11-20"}]),
            ("events", "non"),
            # Les durées que la page sait dire : un, trois ou cinq ans.
            ("actual_years", None),
            ("actual_years", 4),
            ("twelve_months_end", "2026-12-27"),
            ("forecast", {"low": 130.0, "high": 120.0, "year_ago": 100.0}),
            ("forecast", {"low": 0.0, "high": 120.0, "year_ago": 100.0}),
            ("forecast", {"low": 120.0, "high": 130.0, "year_ago": 0.0}),
            ("forecast", {"low": 120.0, "high": 130.0}),
            # Un argument sans les chiffres que cite sa phrase.
            ("arguments", [{"doubt": "still_high", "value": None}]),
            ("arguments", [{"doubt": "neighbours_fell", "value": None}]),
            ("forecast", None),
            ("needed_growth", None),
        ],
    )
    def test_idea_that_must_not_be_shown(self, field: str, value: object) -> None:
        content = self._content(book(ideas=(_with_forecast(),)))
        content["ideas"][0][field] = value
        with pytest.raises(UnreadableIdeas):
            self._read(content, TODAY)

    @pytest.mark.parametrize("field", ["arguments", "price_day", "accounts_source"])
    def test_missing_field(self, field: str) -> None:
        content = self._content(book())
        del content["ideas"][0][field]
        with pytest.raises(UnreadableIdeas):
            self._read(content, TODAY)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("searched_on", "2026-12-27"),
            ("prices_until", "2026-12-28"),
            ("steps", []),
            ("tracked", None),
            ("bets", 0.9),
            ("bets", 10.1),
            ("bets", "1.6"),
        ],
    )
    def test_file_as_a_whole(self, field: str, value: object) -> None:
        with pytest.raises(UnreadableIdeas):
            self._read(self._content(book()) | {field: value}, TODAY)

    @pytest.mark.parametrize("content", [None, [], {}, "x", 3])
    def test_other_content(self, content: object) -> None:
        with pytest.raises(UnreadableIdeas):
            read_books(content, TODAY)

    def test_each_currency_has_its_own_book(self) -> None:
        books = {Currency.EURO: book(), Currency.DOLLAR: book(ideas=())}
        assert read_books(json.loads(json.dumps(write_books(books))), TODAY) == books

    @pytest.mark.parametrize(
        "change",
        [
            {"version": 0},
            {"books": {}},
            {"books": None},
            {"books": {"USD": "euros"}},
            {"books": {"EUR": "euros", "USD": {}}},
        ],
        ids=["version", "vide", "absent", "sans euros", "dollars abîmés"],
    )
    def test_books_as_a_whole(self, change: dict[str, Any]) -> None:
        books = change.get("books")
        if isinstance(books, dict):
            good = self._content(book())
            books = {key: good if value == "euros" else value for key, value in books.items()}
            change = {"books": books}
        content = {"version": VERSION, "books": {"EUR": self._content(book())}} | change
        with pytest.raises(UnreadableIdeas):
            read_books(content, TODAY)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("price", -1.0),
            ("gain", -1.5),
            ("measured_on", "2026-11-01"),
            ("found_on", "2027-01-01"),
            ("is_stale", None),
            ("is_worst_case", 1),
            ("least_growth", -1.0),
            ("least_growth", "0.2"),
        ],
    )
    def test_tracked_idea(self, field: str, value: object) -> None:
        content = self._content(book())
        content["tracked"][0][field] = value
        with pytest.raises(UnreadableIdeas):
            self._read(content, TODAY)


def _table(directory: Path, family: datasets.Family, part: str, *rows: dict[str, object]) -> None:
    text = io.StringIO()
    table = csv.DictWriter(text, family.columns, restval="")
    table.writeheader()
    table.writerows(rows)
    path = directory / family.file_name(part)
    path.write_bytes(gzip.compress(text.getvalue().encode()))


def _json(directory: Path, name: str, content: object) -> None:
    (directory / name).write_bytes(gzip.compress(json.dumps(content).encode()))


@pytest.fixture
def night(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Fichiers d'une nuit, avec une seule société, qui passe le tri."""
    monkeypatch.setattr(ideas, "_FEWEST_EXAMINED", 1)
    share = candidate().listings[0]
    rows = [
        # Le même jour, un cours en dollars, et ceux d'un titre remplacé depuis : à ne pas lire.
        {"isin": isin, "day": day, "close": close, "currency": currency, "turnover": turnover}
        for day, price in share.prices.items()
        for isin, close, currency, turnover in (
            (share.isin, price.close, "EUR", 5_000),
            (share.isin, price.close * 1.2, "USD", 5_000),
            (MICROSOFT, price.close * 1.2, "EUR", 9_000),
        )
    ]
    _table(tmp_path, datasets.SPARCERO_PRICES, "2026-12", *rows)
    fund = [
        {"isin": WORLD_FUND, "day": day, "close": close, "currency": "EUR", "turnover": 1}
        for day, close in _FUND.items()
    ]
    _table(tmp_path, datasets.EURONEXT_PRICES, "2026-12", *fund)
    _table(tmp_path, datasets.AMERICAN_COMPANIES, "", {"company": "1", "sic": "3674"})
    _table(tmp_path, datasets.AMERICAN_JUMPS, "")
    _table(
        tmp_path,
        datasets.AMERICAN_TICKERS,
        "",
        {"isin": share.isin, "ticker": "T1", "company": "1"},
        {"isin": MICROSOFT, "ticker": "OLD", "company": "1", "replaced_on": "2026-12-01"},
    )
    periods = [
        {
            "start": quarter.start.isoformat(),
            "end": quarter.end.isoformat(),
            "figures": {name: float(amount.value) for name, amount in quarter.amounts.items()},
        }
        for quarter in quarters().quarters
    ]
    company = {
        "name": "Company Inc.",
        "tickers": ["T1"],
        "published": "2026-11-05",
        "source": FILING,
        "currency": "USD",
        "standard": "us-gaap",
        "scope": "consolidated",
        "tags": {name: name for name in periods[0]["figures"]},
        "periods": periods,
    }
    _json(tmp_path, "quarters-us.json.gz", {"1": company, "2": company})
    _json(tmp_path, "accounts-us.json.gz", {"3": company})
    release = {"company": "1", "source": FILING, "headline": "Raises full-year guidance"}
    day = {"missed": [], "releases": [release | {"highlights": "", "outlook": ""}]}
    _json(tmp_path, "results-us-2026-11.json.gz", {"2026-11-04": day})
    return tmp_path


class TestNight:
    """La tâche de nuit prépare les idées avec les fichiers des autres sources."""

    @staticmethod
    def _prepare(directory: Path, today: date = TODAY) -> tuple[IdeaBook, SourceReport]:
        report = SourceReport()
        ideas.prepare_ideas(directory, today, report)
        path = directory / "ideas.json.gz"
        assert datasets.check_dataset(path, datasets.IDEAS, today).records > 0
        return TestNight._published(directory, today)[Currency.EURO], report

    @staticmethod
    def _published(directory: Path, today: date = TODAY) -> dict[Currency, IdeaBook]:
        content = gzip.decompress((directory / "ideas.json.gz").read_bytes())
        return read_books(json.loads(content), today)

    def test_idea_found_in_the_files(self, night: Path) -> None:
        found, report = self._prepare(night)
        (shown,) = found.ideas
        assert (shown.ticker, shown.name) == ("T1", "Company Inc.")
        assert shown.theme is Theme.ELECTRONICS
        assert (shown.guidance_raised, shown.price) == (True, pytest.approx(60.0))
        assert found.tracked[0].fund_gain == 0.0
        assert report.coverage["EUR_ideas"] == report.coverage["EUR_american_examined"] == 1
        # Sans les taux de change, aucune liste en dollars.
        assert set(self._published(night)) == {Currency.EURO}
        assert report.problems == []

    def test_the_price_is_the_one_of_the_company_sheet(self, night: Path) -> None:
        """Le répertoire que lit l'application donne le cours et le taux de change des deux."""
        path = night / "quarters-us.json.gz"
        accounts = json.loads(gzip.decompress(path.read_bytes()))
        for period in accounts["1"]["periods"]:
            period["figures"]["capex"] = 5e6
        accounts["1"]["tags"]["capex"] = "capex"
        _json(night, path.name, accounts)
        without, _ = self._prepare(night)
        assert (without.ideas[0].free_cash_flow, without.ideas[0].cash_yield) == (60e6, None)
        listed = ListedCompany("1", "36", {APPLE: quote("60", LAST_DAY)})
        _json(night, "company-directory.json.gz", write_directory([listed], RATES))
        found, _ = self._prepare(night)
        # 60 M$ d'argent libre par an, et dix millions d'actions à 75 $.
        assert found.ideas[0].cash_yield == pytest.approx(60 / 750)

    def test_the_sheets_are_ready_before_the_ideas(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """La nuit ne reprend pas le répertoire de la veille : avant lui, aucun prix n'est connu."""
        steps: list[str] = []
        for name in [name for name in vars(night_job) if name.startswith("_update_")]:
            monkeypatch.setattr(night_job, name, lambda *_, _name=name: steps.append(_name))
        monkeypatch.setattr(night_job, "_read_rates", lambda _: {})
        monkeypatch.setattr(night_job, "_prepare_release", lambda *_: None)
        monkeypatch.setattr(night_job, "overall_status", lambda _: Status.SUCCESS)
        monkeypatch.setattr(night_job._Night, "attempt", lambda *_: None)
        monkeypatch.setattr("sys.argv", ["market_data", str(tmp_path)])
        night_job.main()
        wanted = ["_update_trends", "_update_company_files", "_update_ideas", "_update_news"]
        assert [step for step in steps if step in wanted] == wanted

    def test_the_filings_of_the_companies_that_fell_are_read(self, night: Path) -> None:
        """Dans les deux devises, avec une seule lecture."""
        asked: list[Collection[str]] = []
        event = filed(date(2026, 12, 1), "2.05")

        def read(companies: Collection[str]) -> dict[str, tuple[OfficialFiling, ...]]:
            asked.append(companies)
            return {"1": (event,), "99": ()}

        ideas.prepare_ideas(night, TODAY, SourceReport(), (), self._rates(), read)
        assert asked == [{"1"}]
        for found in self._published(night).values():
            assert found.ideas[0].events == (
                CompanyEvent(EventKind.RESTRUCTURING, event.day, event.source),
            )
        # La nuit suivante, la SEC n'a pas répondu : l'idée sort, et dit ce qui n'a pas été lu.
        without, _ = self._prepare(night)
        assert without.ideas[0].events is None

    def test_a_company_that_fell_only_in_dollars_is_asked_too(self, night: Path) -> None:
        rows = [
            {"isin": APPLE, "day": day, "close": p.close, "currency": "EUR", "turnover": 5_000}
            for day, p in prices(last=72.0).items()
        ]
        _table(night, datasets.SPARCERO_PRICES, "2026-12", *rows)
        asked: list[Collection[str]] = []

        def read(companies: Collection[str]) -> dict[str, tuple[OfficialFiling, ...]]:
            asked.append(companies)
            return {"1": ()}

        ideas.prepare_ideas(night, TODAY, SourceReport(), (), self._rates(end=0.9), read)
        assert asked == [{"1"}]
        books = self._published(night)
        assert books[Currency.EURO].ideas == ()
        assert books[Currency.DOLLAR].ideas[0].events == ()

    def test_a_company_ruled_out_by_a_filing_stays_in_the_record(self, night: Path) -> None:
        first, _ = self._prepare(night)
        assert [idea.company for idea in first.ideas] == ["1"]
        filing = filed(date(2026, 3, 3), "4.02")
        ideas.prepare_ideas(
            night, TODAY + timedelta(1), SourceReport(), read_events=lambda _: {"1": (filing,)}
        )
        after = self._published(night, TODAY + timedelta(1))[Currency.EURO]
        assert after.ideas == ()
        assert [idea.company for idea in after.tracked] == ["1"]
        assert after.steps[Market.AMERICAN].obstacles == {Obstacle.UNRELIABLE_ACCOUNTS: 1}

    def test_a_damaged_directory_stops_the_search(self, night: Path) -> None:
        _json(night, "company-directory.json.gz", {"version": 1})
        with pytest.raises(ValueError, match="champs absents"):
            self._prepare(night)

    def test_ideas_from_abroad_join_the_american_ones(self, night: Path) -> None:
        report = SourceReport()
        abroad = [foreign("DE0007164600", 2)]
        ideas.prepare_ideas(night, TODAY, report, abroad, self._rates())
        path = night / "ideas.json.gz"
        assert datasets.check_dataset(path, datasets.IDEAS, TODAY).records > 0
        found = self._published(night)[Currency.EURO]
        assert {idea.company for idea in found.ideas} == {"1", "DE0007164600"}
        assert report.coverage["EUR_world_ideas"] == report.coverage["EUR_american_ideas"] == 1
        # La nuit suivante, le reste du monde a manqué : l'idée reste suivie, et sort de la liste.
        after, _ = self._prepare(night)
        assert [idea.company for idea in after.ideas] == ["1"]
        assert {idea.company for idea in after.tracked} == {"1", "DE0007164600"}
        assert set(after.steps) == {Market.AMERICAN}

    @staticmethod
    def _registered_abroad(
        directory: Path, known: Mapping[date, TradedPrice]
    ) -> dict[str, Listing]:
        """La société 2 a le métier et l'annonce de la 1, et un titre que la SEC ne dit pas."""
        rows = [{"company": company, "sic": "3674"} for company in "12"]
        _table(directory, datasets.AMERICAN_COMPANIES, "", *rows)
        path = directory / "results-us-2026-11.json.gz"
        days = json.loads(gzip.decompress(path.read_bytes()))
        (release,) = days["2026-11-04"]["releases"]
        days["2026-11-04"]["releases"].append(release | {"company": "2"})
        _json(directory, path.name, days)
        return {"2": Listing("T2", _IRISH, known)}

    def test_a_company_registered_abroad_is_judged_like_the_american_ones(
        self, night: Path
    ) -> None:
        """Ses comptes viennent de la SEC, son titre d'ailleurs. Seules les idées le citent."""
        new_york = self._registered_abroad(night, prices(2))
        # Celle-ci n'a pas de trimestre : la SEC ne dit rien de ses ventes.
        new_york["9"] = Listing("T9", "NL00TEST0004", prices(3))
        alone, _ = self._prepare(night)
        before = {path: path.read_bytes() for path in night.iterdir() if "ideas" not in path.name}
        report = SourceReport()
        ideas.prepare_ideas(night, TODAY, report, new_york=new_york)
        found = self._published(night)[Currency.EURO]
        assert report.coverage["EUR_american_examined"] == 2
        assert [(i.company, i.ticker, i.isin, i.market) for i in found.ideas] == [
            ("1", "T1", APPLE, Market.AMERICAN),
            ("2", "T2", _IRISH, Market.AMERICAN),
        ]
        assert {path: path.read_bytes() for path in before} == before
        # Le bilan s'est complété. Une nuit sans cette liste, il ne perd rien.
        assert [idea.company for idea in found.tracked] == ["1", "2"]
        assert found.tracked[0] == alone.tracked[0]
        after, _ = self._prepare(night, TODAY + timedelta(1))
        assert [idea.company for idea in after.ideas] == ["1"]
        assert after.tracked == found.tracked

    def test_its_splits_are_those_of_its_ticker(self, night: Path) -> None:
        """Une action divisée par deux n'a pas perdu la moitié de sa valeur."""
        first = date(2026, 11, 3)
        split = {
            "ticker": "T2",
            "company": "2",
            "last_old_day": first - timedelta(1),
            "first_new_day": first,
            "verdict": Verdict.SPLIT,
            "ratio": 2,
        }
        _table(night, datasets.AMERICAN_JUMPS, "", split)
        raw = {
            day: TradedPrice(price.close * (2 if day < first else 1), price.turnover)
            for day, price in prices(2).items()
        }
        new_york = self._registered_abroad(night, raw)
        ideas.prepare_ideas(night, TODAY, SourceReport(), new_york=new_york)
        found = self._published(night)[Currency.EURO].ideas[1]
        assert (found.company, found.high) == ("2", pytest.approx(100, rel=0.05))

    @staticmethod
    def _rates(start: float = 1.0, end: float = 1.0) -> dict[date, dict[str, float]]:
        """Un taux par jour ouvré, stable puis changé au milieu de la chute de l'action."""
        days = (LAST_DAY - timedelta(back) for back in range(400))
        return {
            day: {"EUR": 1.0, "USD": end if day >= date(2026, 11, 15) else start}
            for day in days
            if day.weekday() < 5
        }

    @pytest.mark.parametrize(
        ("last", "end", "in_euros", "in_dollars"),
        [
            (72.0, 1.0, 0, 0),
            # L'action perd 28 % en euros. Si le dollar monte, elle perd davantage en dollars.
            (72.0, 0.9, 0, 1),
            (60.0, 1.0, 1, 1),
            # S'il baisse, elle a moins chuté pour qui compte en dollars.
            (68.0, 1.1, 1, 0),
        ],
    )
    def test_each_currency_has_its_own_search(
        self, night: Path, last: float, end: float, in_euros: int, in_dollars: int
    ) -> None:
        rows = [
            {"isin": APPLE, "day": day, "close": p.close, "currency": "EUR", "turnover": 5_000}
            for day, p in prices(last=last).items()
        ]
        _table(night, datasets.SPARCERO_PRICES, "2026-12", *rows)
        report = SourceReport()
        ideas.prepare_ideas(night, TODAY, report, (), self._rates(end=end))
        books = self._published(night)
        assert len(books[Currency.EURO].ideas) == report.coverage["EUR_ideas"] == in_euros
        assert len(books[Currency.DOLLAR].ideas) == report.coverage["USD_ideas"] == in_dollars
        for shown in books[Currency.DOLLAR].ideas:
            assert shown.price == pytest.approx(last * end, rel=0.05)
            assert shown.revenue == 160e6

    def test_a_night_without_rates_keeps_the_book_in_dollars(self, night: Path) -> None:
        ideas.prepare_ideas(night, TODAY, SourceReport(), (), self._rates())
        first = self._published(night)[Currency.DOLLAR]
        assert first.tracked
        tomorrow = TODAY + timedelta(1)
        self._prepare(night, tomorrow)
        after = self._published(night, tomorrow)
        assert after[Currency.DOLLAR] == first
        assert after[Currency.EURO].searched_on == tomorrow

    def test_second_night_completes_the_first(self, night: Path) -> None:
        first, _ = self._prepare(night)
        second, _ = self._prepare(night, TODAY + timedelta(1))
        assert second.searched_on == TODAY + timedelta(1)
        assert [i.found_on for i in second.tracked] == [i.found_on for i in first.tracked]

    def test_unreadable_record_is_never_replaced(self, night: Path) -> None:
        # Repartir de zéro effacerait les ratés : mieux vaut ne rien publier de neuf.
        path = night / "ideas.json.gz"
        path.write_bytes(gzip.compress(b'{"version": 1}'))
        with pytest.raises(ValueError, match="LookupError|KeyError|champs"):
            ideas.prepare_ideas(night, TODAY, SourceReport())
        assert gzip.decompress(path.read_bytes()) == b'{"version": 1}'

    @pytest.mark.parametrize(
        "name",
        [
            "quarters-us.json.gz",
            "accounts-us.json.gz",
            "companies-us.csv.gz",
            "price-jumps-us.csv.gz",
            "tickers-us.csv.gz",
            "prices-sparcero-2026-12.csv.gz",
            "prices-euronext-2026-12.csv.gz",
        ],
    )
    def test_missing_file_stops_the_search(self, night: Path, name: str) -> None:
        (night / name).unlink()
        with pytest.raises(ValueError, match="absent"):
            ideas.prepare_ideas(night, TODAY, SourceReport())
        assert not (night / "ideas.json.gz").exists()

    def test_too_few_companies_is_a_breakdown_not_an_empty_list(
        self, night: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(ideas, "_FEWEST_EXAMINED", 2)
        with pytest.raises(ValueError, match="1 sociétés"):
            ideas.prepare_ideas(night, TODAY, SourceReport())

    @pytest.mark.parametrize(("oldest", "stops"), [(10, False), (11, True), (None, True)])
    def test_nothing_is_published_without_the_world_fund(
        self, night: Path, oldest: int | None, stops: bool
    ) -> None:
        """Sans lui, aucune idée ne serait plus jugée, et rien n'arrêterait plus la page."""
        self._prepare(night)
        before = (night / "ideas.json.gz").read_bytes()
        rows = [
            {"isin": WORLD_FUND, "day": day, "close": 100, "currency": "EUR", "turnover": 1}
            for day in _FUND
            if oldest is not None and day <= TODAY - timedelta(oldest)
        ]
        _table(night, datasets.EURONEXT_PRICES, "2026-12", *rows)
        if stops:
            with pytest.raises(ValueError, match="fonds Monde"):
                self._prepare(night)
            assert (night / "ideas.json.gz").read_bytes() == before
        else:
            self._prepare(night)

    def test_the_stop_is_the_same_in_every_currency_and_never_goes_away(self, night: Path) -> None:
        """Perdant en euros et gagnant en dollars : changer de devise ramenait les idées."""
        start = TODAY - timedelta(365)

        def followed(gain: float) -> IdeaBook:
            found = [
                tracked(str(n), found_on=start, price_day=start, gain=gain, fund_gain=0.1)
                for n in range(20)
            ]
            return book(tracked=tuple(found))

        path = night / "ideas.json.gz"
        books = {Currency.EURO: followed(0.0), Currency.DOLLAR: followed(0.3)}
        write_json(path, write_books(books))
        ideas.prepare_ideas(night, TODAY, SourceReport(), rates=self._rates())
        assert read_stop(read_json(path), TODAY) == TODAY
        # Un an plus tard, le bilan est redevenu bon : la date reste.
        write_json(path, write_books({Currency.EURO: followed(0.3)}, date(2026, 12, 1)))
        ideas.prepare_ideas(night, TODAY, SourceReport())
        assert read_stop(read_json(path), TODAY) == date(2026, 12, 1)
        # Et un bilan gagnant n'arrête rien.
        write_json(path, write_books({Currency.EURO: followed(0.3)}))
        ideas.prepare_ideas(night, TODAY, SourceReport())
        assert read_stop(read_json(path), TODAY) is None
