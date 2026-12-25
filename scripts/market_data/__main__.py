"""Prépare les fichiers communs du Portfolio : cours d'Euronext, comptes français et américains.

Usage :
    python -m scripts.market_data dossier_de_sortie
    python -m scripts.market_data dossier_de_sortie --accounts-since 2026-01-01   # 1re fois

La SEC exige une adresse e-mail de contact pour les comptes américains : variable
d'environnement `SEC_CONTACT`.
"""

from __future__ import annotations

import argparse
import logging
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from scripts.market_data import american_accounts, euronext_prices, french_accounts
from scripts.market_data.publish import (
    AMERICAN_ACCOUNTS_FILE,
    FRENCH_ACCOUNTS_FILE,
    published_sources,
    write_accounts,
    write_notice,
    write_prices,
)
from scripts.market_data.web import DownloadError

logger = logging.getLogger(__name__)

# Plus d'un jour : une nuit ratée se rattrape toute seule.
_ACCOUNTS_DAYS = 10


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
        "--accounts-since", type=date.fromisoformat, default=today - timedelta(_ACCOUNTS_DAYS)
    )
    options = parser.parse_args()
    options.directory.mkdir(parents=True, exist_ok=True)

    prices, missing = euronext_prices.download_closing_prices(today)
    for path in write_prices(prices, options.directory):
        logger.info("%s : %d octets", path.name, path.stat().st_size)
    french_read = _update_french_accounts(options.accounts_since, today, options.directory)
    american_read = _update_american_accounts(today, options.directory)
    notices = (
        euronext_prices.NOTICE.format(year=today.year),
        french_accounts.NOTICE,
        american_accounts.NOTICE,
    )
    write_notice(notices, options.directory)
    return 0 if prices and not missing and french_read and american_read else 1


def _update_french_accounts(since: date, today: date, directory: Path) -> bool:
    try:
        filings = french_accounts.list_filings(since)
    except (DownloadError, ValueError) as error:
        logger.error("Comptes français non mis à jour : %s", error)
        return False
    reports = french_accounts.read_companies(filings, today)
    path = write_accounts(reports, directory / FRENCH_ACCOUNTS_FILE)
    logger.info("%s : %d sociétés ajoutées ou mises à jour", path.name, len(reports))
    return True


def _update_american_accounts(today: date, directory: Path) -> bool:
    contact = os.environ.get("SEC_CONTACT", "").strip()
    if not contact:
        logger.error("Comptes américains non mis à jour : adresse SEC_CONTACT absente")
        return False
    path = directory / AMERICAN_ACCOUNTS_FILE
    try:
        reports = american_accounts.download_accounts(contact, today, published_sources(path))
    except (DownloadError, ValueError) as error:
        logger.error("Comptes américains non mis à jour : %s", error)
        return False
    write_accounts(reports, path)
    logger.info("%s : %d octets", path.name, path.stat().st_size)
    return bool(reports)


if __name__ == "__main__":
    raise SystemExit(main())
