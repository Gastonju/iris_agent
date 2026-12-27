"""Tests des jeunes sociétés : signaux d'alerte, chiffres d'une entrée en bourse, fichier publié."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest

from modules.portfolio.adapters.published_young import (
    UnreadableYoungCompanies,
    read_young,
    write_young,
)
from modules.portfolio.entities.company_accounts import FiledAccounts
from modules.portfolio.entities.profile import CompanyRecord
from modules.portfolio.entities.quote import ExchangeRate
from modules.portfolio.entities.young_company import Field, RedFlag, YoungBook
from modules.portfolio.use_cases.measure_arrival import Debut, measure_arrival
from modules.portfolio.use_cases.prepare_statements import prepare_history
from tests._holdings import price_book
from tests._reference_reports import reference_record
from tests._statements import TODAY, filed_quarters, filed_years, quoted
from tests._young import DEBUT, aided, arrival, filing_page, raised, young_book

_ISIN = "US0378331005"


class TestRedFlags:
    """Ce qui doit faire hésiter se lit dans les chiffres, sans jugement."""

    def test_a_company_without_trouble_has_none(self) -> None:
        assert arrival().red_flags == ()

    def test_every_flag_comes_from_its_own_figure(self) -> None:
        troubled = arrival(growth=-0.2, profit=-30e6, cash_months=8.0, price_to_sales=62.0)
        assert troubled.red_flags == (
            RedFlag.FALLING_SALES,
            RedFlag.LOSES_MONEY,
            RedFlag.SHORT_CASH,
            RedFlag.VERY_EXPENSIVE,
        )

    def test_no_sales_is_not_also_said_as_falling_sales(self) -> None:
        assert arrival(sales=0.0, growth=-1.0).red_flags == (RedFlag.NO_SALES,)

    def test_an_unknown_figure_is_not_a_flag(self) -> None:
        unknown = arrival(
            sales=None, growth=None, profit=None, cash_months=None, price_to_sales=None
        )
        assert unknown.red_flags == ()

    def test_limits_are_not_flags_themselves(self) -> None:
        assert (
            arrival(growth=0.0, profit=0.0, cash_months=12.0, price_to_sales=40.0).red_flags == ()
        )

    def test_first_shareholders_can_usually_sell_after_180_days(self) -> None:
        assert arrival(day=date(2026, 7, 31)).usual_unlock == date(2027, 1, 27)


def _record(
    quarters: Sequence[Mapping[str, float]] = (),
    years: FiledAccounts | None = None,
    price: str | None = "20",
) -> CompanyRecord:
    history = prepare_history(years, filed_quarters(*quarters) if quarters else None, TODAY)
    # Prix en euros, comptes en dollars, comme pour toutes les sociétés de cette liste.
    quote = quoted(price, currency="EUR") if price else None
    rate = ExchangeRate("EUR", "USD", Decimal("1.2"), date(2026, 12, 24), "bce") if price else None
    return CompanyRecord("1", "Alpha Robotics Inc.", history, "7372", quote, rate)


_QUARTER = {"revenue": 100e6, "net_income_group": -30e6}
# Neuf mois après l'autre : la même période, un an plus tôt.
_FIVE_QUARTERS = (
    _QUARTER,
    {"revenue": 90e6, "net_income_group": -20e6},
    {"revenue": 80e6, "net_income_group": -20e6},
    {"revenue": 70e6, "net_income_group": -20e6},
    {"revenue": 50e6, "net_income_group": -10e6},
)


class TestMeasure:
    """Le plus récent d'abord, comparé au même un an plus tôt. Rien n'est deviné."""

    def test_the_last_quarter_against_the_same_one_a_year_before(self) -> None:
        found = measure_arrival(DEBUT, _record(_FIVE_QUARTERS), _ISIN, None, TODAY)
        assert found is not None
        assert (found.sales, found.growth, found.profit) == (100e6, 1.0, -30e6)
        assert (found.months, found.accounts_end) == (3, date(2026, 9, 30))
        assert (found.currency, found.field) == ("USD", Field.TECHNOLOGY)
        assert (found.price, found.price_day) == (20.0, date(2026, 12, 24))
        assert (found.change, found.change_since) == (None, None)
        assert (found.day, found.page) == (DEBUT.day, DEBUT.page)

    def test_a_first_quarter_alone_has_neither_growth_nor_sheet(self) -> None:
        found = measure_arrival(DEBUT, _record([_QUARTER]), _ISIN, None, TODAY)
        assert found is not None
        assert (found.sales, found.growth, found.price_to_sales) == (100e6, None, None)
        assert not found.has_sheet

    def test_missing_sales_stay_missing(self) -> None:
        """Des ventes introuvables ne sont pas des ventes nulles."""
        found = measure_arrival(DEBUT, _record([{"net_income_group": -30e6}]), _ISIN, None, TODAY)
        assert found is not None
        assert (found.sales, found.profit) == (None, -30e6)
        assert RedFlag.NO_SALES not in found.red_flags

    def test_real_accounts_give_the_figures_of_the_printed_report(self) -> None:
        """Figma, exercice 2025 : ventes de 1 055,788 M contre 749,011 M, perte de 1 250,463 M."""
        day = date(2026, 11, 28)
        record = reference_record("1579878", day)
        debut = Debut("1579878", date(2025, 7, 31), filing_page("1579878"))
        found = measure_arrival(debut, record, "US3168411052", None, day)
        assert found is not None
        assert found.sales == 1_055_788_000
        assert found.growth == pytest.approx(1_055.788 / 749.011 - 1)
        assert found.profit == -1_250_463_000
        assert found.months == 12 and found.has_sheet
        # Le nombre d'actions a bondi avec l'entrée en bourse : aucun ratio plutôt qu'un faux.
        assert found.price_to_sales is None
        # Son activité a rapporté de l'argent cette année-là.
        assert found.cash_months is None

    def test_price_against_a_year_of_sales_in_the_currency_of_the_accounts(self) -> None:
        quarters = [{**quarter, "diluted_shares": 200e6} for quarter in _FIVE_QUARTERS]
        found = measure_arrival(DEBUT, _record(quarters), _ISIN, None, TODAY)
        assert found is not None and found.has_sheet
        # 200 millions d'actions à 20 €, un euro à 1,20 $, et 340 millions de ventes en un an.
        assert found.price_to_sales == pytest.approx(200 * 20 * 1.2 / (100 + 90 + 80 + 70))

    def test_cash_lasts_at_the_pace_of_the_last_accounts(self) -> None:
        spending = {**_QUARTER, "operating_cash_flow": -30e6, "cash": 90e6}
        found = measure_arrival(DEBUT, _record([spending]), _ISIN, None, TODAY)
        assert found is not None and found.cash_months is not None
        # 90 millions, à 30 millions par trimestre : trois trimestres.
        assert found.cash_months == pytest.approx(9, abs=0.05)
        assert RedFlag.SHORT_CASH in found.red_flags

    def test_price_moves_since_the_first_known_week(self) -> None:
        histories = price_book({_ISIN: [None, 25.0, 22.0, 20.0]}, date(2026, 12, 24))
        debut = replace(DEBUT, day=date(2026, 12, 10))
        found = measure_arrival(debut, _record([_QUARTER]), _ISIN, histories, TODAY)
        assert found is not None and found.change == pytest.approx(-0.2)
        assert found.change_since == date(2026, 12, 11)

    def test_a_title_already_traded_long_before_is_not_new(self) -> None:
        """Une société suédoise qui vient aussi à New York n'entre pas en bourse."""
        histories = price_book({_ISIN: [30.0] * 8}, date(2026, 12, 24))
        debut = replace(DEBUT, day=date(2026, 12, 10))
        assert measure_arrival(debut, _record([_QUARTER]), _ISIN, histories, TODAY) is None

    @pytest.mark.parametrize(
        "record",
        [
            pytest.param(lambda: _record([_QUARTER], price=None), id="sans cours"),
            pytest.param(lambda: _record(), id="sans comptes"),
        ],
    )
    def test_nothing_is_shown_without_a_price_or_accounts(
        self, record: Callable[[], CompanyRecord]
    ) -> None:
        assert measure_arrival(DEBUT, record(), _ISIN, None, TODAY) is None

    def test_accounts_older_than_sixteen_months_are_not_shown(self) -> None:
        years = filed_years({"revenue": 100e6, "net_income_group": 1e6})
        record = _record(years=years)
        assert measure_arrival(DEBUT, record, _ISIN, None, date(2027, 5, 5)) is not None
        assert measure_arrival(DEBUT, record, _ISIN, None, date(2027, 5, 6)) is None


