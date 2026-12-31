"""Tests des ventes prévues pour le prochain trimestre : un chiffre lu juste, ou rien.

Les sociétés nommées et leurs extraits viennent de leurs annonces publiques, et leurs ventes de
leurs rapports à la SEC. Tout le reste est inventé.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta

import pytest

from modules.portfolio.entities.accounting_standard import US_GAAP
from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    FiledAccounts,
    Filing,
    FiscalPeriod,
    Origin,
    Rejection,
)
from modules.portfolio.entities.idea import Announcement, SalesForecast
from modules.portfolio.entities.statement import StatementHistory
from modules.portfolio.use_cases.prepare_statements import prepare_history
from modules.portfolio.use_cases.read_sales_forecast import read_sales_forecast
from tests._ideas import FILING, half_years
from tests._statements import TODAY

_M = 1e6
_SEPTEMBER = date(2026, 9, 30)
_NOVEMBER = date(2026, 11, 4)
# Trois trimestres de 2026, puis 2025 : le prochain se compare à 90.
_SALES = (100, 95, 92, 90, 80, 78, 75)
_TAG = "Revenues"


def _period(start: date, end: date, sales: float | None, tag: str) -> FiscalPeriod:
    figures = {} if sales is None else {Figure.REVENUE: sales * _M}
    return FiscalPeriod(start, end, figures, {figure: Origin(tag) for figure in figures})


def _filed(periods: Sequence[FiscalPeriod], currency: str) -> FiledAccounts:
    accounts = CompanyAccounts(currency, tuple(periods), US_GAAP.name)
    return FiledAccounts(accounts, Filing(_NOVEMBER, FILING))


def _accounts(
    sales: Sequence[float | None] = _SALES,
    end: date = _SEPTEMBER,
    rank: int = 3,
    year: float | None = 323,
    currency: str = "USD",
    tags: Sequence[str] = (_TAG,) * 7,
) -> StatementHistory:
    """Ventes par trimestre de 91 jours, en millions, de la plus récente à la plus ancienne.

    `rank` est la place du dernier trimestre dans son exercice, et `year` les ventes du dernier
    exercice fini. `None` si la société n'en a publié aucun.
    """
    quarters = []
    for index, (amount, tag) in enumerate(zip(sales, tags, strict=False)):
        last = end - timedelta(91 * index)
        quarters.append(_period(last - timedelta(90), last, amount, tag))
    closed = end - timedelta(91 * (rank % 4))
    years = [] if year is None else [_period(closed - timedelta(363), closed, year, _TAG)]
    full = _filed(years, currency) if years else None
    return prepare_history(full, _filed(quarters, currency), TODAY)


def _read(
    text: str, history: StatementHistory | None = None, day: date = _NOVEMBER
) -> SalesForecast | None:
    return read_sales_forecast([Announcement(day, text, FILING)], history or _accounts())


def _bounds(forecast: SalesForecast | None) -> tuple[float, float] | None:
    return None if forecast is None else (forecast.low / _M, forecast.high / _M)


@pytest.mark.parametrize(
    ("text", "history", "day", "bounds", "growth"),
    [
        pytest.param(
            "Aries 7 products are expected to begin sampling in Q4 2026 to select hyperscale, OEM, "
            "and NPO customers.\nAstera Labs estimates the following:\n"
            "GAAP Financial Outlook:\nRevenue within a range of $730 million to $750 million\n"
            "GAAP gross margin of approximately 72%",
            _accounts((584.899, 392.4, 308.361, 270.583, 230.575), year=852.525),
            date(2026, 11, 3),
            (730, 750),
            (170, 177),
            id="ALAB",
        ),
        pytest.param(
            "For the third quarter of fiscal year 2027 ending December 25, 2026, the Company "
            "expects total net sales to be in the range of\n$278 million to $288 million. At the "
            "midpoint of this range, it implies growth in net sales of 23% year-over-year.",
            _accounts((276.9, 259.2, 243.2, 229.2, 214.3), date(2026, 9, 25), 2, 890.1),
            date(2026, 10, 29),
            (278, 288),
            (21, 26),
            id="ALGM",
        ),
        pytest.param(
            "Applied’s total revenue and non-GAAP diluted EPS for the first quarter of fiscal "
            "2027 are expected to be as follows:\nQ1 FY2027\n"
            "(In millions, except per share amounts)\nTotal revenue $ 11,100 +/- $ 500\n"
            "Non-GAAP diluted EPS $ 4.35 +/- $ 0.20",
            _accounts((10_409, 9_115, 7_910, 7_012, 6_800), date(2026, 10, 25), 4, 34_446),
            date(2026, 11, 12),
            (10_600, 11_600),
            (51, 65),
            id="AMAT",
        ),
        pytest.param(
            "Fourth Quarter and Full Year 2026 Outlook:\nFourth Quarter 2026 Outlook:\n"
            "Revenue between $1.19 billion and $1.20 billion.\nFull Year 2026 Outlook:\n"
            "Revenue between $4.515 billion and $4.525 billion.",
            _accounts((1_197.1, 1_121.5, 1_006.4, 953.2, 885.7), year=3_427.2),
            date(2026, 11, 4),
            (1_190, 1_200),
            (25, 26),
            id="DDOG",
        ),
        pytest.param(
            "HPE reports fiscal 2026 fourth quarter results\n"
            "HPE estimates revenue to be in the range of $14.0 billion to $14.6 billion, "
            "representing a 51% to 57% growth rate from the prior year.\n"
            "Fiscal 2027 first quarter non-GAAP diluted net EPS estimate excludes adjustments.\n"
            "Fiscal 2027 Full Year Outlook\nHPE is raising its FY27 revenue growth outlook range "
            "to 27% to 35%, representing $59.4 billion to $63.1 billion in revenue.",
            _accounts((14_547, 12_213, 10_678, 9_301, 9_679), date(2026, 10, 31), 4, 46_739),
            date(2026, 11, 23),
            (14_000, 14_600),
            (51, 57),
            id="HPE",
        ),
        pytest.param(
            "Record revenue of $1,413 million, above the high end of guidance\n"
            "Revenue of $1,490 million, plus or minus $40 million\n"
            "Adjusted EBITDA of $461 million, plus or minus $29 million\n"
            "The guidance for the fourth quarter does not include the pending sale.",
            _accounts((1_413, 1_248, 1_078, 1_033, 988), year=3_931),
            date(2026, 11, 4),
            (1_450, 1_530),
            (40, 48),
            id="MKSI",
        ),
        pytest.param(
            "For the fiscal first quarter ending January 1, 2027, MACOM expects revenue to be in "
            "the range of $450 million to $460 million.",
            _accounts((424.8, 342.2, 289.0, 271.6, 261.2), date(2026, 10, 2), 4, 1_327.6),
            date(2026, 11, 5),
            (450, 460),
            (66, 69),
            id="MTSI",
        ),
        # Son quatrième trimestre 2025 n'est que dans l'exercice : 2 906,3 moins les trois autres.
        pytest.param(
            "For the fourth quarter of 2026, TTM estimates that net sales will be in the range of "
            "$1.42 billion to $1.44 billion, and non-GAAP net income will be in the range of $1.77 "
            "to $1.83 per diluted share. These fourth quarter estimates result in full year 2026 "
            "expected net sales of $4.47 billion to $4.49 billion.",
            _accounts(
                (1_203.855, 1_004.054, 845.976, None, 752.736, 730.621, 648.668),
                date(2026, 9, 28),
                year=2_906.345,
            ),
            date(2026, 10, 22),
            (1_420, 1_440),
            (83, 86),
            id="TTMI",
        ),
    ],
)
def test_the_forecast_of_a_company_is_the_one_a_person_reads(
    text: str,
    history: StatementHistory,
    day: date,
    bounds: tuple[float, float],
    growth: tuple[int, int],
) -> None:
    forecast = _read(text, history, day)
    assert forecast is not None
    assert (forecast.low, forecast.high) == (bounds[0] * _M, bounds[1] * _M)
    assert (round(forecast.least_growth * 100), round(forecast.most_growth * 100)) == growth


@pytest.mark.parametrize(
    ("text", "history"),
    [
        pytest.param(
            "Consolidated revenues for the quarter ended October 31, 2026, were $412.9 million, an "
            "increase of $161.7 million, or 64.4%, from consolidated revenues of $251.2 million.",
            _accounts((412.9, 384.0, 291.0, 262.1, 251.2), date(2026, 10, 31), year=944.6),
            id="AGX",
        ),
        pytest.param(
            "The Company expects fourth quarter Adjusted EBITDA to range between $275 to $300 "
            "million.",
            _accounts((961.2, 752.1, 649.2, 633.7, 632.2), year=2_527.9),
            id="CENX",
        ),
        pytest.param(
            "We expect continued growth in both businesses and have reiterated our 2026 revenue "
            "guidance of $1.1 – $1.2 billion.”",
            _accounts((340.5, 256.1, 164.9, 202.1, 207.6), year=761.4),
            id="CORT",
        ),
        pytest.param(
            "Dell provides guidance for its fiscal 2027 fourth quarter and full year.\n"
            "Full-year FY27 revenue guidance of $202.0 billion, up 78% year over year",
            _accounts((54_937, 46_971, 43_842, 33_379, 27_005), date(2026, 10, 30), year=113_538),
            id="DELL",
        ),
        pytest.param(
            "Revenue for the third quarter of 2026 was $3.77 billion compared to $2.45 billion in "
            "2025.",
            _accounts((3_766.3, 3_265.7, 2_865.3, 2_646.0, 2_451.0), year=9_101.6),
            id="FIX",
        ),
        pytest.param(
            "Revenue of $1.39 billion for the fourth quarter of fiscal 2026, an increase of 55% "
            "compared with $898 million for the same quarter of fiscal 2025",
            _accounts((1_390.0, 1_242.7, 974.3, 871.0, 897.8), rank=4, year=4_477.9),
            id="IESC",
        ),
        pytest.param(
            "Third quarter income from operations of $2,100.9 million (excluding special items, "
            "third quarter income from operations of $2,111.9 million)",
            _accounts((12_132.8, 11_678.3, 7_904.3, 7_139.5, 7_651.1), year=29_332.3),
            id="PBF",
        ),
        pytest.param(
            "Revenues totaled $397 million, an increase of 33% compared to $298 million in the "
            "prior year, and a sequential increase of 27% compared to $312 million.",
            _accounts((396.7, 311.7, 296.6, 251.2, 298.0), rank=4, year=1_256.2),
            id="POWL",
        ),
        pytest.param(
            "3Q26 net sales were $4,696.6 million. This figure represented a 39.1% increase over "
            "3Q25’s print and a new quarterly record.",
            _accounts((4_696.6, 4_289.0, 4_251.4, 3_869.8, 3_377.3), year=13_420),
            id="SCCO",
        ),
        pytest.param(
            "Sterling Raises Full Year 2026 Guidance\n"
            "E-Infrastructure Solutions revenues of $1.30 billion, an increase of 212%\n"
            "We now believe that CEC has the potential to generate over $1 billion in revenue in "
            "2026.",
            _accounts((1_563.9, 1_168.2, 825.7, 755.6, 689.0), year=2_490),
            id="STRL",
        ),
        pytest.param(
            "Land and Resource Management segment revenues of $201.6 million\n"
            "Water Services and Operations segment revenues of $71.8 million",
            _accounts((273.4, 246.1, 236.8, 211.6, 203.1), year=798.2),
            id="TPL",
        ),
    ],
)
def test_a_company_that_does_not_forecast_its_quarter_has_none(
    text: str, history: StatementHistory
) -> None:
    assert _read(text, history, date(2026, 12, 3)) is None


@pytest.mark.parametrize(
    "text",
    [
        "For the fourth quarter of 2026, we expect revenue of $100 million to $110 million.",
        "Fourth quarter net sales are expected to be between $100 and $110 million.",
        "Q4’26 revenue guidance of $105 million +/- $5 million",
        "We expect fiscal fourth quarter sales to be in the range of $100-110 million.",
        "Guiding 2026 fiscal fourth quarter revenue to be between $100 million to $110 million",
        "Fourth quarter net revenues are expected to increase to $105 million, plus or minus $5 "
        "million.",
        "4Q26 total revenue in the range of $100M-$110M",
        "The 2026 fourth quarter outlook is for revenue in the range of $0.1 billion to $0.11 "
        "billion.",
        "We expect revenue of $100 million to $110 million for the fourth quarter.",
        "We expect revenue of US$100 million to US$110 million in the quarter ending December 31.",
        # Même ce trimestre-là nommé en dernier, l'année citée d'abord ne compte pas.
        "For fiscal 2026, we expect fourth quarter revenue of $100 million to $110 million.",
        "Fourth Quarter 2026 Guidance:\nRevenue of $100 million to $110 million",
        "Full Year 2026\nOperating income of $50 million\nFourth Quarter 2026\n"
        "Revenue of $100 million to $110 million",
        "Q4 2026 Full Year 2026\n(in millions)\nRevenue $100 - $110 $390 - $400",
        # L'unité est celle du dernier tableau, pas celle du tableau d'avant.
        "Shipments (in thousands)\nQ4 2026 Guidance (in millions)\nRevenue $100 - $110",
        "Q4 2026 Guidance\nGAAP Non-GAAP\n"
        "Revenue $105 million +/- $5 million $105 million +/- $5 million",
        "Q4 2026 Guidance\nRevenue $100 million to $110 million 11% to 22%",
        # Une comparaison, entre le titre et le montant, n'est pas une période.
        "Fourth Quarter 2026\nYear-over-year growth of 5%\nRevenue $100 million to $110 million",
        # Le nom de la société, et la raison de sa prévision, n'en changent pas le sens.
        "For Q4, K&S Labs currently expects revenue of $100 million to $110 million.",
        "Based on today's orders, for the fourth quarter we expect:\n"
        "Revenue of $100 million to $110 million",
        "“We did well,” he said. “For Q4, we expect revenue of $100 million to $110 million.”",
        "For the fourth quarter of 2026, we expect\nrevenue of $100 million to $110 million.",
        "FQ4-26\nGAAP Outlook\n(in millions, except per share amounts)\nRevenue $100 - $110",
        "Q4 FY 2026 Guidance FY 2026 Guidance\nRevenue $100 million to $110 million",
        "Q4 2026 Guidance (in millions)\nRevenue $100 - $110\nGross margin 50%",
    ],
)
def test_the_usual_ways_to_write_a_forecast_are_read(text: str) -> None:
    assert _bounds(_read(text)) == (100, 110)


def test_a_margin_in_percent_is_taken_from_the_middle() -> None:
    text = "For the fourth quarter, we expect revenue of $100 million, plus or minus 3%."
    assert _bounds(_read(text)) == (97, 103)


_THIS_QUARTER = "For the fourth quarter of 2026, we expect"


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="no text"),
        # Une autre période, même quand le montant pourrait être celui d'un trimestre.
        pytest.param("We expect 2026 revenue of $100 million to $110 million.", id="year"),
        pytest.param(
            "For the first quarter of 2027, we expect revenue of $100 million to $110 million.",
            id="quarter after",
        ),
        pytest.param(
            "Third quarter revenue is expected to be between $100 million and $110 million.",
            id="finished quarter",
        ),
        pytest.param(
            "Fourth quarter 2025 revenue of $100 million to $110 million.", id="a year ago"
        ),
        pytest.param(
            f"{_THIS_QUARTER} growth. We expect revenue of $100 million to $110 million for the "
            "first quarter of 2027.",
            id="period after the amount",
        ),
        pytest.param(
            "We expect revenue of $100 million to $110 million for the quarter ending March 31, "
            "2027.",
            id="other closing day",
        ),
        pytest.param(
            "Fourth Quarter 2026\nOperating income of $20 million\nFull Year 2026 Outlook:\n"
            "Revenue of $100 million to $110 million",
            id="title of a year",
        ),
        pytest.param(
            "Fourth quarter orders are strong.\nFor the full year 2026, based on its order book "
            "and on current market conditions, the Company expects:\n"
            "Revenue of $100 million to $110 million",
            id="long title of a year",
        ),
        pytest.param(
            "We expect 2025 fiscal fourth quarter revenue of $100 million to $110 million.",
            id="year written before",
        ),
        pytest.param(
            "Q4 FY 2025 Guidance\nRevenue $100 million to $110 million", id="year written apart"
        ),
        pytest.param(
            "Fourth Quarter 2026\nAs of August 5, 2026:\nRevenue $100 million to $110 million",
            id="maybe an old date",
        ),
        # Pas les ventes, ou pas toutes.
        pytest.param(f"{_THIS_QUARTER} EBITDA of $100 million to $110 million.", id="ebitda"),
        pytest.param(f"{_THIS_QUARTER} revenue growth of 5% to 7%.", id="percent"),
        pytest.param(
            f"{_THIS_QUARTER} Cloud & AI revenue of $100 million to $110 million.",
            id="one business",
        ),
        pytest.param(
            "Fourth quarter guidance:\nElectrification: Revenue of $100-$110 million.",
            id="one business before a colon",
        ),
        pytest.param(
            "Fourth quarter segment guidance is:\nElectrification\n"
            "Revenue of $100 million to $110 million",
            id="one business above",
        ),
        pytest.param(
            f"{_THIS_QUARTER} revenue of $100 million to $110 million, excluding pass-through "
            "costs.",
            id="without a part",
        ),
        pytest.param(
            "Excluding the divested business, we expect fourth quarter revenue of $100 million to "
            "$110 million.",
            id="without a business",
        ),
        pytest.param(
            f"{_THIS_QUARTER} revenue to be $100 million to $110 million higher.", id="increase"
        ),
        # Une autre monnaie, ou une unité absente.
        pytest.param(f"{_THIS_QUARTER} revenue of C$100 million to C$110 million.", id="currency"),
        pytest.param(f"{_THIS_QUARTER} revenue of $100 to $110.", id="no unit"),
        pytest.param(f"{_THIS_QUARTER} revenue of $100 million to $110.", id="half a unit"),
        # Pas une fourchette, ou pas la nouvelle.
        pytest.param(f"{_THIS_QUARTER} revenue of approximately $105 million.", id="one amount"),
        pytest.param(f"{_THIS_QUARTER} revenue of $110 million to $100 million.", id="upside down"),
        pytest.param(
            "Fourth quarter revenue of $100 million and $110 million, respectively.",
            id="two amounts",
        ),
        pytest.param(
            "We raised fourth quarter revenue guidance from $100 million to $110 million.",
            id="old then new",
        ),
        pytest.param(
            "This compares to the prior outlook for fourth quarter revenue of $100 million to "
            "$110 million.",
            id="old forecast",
        ),
        # Dans un tableau, la prévision du trimestre fini, le réel, puis le trimestre attendu.
        pytest.param(
            "(in millions)\n3Q’26\nGuidance\n3Q’26\nActual\n4Q’26\nGuidance\nRevenue $100.0 – "
            "$110.0\n$109.3\n$144.0 – $152.0",
            id="amounts side by side",
        ),
        pytest.param(
            "Q4 2026 Guidance\n(in millions)\nRevenue $100 - $110 $144 - $152",
            id="another quarter side by side",
        ),
        # Une taille impossible pour un trimestre de cette société.
        pytest.param(f"{_THIS_QUARTER} revenue of $390 million to $400 million.", id="too big"),
        pytest.param(f"{_THIS_QUARTER} revenue of $50 million to $55 million.", id="too small"),
        # Des données abîmées.
        pytest.param(f"{_THIS_QUARTER} revenue of $,,, million to $.. million.", id="no digits"),
        pytest.param(f"{_THIS_QUARTER} revenue of $0 to $110 million.", id="zero"),
        pytest.param(
            "We expect revenue of $100 million to $110 million for the quarter ending February 31, "
            "2026.",
            id="impossible day",
        ),
        pytest.param(f"{_THIS_QUARTER} revenue of ${'9' * 5_000} to $1 million.", id="endless"),
    ],
)
def test_anything_else_is_left_unread(text: str) -> None:
    assert _read(text) is None


@pytest.mark.parametrize(
    "text",
    [
        # Une prévision retirée, ancienne, ou faite par d'autres.
        "We no longer expect fourth quarter revenue of $100 million to $110 million.",
        "We are withdrawing our guidance for Q4 revenue of $100 million to $110 million.",
        "We expected fourth quarter revenue of $100 million to $110 million, but orders fell.",
        "Our former guidance was for fourth quarter revenue of $100 million to $110 million.",
        "Absent the acquisition, we expect fourth quarter revenue of $100 million to $110 million.",
        "We now expect fourth quarter revenue of approximately $80 million, down from guidance for "
        "revenue of $100 million to $110 million.",
        "Analysts expect fourth quarter revenue of $100 million to $110 million.",
        "The market expects fourth quarter revenue of $100 million to $110 million.",
        "Wall Street expects fourth quarter revenue of $100 million to $110 million.",
        "Consensus estimates for fourth quarter revenue of $100 million to $110 million",
        "We expect Acme to generate fourth quarter revenue of $100 million to $110 million.",
        # Le même mot, sur une ligne au-dessus du montant.
        "Fourth Quarter 2026 Guidance\nPrevious\nRevenue $100 million to $110 million\nCurrent\n"
        "Revenue approximately $80 million",
        "Previous guidance:\nFourth Quarter 2026\nRevenue $100 million to $110 million\n"
        "New guidance:\nFourth Quarter 2026\nRevenue approximately $80 million",
        "We no longer expect the following for the fourth quarter of 2026:\n"
        "Revenue of $100 million to $110 million",
        "For the fourth quarter of 2026, this compares with our prior\n"
        "revenue guidance of $100 million to $110 million.",
        # Un seul métier.
        "Fourth Quarter 2026 Outlook\nData Center\nRevenue of $70 million to $75 million\nGaming\n"
        "Revenue of $30 million to $35 million",
        "Fourth Quarter 2026 Outlook\nData Center:\nGross margin of 50%\n"
        "Revenue of $70 million to $75 million",
        "Data Center outlook for the fourth quarter:\nRevenue of $70 million to $75 million",
        "We expect fourth quarter revenue of $70 million to $75 million for our Data Center.",
        "We expect fourth quarter revenue of $70 million to $75 million in our cloud business.",
        "We expect fourth quarter revenue of $70 million to $75 million from subscriptions.",
        "For the fourth quarter of 2026, we expect subscription\n"
        "revenue of $70 million to $75 million.",
        "As we look to the fourth quarter of 2026, we are proud to expect subscription\n"
        "revenue of $70 million to $75 million.",
        "Fourth Quarter 2026 Outlook\nCloud Infrastructure and Services\n"
        "Revenue of $70 million to $75 million",
        "Fourth Quarter 2026 Outlook\nThis outlook excludes the results of the business that we "
        "sold in August.\nRevenue of $70 million to $75 million",
        "For the fourth quarter, we expect project revenue of $70 million to $75 million.",
        "For the fourth quarter, we expect Cloud offering revenue of $70 million to $75 million.",
        "We expect fourth quarter revenue of $70 million to $75 million and $30 million to $35 "
        "million for Cloud and Devices, respectively.",
        "We expect fourth quarter revenue of $70 million to $75 million, from Data Center.",
        "We expect fourth quarter revenue of $70 million to $75 million, not including the "
        "business acquired in October.",
        # Rappelée une fois le trimestre publié, ou remplacée plus bas.
        "Third Quarter 2026 Guidance\nRevenue of $95 million to $105 million\nWe look forward to "
        "the fourth quarter.",
        "Previous forecast:\nFourth Quarter 2026\nRevenue $100 million to $110 million\n"
        "New forecast:\nFourth Quarter 2026\nRevenue approximately $80 million",
        # Deux fourchettes pour le même trimestre : celles de deux métiers.
        "Data Center\nFourth Quarter 2026 Outlook\nRevenue of $70 million to $75 million\n"
        "Gaming\nFourth Quarter 2026 Outlook\nRevenue of $30 million to $35 million",
        "Fourth Quarter 2026 Outlook\nData Center: 20% growth\nRevenue of $70 million to $75 "
        "million\nGaming: 5% growth\nRevenue of $30 million to $35 million",
        # Une autre durée.
        "The new contract is expected to generate revenue of $80 million to $100 million per "
        "year.\nSee you in the fourth quarter.",
        "Fourth Quarter 2026 Outlook\nRevenue of $80 million to $100 million annually",
        "We expect revenue of $140 million to $150 million over the next two quarters.\n"
        "The fourth quarter is our strongest.",
        "Fourth Quarter 2026\nFor the March quarter, we expect revenue of $100 million to $110 "
        "million.",
    ],
)
def test_an_unknown_word_near_the_amount_is_enough_to_stay_silent(text: str) -> None:
    assert _read(text) is None


_UNTITLED = "Revenue of $100 million to $110 million\nThis guidance for the fourth quarter is new."


def test_without_a_title_the_size_and_a_mention_elsewhere_are_the_proof() -> None:
    assert _bounds(_read(_UNTITLED)) == (100, 110)
    # Le titre des résultats publiés ne dit rien de ce qui suit.
    assert _bounds(_read(f"Third Quarter 2026 Results\n{_UNTITLED}")) == (100, 110)
    # Une phrase n'est pas un titre.
    said = (
        "“We are poised for a strong finish to 2026,” said the head of finance, thanking all teams."
    )
    assert _bounds(_read(f"{said}\n{_UNTITLED}")) == (100, 110)


def test_without_a_title_nor_a_mention_the_quarter_is_unknown() -> None:
    # Une société redonne parfois, juste après un trimestre, la prévision faite pour lui.
    text = "Total Revenue $100-110 million\nExpect to Meet or Exceed Q3’26 Guidance"
    assert _read(text) is None


def test_a_preliminary_result_is_not_a_forecast() -> None:
    assert _read(f"Preliminary results for the third quarter\n{_UNTITLED}") is None


def test_an_untitled_forecast_told_after_the_quarter_is_about_the_one_after() -> None:
    # Les comptes tardent : l'annonce donne déjà les résultats du trimestre attendu.
    late = date(2027, 2, 10)
    assert _read(_UNTITLED, day=late) is None
    named = "For the fourth quarter of 2026, we expect revenue of $100 million to $110 million."
    assert _bounds(_read(named, day=late)) == (100, 110)


def test_an_untitled_year_as_small_as_a_big_quarter_is_not_read() -> None:
    # Un contrat exceptionnel a fait du dernier trimestre l'essentiel de l'année.
    uneven = _accounts((100, 5, 5, 40, 38))
    assert _read(_UNTITLED, uneven) is None


def test_an_untitled_forecast_needs_the_sales_of_the_last_twelve_months() -> None:
    incomplete = _accounts((100, 95, None, 90, 80, 78, 75))
    assert _read(_UNTITLED, incomplete) is None
    assert _bounds(_read(_FORECAST, incomplete)) == (100, 110)


def test_a_shop_sells_as_much_as_last_christmas() -> None:
    seasonal = _accounts((100, 95, 92, 200, 80))
    named = "Fourth quarter net sales of $190 million to $210 million"
    assert _bounds(_read(named, seasonal)) == (190, 210)
    untitled = "Net sales of $190 million to $210 million\nWe look forward to the fourth quarter."
    assert _read(untitled, seasonal) is None


@pytest.mark.parametrize(
    "words",
    [
        "beating",
        "exceeding",
        "above",
        "below",
        "within",
        "ahead of",
        "at the high end of",
        "in line with",
        "compared to",
        "versus",
        "vs.",
        "which was the prior and",
        "which was the previous and",
        "which was the earlier and",
        "which was the original and",
        "which was the initial and",
        "on a pro forma basis, which is",
    ],
)
def test_a_result_measured_against_its_forecast_is_not_a_new_one(words: str) -> None:
    text = f"We had a strong season, {words} our guidance for revenue of $100 million to $110 "
    text += "million.\nSee you in Q4."
    assert _read(text) is None


_FORECAST = "Fourth quarter revenue of $100 million to $110 million"


def test_a_company_names_its_year_after_its_start_or_its_end() -> None:
    # Exercice de février 2026 à janvier 2027.
    shop = _accounts(end=date(2026, 10, 31))
    text = "For the fourth quarter of fiscal {}, we expect revenue of $100 million to $110 million."
    assert _bounds(_read(text.format(2026), shop)) == (100, 110)
    assert _bounds(_read(text.format(2027), shop)) == (100, 110)
    assert _read(text.format(2025), shop) is None


def test_a_quarter_named_by_its_rank_needs_a_known_year() -> None:
    young = _accounts(year=None)
    assert _read(_FORECAST, young) is None
    # Un exercice écourté ne dit pas où en est le suivant.
    history = _accounts()
    short = replace(history.years[0], start=history.years[0].end - timedelta(180))
    assert _read(_FORECAST, replace(history, years=(short,))) is None
    dated = "Revenue of $100 million to $110 million in the quarter ending December 31, 2026"
    assert _bounds(_read(dated, young)) == (100, 110)


def _said(day: date, low: int) -> Announcement:
    text = f"We expect fourth quarter revenue of ${low} million to $110 million."
    return Announcement(day, text, FILING)


def test_two_different_forecasts_cancel_each_other() -> None:
    first, again = _said(_NOVEMBER, 100), _said(date(2026, 12, 1), 100)
    assert _bounds(read_sales_forecast([first, again], _accounts())) == (100, 110)
    changed = _said(date(2026, 12, 1), 105)
    assert read_sales_forecast([first, changed], _accounts()) is None


@pytest.mark.parametrize(
    "text",
    [
        "The company now expects fourth quarter revenue of approximately $80 million.",
        "Fourth Quarter 2026 Outlook\nRevenue approximately $80 million",
        "We are withdrawing our outlook.",
    ],
)
def test_a_newer_announcement_without_the_forecast_may_have_changed_it(text: str) -> None:
    first = _said(_NOVEMBER, 100)
    newer = Announcement(date(2026, 11, 25), text, FILING)
    assert read_sales_forecast([first, newer], _accounts()) is None
    # Plus ancienne, ou du même jour, elle n'y change rien.
    for day in (date(2026, 10, 25), _NOVEMBER):
        other = replace(newer, day=day)
        assert _bounds(read_sales_forecast([first, other], _accounts())) == (100, 110)


def test_an_announcement_older_than_the_accounts_is_ignored() -> None:
    assert read_sales_forecast([_said(date(2026, 8, 4), 100)], _accounts()) is None
    assert read_sales_forecast([], _accounts()) is None


def test_the_sales_of_a_year_ago_are_never_those_of_another_quarter() -> None:
    forecast = _read(_FORECAST)
    assert forecast is not None
    assert forecast.year_ago == 90 * _M
    without = (100, 95, 92, None, 80, 78, 75)
    # Déduites de l'exercice : 323 moins 80, 78 et 75.
    deduced = _read(_FORECAST, _accounts(without))
    assert deduced is not None
    assert deduced.year_ago == 90 * _M
    # Il manque un trimestre, l'exercice, ou les ventes d'il y a un an.
    assert _read(_FORECAST, _accounts(without[:6])) is None
    assert _read(_FORECAST, _accounts(without, year=None)) is None
    assert _read(_FORECAST, _accounts(_SALES[:3])) is None


def test_a_year_that_does_not_start_with_its_first_quarter_deduces_nothing() -> None:
    history = _accounts((100, 95, 92, None, 80, 78, 75), rank=2, year=323)
    text = "Third quarter revenue of $100 million to $110 million"
    assert _read(text, history) is None


def test_sales_counted_differently_a_year_ago_are_not_compared() -> None:
    other = "SalesRevenueNet"
    tags = (_TAG, _TAG, _TAG, other, _TAG, _TAG, _TAG)
    assert _read(_FORECAST, _accounts(tags=tags)) is None
    without = (100, 95, 92, None, 80, 78, 75)
    tags = (_TAG, _TAG, _TAG, _TAG, other, _TAG, _TAG)
    assert _read(_FORECAST, _accounts(without, tags=tags)) is None


def test_doubtful_sales_a_year_ago_are_not_replaced() -> None:
    history = _accounts((100, 95, 92, None, 80, 78, 75))
    quarters = list(history.quarters)
    quarters[3] = replace(quarters[3], rejected={Figure.REVENUE: Rejection.YEAR_MISMATCH})
    assert _read(_FORECAST, replace(history, quarters=tuple(quarters))) is None


def test_accounts_that_cannot_be_compared_have_no_forecast() -> None:
    assert _read(_FORECAST, _accounts(currency="CAD")) is None
    assert _read(_FORECAST, _accounts((None, *_SALES[1:]))) is None
    assert _read(_FORECAST, _accounts((100, 95, 92, 0, 80))) is None
    text = "We expect revenue of $300 million to $310 million in the quarter ending September 30."
    assert _read(text, half_years(currency="USD")) is None
