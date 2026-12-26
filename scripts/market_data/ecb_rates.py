"""Taux de change du jour, publiés par la Banque centrale européenne.

Ils ne servent qu'à comparer la taille de sociétés qui comptent en devises différentes. Aucun n'est
publié ni montré.
"""

from __future__ import annotations

import math
import re
from datetime import date, timedelta

from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import download

NOTICE = "Source: ECB statistics."

_HOST = "www.ecb.europa.eu"
_URL = f"https://{_HOST}/stats/eurofxref/eurofxref-daily.xml"
_MAX_BYTES = 1_000_000
# Le fichier tient en une ligne par devise : inutile d'ouvrir un XML venu d'ailleurs pour cela.
_DAY = re.compile(r"<Cube time=['\"](\d{4}-\d{2}-\d{2})['\"]>")
_RATE = re.compile(r"<Cube currency=['\"]([A-Z]{3})['\"] rate=['\"](\d+(?:\.\d+)?)['\"]\s*/>")
_EURO = "EUR"
# La BCE suit une trentaine de devises. Nettement moins, et le fichier est coupé.
_FEWEST_CURRENCIES = 20
# Un week-end de Pâques dure quatre jours, et le taux du jour sort vers 16 h.
_OLDEST = timedelta(days=7)


def download_rates(today: date, report: SourceReport) -> dict[str, float]:
    """Lit les derniers taux.

    Args:
        today: Jour en cours.
        report: Compte rendu à remplir.

    Returns:
        Unités de chaque devise pour un euro. L'euro y est aussi, à 1.

    Raises:
        DownloadError: La BCE ne répond pas.
        ValueError: Le fichier est ancien, ou n'a pas le format attendu.
    """
    text = download(_URL, _HOST, _MAX_BYTES).read().decode("utf-8", "replace")
    days = _DAY.findall(text)
    if len(days) != 1:
        raise ValueError("taux de la BCE sans date")
    day = date.fromisoformat(days[0])
    if not timedelta(0) <= today - day <= _OLDEST:
        raise ValueError(f"taux de la BCE du {day}")
    rates = {currency: float(rate) for currency, rate in _RATE.findall(text)}
    if len(rates) < _FEWEST_CURRENCIES or not all(0 < r < math.inf for r in rates.values()):
        raise ValueError(f"taux de la BCE incomplets : {len(rates)} devises")
    report.measure(currencies=len(rates), last_day=day.isoformat())
    return {_EURO: 1.0, **rates}
