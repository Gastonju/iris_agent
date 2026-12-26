"""Ce qu'il faut regarder dans un métier, et ce qu'on ne peut pas y voir."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MissingIndicator:
    """Indicateur attendu par un analyste, mais impossible à calculer avec des données publiques.

    Attributes:
        id: Identifiant stable.
        name: Nom affiché.
        why: Ce qui manque.
    """

    id: str
    name: str
    why: str


@dataclass(frozen=True)
class SectorProfile:
    """Indicateurs propres à un métier.

    Attributes:
        metrics: Identifiants du catalogue, du plus parlant au moins parlant.
        missing: Ceux que ce métier suit, et qu'Iris ne peut pas donner.
    """

    metrics: tuple[str, ...]
    missing: tuple[MissingIndicator, ...] = ()
