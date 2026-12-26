"""Tests de la valorisation : cours, nombre d'actions, divisions, devises et refus."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from modules.portfolio.adapters.published_prices import (
    UnreadablePrices,
    latest_quotes,
    read_jumps,
)
from modules.portfolio.entities.accounting_standard import IFRS
from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.daily_price import PriceKind
from modules.portfolio.entities.metric import Category, Metric, Status
from modules.portfolio.entities.quote import ExchangeRate, Quote
from modules.portfolio.entities.statement import (
    Amount,
    Caveat,
    Gap,
    Measure,
    Reason,
    Statement,
    StatementKind,
)
from modules.portfolio.use_cases.metric_catalog import CATALOG
from modules.portfolio.use_cases.prepare_statements import prepare_history
from modules.portfolio.use_cases.value_statement import choose_statement, value_statement
from tests._statements import (
    TODAY,
    filed_quarters,
    filed_years,
    measure_on,
    quoted,
    valued,
)

# Cent actions à 20 : la société vaut 2 000 en bourse.
_YEAR = {
    "revenue": 1_000.0,
    "operating_profit": 200.0,
    "depreciation_amortization": 50.0,
    "net_income_group": 100.0,
    "eps_diluted": 1.0,
    "operating_cash_flow": 150.0,
    "capex": 50.0,
    "assets": 2_000.0,
    "liabilities": 1_100.0,
    "equity": 900.0,
    "equity_group": 800.0,
    "cash": 90.0,
    "short_term_investments": 10.0,
    "debt": 600.0,
    "shares_outstanding": 100.0,
    "diluted_shares": 100.0,
    "dividend_per_share": 0.5,
    "dividends_paid": 50.0,
}
_VALUATION = [definition for definition in CATALOG if definition.category is Category.VALUATION]
_PUBLISHED = date(2026, 2, 20)


def _statement(quote: Quote | None = None, **changes: float | None) -> Statement:
    figures = {k: v for k, v in {**_YEAR, **changes}.items() if v is not None}
    return valued(quote or quoted(), filed_years(figures))


def _measured(metric: str, quote: Quote | None = None, **changes: float | None) -> Metric:
    return measure_on(_statement(quote, **changes), metric)


def _shares(statement: Statement) -> tuple[Decimal, frozenset[Caveat]]:
    found = statement.market[Measure.SHARE_COUNT]
    assert isinstance(found, Amount), found
    return found.value, found.caveats


def _refusal(statement: Statement, measure: Measure = Measure.SHARE_COUNT) -> Reason:
    found = statement.market[measure]
    assert isinstance(found, Gap), found
    return found.reason


class TestFormulas:
    """Une formule, un résultat qui se vérifie de tête."""

    @pytest.mark.parametrize(
        ("metric", "expected"),
        [
            ("market_cap", "2000"),
            # 2 000 + 600 de dette − 100 de trésorerie + 100 de minoritaires.
            ("enterprise_value", "2600"),
            ("price_to_earnings", "20"),
            ("price_to_book", "2.5"),
            ("price_to_sales", "2"),
            ("ev_to_ebitda", "10.4"),
            ("ev_to_sales", "2.6"),
            ("free_cash_flow_yield", "0.05"),
            ("dividend_yield", "0.025"),
        ],
    )
    def test_value(self, metric: str, expected: str) -> None:
        result = _measured(metric)
        assert result.value == Decimal(expected)
        assert result.status is Status.CALCULATED

    def test_every_valuation_metric_is_checked_here(self) -> None:
        marks = TestFormulas.test_value.pytestmark  # type: ignore[attr-defined]
        assert {name for name, _ in marks[0].args[1]} == {d.id for d in _VALUATION}

    def test_preferred_shares_belong_to_others(self) -> None:
        # Les fonds propres du groupe les comprennent : elles s'ajoutent à la valeur
        # d'entreprise, et sortent des capitaux propres ordinaires.
        assert _measured("enterprise_value", preferred_equity=50.0).value == 2650
        assert _measured("price_to_book", preferred_equity=50.0).value == Decimal(2000) / 750

    def test_a_loss_has_no_price_to_earnings(self) -> None:
        result = _measured("price_to_earnings", net_income_group=-100.0, eps_diluted=-1.0)
        assert (result.status, result.reason) == (Status.INVALID, Reason.NEGATIVE_DENOMINATOR)

    def test_negative_equity_has_no_price_to_book(self) -> None:
        result = _measured("price_to_book", equity=-100.0, equity_group=-200.0, liabilities=2_100.0)
        assert result.status is Status.INVALID

    def test_more_cash_than_the_company_is_worth(self) -> None:
        # La valeur d'entreprise se lit encore, un multiple non.
        rich = {"cash": 3_000.0, "assets": 5_000.0, "liabilities": 4_100.0}
        assert _measured("enterprise_value", **rich).value == -310
        assert _measured("ev_to_ebitda", **rich).reason is Reason.NEGATIVE_NUMERATOR
        assert _measured("ev_to_sales", **rich).status is Status.INVALID

    def test_a_free_cash_flow_yield_can_be_negative(self) -> None:
        assert _measured("free_cash_flow_yield", capex=250.0).value == Decimal("-0.05")

    def test_a_missing_figure_is_never_zero(self) -> None:
        assert _measured("enterprise_value", debt=None).reason is Reason.MISSING_FIGURE
        assert _measured("price_to_sales", revenue=None).reason is Reason.MISSING_FIGURE

    def test_a_missing_dividend_is_not_a_zero_dividend(self) -> None:
        assert (
            _measured("dividend_yield", dividend_per_share=None, dividends_paid=None).value is None
        )
        assert _measured("dividend_yield", dividend_per_share=0.0).value == 0

    def test_no_dividend_announced_and_none_paid_confirm_each_other(self) -> None:
        result = _measured("dividend_yield", dividend_per_share=0.0, dividends_paid=0.0)
        assert (result.value, result.caveats) == (0, frozenset())

    def test_a_dividend_deduced_from_the_cash_paid_is_an_estimate(self) -> None:
        result = _measured("dividend_yield", dividend_per_share=None)
        assert result.value == Decimal("0.025")
        assert result.status is Status.ESTIMATED
        assert Caveat.DIVIDENDS_FROM_CASH in result.caveats


class TestShareCount:
    """Un nombre d'actions ne sert que si un autre chiffre le confirme."""

    def test_closing_count_confirmed_by_the_average(self) -> None:
        assert _shares(_statement(eps_diluted=None, diluted_shares=110.0)) == (100, frozenset())

    def test_average_when_the_closing_count_is_missing(self) -> None:
        count, caveats = _shares(_statement(shares_outstanding=None))
        assert count == 100
        assert caveats == {Caveat.AVERAGE_SHARES}

    def test_one_class_of_shares_only(self) -> None:
        # La société ne compte que ses actions B dans le bilan.
        count, caveats = _shares(_statement(shares_outstanding=30.0))
        assert count == 100
        assert Caveat.AVERAGE_SHARES in caveats

    def test_alone_it_is_refused(self) -> None:
        alone = _statement(diluted_shares=None, eps_diluted=None)
        assert _refusal(alone) is Reason.UNCONFIRMED_SHARE_COUNT
        assert measure_on(alone, "market_cap").status is Status.UNAVAILABLE

    def test_two_zeros_do_not_confirm_each_other(self) -> None:
        empty = _statement(shares_outstanding=0.0, diluted_shares=0.0, eps_diluted=None)
        assert _refusal(empty) is Reason.UNCONFIRMED_SHARE_COUNT
        assert measure_on(empty, "price_to_earnings").value is None

    def test_deduced_from_earnings_per_share(self) -> None:
        count, caveats = _shares(_statement(shares_outstanding=None, diluted_shares=None))
        assert count == 100
        assert Caveat.SHARES_FROM_EPS in caveats

    def test_not_deduced_from_a_rounded_amount(self) -> None:
        # 0,04 peut vouloir dire 0,035 comme 0,045.
        tiny = _statement(
            shares_outstanding=None, diluted_shares=None, eps_diluted=0.04, net_income_group=4.0
        )
        assert _refusal(tiny) is Reason.MISSING_FIGURE

    @pytest.mark.parametrize("size", [1_000, 1_000_000])
    def test_a_unit_error_is_corrected_when_proven(self, size: int) -> None:
        # Cas de McDonald's : tous les nombres d'actions sont écrits en millions.
        real = {"net_income_group": 1e8, "assets": 2e9, "equity_group": 8e8}
        written = {"shares_outstanding": 1e8 / size, "diluted_shares": 1e8 / size}
        count, caveats = _shares(_statement(**{**real, **written}))
        assert count == 10**8
        assert caveats == {Caveat.SHARES_IN_THOUSANDS}

    def test_a_unit_error_in_the_earnings_does_not_multiply_the_shares(self) -> None:
        # Cas de Kentucky First : le bénéfice est écrit mille fois trop grand, pas les actions.
        assert _refusal(_statement(net_income_group=1e5)) is Reason.UNCONFIRMED_SHARE_COUNT

    def test_no_correction_when_another_year_agrees(self) -> None:
        # Un seul bénéfice par action faux ne suffit pas à multiplier les actions par mille.
        wrong = {**_YEAR, "eps_diluted": 0.03, "net_income_group": 3_000.0}
        found = valued(quoted(), filed_years(wrong, _YEAR))
        assert _shares(found)[0] == 100

    def test_a_unit_error_without_proof_is_refused(self) -> None:
        small = _statement(quoted("0.02"), eps_diluted=None)
        assert _refusal(small) is Reason.UNCONFIRMED_SHARE_COUNT
        assert _refusal(small, Measure.MARKET_CAP) is Reason.UNCONFIRMED_SHARE_COUNT
        huge = _statement(quoted("30000"), eps_diluted=None)
        assert _refusal(huge) is Reason.UNCONFIRMED_SHARE_COUNT

    @pytest.mark.parametrize(
        ("before", "closing", "count"),
        [
            # Une entrée en bourse : la moyenne de l'année est loin du nombre du dernier jour.
            (60.0, None, None),
            (60.0, 95.0, 95),
            # Des actions rachetées en masse.
            (130.0, None, None),
            (85.0, None, 100),
        ],
    )
    def test_the_average_of_a_year_of_change_is_refused(
        self, before: float, closing: float | None, count: int | None
    ) -> None:
        latest = {k: v for k, v in _YEAR.items() if k != "shares_outstanding"}
        if closing is not None:
            latest["shares_outstanding"] = closing
        earlier = _YEAR | {"diluted_shares": before, "eps_diluted": 100.0 / before}
        statement = valued(quoted(), filed_years(latest, earlier))
        if count is None:
            assert _refusal(statement) is Reason.UNCONFIRMED_SHARE_COUNT
        else:
            assert _shares(statement)[0] == count

    def test_an_earlier_year_confirms_the_latest_months(self) -> None:
        quarter = {"net_income_group": 30.0, "diluted_shares": 104.0}
        statement = valued(quoted(), filed_years(_YEAR), filed_quarters(*[quarter] * 4))
        assert statement.kind is StatementKind.TRAILING_YEAR
        assert _shares(statement) == (104, {Caveat.AVERAGE_SHARES})
        assert measure_on(statement, "price_to_earnings").value == Decimal(20) / (
            Decimal(120) / 104
        )
        assert _refusal(valued(quoted(), None, filed_quarters(*[quarter] * 4))) is (
            Reason.UNCONFIRMED_SHARE_COUNT
        )

    def test_the_latest_months_are_not_held_to_an_older_year(self) -> None:
        # La moyenne du dernier trimestre est récente, même si l'exercice d'avant était loin.
        year = {k: v for k, v in _YEAR.items() if k != "shares_outstanding"}
        year |= {"diluted_shares": 70.0, "eps_diluted": 100.0 / 70}
        quarter = {"net_income_group": 30.0, "diluted_shares": 104.0}
        statement = valued(quoted(), filed_years(year), filed_quarters(*[quarter] * 5))
        assert statement.kind is StatementKind.TRAILING_YEAR
        assert _shares(statement) == (104, {Caveat.AVERAGE_SHARES})


