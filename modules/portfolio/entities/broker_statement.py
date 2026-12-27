"""Ce qu'Iris a lu dans le relevé d'un courtier, avant que la personne ne le valide."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class FileProblem(StrEnum):
    """Pourquoi un fichier ne donne rien."""

    UNSUPPORTED = "unsupported"
    TOO_BIG = "too_big"
    PROTECTED = "protected"
    UNREADABLE = "unreadable"
    NO_ISIN = "no_isin"


class BrokerFileError(Exception):
    """Le fichier n'a pas pu être lu."""

    def __init__(self, problem: FileProblem) -> None:
        """Garde la raison, jamais le nom ni le contenu du fichier."""
        super().__init__(problem.value)
        self.problem = problem


@dataclass(frozen=True)
class FoundLine:
    """Un achat lu dans un relevé.

    Attributes:
        isin: Code du titre.
        name: Son nom dans le relevé, vide s'il n'y est pas.
        quantity: Nombre de titres encore détenus, `None` si Iris n'a retrouvé que le code.
        price: Prix payé pour un titre, `None` si le relevé ne le dit pas.
        currency: Sa devise, `None` si le relevé ne la dit pas.
        day: Jour de l'achat, `None` si le relevé ne le dit pas.
        is_sure: Faux si le prix lu est peut-être le cours du jour, ou si un nombre semble mal lu.
    """

    isin: str
    name: str
    quantity: float | None
    price: float | None
    currency: str | None
    day: date | None
    is_sure: bool


@dataclass(frozen=True)
class Statement:
    """Un relevé.

    Attributes:
        lines: Ce qui est encore détenu.
        sold: Titres entièrement revendus, laissés de côté.
        unclear: Codes des titres dont le relevé montre plus de ventes que d'achats : il lui manque
            le début de l'histoire.
    """

    lines: tuple[FoundLine, ...]
    sold: int = 0
    unclear: tuple[str, ...] = ()
