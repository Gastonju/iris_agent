"""Contenu des grands indices, lu dans les rapports que les fonds américains déposent à la SEC.

Un fonds européen publie rarement son contenu sous une forme que chacun peut réutiliser. Un fonds
américain y est obligé : quatre fois par an, il dépose la liste de ses lignes avec leur poids
(formulaire N-PORT). Celui qui suit le même indice dit donc ce qu'il y a dans les deux.

Un rapport paraît environ deux mois après le jour qu'il décrit. Un indice n'est redemandé que quand
le suivant a dû paraître : deux demandes par trimestre et par fonds, le plus souvent.
"""

from __future__ import annotations

import logging
import math
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from xml.etree import ElementTree

from modules.portfolio.adapters.published_contents import read_contents, write_contents
from modules.portfolio.entities.fund_contents import ContentsBook, HeldCompany, IndexContents
from scripts.market_data.datasets import FUND_CONTENTS, SECURITIES
from scripts.market_data.publish import read_json, read_rows, write_json
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sec import ARCHIVES, HOST, MAX_LIST_BYTES
from scripts.market_data.web import DownloadError, download

logger = logging.getLogger(__name__)

_LIST_URL = (
    f"https://{HOST}/cgi-bin/browse-edgar?action=getcompany&CIK={{series}}&type=NPORT-P"
    "&dateb=&owner=include&count=10&output=atom"
)
_PAGE = re.compile(
    rf"<filing-href>\s*({re.escape(ARCHIVES)}/data/\d+/\d{{18}}/)([\d-]{{20}}-index\.htm)\s*<"
)
_REPORT_FILE = "primary_doc.xml"
_MAX_REPORT_BYTES = 40_000_000
_TAG = "{http://www.sec.gov/edgar/nport}"
# Le rapport d'un trimestre paraît moins de deux mois après sa fin : avant, rien de neuf.
_NEXT_REPORT = timedelta(days=140)
# Deux rapports manqués : le contenu ne dit plus rien de sûr.
_TOO_OLD = timedelta(days=330)
# Au-delà, le site est en panne : inutile d'insister pour les autres fonds.
_MOST_FAILURES = 3
# Assez pour les neuf dixièmes de l'argent d'un indice mondial.
_LARGEST = 500
_DIGITS = 6
# Le reste est de l'argent en attente. Moins que cela, le rapport n'est pas celui d'un simple fonds
# en actions.
_LEAST_SHARES, _MOST_SHARES = 90.0, 105.0
_COMMON, _PREFERRED = "EC", "EP"
# Lignes que le rapport range à part : actions déposées dans une banque, parts de foncières.
_LIKE_SHARES = re.compile(
    r"\b(?:[ag]drs?|deposi\w+|units?|reits?|receipts?|stapled|shares?)\b", re.I
)
_LEI = re.compile(r"[A-Z0-9]{20}")
# Pays où beaucoup de sociétés ne font que s'enregistrer. Celles qui se vendent en euros y sont
# souvent vraiment, comme Ryanair ou ArcelorMittal.
_HAVENS = frozenset("BM BS CW GG IE IM JE KY LR LU MH MU PA VG".split())
_EURO = "EUR"
_SHARE, _RECEIPT = "share", "receipt"


@dataclass(frozen=True)
class Fund:
    """Fonds américain qui suit un indice.

    Attributes:
        series: Son numéro à la SEC.
        country: Pays de toutes ses sociétés, si l'indice n'en suit qu'un. Il dit aussi où
            travaillent celles qui sont enregistrées aux Caïmans ou aux Pays-Bas.
    """

    series: str
    country: str = ""


# Les indices d'un seul pays d'abord : ils servent à lire les autres. Sauf ceux des moyennes et des
# petites sociétés américaines, dont quelques-unes sont classées ailleurs par les indices mondiaux.
FUNDS: Mapping[str, Fund] = {
    "sp-500": Fund("S000004310", "US"),
    "msci-china": Fund("S000031717", "CN"),
    "msci-japan": Fund("S000004249", "JP"),
    "msci-uk": Fund("S000046586", "GB"),
    "msci-france": Fund("S000004267", "FR"),
    "msci-germany": Fund("S000004269", "DE"),
    "msci-italy": Fund("S000004248", "IT"),
    "msci-spain": Fund("S000004256", "ES"),
    "msci-switzerland": Fund("S000004260", "CH"),
    "msci-india": Fund("S000034702", "IN"),
    "msci-korea": Fund("S000004258", "KR"),
    "msci-taiwan": Fund("S000004261", "TW"),
    "msci-brazil": Fund("S000004264", "BR"),
    "msci-canada": Fund("S000004265", "CA"),
    "msci-australia": Fund("S000004246", "AU"),
    "msci-world": Fund("S000035395"),
    "msci-acwi": Fund("S000021461"),
    "msci-em": Fund("S000004266"),
    "msci-em-imi": Fund("S000038923"),
    "msci-em-asia": Fund("S000034697"),
    "msci-pacific-ex-japan": Fund("S000004253"),
    "msci-emu": Fund("S000004268"),
    "msci-europe-imi": Fund("S000045102"),
    "euro-stoxx-50": Fund("S000006392"),
    "dax": Fund("S000063351"),
    "csi-300": Fund("S000040415"),
    "ftse-china-50": Fund("S000004364"),
    "nasdaq-100": Fund("S000069448"),
    "clean-energy": Fund("S000022498"),
    "sp-500-equal": Fund("S000060812", "US"),
    "sp-400": Fund("S000004307", "US"),
    "sp-600": Fund("S000004313", "US"),
    "russell-2000": Fund("S000004344", "US"),
}


