"""Écriture et relecture du répertoire des sociétés : leurs titres, leurs cours, leur métier."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from modules.portfolio.adapters.published_rates import read_rates, write_rates
from modules.portfolio.adapters.typed_json import require, require_different, require_version
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.daily_price import PriceKind
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.listed_company import CompanyDirectory, ListedCompany
from modules.portfolio.entities.quote import Quote

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 1
# Groupe des sociétés françaises, dont les comptes ont leur propre fichier.
FRENCH_GROUP = "fr"
_GROUP = re.compile(rf"\d\d|{FRENCH_GROUP}")
_NEWER_GROUP = re.compile(r"[a-z]{2}")
_CIK = re.compile(r"[1-9]\d{0,9}")
_LONGEST_TEXT = 100


class UnreadableDirectory(ValueError):
    """Le répertoire des sociétés n'a pas la forme attendue."""


def write_directory(
    companies: Iterable[ListedCompany], rates: Mapping[date, Mapping[str, float]]
) -> dict[str, Any]:
    """Prépare le répertoire pour un fichier JSON.

    Args:
        companies: Les sociétés. Tous leurs cours sont en euros.
        rates: Unités de chaque devise pour un euro, par jour.
    """
    return {
        "version": VERSION,
        "rates": write_rates(rates),
        "companies": {
            known.company: [known.group, [_write(isin, q) for isin, q in known.quotes.items()]]
            for known in companies
        },
    }


def _write(isin: str, quote: Quote) -> list[Any]:
    jumps = quote.jumps
    return [
        isin,
        float(quote.price),
        quote.day.isoformat(),
        quote.kind,
        quote.source,
        quote.one_share,
        None
        if jumps is None
        else [
            [
                jump.last_old_day.isoformat(),
                jump.first_new_day.isoformat(),
                jump.verdict,
                jump.ratio,
                jump.evidence,
            ]
            for jump in jumps
        ],
    ]


def read_directory(content: Any, today: date) -> CompanyDirectory:
    """Relit le répertoire, et le refuse en entier si une ligne est impossible.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Raises:
        UnreadableDirectory: Le fichier est abîmé, vide, ou d'une version inconnue.
        NewerVersion: Cet Iris est trop ancien pour le lire.
    """
    try:
        require_version(content, VERSION, {"rates", "companies"})
        rates = read_rates(content["rates"], today)
        companies = {
            company: _read_company(company, entry, today)
            for company, entry in content["companies"].items()
            if not _is_newer_group(entry[0])
        }
        require(bool(companies), "aucune société")
        titles = [
            (isin, known.company) for known in companies.values() for isin in _titles_of(known)
        ]
        require_different((isin for isin, _ in titles), "titre en double")
    except (AttributeError, LookupError, TypeError, ValueError, ArithmeticError) as error:
        raise UnreadableDirectory(f"{type(error).__name__} : {error}") from error
    return CompanyDirectory(companies, rates, dict(titles))


def _titles_of(known: ListedCompany) -> Iterable[str]:
    # Une société française est rangée sous le code de son action, même sans cours récent.
    return {*known.quotes, known.company} if known.group == FRENCH_GROUP else known.quotes


def _is_newer_group(group: Any) -> bool:
    """Vrai pour un groupe ajouté depuis, comme un autre pays : ses comptes ne se liraient pas."""
    require(type(group) is str, "métier inattendu")
    return bool(_NEWER_GROUP.fullmatch(group)) and not _GROUP.fullmatch(group)


def _read_company(company: str, entry: Sequence[Any], today: date) -> ListedCompany:
    group, rows, *_newer = entry
    require(bool(_GROUP.fullmatch(group)), "métier inattendu")
    is_known = is_valid_isin if group == FRENCH_GROUP else _CIK.fullmatch
    require(bool(is_known(company)), "code de société impossible")
    quotes = {row[0]: _read_quote(row, today) for row in rows}
    require(len(quotes) == len(rows) and all(map(is_valid_isin, quotes)), "titre impossible")
    return ListedCompany(company, group, quotes)


def _read_quote(row: Sequence[Any], today: date) -> Quote:
    _isin, price, day, kind, source, one_share, jumps, *_newer = row
    require(type(price) in (int, float) and 0 < price < math.inf, "cours impossible")
    require(type(source) is str and 0 < len(source) <= _LONGEST_TEXT, "source inattendue")
    require(type(one_share) is bool, "titre mal décrit")
    traded = date.fromisoformat(day)
    require(traded <= today, "cours à venir")
    return Quote(
        Decimal(repr(price)),
        Currency.EURO,
        traded,
        PriceKind(kind),
        source,
        None if jumps is None else tuple(map(_read_jump, jumps)),
        one_share,
    )


def _read_jump(row: Sequence[Any]) -> PriceJump:
    last_old_day, first_new_day, verdict, ratio, evidence, *_newer = row
    require(type(ratio) in (int, float) and 0 < ratio < math.inf, "division impossible")
    require(type(evidence) is str and len(evidence) <= _LONGEST_TEXT, "preuve inattendue")
    return PriceJump(
        date.fromisoformat(last_old_day),
        date.fromisoformat(first_new_day),
        Verdict(verdict),
        float(ratio),
        evidence,
    )
