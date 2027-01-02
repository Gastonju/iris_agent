"""Prépare les fichiers communs du Portfolio, les vérifie, et met de côté l'édition à publier.

Cours d'Euronext, comptes français, et pour les États-Unis : comptes par an et par trimestre,
prix de référence, divisions d'actions, métiers, cours frais en euros, annonces de résultats. Et,
avec tout cela et les sociétés du reste du monde, les idées à étudier et leur bilan. À part, les
tendances des matières premières, des secteurs, des pays et des devises, ce dont parle la presse,
les chiffres officiels de l'économie, les ventes mensuelles des sociétés de Taïwan, la liste des
titres échangés en Europe, leurs cours de chaque semaine, de quoi faire la fiche d'une société, ce
que ses dirigeants achètent et vendent, quels grands fonds la détiennent, et les jeunes sociétés à
surveiller.

Usage :
    python -m scripts.market_data dossier
    python -m scripts.market_data dossier --since 2026-10-01 --prices-since 2025-09-10

La seconde forme sert la première fois, pour rattraper l'historique. `dossier` peut contenir
l'édition en ligne, rapportée par `scripts.market_data.release` : elle est alors complétée. La
nouvelle édition va dans `dossier/release`. Variables d'environnement : `SEC_CONTACT`, l'adresse
e-mail que la SEC exige, et `SPARCERO_API_KEY`, la clé du compte gratuit qui donne les cours frais,
les comptes des sociétés hors des États-Unis et les frais des ETF.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import time
from collections.abc import Callable, Collection, Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from modules.portfolio.adapters.published_rates import write_rates
from modules.portfolio.entities.corporate_action import PriceJump
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.economy import EconomyBook
from modules.portfolio.entities.idea import Candidate, Listing
from modules.portfolio.entities.official_filing import OfficialFiling
from modules.portfolio.entities.trend import Caveat
from modules.portfolio.entities.young_company import PrivateCompany
from modules.portfolio.use_cases.find_splits import (
    SplitEvidence,
    confirmed_by_main_security,
    explain_jumps,
)
from scripts.market_data import (
    american_accounts,
    american_companies,
    american_events,
    american_prices,
    american_results,
    big_holders,
    company_files,
    datasets,
    ecb_rates,
    economy,
    euronext_prices,
    european_startups,
    french_accounts,
    fund_contents,
    futures_positions,
    gas_storage,
    histories,
    ideas,
    index_funds,
    insiders,
    listed_securities,
    living_costs,
    news,
    oil_storage,
    press,
    private_raises,
    sec,
    sources,
    sparcero_etfs,
    sparcero_prices,
    state_rates,
    stock_debuts,
    taiwan_sales,
    trends,
    web,
    world_companies,
    young_companies,
)
from scripts.market_data.american_prices import ReferencePrice
from scripts.market_data.manifest import (
    MANIFEST_FILE,
    NOTICE_FILE,
    QUALITY_FILE,
    ManifestError,
    generation_name,
    read_manifest,
    stage,
    write_manifest,
)
from scripts.market_data.publish import (
    only_valid,
    published_companies_day,
    published_missing_reports,
    published_result_days,
    published_securities_day,
    published_sources,
    read_json,
    write_accounts,
    write_american_companies,
    write_american_tickers,
    write_json,
    write_missing_reports,
    write_price_jumps,
    write_prices,
    write_quarters,
    write_reference_prices,
    write_releases,
    write_securities,
    write_share_kinds,
    write_taiwan_sales,
    write_text,
)
from scripts.market_data.run_report import (
    SourceReport,
    Status,
    as_table,
    overall_status,
    quality_report,
)
from scripts.market_data.sources import LICENCE_MAX_AGE_DAYS, Source, licences_to_read_soon
from scripts.market_data.web import DownloadError

logger = logging.getLogger(__name__)

RELEASE_DIRECTORY = "release"
# L'édition est publiable, mais il y manque quelque chose. Différent de 1 et 2, que Python donne
# à un programme qui plante ou à une commande mal écrite.
INCOMPLETE = 3

# Plus d'un jour : une nuit ratée se rattrape toute seule.
_CATCH_UP_DAYS = 10
# Des sociétés déposent leur rapport en retard, et l'État le met parfois en ligne plus tard encore.
_FRENCH_CATCH_UP_DAYS = 60
# Presque tous les rapports sortent au printemps : une fois par semaine, et la première nuit,
# l'année entière est revue. Ceux déjà lus ne sont pas téléchargés, ceux refusés le sont.
_FRENCH_YEAR_DAYS = 400
_SUNDAY = 6
# Une division se confirme avec le rapport trimestriel suivant, jusqu'à cinq mois après.
_REFERENCE_PRICES_DAYS = 170
# Un exercice et quatre mois pour le publier, le délai légal en France.
_OUTDATED_DAYS = 490
# GitHub n'écrit que pour une nuit en rouge : elle finit donc en rouge ces jours-là, et eux seuls.
_LICENCE_REMINDERS = {30, 14, 3}
_NO_CONTACT = "secret SEC_CONTACT absent"
_NO_KEY = "secret SPARCERO_API_KEY absent"
_NO_RATES = "taux de change absents"

_Companies = Mapping[int, tuple[str, ...]]
_Rates = Mapping[date, Mapping[str, float]]


class _Night:
    """Ce que partagent les lectures d'une nuit : dates, dossier et compte rendu de chacune."""

    def __init__(
        self,
        today: date,
        since: date,
        prices_since: date,
        directory: Path,
        licence_max_age: int = LICENCE_MAX_AGE_DAYS,
    ) -> None:
        self.today = today
        self.since = since
        self.prices_since = prices_since
        self.directory = directory
        self.licence_max_age = licence_max_age
        self.reports = {source.name: SourceReport() for source in sources.SOURCES}
        # Titres de New York dont la SEC ne donne pas l'ISIN : la recherche des idées le demande.
        self.without_isin: frozenset[str] = frozenset()

    def attempt(self, source: Source, update: Callable[[SourceReport], None]) -> None:
        """Lit une source : en panne ou illisible, elle n'empêche pas de lire les autres.

        Une source impossible à publier n'est pas lue. Une erreur imprévue, elle, arrête tout :
        rien n'est alors publié.
        """
        report = self.reports[source.name]
        try:
            if refusal := source.refusal(self.today, self.licence_max_age):
                raise ValueError(refusal)
            update(report)
        except (DownloadError, ValueError, csv.Error) as error:
            report.fail(str(error))
        for problem in report.problems:
            logger.error("%s : %s", source.name, problem)
        logger.info("%s : %s %s", source.name, report.status, report.summary()["coverage"])

    def absent(self, inputs: Iterable[Source]) -> str:
        """Noms de celles de ces sources qui n'ont rien donné cette nuit, vide s'il n'en manque pas.

        Args:
            inputs: Sources dont dépend un calcul.
        """
        lost = (Status.FAILED, Status.SKIPPED)
        return ", ".join(s.name for s in inputs if self.reports[s.name].status in lost)


