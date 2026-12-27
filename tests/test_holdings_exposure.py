"""De quelle monnaie et de quel endroit dépend un titre, d'après son code et son nom."""

from __future__ import annotations

import pytest

from modules.portfolio.entities.holding import Exposure, Place
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.use_cases.find_exposure import find_exposure

_FUND, _SHARE, _RECEIPT = SecurityKind.FUND, SecurityKind.SHARE, SecurityKind.RECEIPT


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        # Le piège demandé dans le cahier des charges : ces fonds s'achètent en euros à Paris ou à
        # Francfort, et valent pourtant ce que vaut le dollar.
        ("iShares Core S&P 500 UCITS ETF USD (Acc)", Exposure(Place.UNITED_STATES, "USD")),
        ("Amundi S&P 500 II UCITS ETF EUR Dist", Exposure(Place.UNITED_STATES, "USD")),
        ("Amundi Nasdaq-100 II UCITS ETF Acc", Exposure(Place.UNITED_STATES, "USD")),
        ("iShares Core MSCI World UCITS ETF USD (Acc)", Exposure(Place.WORLD)),
        ("Vanguard FTSE All-World UCITS ETF USD Dis", Exposure(Place.WORLD)),
        ("Xtrackers MSCI Emerging Markets UCITS ETF 1C", Exposure(Place.EMERGING)),
        ("iShares Core EURO STOXX 50 UCITS ETF EUR (Acc)", Exposure(Place.EURO_AREA, "EUR")),
        ("Amundi CAC 40 UCITS ETF Dist", Exposure(Place.EURO_AREA, "EUR")),
        ("iShares Core FTSE 100 UCITS ETF GBP (Dist)", Exposure(Place.EUROPE, "GBP")),
        ("iShares STOXX Europe 600 UCITS ETF (DE)", Exposure(Place.EUROPE)),
        ("Xtrackers Nikkei 225 UCITS ETF 1D", Exposure(Place.ASIA, "JPY")),
        ("iShares Physical Gold ETC", Exposure(Place.RAW_MATERIALS)),
        (
            "iShares $ Treasury Bond 7-10yr UCITS ETF USD (Acc)",
            Exposure(Place.UNITED_STATES, "USD"),
        ),
        ("iShares Core € Corp Bond UCITS ETF EUR (Dist)", Exposure(Place.EURO_AREA, "EUR")),
        # Des États émergents qui empruntent en dollars.
        ("iShares J.P. Morgan $ EM Bond UCITS ETF USD (Dist)", Exposure(Place.EMERGING, "USD")),
        # Des mines de cuivre ne sont pas du cuivre, et sont dans plusieurs pays.
        ("Global X Copper Miners UCITS ETF USD Acc", Exposure(Place.UNKNOWN)),
        ("VanEck Defense UCITS ETF A USD Acc", Exposure(Place.UNKNOWN)),
        # Le nom d'un émetteur, ou de ce que le fonds ne contient pas, ne dit rien.
        ("Amundi MSCI Pacific ex-Japan UCITS ETF Acc", Exposure(Place.ASIA)),
        ("HSBC ETFs plc - HSBC MSCI Japan UCITS ETF USD", Exposure(Place.ASIA, "JPY")),
    ],
)
def test_a_fund_depends_on_what_it_holds_not_on_the_currency_it_is_bought_in(
    name: str, expected: Exposure
) -> None:
    assert find_exposure("IE00B5BMR087", name, _FUND) == expected