class TestPerShareAmounts:
    """Un bénéfice ou un dividende par action publié peut lui aussi être faux."""

    def test_a_thousand_times_too_large(self) -> None:
        # Cas de NRJ Group : 1 080 euros de bénéfice pour une action à 6 euros.
        result = _measured("price_to_earnings", eps_diluted=1_000.0)
        assert (result.status, result.reason) == (
            Status.UNAVAILABLE,
            Reason.UNCONFIRMED_PER_SHARE,
        )
        assert _measured("dividend_yield", dividend_per_share=500.0).value is None

    def test_larger_than_the_price_but_confirmed(self) -> None:
        # Une vente exceptionnelle peut rapporter plus que la valeur en bourse.
        result = _measured("price_to_earnings", net_income_group=4_000.0, eps_diluted=40.0)
        assert result.value == Decimal("0.5")

    def test_without_confirmation_it_is_an_estimate(self) -> None:
        result = _measured("price_to_earnings", net_income_group=None)
        assert result.value == 20
        assert result.status is Status.ESTIMATED
        assert Caveat.PER_SHARE_NOT_CONFIRMED in result.caveats


class TestPrice:
    """Un cours n'est rapproché que de comptes qu'il pouvait connaître."""

    def test_the_price_day_is_the_day_of_the_result(self) -> None:
        price = _statement().market[Measure.PRICE]
        assert isinstance(price, Amount)
        assert price.end == date(2026, 12, 24)
        assert price.filing is not None and price.filing.source == "bourse"

    def test_accounts_published_later_are_not_used(self) -> None:
        history = prepare_history(filed_years(_YEAR, _YEAR), None, TODAY)
        assert choose_statement(history, date(2026, 2, 19)) is None
        chosen = choose_statement(history, _PUBLISHED)
        assert chosen is not None and chosen.end == date(2025, 12, 31)

    def test_valuing_with_an_earlier_price_is_refused(self) -> None:
        statement = prepare_history(filed_years(_YEAR), None, TODAY).years[0]
        early = value_statement(statement, quoted(day=date(2026, 2, 19)), TODAY)
        for definition in _VALUATION:
            result = measure_on(early, definition.id)
            assert result.reason is Reason.PRICE_BEFORE_ACCOUNTS

    def test_the_latest_months_are_preferred(self) -> None:
        quarter = {"net_income_group": 30.0}
        history = prepare_history(filed_years(_YEAR), filed_quarters(*[quarter] * 4), TODAY)
        chosen = choose_statement(history, quoted().day)
        assert chosen is not None and chosen.end == date(2026, 9, 30)
        before = choose_statement(history, date(2026, 11, 4))
        assert before is not None and before.kind is StatementKind.YEAR

    def test_an_old_price_says_so(self) -> None:
        week = _measured("market_cap", quoted(day=date(2026, 12, 19)))
        older = _measured("market_cap", quoted(day=date(2026, 12, 18)))
        assert Caveat.OLD_PRICE not in week.caveats
        assert Caveat.OLD_PRICE in older.caveats
        assert older.status is Status.CALCULATED

    def test_old_accounts_say_so(self) -> None:
        statement = prepare_history(filed_years(_YEAR), None, TODAY).years[0]
        late = quoted(day=date(2027, 5, 1))
        result = measure_on(value_statement(statement, late, date(2027, 5, 1)), "market_cap")
        assert Caveat.OLD_ACCOUNTS in result.caveats

    def test_a_reference_price_gives_an_estimate(self) -> None:
        result = _measured("market_cap", quoted(kind=PriceKind.SEC_REFERENCE))
        assert result.status is Status.ESTIMATED
        assert Caveat.REFERENCE_PRICE in result.caveats

    def test_a_foreign_certificate_has_no_market_value(self) -> None:
        for definition in _VALUATION:
            result = _measured(definition.id, quoted(one_share=False))
            assert result.reason is Reason.UNKNOWN_SHARE_RATIO

    def test_without_any_price_nothing_is_calculated(self) -> None:
        statement = prepare_history(filed_years(_YEAR), None, TODAY).years[0]
        for definition in _VALUATION:
            result = measure_on(statement, definition.id)
            assert (result.value, result.reason) == (None, Reason.NO_PRICE)


