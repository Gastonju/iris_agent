"""Fichiers communs que chaque Iris télécharge : du texte compressé, sans aucun code."""

from __future__ import annotations

import csv
import gzip
import io
import json
import logging
import zlib
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import astuple
from datetime import date, datetime
from pathlib import Path
from typing import Any

from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    FiscalPeriod,
    Origin,
    Period,
)
from modules.portfolio.entities.corporate_action import PriceJump
from modules.portfolio.entities.daily_price import DailyPrice, replace_prices
from modules.portfolio.entities.quote import ShareKind
from modules.portfolio.entities.security import Security
from scripts.market_data.american_companies import CompanyProfile
from scripts.market_data.american_missing_reports import MissingFigure
from scripts.market_data.american_prices import ReferencePrice
from scripts.market_data.american_results import ReleaseDay
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.datasets import (
    AMERICAN_COMPANIES,
    AMERICAN_JUMPS,
    AMERICAN_MISSING_REPORTS,
    AMERICAN_QUARTERS,
    AMERICAN_RELEASES,
    AMERICAN_SHARE_KINDS,
    AMERICAN_TICKERS,
    PRESS_COUNTS,
    SEC_REFERENCE_PRICES,
    SECURITIES,
    TAIWAN_SALES,
    Family,
)
from scripts.market_data.record_checks import READING, SCOPE, check_release, filing_number
from scripts.market_data.run_report import SourceReport
from scripts.market_data.taiwan_sales import MonthlySales, read_archive

logger = logging.getLogger(__name__)


def write_prices(prices: Iterable[DailyPrice], family: Family, directory: Path) -> list[Path]:
    """Écrit un fichier par mois pour une source, une seule ligne par titre, devise et jour.

    Un fichier déjà là est complété, jamais raccourci : une bourse en panne cette nuit
    n'efface pas ses cours lus la nuit d'avant.

    Args:
        prices: Cours lus cette nuit, d'une seule source.
        family: Famille de fichiers de cette source.
        directory: Dossier de sortie, avec les fichiers déjà publiés pour ces mois.

    Returns:
        Les fichiers écrits.
    """
    by_month: dict[str, list[DailyPrice]] = {}
    for price in prices:
        by_month.setdefault(price.day.strftime("%Y-%m"), []).append(price)
    written = []
    source, kind = family.source.name, family.source.price_kind
    for month, fresh in sorted(by_month.items()):
        path = directory / family.file_name(month)
        rows = (
            (
                price.isin,
                price.day,
                price.close,
                price.currency,
                price.venue,
                round(price.turnover),
                price.traded_at.isoformat(timespec="seconds") if price.traded_at else "",
                source,
                kind,
            )
            for price in replace_prices(_read_prices(path), fresh)
        )
        written.append(_write_table(path, family, rows))
    return written


def write_reference_prices(label: str, prices: Iterable[ReferencePrice], directory: Path) -> Path:
    """Écrit les prix de référence de la SEC pour une moitié de mois.

    Args:
        label: Moitié de mois, comme `2026-11b`.
        prices: Ses prix.
        directory: Dossier de sortie.
    """
    source = SEC_REFERENCE_PRICES.source
    rows = sorted((p.ticker, p.day.isoformat(), p.price) for p in prices)
    return _write_table(
        directory / SEC_REFERENCE_PRICES.file_name(label),
        SEC_REFERENCE_PRICES,
        ((*row, source.name, source.price_kind) for row in rows),
    )


def write_price_jumps(
    jumps: Mapping[str, tuple[str, Iterable[PriceJump]]], directory: Path
) -> Path:
    """Complète la liste des sauts de prix et de leur explication.

    Un saut relu cette nuit remplace son ancien verdict : la preuve arrive souvent des mois
    après, avec le rapport suivant.

    Args:
        jumps: Société (CIK) et sauts de chaque code en bourse.
        directory: Dossier de sortie.
    """
    path = directory / AMERICAN_JUMPS.file_name()
    rows = {(row[0], row[3]): row for row in _read_table(path)}
    for ticker, (company, found) in jumps.items():
        for jump in found:
            first_new_day = jump.first_new_day.isoformat()
            rows[ticker, first_new_day] = [
                ticker,
                company,
                jump.last_old_day.isoformat(),
                first_new_day,
                jump.verdict,
                str(jump.ratio),
                jump.evidence,
            ]
    return _write_table(path, AMERICAN_JUMPS, (rows[key] for key in sorted(rows)))


