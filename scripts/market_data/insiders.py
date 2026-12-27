"""Achats et ventes d'actions des dirigeants, lus dans leurs déclarations à la SEC (formulaire 4).

Un dirigeant ou un administrateur a deux jours ouvrés pour déclarer qu'il a acheté ou vendu des
actions de sa société. Depuis mars 2026, ceux des groupes étrangers cotés à New York aussi. Ceux
d'Europe, du Royaume-Uni, de Suisse, du Canada, de Corée et du Chili en sont dispensés : ils le font
déjà chez eux.

Une déclaration est un petit fichier, et il y en a des centaines par jour : chaque nuit lit les
nouvelles, puis remonte de quelques jours dans le passé, jusqu'à six mois. Seuls comptent les achats
et les ventes à un prix payé en bourse : ni les actions reçues comme salaire, ni celles vendues pour
payer l'impôt dessus, ni les dons. Le nom des personnes n'est pas gardé.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from xml.etree import ElementTree

from modules.portfolio.adapters.published_insiders import read_insiders, write_insiders
from modules.portfolio.adapters.published_quotes import FRENCH_GROUP, read_directory
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.insider_trade import (
    FollowedInsiders,
    InsiderBook,
    InsiderTrade,
    TradeKind,
)
from modules.portfolio.entities.listed_company import ListedCompany
from modules.portfolio.entities.rate_book import RateBook
from scripts.market_data.american_results import daily_registers
from scripts.market_data.datasets import COMPANY_DIRECTORY, INSIDERS
from scripts.market_data.publish import read_json, write_json
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sec import (
    HOST,
    MAX_LIST_BYTES,
    Deposit,
    parse_xml,
    read_register,
)
from scripts.market_data.web import DownloadError, download

logger = logging.getLogger(__name__)

_FORMS = {"4"}
WINDOW = timedelta(days=183)
# La SEC accepte cinq demandes par seconde au plus : dix minutes, le temps de remonter six mois.
_MOST_FILINGS = 2_000
_MAX_FILING_BYTES = 5_000_000
# Quelques dépôts illisibles ne comptent pas ; au-delà, c'est la SEC qui ne répond plus.
_MAX_MISSED = 5
_REPORT = re.compile(rb"<XML>\s*(.*?)\s*</XML>", re.S)
_KINDS = {"P": TradeKind.BUY, "S": TradeKind.SELL}
_YES = frozenset({"1", "true"})
_INDIRECT = "I"
_ISO_DAY = len("2026-12-24")
# En dessous, ce sont surtout des dividendes réinvestis d'office.
_LEAST_VALUE = 10_000
# Un total écrit à la place du prix se voit : il dépasse de loin le cours.
_MOST_ABOVE_QUOTE = 10


@dataclass(frozen=True)
class _Filing:
    """Une déclaration : la société, et ce qui a été acheté ou vendu."""

    company: str
    trades: tuple[InsiderTrade, ...]


def update_insiders(contact: str, directory: Path, today: date, report: SourceReport) -> None:
    """Complète le fichier de la veille : les jours parus depuis, puis des jours plus anciens.

    Un jour n'est compté que s'il est lu en entier : une panne ne laisse donc jamais de trou.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        directory: Fichiers de cette nuit et des précédentes.
        today: Jour en cours.
        report: Compte rendu à remplir.

    Raises:
        DownloadError: La liste des registres n'est pas arrivée.
        ValueError: Aucun jour n'est lu, ou le répertoire des sociétés manque.
    """
    listed = read_directory(read_json(directory / COMPANY_DIRECTORY.file_name()), today)
    quotes = {
        company.company: _highest_quote(company, listed.rates)
        for company in listed.companies.values()
        if company.group != FRENCH_GROUP
    }
    path = directory / INSIDERS.file_name()
    start = today - WINDOW
    registers = dict(daily_registers(contact, start, today))
    work = _Work(contact, report, _known(path, today), quotes)
    try:
        work.read(registers)
    except DownloadError as error:
        # Les jours déjà finis sont gardés, la nuit suivante reprend où celle-ci s'arrête.
        report.miss(str(error))
    book = work.book(start)
    write_json(path, write_insiders(book))
    report.measure(
        companies=len(book.companies),
        trades=sum(len(known.trades) for known in book.companies.values()),
        filings_read=work.filings,
        since=min(known.since for known in book.companies.values()).isoformat(),
        last_day=book.until.isoformat(),
    )


class _Work:
    """Ce qui est déjà lu, et ce qui s'y ajoute cette nuit."""

    def __init__(
        self,
        contact: str,
        report: SourceReport,
        known: InsiderBook | None,
        quotes: Mapping[str, float],
    ) -> None:
        self._contact, self._report, self._quotes = contact, report, quotes
        self._until = known.until if known else None
        before = known.companies if known else {}
        self._since = {company: found.since for company, found in before.items()}
        self._filed = {company for company, found in before.items() if found.has_filed}
        self._trades = defaultdict(list, {c: [*found.trades] for c, found in before.items()})
        self.filings = 0

    def read(self, registers: Mapping[date, str]) -> None:
        """Lit les jours qui manquent, dans la limite d'une nuit.

        Args:
            registers: Adresse du registre de chaque jour.

        Raises:
            DownloadError: La SEC ne répond plus.
        """
        days = sorted(registers)
        for day in days if self._until is not None else days[-1:]:
            if self._until is not None and day <= self._until:
                continue
            # Une société suivie le reste, même si elle quitte le répertoire : sinon, une nuit sans
            # son cours effacerait six mois de déclarations.
            followed = {**dict.fromkeys(self._quotes, day), **self._since}
            self._add(self._deposits(registers[day], followed.keys()))
            self._until, self._since = day, followed
        if not self._since:
            return
        oldest = min(self._since.values())
        for day in reversed(days):
            if day >= oldest:
                continue
            whole = {company for company, since in self._since.items() if since == oldest}
            deposits = self._deposits(registers[day], whole)
            if self.filings + len(deposits) > _MOST_FILINGS:
                return
            self._add(deposits)
            self._since.update(dict.fromkeys(whole, day))
            oldest = day

    def book(self, start: date) -> InsiderBook:
        """Tout ce qui est connu, sans ce qui est devenu trop ancien.

        Args:
            start: Premier jour à garder.

        Raises:
            ValueError: Aucun jour n'a jamais été lu.
        """
        if self._until is None:
            raise ValueError("aucune déclaration lue")
        return InsiderBook(
            self._until,
            {
                company: FollowedInsiders(
                    max(since, start), company in self._filed, self._kept(company, start)
                )
                for company, since in sorted(self._since.items())
            },
        )

    def _kept(self, company: str, start: date) -> tuple[InsiderTrade, ...]:
        kept = (trade for trade in self._trades[company] if trade.day >= start)
        return tuple(sorted(kept, key=lambda trade: (trade.day, trade.kind, trade.who)))

    def _deposits(self, url: str, companies: Collection[str]) -> list[Deposit]:
        register = download(url, HOST, MAX_LIST_BYTES, self._contact).read().decode("latin-1")
        # Une déclaration est citée au nom de la société, puis de chaque personne.
        found = (d for d in read_register(register, _FORMS) if str(d.cik) in companies)
        return [*{deposit.number: deposit for deposit in found}.values()]

    def _add(self, deposits: list[Deposit]) -> None:
        """Lit toutes les déclarations d'un jour, puis les garde.

        Raises:
            DownloadError: Trop de dépôts illisibles : ce jour sera relu la nuit suivante.
        """
        filings, missed = [], 0
        for deposit in deposits:
            address = f"{deposit.folder}/{deposit.number}.txt"
            try:
                content = download(address, HOST, _MAX_FILING_BYTES, self._contact).read()
                filings.append(read_filing(content, deposit.published, self._quotes))
            except DownloadError as error:
                missed += 1
                if missed > _MAX_MISSED:
                    raise
                self._report.miss(f"déclaration {deposit.number} : {error}")
            except ValueError as error:
                self._report.reject(deposit.number, str(error))
        for filing in filings:
            self._filed.add(filing.company)
            self._trades[filing.company].extend(filing.trades)
        self.filings += len(deposits)


