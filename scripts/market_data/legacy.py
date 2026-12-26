"""Reprise des fichiers déposés avant l'arrivée du manifeste. Ne sert qu'à la première édition.

Euronext ne redonne que les deux dernières séances : sans cette reprise, les cours des premières
nuits seraient perdus. Les anciens fichiers restent en ligne, intacts. À supprimer une fois la
première édition publiée.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from modules.portfolio.entities.daily_price import DailyPrice
from scripts.market_data.datasets import (
    AMERICAN_RELEASES,
    EURONEXT_PRICES,
    SPARCERO_PRICES,
    Family,
)
from scripts.market_data.publish import read_json, write_json, write_prices

_PRICES = re.compile(r"prices-(\d{4}-\d\d-\d\d)\.csv\.gz")
_RELEASES = re.compile(r"results-us-(\d{4}-\d\d-\d\d)\.json\.gz")
_ACCOUNTS = re.compile(r"accounts(-us)?\.json\.gz")
# Bourses d'Euronext dans ces fichiers. Toutes les autres venaient de Sparcero.
_EURONEXT_VENUES = frozenset(
    "ALXB ALXP BGEM ENXL ETFP ETLX EXGM MERK MIVX MLXB MTAA XAMC XAMS XBRU XESM XLIS XMLI XMSM"
    " XOAS XOSL XPAR XPMC".split()
)


def is_legacy(file_name: str) -> bool:
    """Vrai pour un ancien fichier dont le contenu est à reprendre."""
    return any(shape.fullmatch(file_name) for shape in (_PRICES, _RELEASES, _ACCOUNTS))


def convert(directory: Path) -> None:
    """Range le contenu des anciens fichiers de ce dossier dans les nouveaux.

    Args:
        directory: Dossier où les anciens fichiers viennent d'être téléchargés.
    """
    prices: dict[Family, list[DailyPrice]] = defaultdict(list)
    for path in sorted(directory.iterdir()):
        if found := _PRICES.fullmatch(path.name):
            for price in _read_prices(path, date.fromisoformat(found[1])):
                ours = price.venue in _EURONEXT_VENUES
                prices[EURONEXT_PRICES if ours else SPARCERO_PRICES].append(price)
        elif found := _RELEASES.fullmatch(path.name):
            month = directory / AMERICAN_RELEASES.file_name(found[1][:7])
            releases = json.loads(gzip.decompress(path.read_bytes()))
            write_json(month, read_json(month) | {found[1]: {"missed": [], "releases": releases}})
        else:
            continue
        path.unlink()
    for family, rows in prices.items():
        write_prices(rows, family, directory)


def _read_prices(path: Path, day: date) -> list[DailyPrice]:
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
