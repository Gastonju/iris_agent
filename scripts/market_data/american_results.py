"""Annonces de résultats des sociétés cotées aux États-Unis, le jour de leur publication.

Une société cotée doit déposer son communiqué à la SEC, dans un formulaire 8-K, rubrique 2.02.
Les groupes étrangers suivent d'autres règles (6-K, sans rubrique) : ils ne sont pas lus.
"""

from __future__ import annotations

import html
import json
import logging
import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date

from scripts.market_data.announcement import Announcement, read_announcement
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sec import ARCHIVES, HOST, MAX_LIST_BYTES, Deposit, read_register
from scripts.market_data.web import DownloadError, download

logger = logging.getLogger(__name__)

_REGISTERS_URL = f"{ARCHIVES}/daily-index/{{year}}/QTR{{quarter}}"
_REGISTER_FILE = re.compile(r"master\.(\d{8})\.idx")
_FORMS = {"8-K"}
_RESULTS_ITEM = re.compile(r"^<ITEMS>2\.02\s*$", re.M)
_SECTOR = re.compile(r"^<ASSIGNED-SIC>(\d{3,4})\s*$", re.M)
_ACCEPTED = re.compile(r"^<ACCEPTANCE-DATETIME>(\d{14})\s*$", re.M)
_LINK = re.compile(r"</?a\b[^>]*>", re.I)
_DOCUMENT = re.compile(
    r"<TYPE>EX-99[^\n<]*\n(?:<(?!TYPE>)[^\n]*\n)*?<FILENAME>([\w.-]+\.html?)\s", re.I
)
_MAX_PAGE_BYTES = 30_000_000
# Quelques pages abîmées ne comptent pas ; au-delà, c'est la SEC qui ne répond plus.
_MAX_MISSED = 5


@dataclass(frozen=True)
class EarningsRelease:
    """Communiqué de résultats d'une société.

    Attributes:
        deposit: Dépôt d'où il vient.
        tickers: Codes en bourse de la société.
        accepted: Heure de réception à la SEC, à New York (AAAAMMJJhhmmss).
        sector: Code d'activité donné par la SEC (SIC), vide s'il manque.
        text: Ce que la société a écrit.
    """

    deposit: Deposit
    tickers: tuple[str, ...]
    accepted: str
    sector: str
    text: Announcement


@dataclass(frozen=True)
class ReleaseDay:
    """Annonces lues un même jour de registre.

    Attributes:
        day: Jour du registre.
        releases: Annonces lues cette fois-ci.
        missed: Numéro des dépôts restés illisibles, à relire la nuit suivante.
    """

    day: date
    releases: tuple[EarningsRelease, ...]
    missed: tuple[str, ...] = ()


def download_releases(
    contact: str,
    companies: Mapping[int, tuple[str, ...]],
    since: date,
    today: date,
    known_days: Mapping[date, Collection[str]],
    report: SourceReport,
) -> Iterator[ReleaseDay]:
    """Lit les annonces de chaque jour encore inconnu, du plus ancien au plus récent.

    Un jour déjà lu n'est pas relu en entier : seuls le sont ses dépôts restés illisibles.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        companies: Codes en bourse par numéro de la SEC.
        since: Premier jour voulu.
        today: Date du jour.
        known_days: Jours déjà lus, avec le numéro de leurs dépôts encore illisibles.
        report: Compte rendu à remplir.

    Yields:
        Un jour et ses annonces, dès qu'il est fini : une panne ne perd pas les précédents.

    Raises:
        DownloadError: La SEC ne répond plus.
        ValueError: La liste des registres n'a pas le format attendu.
    """
    totals = {"days_read": 0, "filings_read": 0, "releases": 0, "filings_missed": 0}
    report.measure(**totals)
    for day, url in daily_registers(contact, since, today):
        unresolved = known_days.get(day)
        if unresolved is not None and not unresolved:
            continue
        register = download(url, HOST, MAX_LIST_BYTES, contact).read().decode("latin-1")
        # Un même dépôt est cité une fois par société concernée.
        deposits = {d.number: d for d in read_register(register, _FORMS) if d.cik in companies}
        gone: tuple[str, ...] = ()
        if unresolved is not None:
            gone = tuple(sorted(set(unresolved) - deposits.keys()))
            deposits = {number: d for number, d in deposits.items() if number in unresolved}
        releases, failed = _read_deposits(deposits.values(), companies, contact)
        if failed:
            # Souvent une panne d'une minute : le temps de lire les autres, elle est passée.
            again, failed = _read_deposits(failed, companies, contact)
            releases += again
        missed = (*gone, *(deposit.number for deposit in failed))
        logger.info("%s : %d annonces sur %d dépôts", day, len(releases), len(deposits))
        for name, count in zip(totals, (1, len(deposits), len(releases), len(missed)), strict=True):
            totals[name] += count
        report.measure(**totals, last_day=day.isoformat())
        if missed:
            report.miss(f"{day} : {len(missed)} dépôts illisibles")
        yield ReleaseDay(day, tuple(releases), missed)