def main() -> int:
    """Lance la tâche.

    Returns:
        0 si tout est à jour, `INCOMPLETE` si une source a manqué ou si des licences sont à relire
        bientôt, 1 s'il n'y a rien à publier.
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    started, clock = datetime.now(UTC), time.monotonic()
    today = started.date()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--since", type=date.fromisoformat, default=today - timedelta(_CATCH_UP_DAYS)
    )
    parser.add_argument("--prices-since", type=date.fromisoformat, help="défaut : comme --since")
    parser.add_argument(
        "--licence-max-age",
        type=int,
        default=LICENCE_MAX_AGE_DAYS,
        help="jours au-delà desquels une licence est à relire (défaut : %(default)s)",
    )
    options = parser.parse_args()
    directory = options.directory
    directory.mkdir(parents=True, exist_ok=True)
    # Un reste d'une autre préparation ne doit jamais passer pour l'édition de cette nuit.
    (directory / RELEASE_DIRECTORY / MANIFEST_FILE).unlink(missing_ok=True)
    night = _Night(
        today,
        options.since,
        options.prices_since or options.since,
        directory,
        options.licence_max_age,
    )
    night.attempt(sources.EURONEXT_PRICES, lambda report: _update_euronext(night, report))
    night.attempt(sources.FRENCH_ACCOUNTS, lambda report: _update_french_accounts(night, report))
    _update_america(night)
    rates = _read_rates(night)
    measured = _update_trends(night, rates)
    _update_economy(night)
    night.attempt(sources.TAIWAN_SALES, lambda report: _update_taiwan_sales(night, report))
    night.attempt(sources.ESMA_SECURITIES, lambda report: _update_securities(night, report))
    night.attempt(
        sources.HISTORIES,
        lambda report: histories.prepare_histories(_sparcero_key(), directory, today, report),
    )
    # Les actions étrangères se trouvent dans la liste des titres, et leur cours dans l'historique.
    _update_company_files(night, rates)
    # Le prix d'une idée est celui de sa fiche, et la presse suit les idées du jour.
    _update_ideas(night, rates)
    _update_news(night, measured)
    night.attempt(sources.SEC_INSIDERS, lambda report: _update_insiders(night, report))
    night.attempt(sources.SEC_HOLDERS, lambda report: _update_holders(night, report))
    night.attempt(sources.SEC_FUNDS, lambda report: _update_fund_contents(night, report))
    _update_index_funds(night)
    _update_young_companies(night)
    if overall_status(night.reports) is Status.FAILED:
        logger.error("Aucune source n'a répondu : rien à publier")
        return 1
    try:
        _prepare_release(night, generation_name(started), clock)
    except ManifestError as error:
        logger.error("Édition en ligne illisible, rien à publier : %s", error)
        return 1
    is_complete = overall_status(night.reports) is Status.SUCCESS
    left = licences_to_read_soon(today, night.licence_max_age).values()
    return 0 if is_complete and _LICENCE_REMINDERS.isdisjoint(left) else INCOMPLETE


def _prepare_release(night: _Night, generation: str, clock: float) -> None:
    """Vérifie tous les fichiers et prépare l'édition, manifeste en dernier.

    Raises:
        ManifestError: Le manifeste en ligne n'est pas lisible.
    """
    online = night.directory / MANIFEST_FILE
    previous = read_manifest(online) if online.exists() else None
    staged = night.directory / RELEASE_DIRECTORY
    entries = stage(
        night.directory, staged, generation, night.reports, previous, night.licence_max_age
    )
    size = sum(entry["bytes"] for entry in entries.values())
    quality = quality_report(generation, night.reports, web.usage(), time.monotonic() - clock, size)
    notices = dict.fromkeys(
        text
        for source in sources.SOURCES
        for text in (source.notice(str(night.today.year)), source.caveat)
        if text
    )
    documents = {
        "quality": write_text(
            night.directory / QUALITY_FILE,
            json.dumps(quality, ensure_ascii=False, indent=1) + "\n",
        ),
        "notice": write_text(
            night.directory / NOTICE_FILE,
            "\n\n".join(notices) + "\n",
        ),
    }
    write_manifest(staged, generation, entries, night.reports, previous, documents)
    soon = licences_to_read_soon(night.today, night.licence_max_age)
    table = as_table(night.reports) + _licence_warning(soon)
    logger.info("Édition %s, %d fichiers, %d octets\n%s", generation, len(entries), size, table)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as page:
            page.write(table)


def _licence_warning(soon: Mapping[str, int]) -> str:
    if not soon:
        return ""
    return (
        f"\n**À faire avant {min(soon.values())} jours** : relire les licences de "
        f"{', '.join(sorted(soon))}, puis changer leur date dans `sources.py` et "
        "`DATA_LICENSES.md`. Passé ce délai, ces fichiers ne seront plus mis à jour.\n"
    )


def _update_euronext(night: _Night, report: SourceReport) -> None:
    prices = euronext_prices.download_closing_prices(night.today, report)
    if not prices:
        raise ValueError("aucun cours")
    write_prices(prices, datasets.EURONEXT_PRICES, night.directory)


def _update_french_accounts(night: _Night, report: SourceReport) -> None:
    family = datasets.FRENCH_ACCOUNTS
    path = night.directory / family.file_name()
    whole_year = not path.exists() or night.today.weekday() == _SUNDAY
    days = _FRENCH_YEAR_DAYS if whole_year else _FRENCH_CATCH_UP_DAYS
    filings = french_accounts.list_filings(min(night.since, night.today - timedelta(days)))
    found = french_accounts.read_companies(filings, night.today, published_sources(path), report)
    write_accounts(only_valid(found, family, night.today, report), path)
    closings = [company["periods"][0]["end"] for company in read_json(path).values()]
    oldest = (night.today - timedelta(_OUTDATED_DAYS)).isoformat()
    report.measure(
        companies_published=len(closings), companies_outdated=sum(c < oldest for c in closings)
    )


def _update_america(night: _Night) -> None:
    """Lit la SEC, puis Sparcero, qui a besoin de la liste des titres donnée par la SEC."""
    contact = os.environ.get("SEC_CONTACT", "").strip()
    night.attempt(sources.SEC_COMPANIES, lambda report: _update_companies(night, contact, report))
    try:
        if not contact:
            raise ValueError(_NO_CONTACT)
        companies = sec.download_companies(contact)
    except (DownloadError, ValueError) as error:
        for source in (
            sources.SEC_ACCOUNTS,
            sources.SEC_REFERENCE_PRICES,
            sources.SEC_RELEASES,
        ):
            night.reports[source.name].fail(str(error))
        night.reports[sources.SPARCERO_PRICES.name].skip("liste des titres de la SEC absente")
        logger.error("SEC : %s", error)
        return
    evidence: dict[int, SplitEvidence] = {}
    codes: dict[str, str] = {}
    night.attempt(
        sources.SEC_ACCOUNTS,
        lambda report: _update_american_accounts(night, contact, companies, evidence, report),
    )
    night.attempt(
        sources.SEC_REFERENCE_PRICES,
        lambda report: _update_reference_prices(night, contact, companies, evidence, codes, report),
    )
    if codes:
        night.attempt(
            sources.SPARCERO_PRICES,
            lambda report: _update_fresh_prices(night, companies, codes, report),
        )
    else:
        night.reports[sources.SPARCERO_PRICES.name].skip("liste des titres de la SEC absente")
    night.attempt(
        sources.SEC_RELEASES,
        lambda report: _update_american_results(night, contact, companies, report),
    )


def _read_rates(night: _Night) -> _Rates:
    """Taux de change depuis les premiers cours connus, vides si leur source a manqué."""
    rates: dict[date, dict[str, float]] = {}

    def update(report: SourceReport) -> None:
        found = ecb_rates.download_rates(night.today, report)
        write_json(night.directory / datasets.EXCHANGE_RATES.file_name(), write_rates(found))
        rates.update({d: known for d, known in found.items() if d >= ecb_rates.FIRST_PRICES})

    night.attempt(sources.ECB_RATES, update)
    return rates


def _update_company_files(night: _Night, rates: _Rates) -> None:
    """Prépare les fiches des sociétés. S'il manque une source, celles d'hier restent en ligne."""
    if absent := night.absent(sources.DIRECTORY_INPUTS):
        night.reports[sources.COMPANY_DIRECTORY.name].skip(f"sources absentes : {absent}")
        return
    night.attempt(
        sources.COMPANY_DIRECTORY,
        lambda report: company_files.prepare_company_files(
            night.directory, night.today, report, rates
        ),
    )


def _update_ideas(night: _Night, rates: _Rates) -> None:
    """Cherche les idées du jour. Sans toutes ses sources, le tri d'hier reste en ligne."""
    if absent := night.absent(sources.IDEA_INPUTS):
        for source in (sources.SPARCERO_ACCOUNTS, sources.SEC_EVENTS, sources.IDEAS):
            night.reports[source.name].skip(f"sources absentes : {absent}")
        return
    # Présente : sans elle, aucune des sources de la SEC n'aurait répondu.
    contact = os.environ.get("SEC_CONTACT", "").strip()
    abroad: list[Candidate] = []
    new_york: dict[str, Listing] = {}
    if rates:
        night.attempt(
            sources.SPARCERO_ACCOUNTS,
            lambda report: abroad.extend(
                world_companies.read_candidates(
                    _sparcero_key(),
                    night.directory,
                    night.today,
                    report,
                    {day: known[Currency.DOLLAR] for day, known in rates.items()},
                    night.without_isin,
                    new_york,
                )
            ),
        )
    else:
        night.reports[sources.SPARCERO_ACCOUNTS.name].skip(_NO_RATES)

    def read_events(companies: Collection[str]) -> dict[str, tuple[OfficialFiling, ...]]:
        found: dict[str, tuple[OfficialFiling, ...]] = {}
        night.attempt(
            sources.SEC_EVENTS,
            lambda report: found.update(
                american_events.update_events(
                    contact, night.directory, night.today, companies, report
                )
            ),
        )
        return found

    night.attempt(
        sources.IDEAS,
        lambda report: ideas.prepare_ideas(
            night.directory, night.today, report, abroad, rates, read_events, new_york
        ),
    )
    events = night.reports[sources.SEC_EVENTS.name]
    if not (events.coverage or events.problems):
        events.skip("pas demandées : la recherche des idées s'est arrêtée avant")