def write_american_tickers(
    tickers: Mapping[str, tuple[str, str]], today: date, directory: Path
) -> Path:
    """Complète le registre qui relie un titre à sa société et à son code en bourse.

    Un titre se reconnaît à son code ISIN et à sa société, jamais à son code en bourse, qui
    change et se réattribue. Un ancien code reste dans le registre, avec sa date de fin.

    Args:
        tickers: Code en bourse et société (CIK) par code ISIN, pour les titres qui ont un
            cours en Europe.
        today: Date du jour.
        directory: Dossier de sortie.
    """
    path = directory / AMERICAN_TICKERS.file_name()
    rows = _read_table(path)
    current = {row[0]: row for row in rows if not row[4]}
    for isin, (ticker, company) in tickers.items():
        known = current.get(isin)
        if known and known[1:3] == [ticker, company]:
            continue
        if known:
            known[4] = today.isoformat()
        rows.append([isin, ticker, company, today.isoformat(), ""])
    return _write_table(path, AMERICAN_TICKERS, sorted(rows))


def write_share_kinds(kinds: Mapping[str, tuple[ShareKind, date]], directory: Path) -> Path:
    """Complète la liste qui dit si un titre est une action ou un certificat.

    Args:
        kinds: Ce qu'est chaque titre vu cette nuit, et le dernier jour où il l'a été.
        directory: Dossier de sortie.
    """
    path = directory / AMERICAN_SHARE_KINDS.file_name()
    rows = {row[0]: row for row in _read_table(path)}
    rows |= {ticker: [ticker, kind, day.isoformat()] for ticker, (kind, day) in kinds.items()}
    return _write_table(path, AMERICAN_SHARE_KINDS, (rows[key] for key in sorted(rows)))


def write_american_companies(profiles: Iterable[CompanyProfile], directory: Path) -> Path:
    """Complète la liste des métiers et des pays, en gardant la fiche la plus récente.

    Args:
        profiles: Fiches des trimestres lus cette nuit.
        directory: Dossier de sortie.
    """
    path = directory / AMERICAN_COMPANIES.file_name()
    rows = {int(row[0]): row for row in _read_table(path)}
    for profile in profiles:
        filed = profile.filed.isoformat()
        if profile.cik not in rows or filed >= rows[profile.cik][3]:
            rows[profile.cik] = [str(profile.cik), profile.sic, profile.country, filed]
    return _write_table(path, AMERICAN_COMPANIES, (rows[cik] for cik in sorted(rows)))


def published_companies_day(directory: Path) -> date | None:
    """Dépôt le plus récent parmi les fiches déjà publiées, `None` s'il n'y en a pas."""
    rows = _read_table(directory / AMERICAN_COMPANIES.file_name())
    return max((date.fromisoformat(row[3]) for row in rows), default=None)


def write_press_counts(
    counts: Mapping[date, Mapping[str, int]], reading: int, directory: Path
) -> Path:
    """Écrit le nombre de titres de presse de chaque jour, par sujet.

    Args:
        counts: Titres comptés. Un sujet dont personne n'a parlé ce jour-là n'a pas de ligne.
        reading: Version des motifs qui les ont comptés.
        directory: Dossier de sortie.
    """
    return _write_table(
        directory / PRESS_COUNTS.file_name(),
        PRESS_COUNTS,
        (
            (day, subject, titles, reading)
            for day, found in sorted(counts.items())
            for subject, titles in sorted(found.items())
            if titles
        ),
    )


def published_press_counts(reading: int, directory: Path) -> dict[date, dict[str, int]]:
    """Titres comptés les nuits passées, sans ceux d'une autre version des motifs.

    Args:
        reading: Version actuelle des motifs.
        directory: Dossier des fichiers déjà publiés.
    """
    counts: dict[date, dict[str, int]] = {}
    for day, subject, titles, version in _read_table(directory / PRESS_COUNTS.file_name()):
        if version == str(reading):
            counts.setdefault(date.fromisoformat(day), {})[subject] = int(titles)
    return counts


