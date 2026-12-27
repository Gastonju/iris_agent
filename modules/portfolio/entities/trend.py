"""Une tendance : ce qu'a fait un prix, ce qui bouge vraiment avec lui, et ce qui la contredit."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class TrendKind(StrEnum):
    """Famille d'un sujet."""

    RAW_MATERIAL = "raw_material"
    SECTOR = "sector"
    COUNTRY = "country"
    BOND = "bond"
    CURRENCY = "currency"


class Topic(StrEnum):
    """Ce qu'Iris suit. La liste est fixe : un sujet qui déçoit n'en disparaît pas."""

    OIL = "oil"
    GAS = "gas"
    GOLD = "gold"
    SILVER = "silver"
    PLATINUM = "platinum"
    COPPER = "copper"
    AGRICULTURE = "agriculture"

    ENERGY = "energy"
    GOLD_MINERS = "gold_miners"
    RARE_EARTHS = "rare_earths"
    URANIUM = "uranium"
    CLEAN_ENERGY = "clean_energy"
    POWER_GRIDS = "power_grids"
    BATTERIES = "batteries"
    SEMICONDUCTORS = "semiconductors"
    ARTIFICIAL_INTELLIGENCE = "artificial_intelligence"
    ROBOTICS = "robotics"
    CYBERSECURITY = "cybersecurity"
    QUANTUM = "quantum"
    SPACE = "space"
    DEFENCE = "defence"
    HEALTH = "health"
    BIOTECH = "biotech"
    BANKS = "banks"
    WATER = "water"
    LUXURY = "luxury"
    REAL_ESTATE = "real_estate"

    UNITED_STATES = "united_states"
    EUROPE = "europe"
    FRANCE = "france"
    GERMANY = "germany"
    UNITED_KINGDOM = "united_kingdom"
    CANADA = "canada"
    JAPAN = "japan"
    CHINA = "china"
    INDIA = "india"
    KOREA = "korea"
    TAIWAN = "taiwan"
    BRAZIL = "brazil"
    EMERGING = "emerging"

    EURO_BONDS = "euro_bonds"
    AMERICAN_BONDS = "american_bonds"

    EURO = "euro"
    DOLLAR = "dollar"
    POUND = "pound"
    SWISS_FRANC = "swiss_franc"
    YEN = "yen"
    YUAN = "yuan"
    RUPEE = "rupee"
    CANADIAN_DOLLAR = "canadian_dollar"
    AUSTRALIAN_DOLLAR = "australian_dollar"
    NORWEGIAN_KRONE = "norwegian_krone"
    REAL = "real"
    RAND = "rand"


class Caveat(StrEnum):
    """Raison de se méfier. Les quatre premières se mesurent, les autres tiennent au sujet."""

    ALREADY_UP = "already_up"
    TURNED = "turned"
    BEHIND_WORLD = "behind_world"
    SHAKY = "shaky"

    CONTRACTS = "contracts"
    NO_INCOME = "no_income"
    FASHION = "fashion"
    ONE_SECTOR = "one_sector"
    ONE_COUNTRY = "one_country"
    MANY_COUNTRIES = "many_countries"
    RATES = "rates"
    NOT_A_PLACEMENT = "not_a_placement"


@dataclass(frozen=True)
class Gains:
    """Évolution d'un prix, sans les dividendes : 0,1 pour une hausse de 10 %.

    `None` quand le cours de départ manque.
    """

    month: float | None
    half_year: float | None
    year: float | None


@dataclass(frozen=True)
class Link:
    """Un autre sujet qui bouge avec celui-ci.

    Attributes:
        topic: L'autre sujet.
        strength: 1 s'ils montent toujours ensemble, -1 si l'un monte toujours quand l'autre
            baisse, 0 sans lien. Les mouvements de toute la bourse sont retirés.
    """

    topic: Topic
    strength: float


@dataclass(frozen=True)
class Product:
    """Un ETF, ou un produit coté qui suit une matière première.

    Attributes:
        isin: Son code.
        name: Son nom.
        fee: Ses frais par an, en part du montant : 0,0049 pour 0,49 %. `None` s'ils ne sont pas
            connus.
    """

    isin: str
    name: str
    fee: float | None


@dataclass(frozen=True)
class Trend:
    """Un sujet, mesuré dans une devise.

    Attributes:
        topic: Le sujet.
        kind: Sa famille.
        price_day: Jour du dernier prix.
        measured_with: Code du produit dont le prix est suivi, vide pour une devise.
        gains: Évolution de ce prix.
        fall: Écart avec son plus haut des six derniers mois : -0,2 pour 20 % de moins.
        shake: Taille de ses mouvements, comparée à celle du fonds Monde : 2 s'il bouge deux fois
            plus.
        links: Sujets qui bougent vraiment avec lui, le lien le plus fort en premier.
        absent_links: Liens dont on parle souvent, mais que l'année écoulée ne montre pas.
        caveats: Ce qui contredit l'idée d'en acheter, le plus fort en premier. Jamais vide.
        products: Ce qui permet de l'acheter en bourse, le moins cher en premier.
    """

    topic: Topic
    kind: TrendKind
    price_day: date
    measured_with: str
    gains: Gains
    fall: float
    shake: float
    links: tuple[Link, ...]
    absent_links: tuple[Link, ...]
    caveats: tuple[Caveat, ...]
    products: tuple[Product, ...]


@dataclass(frozen=True)
class TrendBook:
    """Toutes les tendances, dans une devise.

    Attributes:
        prices_until: Dernier jour de cours connu.
        world: Évolution du fonds Monde, qui sert de comparaison.
        trends: Les sujets mesurés.
    """

    prices_until: date
    world: Gains
    trends: tuple[Trend, ...]
