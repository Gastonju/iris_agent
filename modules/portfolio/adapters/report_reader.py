"""Lecture des comptes d'un rapport annuel étiqueté (format XBRL).

Les sociétés cotées en Europe (format ESEF) et aux États-Unis publient leur rapport de la même
façon : une page web où chaque chiffre porte une étiquette officielle, une période et une
devise. La SEC en tire aussi un fichier avec les chiffres seuls. Les deux se lisent ici. Un
chiffre à l'étiquette ou au format inconnus est laissé de côté. D'un rapport américain absent
du grand fichier de la SEC, seuls les chiffres sont rendus : ils complètent ceux d'avant.
"""

from __future__ import annotations

import logging
import re
import shutil
import zipfile
import zlib
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache, partial
from math import isfinite
from tempfile import TemporaryFile
from typing import IO
from xml.parsers import expat

from modules.portfolio.entities.accounting_standard import (
    IFRS,
    US_GAAP,
    US_GAAP_QUARTERS,
    AccountingStandard,
)
from modules.portfolio.entities.company_accounts import SHARES, CompanyAccounts, Figure
from modules.portfolio.entities.lei import is_valid_lei
from modules.portfolio.use_cases.build_accounts import (
    TaggedAmount,
    agreed_amount,
    build_accounts,
)

logger = logging.getLogger(__name__)

# Adresse officielle de chaque norme. Seule la date change, tous les ans : une société ne doit
# pas pouvoir faire passer ses propres étiquettes pour les officielles.
_Standards = tuple[tuple[re.Pattern[str], AccountingStandard], ...]
_US_GAAP_ADDRESS = re.compile(r"https?://fasb\.org/us-gaap/\d{4}(-\d\d-\d\d)?")
_STANDARDS: _Standards = (
    (re.compile(r"https?://xbrl\.ifrs\.org/taxonomy/\d{4}-\d\d-\d\d/ifrs-full"), IFRS),
    (_US_GAAP_ADDRESS, US_GAAP),
)
# La première page d'un rapport américain a ses propres étiquettes, dont le nombre d'actions.
_FIRST_PAGE = AccountingStandard(
    name="dei",
    flows={},
    balances={Figure.SHARES_OUTSTANDING: ("EntityCommonStockSharesOutstanding",)},
    profit_tags=(),
)
# Tout ce qu'Iris lit chez une société américaine, pour l'année comme pour le trimestre.
_AMERICAN_STANDARDS: _Standards = (
    (_US_GAAP_ADDRESS, replace(US_GAAP, balances=US_GAAP_QUARTERS.balances)),
    (re.compile(r"https?://xbrl\.sec\.gov/dei/\d{4}(-\d\d-\d\d)?"), _FIRST_PAGE),
)

# Façons d'écrire un nombre, sans tirets : le nom change selon la version de la norme.
_COMMA_DECIMAL = {"numcommadecimal", "numdotcomma", "numspacecomma"}
_DOT_DECIMAL = {"", "numdotdecimal", "numcommadot", "numspacedot"}
_ZERO = {"fixedzero", "zerodash", "numdash"}

# Registre des codes LEI : la SEC numérote les sociétés autrement, dans le sien.
_LEI_SCHEME = "http://standards.iso.org/iso/17442"
_SEC_SCHEME = "http://www.sec.gov/CIK"
_XSI_NIL = "http://www.w3.org/2001/XMLSchema-instance nil"
_REPORT_SUFFIXES = (".xhtml", ".html", ".htm")
_ARCHIVE_SUFFIXES = (".zip", ".xbri")
_MAX_REPORT_BYTES = 400_000_000
# Balises ouvertes les unes dans les autres : un vrai rapport reste loin de cette limite.
_MAX_DEPTH = 500
# Chaque texte s'ajoute à tous les chiffres ouverts : des milliers, l'un dans l'autre, prendraient
# des minutes. Un vrai rapport en imbrique deux ou trois.
_MOST_OPEN_FACTS = 20
_LONGEST_NUMBER = 1_000
# Ce que lève une archive abîmée, chiffrée ou compressée autrement, selon l'endroit du défaut.
_BROKEN_ARCHIVE = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError)
_CHUNK_BYTES = 1 << 20