def write_taiwan_sales(found: Iterable[MonthlySales], directory: Path) -> Path:
    """Complète les ventes mensuelles des sociétés de Taïwan. Aucun mois gardé ne disparaît.

    Une société n'a qu'une ligne par mois : relue, elle remplace l'ancienne, même si la société a
    changé de bourse entre-temps.

    Args:
        found: Ventes lues cette nuit.
        directory: Dossier de sortie.

    Raises:
        ValueError: Le fichier de la veille est abîmé. Il n'est pas remplacé.
    """
    path = directory / TAIWAN_SALES.file_name()
    known = read_archive(_unpack(path)) if path.exists() else []
    rows = {(sales.month, sales.company): sales for sales in (*known, *found)}
    return _write_table(path, TAIWAN_SALES, (astuple(rows[key]) for key in sorted(rows)))


def write_securities(day: date, securities: Iterable[Security], directory: Path) -> Path:
    """Remplace la liste des titres échangés en Europe.

    Args:
        day: Jour de la liste de l'ESMA.
        securities: Ses titres.
        directory: Dossier de sortie.
    """
    return _write_table(
        directory / SECURITIES.file_name(),
        SECURITIES,
        (
            (s.isin, s.name, " ".join(s.aliases), s.kind, s.income or "", s.places, day, s.issuer)
            for s in securities
        ),
    )


def published_securities_day(directory: Path) -> date | None:
    """Jour de la liste des titres déjà publiée.

    Returns:
        `None` s'il n'y en a pas, ou s'il lui manque une colonne ajoutée depuis : à refaire.
    """
    rows = _read_table(directory / SECURITIES.file_name())
    if not rows or len(rows[0]) < len(SECURITIES.columns):
        return None
    return date.fromisoformat(rows[0][SECURITIES.columns.index("listed_on")])


def write_releases(found: ReleaseDay, directory: Path) -> Path:
    """Ajoute les annonces d'un jour à celles du mois, même s'il n'y en a aucune : il est lu.

    Tout se suit dépôt par dépôt, par son numéro. Une annonce déjà lue reste, quoi qu'il arrive aux
    autres. Un dépôt lu une fois n'est plus jamais à relire, même s'il n'annonçait rien.

    Args:
        found: Annonces d'un jour : toutes la première fois, puis celles des dépôts à relire.
        directory: Dossier de sortie.
    """
    rows: list[dict[str, Any]] = [
        {
            "company": str(release.deposit.cik),
            "name": release.deposit.name,
            "tickers": list(release.tickers),
            "accepted": release.accepted,
            "sector": release.sector,
            "source": release.deposit.page,
            "headline": release.text.headline,
            "highlights": release.text.highlights,
            "outlook": release.text.outlook,
        }
        for release in found.releases
    ]
    path = directory / AMERICAN_RELEASES.file_name(found.day.strftime("%Y-%m"))
    days, day = read_json(path), found.day.isoformat()
    known = days.get(day)
    releases = {filing_number(row["source"]): row for row in known["releases"]} if known else {}
    missed = set(found.missed)
    for row in rows:
        try:
            check_release(row, found.day)
        except ValueError as error:
            logger.warning("%s, annonce refusée : %s", row["name"], error)
            missed.add(filing_number(row["source"]))
        else:
            releases[filing_number(row["source"])] = row
    if known:
        missed &= set(known["missed"])
    days[day] = {
        "missed": sorted(missed - releases.keys()),
        "releases": [releases[number] for number in sorted(releases)],
    }
    return write_json(path, days)


def published_result_days(directory: Path) -> dict[date, tuple[str, ...]]:
    """Jours déjà lus dans ce dossier, avec le numéro de leurs dépôts encore illisibles."""
    return {
        date.fromisoformat(day): tuple(found["missed"])
        for path in directory.glob(AMERICAN_RELEASES.file_name("*"))
        for day, found in read_json(path).items()
    }


def only_valid(
    reports: Iterable[CompanyReport], family: Family, today: date, night: SourceReport
) -> list[CompanyReport]:
    """Comptes qui passeront le contrôle du fichier terminé.

    Une société douteuse est laissée de côté et notée ; sans cela, elle bloquerait les autres.

    Args:
        reports: Comptes lus cette nuit.
        family: Fichier auquel ils sont destinés.
        today: Date du jour.
        night: Compte rendu à remplir.
    """
    reports = list(reports)
    rows = {r.company: _company(r, annual=family is not AMERICAN_QUARTERS) for r in reports}
    wrong = family.check(rows, today) if family.check else {}
    for company, reason in wrong.items():
        logger.warning("%s laissé de côté : %s", company, reason)
        night.reject(company, reason)
    return [report for report in reports if report.company not in wrong]


