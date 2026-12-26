"""Titres de presse du monde entier, relevés toutes les quinze minutes par GDELT.

GDELT permet tout usage de ses données, même commercial, et de les redonner, avec la mention
`NOTICE` et un lien. Les titres, eux, restent à leurs journaux : Iris les compte, et n'en montre que
quelques-uns, chacun avec le lien vers son article. Le texte des articles n'est jamais lu.
"""

from __future__ import annotations

import html
import io
import logging
import re
import zipfile
import zlib
from collections.abc import Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime

from scripts.market_data.web import DownloadError, download

logger = logging.getLogger(__name__)

NOTICE = "Press titles found by The GDELT Project (https://www.gdeltproject.org/)."

_HOST = "storage.googleapis.com"
_FOLDER = f"https://{_HOST}/data.gdeltproject.org/gdeltv2"
_AT_ONCE = 8
_MAX_BYTES = 60_000_000
_MAX_TEXT_BYTES = 400_000_000
# Colonnes d'un relevé GKG 2.1, qui en a 27 et pas de ligne de titres.
_SITE, _ADDRESS, _EXTRAS = 3, 4, 26
_TITLE = re.compile(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>")
_SITE_SHAPE = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+")
_NOT_PRINTED = re.compile(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]+")
_SITE_NAME = re.compile(r"\s+[|–—-]\s+([^|–—]+)$")
# Plus court, c'est le nom du site. Plus long, c'est un paragraphe.
_SHORTEST_TITLE, _LONGEST_TITLE = 25, 200


@dataclass(frozen=True)
class PressTitle:
    """Un article, sans son texte."""

    site: str
    address: str
    text: str


def read_titles(moments: Sequence[datetime]) -> Iterator[tuple[datetime, list[PressTitle] | None]]:
    """Lit les relevés de plusieurs quarts d'heure, dans l'ordre demandé.

    Args:
        moments: Débuts de quart d'heure, à l'heure universelle.

    Yields:
        Chaque moment et ses titres, `None` si GDELT n'a pas ce relevé.
    """
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        yield from zip(moments, pool.map(_read_file, moments), strict=True)


def same_story(text: str) -> str:
    """Clé commune aux copies d'un même titre : des dizaines de sites reprennent une dépêche."""
    return " ".join(re.findall(r"\w+", text.lower()))[:80]


def _read_file(moment: datetime) -> list[PressTitle] | None:
    name = f"{moment:%Y%m%d%H%M%S}.gkg.csv"
    try:
        with (
            download(f"{_FOLDER}/{name}.zip", _HOST, _MAX_BYTES) as archive,
            zipfile.ZipFile(archive) as files,
        ):
            if files.getinfo(name).file_size > _MAX_TEXT_BYTES:
                raise ValueError("contenu trop gros")
            with files.open(name) as rows:
                return list(_read_rows(io.TextIOWrapper(rows, "utf-8", "replace", newline="\n")))
    except (DownloadError, zipfile.BadZipFile, zlib.error, KeyError, ValueError) as error:
        logger.warning("GDELT, relevé %s : %s", name, error)
        return None


def _read_rows(rows: Iterable[str]) -> Iterator[PressTitle]:
    for row in rows:
        fields = row.rstrip("\n").split("\t")
        found = _TITLE.search(fields[_EXTRAS]) if len(fields) > _EXTRAS else None
        if found is None:
            continue
        site, address = fields[_SITE].lower(), fields[_ADDRESS]
        text = _without_site_name(_clean(found[1]), site)
        if _SHORTEST_TITLE <= len(text) <= _LONGEST_TITLE and _SITE_SHAPE.fullmatch(site):
            yield PressTitle(site, address, text)


def _clean(text: str) -> str:
    # Certains sites codent deux fois leurs caractères : « &amp;#8217; ».
    plain = html.unescape(html.unescape(text))
    return " ".join(_NOT_PRINTED.sub(" ", plain).split())


def _without_site_name(text: str, site: str) -> str:
    """Retire « | Nom du site » de la fin d'un titre."""
    cut = _SITE_NAME.search(text)
    if cut is None:
        return text
    name = "".join(filter(str.isalnum, cut[1].lower()))
    short = "".join(filter(str.isalnum, site.rpartition(".")[0]))
    return text[: cut.start()] if name and (name in short or short in name) else text