class ReportError(Exception):
    """Le document n'est pas un rapport annuel lisible."""


@dataclass
class _Context:
    """Période d'un chiffre. `detailed` : ne concerne qu'une partie du groupe."""

    dates: dict[str, date] = field(default_factory=dict)
    detailed: bool = False


@dataclass
class _Fact:
    """Chiffre étiqueté, tel qu'il est écrit. `bare` : un nombre brut, sans mise en page."""

    attributes: dict[str, str]
    standard: AccountingStandard | None = None
    tag: str = ""
    bare: bool = False
    text: str = ""


def read_report(source: IO[bytes]) -> CompanyAccounts:
    """Lit les comptes d'un rapport annuel.

    Args:
        source: Fichier `.zip`, `.xbri` ou `.xhtml` publié par la société, ou fichier `.xml` de la
            SEC.

    Raises:
        ReportError: Aucun compte annuel lisible dans ce fichier.
    """
    if not zipfile.is_zipfile(source):
        source.seek(0)
        return _read_page(source)
    return _read_archive(source, may_hold_another=True)


def read_american_figures(source: IO[bytes]) -> tuple[str, dict[str, list[TaggedAmount]]]:
    """Lit les chiffres d'un rapport américain, dans le fichier que la SEC en tire.

    Args:
        source: Fichier `.xml` de la SEC.

    Returns:
        Le numéro à la SEC de la société dont ce sont les comptes, vide s'il n'y en a pas un seul,
        puis ses chiffres par norme : `us-gaap`, et `dei` pour la première page. Un seul par
        étiquette, devise et période ; aucun quand le rapport se contredit. Ceux d'une filiale qui
        dépose le même rapport sont laissés de côté, comme tous ceux d'une partie du groupe.

    Raises:
        ReportError: Le fichier est mal formé.
    """
    tagged = _TaggedPage(_AMERICAN_STANDARDS, _SEC_SCHEME)
    tagged.read(source)
    return tagged.issuer(), tagged.figures()


def _read_archive(source: IO[bytes], *, may_hold_another: bool) -> CompanyAccounts:
    """Lit le rapport rangé dans une archive, ou dans une archive qu'elle contient.

    Args:
        source: Archive.
        may_hold_another: Vrai pour chercher aussi dans ses archives. Un seul étage : les vrais
            dépôts n'en ont pas plus, et une archive piégée peut en avoir une infinité.
    """
    try:
        with zipfile.ZipFile(source) as archive:
            for entry in _biggest_first(archive, _REPORT_SUFFIXES):
                try:
                    with archive.open(entry) as page:
                        return _read_page(page)
                except ReportError as error:
                    logger.debug("Page ignorée : %s", error)
            for entry in _biggest_first(archive, _ARCHIVE_SUFFIXES) if may_hold_another else ():
                try:
                    with archive.open(entry) as packed, TemporaryFile() as inner:
                        shutil.copyfileobj(packed, inner, _CHUNK_BYTES)
                        return _read_archive(inner, may_hold_another=False)
                except ReportError as error:
                    logger.debug("Archive ignorée : %s", error)
    except _BROKEN_ARCHIVE as error:
        raise ReportError(f"archive abîmée ({type(error).__name__})") from error
    raise ReportError("aucune page avec des comptes étiquetés")


def _biggest_first(archive: zipfile.ZipFile, suffixes: tuple[str, ...]) -> list[zipfile.ZipInfo]:
    """Fichiers d'une sorte, du plus gros au plus petit : le rapport d'abord, puis ses annexes.

    Raises:
        ReportError: L'un d'eux est trop gros. Sa taille annoncée borne ce qui en sera lu.
    """
    entries = [entry for entry in archive.infolist() if entry.filename.lower().endswith(suffixes)]
    entries.sort(key=lambda entry: entry.file_size, reverse=True)
    if entries and entries[0].file_size > _MAX_REPORT_BYTES:
        raise ReportError("rapport trop gros")
    return entries


def _read_page(page: IO[bytes]) -> CompanyAccounts:
    tagged = _TaggedPage()
    tagged.read(page)
    return tagged.accounts()


