"""Lecture des comptes d'un rapport annuel européen (format ESEF).

Toutes les sociétés cotées de l'Union européenne publient leur rapport annuel dans ce
format, le même dans chaque pays : une page web où chaque chiffre porte une étiquette
officielle (norme IFRS), une période et une devise. Rien n'est deviné : un chiffre à
l'étiquette, au format ou à la valeur ambigus est laissé de côté.
"""

from __future__ import annotations

import logging
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import BinaryIO
from xml.parsers import expat

from modules.portfolio.entities.company_accounts import CompanyAccounts, Figure, FiscalYear

logger = logging.getLogger(__name__)

# Étiquettes IFRS de chaque chiffre, de la meilleure à la moins bonne.
_FLOWS = {
    Figure.REVENUE: ("Revenue", "RevenueFromContractsWithCustomers"),
    Figure.OPERATING_PROFIT: ("ProfitLossFromOperatingActivities",),
    Figure.NET_INCOME: ("ProfitLoss",),
    Figure.NET_INCOME_GROUP: ("ProfitLossAttributableToOwnersOfParent",),
    Figure.EPS_BASIC: ("BasicEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare"),
    Figure.EPS_DILUTED: ("DilutedEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare"),
    Figure.OPERATING_CASH_FLOW: ("CashFlowsFromUsedInOperatingActivities",),
    Figure.INVESTING_CASH_FLOW: ("CashFlowsFromUsedInInvestingActivities",),
    Figure.FINANCING_CASH_FLOW: ("CashFlowsFromUsedInFinancingActivities",),
}
_BALANCES = {
    Figure.ASSETS: ("Assets",),
    Figure.EQUITY_AND_LIABILITIES: ("EquityAndLiabilities",),
    Figure.EQUITY: ("Equity",),
    Figure.EQUITY_GROUP: ("EquityAttributableToOwnersOfParent",),
    Figure.CASH: ("CashAndCashEquivalents",),
}
_WANTED = {tag for tags in (*_FLOWS.values(), *_BALANCES.values()) for tag in tags}
# Un exercice se reconnaît à la période du bénéfice.
_YEAR_TAGS = ("ProfitLoss", "ProfitLossAttributableToOwnersOfParent")

# Façons d'écrire un nombre, sans tirets : le nom change selon la version de la norme.
_COMMA_DECIMAL = {"numcommadecimal", "numdotcomma", "numspacecomma"}
_DOT_DECIMAL = {"", "numdotdecimal", "numcommadot", "numspacedot"}
_ZERO = {"fixedzero", "zerodash", "numdash"}

_XSI_NIL = "http://www.w3.org/2001/XMLSchema-instance nil"
_REPORT_SUFFIXES = (".xhtml", ".html", ".htm")
_MAX_REPORT_BYTES = 400_000_000
_CHUNK_BYTES = 1 << 20


class EsefError(Exception):
    """Le document n'est pas un rapport annuel lisible."""


@dataclass
class _Context:
    """Période d'un chiffre. `detailed` : ne concerne qu'une partie du groupe."""

    dates: dict[str, date] = field(default_factory=dict)
    detailed: bool = False


@dataclass
class _Fact:
    """Chiffre étiqueté, tel qu'il est écrit dans la page."""

    attributes: dict[str, str]
    text: str = ""


@dataclass(frozen=True)
class _Value:
    amount: float
    precision: float
    unit: str


def read_esef(source: BinaryIO) -> CompanyAccounts:
    """Lit les comptes d'un rapport annuel.

    Args:
        source: Fichier `.zip`, `.xbri` ou `.xhtml` publié par la société.

    Raises:
        EsefError: Aucun compte annuel lisible dans ce fichier.
    """
    if not zipfile.is_zipfile(source):
        source.seek(0)
        return _read_page(source)
    with zipfile.ZipFile(source) as archive:
        pages = [
            entry
            for entry in archive.infolist()
            if entry.filename.lower().endswith(_REPORT_SUFFIXES)
        ]
        # Le rapport est la plus grosse page ; les autres sont des annexes.
        for entry in sorted(pages, key=lambda page: page.file_size, reverse=True):
            if entry.file_size > _MAX_REPORT_BYTES:
                raise EsefError("rapport trop gros")
            try:
                with archive.open(entry) as page:
                    return _read_page(page)  # type: ignore[arg-type]
            except EsefError as error:
                logger.debug("Page ignorée : %s", error)
    raise EsefError("aucune page avec des comptes étiquetés")


def _read_page(page: BinaryIO) -> CompanyAccounts:
    tagged = _TaggedPage()
    tagged.read(page)
    return tagged.accounts()