def _update_trends(night: _Night, rates: _Rates) -> trends.MeasuredTrends | None:
    """Mesure les tendances. Sans taux de change, celles d'hier restent en ligne."""
    if not rates:
        for source in (sources.SPARCERO_ETFS, sources.TRENDS):
            night.reports[source.name].skip(_NO_RATES)
        return None
    fees: dict[str, float] = {}
    night.attempt(
        sources.SPARCERO_ETFS,
        lambda report: fees.update(
            sparcero_etfs.download_fees(_sparcero_key(), trends.PRODUCTS, report)
        ),
    )
    measured: list[trends.MeasuredTrends] = []
    night.attempt(
        sources.TRENDS,
        lambda report: measured.append(
            trends.prepare_trends(
                _sparcero_key(), night.directory, night.today, report, rates, fees
            )
        ),
    )
    return measured[0] if measured else None


def _update_news(night: _Night, measured: trends.MeasuredTrends | None) -> None:
    """Lit la presse. Sans cours cette nuit, ses événements sont publiés sans mesure."""
    read: list[press.PressYear] = []
    night.attempt(
        sources.PRESS,
        lambda report: read.append(press.read_press(night.directory, night.today, report)),
    )
    if not read:
        night.reports[sources.NEWS.name].skip("presse absente")
        return
    book = measured.books[Currency.EURO] if measured else None
    night.attempt(
        sources.NEWS,
        lambda report: news.prepare_news(
            night.directory,
            night.today,
            report,
            read[0],
            measured.followed if measured else {},
            [t.topic for t in book.trends if Caveat.ALREADY_UP in t.caveats] if book else (),
        ),
    )