class TestSplits:
    """Après une division, le cours et les comptes ne comptent plus les mêmes actions."""

    @staticmethod
    def _jump(before: date, after: date, verdict: Verdict, ratio: float = 1.0) -> PriceJump:
        return PriceJump(before, after, verdict, ratio, "declared_ratio")

    def test_a_proven_split_since_the_accounts(self) -> None:
        split = self._jump(date(2026, 6, 1), date(2026, 6, 2), Verdict.SPLIT, 10.0)
        statement = _statement(quoted("2", jumps=(split,)))
        assert _shares(statement)[0] == 1_000
        assert measure_on(statement, "market_cap").value == 2_000
        assert measure_on(statement, "price_to_earnings").value == 20
        assert measure_on(statement, "dividend_yield").value == Decimal("0.025")

    def test_a_reverse_split(self) -> None:
        split = self._jump(date(2026, 6, 1), date(2026, 6, 2), Verdict.SPLIT, 0.1)
        assert _measured("market_cap", quoted("200", jumps=(split,))).value == 2_000

    def test_a_split_before_the_accounts_is_already_counted(self) -> None:
        split = self._jump(date(2025, 6, 1), date(2025, 6, 2), Verdict.SPLIT, 10.0)
        assert _measured("market_cap", quoted(jumps=(split,))).value == 2_000

    def test_a_market_move_changes_nothing(self) -> None:
        move = self._jump(date(2026, 6, 1), date(2026, 6, 2), Verdict.MARKET_MOVE)
        assert _measured("market_cap", quoted(jumps=(move,))).status is Status.CALCULATED

    @pytest.mark.parametrize(
        ("before", "after", "verdict"),
        [
            (date(2026, 6, 1), date(2026, 6, 2), Verdict.UNKNOWN),
            # À cheval sur la publication : impossible de savoir si les comptes en tiennent compte.
            (date(2026, 2, 18), date(2026, 2, 24), Verdict.SPLIT),
            # À cheval sur le cours : impossible de savoir de quel côté il se trouve.
            (date(2026, 12, 23), date(2026, 12, 26), Verdict.SPLIT),
        ],
    )
    def test_a_doubt_stops_everything(self, before: date, after: date, verdict: Verdict) -> None:
        doubt = quoted(jumps=(self._jump(before, after, verdict, 2.0),))
        for definition in _VALUATION:
            assert _measured(definition.id, doubt).reason is Reason.UNEXPLAINED_PRICE_JUMP

    def test_a_source_that_ignores_splits_says_so(self) -> None:
        result = _measured("market_cap", quoted(jumps=None))
        assert Caveat.SPLITS_NOT_CHECKED in result.caveats