def _json(book: YoungBook) -> Any:
    return json.loads(json.dumps(write_young(book)))


class TestFile:
    """Tout ce que la page montre est vérifié : une valeur impossible refuse le fichier."""

    def test_what_is_written_is_read_back(self) -> None:
        book = young_book()
        assert read_young(_json(book), TODAY) == book

    @pytest.mark.parametrize(
        "book",
        [
            pytest.param(YoungBook(), id="vide"),
            pytest.param(young_book(raised_until=None), id="levées sans date"),
            pytest.param(young_book(aided=()), id="date sans aides"),
            pytest.param(young_book(aided_read_on=TODAY + timedelta(1)), id="lue demain"),
            pytest.param(young_book(arrivals=(arrival(), arrival())), id="société en double"),
            pytest.param(young_book(raised=(raised(), raised())), id="document en double"),
            pytest.param(young_book(arrivals=(arrival(isin="US0378331006"),)), id="ISIN faux"),
            pytest.param(young_book(arrivals=(arrival(price=0.0),)), id="cours nul"),
            pytest.param(young_book(arrivals=(arrival(sales=-1.0),)), id="ventes négatives"),
            pytest.param(young_book(arrivals=(arrival(change=-1.0),)), id="tout perdu"),
            pytest.param(young_book(arrivals=(arrival(change_since=None),)), id="sans date"),
            pytest.param(young_book(arrivals=(arrival(months=0),)), id="durée nulle"),
            pytest.param(young_book(arrivals=(arrival(name=" "),)), id="sans nom"),
            pytest.param(young_book(raised=(raised(amount=0.0),)), id="rien reçu"),
            pytest.param(young_book(raised=(raised(amount=2e12),)), id="virgule sautée"),
            pytest.param(young_book(raised=(raised(founded=2031),)), id="créée demain"),
            pytest.param(young_book(raised=(raised(currency="dollars"),)), id="devise"),
        ],
    )
    def test_an_impossible_value_refuses_everything(self, book: YoungBook) -> None:
        with pytest.raises(UnreadableYoungCompanies):
            read_young(_json(book), TODAY)

    @pytest.mark.parametrize(
        "page",
        [
            "https://example.com/Archives/edgar/data/1/000000000126000001/0000000001-26-000001-index.htm",
            "http://www.sec.gov/Archives/edgar/data/1/000000000126000001/0000000001-26-000001-index.htm",
            "https://www.sec.gov/Archives/edgar/data/1/000000000126000001/0000000001-26-000001.htm",
            "javascript:alert(1)",
        ],
    )
    def test_the_page_only_leads_to_the_official_document(self, page: str) -> None:
        for book in (
            young_book(arrivals=(arrival(page=page),)),
            young_book(raised=(raised(page=page),)),
            young_book(aided=(aided(page=page),)),
        ):
            with pytest.raises(UnreadableYoungCompanies, match="adresse"):
                read_young(_json(book), TODAY)

    @pytest.mark.parametrize(
        "content",
        [None, [], {}, {"version": 1, "book": {}}, {"version": 1, "book": {"arrivals": 3}}],
    )
    def test_another_shape_is_refused(self, content: Any) -> None:
        with pytest.raises(UnreadableYoungCompanies):
            read_young(content, TODAY)