def _update_economy(night: _Night) -> None:
    """Lit les chiffres officiels. Chaque source en panne garde ses chiffres de la veille."""
    today = night.today
    readers: Mapping[Source, Callable[[SourceReport], EconomyBook]] = {
        sources.ECB_YIELDS: lambda report: EconomyBook(
            rates=(state_rates.read_euro_rates(today, report),)
        ),
        sources.US_TREASURY: lambda report: EconomyBook(
            rates=(state_rates.read_dollar_rates(today, report),)
        ),
        sources.EUROSTAT: lambda report: EconomyBook(
            inflation=living_costs.read_euro_inflation(report)
        ),
        sources.BLS: lambda report: EconomyBook(
            inflation=living_costs.read_american_inflation(today, report)
        ),
        sources.WORLD_BANK: lambda report: EconomyBook(
            countries=living_costs.read_countries(report)
        ),
        sources.CFTC: lambda report: EconomyBook(
            positions=futures_positions.read_positions(today, report)
        ),
        sources.EIA: lambda report: EconomyBook(gas=gas_storage.read_gas_storage(today, report)),
        sources.EIA_OIL: lambda report: oil_storage.read_oil_storage(today, report),
    }
    fresh: list[EconomyBook] = []
    for source, read in readers.items():
        night.attempt(source, _collect(read, fresh))
    night.attempt(
        sources.ECONOMY,
        lambda report: economy.prepare_economy(night.directory, today, report, fresh),
    )