class TestCurrencies:
    """Un cours en euros ne se multiplie jamais par des comptes en dollars."""

    @staticmethod
    def _in_euros(rate: ExchangeRate | None) -> Metric:
        statement = valued(
            quoted(currency="EUR"),
            filed_years(_YEAR, standard=IFRS.name, currency="USD"),
            rate=rate,
        )
        return measure_on(statement, "market_cap")

    @staticmethod
    def _rate(**changes: object) -> ExchangeRate:
        fields = {
            "base": "EUR",
            "target": "USD",
            "rate": Decimal("1.1"),
            "day": date(2026, 12, 23),
            "source": "bce",
        }
        return ExchangeRate(**{**fields, **changes})  # type: ignore[arg-type]

    def test_with_a_rate(self) -> None:
        result = self._in_euros(self._rate())
        assert result.value == 2_200
        sources = [source.quantity for amount in result.inputs for source in amount.sources()]
        assert Measure.EXCHANGE_RATE in sources

    @pytest.mark.parametrize(
        "changes",
        [
            None,
            {"base": "USD", "target": "EUR"},
            {"target": "GBP"},
            {"day": date(2026, 12, 1)},
            # Le lendemain du cours : ce taux n'existait pas encore.
            {"day": date(2026, 12, 25)},
        ],
    )
    def test_without_the_right_rate(self, changes: dict[str, object] | None) -> None:
        result = self._in_euros(None if changes is None else self._rate(**changes))
        assert (result.value, result.reason) == (None, Reason.NO_EXCHANGE_RATE)


