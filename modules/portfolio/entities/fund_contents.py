"""Ce que contient un fonds, et ce que la personne possède vraiment à travers lui.

Les fonds européens ne publient pas leur contenu sous une forme que tout le monde peut réutiliser.
Les fonds américains le déposent à la SEC, avec le poids de chaque ligne : celui qui suit le même
indice dit donc ce qu'il y a dans les deux.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class HeldCompany:
    """Une société dans un fonds, toutes ses actions réunies.

    Attributes:
        name: Son nom.
        weight: Sa part du fonds, 0,05 pour 5 %.
        country: Son pays, en deux lettres. Vide si elle n'est qu'enregistrée ailleurs que là où
            elle travaille.
        isins: Codes de ses actions échangées en Europe.
    """

    name: str
    weight: float
    country: str
    isins: tuple[str, ...]


@dataclass(frozen=True)
class IndexContents:
    """Contenu d'un indice, lu dans le rapport d'un fonds américain qui le suit.

    Attributes:
        fund: Nom de ce fonds.
        day: Jour de l'inventaire.
        page: Page de ce rapport.
        companies: Nombre de sociétés.
        largest: Les plus grosses, dans l'ordre.
        countries: Part de chaque pays. La somme fait 1.
        currencies: Part de chaque monnaie. La somme fait 1.
    """

    fund: str
    day: date
    page: str
    companies: int
    largest: tuple[HeldCompany, ...]
    countries: Mapping[str, float]
    currencies: Mapping[str, float]


@dataclass(frozen=True)
class ContentsBook:
    """Contenu de chaque indice connu, par code (voir `find_index`)."""

    indexes: Mapping[str, IndexContents]


@dataclass(frozen=True)
class FollowedIndex:
    """Indice que suit un fonds, d'après son nom.

    Attributes:
        name: Nom de l'indice.
        contents: Code de ce qu'Iris connaît de plus proche.
        is_same: Faux si c'est seulement un indice voisin : mêmes gros noms, parts un peu
            différentes.
    """

    name: str
    contents: str
    is_same: bool = True


@dataclass(frozen=True)
class Inside:
    """Ce qu'il y a dans un fonds.

    Attributes:
        index: L'indice qu'il suit.
        contents: Son contenu, ou celui d'un indice voisin.
        is_by_contract: Vrai s'il reçoit sans doute le résultat de l'indice par contrat : il peut
            alors détenir autre chose.
    """

    index: FollowedIndex
    contents: IndexContents
    is_by_contract: bool = False


@dataclass(frozen=True)
class OwnedCompany:
    """Une société possédée, en direct ou à travers des fonds.

    Attributes:
        name: Son nom.
        share: Sa part de tout l'argent.
        direct: Ce qui, dans cette part, vient d'actions achetées en direct.
        funds: Nombre de fonds qui la contiennent.
    """

    name: str
    share: float
    direct: float
    funds: int


@dataclass(frozen=True)
class Overlap:
    """Ce que deux fonds ont en commun.

    Attributes:
        first: Nom du premier.
        second: Nom du second.
        share: Part identique dans les deux, au moins : les petites lignes ne sont pas comptées.
        is_same_index: Vrai s'ils suivent le même indice.
        is_rough: Vrai si l'un des deux est lu dans un indice voisin du sien : la part n'est alors
            qu'un ordre de grandeur.
    """

    first: str
    second: str
    share: float
    is_same_index: bool
    is_rough: bool = False


@dataclass(frozen=True)
class Ownership:
    """Ce que la personne possède vraiment, une fois les fonds ouverts.

    Attributes:
        covered: Part de l'argent dont Iris connaît le contenu.
        unknown: Noms des fonds dont il ne le connaît pas.
        largest: Les plus grosses sociétés, dans l'ordre.
        overlaps: Fonds qui se ressemblent, les plus proches en premier.
    """

    covered: float
    unknown: tuple[str, ...]
    largest: tuple[OwnedCompany, ...]
    overlaps: tuple[Overlap, ...]