def _update_taiwan_sales(night: _Night, report: SourceReport) -> None:
    write_taiwan_sales(taiwan_sales.read_sales(night.today, report), night.directory)


def _update_fund_contents(night: _Night, report: SourceReport) -> None:
    contact = os.environ.get("SEC_CONTACT", "").strip()
    if not contact:
        raise ValueError(_NO_CONTACT)
    fund_contents.update_contents(contact, night.directory, night.today, report)


def _update_insiders(night: _Night, report: SourceReport) -> None:
    contact = os.environ.get("SEC_CONTACT", "").strip()
    if not contact:
        raise ValueError(_NO_CONTACT)
    insiders.update_insiders(contact, night.directory, night.today, report)


def _update_holders(night: _Night, report: SourceReport) -> None:
    contact = os.environ.get("SEC_CONTACT", "").strip()
    if not contact:
        raise ValueError(_NO_CONTACT)
    big_holders.update_holders(contact, night.directory, night.today, report)


def _update_index_funds(night: _Night) -> None:
    """Compare les ETF d'un même indice. S'il manque une source, ceux d'hier restent en ligne."""
    if absent := night.absent(sources.INDEX_FUND_INPUTS):
        night.reports[sources.INDEX_FUNDS.name].skip(f"sources absentes : {absent}")
        return
    night.attempt(
        sources.INDEX_FUNDS,
        lambda report: index_funds.prepare_index_funds(night.directory, night.today, report),
    )