class _TaggedPage:
    """Chiffres, périodes et devises relevés dans une page, sans la garder en mémoire.

    Args:
        standards: Normes à reconnaître, avec l'adresse de chacune.
        scheme: Registre du code de la société.
    """

    def __init__(self, standards: _Standards = _STANDARDS, scheme: str = _LEI_SCHEME) -> None:
        self._standards, self._scheme = standards, scheme
        self._standard = lru_cache(maxsize=256)(partial(_find_standard, standards))
        self._prefixes: dict[str, AccountingStandard] = {}
        self._contexts: dict[str, _Context] = {}
        self._units: dict[str, str] = {}
        self._facts: list[_Fact] = []
        self._open_facts: list[_Fact] = []
        self._issuers: set[str] = set()
        self._context = _Context()
        self._unit = ""
        self._text: list[str] | None = None
        self._depth = 0

    def read(self, page: IO[bytes]) -> None:
        """Parcourt la page.

        Raises:
            ReportError: La page est mal formée, ou trop grosse.
        """
        parser = expat.ParserCreate(namespace_separator=" ")
        parser.buffer_text = True
        parser.StartNamespaceDeclHandler = self._on_namespace
        parser.StartElementHandler = self._on_start
        parser.EndElementHandler = self._on_end
        parser.CharacterDataHandler = self._on_text
        # Aucun rapport n'en a besoin : une entité maison sert surtout à saturer la mémoire, ou
        # à lire un fichier de la machine. Rien d'extérieur à la page n'est jamais chargé.
        parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
        parser.StartDoctypeDeclHandler = self._on_doctype
        parser.EntityDeclHandler = self._on_entity
        read = 0
        try:
            while chunk := page.read(_CHUNK_BYTES):
                read += len(chunk)
                if read > _MAX_REPORT_BYTES:
                    raise ReportError("rapport trop gros")
                parser.Parse(chunk, False)
            parser.Parse(b"", True)
        except (expat.ExpatError, ValueError, *_BROKEN_ARCHIVE) as error:
            raise ReportError(f"page mal formée ({type(error).__name__})") from error

    def accounts(self) -> CompanyAccounts:
        """Range les chiffres par exercice.

        Raises:
            ReportError: Aucun bénéfice annuel étiqueté, donc aucun exercice reconnaissable.
        """
        for _, standard in self._standards:
            amounts = (self._tagged_amount(f) for f in self._facts if f.standard is standard)
            if accounts := build_accounts((a for a in amounts if a is not None), standard):
                issuer = self.issuer()
                return replace(accounts, issuer=issuer if is_valid_lei(issuer) else "")
        raise ReportError("aucun exercice étiqueté")

    def issuer(self) -> str:
        """Code de la société, vide si le rapport n'en donne pas un seul."""
        return next(iter(self._issuers)) if len(self._issuers) == 1 else ""

    def figures(self) -> dict[str, list[TaggedAmount]]:
        """Chiffres de tout le groupe, par norme, sans ceux que le rapport contredit lui-même."""
        found: dict[tuple[str, str, str, date | None, date], list[TaggedAmount]] = defaultdict(list)
        for fact in self._facts:
            if fact.standard and (item := self._tagged_amount(fact)):
                norm = fact.standard.name
                found[norm, item.tag, item.currency, item.start, item.end].append(item)
        figures: dict[str, list[TaggedAmount]] = defaultdict(list)
        for (norm, *_), same in found.items():
            amount = agreed_amount(same)
            if amount is not None:
                figures[norm].append(replace(same[0], amount=amount))
        return figures

    def _tagged_amount(self, fact: _Fact) -> TaggedAmount | None:
        """Chiffre avec sa période et sa devise, ou `None` s'il ne concerne pas tout le groupe."""
        context = self._contexts.get(fact.attributes.get("contextRef", ""))
        currency = self._units.get(fact.attributes.get("unitRef", ""), "")
        amount = _amount(fact)
        if context is None or context.detailed or not currency or amount is None:
            return None
        end = context.dates.get("endDate") or context.dates.get("instant")
        if end is None:
            return None
        start = context.dates.get("startDate")
        return TaggedAmount(fact.tag, currency, start, end, amount, _precision(fact))

    def _on_namespace(self, prefix: str | None, uri: str) -> None:
        if prefix and (standard := self._standard(uri)):
            self._prefixes[prefix] = standard

    def _on_doctype(
        self, _name: str, _system: str | None, _public: str | None, has_own_rules: bool
    ) -> None:
        if has_own_rules:
            raise ValueError("règles déclarées dans la page")

    def _on_entity(self, *_: object) -> None:
        raise ValueError("entité déclarée dans la page")

    def _on_start(self, name: str, attributes: dict[str, str]) -> None:
        self._depth += 1
        if self._depth > _MAX_DEPTH or len(self._open_facts) > _MOST_OPEN_FACTS:
            raise ValueError("balises trop imbriquées")
        uri, _, tag = name.rpartition(" ")
        if (standard := self._standard(uri)) and tag in standard.tags:
            self._open_facts.append(_Fact(attributes, standard, tag, bare=True))
            return
        match tag:
            case "nonFraction":
                prefix, _, tag = attributes.get("name", "").partition(":")
                self._open_facts.append(_Fact(attributes, self._prefixes.get(prefix), tag))
            case "context":
                self._context = _Context()
                self._contexts[attributes.get("id", "")] = self._context
            case "unit":
                self._unit = attributes.get("id", "")
            case "explicitMember" | "typedMember":
                self._context.detailed = True
            case "startDate" | "endDate" | "instant" | "measure":
                self._text = []
            case "identifier" if attributes.get("scheme") == self._scheme:
                self._text = []

    def _on_text(self, text: str) -> None:
        if self._text is not None:
            self._text.append(text)
        for fact in self._open_facts:
            # Un texte trop long n'est pas un nombre : il est laissé de côté, sans être recopié.
            if len(fact.text) <= _LONGEST_NUMBER:
                fact.text += text

    def _on_end(self, name: str) -> None:
        self._depth -= 1
        uri, _, tag = name.rpartition(" ")
        if (standard := self._standard(uri)) and tag in standard.tags:
            self._facts.append(self._open_facts.pop())
            return
        match tag:
            case "nonFraction":
                fact = self._open_facts.pop()
                if fact.standard and fact.tag in fact.standard.tags:
                    self._facts.append(fact)
            case "startDate" | "endDate" | "instant" as kind:
                # Certains outils écrivent aussi l'heure : 2025-12-31T00:00:00.
                self._context.dates[kind] = date.fromisoformat(self._take_text()[:10])
            case "identifier" if self._text is not None:
                self._issuers.add(self._take_text())
            case "measure":
                measure = self._take_text()
                name_only = measure.rpartition(":")[2]
                # Bénéfice par action : la devise d'abord, les actions ensuite.
                if (":" in measure and "iso4217" in measure) or name_only == SHARES:
                    self._units.setdefault(self._unit, name_only)

    def _take_text(self) -> str:
        text = "".join(self._text or ()).strip()
        self._text = None
        return text


