"""Une tendance : ce qu'a fait un prix, ce qui bouge vraiment avec lui, et ce qui la contredit."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from modules.portfolio.entities.currency import Currency

# Durée de l'évolution « sur un mois ».
MONTH = timedelta(days=30)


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
    # Celui des États-Unis. Le gaz voyage mal : son prix ne suit pas celui de l'Europe.
    GAS = "gas"
    EUROPEAN_GAS = "european_gas"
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
    # Une raison ajoutée depuis, que cet Iris ne sait pas dire. Jamais publiée.
    NEEDS_UPDATE = "needs_update"

    @classmethod
    def _missing_(cls, _value: object) -> Caveat:
        # La taire ferait paraître la tendance plus sûre qu'elle ne l'est.
        return cls.NEEDS_UPDATE


class KnownLink(StrEnum):
    """Liens qu'on lit partout. La liste est fixe : un lien qui déçoit n'en disparaît pas."""

    OIL_AND_CANADIAN_DOLLAR = "oil_and_canadian_dollar"
    OIL_AND_NORWEGIAN_KRONE = "oil_and_norwegian_krone"
    COPPER_AND_AUSTRALIAN_DOLLAR = "copper_and_australian_dollar"
    COPPER_AND_CHINA = "copper_and_china"
    GOLD_AND_AMERICAN_BONDS = "gold_and_american_bonds"
    DOLLAR_AND_EMERGING = "dollar_and_emerging"
    REAL_ESTATE_AND_BONDS = "real_estate_and_bonds"
    BANKS_AND_BONDS = "banks_and_bonds"
    CHIPS_AND_INTELLIGENCE = "chips_and_intelligence"
    INTELLIGENCE_AND_GRIDS = "intelligence_and_grids"
    INTELLIGENCE_AND_URANIUM = "intelligence_and_uranium"
    OIL_AND_ENERGY = "oil_and_energy"


class LinkState(StrEnum):
    """Ce que l'année écoulée en dit."""

    HOLDS = "holds"
    ONE_CURRENCY = "one_currency"
    BROKEN = "broken"
    RECENT = "recent"
    WEAK = "weak"
    ABSENT = "absent"
    OPPOSITE = "opposite"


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
class LinkCheck:
    """Un lien connu, mesuré de plusieurs façons.

    Toutes les forces vont de -1 à 1, une fois retirés les mouvements de toute la bourse. Elles
    sont positives quand les deux prix vont dans le même sens.

    Attributes:
        link: Lequel.
        first: Un sujet.
        second: L'autre.
        is_same_way: Vrai si on dit qu'ils montent ensemble, faux si on dit qu'ils s'opposent.
        state: Ce qu'il faut en retenir.
        strength: Sa force sur un an.
        low: Le plus bas que la vraie force pourrait être, dans 95 cas sur 100.
        high: Le plus haut.
        by_rank: La même force, sans que quelques journées extrêmes puissent la fausser.
        half_year: Sa force sur les six derniers mois.
        quarter: Sur les trois derniers mois.
        before: Dans la première moitié de l'année.
        elsewhere: Sur un an, dans une autre devise. `None` si un des deux sujets y manque.
        steps: Nombre de périodes de trois jours comparées.
        ahead: Le sujet dont les mouvements ont annoncé ceux de l'autre, vérifié sur une période
            qui n'a pas servi à le trouver. `None` presque toujours.
    """

    link: KnownLink
    first: Topic
    second: Topic
    is_same_way: bool
    state: LinkState
    strength: float
    low: float
    high: float
    by_rank: float
    half_year: float
    quarter: float
    before: float
    elsewhere: float | None
    steps: int
    ahead: Topic | None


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
    caveats: tuple[Caveat, ...]
    products: tuple[Product, ...]


@dataclass(frozen=True)
class TrendBook:
    """Toutes les tendances, dans une devise.

    Attributes:
        prices_until: Dernier jour de cours connu.
        world: Évolution du fonds Monde, qui sert de comparaison.
        unrest: Taille de ses mouvements des trois derniers mois, comparée à celle de l'année :
            2 s'il bouge deux fois plus que d'habitude.
        trends: Les sujets mesurés.
        checks: Les liens qu'on lit partout, vérifiés.
        other_currency: Devise où ces liens sont mesurés une deuxième fois.
    """

    prices_until: date
    world: Gains
    unrest: float
    trends: tuple[Trend, ...]
    checks: tuple[LinkCheck, ...]
    other_currency: Currency

    @property
    def month_start(self) -> date:
        """Premier jour du mois mesuré."""
        return self.prices_until - MONTH