def read_filing(content: bytes, published: date, quotes: Mapping[str, float]) -> _Filing:
    """Lit une déclaration.

    Args:
        content: Le dépôt entier.
        published: Jour du dépôt : aucune opération ne peut être datée d'après.
        quotes: Dernier cours de chaque société, en dollars.

    Returns:
        La société, et ce qu'un de ses dirigeants ou administrateurs a acheté ou vendu : rien pour
        un simple gros actionnaire.

    Raises:
        ValueError: Elle est illisible, ou un de ses nombres est impossible.
    """
    report = _REPORT.search(content)
    if report is None:
        raise ValueError("déclaration sans contenu")
    root = parse_xml(report[1])
    company = str(int(_text(root, "issuer/issuerCik")))
    who = next((_text(o, "reportingOwnerId/rptOwnerCik") for o in _leaders(root)), "")
    if not who:
        return _Filing(company, ())
    mark = hashlib.sha256(f"{company}:{int(who)}".encode()).hexdigest()[:8]
    is_planned = _text(root, "aff10b5One") in _YES
    values: dict[tuple[date, TradeKind, bool], float] = defaultdict(float)
    for row in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        kind = _KINDS.get(_text(row, "transactionCoding/transactionCode"))
        amounts = "transactionAmounts/transaction"
        shares = _number(_text(row, f"{amounts}Shares/value"))
        price = _number(_text(row, f"{amounts}PricePerShare/value"))
        if kind is None or not shares or not price:
            continue
        # Quelques logiciels ajoutent un fuseau horaire : « 2026-12-18-05:00 ».
        day = date.fromisoformat(_text(row, "transactionDate/value")[:_ISO_DAY])
        if day > published:
            raise ValueError("opération datée d'après sa déclaration")
        if price > _MOST_ABOVE_QUOTE * quotes.get(company, math.inf):
            raise ValueError("prix sans rapport avec le cours")
        nature = _text(row, "ownershipNature/directOrIndirectOwnership/value")
        values[day, kind, nature == _INDIRECT] += shares * price
    return _Filing(
        company,
        tuple(
            InsiderTrade(day, kind, mark, round(value), is_planned, is_indirect)
            for (day, kind, is_indirect), value in values.items()
            if value >= _LEAST_VALUE
        ),
    )


def _leaders(root: ElementTree.Element) -> list[ElementTree.Element]:
    """Personnes qui dirigent la société ou siègent à son conseil, parmi celles qui déclarent."""
    role = "reportingOwnerRelationship"
    return [
        owner
        for owner in root.findall("reportingOwner")
        if {_text(owner, f"{role}/isDirector"), _text(owner, f"{role}/isOfficer")} & _YES
    ]


def _known(path: Path, today: date) -> InsiderBook | None:
    return read_insiders(read_json(path), today) if path.exists() else None


def _highest_quote(company: ListedCompany, rates: RateBook) -> float:
    """Le plus haut cours de ses titres en dollars, infini s'il est inconnu."""
    known = []
    for quote in company.quotes.values():
        change = rates.change(quote.currency, Currency.DOLLAR, quote.day)
        if change is not None:
            known.append(float(quote.price) * change)
    return max(known, default=math.inf)


def _text(row: ElementTree.Element, path: str) -> str:
    return (row.findtext(path) or "").strip()


def _number(text: str) -> float:
    value = float(text or 0)
    if not math.isfinite(value) or value < 0:
        raise ValueError("nombre impossible")
    return value
