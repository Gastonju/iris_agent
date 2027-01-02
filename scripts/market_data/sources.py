"""Sources des données : qui les donne, avec quel droit de les redistribuer, et quel genre de prix.

`DATA_LICENSES.md` cite les phrases qui fondent chaque droit, et les questions encore ouvertes. Une
licence incertaine, ou relue il y a trop longtemps, bloque la publication de sa source.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from modules.portfolio.entities.daily_price import PriceKind
from scripts.market_data import (
    ecb_rates,
    euronext_prices,
    european_startups,
    french_accounts,
    futures_positions,
    gas_storage,
    gdelt,
    listed_securities,
    living_costs,
    oil_storage,
    sec,
    sparcero_accounts,
    sparcero_etfs,
    sparcero_prices,
    state_rates,
    taiwan_sales,
)

# Des conditions changent sans prévenir : au-delà, il faut les relire avant de publier du neuf.
LICENCE_MAX_AGE_DAYS = 180
# Passé cet âge, la source n'est plus publiée : le compte rendu l'annonce avant.
_LICENCE_WARNING_DAYS = 30

_SEC = "U.S. Securities and Exchange Commission"
_REPOSITORY = "https://github.com/Gastonju/iris_agent"
_SEC_REUSE = "https://www.sec.gov/about/webmaster-frequently-asked-questions"


class Licence(StrEnum):
    """Droit de redistribuer, d'après le texte du fournisseur lui-même."""

    # Permis par écrit, sans limite trouvée, même dans une offre payante.
    VERIFIED = "verified"
    # Permis par écrit, mais seulement si personne ne paie, ou avec une question encore ouverte.
    RESTRICTED = "restricted"
    # Aucun texte trouvé, ou des textes qui se contredisent : rien n'est publié.
    UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class Source:
    """Origine d'une famille de fichiers.

    Attributes:
        name: Nom court, celui du manifeste et du compte rendu.
        provider: Organisme qui donne les données.
        page: Page publique qui les présente.
        licence: Droit de les redistribuer.
        evidence: Page du fournisseur où ce droit est écrit, pour ces données-là.
        checked: Jour où cette page a été relue, pour cette source.
        attribution: Mention à afficher avec les données, avec `{year}` pour l'année en cours.
        price_kind: Genre de prix, pour une source de prix.
        caveat: Ce que ces données ne sont pas, à afficher avec elles.
    """

    name: str
    provider: str
    page: str
    licence: Licence
    evidence: str
    checked: date
    attribution: str
    price_kind: PriceKind | None = None
    caveat: str = ""

    @property
    def free_use_only(self) -> bool:
        """Vrai si personne ne doit payer pour y accéder, même indirectement."""
        return self.licence is not Licence.VERIFIED

    def refusal(self, today: date, max_age_days: int) -> str:
        """Ce qui interdit de publier cette source ce jour-là, vide si rien ne l'interdit.

        Args:
            today: Jour de la publication.
            max_age_days: Âge au-delà duquel une licence est à relire.
        """
        if self.licence is Licence.UNCERTAIN:
            return "droit de redistribuer non confirmé"
        age = (today - self.checked).days
        return f"licence relue il y a {age} jours, à refaire" if age > max_age_days else ""

    def days_left(self, today: date, max_age_days: int) -> int:
        """Jours pendant lesquels cette source reste publiable sans relire sa licence.

        Args:
            today: Jour en cours.
            max_age_days: Âge au-delà duquel une licence est à relire.
        """
        return max_age_days - (today - self.checked).days

    def notice(self, year: str) -> str:
        """Mention à afficher cette année-là."""
        return self.attribution.format(year=year)


