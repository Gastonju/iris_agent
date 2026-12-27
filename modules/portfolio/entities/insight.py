"""Une tendance, et un constat : ce que des indicateurs disent, en mots, avec leurs preuves."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from modules.portfolio.entities.metric import Confidence, Metric
from modules.portfolio.entities.statement import Amount


class Direction(StrEnum):
    """Sens d'une suite de valeurs, ou d'une seule variation."""

    RISING = "rising"
    FALLING = "falling"
    STABLE = "stable"
    MIXED = "mixed"


@dataclass(frozen=True)
class Trend:
    """Un indicateur sur plusieurs périodes qui se suivent.

    Attributes:
        points: Valeurs connues, de la plus récente à la plus ancienne, sans trou.
        direction: Sens de toutes les variations, `MIXED` si elles ne vont pas dans le même.
        streak: Nombre de variations de même sens que la dernière, en partant de la plus récente.
    """

    points: tuple[Metric, ...]
    direction: Direction
    streak: int


@dataclass(frozen=True)
class Insight:
    """Un constat rédigé à partir de deux valeurs d'un indicateur.

    Attributes:
        current: Valeur récente.
        previous: Valeur de la même période, un an plus tôt.
        direction: Sens de la variation.
        is_better: Vrai si ce sens est d'ordinaire bon signe, `None` s'il ne dit rien.
        observation: Ce qui a changé, en chiffres.
        interpretation: Ce que ce changement veut dire. Jamais sa cause.
        evidence: Montants dont les deux valeurs sont tirées.
        limitations: Raisons de lire ce constat avec prudence.
    """

    current: Metric
    previous: Metric
    direction: Direction
    observation: str
    interpretation: str
    evidence: tuple[Amount, ...]
    limitations: tuple[str, ...]
    is_better: bool | None = None

    @property
    def confidence(self) -> Confidence:
        """Celle de la moins solide des deux valeurs."""
        both = {self.current.confidence, self.previous.confidence}
        weakest_first = (Confidence.LOW, Confidence.MEDIUM)
        return next((level for level in weakest_first if level in both), Confidence.HIGH)
