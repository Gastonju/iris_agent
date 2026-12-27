"""Métier et pays des sociétés qui déposent leurs comptes à la SEC.

Chaque trimestre, la SEC range les chiffres de tous les rapports déposés dans une archive, avec une
fiche par rapport : numéro de la société, code du métier (SIC) et pays. Seules ces fiches sont lues
ici, les chiffres viennent d'ailleurs. La SEC prévient que ces fichiers peuvent contenir des erreurs
et ne remplacent pas les rapports eux-mêmes.
"""

from __future__ import annotations

import csv
import io
import logging
import re
import zipfile
import zlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import IO

from scripts.market_data.run_report import SourceReport
from scripts.market_data.sec import HOST, MAX_LIST_BYTES
from scripts.market_data.web import DownloadError, download

logger = logging.getLogger(__name__)

_PAGE_URL = f"https://{HOST}/data-research/sec-markets-data/financial-statement-data-sets"
_LINK = re.compile(r'href="(/files/[\w/.-]*financial-statement-data-sets/(\d{4}q[1-4])\.zip)"')
_REPORTS_FILE = "sub.txt"
_MAX_DOWNLOAD_BYTES = 400_000_000
_MAX_FILE_BYTES = 50_000_000
# Un an, et un trimestre pour les retardataires : toute société y a déposé un rapport annuel.
_FIRST_QUARTERS = 5
_QUARTER_DAYS = 92
# L'archive d'un trimestre sort dans les semaines qui suivent. Au-delà, il manque vraiment.
_LATE_DAYS = 60
_SIC = re.compile(r"\d{4}")
_COUNTRY = re.compile(r"[A-Z]{2}")


@dataclass(frozen=True)
class CompanyProfile:
    """Fiche d'une société, d'après son rapport le plus récent.

    Attributes:
        cik: Numéro de la société à la SEC.
        sic: Code américain de son métier, en quatre chiffres. Vide pour une société
            d'investissement, à qui la SEC n'en donne pas.
        country: Pays où elle est constituée ; à défaut, celui de ses bureaux. Vide si aucun des
            deux n'est écrit.
        filed: Jour du dépôt de ce rapport.
    """

    cik: int
    sic: str
    country: str
    filed: date


def download_profiles(
    contact: str, last_day: date | None, today: date, report: SourceReport
) -> list[CompanyProfile]:
    """Lit les trimestres pas encore lus, du plus ancien au plus récent.

    Un trimestre illisible arrête la lecture : les suivants attendront, sinon il serait oublié.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        last_day: Dépôt le plus récent déjà lu, `None` la première fois.
        today: Date du jour.
        report: Compte rendu à remplir.

    Returns:
        Une fiche par société qui a déposé un rapport dans ces trimestres.

    Raises:
        DownloadError: La page des fichiers ne répond pas.
        ValueError: Elle ne cite plus aucun fichier.
    """
    page = download(_PAGE_URL, HOST, MAX_LIST_BYTES, contact).read().decode("utf-8", "replace")
    links = {quarter: path for path, quarter in _LINK.findall(page)}
    if not links:
        raise ValueError("page des fiches de la SEC illisible")
    newest = max(links)
    if (today - _quarter_start(newest)).days > 2 * _QUARTER_DAYS + _LATE_DAYS:
        report.miss(f"aucun trimestre après {newest}")
    if last_day is None:
        wanted = sorted(links)[-_FIRST_QUARTERS:]
    else:
        wanted = sorted(quarter for quarter in links if quarter > _quarter_of(last_day))
    found: dict[int, CompanyProfile] = {}
    read = 0
    for quarter in wanted:
        try:
            url = f"https://{HOST}{links[quarter]}"
            with download(url, HOST, _MAX_DOWNLOAD_BYTES, contact) as archive:
                profiles = list(_read_profiles(archive))
        except (DownloadError, ValueError) as error:
            logger.error("Fiches de %s absentes : %s", quarter, error)
            report.miss(f"trimestre {quarter} illisible")
            break
        read += 1
        for profile in profiles:
            known = found.get(profile.cik)
            if known is None or profile.filed >= known.filed:
                found[profile.cik] = profile
    report.measure(quarters_read=read, newest_quarter=newest)
    return list(found.values())


def _quarter_of(day: date) -> str:
    return f"{day.year}q{(day.month + 2) // 3}"


def _quarter_start(quarter: str) -> date:
    year, number = quarter.split("q")
    return date(int(year), 3 * int(number) - 2, 1)


def _read_profiles(archive: IO[bytes]) -> Iterator[CompanyProfile]:
    """Fiches utilisables d'une archive.

    Raises:
        ValueError: Ce n'est pas l'archive attendue.
    """
    try:
        with zipfile.ZipFile(archive) as files:
            if files.getinfo(_REPORTS_FILE).file_size > _MAX_FILE_BYTES:
                raise ValueError("contenu trop gros")
            text = files.read(_REPORTS_FILE).decode("utf-8")
    except (zipfile.BadZipFile, zlib.error, KeyError) as error:
        raise ValueError("archive abîmée") from error
    table = csv.DictReader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE)
    if not {"cik", "sic", "countryinc", "countryba", "filed"} <= set(table.fieldnames or ()):
        raise ValueError("colonnes inattendues")
    for row in table:
        if profile := _read_profile(row):
            yield profile


def _read_profile(row: Mapping[str, str | None]) -> CompanyProfile | None:
    """Une fiche, ou `None` si elle ne dit rien d'utile."""
    sic = _only(_SIC, row["sic"])
    country = _only(_COUNTRY, row["countryinc"] or row["countryba"])
    if not (sic or country):
        return None
    try:
        filed = datetime.strptime(row["filed"] or "", "%Y%m%d").date()
        cik = int(row["cik"] or "")
    except ValueError:
        return None
    return CompanyProfile(cik, sic, country, filed)


def _only(shape: re.Pattern[str], text: str | None) -> str:
    """Ce texte s'il a la forme attendue, vide sinon."""
    return text if text and shape.fullmatch(text) else ""