@dataclass(frozen=True)
class _Line:
    """Une action dans un rapport. `weight` est en part du fonds, 0,05 pour 5 %."""

    name: str
    lei: str
    isin: str
    currency: str
    registered: str
    weight: float


@dataclass(frozen=True)
class Known:
    """Ce qui aide à lire un rapport.

    Attributes:
        names: Nom usuel de chaque action échangée en Europe, par code. Les autres codes ne sont pas
            publiés : personne ne pourrait les entrer dans son portefeuille.
        homes: Pays de chaque société lue dans l'indice d'un seul pays, par code.
    """

    names: Mapping[str, str]
    homes: dict[str, str]


def update_contents(contact: str, directory: Path, today: date, report: SourceReport) -> None:
    """Complète le fichier de la veille avec les rapports parus depuis.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        directory: Fichiers de cette nuit et des précédentes.
        today: Jour en cours.
        report: Compte rendu à remplir.

    Raises:
        ValueError: Aucun indice, ou la liste des titres manque.
    """
    known = Known(
        {
            row["isin"]: row["name"]
            for row in read_rows(directory, SECURITIES)
            if row["kind"] in (_SHARE, _RECEIPT)
        },
        {},
    )
    if not known.names:
        raise ValueError("liste des titres absente")
    path = directory / FUND_CONTENTS.file_name()
    before = _published(path, today)
    found: dict[str, IndexContents] = {}
    failures = read = 0
    for code, fund in FUNDS.items():
        contents = before.get(code)
        is_due = contents is None or today - contents.day > _NEXT_REPORT
        if is_due and failures < _MOST_FAILURES:
            try:
                fresh = _read_index(contact, fund, contents, known, today)
                read += fresh is not contents
                contents = fresh
            except DownloadError as error:
                failures += 1
                report.miss(f"{code} : {error}")
            except ValueError as error:
                report.miss(f"{code} : {error}")
        if contents is None or today - contents.day > _TOO_OLD:
            report.reject(code, "aucun rapport récent")
            continue
        if fund.country:
            known.homes.update(
                (isin, fund.country) for company in contents.largest for isin in company.isins
            )
        found[code] = contents
    if not found:
        raise ValueError("aucun indice")
    write_json(path, write_contents(ContentsBook(found)))
    report.measure(
        indexes=len(found),
        read_tonight=read,
        oldest=min(contents.day for contents in found.values()).isoformat(),
    )


def _published(path: Path, today: date) -> Mapping[str, IndexContents]:
    """Contenus déjà publiés, aucun la première fois ou si leur forme a changé depuis."""
    if not path.exists():
        return {}
    try:
        return read_contents(read_json(path), today).indexes
    except ValueError as error:
        logger.warning("Contenu des indices de la veille illisible, tout est relu : %s", error)
        return {}


def _read_index(
    contact: str, fund: Fund, before: IndexContents | None, known: Known, today: date
) -> IndexContents:
    """Dernier rapport d'un fonds, ou celui de la veille s'il n'y en a pas de plus récent.

    Raises:
        DownloadError: La SEC ne répond pas.
        ValueError: Aucun rapport, ou un rapport illisible.
    """
    address = _LIST_URL.format(series=fund.series)
    with download(address, HOST, MAX_LIST_BYTES, contact) as answer:
        found = _PAGE.search(answer.read().decode("utf-8", "replace"))
    if found is None:
        raise ValueError("aucun rapport dans la liste")
    folder, page = found[1], found[1] + found[2]
    if before is not None and page == before.page:
        return before
    with download(folder + _REPORT_FILE, HOST, _MAX_REPORT_BYTES, contact) as answer:
        return read_report(answer.read(), fund, page, known, today)


