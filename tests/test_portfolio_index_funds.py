"""ETF du même indice : ce qui les sépare, et le prix de ce qu'ils contiennent."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from modules.portfolio.adapters.published_index_funds import (
    UnreadableIndexFunds,
    read_index_funds,
    write_index_funds,
)
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.holding import Place
from modules.portfolio.entities.index_fund import IndexFund, IndexPrice, Likeness
from modules.portfolio.entities.profile import CompanyRecord
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.entities.security import Income, Security, SecurityKind
from modules.portfolio.use_cases.compare_funds import compare_funds
from modules.portfolio.use_cases.find_exposure import find_exposure
from modules.portfolio.use_cases.prepare_statements import prepare_history
from modules.portfolio.use_cases.price_index import earnings_yield, price_index
from modules.portfolio.use_cases.review_holdings import review_holdings
from tests._funds import code, contents_book, held, index_contents, index_fund, index_fund_book
from tests._holdings import SP500, SP500_NAME, UNTIL, closes, price_book, rate_book, wave
from tests._holdings import fund as bought
from tests._statements import TODAY, filed_years, quoted

_WEEKS = 64
_MARKET = wave(1, 0.02)
# Un mois de hausse, un mois de baisse.
_DOLLAR = wave(4, 0.01)
_NAME = "Amundi S&P 500 UCITS ETF"
_USUAL = (0.0, -0.001, -0.001, -0.002)


def _listed(number: int, name: str = _NAME, income: Income = Income.KEPT) -> Security:
    return Security(code(number), name, SecurityKind.FUND, income, 10)


def _path(a_year: float = 0.0, dollar: float = 0.0, noise: float = 0.0) -> list[float]:
    """Cours du marché, avec tant de plus par an, et cette part des mouvements du dollar."""
    tilt, shake = math.log1p(a_year) / 52, wave(3, noise)
    steps = zip(_MARKET, _DOLLAR, shake, strict=True)
    return closes(
        [math.exp(math.log1p(m) + tilt + dollar * math.log1p(d) + e) - 1 for m, d, e in steps]
    )


def _dollar_rates() -> RateBook:
    """Un dollar suit `_DOLLAR`, semaine après semaine, jusqu'au vendredi de `UNTIL`."""
    values = closes(_DOLLAR)

    def units(day: date) -> float:
        back = -(-(UNTIL - day).days // 7)
        return 1 / values[max(len(values) - 1 - back, 0)]

    return rate_book(USD=units)


def _compare(
    paths: Sequence[Sequence[float | None]],
    securities: Sequence[Security] | None = None,
    rates: RateBook | None = None,
) -> list[IndexFund]:
    listed = securities or [_listed(n) for n in range(len(paths))]
    prices = price_book({s.isin: path for s, path in zip(listed, paths, strict=True)})
    found = compare_funds(listed, prices, rates or rate_book())
    return [found[security.isin] for security in listed]


class TestCompareFunds:
    def test_the_gap_of_each_year_is_found(self) -> None:
        # Le milieu perd 0,1 % par an : chacun est comparé à lui.
        found = _compare([_path(gap) for gap in (*_USUAL, -0.005)])
        assert [fund.gap for fund in found] == pytest.approx(
            [0.001, 0.0, 0.0, -0.001, -0.004], abs=2e-4
        )
        assert {fund.likeness for fund in found} == {Likeness.ALIKE}
        # Des cours sans hasard ne rendent pas la mesure parfaite pour autant.
        assert {fund.margin for fund in found} == {0.001}

    def test_noise_widens_the_margin(self) -> None:
        *_, noisy = _compare([*map(_path, _USUAL), _path(noise=0.004)])
        assert noisy.margin is not None and noisy.margin > 0.001

    def test_a_gap_no_fee_can_explain_is_pointed_out(self) -> None:
        found = _compare([*map(_path, _USUAL), _path(-0.02)])
        assert [fund.likeness for fund in found[:4]] == [Likeness.ALIKE] * 4
        assert found[4].likeness is Likeness.APART
        assert found[4].gap == pytest.approx(-0.019, abs=5e-4)

    def test_those_that_stray_do_not_move_the_middle(self) -> None:
        strays = [_path(-0.02) for _ in range(3)]
        found = _compare([*map(_path, _USUAL), *strays])
        assert [fund.gap for fund in found[:4]] == pytest.approx([0.001, 0, 0, -0.001], abs=2e-4)

    def test_a_fund_that_cancels_the_dollar_is_seen(self) -> None:
        rates = _dollar_rates()
        hedged, half = _path(dollar=-1), _path(dollar=-0.3)
        found = _compare([*map(_path, _USUAL), hedged, half], rates=rates)
        assert found[4].likeness is Likeness.HEDGED
        assert (found[4].gap, found[4].margin) == (None, None)
        # Un peu de lien avec le dollar ne suffit pas : bien des ETF ne sont cotés qu'à midi.
        assert found[5].likeness is not Likeness.HEDGED

    def test_a_fund_that_says_it_is_hedged_is_compared_with_its_kind(self) -> None:
        names = [_NAME] * 4 + ["Amundi S&P 500 EUR Hedged UCITS ETF"] * 4
        paths = [*map(_path, _USUAL), *(_path(gap, dollar=-1) for gap in _USUAL)]
        found = _compare(paths, [_listed(n, name) for n, name in enumerate(names)], _dollar_rates())
        assert [fund.hedge for fund in found] == [""] * 4 + ["EUR"] * 4
        assert {fund.likeness for fund in found} == {Likeness.ALIKE}

    def test_a_fund_that_pays_dividends_has_no_gap(self) -> None:
        kinds = [Income.KEPT] * 4 + [Income.PAID, Income.UNKNOWN]
        found = _compare(
            [*map(_path, _USUAL), _path(-0.015), _path()],
            [_listed(n, income=income) for n, income in enumerate(kinds)],
        )
        assert [(fund.likeness, fund.gap) for fund in found[4:]] == [(Likeness.UNKNOWN, None)] * 2

    def test_a_paying_fund_still_shows_its_hedge(self) -> None:
        kinds = [Income.KEPT] * 4 + [Income.PAID]
        found = _compare(
            [*map(_path, _USUAL), _path(-0.015, dollar=-1)],
            [_listed(n, income=income) for n, income in enumerate(kinds)],
            _dollar_rates(),
        )
        assert found[4].likeness is Likeness.HEDGED

    def test_three_funds_do_not_say_what_is_normal(self) -> None:
        found = _compare([_path(), _path(), _path(-0.02)])
        assert {fund.likeness for fund in found} == {Likeness.UNKNOWN}

    def test_a_missing_week_or_a_young_fund_measures_nothing(self) -> None:
        holed: list[float | None] = [*_path()]
        holed[-20] = None
        found = _compare([*map(_path, _USUAL), holed, _path()[-30:]])
        assert [fund.likeness for fund in found[4:]] == [Likeness.UNKNOWN] * 2

    def test_only_a_clear_index_that_still_trades_is_kept(self) -> None:
        listed = [
            _listed(1),
            _listed(2, "Amundi S&P 500 ESG UCITS ETF"),
            _listed(3),
            _listed(4),
            Security(code(5), "S&P 500 Inc.", SecurityKind.SHARE, None, 10),
        ]
        dead: list[float | None] = [*_path()]
        dead[-15:] = [None] * 15
        prices = price_book({code(1): _path(), code(2): _path(), code(3): dead, code(5): _path()})
        assert set(compare_funds(listed, prices, rate_book())) == {code(1)}


@pytest.mark.parametrize(
    ("name", "is_hedged"),
    [("X S&P 500 EUR HEDG UCITS ETF", True), ("X S&P 500 UCITS ETF", False)],
)
def test_a_shortened_word_still_says_hedged(name: str, is_hedged: bool) -> None:
    assert find_exposure(code(1), name, SecurityKind.FUND).is_hedged is is_hedged


class TestPeers:
    def test_the_most_traded_come_first(self) -> None:
        funds = [index_fund(n, places=places) for n, places in enumerate((5, 9, 1, 9))]
        peers = index_fund_book(*funds).peers_of(code(0))
        assert peers is not None
        assert peers.own.isin == code(0)
        assert [fund.isin for fund in peers.others] == [code(1), code(3), code(2)]

    def test_another_index_or_another_hedge_is_not_a_peer(self) -> None:
        book = index_fund_book(
            index_fund(1), index_fund(2, hedge="EUR"), index_fund(3, index="MSCI World")
        )
        peers = book.peers_of(code(1))
        assert peers is not None and peers.others == ()
        assert book.peers_of(code(9)) is None


class TestPriceIndex:
    def test_adds_up_what_each_euro_earns(self) -> None:
        # 60 % à 5 % et 40 % à 2,5 % : 4 % par an, soit 25 ans de bénéfices.
        known = index_contents(held("A", 0.6, "US", "A"), held("B", 0.4, "US", "B"))
        found = price_index(known, {"A": 0.05, "B": 0.025})
        assert found == IndexPrice(25.0, 1.0)

    def test_losses_count(self) -> None:
        known = index_contents(held("A", 0.5, "US", "A"), held("B", 0.5, "US", "B"))
        assert price_index(known, {"A": 0.10, "B": -0.02}) == IndexPrice(25.0, 1.0)
        assert price_index(known, {"A": 0.02, "B": -0.10}) is None

    @pytest.mark.parametrize(("weight", "is_known"), [(0.8, True), (0.79, False)])
    def test_too_many_unknown_companies_say_nothing(self, weight: float, is_known: bool) -> None:
        known = index_contents(held("A", weight, "US", "A"), held("B", 0.1, "US", "B"))
        found = price_index(known, {"A": 0.05})
        assert (found is not None) is is_known
        # Le prix est celui des sociétés connues, pas celui d'un fonds à moitié vide.
        assert found is None or found == IndexPrice(20.0, weight)

    def test_any_of_the_codes_of_a_company_is_enough(self) -> None:
        known = index_contents(held("A", 0.9, "US", "AA", "A"))
        assert price_index(known, {"A": 0.05}) == IndexPrice(20.0, 0.9)
        assert price_index(known, {}) is None


def _company(earned: float | None, **changes: Any) -> CompanyRecord:
    """Une société dont l'action vaut 20 dollars, et qui a gagné cela par action en 2025."""
    known = {"revenue": 1_000.0, "assets": 800.0, "equity": 300.0, "diluted_shares": 100.0}
    if earned is not None:
        known |= {"net_income_group": earned * 100, "eps_diluted": earned}
    history = prepare_history(filed_years(known), None, TODAY)
    return replace(CompanyRecord("1", "Une société", history, "", quoted("20")), **changes)


class TestEarningsYield:
    @pytest.mark.parametrize(("earned", "expected"), [(1.0, 0.05), (-0.5, -0.025)])
    def test_profit_of_a_year_for_one_euro_of_share(self, earned: float, expected: float) -> None:
        assert earnings_yield(_company(earned), TODAY) == pytest.approx(expected)

    def test_nothing_without_a_price_or_a_profit(self) -> None:
        assert earnings_yield(_company(None), TODAY) is None
        assert earnings_yield(_company(1.0, quote=None), TODAY) is None


def _written(**changes: Any) -> dict[str, Any]:
    content: dict[str, Any] = json.loads(json.dumps(write_index_funds(index_fund_book())))
    content["book"]["funds"][code(1)] |= changes
    return content


class TestPublishedFile:
    def test_what_is_written_is_read_back(self) -> None:
        unmeasured = {"gap": None, "margin": None}
        book = index_fund_book(
            index_fund(1),
            index_fund(2, likeness=Likeness.HEDGED, **unmeasured),
            index_fund(3, hedge="?", income=Income.PAID, likeness=Likeness.UNKNOWN, **unmeasured),
        )
        content = json.loads(json.dumps(write_index_funds(book)))
        assert read_index_funds(content, TODAY) == book
        assert book.hidden_hedges == {code(2)}

    @pytest.mark.parametrize(
        "changes",
        [
            {"isin": code(2)},
            {"name": " "},
            {"index": ""},
            {"hedge": "euro"},
            {"places": -1},
            {"gap": None},
            {"margin": None},
            {"margin": 0.0},
            {"gap": -1.0},
            {"gap": 20.0},
            {"likeness": "hedged"},
            {"income": "paid"},
        ],
        ids=str,
    )
    def test_one_impossible_fund_refuses_the_file(self, changes: dict[str, Any]) -> None:
        assert read_index_funds(_written(), TODAY)
        with pytest.raises(UnreadableIndexFunds):
            read_index_funds(_written(**changes), TODAY)

    def test_a_finding_of_a_newer_iris_hides_only_its_fund(self) -> None:
        assert set(read_index_funds(_written(likeness="twin"), TODAY).funds) == {code(2)}

    @pytest.mark.parametrize(
        "changes",
        [
            {"funds": {}},
            {"until": "2027-01-01"},
            {"prices": {"sp-500": {"earnings_multiple": -3.0, "covered": 0.9}}},
            {"prices": {"sp-500": {"earnings_multiple": 20.0, "covered": 1.2}}},
        ],
        ids=str,
    )
    def test_an_impossible_book_is_refused(self, changes: dict[str, Any]) -> None:
        content = _written()
        content["book"] |= changes
        with pytest.raises(UnreadableIndexFunds):
            read_index_funds(content, TODAY)


def test_a_hidden_hedge_counts_in_the_portfolio() -> None:
    prices = price_book({SP500: [110.0] * _WEEKS})
    currencies, shares = [], []
    for hidden in ((), {SP500}):
        found = review_holdings(
            [bought(SP500, SP500_NAME)],
            prices,
            rate_book(USD=lambda day: 1.0 if day < date(2026, 6, 1) else 1.25),
            Currency.EURO,
            0.02,
            contents_book(),
            hidden,
        ).valuation
        (place,), (line,) = found.places, found.lines
        assert place.code == Place.UNITED_STATES
        currencies.append({part.code: part.share for part in found.currencies})
        assert line.gain is not None
        shares.append(line.gain.from_exchange)
    # Iris sait que le dollar est annulé, pas vers quelle monnaie : elle ne le devine pas.
    assert currencies == [{"USD": 1.0}, {"": 1.0}]
    # Le dollar a perdu un cinquième, ce fonds n'en a rien senti : la ligne n'en dit donc rien.
    assert shares == [pytest.approx(-27.5), None]
