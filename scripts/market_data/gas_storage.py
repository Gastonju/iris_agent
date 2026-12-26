"""Gaz en réserve aux États-Unis, publié chaque semaine par l'agence américaine de l'énergie."""

from __future__ import annotations

import json
from datetime import date

from modules.portfolio.entities.economy import GasStorage
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import download

NOTICE = "Natural gas storage: U.S. Energy Information Administration."

_HOST = "ir.eia.gov"
_URL = f"https://{_HOST}/ngs/wngsr.json"
_MAX_BYTES = 1_000_000
_WHOLE_COUNTRY = "total lower 48 states"
_DIGITS = 4


def read_gas_storage(report: SourceReport) -> GasStorage:
    """Lit la réserve de la semaine, et son écart avec la moyenne des cinq années d'avant.

    Args:
        report: Compte rendu à remplir.

    Raises:
        DownloadError: L'agence ne répond pas.
        ValueError: Sa réponse n'a pas le format attendu.
    """
    file = download(_URL, _HOST, _MAX_BYTES, redirects_to_itself=True)
    try:
        answer = json.loads(file.read().decode("utf-8-sig"))
        country = next(row for row in answer["series"] if row["name"] == _WHOLE_COUNTRY)
        usual = float(country["calculated"]["5yr-avg"])
        day, stored = max((date.fromisoformat(day), float(value)) for day, value in country["data"])
    except (LookupError, StopIteration, TypeError) as error:
        raise ValueError("relevé des réserves de gaz illisible") from error
    if not (usual > 0 and stored > 0):
        raise ValueError("réserves de gaz impossibles")
    report.measure(last_day=day.isoformat())
    return GasStorage(day, round(stored / usual - 1, _DIGITS))