def daily_registers(contact: str, since: date, today: date) -> Iterator[tuple[date, str]]:
    """Registres publiés depuis ce jour. Un jour férié n'en a pas.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        since: Premier jour voulu.
        today: Date du jour.

    Yields:
        Un jour, et l'adresse de la liste de tous ses dépôts.

    Raises:
        DownloadError: La SEC ne répond pas.
        ValueError: La liste des registres n'a pas le format attendu.
    """
    year, quarter = since.year, (since.month + 2) // 3
    while (year, quarter) <= (today.year, (today.month + 2) // 3):
        folder = _REGISTERS_URL.format(year=year, quarter=quarter)
        listing = json.load(download(f"{folder}/index.json", HOST, MAX_LIST_BYTES, contact))
        try:
            names = sorted(str(item["name"]) for item in listing["directory"]["item"])
        except (KeyError, TypeError) as error:
            raise ValueError("liste des registres de la SEC illisible") from error
        for name in names:
            if (found := _REGISTER_FILE.fullmatch(name)) and (
                day := date.fromisoformat(found[1])
            ) >= since:
                yield day, f"{folder}/{name}"
        year, quarter = (year + 1, 1) if quarter == 4 else (year, quarter + 1)


def _read_deposits(
    deposits: Iterable[Deposit], companies: Mapping[int, tuple[str, ...]], contact: str
) -> tuple[list[EarningsRelease], list[Deposit]]:
    """Lit des dépôts l'un après l'autre : les annonces, puis les dépôts illisibles.

    Raises:
        DownloadError: Trop de dépôts illisibles, c'est la SEC qui ne répond plus.
    """
    releases: list[EarningsRelease] = []
    missed: list[Deposit] = []
    for deposit in deposits:
        try:
            release = _read_deposit(deposit, companies[deposit.cik], contact)
        except DownloadError as error:
            missed.append(deposit)
            logger.warning("%s, dépôt illisible : %s", deposit.name, error)
            if len(missed) > _MAX_MISSED:
                raise
            continue
        if release:
            releases.append(release)
    return releases, missed


def _read_deposit(
    deposit: Deposit, tickers: tuple[str, ...], contact: str
) -> EarningsRelease | None:
    """Lit un dépôt, une demande après l'autre : la SEC refuse au-delà de dix par seconde."""
    url = f"{deposit.folder}/{deposit.number}-index-headers.html"
    header = download(url, HOST, MAX_LIST_BYTES, contact).read().decode("latin-1")
    accepted = _ACCEPTED.search(header)
    if not _RESULTS_ITEM.search(header) or accepted is None:
        return None
    document = _DOCUMENT.search(html.unescape(_LINK.sub("", header)).replace("\r", ""))
    if document is None:
        logger.debug("%s : annonce sans communiqué", deposit.name)
        return None
    page = download(f"{deposit.folder}/{document[1]}", HOST, _MAX_PAGE_BYTES, contact)
    text = read_announcement(page.read())
    if text is None:
        logger.debug("%s : communiqué illisible", deposit.name)
        return None
    sector = _SECTOR.search(header)
    return EarningsRelease(deposit, tickers, accepted[1], sector[1] if sector else "", text)
