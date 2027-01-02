"""Ce que toutes les lectures de la SEC ont en commun : société, dépôt, registre, chiffre."""

from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from typing import IO, Any
from xml.etree import ElementTree

from modules.portfolio.use_cases.build_accounts import TaggedAmount
from scripts.market_data.web import download

NOTICE = "Source: U.S. Securities and Exchange Commission (EDGAR)."
HOST = "www.sec.gov"
ARCHIVES = f"https://{HOST}/Archives/edgar"
MAX_LIST_BYTES = 20_000_000
# Le registre d'un trimestre tout neuf n'existe qu'après son premier jour ouvré. En 2027, le
# 1er janvier tombe un vendredi : rien n'est déposé avant le 4, au soir.
NEW_REGISTER_DAYS = 5

_COMPANIES_URL = f"https://{HOST}/files/company_tickers_exchange.json"
_REPORT_PATH = re.compile(r"edgar/data/\d+/(\d{10}-\d\d-\d{6})\.txt")
_FIGURES_FILE = re.compile(r"[\w.-]+_htm\.xml")
_MAX_REPORT_BYTES = 200_000_000
_REGISTER_COLUMNS = 5
# La SEC ajoute parfois au nom l'endroit où la société est enregistrée : « AMETEK INC/ »,
# « CLOROX CO /DE/ », « Rivian Automotive, Inc. / DE ». « A/S » et « SA/NV » font partie du nom.
_PLACE = re.compile(
    r"(?<!\bSA)\s*/\s*(?:[A-Za-z]{2,4}|Cayman(?: Islands)?|Marshall Islands|Delaware)?\s*/?$"
)


@dataclass(frozen=True)
class Deposit:
    """Document déposé à la SEC par une société, reconnu par son numéro. `form` dit sa sorte."""

    cik: int
    name: str
    number: str
    published: date
    form: str = ""

    @property
    def folder(self) -> str:
        """Dossier du dépôt sur le site de la SEC."""
        return f"{ARCHIVES}/data/{self.cik}/{self.number.replace('-', '')}"

    @property
    def page(self) -> str:
        """Page lisible par tous, avec tous les documents du dépôt."""
        return f"{self.folder}/{self.number}-index.htm"


def tidy_name(name: str) -> str:
    """Nom d'une société tel qu'on l'écrit : sans espaces en trop ni lieu d'enregistrement.

    Args:
        name: Nom lu dans un fichier de la SEC.
    """
    words = " ".join(name.split())
    return _PLACE.sub("", words) or words


def download_companies(contact: str) -> dict[int, tuple[str, ...]]:
    """Codes en bourse de chaque société cotée, par numéro de la SEC (CIK).

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.

    Raises:
        DownloadError: La SEC ne répond pas ou refuse.
        ValueError: La liste n'a pas le format attendu.
    """
    return read_companies(json.load(download(_COMPANIES_URL, HOST, MAX_LIST_BYTES, contact)))


def read_companies(content: Any) -> dict[int, tuple[str, ...]]:
    """Range la liste officielle, un tableau avec le nom des colonnes à part.

    Raises:
        ValueError: Le tableau n'a pas les colonnes attendues.
    """
    try:
        cik, ticker = content["fields"].index("cik"), content["fields"].index("ticker")
        tickers: dict[int, tuple[str, ...]] = defaultdict(tuple)
        for row in content["data"]:
            tickers[int(row[cik])] += (str(row[ticker]),)
    except (KeyError, TypeError, IndexError) as error:
        raise ValueError("liste des sociétés américaines illisible") from error
    return dict(tickers)


def read_register(text: str, forms: Collection[str]) -> Iterator[Deposit]:
    """Dépôts d'un registre, un par ligne : numéro, nom, formulaire, date, chemin.

    Args:
        text: Registre d'un jour ou d'un trimestre.
        forms: Formulaires voulus.
    """
    for line in text.splitlines():
        columns = line.split("|")
        if len(columns) != _REGISTER_COLUMNS or columns[2] not in forms:
            continue
        cik, name, form, filed, path = columns
        if place := _REPORT_PATH.fullmatch(path):
            yield Deposit(int(cik), name, place[1], date.fromisoformat(filed), form)


def download_figures(deposit: Deposit, contact: str) -> IO[bytes] | None:
    """Fichier de chiffres que la SEC tire d'un rapport, en deux demandes.

    Args:
        deposit: Dépôt du rapport.
        contact: Adresse e-mail que la SEC exige de tout programme.

    Returns:
        Le fichier, ou `None` si le rapport n'a aucun chiffre étiqueté.

    Raises:
        DownloadError: La SEC ne répond pas ou refuse.
        ValueError: La liste des fichiers du dépôt n'a pas le format attendu.
    """
    try:
        listing = json.load(download(f"{deposit.folder}/index.json", HOST, MAX_LIST_BYTES, contact))
        names = [str(item["name"]) for item in listing["directory"]["item"]]
    except (KeyError, TypeError, RecursionError) as error:
        raise ValueError("liste des fichiers du dépôt illisible") from error
    figures = next((name for name in names if _FIGURES_FILE.fullmatch(name)), None)
    if figures is None:
        return None
    return download(f"{deposit.folder}/{figures}", HOST, _MAX_REPORT_BYTES, contact)


def parse_xml(content: bytes) -> ElementTree.Element:
    """Lit un formulaire déposé en XML, sans rien suivre de ce qu'il pourrait cacher.

    Args:
        content: Le formulaire.

    Raises:
        ValueError: Il est illisible, ou il définit des entités.
    """
    # L'UTF-16, que le lecteur XML devinerait seul, cacherait ce qui suit : il se trahit par ses
    # caractères nuls.
    if any(sign in content for sign in (b"\0", b"<!DOCTYPE", b"<!ENTITY")):
        raise ValueError("rapport d'une forme inattendue")
    try:
        # Sans définitions, il ne reste rien à détourner : ni entité externe, ni bombe d'entités.
        return ElementTree.fromstring(content)  # noqa: S314  # nosec B314
    except ElementTree.ParseError as error:
        raise ValueError("rapport illisible") from error


def tagged_amount(tag: str, unit: str, row: Mapping[str, Any]) -> TaggedAmount | None:
    """Chiffre étiqueté, tel que le grand fichier de la SEC l'écrit.

    La SEC n'y donne pas la précision (`decimals`). Mesuré sur ses 8,3 millions de chiffres :
    aucun rapport n'y donne deux valeurs pour la même période, donc aucun arrondi ne peut passer
    pour une contradiction ; et aucun ne dépasse ce qu'un nombre à virgule garde exactement.

    Returns:
        Le chiffre, ou `None` s'il n'est pas un nombre fini.
    """
    amount = float(row["val"])
    if not math.isfinite(amount):
        return None
    start = date.fromisoformat(row["start"]) if "start" in row else None
    # Bénéfice par action : la devise d'abord, les actions ensuite.
    currency = unit.partition("/")[0]
    return TaggedAmount(tag, currency, start, date.fromisoformat(row["end"]), amount)