class _TaggedPage:
    """Chiffres, périodes et devises relevés dans une page, sans la garder en mémoire."""

    def __init__(self) -> None:
        self._ifrs_prefixes: set[str] = set()
        self._contexts: dict[str, _Context] = {}
        self._units: dict[str, str] = {}
        self._facts: list[_Fact] = []
        self._open_facts: list[_Fact] = []
        self._context = _Context()
        self._unit = ""
        self._text: list[str] | None = None

    def read(self, page: BinaryIO) -> None:
        """Parcourt la page.

        Raises:
            EsefError: La page est mal formée.
        """
        parser = expat.ParserCreate(namespace_separator=" ")
        parser.buffer_text = True
        parser.StartNamespaceDeclHandler = self._on_namespace
        parser.StartElementHandler = self._on_start
        parser.EndElementHandler = self._on_end
        parser.CharacterDataHandler = self._on_text
        # Aucun rapport n'en a besoin : une entité maison sert surtout à saturer la mémoire.
        parser.EntityDeclHandler = self._on_entity
        try:
            while chunk := page.read(_CHUNK_BYTES):
                parser.Parse(chunk, False)
            parser.Parse(b"", True)
        except (expat.ExpatError, ValueError, zipfile.BadZipFile) as error:
            raise EsefError(f"page mal formée ({type(error).__name__})") from error

    def accounts(self) -> CompanyAccounts:
        """Range les chiffres par exercice.

        Raises:
            EsefError: Aucun bénéfice annuel étiqueté, donc aucun exercice reconnaissable.
        """
        values = self._values()
        starts: dict[date, date] = {}
        for tag in _YEAR_TAGS:
            for start, end in values[tag]:
                if start is not None:
                    starts[end] = min(start, starts.get(end, start))
        if not starts:
            raise EsefError("aucun exercice étiqueté")
        latest = max(starts)
        currency = next(
            value.unit
            for tag in _YEAR_TAGS
            for value in values[tag].get((starts[latest], latest), ())
        )
        years = []
        for end in sorted(starts, reverse=True):
            figures = {
                figure: amount
                for names, start in ((_FLOWS, starts[end]), (_BALANCES, None))
                for figure, tags in names.items()
                if (amount := _agreed_amount(values, tags, (start, end), currency)) is not None
            }
            years.append(FiscalYear(starts[end], end, figures))
        return CompanyAccounts(currency, tuple(years))

    def _values(self) -> dict[str, dict[tuple[date | None, date], list[_Value]]]:
        """Chiffres du groupe entier, par étiquette puis par période."""
        values: dict[str, dict[tuple[date | None, date], list[_Value]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for fact in self._facts:
            context = self._contexts.get(fact.attributes.get("contextRef", ""))
            unit = self._units.get(fact.attributes.get("unitRef", ""), "")
            amount = _amount(fact)
            if context is None or context.detailed or not unit or amount is None:
                continue
            end = context.dates.get("endDate") or context.dates.get("instant")
            if end is None:
                continue
            tag = fact.attributes["name"].partition(":")[2]
            period = (context.dates.get("startDate"), end)
            values[tag][period].append(_Value(amount, _precision(fact), unit))
        return values

    def _on_namespace(self, prefix: str | None, uri: str) -> None:
        if prefix and uri.endswith("/ifrs-full"):
            self._ifrs_prefixes.add(prefix)

    def _on_entity(self, *_: object) -> None:
        raise ValueError("entité déclarée dans la page")

    def _on_start(self, name: str, attributes: dict[str, str]) -> None:
        match name.rpartition(" ")[2]:
            case "nonFraction":
                self._open_facts.append(_Fact(attributes))
            case "context":
                self._context = _Context()
                self._contexts[attributes.get("id", "")] = self._context
            case "unit":
                self._unit = attributes.get("id", "")
            case "explicitMember" | "typedMember":
                self._context.detailed = True
            case "startDate" | "endDate" | "instant" | "measure":
                self._text = []

    def _on_text(self, text: str) -> None:
        if self._text is not None:
            self._text.append(text)
        for fact in self._open_facts:
            fact.text += text

    def _on_end(self, name: str) -> None:
        match name.rpartition(" ")[2]:
            case "nonFraction":
                fact = self._open_facts.pop()
                prefix, _, tag = fact.attributes.get("name", "").partition(":")
                if prefix in self._ifrs_prefixes and tag in _WANTED:
                    self._facts.append(fact)
            case "startDate" | "endDate" | "instant" as kind:
                # Certains outils écrivent aussi l'heure : 2025-12-31T00:00:00.
                self._context.dates[kind] = date.fromisoformat(self._take_text()[:10])
            case "measure":
                measure = self._take_text()
                # Bénéfice par action : la devise d'abord, les actions ensuite.
                if ":" in measure and "iso4217" in measure:
                    self._units.setdefault(self._unit, measure.rpartition(":")[2])

    def _take_text(self) -> str:
        text = "".join(self._text or ()).strip()
        self._text = None
        return text


def _amount(fact: _Fact) -> float | None:
    """Valeur d'un chiffre en unités entières, ou `None` s'il est vide ou écrit autrement."""
    attributes = fact.attributes
    if attributes.get(_XSI_NIL) in ("true", "1"):
        return None
    style = attributes.get("format", "").rpartition(":")[2].replace("-", "").lower()
    if style in _ZERO:
        return 0.0
    if style in _COMMA_DECIMAL:
        decimal_mark = ","
    elif style in _DOT_DECIMAL:
        decimal_mark = "."
    else:
        return None
    digits = "".join(char for char in fact.text if char in f"0123456789{decimal_mark}")
    try:
        amount = float(digits.replace(decimal_mark, ".")) * 10.0 ** int(attributes.get("scale", 0))
    except ValueError:
        return None
    return -amount if attributes.get("sign") == "-" else amount


def _precision(fact: _Fact) -> float:
    """Écart maximal entre le chiffre écrit et le vrai : 500 000 pour un chiffre en millions."""
    decimals = fact.attributes.get("decimals", "")
    try:
        return 0.5 * 10.0 ** -int(decimals)
    except ValueError:  # "INF" : chiffre exact
        return 0.0


def _agreed_amount(
    values: dict[str, dict[tuple[date | None, date], list[_Value]]],
    tags: tuple[str, ...],
    period: tuple[date | None, date],
    currency: str,
) -> float | None:
    """Chiffre le plus précis, ou `None` si le rapport se contredit au-delà des arrondis."""
    for tag in tags:
        found = [value for value in values[tag].get(period, ()) if value.unit == currency]
        if not found:
            continue
        best = min(found, key=lambda value: value.precision)
        if all(abs(v.amount - best.amount) <= v.precision + best.precision for v in found):
            return best.amount
        logger.warning("Chiffre contradictoire ignoré : %s au %s", tag, period[1])
        return None
    return None
