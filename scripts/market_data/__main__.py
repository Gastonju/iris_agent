"""Prépare les fichiers communs du Portfolio : cours d'Euronext et comptes français.

Usage :
    python -m scripts.market_data dossier_de_sortie
    python -m scripts.market_data dossier_de_sortie --accounts-since 2026-01-01   # 1re fois
"""

from __future__ import annotations

import argparse
import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from scripts.market_data import euronext_prices, french_accounts
from scripts.market_data.publish import write_accounts, write_notice, write_prices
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
    accounts_read = _update_accounts(options.accounts_since, today, options.directory)
    notices = (euronext_prices.NOTICE.format(year=today.year), french_accounts.NOTICE)
    write_notice(notices, options.directory)
    return 0 if prices and not missing and accounts_read else 1


def _update_accounts(since: date, today: date, directory: Path) -> bool:
    try:
        filings = french_accounts.list_filings(since)
    except (DownloadError, ValueError) as error:
        logger.error("Comptes français non mis à jour : %s", error)
        return False
    reports = french_accounts.read_companies(filings, today)
    path = write_accounts(reports, directory)
    logger.info("%s : %d sociétés ajoutées ou mises à jour", path.name, len(reports))
    return True


if __name__ == "__main__":
    raise SystemExit(main())