def _update_young_companies(night: _Night) -> None:
    """Cherche les jeunes sociétés. Chaque liste dont la source a manqué reste celle d'avant."""
    directory, today = night.directory, night.today
    contact = os.environ.get("SEC_CONTACT", "").strip()
    known = young_companies.known_companies(directory, today)
    registers: list[stock_debuts.Registers] = []
    raises: list[private_raises.Raises] = []
    aided: list[PrivateCompany] = []

    def read_registers(report: SourceReport) -> None:
        if not contact:
            raise ValueError(_NO_CONTACT)
        registers.append(stock_debuts.read_registers(contact, today, report))

    def read_startups(report: SourceReport) -> None:
        if not young_companies.must_read_startups(known, today):
            report.measure(read_on=str(known.aided_read_on))
            return
        names = young_companies.listed_names(directory)
        aided.extend(european_startups.read_startups(names, today, report))

    def prepare(report: SourceReport) -> None:
        # Sans le répertoire de cette nuit, les cours seraient ceux de la veille.
        absent = night.absent([sources.COMPANY_DIRECTORY])
        debuts = registers[0].debuts if registers and not absent else ()
        arrivals = young_companies.measure_arrivals(directory, debuts, today) if debuts else ()
        if registers and not arrivals:
            report.miss(f"entrées en bourse non mesurées : {absent or 'aucune'}")
        young_companies.prepare_young_companies(
            directory, today, report, known, arrivals, raises[0] if raises else None, tuple(aided)
        )

    night.attempt(sources.SEC_REGISTERS, read_registers)
    if registers:
        reporting = registers[0].reporting
        night.attempt(
            sources.SEC_RAISES,
            lambda report: raises.append(private_raises.read_raises(contact, reporting, report)),
        )
    else:
        night.reports[sources.SEC_RAISES.name].skip("registre de la SEC absent")
    if night.absent([sources.ESMA_SECURITIES]):
        # Sans elle, une société cotée passerait pour une société qui ne l'est pas.
        night.reports[sources.CORDIS.name].skip("liste des titres échangés en Europe absente")
    else:
        night.attempt(sources.CORDIS, read_startups)
    night.attempt(sources.YOUNG_COMPANIES, prepare)


def _collect(
    read: Callable[[SourceReport], EconomyBook], fresh: list[EconomyBook]
) -> Callable[[SourceReport], None]:
    return lambda report: fresh.append(read(report))


def _sparcero_key() -> str:
    key = os.environ.get("SPARCERO_API_KEY", "").strip()
    if not key:
        raise ValueError(_NO_KEY)
    return key


def _update_securities(night: _Night, report: SourceReport) -> None:
    last_day = published_securities_day(night.directory)
    if found := listed_securities.download_securities(last_day, night.today, report):
        write_securities(*found, night.directory)


def _update_companies(night: _Night, contact: str, report: SourceReport) -> None:
    if not contact:
        raise ValueError(_NO_CONTACT)
    last_day = published_companies_day(night.directory)
    found = american_companies.download_profiles(contact, last_day, night.today, report)
    if found:
        write_american_companies(found, night.directory)
    elif last_day is None:
        raise ValueError("aucune fiche")


