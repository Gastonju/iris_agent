"""Ventes de chaque mois des sociétés cotées à Taïwan, données par ses deux bourses.

Elles ne donnent que le dernier mois : chaque nuit l'ajoute à ceux déjà gardés. Les sociétés ont
jusqu'au 10 pour déclarer le mois d'avant ; les deux listes de novembre 2026 sont datées du 17.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import DownloadError, download

logger = logging.getLogger(__name__)

# Sans cette mention, la licence est réputée n'avoir jamais été accordée. Elle est due aussi pour
# tout ce qui est calculé d'après ces ventes.
NOTICE = (
    "Securities and Futures Bureau, Financial Supervisory Commission, Executive Yuan, R.O.C.,"
    " {year} — Monthly Summary of Operating Income of Listed Companies; List of monthly operating"
    " revenues for over-the-counter companies. The Open Data is made available to the public under"
    " the Open Government Data License, User can make use of it when complying to the condition and"
    " obligation of its terms. Open Government Data License: https://data.gov.tw/license"
)

# Le site que donne la fiche officielle de chaque liste : c'est lui que couvre la licence. Python
# 3.11, celui de la nuit, accepte son certificat ; Python 3.13 le refuse, car il y manque
# l'identifiant de clé. Ne jamais couper la vérification pour autant.
_HOST = "mopsfin.twse.com.tw"
# La plus grosse des deux listes fait 0,2 Mo, et a 14 colonnes. Chaque ligne courte étant complétée
# jusqu'au bout de l'en-tête, un en-tête géant occuperait toute la nuit.
_MAX_BYTES = 5_000_000
_MOST_COLUMNS = 50
# Une semaine de plus que d'habitude, pour les jours fériés du Nouvel An lunaire : le 25 passé, le
# mois d'avant doit être là, et complet.
_DELAY = timedelta(days=25)
_FIRST_YEAR = 1911
_MONTH_SHAPE = re.compile(r"([0-9]{3})(0[1-9]|1[0-2])")
_COMPANY_SHAPE = re.compile(r"[0-9A-Z]{4,6}")
# Le plus gros montant de novembre 2026 a dix chiffres.
_AMOUNT_SHAPE = re.compile(r"-?[0-9]{1,11}")
_LONGEST_TEXT = 40
# Un tableur lirait une formule dans un nom qui commence ainsi.
_FORMULA_STARTS = "=+-@"

_MONTH = "資料年月"
_COMPANY = "公司代號"
_NAME = "公司名稱"
_BUSINESS = "產業別"
_SALES = "營業收入-當月營收"
_YEAR_BEFORE = "營業收入-去年當月營收"
_FIELDS = {_MONTH, _COMPANY, _NAME, _BUSINESS, _SALES, _YEAR_BEFORE}


@dataclass(frozen=True)
class _Market:
    """Une bourse, et le moins de sociétés que compte un mois complet."""

    name: str
    table: str
    fewest: int


# 1 090 et 900 sociétés en novembre 2026.
_MARKETS = (_Market("twse", "t187ap05_L", 1_000), _Market("tpex", "t187ap05_O", 800))


@dataclass(frozen=True)
class MonthlySales:
    """Ventes d'une société pendant un mois, dans l'ordre des colonnes du fichier publié.

    Attributes:
        month: Premier jour du mois.
        market: Sa bourse, `twse` ou `tpex`.
        company: Son code, qui ne sert qu'à elle sur les deux bourses.
        name: Son nom, en chinois.
        business: Son métier, en chinois.
        sales: Ses ventes, en milliers de dollars de Taïwan. Zéro si elle dit n'avoir rien vendu,
            négatives pour une maison de titres qui y compte ses pertes en bourse.
        sales_year_before: Celles du même mois un an avant. `None` si la bourse écrit zéro : elle
            l'écrit aussi pour une société qui n'existait pas encore.
    """

    month: date
    market: str
    company: str
    name: str
    business: str
    sales: int
    sales_year_before: int | None


def read_sales(today: date, report: SourceReport) -> list[MonthlySales]:
    """Lit le dernier mois des deux bourses. L'une en panne n'empêche pas de lire l'autre.

    Args:
        today: Jour en cours.
        report: Compte rendu à remplir.

    Raises:
        ValueError: Aucune des deux n'a donné de liste utilisable.
    """
    found: list[MonthlySales] = []
    for market in _MARKETS:
        try:
            found += _read_market(market, today, report)
        except (DownloadError, ValueError, csv.Error) as error:
            report.miss(f"{market.name} : {error}")
    if not found:
        raise ValueError("aucune vente lue")
    return found


def read_archive(text: str) -> list[MonthlySales]:
    """Relit le fichier publié, sans rien laisser passer d'abîmé.

    Args:
        text: Le tableau, avec son en-tête.

    Raises:
        ValueError: Une ligne n'a pas le format attendu.
    """
    rows = csv.reader(io.StringIO(text))
    next(rows, None)
    return [
        MonthlySales(
            date.fromisoformat(month),
            market,
            company,
            name,
            business,
            _number(sales),
            _year_before(before),
        )
        for month, market, company, name, business, sales, before in rows
    ]


def _read_market(market: _Market, today: date, report: SourceReport) -> list[MonthlySales]:
    """Lit la liste d'une bourse. Une ligne refusée est comptée, et n'arrête pas les autres.

    Raises:
        DownloadError: La bourse ne répond pas.
        ValueError: Sa réponse n'a pas la forme attendue, ou trop peu de sociétés y sont lisibles.
    """
    file = download(f"https://{_HOST}/opendata/{market.table}.csv", _HOST, _MAX_BYTES)
    rows = csv.DictReader(io.StringIO(file.read().decode("utf-8-sig")))
    columns = rows.fieldnames or ()
    if len(columns) > _MOST_COLUMNS or not _FIELDS.issubset(columns):
        raise ValueError("colonnes inattendues")
    oldest, newest = _month_before(today - _DELAY), _month_before(today)
    found: list[MonthlySales] = []
    refused: Counter[str] = Counter()
    for row in rows:
        try:
            found.append(_read_row(row, market.name, oldest, newest))
        except ValueError as error:
            refused[str(error)] += 1
    reasons = ", ".join(f"{reason} {count}" for reason, count in refused.items()) or "aucune"
    logger.info("%s, lignes refusées : %s", market.name, reasons)
    companies = len({sales.company for sales in found})
    last = max((sales.month for sales in found), default=oldest)
    # Un mois plus récent que `oldest` se remplit peut-être encore : peu de sociétés y est normal.
    if not found or (last == oldest and companies < market.fewest):
        raise ValueError(f"{companies} sociétés lisibles, lignes refusées : {reasons}")
    measures: dict[str, int | str] = {
        f"{market.name}_month": f"{last:%Y-%m}",
        f"{market.name}_companies": companies,
        f"{market.name}_refused": refused.total(),
    }
    report.measure(**measures)
    return found


def _month_before(day: date) -> date:
    return (day.replace(day=1) - timedelta(days=1)).replace(day=1)


def _read_row(row: dict[Any, Any], market: str, oldest: date, newest: date) -> MonthlySales:
    """Lit une ligne. Les raisons d'un refus ne citent jamais son contenu.

    Raises:
        ValueError: Elle est abîmée, ou son mois n'est pas un de ceux attendus.
    """
    # Coupée, elle donnerait le début d'un montant ; décalée, celui de la colonne d'à côté.
    if None in row or None in row.values():
        raise ValueError("ligne coupée ou décalée")
    month = _month(row[_MONTH])
    if month < oldest:
        raise ValueError("mois trop vieux")
    if month > newest:
        raise ValueError("mois pas encore fini")
    if not _COMPANY_SHAPE.fullmatch(row[_COMPANY]):
        raise ValueError("code illisible")
    return MonthlySales(
        month,
        market,
        row[_COMPANY],
        _text(row[_NAME]),
        _text(row[_BUSINESS]),
        _number(row[_SALES]),
        _year_before(row[_YEAR_BEFORE]),
    )


def _month(value: str) -> date:
    """Premier jour d'un mois écrit dans le calendrier de Taïwan : `11511` est novembre 2026."""
    found = _MONTH_SHAPE.fullmatch(value)
    if found is None:
        raise ValueError("mois illisible")
    return date(int(found[1]) + _FIRST_YEAR, int(found[2]), 1)


def _text(value: str) -> str:
    text = " ".join(value.split())
    if (
        not text
        or len(text) > _LONGEST_TEXT
        or not text.isprintable()
        or text[0] in _FORMULA_STARTS
    ):
        raise ValueError("nom ou métier illisible")
    return text


def _number(value: str) -> int:
    if not _AMOUNT_SHAPE.fullmatch(value):
        raise ValueError("ventes illisibles")
    return int(value)


def _year_before(value: str) -> int | None:
    return (_number(value) or None) if value else None