@pytest.mark.parametrize(
    ("name", "place", "currency"),
    [
        ("iShares S&P 500 EUR Hedged UCITS ETF (Acc)", Place.UNITED_STATES, "EUR"),
        ("iShares Core MSCI World UCITS ETF GBP Hedged (Dist)", Place.WORLD, "GBP"),
        ("Xtrackers MSCI Japan UCITS ETF 4C - USD Hedged", Place.ASIA, "USD"),
        ("Amundi MSCI World UCITS ETF hedged to CHF", Place.WORLD, "CHF"),
        ("UBS MSCI Canada UCITS ETF hEUR acc", Place.ELSEWHERE, "EUR"),
        # Protégé, mais vers quoi ? Iris ne le devine pas.
        ("Amundi MSCI Japan Hedged UCITS ETF", Place.ASIA, None),
    ],
)
def test_a_hedged_fund_no_longer_depends_on_the_currencies_it_holds(
    name: str, place: Place, currency: str | None
) -> None:
    assert find_exposure("IE00B3ZW0K18", name, _FUND) == Exposure(place, currency, is_hedged=True)


@pytest.mark.parametrize(
    ("name", "currency"),
    [
        ("Robeco 3D US Equity UCITS ETF EUR(H) Acc", "EUR"),
        ("AXA IM ICE US Treasury +25Y UCITS ETF MXN Acc (H)", "MXN"),
        ("AXA IM ICE US Treasury 0-1Y UCITS ETF MXN Acc (H)", "MXN"),
        ("BNP Paribas Easy ESG Enhanced US UCITS ETF [UCITS ETF H EUR, C]", "EUR"),
        ("BNP Paribas Easy II Nasdaq 100 UCITS ETF EUR (H) Acc", "EUR"),
        ("BNP Paribas Easy ESG Enhanced Japan UCITS ETF [UCITS ETF H EUR, C]", "EUR"),
        ("Allianz Smart US Equity Active UCITS ETF - EUR (H) Acc", "EUR"),
        ("BNP Paribas Easy MSCI USA Min TE UCITS ETF H EUR", "EUR"),
        ("BNP Paribas Easy S&P 500 II - UCITS ETF H EUR Cap", "EUR"),
    ],
)
def test_a_lone_h_also_means_hedged(name: str, currency: str) -> None:
    found = find_exposure("IE00B3ZW0K18", name, _FUND)
    assert (found.is_hedged, found.currency) == (True, currency)


@pytest.mark.parametrize(
    "name",
    [
        "Xtrackers Harvest FTSE China A-H 50 UCITS ETF",
        "Wealth Invest Janus H High Yield Obl",
        "iShs III-iShs US.Eq.H.Inc.ETF",
        "Invesco S&P 500 Equal Weight H",
        "Amundi USA H Shares UCITS ETF USD",
    ],
)
def test_an_h_that_means_something_else_is_not_a_hedge(name: str) -> None:
    assert not find_exposure("IE00B5BMR087", name, _FUND).is_hedged


@pytest.mark.parametrize(
    "name",
    [
        "Xtrackers USD Corporate Bond Interest Rate Hedged UCITS ETF",
        "WisdomTree Inflation Hedged US Bond UCITS ETF",
    ],
)
def test_insurance_against_rates_is_not_insurance_against_currencies(name: str) -> None:
    assert not find_exposure("IE00B5BMR087", name, _FUND).is_hedged


@pytest.mark.parametrize(
    ("isin", "expected"),
    [
        ("US0378331005", Exposure(Place.UNITED_STATES, "USD")),
        ("FR0000121014", Exposure(Place.EURO_AREA, "EUR")),
        ("CH0038863350", Exposure(Place.EUROPE, "CHF")),
        ("JP3633400001", Exposure(Place.ASIA, "JPY")),
        # Enregistrée aux îles Caïmans : cela ne dit rien de l'endroit où elle travaille.
        ("KYG017191142", Exposure(Place.UNKNOWN)),
    ],
)
def test_a_company_depends_on_its_country(isin: str, expected: Exposure) -> None:
    assert find_exposure(isin, "Une société", _SHARE) == expected


def test_a_receipt_says_nothing_of_the_company_behind_it() -> None:
    assert find_exposure("US0378331005", "Une société", _RECEIPT) == Exposure(Place.UNKNOWN)