EURONEXT_PRICES = Source(
    "euronext_prices",
    "Euronext N.V.",
    "https://marketdata.euronext.com/data-reporting-service",
    Licence.RESTRICTED,
    "https://www.euronext.com/sites/default/files/stld/terms_and_conditions_for_delayed_data.pdf",
    date(2026, 12, 26),
    euronext_prices.NOTICE,
    price_kind=PriceKind.LAST_TRADE,
)
SPARCERO_PRICES = Source(
    "sparcero_prices",
    "Sparcero",
    "https://sparcero.com/documentation/mifid-ii-api/",
    Licence.RESTRICTED,
    "https://sparcero.com/documentation/mifid-ii-api/#licence",
    date(2026, 12, 26),
    sparcero_prices.NOTICE,
    price_kind=PriceKind.DELAYED_CLOSE,
)
# Le catalogue de la SEC range ces fichiers dans les données publiques ouvertes.
SEC_REFERENCE_PRICES = Source(
    "sec_reference_prices",
    _SEC,
    "https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data",
    Licence.VERIFIED,
    "https://www.sec.gov/data.json",
    date(2026, 12, 26),
    sec.NOTICE,
    price_kind=PriceKind.SEC_REFERENCE,
    caveat="SEC Fails-to-Deliver prices are a sparse reference dataset,"
    " not a complete daily price history.",
)
SEC_ACCOUNTS = Source(
    "sec_accounts",
    _SEC,
    "https://www.sec.gov/search-filings/edgar-application-programming-interfaces",
    Licence.VERIFIED,
    _SEC_REUSE,
    date(2026, 12, 26),
    sec.NOTICE,
)
SEC_COMPANIES = Source(
    "sec_companies",
    _SEC,
    "https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets",
    Licence.VERIFIED,
    "https://www.sec.gov/data.json",
    date(2026, 12, 26),
    sec.NOTICE,
)
# La SEC dit ce contenu libre de réutilisation, mais le texte est écrit par la société, et le
# catalogue de la SEC ne tranche pas pour ces formulaires.
SEC_RELEASES = Source(
    "sec_releases",
    _SEC,
    "https://www.sec.gov/search-filings",
    Licence.RESTRICTED,
    _SEC_REUSE,
    date(2026, 12, 26),
    sec.NOTICE,
)
FRENCH_ACCOUNTS = Source(
    "french_accounts",
    "Direction de l'information légale et administrative (DILA)",
    "https://www.info-financiere.gouv.fr",
    Licence.VERIFIED,
    "https://www.info-financiere.gouv.fr/pages/mentions-legales/",
    date(2026, 12, 26),
    french_accounts.NOTICE,
)
# Affichage permis à une personne seule, pour un petit projet, avec la mention : rien de payant.
SPARCERO_ACCOUNTS = Source(
    "sparcero_accounts",
    "Sparcero",
    "https://sparcero.com/documentation/company-fundamentals/",
    Licence.RESTRICTED,
    "https://sparcero.com/terms-and-conditions/",
    date(2026, 12, 26),
    sparcero_accounts.NOTICE,
    caveat="Company fundamentals are as first reported and are not restated.",
)
SPARCERO_ETFS = Source(
    "sparcero_etfs",
    "Sparcero",
    "https://sparcero.com/documentation/etf-details/",
    Licence.RESTRICTED,
    "https://sparcero.com/terms-and-conditions/",
    date(2026, 12, 26),
    sparcero_etfs.NOTICE,
    caveat="ETF fees may be incomplete or out of date. Check the fund's own documents.",
)
ECB_RATES = Source(
    "ecb_rates",
    "European Central Bank",
    "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/"
    "html/index.en.html",
    Licence.VERIFIED,
    "https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/"
    "html/usage_policy.en.html",
    date(2026, 12, 27),
    ecb_rates.NOTICE,
)
# Reproduire ce registre est permis en citant la source, sauf les droits d'autrui : ceux qui portent
# sur les codes américains, contenus dans leur code ISIN, restent une question ouverte.
ESMA_SECURITIES = Source(
    "esma_securities",
    "European Securities and Markets Authority (ESMA)",
    "https://registers.esma.europa.eu/publication/searchRegister?core=esma_registers_firds",
    Licence.RESTRICTED,
    "https://registers.esma.europa.eu/publication/legalNoticePage",
    date(2026, 12, 26),
    listed_securities.NOTICE,
)
# Sans l'une de ces sources, aucune idée n'est cherchée.
IDEA_INPUTS = (
    EURONEXT_PRICES,
    SPARCERO_PRICES,
    SEC_REFERENCE_PRICES,
    SEC_ACCOUNTS,
    SEC_COMPANIES,
    SEC_RELEASES,
)
# Sans l'une de celles-ci, les idées ne sont cherchées qu'aux États-Unis.
WORLD_IDEA_INPUTS = (SPARCERO_ACCOUNTS, ECB_RATES, FRENCH_ACCOUNTS)
# Les idées sont calculées avec ces sources : elles gardent les conditions de la plus stricte, et
# sont à relire en même temps que la plus ancienne.
_ALL_IDEA_INPUTS = IDEA_INPUTS + WORLD_IDEA_INPUTS
_FREEST_FIRST = tuple(Licence)
IDEAS = Source(
    "ideas",
    "Iris",
    f"{_REPOSITORY}/blob/master/modules/portfolio/use_cases/find_ideas.py",
    max((source.licence for source in _ALL_IDEA_INPUTS), key=_FREEST_FIRST.index),
    f"{_REPOSITORY}/blob/master/DATA_LICENSES.md",
    min(source.checked for source in _ALL_IDEA_INPUTS),
    "Ideas computed by Iris. Not investment advice.",
    caveat="The same list for everyone. The absence of a visible reason for a fall does not mean"
    " that there is none.",
)
# Sans les frais, les tendances sortent quand même : la page dit alors qu'ils sont à vérifier.
TREND_INPUTS = (EURONEXT_PRICES, SPARCERO_PRICES, ECB_RATES, SPARCERO_ETFS)
TRENDS = Source(
    "trends",
    "Iris",
    f"{_REPOSITORY}/blob/master/modules/portfolio/use_cases/measure_trends.py",
    max((source.licence for source in TREND_INPUTS), key=_FREEST_FIRST.index),
    f"{_REPOSITORY}/blob/master/DATA_LICENSES.md",
    min(source.checked for source in TREND_INPUTS),
    "Trends computed by Iris. Not investment advice.",
    caveat="The same list for everyone. Two prices that move together do not explain each other,"
    " and the link can disappear.",
)
# GDELT permet tout usage, mais les titres restent à leurs journaux : peu sont montrés, chacun avec
# le lien vers son article.
PRESS = Source(
    "press",
    "The GDELT Project",
    "https://www.gdeltproject.org/data.html",
    Licence.RESTRICTED,
    "https://www.gdeltproject.org/about.html",
    date(2026, 12, 26),
    gdelt.NOTICE,
    caveat="Titles belong to their publishers. Iris counts them and links to a few articles, whose"
    " text it does not read. Counts come from a sample of English-language titles.",
)
# Sans cours, la presse sort quand même : les hypothèses y sont alors sans mesure.
NEWS_INPUTS = (PRESS, EURONEXT_PRICES, SPARCERO_PRICES, ECB_RATES)
NEWS = Source(
    "news",
    "Iris",
    f"{_REPOSITORY}/blob/master/modules/portfolio/use_cases/measure_attention.py",
    max((source.licence for source in NEWS_INPUTS), key=_FREEST_FIRST.index),
    f"{_REPOSITORY}/blob/master/DATA_LICENSES.md",
    min(source.checked for source in NEWS_INPUTS),
    "Press attention computed by Iris. Not investment advice.",
    caveat="What people talk about is not what is worth buying. Expected effects are hypotheses,"
    " the same for everyone.",
)
# Mêmes conditions que ses taux de change.
ECB_YIELDS = Source(
    "ecb_yields",
    "European Central Bank",
    "https://data.ecb.europa.eu/data/datasets/YC",
    Licence.VERIFIED,
    ECB_RATES.evidence,
    date(2026, 12, 27),
    state_rates.ECB_NOTICE,
)
# Le catalogue du gouvernement américain range ces taux dans le domaine public ; le site du Trésor
# lui-même n'en dit rien.
US_TREASURY = Source(
    "us_treasury",
    "U.S. Department of the Treasury",
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "TextView?type=daily_treasury_yield_curve",
    Licence.RESTRICTED,
    "https://catalog.data.gov/dataset/interest-rate-statistics-daily-treasury-yield-curve-rates",
    date(2026, 12, 26),
    state_rates.TREASURY_NOTICE,
)
EUROSTAT = Source(
    "eurostat",
    "Eurostat",
    "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table",
    Licence.VERIFIED,
    "https://ec.europa.eu/eurostat/help/copyright-notice",
    date(2026, 12, 26),
    living_costs.EUROSTAT_NOTICE,
)
# Le BLS et l'EIA disent leurs chiffres dans le domaine public, mais sur des pages qui refusent les
# programmes : ce texte a été lu par un moteur de recherche, et reste à relire à la source.
BLS = Source(
    "bls",
    "U.S. Bureau of Labor Statistics",
    "https://www.bls.gov/cpi/",
    Licence.RESTRICTED,
    "https://www.bls.gov/bls/linksite.htm",
    date(2026, 12, 26),
    living_costs.BLS_NOTICE,
)
WORLD_BANK = Source(
    "world_bank",
    "The World Bank",
    "https://datatopics.worldbank.org/world-development-indicators/",
    Licence.VERIFIED,
    "https://datacatalog.worldbank.org/public-licenses",
    date(2026, 12, 26),
    living_costs.WORLD_BANK_NOTICE,
)
CFTC = Source(
    "cftc",
    "U.S. Commodity Futures Trading Commission",
    "https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm",
    Licence.VERIFIED,
    "https://www.cftc.gov/WebPolicy/index.htm",
    date(2026, 12, 26),
    futures_positions.NOTICE,
)
EIA = Source(
    "eia",
    "U.S. Energy Information Administration",
    "https://ir.eia.gov/ngs/ngs.html",
    Licence.RESTRICTED,
    "https://www.eia.gov/about/copyrights_reuse.php",
    date(2026, 12, 26),
    gas_storage.NOTICE,
)
# À part du gaz : un fichier en panne ne doit pas emporter l'autre.
EIA_OIL = Source(
    "eia_oil",
    EIA.provider,
    "https://www.eia.gov/petroleum/supply/weekly/",
    Licence.RESTRICTED,
    EIA.evidence,
    date(2026, 12, 28),
    oil_storage.NOTICE,
)
# Gardées sans être montrées : l'application n'en lit rien. La fiche de la seconde bourse, avec le
# même droit, est la 56510. Question ouverte : les deux sites n'acceptent un programme que par une
# « méthode acceptée », qu'ils ne nomment pas.
TAIWAN_SALES = Source(
    "taiwan_sales",
    "Securities and Futures Bureau, Financial Supervisory Commission (Taiwan)",
    "https://mopsfin.twse.com.tw/",
    Licence.RESTRICTED,
    "https://data.gov.tw/dataset/18420",
    date(2027, 1, 2),
    taiwan_sales.NOTICE,
    caveat="Monthly sales are reported by the companies themselves, in thousands of New Taiwan"
    " dollars, and can be corrected later.",
)
ECONOMY_INPUTS = (ECB_YIELDS, US_TREASURY, EUROSTAT, BLS, WORLD_BANK, CFTC, EIA, EIA_OIL)
ECONOMY = Source(
    "economy",
    "Iris",
    f"{_REPOSITORY}/blob/master/scripts/market_data/economy.py",
    max((source.licence for source in ECONOMY_INPUTS), key=_FREEST_FIRST.index),
    f"{_REPOSITORY}/blob/master/DATA_LICENSES.md",
    min(source.checked for source in ECONOMY_INPUTS),
    "Economic figures gathered by Iris from official sources. Not investment advice.",
    caveat="Official figures are often revised after their first release.",
)
HISTORY_INPUTS = (SPARCERO_PRICES, EURONEXT_PRICES, SEC_REFERENCE_PRICES)
HISTORIES = Source(
    "histories",
    "Iris",
    f"{_REPOSITORY}/blob/master/scripts/market_data/histories.py",
    max((source.licence for source in HISTORY_INPUTS), key=_FREEST_FIRST.index),
    f"{_REPOSITORY}/blob/master/DATA_LICENSES.md",
    min(source.checked for source in HISTORY_INPUTS),
    "Weekly closing prices gathered by Iris from delayed market data.",
    caveat="Prices in euros on six European venues, without dividends. Splits are corrected only"
    " when proven.",
)
# Les comptes par métier gardent la licence de la SEC. Le répertoire, lui, contient des cours. Les
# comptes français n'y sont pas : une nuit sans eux, ceux de la veille suffisent.
DIRECTORY_INPUTS = (
    SEC_ACCOUNTS,
    EURONEXT_PRICES,
    SPARCERO_PRICES,
    SEC_REFERENCE_PRICES,
    SEC_COMPANIES,
    ECB_RATES,
    ESMA_SECURITIES,
    HISTORIES,
)
COMPANY_DIRECTORY = Source(
    "company_directory",
    "Iris",
    f"{_REPOSITORY}/blob/master/scripts/market_data/company_files.py",
    max((source.licence for source in DIRECTORY_INPUTS), key=_FREEST_FIRST.index),
    f"{_REPOSITORY}/blob/master/DATA_LICENSES.md",
    min(source.checked for source in DIRECTORY_INPUTS),
    "Company directory gathered by Iris. Not investment advice.",
    caveat="Prices are delayed closing prices in euros on European venues, not the prices of the"
    " company's home market.",
)
SEC_REGISTERS = Source(
    "sec_registers",
    _SEC,
    "https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data",
    Licence.VERIFIED,
    _SEC_REUSE,
    date(2026, 12, 26),
    sec.NOTICE,
)
# Le catalogue de la SEC range ces fichiers dans les données publiques ouvertes.
SEC_RAISES = Source(
    "sec_raises",
    _SEC,
    "https://www.sec.gov/data-research/sec-markets-data/form-d-data-sets",
    Licence.VERIFIED,
    "https://www.sec.gov/data.json",
    date(2026, 12, 26),
    sec.NOTICE,
    caveat="Form D notices are written by the companies themselves. The SEC does not check them.",
)
SEC_FUNDS = Source(
    "sec_funds",
    _SEC,
    "https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets",
    Licence.VERIFIED,
    _SEC_REUSE,
    date(2026, 12, 27),
    sec.NOTICE,
    caveat="Holdings of American funds that follow the same index as many European ones, or a close"
    " one. The holdings of a European fund may differ.",
)
SEC_INSIDERS = Source(
    "sec_insiders",
    _SEC,
    "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets",
    Licence.VERIFIED,
    _SEC_REUSE,
    date(2026, 12, 27),
    sec.NOTICE,
    caveat="Purchases and sales are reported by the insiders themselves. The SEC does not check"
    " them.",
)
SEC_HOLDERS = Source(
    "sec_holders",
    _SEC,
    "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets",
    Licence.VERIFIED,
    _SEC_REUSE,
    date(2026, 12, 27),
    sec.NOTICE,
    caveat="Holdings are reported by the managers themselves, up to 45 days after the end of each"
    " quarter. The SEC does not guarantee their accuracy.",
)
# Les idées ne l'attendent pas : sans elle, leur carte dit que ces déclarations n'ont pas été lues.
SEC_EVENTS = Source(
    "sec_events",
    _SEC,
    "https://www.sec.gov/search-filings/edgar-application-programming-interfaces",
    Licence.VERIFIED,
    _SEC_REUSE,
    date(2026, 12, 30),
    sec.NOTICE,
    caveat="Only the item numbers of the filings are read, not their text.",
)
INDEX_FUND_INPUTS = (ESMA_SECURITIES, HISTORIES, ECB_RATES, SEC_FUNDS, COMPANY_DIRECTORY)
INDEX_FUNDS = Source(
    "index_funds",
    "Iris",
    f"{_REPOSITORY}/blob/master/scripts/market_data/index_funds.py",
    max((source.licence for source in INDEX_FUND_INPUTS), key=_FREEST_FIRST.index),
    f"{_REPOSITORY}/blob/master/DATA_LICENSES.md",
    min(source.checked for source in INDEX_FUND_INPUTS),
    "Index funds compared by Iris from delayed market data. Not investment advice.",
    caveat="Gaps between funds are measured on weekly prices, with a margin of error. They are not"
    " the fees published by the funds.",
)
# Les faits sont libres de réutilisation. Le titre et la description des projets restent aux
# sociétés : ils ne sont ni gardés, ni publiés.
CORDIS = Source(
    "cordis",
    "Publications Office of the European Union",
    "https://data.europa.eu/data/datasets/"
    "cordis-eu-research-projects-under-horizon-europe-2021-2027",
    Licence.RESTRICTED,
    "https://cordis.europa.eu/about/legal",
    date(2026, 12, 26),
    european_startups.NOTICE,
)
YOUNG_INPUTS = (SEC_REGISTERS, SEC_RAISES, CORDIS)
YOUNG_COMPANIES = Source(
    "young_companies",
    "Iris",
    f"{_REPOSITORY}/blob/master/scripts/market_data/young_companies.py",
    max((source.licence for source in (*YOUNG_INPUTS, COMPANY_DIRECTORY)), key=_FREEST_FIRST.index),
    f"{_REPOSITORY}/blob/master/DATA_LICENSES.md",
    min(source.checked for source in (*YOUNG_INPUTS, COMPANY_DIRECTORY)),
    "Young companies gathered by Iris from official documents. Not investment advice.",
    caveat="Companies that are not listed cannot be bought on a stock exchange. Raising money is"
    " no proof of success.",
)
SOURCES = (
    EURONEXT_PRICES,
    SPARCERO_PRICES,
    SEC_REFERENCE_PRICES,
    SEC_ACCOUNTS,
    SEC_COMPANIES,
    SEC_RELEASES,
    FRENCH_ACCOUNTS,
    SPARCERO_ACCOUNTS,
    ECB_RATES,
    ESMA_SECURITIES,
    SEC_EVENTS,
    IDEAS,
    SPARCERO_ETFS,
    TRENDS,
    PRESS,
    NEWS,
    *ECONOMY_INPUTS,
    ECONOMY,
    TAIWAN_SALES,
    HISTORIES,
    SEC_FUNDS,
    COMPANY_DIRECTORY,
    INDEX_FUNDS,
    SEC_INSIDERS,
    SEC_HOLDERS,
    *YOUNG_INPUTS,
    YOUNG_COMPANIES,
)


def licences_to_read_soon(today: date, max_age_days: int) -> dict[str, int]:
    """Jours qui restent aux licences bientôt à relire, par nom de source.

    Args:
        today: Jour en cours.
        max_age_days: Âge au-delà duquel une licence est à relire.
    """
    left = {source.name: source.days_left(today, max_age_days) for source in SOURCES}
    return {name: days for name, days in left.items() if 0 <= days <= _LICENCE_WARNING_DAYS}
