"""Grands gérants de fonds qui détiennent une société, d'après la liste qu'ils donnent à la SEC."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class BigHolder:
    """Un gérant.

    Attributes:
        name: Son nom, tel qu'il l'a déclaré.
        value: Ce que valent ses actions, en dollars.
    """

    name: str
    value: int


@dataclass(frozen=True)
class HolderMoves:
    """Ce qui a changé en un trimestre, chez les gérants qui ont donné leur liste les deux fois.

    Attributes:
        more: Combien en ont plus qu'avant, y compris ceux qui n'en avaient pas.
        fewer: Combien en ont moins, y compris ceux qui n'en ont plus.
        change: Évolution du nombre d'actions qu'ils détiennent ensemble. Quand la société en a
            plusieurs sortes, chacune compte pour son prix.
    """

    more: int
    fewer: int
    change: float


@dataclass(frozen=True)
class CompanyHolders:
    """Les gérants d'une société.

    Attributes:
        managers: Combien en détiennent.
        value: Ce que valent toutes leurs actions, en dollars.
        largest: Les plus gros, du premier au dernier.
        moves: Ce qui a changé. `None` si ce n'est plus la même action : divisée, issue d'une
            fusion, ou tout juste arrivée en bourse.
    """

    managers: int
    value: int
    largest: tuple[BigHolder, ...]
    moves: HolderMoves | None


@dataclass(frozen=True)
class HolderBook:
    """Toutes les sociétés.

    Attributes:
        read_on: Jour où ces listes ont été lues.
        filed_until: Dernier jour de dépôt qu'elles couvrent.
        day: Jour que ces listes décrivent, toujours une fin de trimestre.
        before: Fin du trimestre d'avant.
        companies: Leurs gérants, par numéro de société à la SEC.
    """

    read_on: date
    filed_until: date
    day: date
    before: date
    companies: Mapping[str, CompanyHolders]
