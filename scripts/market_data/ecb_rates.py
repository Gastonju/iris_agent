"""Taux de change officiels, publiés par la Banque centrale européenne.

Ils servent à comparer la taille de sociétés qui comptent en devises différentes, à passer les cours
dans une autre devise, chacun au taux de son jour, et à séparer dans un portefeuille ce qui vient du
titre de ce qui vient de sa monnaie. Ils sont republiés sans arrondi ni calcul, pour les
devises que la BCE suit encore : seule la mise en forme du fichier est propre à Iris.
"""

from __future__ import annotations

import csv
import io
import math
import zipfile
from collections.abc import Iterable
from datetime import date, timedelta

from modules.portfolio.entities.currency import Currency
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import DAMAGED_ARCHIVE, download

NOTICE = "Source: ECB statistics."

_HOST = "www.ecb.europa.eu"
_URL = f"https://{_HOST}/stats/eurofxref/eurofxref-hist.zip"
_FILE = "eurofxref-hist.csv"
_MAX_BYTES = 5_000_000
_MAX_FILE_BYTES = 20_000_000
# Les cours que le projet connaît commencent le 10 septembre 2025.
FIRST_PRICES = date(2025, 9, 1)
# La BCE suit une trentaine de devises. Nettement moins, et le fichier est coupé.
_FEWEST_CURRENCIES = 20
_UNKNOWN = "N/A"
# Un week-end de Pâques dure quatre jours, et le taux du jour sort vers 16 h.
_OLDEST = timedelta(days=7)


def download_rates(today: date, report: SourceReport) -> dict[date, dict[str, float]]:
    """Lit les taux de chaque jour depuis la naissance de l'euro, en 1999.

    Args:
        today: Jour en cours.
        report: Compte rendu à remplir.

    Returns:
        Pour chaque jour connu, les unités de chaque devise pour un euro. L'euro y est aussi, à 1.

    Raises:
        DownloadError: La BCE ne répond pas.
        ValueError: Le fichier est ancien, ou n'a pas le format attendu.
    """
    rates = dict(_read_days(csv.DictReader(io.StringIO(_read_file()))))
    if not rates:
        raise ValueError("taux de la BCE sans date")
    last = max(rates)
    if not timedelta(0) <= today - last <= _OLDEST:
        raise ValueError(f"taux de la BCE du {last}")
    report.measure(days=len(rates), currencies=len(rates[last]) - 1, last_day=last.isoformat())
    return rates


def _read_file() -> str:
    try:
        with (
            download(_URL, _HOST, _MAX_BYTES) as archive,
            zipfile.ZipFile(archive) as files,
        ):
            if files.getinfo(_FILE).file_size > _MAX_FILE_BYTES:
                raise ValueError("taux de la BCE : contenu trop gros")
            return files.read(_FILE).decode("utf-8")
    except (*DAMAGED_ARCHIVE, KeyError) as error:
        raise ValueError("taux de la BCE : archive abîmée") from error


def _read_days(rows: Iterable[dict[str, str]]) -> Iterable[tuple[date, dict[str, float]]]:
    for row in rows:
        day = date.fromisoformat(row["Date"]) if row.get("Date") else None
        if day is None:
            continue
        # La ligne finit par une virgule : sa dernière colonne n'a ni nom ni valeur.
        known = {
            name: float(text)
            for name, text in row.items()
            if name and name != "Date" and text and text != _UNKNOWN
        }
        if len(known) < _FEWEST_CURRENCIES or Currency.DOLLAR not in known:
            raise ValueError(f"taux de la BCE incomplets le {day}")
        if not all(0 < rate < math.inf for rate in known.values()):
            raise ValueError(f"taux de la BCE impossible le {day}")
        yield day, {Currency.EURO: 1.0, **known}