class TestPublishedPrices:
    """Les fichiers communs deviennent des cours."""

    _ROW = {
        "isin": "FR0000000001",
        "day": "2026-12-22",
        "close": "10.5",
        "currency": "EUR",
        "source": "euronext",
        "kind": "last_trade",
    }

    def test_the_latest_price_in_the_wanted_currency(self) -> None:
        rows = [
            self._ROW,
            {**self._ROW, "day": "2026-12-23", "close": "11"},
            {**self._ROW, "day": "2026-12-24", "close": "9", "currency": "GBP"},
        ]
        quote = latest_quotes(rows, "EUR")["FR0000000001"]
        assert (quote.price, quote.day) == (Decimal("11"), date(2026, 12, 23))
        assert quote.kind is PriceKind.LAST_TRADE
        assert quote.jumps is None

    def test_reference_prices_are_in_dollars(self) -> None:
        row = {
            "ticker": "ABC",
            "day": "2026-11-13",
            "price": "4.20",
            "source": "sec",
            "kind": PriceKind.SEC_REFERENCE.value,
        }
        jumps = read_jumps(
            [
                {
                    "ticker": "ABC",
                    "last_old_day": "2026-06-01",
                    "first_new_day": "2026-06-02",
                    "verdict": "split",
                    "ratio": "10",
                    "evidence": "declared_ratio",
                }
            ]
        )
        quote = latest_quotes([row], "USD", jumps)["ABC"]
        assert (quote.currency, quote.price) == ("USD", Decimal("4.20"))
        assert [jump.ratio for jump in quote.jumps or ()] == [10.0]
        assert latest_quotes([row], "EUR") == {}
        assert latest_quotes([{**row, "ticker": "XYZ"}], "USD", jumps)["XYZ"].jumps == ()

    @pytest.mark.parametrize(
        "damage",
        [{"close": "0"}, {"close": "NaN"}, {"close": "x"}, {"day": "hier"}, {"kind": "deviné"}],
    )
    def test_a_damaged_row_is_refused(self, damage: dict[str, str]) -> None:
        with pytest.raises(UnreadablePrices):
            latest_quotes([{**self._ROW, **damage}], "EUR")

    def test_a_damaged_jump_is_refused(self) -> None:
        with pytest.raises(UnreadablePrices):
            read_jumps([{"ticker": "ABC", "verdict": "peut-être"}])


def test_the_share_count_never_comes_from_a_later_report() -> None:
    quarter = {"net_income_group": 30.0, "diluted_shares": 1_000.0}
    history = prepare_history(
        filed_years({**_YEAR, "diluted_shares": 0.1, "eps_diluted": 0.01}),
        filed_quarters(*[quarter] * 4),
        TODAY,
    )
    statement = choose_statement(history, date(2026, 10, 1))
    assert statement is not None
    assert Figure.SHARES_OUTSTANDING in statement.amounts
    assert statement.kind is StatementKind.YEAR
