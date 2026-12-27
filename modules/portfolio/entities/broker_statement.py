"""Ce qu'Iris a lu dans le relevé d'un courtier, avant que la personne ne le valide."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class FileProblem(StrEnum):
    """Pourquoi un fichier ne donne rien."""

    UNSUPPORTED = "unsupported"
    TOO_BIG = "too_big"
    TOO_LONG = "too_long"
    PROTECTED = "protected"
    UNREADABLE = "unreadable"
    NO_ISIN = "no_isin"


class BrokerFileError(Exception):
    """Le fichier n'a pas pu être lu."""

    def __init__(self, problem: FileProblem) -> None:
        """Garde la raison, jamais le nom ni le contenu du fichier."""
        super().__init__(problem.value)
        self.problem = problem


class LineDoubt(StrEnum):
    """Pourquoi une ligne lue est à vérifier avant d'être gardée."""

    TODAY_PRICE = "today_price"
    TWO_READINGS = "two_readings"
    OTHER_AMOUNT = "other_amount"
    DAY_OR_MONTH = "day_or_month"
    MOVED = "moved"
    MAYBE_SOLD = "maybe_sold"
    NOT_CONFIRMED = "not_confirmed"
    TWICE = "twice"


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
        doubts: Ce qui empêche d'en être sûr.
    """

    isin: str
    name: str
    quantity: float | None
    price: float | None
    currency: str | None
    day: date | None
    doubts: tuple[LineDoubt, ...] = ()

    @property
    def is_sure(self) -> bool:
        """Vrai si tout est lu, et sans aucun doute."""
        return self.quantity is not None and self.price is not None and not self.doubts


@dataclass(frozen=True)
class Statement:
    """Un relevé.

    Attributes:
        lines: Ce qui est encore détenu.
        sold: Titres entièrement revendus, laissés de côté.
        unclear: Codes des titres dont le relevé montre plus de ventes que d'achats : il lui manque
            le début de l'histoire.
        cancelled: Opérations annulées, refusées ou pas encore faites, laissées de côté.
    """

    lines: tuple[FoundLine, ...]
    sold: int = 0
    unclear: tuple[str, ...] = ()
    cancelled: int = 0
