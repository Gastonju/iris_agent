"""Relie l'action d'un groupe étranger aux comptes qu'il dépose à la SEC.

ASML, SAP ou Toyota publient aussi leurs comptes aux États-Unis, sous un numéro. Leur action
d'Amsterdam, de Francfort ou de Tokyo a un code ISIN. Aucun fichier libre ne donne la
correspondance : elle se déduit du nom et du pays, et seulement quand un seul titre et une seule
société conviennent. Au moindre doute, le titre reste sans comptes.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from modules.portfolio.use_cases.find_names import short_name

_HOME = "US"
# Pays où un groupe américain s'enregistre sans y travailler : son action en porte le code.
_ADOPTED = frozenset("BM CH CW CY GB GG IE IL JE KY LR LU MH NL PA SG VG".split())
# Formes qui n'existent pas aux États-Unis. La SEC y range pourtant Shell plc.
_FOREIGN_FORMS = frozenset("ab ag as asa bv kgaa nv oyj plc sa se spa".split())
# « A/S » s'écrit aussi « AS ».
_SPLIT_FORM = re.compile(r"\b(\w)/(\w)\b")
_FORMS = {
    "limited": "ltd",
    "corporation": "corp",
    "incorporated": "inc",
    "company": "co",
}


@dataclass(frozen=True)
class Filer:
    """Société qui dépose ses comptes à la SEC.

    Attributes:
        name: Son nom.
        country: Son pays selon la SEC, en deux lettres. Vide s'il est inconnu.
        has_american_share: Vrai si une action américaine lui est déjà reliée.
    """

    name: str
    country: str
    has_american_share: bool = False


def link_titles(filers: Mapping[str, Filer], shares: Mapping[str, str]) -> dict[str, str]:
    """Trouve la société de chaque action étrangère.

    Args:
        filers: Sociétés de la SEC, par numéro.
        shares: Nom de chaque action hors des États-Unis, par code ISIN. Deux actions d'une même
            société ne valent pas toujours le même prix : aucune n'est alors reliée.

    Returns:
        Numéro de la société, par code ISIN.
    """
    titles: defaultdict[str, list[str]] = defaultdict(list)
    for isin, name in shares.items():
        titles[_plain(name)].append(isin)
    namesakes: defaultdict[str, list[str]] = defaultdict(list)
    for company, filer in filers.items():
        namesakes[_plain(filer.name)].append(company)
    found: dict[str, str] = {}
    for name in titles.keys() & namesakes.keys() - {""}:
        isins = {isin: shares[isin] for isin in titles[name]}
        companies = namesakes[name]
        if len(companies) == 1:
            title = _only_title(filers[companies[0]], isins)
            if title is not None:
                found[title] = companies[0]
        else:
            found |= _twins(companies, filers, isins)
    return found


def _only_title(filer: Filer, isins: Mapping[str, str]) -> str | None:
    """Le titre de cette société, s'il n'y en a qu'un qui convienne."""
    at_home = [isin for isin in isins if isin[:2] == filer.country]
    if at_home:
        return at_home[0] if len(at_home) == 1 else None
    form = _form(filer.name)
    if filer.country == _HOME and _FOREIGN_FORMS.isdisjoint(form):
        adopted = [] if filer.has_american_share else [i for i in isins if i[:2] in _ADOPTED]
        isins = {isin: isins[isin] for isin in adopted}
    # « Largo Inc. » du Canada n'est pas « Largo SA » de Paris.
    same = [isin for isin, name in isins.items() if _form(name) == form]
    return same[0] if len(same) == 1 else None


def _twins(
    companies: Collection[str], filers: Mapping[str, Filer], isins: Mapping[str, str]
) -> dict[str, str]:
    """Sociétés de même nom, comme UBS AG et UBS Group AG : la forme et le pays les séparent."""
    owners = {
        isin: [
            company
            for company in companies
            if filers[company].country == isin[:2] and _form(filers[company].name) == _form(name)
        ]
        for isin, name in isins.items()
    }
    known = {isin: found[0] for isin, found in owners.items() if len(found) == 1}
    return {i: c for i, c in known.items() if list(known.values()).count(c) == 1}


def _plain(name: str) -> str:
    # « Novo-Nordisk » et « Novo Nordisk ».
    return " ".join(short_name(_SPLIT_FORM.sub(r"\1\2", name))).replace("-", " ")


def _form(name: str) -> tuple[str, ...]:
    """Forme juridique : les mots que `short_name` retire à la fin, sans leurs variantes."""
    letters = re.sub(r"[^\w\s]", "", _SPLIT_FORM.sub(r"\1\2", name)).lower().split()
    known = _plain(name).split()
    return tuple(_FORMS.get(word, word) for word in letters if word not in known)
