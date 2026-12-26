"""Comparaison d'une société avec d'autres, ou avec elle-même : des positions, jamais une note."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.metric import Metric


class PeerCaveat(StrEnum):
    """Réserve sur un groupe de sociétés comparées."""

    SMALL_GROUP = "small_group"
    ANY_SIZE = "sizes_not_comparable"
    OTHER_STANDARD = "other_accounting_standard"
    OTHER_CURRENCY = "other_currency"
    ESTIMATED_VALUES = "some_values_are_estimated"


@dataclass(frozen=True)
class ComparableCompany:
    """Ce qui décide si deux sociétés se comparent.

    Attributes:
        company: Son code : numéro de la SEC, ou code ISIN.
        name: Son nom.
        business: Son métier.
        sic: Son code SIC, vide s'il est inconnu.
        end: Dernier jour des douze mois comparés.
        standard: Norme comptable.
        currency: Devise des comptes.
        size: Ventes de ces douze mois, ou actif d'une société financière. `None` sans ce chiffre.
    """

    company: str
    name: str
    business: BusinessType
    sic: str
    end: date
    standard: str
    currency: str
    size: Decimal | None


@dataclass(frozen=True)
class Distribution:
    """Résumé d'une suite de valeurs.

    Attributes:
        count: Nombre de valeurs.
        median: Valeur du milieu.
        lower_quartile: Un quart des valeurs sont en dessous. `None` si elles sont trop peu.
        upper_quartile: Un quart des valeurs sont au-dessus. `None` si elles sont trop peu.
    """

    count: int
    median: Decimal
    lower_quartile: Decimal | None = None
    upper_quartile: Decimal | None = None


@dataclass(frozen=True)
class PeerMetric:
    """Un indicateur de la société face au même chez les autres.

    Attributes:
        metric: Celui de la société, avec sa valeur ou la raison de son absence.
        distribution: Valeurs des autres, `None` si trop peu en ont une.
        rank: Part des autres qui ont une valeur plus basse, `None` si elles sont trop peu. Haut ne
            veut pas dire bon : une dette aussi peut être haute.
        missing: Sociétés du groupe sans valeur pour cet indicateur.
        caveats: Réserves propres à cet indicateur.
    """

    metric: Metric
    distribution: Distribution | None
    rank: Decimal | None
    missing: tuple[str, ...]
    caveats: frozenset[PeerCaveat] = frozenset()


@dataclass(frozen=True)
class PeerComparison:
    """Une société face à ses semblables.

    Attributes:
        peers: Les autres, de la plus proche en taille à la plus éloignée.
        metrics: Un résultat par indicateur.
        caveats: Réserves qui valent pour tout le groupe.
    """

    peers: tuple[ComparableCompany, ...]
    metrics: tuple[PeerMetric, ...]
    caveats: frozenset[PeerCaveat]


@dataclass(frozen=True)
class PastComparison:
    """Un indicateur face à son propre passé.

    Attributes:
        current: Valeur récente.
        past: Valeurs des exercices d'avant, de la plus récente à la plus ancienne.
        distribution: Leur résumé.
        lowest: Plus basse valeur passée.
        highest: Plus haute valeur passée.
    """

    current: Metric
    past: tuple[Metric, ...]
    distribution: Distribution
    lowest: Decimal
    highest: Decimal