def read_report(content: bytes, fund: Fund, page: str, known: Known, today: date) -> IndexContents:
    """Lit un rapport et réunit les actions d'une même société.

    Args:
        content: Le rapport.
        fund: Le fonds attendu.
        page: Page où le lire.
        known: Noms et pays déjà connus.
        today: Jour en cours.

    Raises:
        ValueError: Le rapport est abîmé, ou n'est pas celui d'un fonds en actions.
    """
    root = _parse(content)
    about = root.find(f"{_TAG}formData/{_TAG}genInfo")
    if about is None or _text(about, "seriesId") != fund.series:
        raise ValueError("rapport d'un autre fonds")
    day = date.fromisoformat(_text(about, "repPdDate"))
    if day > today:
        raise ValueError(f"rapport daté du {day}")
    lines = list(_shares(root))
    total = sum(line.weight for line in lines)
    if not _LEAST_SHARES <= total <= _MOST_SHARES:
        raise ValueError(f"{total:.1f} % d'actions seulement")
    groups: defaultdict[str, list[_Line]] = defaultdict(list)
    for line in lines:
        groups[line.lei or line.name.casefold()].append(line)
    companies = sorted(
        (_company(group, total, fund, known) for group in groups.values()),
        key=lambda company: (-company.weight, company.name),
    )
    return IndexContents(
        fund=" ".join(_text(about, "seriesName").split()),
        day=day,
        page=page,
        companies=len(companies),
        largest=tuple(company for company in companies[:_LARGEST] if company.weight > 0),
        countries=_shares_of((company.country, company.weight) for company in companies),
        currencies=_shares_of((line.currency, line.weight / total) for line in lines),
    )


def _parse(content: bytes) -> ElementTree.Element:
    # L'UTF-16, que le lecteur XML devinerait seul, cacherait ce qui suit : il se trahit par ses
    # caractères nuls.
    if any(sign in content for sign in (b"\0", b"<!DOCTYPE", b"<!ENTITY")):
        raise ValueError("rapport d'une forme inattendue")
    try:
        # Sans définitions, il ne reste rien à détourner : ni entité externe, ni bombe d'entités.
        return ElementTree.fromstring(content)  # noqa: S314  # nosec B314
    except ElementTree.ParseError as error:
        raise ValueError("rapport illisible") from error


def _shares(root: ElementTree.Element) -> Iterable[_Line]:
    """Les actions du fonds, sans son argent en attente ni ses contrats à terme."""
    for row in root.iter(f"{_TAG}invstOrSec"):
        weight = float(_text(row, "pctVal"))
        if not _is_share(row) or not math.isfinite(weight) or weight <= 0:
            continue
        isin = row.find(f"{_TAG}identifiers/{_TAG}isin")
        lei, other = _text(row, "lei"), row.find(f"{_TAG}currencyConditional")
        yield _Line(
            name=" ".join(_text(row, "name").split()),
            lei=lei if _LEI.fullmatch(lei) else "",
            isin="" if isin is None else isin.get("value", ""),
            currency=_text(row, "curCd") or ("" if other is None else other.get("curCd", "")),
            registered=_text(row, "invCountry"),
            weight=weight,
        )


def _is_share(row: ElementTree.Element) -> bool:
    category = _text(row, "assetCat")
    if category:
        return category in (_COMMON, _PREFERRED)
    other = row.find(f"{_TAG}assetConditional")
    return other is not None and bool(_LIKE_SHARES.search(other.get("desc", "")))


def _text(parent: ElementTree.Element, tag: str) -> str:
    return (parent.findtext(f"{_TAG}{tag}") or "").strip()


def _company(lines: list[_Line], total: float, fund: Fund, known: Known) -> HeldCompany:
    lines = sorted(lines, key=lambda line: -line.weight)
    isins = tuple(dict.fromkeys(line.isin for line in lines if line.isin in known.names))
    legal = lines[0].name
    return HeldCompany(
        # Un nom juridique est souvent tout en majuscules.
        name=known.names[isins[0]] if isins else (legal.title() if legal.isupper() else legal),
        weight=round(sum(line.weight for line in lines) / total, _DIGITS),
        country=fund.country or _country(lines[0], isins, known),
        isins=isins,
    )


def _country(line: _Line, isins: Iterable[str], known: Known) -> str:
    """Pays où travaille une société, vide si son siège n'en dit rien."""
    home = next((known.homes[isin] for isin in isins if isin in known.homes), None)
    if home is not None:
        return home
    is_haven = line.registered in _HAVENS and line.currency != _EURO
    return "" if is_haven or len(line.registered) != 2 else line.registered


def _shares_of(parts: Iterable[tuple[str, float]]) -> dict[str, float]:
    """Réunit les parts d'un même code, la plus grosse en premier."""
    shares: defaultdict[str, float] = defaultdict(float)
    for code, share in parts:
        shares[code] += share
    return {
        code: round(share, _DIGITS) for code, share in sorted(shares.items(), key=lambda s: -s[1])
    }
