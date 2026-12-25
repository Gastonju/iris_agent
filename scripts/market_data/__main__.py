"""Prépare les fichiers communs du Portfolio.

Cours d'Euronext, comptes français, et pour les États-Unis : comptes par an et par trimestre,
cours, annonces de résultats.

Usage :
    python -m scripts.market_data dossier_de_sortie
    python -m scripts.market_data dossier_de_sortie --since 2026-10-01 --prices-since 2025-09-10

La seconde forme sert la première fois, pour rattraper l'historique. Variables d'environnement :
`SEC_CONTACT`, l'adresse e-mail que la SEC exige, et `SPARCERO_API_KEY`, la clé du compte gratuit
qui donne les cours frais des actions américaines.
"""

from __future__ import annotations

import argparse
import logging
import os
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from scripts.market_data import (
    american_accounts,
    american_prices,
    american_results,
    euronext_prices,
    french_accounts,
    sec,
    sparcero_prices,
)
from scripts.market_data.publish import (
    AMERICAN_ACCOUNTS_FILE,
    AMERICAN_QUARTERS_FILE,
    AMERICAN_TICKERS_FILE,
    FRENCH_ACCOUNTS_FILE,
    published_result_days,
    published_sources,
    write_accounts,
    write_american_prices,
    write_american_tickers,
    write_notice,
    write_prices,
    write_quarters,
    write_releases,
)
from scripts.market_data.web import DownloadError

logger = logging.getLogger(__name__)

# Plus d'un jour : une nuit ratée se rattrape toute seule.
_CATCH_UP_DAYS = 10
# La SEC publie les cours par moitié de mois, avec deux à quatre semaines de retard.
_AMERICAN_PRICES_DAYS = 60

_Companies = Mapping[int, tuple[str, ...]]


def main() -> int:
    """Lance la tâche.

    Returns:
        0 si tout est à jour, 1 si une source a manqué : l'échec se voit alors dans GitHub.
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    today = datetime.now(UTC).date()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--since", type=date.fromisoformat, default=today - timedelta(_CATCH_UP_DAYS)
    )
    parser.add_argument("--prices-since", type=date.fromisoformat, help="défaut : comme --since")
    options = parser.parse_args()
    since, directory = options.since, options.directory
    prices_since = options.prices_since or since
    directory.mkdir(parents=True, exist_ok=True)
    complete = [
        _attempt("Cours d'Euronext", lambda: _update_euronext(today, directory)),
        _attempt("Comptes français", lambda: _update_french_accounts(since, today, directory)),
        _attempt("États-Unis", lambda: _update_america(since, prices_since, today, directory)),
    ]
    notices = (
        euronext_prices.NOTICE.format(year=today.year),
        sparcero_prices.NOTICE,
        french_accounts.NOTICE,
        sec.NOTICE,
    )
    write_notice(notices, directory)
    return 0 if all(complete) else 1


def _attempt(name: str, update: Callable[[], bool]) -> bool:
    """Lance une mise à jour : une source en panne n'empêche pas de lire les autres."""
    try:
        return update()
    except (DownloadError, ValueError) as error:
        logger.error("%s : pas à jour, %s", name, error)
        return False


def _update_euronext(today: date, directory: Path) -> bool:
    prices, missing = euronext_prices.download_closing_prices(today)
    for path in write_prices(prices, directory):
        _log_size(path)
    return bool(prices) and not missing


def _update_french_accounts(since: date, today: date, directory: Path) -> bool:
    reports = french_accounts.read_companies(french_accounts.list_filings(since), today)
    path = write_accounts(reports, directory / FRENCH_ACCOUNTS_FILE)
    logger.info("%s : %d sociétés ajoutées ou mises à jour", path.name, len(reports))
    return True


def _update_america(since: date, prices_since: date, today: date, directory: Path) -> bool:
    contact = os.environ.get("SEC_CONTACT", "").strip()
    if not contact:
        raise ValueError("adresse SEC_CONTACT absente")
    companies = sec.download_companies(contact)
    return all(
        [
            _attempt(
                "Comptes américains",
                lambda: _update_american_accounts(contact, companies, today, directory),
            ),
            _attempt(
                "Cours américains",
                lambda: _update_american_prices(contact, companies, prices_since, today, directory),
            ),
            _attempt(
                "Annonces de résultats",
                lambda: _update_american_results(contact, companies, since, today, directory),
            ),
        ]
    )


def _update_american_accounts(
    contact: str, companies: _Companies, today: date, directory: Path
) -> bool:
    path = directory / AMERICAN_ACCOUNTS_FILE
    known = published_sources(path)
    years, quarters = american_accounts.download_accounts(contact, companies, today, known)
    _log_size(write_accounts(years, path))
    if quarters:
        _log_size(write_quarters(quarters, directory / AMERICAN_QUARTERS_FILE))
    return bool(years and quarters)


def _update_american_prices(
    contact: str, companies: _Companies, since: date, today: date, directory: Path
) -> bool:
    tickers = {ticker for codes in companies.values() for ticker in codes}
    first = min(since, today - timedelta(_AMERICAN_PRICES_DAYS))
    found = american_prices.download_prices(contact, first, today, tickers)
    for label, rows in found.by_half.items():
        _log_size(write_american_prices(label, rows, directory))
    fresh = _attempt(
        "Cours frais des actions américaines",
        lambda: _update_fresh_prices(found.tickers, since, today, directory),
    )
    return bool(found.by_half) and found.complete and fresh


def _update_fresh_prices(
    tickers: Mapping[str, str], since: date, today: date, directory: Path
) -> bool:
    key = os.environ.get("SPARCERO_API_KEY", "").strip()
    if not key:
        raise ValueError("clé SPARCERO_API_KEY absente")
    prices = sparcero_prices.download_prices(key, tickers, since, today)
    for path in write_prices(prices, directory):
        _log_size(path)
    traded = {price.isin: tickers[price.isin] for price in prices}
    if traded:
        _log_size(write_american_tickers(traded, directory / AMERICAN_TICKERS_FILE))
    return bool(traded)


def _update_american_results(
    contact: str, companies: _Companies, since: date, today: date, directory: Path
) -> bool:
    known = published_result_days(directory)
    for day, releases in american_results.download_releases(
        contact, companies, since, today, known
    ):
        _log_size(write_releases(day, releases, directory))
    return True


def _log_size(path: Path) -> None:
    logger.info("%s : %d octets", path.name, path.stat().st_size)


if __name__ == "__main__":
    raise SystemExit(main())
