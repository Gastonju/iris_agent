"""Ce qui sert à suivre chaque sujet : ses produits cotés, ou sa devise, et ses pièges connus.

Les produits ont été choisis le 26 décembre 2026 parmi ceux qui s'échangent sur une bourse dont les
cours peuvent être redonnés, en gardant les plus échangés. Aucun ne multiplie les mouvements, aucun
ne parie sur la baisse. Le premier de la liste donne le prix du sujet ; si ses cours sont
inutilisables, c'est le suivant du même marché. Un produit d'un marché voisin (le blé pour les
produits agricoles) est proposé, mais ne donne jamais ce prix : le sujet changerait sans le dire.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from modules.portfolio.entities.trend import Caveat, Topic, TrendKind


@dataclass(frozen=True)
class Recipe:
    """Comment suivre un sujet.

    Attributes:
        kind: Sa famille.
        caveats: Pièges qui ne dépendent pas des cours.
        products: Nom de chaque produit coté, par code ISIN.
        currency: Code de la devise, pour ce qui n'a pas de produit.
        neighbours: Codes des produits d'un marché voisin, qui ne donnent jamais le prix du sujet.
    """

    kind: TrendKind
    caveats: tuple[Caveat, ...]
    products: Mapping[str, str]
    currency: str = ""
    neighbours: frozenset[str] = frozenset()

    @property
    def measures(self) -> tuple[str, ...]:
        """Codes des produits qui peuvent donner le prix du sujet, dans l'ordre à essayer."""
        return tuple(isin for isin in self.products if isin not in self.neighbours)


def _contracts(products: Mapping[str, str], *neighbours: str) -> Recipe:
    caveats = (Caveat.CONTRACTS, Caveat.NO_INCOME)
    return Recipe(TrendKind.RAW_MATERIAL, caveats, products, neighbours=frozenset(neighbours))


def _metal(products: Mapping[str, str]) -> Recipe:
    return Recipe(TrendKind.RAW_MATERIAL, (Caveat.NO_INCOME,), products)


def _sector(products: Mapping[str, str], *neighbours: str) -> Recipe:
    caveats = (Caveat.ONE_SECTOR,)
    return Recipe(TrendKind.SECTOR, caveats, products, neighbours=frozenset(neighbours))


def _fashion(products: Mapping[str, str], *neighbours: str) -> Recipe:
    caveats = (Caveat.FASHION, Caveat.ONE_SECTOR)
    return Recipe(TrendKind.SECTOR, caveats, products, neighbours=frozenset(neighbours))


def _country(products: Mapping[str, str]) -> Recipe:
    return Recipe(TrendKind.COUNTRY, (Caveat.ONE_COUNTRY,), products)


def _countries(products: Mapping[str, str]) -> Recipe:
    return Recipe(TrendKind.COUNTRY, (Caveat.MANY_COUNTRIES,), products)


def _bonds(products: Mapping[str, str], *neighbours: str) -> Recipe:
    return Recipe(TrendKind.BOND, (Caveat.RATES,), products, neighbours=frozenset(neighbours))


def _currency(code: str) -> Recipe:
    return Recipe(TrendKind.CURRENCY, (Caveat.NOT_A_PLACEMENT,), {}, code)