def _update_american_accounts(
    night: _Night,
    contact: str,
    companies: _Companies,
    evidence: dict[int, SplitEvidence],
    report: SourceReport,
) -> None:
    path = night.directory / datasets.AMERICAN_ACCOUNTS.file_name()
    known = published_missing_reports(night.directory)
    accounts = american_accounts.download_accounts(
        contact, companies, night.today, published_sources(path), report, known
    )
    evidence.update(accounts.splits)
    years = only_valid(accounts.years, datasets.AMERICAN_ACCOUNTS, night.today, report)
    quarters = only_valid(accounts.quarters, datasets.AMERICAN_QUARTERS, night.today, report)
    if not years or not quarters:
        raise ValueError("aucun compte lisible")
    write_accounts(years, path, accounts.of_others)
    write_quarters(quarters, night.directory / datasets.AMERICAN_QUARTERS.file_name())
    if accounts.missing_reports:
        write_missing_reports(accounts.missing_reports, night.directory)


def _update_reference_prices(
    night: _Night,
    contact: str,
    companies: _Companies,
    evidence: Mapping[int, SplitEvidence],
    codes: dict[str, str],
    report: SourceReport,
) -> None:
    tickers = {ticker for all_tickers in companies.values() for ticker in all_tickers}
    since = min(night.prices_since, night.today - timedelta(_REFERENCE_PRICES_DAYS))
    found = american_prices.download_prices(contact, since, night.today, tickers, report)
    codes.update(found.tickers)
    night.without_isin = found.without_isin
    if not found.by_half:
        raise ValueError("aucun prix")
    for label, rows in found.by_half.items():
        write_reference_prices(label, rows, night.directory)
    write_share_kinds(found.kinds, night.directory)
    if evidence:
        prices = [price for rows in found.by_half.values() for price in rows]
        _update_price_jumps(night, companies, evidence, prices, report)


def _update_price_jumps(
    night: _Night,
    companies: _Companies,
    evidence: Mapping[int, SplitEvidence],
    prices: list[ReferencePrice],
    report: SourceReport,
) -> None:
    """Cherche les divisions d'actions dans les prix de référence."""
    series: dict[str, dict[date, float]] = {}
    for price in prices:
        series.setdefault(price.ticker, {})[price.day] = price.price
    jumps: dict[str, tuple[str, list[PriceJump]]] = {}
    for cik, all_tickers in companies.items():
        proofs = evidence.get(cik, SplitEvidence())
        found = [explain_jumps(series.get(ticker, {}), proofs) for ticker in all_tickers]
        # Les rapports parlent de l'action ordinaire, que la SEC cite en premier : mesuré le
        # 26 décembre 2026, sauf pour trois sociétés sur 7 935.
        others = [confirmed_by_main_security(other, found[0]) for other in found[1:]]
        for ticker, explained in zip(all_tickers, (found[0], *others), strict=True):
            if ticker in series:
                jumps[ticker] = str(cik), explained
    if not any(found for _, found in jumps.values()):
        return
    write_price_jumps(jumps, night.directory)
    verdicts = [jump.verdict for _, found in jumps.values() for jump in found]
    report.measure(**{f"jumps_{verdict}": verdicts.count(verdict) for verdict in set(verdicts)})


def _update_fresh_prices(
    night: _Night, companies: _Companies, codes: Mapping[str, str], report: SourceReport
) -> None:
    prices = sparcero_prices.download_prices(
        _sparcero_key(), codes, night.prices_since, night.today, report
    )
    if not prices:
        raise ValueError("aucun cours")
    write_prices(prices, datasets.SPARCERO_PRICES, night.directory)
    company = {ticker: str(cik) for cik, tickers in companies.items() for ticker in tickers}
    traded = {price.isin: (codes[price.isin], company[codes[price.isin]]) for price in prices}
    write_american_tickers(traded, night.today, night.directory)


def _update_american_results(
    night: _Night, contact: str, companies: _Companies, report: SourceReport
) -> None:
    known = published_result_days(night.directory)
    for found in american_results.download_releases(
        contact, companies, night.since, night.today, known, report
    ):
        write_releases(found, night.directory)
    unresolved = published_result_days(night.directory).values()
    report.measure(filings_unresolved=sum(map(len, unresolved)))


if __name__ == "__main__":
    raise SystemExit(main())
