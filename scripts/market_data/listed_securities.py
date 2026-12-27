"""Liste des actions et des ETF échangés en Europe, avec leur code ISIN et leur nom.

Chaque bourse d'Europe doit déclarer ses titres à l'ESMA, l'autorité européenne des marchés, qui
publie la liste complète chaque samedi. Un titre y revient une fois par bourse, avec un nom écrit
différemment à chaque fois : un seul est gardé ici, le plus lisible.
"""

from __future__ import annotations

import json
import logging
import re
import zipfile
import zlib
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import IO, Any, NoReturn
from urllib.parse import urlencode
from xml.parsers import expat

from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.lei import is_valid_lei
from modules.portfolio.entities.security import Income, Security, SecurityKind
from modules.portfolio.use_cases.search_securities import name_words
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import download

logger = logging.getLogger(__name__)

# L'ESMA demande de citer la source, et de dire que le contenu a été transformé.
NOTICE = "Source: ESMA, FIRDS register. List selected and simplified by Iris."

_LIST_HOST, _FILES_HOST = "registers.esma.europa.eu", "firds.esma.europa.eu"
_LIST_URL = f"https://{_LIST_HOST}/solr/esma_registers_firds_files/select"
_FILES_URL = f"https://{_FILES_HOST}/firds"
# E : actions et assimilés. C : fonds.
_FILE_NAME = re.compile(r"FULINS_([CE])_(\d{8})_(\d\d)of(\d\d)\.zip")
_GROUPS = {"C", "E"}
_MAX_LIST_BYTES = 5_000_000
_MAX_ARCHIVE_BYTES = 100_000_000
_MAX_CONTENT_BYTES = 1_500_000_000
_CHUNK_BYTES = 1 << 20
# Tout ce qu'une archive abîmée, chiffrée ou d'une forme inconnue peut lever.
_DAMAGED = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError)
# Une liste sort chaque samedi : trois semaines sans rien, ce n'est plus un simple retard.
_LOOK_BACK = timedelta(days=30)
_LATE = timedelta(days=21)
# 29 996 titres le 26 décembre 2026. Une liste bien plus courte est une liste coupée.
_FEWEST_SECURITIES = 20_000

# Nature d'un titre : début du code CFI (norme ISO 10962). Les certificats émis par des banques
# (EY), 150 000 lignes, n'ont rien à voir avec une action. CB : foncières cotées.
_KINDS = {
    "ES": SecurityKind.SHARE,
    "EP": SecurityKind.SHARE,
    "EC": SecurityKind.SHARE,
    "EF": SecurityKind.SHARE,
    "EL": SecurityKind.SHARE,
    "EM": SecurityKind.SHARE,
    "CB": SecurityKind.SHARE,
    "ED": SecurityKind.RECEIPT,
    "CE": SecurityKind.FUND,
}
# Quatrième lettre du code CFI d'un ETF : ce qu'il fait des dividendes.
_INCOMES = {"G": Income.KEPT, "I": Income.PAID}
_SAYS_KEPT = re.compile(r"\b(?:Acc|Accum|Accumulating|Accumulation|Capitalisation)\b", re.I)
_SAYS_PAID = re.compile(r"\b(?:Dis|Dist|Distributing|Distribution)\b", re.I)

# Stuttgart et Aquis écrivent les noms en entier, puis viennent les bourses des pays d'origine.
_CLEAN_NAMES = ("STUB", "AQEU")
_BEST_NAMES = (
    *_CLEAN_NAMES,
    *("ETFP", "XPAR", "XAMS", "MTAA", "XOSL", "XSTO", "XCSE", "XHEL"),
    *("BTFE", "TWEM", "FRAB"),
)
_RANKS = {place: rank for rank, place in enumerate(_BEST_NAMES)}
# Les autres ajoutent la forme juridique du titre et sa valeur nominale, comme dans
# « Rengo Co. Ltd. Registered Shares o.N. » ou « Apple Inc. DL-,00001 ».
_LEGAL_FORM = re.compile(
    r"\s*(?:\b(?:Registered|Reg\.|Inhaber|Inh\.|Namens|Nam\.|Actions (?:Nom|au P|Port)|Act\."
    r"|Acciones|Azioni|Navne|Bearer|Shares\b|Shs\b|ADRs?\b)"
    r"|\bo\.? ?N\b|\b(?:DL|EO|LS|SF|SK|NK|DK|HD|YC|YN|ZY) ?-?,?\d|\b(?:ETFS|SHRS)$).*"
)
_SHORTEST_NAME = 3
# Un mot ajouté au nom de nombreux titres est du jargon de bourse : « registered », « ord ».
_MOST_USES = 20
_MOST_ALIASES = 8
_LOST_LETTER = "\ufffd"