def _find_standard(standards: _Standards, uri: str) -> AccountingStandard | None:
    """Norme comptable désignée par une adresse, si elle est connue."""
    return next((standard for address, standard in standards if address.fullmatch(uri)), None)


def _amount(fact: _Fact) -> float | None:
    """Valeur d'un chiffre en unités entières, ou `None` s'il est vide ou écrit autrement."""
    attributes = fact.attributes
    if attributes.get(_XSI_NIL) in ("true", "1") or len(fact.text) > _LONGEST_NUMBER:
        return None
    if fact.bare:
        return _number(fact.text.strip())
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
    amount = _number(digits.replace(decimal_mark, "."), attributes.get("scale", "0"))
    return -amount if amount and attributes.get("sign") == "-" else amount


def _number(digits: str, scale: str = "0") -> float | None:
    try:
        # En décimal : 4 279 271,6 millions multiplié en binaire perdrait un demi-millième.
        amount = float(Decimal(digits).scaleb(int(scale)))
    except (ValueError, InvalidOperation):
        return None
    return amount if isfinite(amount) else None


def _precision(fact: _Fact) -> float:
    """Écart maximal entre le chiffre écrit et le vrai : 500 000 pour un chiffre en millions."""
    decimals = fact.attributes.get("decimals", "")
    try:
        return 0.5 * 10.0 ** -int(decimals)
    except (ValueError, OverflowError):  # "INF" : chiffre exact
        return 0.0