RECIPES: Mapping[Topic, Recipe] = {
    Topic.OIL: _contracts(
        {
            "JE00B78CGV99": "WisdomTree Brent Crude Oil",
            "IE00BVFZGD11": "WisdomTree Bloomberg Brent Crude Oil",
            "GB00B15KXV33": "WisdomTree WTI Crude Oil",
        },
        "GB00B15KXV33",
    ),
    Topic.GAS: _contracts({"JE00BN7KB334": "WisdomTree Natural Gas"}),
    Topic.EUROPEAN_GAS: _contracts({"XS2872233403": "WisdomTree European Natural Gas"}),
    Topic.GOLD: _metal(
        {
            "FR0013416716": "Amundi Physical Gold ETC",
            "IE00B579F325": "Invesco Physical Gold ETC",
            "JE00BN2CJ301": "WisdomTree Core Physical Gold",
        }
    ),
    Topic.SILVER: _metal(
        {
            "JE00B1VS3333": "WisdomTree Physical Silver",
            "JE00BQRFDY49": "WisdomTree Core Physical Silver",
        }
    ),
    Topic.PLATINUM: _metal({"JE00B1VS2W53": "WisdomTree Physical Platinum"}),
    Topic.COPPER: _contracts({"GB00B15KXQ89": "WisdomTree Copper"}),
    Topic.AGRICULTURE: _contracts(
        {
            "GB00B15KYH63": "WisdomTree Agriculture",
            "JE00BN7KB664": "WisdomTree Wheat",
        },
        "JE00BN7KB664",
    ),
    Topic.ENERGY: _sector(
        {
            "LU1834988278": "Amundi STOXX Europe 600 Energy Screened UCITS ETF Acc",
            "IE000J0LN0R5": "Amundi S&P World Energy Screened UCITS ETF Acc",
        },
        "IE000J0LN0R5",
    ),
    Topic.GOLD_MINERS: _sector(
        {
            "IE00BQQP9F84": "VanEck Gold Miners UCITS ETF",
            "IE00B3CNHG25": "L&G Gold Mining UCITS ETF",
            "LU2611731824": "Amundi Gold Miners UCITS ETF Dist",
        }
    ),
    Topic.RARE_EARTHS: _fashion(
        {
            "IE0002PG6CA6": "VanEck Rare Earth and Strategic Metals UCITS ETF",
            "IE000KHX9DX6": "WisdomTree Strategic Metals and Rare Earths Miners UCITS ETF",
        }
    ),
    Topic.URANIUM: _fashion(
        {
            "IE000M7V94E1": "VanEck Uranium and Nuclear Technologies UCITS ETF",
            "IE0003BJ2JS4": "WisdomTree Uranium and Nuclear Energy UCITS ETF",
        }
    ),
    Topic.CLEAN_ENERGY: _fashion({"IE00BK5BCH80": "L&G Clean Energy UCITS ETF"}),
    Topic.POWER_GRIDS: _fashion(
        {
            "IE000J80JTL1": "First Trust Nasdaq Clean Edge Smart Grid Infrastructure UCITS ETF",
            "IE000YYVSM16": "VanEck Electrification and Power Infrastructure UCITS ETF",
        }
    ),
    Topic.BATTERIES: _fashion(
        {
            "IE00BF0M2Z96": "L&G Battery Value-Chain UCITS ETF",
            "IE00BKLF1R75": "WisdomTree Battery Solutions UCITS ETF",
        }
    ),
    Topic.SEMICONDUCTORS: _sector(
        {
            "IE00BMC38736": "VanEck Semiconductor UCITS ETF",
            "LU1900066033": "Amundi MSCI Semiconductors UCITS ETF Acc",
        }
    ),
    Topic.ARTIFICIAL_INTELLIGENCE: _fashion(
        {
            "IE00BK5BCD43": "L&G Artificial Intelligence UCITS ETF",
            "IE00BDVPNG13": "WisdomTree Artificial Intelligence UCITS ETF",
            "LU1861132840": "Amundi MSCI Robotics & AI UCITS ETF Acc",
        }
    ),
    Topic.ROBOTICS: _fashion({"IE00BMW3QX54": "L&G ROBO Global Robotics and Automation UCITS ETF"}),
    Topic.CYBERSECURITY: _fashion(
        {
            "IE00BYPLS672": "L&G Cyber Security UCITS ETF",
            "IE00BF16M727": "First Trust Nasdaq Cybersecurity UCITS ETF Acc",
            "IE00BLPK3577": "WisdomTree Cybersecurity UCITS ETF",
        }
    ),
    Topic.QUANTUM: _fashion(
        {
            "IE0007Y8Y157": "VanEck Quantum Computing UCITS ETF",
            "IE000W8WMSL2": "WisdomTree Quantum Computing UCITS ETF",
        }
    ),
    Topic.SPACE: _fashion({"IE000YU9K6K2": "VanEck Space Innovators UCITS ETF"}),
    Topic.DEFENCE: _fashion(
        {
            "IE000YYE6WK5": "VanEck Defense UCITS ETF",
            "IE0002Y8CX98": "WisdomTree Europe Defence UCITS ETF Acc",
            "LU3047998896": "BNP Paribas Easy Bloomberg Europe Defense UCITS ETF",
        },
        "IE0002Y8CX98",
        "LU3047998896",
    ),
    Topic.HEALTH: _sector(
        {
            "LU0533033238": "Amundi MSCI World Health Care UCITS ETF Acc",
            "LU1834986900": "Amundi STOXX Europe 600 Healthcare UCITS ETF Acc",
        },
        "LU1834986900",
    ),
    Topic.BIOTECH: _sector({"IE00BQ70R696": "Invesco NASDAQ Biotech UCITS ETF Acc"}),
    Topic.BANKS: _sector(
        {
            "LU1829219390": "Amundi Euro Stoxx Banks UCITS ETF Acc",
            "LU1834983477": "Amundi STOXX Europe 600 Banks UCITS ETF Acc",
        }
    ),
    Topic.WATER: _sector(
        {
            "IE00BK5BC891": "L&G Clean Water UCITS ETF",
            "FR0014002CH1": "Amundi MSCI Water UCITS ETF Acc",
        }
    ),
    Topic.LUXURY: _sector({"LU1681048630": "Amundi Global Luxury UCITS ETF Acc"}),
    Topic.REAL_ESTATE: _sector(
        {
            "NL0009690239": "VanEck Global Real Estate UCITS ETF",
            "LU1437018838": "Amundi FTSE EPRA NAREIT Global UCITS ETF Acc",
        }
    ),
    Topic.UNITED_STATES: _country(
        {
            "IE00BFMXXD54": "Vanguard S&P 500 UCITS ETF (USD) Accumulating",
            "LU1135865084": "Amundi Core S&P 500 Swap UCITS ETF Acc",
            "IE00B3YCGJ38": "Invesco S&P 500 UCITS ETF Acc",
        }
    ),
    Topic.EUROPE: _countries({"LU0908500753": "Amundi Core Stoxx Europe 600 UCITS ETF Acc"}),
    Topic.FRANCE: _country(
        {
            "FR0013380607": "Amundi CAC 40 UCITS ETF Acc",
            "FR0007052782": "Amundi CAC 40 UCITS ETF Dist",
        }
    ),
    Topic.GERMANY: _country(
        {
            "LU0252633754": "Amundi DAX II UCITS ETF Acc",
            "FR0010655712": "Amundi DAX UCITS ETF",
        }
    ),
    Topic.UNITED_KINGDOM: _country(
        {
            "LU1650492173": "Amundi Core FTSE 100 Swap UCITS ETF Acc",
            "IE00B42TW061": "HSBC FTSE 100 UCITS ETF",
        }
    ),
    Topic.CANADA: _country(
        {
            "LU0950672807": "UBS MSCI Canada UCITS ETF CAD acc",
            "LU0446734872": "UBS MSCI Canada UCITS ETF CAD dis",
        }
    ),
    Topic.JAPAN: _country(
        {
            "LU1781541252": "Amundi Core MSCI Japan UCITS ETF Acc",
            "LU0950671825": "UBS Core MSCI Japan UCITS ETF JPY acc",
        }
    ),
    Topic.CHINA: _country(
        {
            "LU1841731745": "Amundi MSCI China UCITS ETF Acc",
            "IE00B44T3H88": "HSBC MSCI China UCITS ETF",
        }
    ),
    Topic.INDIA: _country(
        {
            "FR0010361683": "Amundi MSCI India Swap UCITS ETF EUR Acc",
            "LU1681043086": "Amundi MSCI India Swap II UCITS ETF EUR Acc",
        }
    ),
    Topic.KOREA: _country({"LU1900066975": "Amundi MSCI Korea UCITS ETF Acc"}),
    Topic.TAIWAN: _country({"IE00B3S1J086": "HSBC MSCI Taiwan Capped UCITS ETF"}),
    Topic.BRAZIL: _country({"LU1900066207": "Amundi MSCI Brazil UCITS ETF Acc"}),
    Topic.EMERGING: _countries(
        {
            "LU1681045370": "Amundi MSCI Emerging Markets Swap UCITS ETF EUR Acc",
            "LU1437017350": "Amundi Core MSCI Emerging Markets UCITS ETF Acc",
        }
    ),
    Topic.EURO_BONDS: _bonds(
        {
            "LU1287023185": "Amundi Euro Government Bond 7-10Y UCITS ETF Acc",
            "LU1287023268": "Amundi Euro Government Bond 15+Y UCITS ETF Acc",
        },
        "LU1287023268",
    ),
    Topic.AMERICAN_BONDS: _bonds(
        {
            "LU1407887915": "Amundi US Treasury Bond 7-10Y UCITS ETF Acc",
            "LU1407890620": "Amundi US Treasury Bond Long Dated UCITS ETF Dist",
        },
        "LU1407890620",
    ),
    Topic.EURO: _currency("EUR"),
    Topic.DOLLAR: _currency("USD"),
    Topic.POUND: _currency("GBP"),
    Topic.SWISS_FRANC: _currency("CHF"),
    Topic.YEN: _currency("JPY"),
    Topic.YUAN: _currency("CNY"),
    Topic.RUPEE: _currency("INR"),
    Topic.CANADIAN_DOLLAR: _currency("CAD"),
    Topic.AUSTRALIAN_DOLLAR: _currency("AUD"),
    Topic.NORWEGIAN_KRONE: _currency("NOK"),
    Topic.REAL: _currency("BRL"),
    Topic.RAND: _currency("ZAR"),
}