@dataclass
class _Listing:
    """Ce que les bourses disent d'un titre."""

    code: str
    names: dict[str, str] = field(default_factory=dict)
    issuers: Counter[str] = field(default_factory=Counter)


def download_securities(
    last_day: date | None, today: date, report: SourceReport
) -> tuple[date, list[Security]] | None:
    """Lit la dernière liste de l'ESMA.

    Args:
        last_day: Jour de la liste déjà publiée, `None` la première fois.
        today: Date du jour.
        report: Compte rendu à remplir.

    Returns:
        Le jour de la liste et ses titres, par code, ou `None` s'il n'y en a pas de plus récente.

    Raises:
        DownloadError: L'ESMA ne répond pas.
        ValueError: La liste est absente, abîmée ou coupée.
    """
    day, names = _newest_files(today)
    report.measure(list_day=day.isoformat())
    if today - day > _LATE:
        report.miss(f"aucune liste après le {day}")
    if last_day is not None and day <= last_day:
        return None
    listings: dict[str, _Listing] = {}
    for name in names:
        url = f"{_FILES_URL}/{name}"
        with download(url, _FILES_HOST, _MAX_ARCHIVE_BYTES) as archive:
            _read_archive(archive, listings)
    aliases = _aliases(listings)
    found = [_security(isin, listings[isin], aliases[isin]) for isin in sorted(listings)]
    if len(found) < _FEWEST_SECURITIES:
        raise ValueError(f"liste coupée : {len(found)} titres")
    funds = sum(security.kind is SecurityKind.FUND for security in found)
    named = sum(bool(security.issuer) for security in found)
    report.measure(securities=len(found), funds=funds, issuers=named)
    return day, found


def _newest_files(today: date) -> tuple[date, list[str]]:
    """Jour de la dernière liste complète, et le nom de ses fichiers.

    Raises:
        DownloadError: L'ESMA ne répond pas.
        ValueError: Aucune liste complète.
    """
    period = f"[{today - _LOOK_BACK}T00:00:00Z TO {today}T23:59:59Z]"
    query = {
        "q": "*",
        "fq": f"file_type:FULINS AND publication_date:{period}",
        "wt": "json",
        "rows": 1000,
    }
    answer = download(f"{_LIST_URL}?{urlencode(query)}", _LIST_HOST, _MAX_LIST_BYTES)
    try:
        names = [str(row["file_name"]) for row in json.load(answer)["response"]["docs"]]
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError("liste des fichiers de l'ESMA illisible") from error
    by_day: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for name in names:
        if found := _FILE_NAME.fullmatch(name):
            by_day[found[2]][found[1]].add(name)
    for day, groups in sorted(by_day.items(), reverse=True):
        if groups.keys() == _GROUPS and all(_is_complete(group) for group in groups.values()):
            return date.fromisoformat(day), sorted(name for g in groups.values() for name in g)
    raise ValueError("aucune liste complète de l'ESMA")


def _is_complete(names: set[str]) -> bool:
    """Vrai si toutes les parties sont là : « 01of02 » et « 02of02 »."""
    parts = [(found[3], found[4]) for name in names if (found := _FILE_NAME.fullmatch(name))]
    return {total for _, total in parts} == {f"{len(parts):02}"}


def _read_archive(archive: IO[bytes], listings: dict[str, _Listing]) -> None:
    """Ajoute les titres d'une archive.

    Raises:
        ValueError: Ce n'est pas l'archive attendue.
    """
    try:
        with zipfile.ZipFile(archive) as files:
            [name] = files.namelist()
            with files.open(name) as content:
                _Reader(listings).read(content)
    except (*_DAMAGED, expat.ExpatError) as error:
        raise ValueError(f"archive de l'ESMA abîmée ({type(error).__name__})") from error


class _Reader:
    """Parcourt une liste de plusieurs centaines de Mo sans la garder en mémoire."""

    def __init__(self, listings: dict[str, _Listing]) -> None:
        self._listings = listings
        self._parents: list[str] = []
        self._row: dict[str, str] = {}
        self._text: list[str] | None = None

    def read(self, content: IO[bytes]) -> None:
        """Lit tout.

        Raises:
            ExpatError: Le texte est mal formé.
            ValueError: Il est trop gros, ou d'une forme jamais vue.
        """
        parser = expat.ParserCreate()
        parser.buffer_text = True
        parser.StartElementHandler = self._on_start
        parser.EndElementHandler = self._on_end
        parser.CharacterDataHandler = self._on_text
        # Une entité maison sert surtout à saturer la mémoire : la liste n'en a pas.
        parser.StartDoctypeDeclHandler = _refuse_doctype
        read = 0
        while chunk := content.read(_CHUNK_BYTES):
            read += len(chunk)
            if read > _MAX_CONTENT_BYTES:
                raise ValueError("liste de l'ESMA trop grosse")
            parser.Parse(chunk, False)
        parser.Parse(b"", True)

    def _on_start(self, tag: str, _: dict[str, str]) -> None:
        self._parents.append(tag)
        self._text = [] if _wanted(self._parents) else None

    def _on_text(self, text: str) -> None:
        if self._text is not None:
            self._text.append(text)

    def _on_end(self, tag: str) -> None:
        if self._text is not None:
            self._row[_wanted(self._parents)] = "".join(self._text)
            self._text = None
        self._parents.pop()
        if tag == "RefData":
            self._add(self._row)
            self._row = {}

    def _add(self, row: dict[str, str]) -> None:
        isin, code = row.get("isin", ""), row.get("code", "")
        name = _clean(row.get("name", ""))
        if code[:2] not in _KINDS or not name or not is_valid_isin(isin):
            return
        listing = self._listings.setdefault(isin, _Listing(code))
        listing.names.setdefault(row.get("place", ""), name)
        if is_valid_lei(issuer := row.get("issuer", "").strip()):
            listing.issuers[issuer] += 1


