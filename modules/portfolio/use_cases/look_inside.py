"""Ouvre les fonds : ce qu'ils contiennent, et ce que la personne possède vraiment à travers eux.

Deux ETF et trois actions peuvent faire un seul pari : la même société, plusieurs fois. Les parts
données ici sont des estimations, tirées d'un fonds américain qui suit le même indice ou un indice
voisin. Un fonds dont l'indice n'est pas reconnu est nommé, jamais supposé.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from itertools import combinations

from modules.portfolio.entities.fund_contents import (
    ContentsBook,
    HeldCompany,
    Inside,
    Overlap,
    OwnedCompany,
    Ownership,
)
from modules.portfolio.entities.holding import Line
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.use_cases.find_exposure import find_place
from modules.portfolio.use_cases.find_index import find_index
from modules.portfolio.use_cases.find_names import short_name

_SHOWN_COMPANIES = 10
_SHOWN_OVERLAPS = 5
# En dessous, deux fonds ont surtout des sociétés différentes.
_CLEAR_OVERLAP = 0.2
# Fonds qui reçoivent le résultat de l'indice par contrat, souvent pour entrer dans un PEA.
_BY_CONTRACT = re.compile(r"\b(?:swap|pea|sf)\b", re.IGNORECASE)
# « Alibaba Group Holding Ltd. (ADRs) » est Alibaba.
_RECEIPT = re.compile(r"\b(?:sponsored\s+)?[ag]d[rs]s?\b", re.IGNORECASE)


def look_inside(name: str, kind: SecurityKind, book: ContentsBook | None) -> Inside | None:
    """Ce que contient un fonds, `None` si Iris n'en sait rien.

    Args:
        name: Nom du titre.
        kind: Sa nature.
        book: Contenu des indices connus, `None` s'il n'est pas arrivé.
    """
    index = None if book is None else find_index(name, kind)
    contents = None if book is None or index is None else book.indexes.get(index.contents)
    if index is None or contents is None:
        return None
    return Inside(index, contents, bool(_BY_CONTRACT.search(name)))


def currencies_of(line: Line, inside: Inside | None) -> Mapping[str, float]:
    """Monnaies dont dépend une ligne, avec leur part. Le code vide regroupe ce qu'Iris ignore.

    Args:
        line: La ligne.
        inside: Son contenu, si c'est un fonds connu.
    """
    # Un fonds protégé ne dépend que d'une monnaie, quoi qu'il contienne.
    if inside is None or line.exposure.is_hedged:
        return {line.exposure.currency or "": 1.0}
    return inside.contents.currencies


def places_of(line: Line, inside: Inside | None) -> Mapping[str, float]:
    """Endroits dont dépend une ligne, avec leur part.

    Args:
        line: La ligne.
        inside: Son contenu, si c'est un fonds connu.
    """
    if inside is None:
        return {line.exposure.place: 1.0}
    places: defaultdict[str, float] = defaultdict(float)
    for country, share in inside.contents.countries.items():
        places[find_place(country)] += share
    return places


class _Companies:
    """Reconnaît une société d'un fonds à l'autre, par le code de ses actions ou par son nom."""

    def __init__(self) -> None:
        self.names: list[str] = []
        self._numbers: dict[str, int] = {}

    def number(self, name: str, isins: Sequence[str]) -> int:
        """Numéro d'une société, nouveau si elle n'a pas encore été vue."""
        marks = [*isins, " ".join(short_name(_RECEIPT.sub(" ", name)))]
        marks = [mark for mark in marks if mark]
        known = next((self._numbers[mark] for mark in marks if mark in self._numbers), None)
        number = len(self.names) if known is None else known
        if known is None:
            self.names.append(name)
        for mark in marks:
            self._numbers.setdefault(mark, number)
        return number


def find_ownership(lines: Sequence[Line], book: ContentsBook | None) -> Ownership | None:
    """Ce que la personne possède vraiment, une fois ses fonds ouverts.

    Args:
        lines: Les lignes du portefeuille.
        book: Contenu des indices connus.

    Returns:
        `None` si aucun fonds n'a pu être ouvert : ses lignes disent alors déjà tout.
    """
    companies = _Companies()
    shares: defaultdict[int, float] = defaultdict(float)
    direct: defaultdict[int, float] = defaultdict(float)
    funds: Counter[int] = Counter()
    opened: list[tuple[Line, Inside, dict[int, float]]] = []
    unknown = []
    for line in lines:
        if line.weight is None:
            continue
        if line.kind is not SecurityKind.FUND:
            number = companies.number(line.name, (line.isin,))
            shares[number] += line.weight
            direct[number] += line.weight
            continue
        inside = look_inside(line.name, line.kind, book)
        if inside is None:
            unknown.append(line)
            continue
        held = _numbered(inside.contents.largest, companies)
        opened.append((line, inside, held))
        funds.update(held.keys())
        for number, weight in held.items():
            shares[number] += line.weight * weight
    if not opened:
        return None
    largest = sorted(shares, key=lambda number: (-shares[number], companies.names[number]))
    return Ownership(
        covered=1 - sum(line.weight or 0.0 for line in unknown),
        unknown=tuple(line.name for line in unknown),
        largest=tuple(
            OwnedCompany(companies.names[n], shares[n], direct[n], funds[n])
            for n in largest[:_SHOWN_COMPANIES]
        ),
        overlaps=_overlaps(opened),
    )


def _numbered(largest: Sequence[HeldCompany], companies: _Companies) -> dict[int, float]:
    held: defaultdict[int, float] = defaultdict(float)
    for company in largest:
        held[companies.number(company.name, company.isins)] += company.weight
    return dict(held)


def _overlaps(opened: Sequence[tuple[Line, Inside, dict[int, float]]]) -> tuple[Overlap, ...]:
    """Fonds qui se ressemblent, deux par deux, les plus proches en premier."""
    found = [
        Overlap(
            line.name,
            other.name,
            sum(min(weight, others.get(number, 0.0)) for number, weight in held.items()),
            inside.index.name == same.index.name,
            not (inside.index.is_same and same.index.is_same),
        )
        for (line, inside, held), (other, same, others) in combinations(opened, 2)
    ]
    clear = [overlap for overlap in found if overlap.share >= _CLEAR_OVERLAP]
    return tuple(sorted(clear, key=lambda overlap: -overlap.share)[:_SHOWN_OVERLAPS])
