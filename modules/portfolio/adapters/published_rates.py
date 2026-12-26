"""Écriture et relecture des taux de change de la BCE, tels qu'elle les publie.

Elle permet de les redonner si la source est citée et si rien n'est modifié : aucun n'est arrondi.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from datetime import date
from itertools import pairwise
from typing import Any

from modules.portfolio.adapters.typed_json import require
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.rate_book import RateBook

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 1
_CODE = re.compile(r"[A-Z]{3}")


class UnreadableRates(ValueError):
    """Le fichier des taux de change n'a pas la forme attendue."""


def write_rates(rates: Mapping[date, Mapping[str, float]]) -> dict[str, Any]:
    """Prépare les taux pour un fichier JSON : ceux des devises encore suivies aujourd'hui.

    Args:
        rates: Unités de chaque devise pour un euro, par jour. L'euro peut y être, à 1.
    """
    days = sorted(rates)
    followed = [name for name in rates[days[-1]] if name != Currency.EURO]
    return {
        "version": VERSION,
        "days": [day.isoformat() for day in days],
        "rates": {name: [rates[day].get(name) for day in days] for name in followed},
    }


def read_rates(content: Any, today: date) -> RateBook:
    """Relit les taux, et refuse tout le fichier si un seul est impossible.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Raises:
        UnreadableRates: Le fichier est abîmé, vide, ou d'une version inconnue.
    """
    try:
        require(set(content) == {"version", "days", "rates"}, "champs inattendus")
        require(content["version"] == VERSION, "version inconnue")
        days = tuple(map(date.fromisoformat, content["days"]))
        require(bool(days) and days[-1] <= today, "dates impossibles")
        require(all(before < after for before, after in pairwise(days)), "dates en désordre")
        rates = {name: tuple(values) for name, values in content["rates"].items()}
        missing = {*Currency} - {Currency.EURO} - rates.keys()
        require(not missing, "devise absente")
        for name, values in rates.items():
            require(bool(_CODE.fullmatch(name)), "devise inconnue")
            require(len(values) == len(days) and values[-1] is not None, "taux absents")
            require(
                all(
                    value is None or (type(value) in (int, float) and 0 < value < math.inf)
                    for value in values
                ),
                "taux impossible",
            )
    except (AttributeError, LookupError, TypeError, ValueError) as error:
        raise UnreadableRates(f"{type(error).__name__} : {error}") from error
    return RateBook(days, rates)
