"""Fonds qui multiplient les mouvements ou parient sur la baisse : de vrais noms, et des pièges."""

from __future__ import annotations

import pytest

from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.use_cases.find_daily_bets import is_daily_bet


@pytest.mark.parametrize(
    "name",
    [
        "Lyxor Bear Euro STOXX 50 UCITS ETF",
        "Lyxor EURO STOXX 50 Daily Double Short UCITS ETF",
        "Lyxor Daily ShortDAX x2 UCITS ETF - Acc",
        "LYXOR UCITS ETF DAILY LevDAX - EUR (Acc)",
        "XTRACKERS SHORTDAX DAILY SWAP UCITS ETF 1C",
        "Xtrackers Euro Stoxx 50 Short Daily Swap UCITS ETF 1C",
        "Xtrackers FTSE 100 Short Daily",
        "Xtrackers ShortDAX x2 Daily Swap UCITS ETF",
        "Xtrackers LevDAX Daily Swap UCITS ETF",
        "Lyxor Daily LevDAX UCITS ETF",
        "Amundi CAC 40 Daily (-2x) Inverse",
        "Amundi CAC 40 Daily (2x) Leverage",
        "Beta ETF WIG20TRlev Portfelowy",
        "XACT Bull",
        "XACT Bear 2",
        "Direxion Daily Technology Bull",
        "Direxion Daily 7-10 Year Treas",
        "ProShares Ultra S&P500",
        "ProShares UltraShort 20+ Year",
        "ProShares Short High Yield",
        "PROSHARES ULTRSHRT MSCI BRZL CPD ETF",
        "GRANITESHARES TSLA LNG DAILY ETF",
        "-1x Short VIX Futures ETF",
        "ETF 200 % CAC 40",
    ],
)
def test_a_bet_on_a_single_day_is_recognised(name: str) -> None:
    assert is_daily_bet(name, SecurityKind.FUND)
    assert not is_daily_bet(name, SecurityKind.SHARE)


@pytest.mark.parametrize(
    "name",
    [
        "iShares $ Short Duration Corporate Bond UCITS ETF",
        "Janus Henderson US Short Durat",
        "Amundi EUR Short Term High Yield Corporate Bond ESG UCITS ETF Dist",
        "iShares Core Canadian Short Te",
        "PIMCO US DOLLAR SHORT MATURITY UCITS ETF",
        "iShares $ Ultrashort Bond UCITS ETF",
        "JPMorgan GBP Ultra-Short Incom",
        "Vanguard Canadian Ultra-Short",
        "VanEck Short High Yield Muni E",
        "Sparinvest SICAV GlobShortDated HY EUR R",
        "BNP Paribas Easy Global Equity Long/Short UCITS ETF Capitalisation",
        "Harbor Long-Short Equity ETF",
        "Invesco BulletShares 2027 USD",
        "CI Gold Bullion ETF",
        "Amu.-MSCI PHARMAC.ETF Bear.",
        "AMUNDI ETF S&P 500 UCITS ETF – DAILY HEDGED EUR (Acc)",
        "HAN Nasdaq 100 Daily Covered Call UCITS ETF - Distributing",
        "Proshares Online Retail ETF",
        "INNOVATOR US EQY ULTRA BUFFER ETF",
        "Amundi MSCI World 2XL",
    ],
)
def test_short_debts_and_look_alikes_are_not_bets(name: str) -> None:
    assert not is_daily_bet(name, SecurityKind.FUND)
