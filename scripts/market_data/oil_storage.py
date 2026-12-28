"""Pétrole en réserve aux États-Unis, publié chaque semaine par l'agence américaine de l'énergie."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date

from modules.portfolio.adapters.workbook import Limits, read_workbook
from modules.portfolio.entities.broker_statement import BrokerFileError
from modules.portfolio.entities.economy import EconomyBook, Storage
from modules.portfolio.use_cases.read_cells import Cell
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import DAMAGED_ARCHIVE, download

NOTICE = "Petroleum stocks: U.S. Energy Information Administration."

_HOST = "ir.eia.gov"
_URL = f"https://{_HOST}/wpsr/psw01.2.xlsx"
# Bien plus que le fichier de décembre 2026 : 794 Ko, et une feuille de 2 311 lignes.
_MAX_BYTES = 5_000_000
_LIMITS = Limits(sheet_bytes=20_000_000, rows=10_000, cells=200_000, parts_of_a_row=10_000)
_SHEET = "Data 1"
# Début de la ligne des codes. L'agence déplace ses colonnes : seul leur code les désigne.
_CODES = "Sourcekey"
# Brut des sociétés, sans la réserve de l'État.
_COMPANIES = "WCESTUS1"
_STATE = "WCSSTUS1"
_YEARS = 5
_MOST_DAYS_APART = 4
_DIGITS = 4


def read_oil_storage(today: date, report: SourceReport) -> EconomyBook:
    """Lit les deux réserves de la semaine, et leur écart avec la moyenne des cinq années d'avant.

    Args:
        today: Jour en cours : aucun relevé ne peut être daté d'après.
        report: Compte rendu à remplir.

    Returns:
        Un livre où seules `oil` et `oil_emergency` sont remplies.

    Raises:
        DownloadError: L'agence ne répond pas.
        ValueError: Son classeur n'a pas le format attendu, ou l'une des réserves est impossible.
    """
    with download(_URL, _HOST, _MAX_BYTES, redirects_to_itself=True) as file:
        try:
            rows = read_workbook(file, _LIMITS, _SHEET)
        except (*DAMAGED_ARCHIVE, BrokerFileError) as error:
            raise ValueError("classeur des réserves de pétrole illisible") from error
    companies, state = (_storage(code, _weeks(rows, code), today) for code in (_COMPANIES, _STATE))
    report.measure(last_day=companies.day.isoformat())
    return EconomyBook(oil=companies, oil_emergency=state)


def _weeks(rows: Sequence[Sequence[Cell]], code: str) -> dict[date, Cell]:
    """Ce qui est écrit chaque semaine dans la colonne de ce code, cases absentes exceptées."""
    start = next((rank for rank, row in enumerate(rows) if row and row[0] == _CODES), None)
    if start is None or code not in rows[start]:
        raise ValueError(f"colonne {code} absente")
    column = rows[start].index(code)
    weeks: dict[date, Cell] = {}
    # La ligne qui suit les codes est celle des titres.
    for row in rows[start + 2 :]:
        if column >= len(row) or row[column] == "":
            continue
        if not isinstance(day := row[0], date):
            raise ValueError(f"relevé de {code} sans date")
        weeks[day] = row[column]
    if not weeks:
        raise ValueError(f"aucun relevé de {code}")
    return weeks


def _storage(code: str, weeks: Mapping[date, Cell], today: date) -> Storage:
    last = max(weeks)
    if last > today:
        raise ValueError(f"relevé de {code} daté du {last}")
    before = [_amount(code, weeks, _nearest(code, weeks, last, back + 1)) for back in range(_YEARS)]
    gap = _amount(code, weeks, last) / (sum(before) / _YEARS) - 1
    # Le double de d'habitude : la source a sans doute changé d'unité.
    if gap > 1:
        raise ValueError(f"réserve impossible pour {code}")
    return Storage(last, round(gap, _DIGITS))


def _nearest(code: str, weeks: Mapping[date, Cell], last: date, years: int) -> date:
    """Relevé le plus proche du même jour, tant d'années plus tôt."""
    # Le 29 février n'existe qu'un an sur quatre : le 28 le remplace les autres années.
    day = 28 if (last.month, last.day) == (2, 29) else last.day
    wanted = date(last.year - years, last.month, day)
    found = min(weeks, key=lambda week: abs(week - wanted))
    if abs(found - wanted).days > _MOST_DAYS_APART:
        raise ValueError(f"aucun relevé de {code} vers le {wanted}")
    return found


def _amount(code: str, weeks: Mapping[date, Cell], day: date) -> float:
    amount = weeks[day]
    if not isinstance(amount, float) or not 0 < amount < math.inf:
        raise ValueError(f"réserve impossible pour {code} le {day}")
    return amount