def write_accounts(
    reports: Iterable[CompanyReport], path: Path, of_others: Iterable[str] = ()
) -> Path:
    """Ajoute les nouveaux comptes au fichier existant, sans perdre ceux des nuits passées.

    Args:
        reports: Comptes lus cette nuit.
        path: Fichier à écrire, avec le contenu de la veille s'il existe.
        of_others: Rapports publiés au nom d'une société avant de savoir qu'ils donnent les comptes
            d'une autre : ceux-là ne sont pas gardés.
    """
    wrong = set(of_others)
    companies = {
        company: known for company, known in read_json(path).items() if known["source"] not in wrong
    }
    for report in reports:
        known = companies.get(report.company)
        if known is None or report.published.isoformat() >= known["published"]:
            companies[report.company] = _company(report, annual=True)
    return write_json(path, companies)


def published_sources(path: Path) -> set[str]:
    """Adresses des rapports dont les comptes sont déjà dans ce fichier.

    Ceux lus par une version plus ancienne du programme n'y sont pas : elle cherchait moins de
    chiffres, ils sont à relire.

    Args:
        path: Fichier de comptes des nuits passées, présent ou non.
    """
    return {row["source"] for row in read_json(path).values() if row.get("reading") == READING}


def write_quarters(reports: Iterable[CompanyReport], path: Path) -> Path:
    """Écrit les comptes trimestriels, relus en entier chaque nuit : rien à garder d'avant.

    Args:
        reports: Trimestres de chaque société.
        path: Fichier à écrire.
    """
    return write_json(path, {report.company: _company(report, annual=False) for report in reports})


def write_missing_reports(figures: Iterable[MissingFigure], directory: Path) -> Path:
    """Écrit les chiffres des rapports américains lus à part, pour ne jamais les relire.

    Args:
        figures: Ceux de cette nuit et ceux d'avant.
        directory: Dossier de sortie.
    """
    path = directory / AMERICAN_MISSING_REPORTS.file_name()
    return _write_table(path, AMERICAN_MISSING_REPORTS, figures)


def published_missing_reports(directory: Path) -> list[MissingFigure]:
    """Chiffres des rapports américains lus à part les nuits passées."""
    path = directory / AMERICAN_MISSING_REPORTS.file_name()
    # Une colonne de plus, écrite par une version plus récente, arrêterait toute la nuit.
    known = len(MissingFigure._fields)
    return [MissingFigure(*row[:known]) for row in _read_table(path)]


def _company(report: CompanyReport, *, annual: bool) -> dict[str, Any]:
    tags = _usual_tags(report.accounts)
    periods = [_period(period, tags) for period in report.accounts.periods]
    if annual:
        # Les exercices d'avant sont redonnés par le même rapport, pour comparer. Les plus anciens
        # viennent de rapports précédents, et disent lesquels.
        for period in periods[1:]:
            if "source" not in period:
                period["comparative"] = True
    return {
        "name": report.name,
        "tickers": list(report.tickers),
        "published": report.published.isoformat(),
        "source": report.source,
        "currency": report.accounts.currency,
        "standard": report.accounts.standard,
        "scope": SCOPE,
        "reading": READING,
        "tags": tags,
        "periods": periods,
    }


def _usual_tags(accounts: CompanyAccounts) -> dict[str, str]:
    """Étiquette de chaque chiffre dans la période la plus récente qui le donne."""
    tags: dict[str, str] = {}
    for period in accounts.periods:
        for figure, origin in period.origins.items():
            tags.setdefault(figure, origin.tag)
    return tags


def _period(period: FiscalPeriod, usual_tags: Mapping[str, str]) -> dict[str, Any]:
    """Une période, sans répéter ce qui va de soi : un chiffre est publié tel quel sauf mention."""
    origins = period.origins
    details: dict[str, Any] = {
        "tags": {f: o.tag for f, o in origins.items() if o.tag != usual_tags[f]},
        "derived": _calculations(origins),
        "restated": [figure for figure, origin in origins.items() if origin.restated],
        "rejected": dict(period.rejected),
        "source": period.filing.source if period.filing else "",
        "published": period.filing.published.isoformat() if period.filing else "",
    }
    return {
        "start": period.start.isoformat(),
        "end": period.end.isoformat(),
        "figures": dict(period.figures),
        **{name: value for name, value in details.items() if value},
    }