# Balise utile, d'après celle qui la contient : deux d'entre elles s'appellent « Id ».
_WANTED = {
    ("FinInstrmGnlAttrbts", "Id"): "isin",
    ("FinInstrmGnlAttrbts", "FullNm"): "name",
    ("FinInstrmGnlAttrbts", "ClssfctnTp"): "code",
    ("TradgVnRltdAttrbts", "Id"): "place",
    ("RefData", "Issr"): "issuer",
}


def _wanted(parents: list[str]) -> str:
    return _WANTED.get((parents[-2], parents[-1]), "") if len(parents) > 1 else ""


def _refuse_doctype(*_: Any) -> NoReturn:
    raise ValueError("liste de l'ESMA d'une forme inattendue")


def _clean(name: str) -> str:
    """Retire les espaces en trop, et les caractères invisibles que contiennent quelques noms."""
    words = ("".join(filter(str.isprintable, word)) for word in name.split())
    return " ".join(filter(None, words))


def _aliases(listings: Mapping[str, _Listing]) -> dict[str, tuple[str, ...]]:
    """Mots propres à un titre qui manquent à son nom gardé, comme « bmw » ou « facebook »."""
    missing = {isin: _missing_words(listing.names) for isin, listing in listings.items()}
    uses = Counter(word for words in missing.values() for word in words)
    return {
        isin: tuple(sorted(w for w in words if uses[w] <= _MOST_USES))[:_MOST_ALIASES]
        for isin, words in missing.items()
    }


def _missing_words(names: Mapping[str, str]) -> list[str]:
    kept = "".join(name_words(_best_name(names)))
    seen = Counter(word for name in names.values() for word in set(name_words(name)))
    return [
        word
        for word, count in seen.items()
        # Un seul lieu peut se tromper, et un mot très court est presque toujours une abréviation.
        if count > 1 and len(word) >= _SHORTEST_NAME and word.isalpha() and word not in kept
    ]


def _security(isin: str, listing: _Listing, aliases: tuple[str, ...]) -> Security:
    kind = _KINDS[listing.code[:2]]
    return Security(
        isin,
        _best_name(listing.names),
        kind,
        _income(listing) if kind is SecurityKind.FUND else None,
        len(listing.names),
        aliases,
        _issuer(listing.issuers) if kind is SecurityKind.SHARE else "",
    )


def _issuer(said: Counter[str]) -> str:
    """Code de la société, si plus de la moitié des bourses donnent le même.

    Pour un certificat ou un fonds, ce serait celui de la banque ou du gérant : il n'est pas gardé.
    """
    issuer, count = max(said.items(), key=lambda known: known[1], default=("", 0))
    return issuer if 2 * count > said.total() else ""


def _best_name(names: Mapping[str, str]) -> str:
    # Des bourses ont perdu un accent en route : « Mo\ufffdt Hennessy ».
    place = min(names, key=lambda p: (_LOST_LETTER in names[p], _RANKS.get(p, len(_RANKS)), p))
    name = names[place]
    if place in _CLEAN_NAMES:
        return name
    short = _LEGAL_FORM.sub("", name).rstrip(" ,-(")
    return short if len(short) >= _SHORTEST_NAME else name


def _income(listing: _Listing) -> Income:
    """Ce que l'ETF fait des dividendes, si le code officiel et les noms ne se contredisent pas."""
    said = {_INCOMES[letter]} if (letter := listing.code[3:4]) in _INCOMES else set()
    said |= _said_by(listing.names.values())
    return said.pop() if len(said) == 1 else Income.UNKNOWN


def _said_by(names: Iterable[str]) -> set[Income]:
    text = " | ".join(names)
    kept, paid = bool(_SAYS_KEPT.search(text)), bool(_SAYS_PAID.search(text))
    return {income for income, said in ((Income.KEPT, kept), (Income.PAID, paid)) if said}
