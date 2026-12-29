"""Gaz en réserve aux États-Unis, publié chaque semaine par l'agence américaine de l'énergie."""

from __future__ import annotations

import json
import math
from datetime import date, timedelta

from modules.portfolio.entities.economy import Storage
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import download

NOTICE = "Natural gas storage: U.S. Energy Information Administration."

# Le site où l'agence accepte les robots, pour le gaz et pour le pétrole.
HOST = "ir.eia.gov"

_URL = f"https://{HOST}/ngs/wngsr.json"
_MAX_BYTES = 1_000_000
_WHOLE_COUNTRY = "total lower 48 states"
# Un relevé par semaine, publié cinq ou six jours après. Passé vingt jours, il en manque un même si
# l'agence en a sauté un, comme en juin 2022 : la source est en panne.
_OLDEST = timedelta(days=20)
# Hors de ces bornes, la source a sans doute changé d'unité, ou perdu un chiffre. Le plus grand
# écart du pétrole depuis 1987 : 43,5 % de moins, pour la réserve de l'État.
_LOWEST_GAP, _HIGHEST_GAP = -0.8, 1.0
# Bien plus que l'écran n'en montre : arrondi deux fois, un écart peut changer de dixième.
_DIGITS = 6


def read_gas_storage(today: date, report: SourceReport) -> Storage:
    """Lit la réserve de la semaine, et son écart avec la moyenne des cinq années d'avant.

    Args:
        today: Jour en cours.
        report: Compte rendu à remplir.

    Raises:
        DownloadError: L'agence ne répond pas.
        ValueError: Sa réponse n'a pas le format attendu, ou ne change plus.
    """
    file = download(_URL, HOST, _MAX_BYTES, redirects_to_itself=True)
    try:
        answer = json.loads(file.read().decode("utf-8-sig"))
        country = next(row for row in answer["series"] if row["name"] == _WHOLE_COUNTRY)
        usual = float(country["calculated"]["5yr-avg"])
        day, stored = max((date.fromisoformat(day), float(value)) for day, value in country["data"])
    except (LookupError, StopIteration, TypeError) as error:
        raise ValueError("relevé des réserves de gaz illisible") from error
    storage = checked_storage("gaz", day, stored, usual, today)
    report.measure(last_day=day.isoformat())
    return storage


def checked_storage(name: str, day: date, stored: float, usual: float, today: date) -> Storage:
    """Écart d'une réserve avec son niveau habituel. Sert aussi au pétrole.

    Args:
        name: Ce qui est en réserve, pour l'erreur.
        day: Jour du relevé.
        stored: Quantité en réserve ce jour-là.
        usual: Moyenne des cinq années d'avant, à la même date.
        today: Jour en cours.

    Raises:
        ValueError: Le relevé est trop vieux ou daté d'après aujourd'hui, ou l'écart impossible.
    """
    if not timedelta(0) <= today - day <= _OLDEST:
        raise ValueError(f"{name} : relevé daté du {day}")
    gap = stored / usual - 1 if usual > 0 else math.inf
    if not _LOWEST_GAP <= gap <= _HIGHEST_GAP:
        raise ValueError(f"{name} : réserve impossible")
    return Storage(day, round(gap, _DIGITS))
