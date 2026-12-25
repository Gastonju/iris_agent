"""Fichiers communs que chaque Iris télécharge : du texte compressé, sans aucun code."""

from __future__ import annotations

import csv
import gzip
import io
import json
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path
from typing import Any

from modules.portfolio.entities.daily_price import DailyPrice, most_active
from scripts.market_data.american_prices import TickerPrice
from scripts.market_data.american_results import EarningsRelease
from scripts.market_data.company_report import CompanyReport

_PRICE_COLUMNS = ("isin", "close", "currency", "venue", "turnover")
FRENCH_ACCOUNTS_FILE = "accounts.json.gz"
AMERICAN_ACCOUNTS_FILE = "accounts-us.json.gz"
AMERICAN_QUARTERS_FILE = "quarters-us.json.gz"
AMERICAN_TICKERS_FILE = "tickers-us.csv.gz"
_RESULTS_FILE = "results-us-{day}.json.gz"
NOTICE_FILE = "NOTICE.txt"


def write_prices(prices: Iterable[DailyPrice], directory: Path) -> list[Path]:
    """Écrit un fichier par jour de bourse, une seule ligne par titre et devise.

    Un fichier déjà là est complété, jamais raccourci : une bourse en panne cette nuit
    n'efface pas ses cours lus la nuit d'avant.

    Args:
        prices: Cours lus cette nuit.
        directory: Dossier de sortie, avec les fichiers déjà publiés pour ces jours.

    Returns:
        Les fichiers écrits.
    """
    by_day: dict[date, list[DailyPrice]] = {}
    for price in prices:
        by_day.setdefault(price.day, []).append(price)
    written = []
    for day, rows in sorted(by_day.items()):
        path = directory / f"prices-{day.isoformat()}.csv.gz"
        rows = most_active(_read_prices(path, day) + rows)
        text = io.StringIO()
        table = csv.writer(text, lineterminator="\n")
        table.writerow(_PRICE_COLUMNS)
        table.writerows((p.isin, p.close, p.currency, p.venue, round(p.turnover)) for p in rows)
        written.append(_write(path, text.getvalue()))
    return written


def write_american_prices(label: str, prices: Iterable[TickerPrice], directory: Path) -> Path:
    """Écrit les cours américains d'une moitié de mois.

    Args:
        label: Moitié de mois, comme `2026-11b`.
        prices: Ses cours.
        directory: Dossier de sortie.
    """
    rows = sorted((p.ticker, p.day.isoformat(), p.close) for p in prices)
    text = io.StringIO()
    table = csv.writer(text, lineterminator="\n")
    table.writerow(("ticker", "day", "close"))
    table.writerows(rows)
    return _write(directory / f"prices-us-{label}.csv.gz", text.getvalue())


def write_american_tickers(tickers: Mapping[str, str], path: Path) -> Path:
    """Écrit le code en bourse de chaque code ISIN : il relie les cours en euros aux comptes.

    Args:
        tickers: Code en bourse par code ISIN, pour les titres qui ont un cours en Europe.
        path: Fichier à écrire.
    """
    text = io.StringIO()
    table = csv.writer(text, lineterminator="\n")
    table.writerow(("isin", "ticker"))
    table.writerows(sorted(tickers.items()))
    return _write(path, text.getvalue())


def write_releases(day: date, releases: Iterable[EarningsRelease], directory: Path) -> Path:
    """Écrit les annonces de résultats d'un jour, même s'il n'y en a aucune : le jour est lu.

    Args:
        day: Jour de dépôt.
        releases: Ses annonces.
        directory: Dossier de sortie.
    """
    rows = [
        {
            "company": str(release.deposit.cik),
            "name": release.deposit.name,
            "tickers": release.tickers,
            "accepted": release.accepted,
            "sector": release.sector,
            "source": release.deposit.page,
            "headline": release.text.headline,
            "highlights": release.text.highlights,
            "outlook": release.text.outlook,
        }
        for release in releases
    ]
    path = directory / _RESULTS_FILE.format(day=day.isoformat())
    return _write(path, json.dumps(rows, ensure_ascii=False, indent=0))


def published_result_days(directory: Path) -> set[date]:
    """Jours dont les annonces sont déjà dans ce dossier."""
    prefix, suffix = _RESULTS_FILE.split("{day}")
    return {
        date.fromisoformat(path.name.removeprefix(prefix).removesuffix(suffix))
        for path in directory.glob(_RESULTS_FILE.format(day="*"))
    }


def _read_prices(path: Path, day: date) -> list[DailyPrice]:
    if not path.exists():
        return []
    rows = csv.DictReader(io.StringIO(gzip.decompress(path.read_bytes()).decode("utf-8")))
    return [
        DailyPrice(
            row["isin"],
            day,
            float(row["close"]),
            row["currency"],
            row["venue"],
            float(row["turnover"]),
        )
        for row in rows
    ]


def write_accounts(reports: Iterable[CompanyReport], path: Path) -> Path:
    """Ajoute les nouveaux comptes au fichier existant, sans perdre ceux des nuits passées.

    Args:
        reports: Comptes lus cette nuit.
        path: Fichier à écrire, avec le contenu de la veille s'il existe.
    """
    companies = _read_accounts(path)
    for report in reports:
        known = companies.get(report.company)
        if known is None or report.published.isoformat() >= known["published"]:
            companies[report.company] = _company(report)
    return _write(path, json.dumps(companies, ensure_ascii=False, sort_keys=True, indent=0))


def published_sources(path: Path) -> set[str]:
    """Adresses des rapports dont les comptes sont déjà dans ce fichier.

    Args:
        path: Fichier de comptes des nuits passées, présent ou non.
    """
    return {company["source"] for company in _read_accounts(path).values()}


def _read_accounts(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    companies: dict[str, Any] = json.loads(gzip.decompress(path.read_bytes()))
    return companies


def write_quarters(reports: Iterable[CompanyReport], path: Path) -> Path:
    """Écrit les comptes trimestriels, relus en entier chaque nuit : rien à garder d'avant.

    Args:
        reports: Trimestres de chaque société.
        path: Fichier à écrire.
    """
    companies = {report.company: _company(report) for report in reports}
    return _write(path, json.dumps(companies, ensure_ascii=False, sort_keys=True, indent=0))


def _company(report: CompanyReport) -> dict[str, Any]:
    return {
        "name": report.name,
        "tickers": report.tickers,
        "published": report.published.isoformat(),
        "source": report.source,
        "currency": report.accounts.currency,
        "periods": [
            {
                "start": period.start.isoformat(),
                "end": period.end.isoformat(),
                "figures": dict(period.figures),
            }
            for period in report.accounts.periods
        ],
    }


def write_notice(notices: Iterable[str], directory: Path) -> Path:
    """Écrit les mentions exigées par les sources, à montrer dans l'application."""
    path = directory / NOTICE_FILE
    path.write_text("\n\n".join(notices) + "\n", encoding="utf-8")
    return path


def _write(path: Path, text: str) -> Path:
    # `mtime=0` : le même contenu donne le même fichier, octet pour octet.
    partial = path.with_name(f"{path.name}.part")
    partial.write_bytes(gzip.compress(text.encode("utf-8"), mtime=0))
    partial.replace(path)
    return path