def _calculations(origins: Mapping[Figure, Origin]) -> list[dict[str, Any]]:
    """Soustractions qui ont donné cette période, une ligne pour tous les chiffres concernés."""
    groups: dict[tuple[Period, Period], dict[str, Any]] = {}
    for figure, origin in origins.items():
        if origin.whole and origin.part:
            group = groups.setdefault(
                (origin.whole, origin.part),
                {
                    "whole": [day.isoformat() for day in origin.whole],
                    "minus": [day.isoformat() for day in origin.part],
                    "figures": [],
                    "verified": [],
                },
            )
            group["figures"].append(figure)
            if origin.verified:
                group["verified"].append(figure)
    return list(groups.values())


def write_text(path: Path, text: str) -> Path:
    """Écrit un texte lisible tel quel, comme les mentions exigées par les sources."""
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def read_json(path: Path) -> dict[str, Any]:
    """Contenu d'un fichier déjà publié, vide s'il n'existe pas encore.

    Raises:
        ValueError: Le fichier est coupé ou abîmé.
    """
    if not path.exists():
        return {}
    content: dict[str, Any] = json.loads(_unpack(path))
    return content


def write_json(path: Path, content: Mapping[str, Any]) -> Path:
    """Écrit un fichier JSON compressé, dans un ordre qui ne dépend que du contenu."""
    text = json.dumps(content, ensure_ascii=False, sort_keys=True, indent=0, allow_nan=False)
    return _write(path, text)


def family_files(directory: Path, family: Family) -> list[Path]:
    """Fichiers d'une famille présents dans un dossier, dans l'ordre de leur nom."""
    return [path for path in sorted(directory.iterdir()) if family.part_of(path.name) is not None]


def read_rows(directory: Path, family: Family, last: int = 0) -> Iterator[dict[str, str]]:
    """Lignes des tableaux d'une famille, chacune avec le nom de ses colonnes.

    Args:
        directory: Dossier où ils sont.
        family: La famille.
        last: Nombre de tableaux à lire, les plus récents. Tous par défaut.

    Raises:
        ValueError: Aucun n'est là, ou l'un d'eux est abîmé.
    """
    paths = family_files(directory, family)[-last:]
    if not paths:
        raise ValueError(f"{family.file_name()} absent")
    for path in paths:
        yield from csv.DictReader(io.StringIO(_unpack(path)))


def _read_prices(path: Path) -> list[DailyPrice]:
    return [
        DailyPrice(
            isin,
            date.fromisoformat(day),
            float(close),
            currency,
            venue,
            float(turnover),
            datetime.fromisoformat(traded_at) if traded_at else None,
        )
        for isin, day, close, currency, venue, turnover, traded_at, *_ in _read_table(path)
    ]


def _read_table(path: Path) -> list[list[str]]:
    """Lignes d'un tableau déjà publié, sans l'en-tête ; aucune s'il n'existe pas encore."""
    if not path.exists():
        return []
    return list(csv.reader(io.StringIO(_unpack(path))))[1:]


def _unpack(path: Path) -> str:
    """Texte d'un fichier compressé.

    Raises:
        ValueError: Il est coupé ou abîmé.
    """
    content = path.read_bytes()
    if not content:  # Python le lirait comme un texte vide, donc comme un tableau sans ligne.
        raise ValueError(f"{path.name} abîmé (vide)")
    try:
        return gzip.decompress(content).decode("utf-8")
    except (gzip.BadGzipFile, EOFError, zlib.error) as error:
        raise ValueError(f"{path.name} abîmé ({type(error).__name__})") from error


def _write_table(path: Path, family: Family, rows: Iterable[Sequence[Any]]) -> Path:
    text = io.StringIO()
    table = csv.writer(text, lineterminator="\n")
    table.writerow(family.columns)
    table.writerows(rows)
    return _write(path, text.getvalue())


def _write(path: Path, text: str) -> Path:
    # `mtime=0` : le même contenu donne le même fichier, octet pour octet.
    partial = path.with_name(f"{path.name}.part")
    partial.write_bytes(gzip.compress(text.encode("utf-8"), mtime=0))
    partial.replace(path)
    return path
