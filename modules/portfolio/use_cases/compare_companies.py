"""Compare une société à ses semblables, et à son propre passé.

Deux sociétés ne se comparent que si elles font le même métier, au même moment. Les montants ne se
comparent pas : seuls les rapports et les croissances le sont, ce qui évite aussi toute conversion
de devise. Un écart avec les autres n'est ni une qualité ni un défaut : un multiple plus bas que
celui des autres ne prouve pas qu'une action est bon marché.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.comparison import (
    ComparableCompany,
    Distribution,
    PastComparison,
    PeerCaveat,
    PeerComparison,
    PeerMetric,
)
from modules.portfolio.entities.metric import Metric, MetricDefinition, Status, Unit
from modules.portfolio.entities.statement import Statement, StatementHistory, StatementKind
from modules.portfolio.use_cases.calculate_metrics import calculate_metric, same_contents

# Au-delà, les sociétés ajoutées sont trop différentes pour apprendre quelque chose.
_MOST_PEERS = 30
# En dessous, le milieu ne résume rien.
_FEWEST_FOR_MEDIAN = 3
# Deux valeurs au moins dans chaque quart.
_FEWEST_FOR_QUARTILES = 8
# Deux exercices qui se terminent à plus de six mois d'écart ne racontent pas la même année.
_LONGEST_GAP_DAYS = 183
# Au-delà, un géant et un débutant n'ont plus grand-chose en commun.
_SIZE_FACTOR = 10
_QUARTER = Decimal("0.25")
_HALF = Decimal("0.5")
# Métiers assez précis pour se comparer sans code SIC, que les sociétés françaises n'ont pas.
_PRECISE_BUSINESSES = frozenset({BusinessType.BANK, BusinessType.INSURER})


def closest_statement(history: StatementHistory, end: date) -> Statement | None:
    """Douze mois d'une société qui se terminent au plus près de cette date.

    Args:
        history: Relevés de la société.
        end: Dernier jour des comptes auxquels les comparer.
    """
    # À date égale, l'exercice : ses comptes sont audités.
    return min(
        (*history.years, *history.trailing_years),
        key=lambda s: (abs((s.end - end).days), s.kind is not StatementKind.YEAR),
        default=None,
    )


def find_peers(
    company: ComparableCompany, others: Iterable[ComparableCompany]
) -> tuple[ComparableCompany, ...]:
    """Sociétés du même métier et de la même époque, les plus proches en taille d'abord.

    Args:
        company: Société à situer.
        others: Toutes les sociétés connues.
    """
    alike = (other for other in others if _is_comparable(company, other))
    return tuple(sorted(alike, key=lambda peer: _distance(company, peer))[:_MOST_PEERS])


def compare_with_peers(
    company: ComparableCompany,
    metrics: Mapping[str, Metric],
    peers: Sequence[tuple[ComparableCompany, Mapping[str, Metric]]],
) -> PeerComparison:
    """Situe les indicateurs d'une société parmi ceux de ses semblables.

    Args:
        company: Société à situer.
        metrics: Ses indicateurs, par identifiant.
        peers: Ses semblables, avec leurs indicateurs.
    """
    group = tuple(peer for peer, _ in peers)
    signs = {
        PeerCaveat.SMALL_GROUP: len(group) < _FEWEST_FOR_QUARTILES,
        PeerCaveat.ANY_SIZE: not all(_has_similar_size(company, peer) for peer in group),
        PeerCaveat.OTHER_STANDARD: any(peer.standard != company.standard for peer in group),
        PeerCaveat.OTHER_CURRENCY: any(peer.currency != company.currency for peer in group),
    }
    return PeerComparison(
        group,
        tuple(
            _against_peers(metric, {peer.company: found.get(name) for peer, found in peers})
            for name, metric in metrics.items()
            if metric.definition.unit is not Unit.MONEY
        ),
        frozenset(caveat for caveat, present in signs.items() if present),
    )


def compare_with_past(
    definition: MetricDefinition,
    statements: Sequence[Statement],
    business: BusinessType = BusinessType.UNKNOWN,
) -> PastComparison | None:
    """Situe un indicateur dans le passé de la société, `None` s'il y a trop peu d'exercices.

    Une année calculée avec d'autres lignes de comptes est laissée de côté.

    Args:
        definition: Indicateur à situer.
        statements: Relevés de même durée, du plus récent au plus ancien.
        business: Métier de la société.
    """
    found = [calculate_metric(definition, each, statements, business) for each in statements]
    if not found or found[0].value is None:
        return None
    past = [
        metric
        for metric in found[1:]
        if metric.value is not None and same_contents(metric.inputs, found[0].inputs)
    ]
    values = _values(past)
    distribution = _distribution(values)
    if distribution is None:
        return None
    return PastComparison(found[0], tuple(past), distribution, min(values), max(values))


def _is_comparable(company: ComparableCompany, other: ComparableCompany) -> bool:
    """Même métier au sens étroit, et douze mois qui se terminent à la même époque."""
    if (
        other.company == company.company
        or other.business is not company.business
        or abs((other.end - company.end).days) > _LONGEST_GAP_DAYS
    ):
        return False
    if company.sic and other.sic:
        return company.sic == other.sic
    return company.business in _PRECISE_BUSINESSES


def _size_gap(company: ComparableCompany, other: ComparableCompany) -> Decimal | None:
    """Nombre de fois que l'une contient l'autre. Dans deux devises, il ne se sait pas."""
    if company.currency != other.currency or not company.size or not other.size:
        return None
    smaller, larger = sorted((company.size, other.size))
    return larger / smaller if smaller > 0 else None


def _has_similar_size(company: ComparableCompany, other: ComparableCompany) -> bool:
    gap = _size_gap(company, other)
    return gap is not None and gap <= _SIZE_FACTOR


def _distance(company: ComparableCompany, peer: ComparableCompany) -> tuple[bool, Decimal, str]:
    """Rang d'une semblable ; celles dont la taille ne se compare pas viennent à la fin."""
    gap = _size_gap(company, peer)
    return gap is None, gap or Decimal(0), peer.company


def _against_peers(metric: Metric, others: Mapping[str, Metric | None]) -> PeerMetric:
    known = [other for other in others.values() if other is not None and other.value is not None]
    values = _values(known)
    rank = None
    if metric.value is not None and len(values) >= _FEWEST_FOR_QUARTILES:
        below = sum(value < metric.value for value in values)
        rank = (below + values.count(metric.value) * _HALF) / len(values)
    estimated = any(other.status is Status.ESTIMATED for other in (metric, *known))
    return PeerMetric(
        metric,
        _distribution(values),
        rank,
        tuple(name for name, other in others.items() if other is None or other.value is None),
        frozenset({PeerCaveat.ESTIMATED_VALUES} if estimated else ()),
    )


def _values(metrics: Iterable[Metric]) -> list[Decimal]:
    return [metric.value for metric in metrics if metric.value is not None]


def _distribution(values: Sequence[Decimal]) -> Distribution | None:
    if len(values) < _FEWEST_FOR_MEDIAN:
        return None
    ordered = sorted(values)
    median = _quantile(ordered, _HALF)
    if len(ordered) < _FEWEST_FOR_QUARTILES:
        return Distribution(len(ordered), median)
    return Distribution(
        len(ordered), median, _quantile(ordered, _QUARTER), _quantile(ordered, 1 - _QUARTER)
    )


def _quantile(ordered: Sequence[Decimal], share: Decimal) -> Decimal:
    """Valeur à cet endroit de la suite, au prorata entre les deux voisines s'il tombe entre."""
    place = share * (len(ordered) - 1)
    before = int(place)
    after = min(before + 1, len(ordered) - 1)
    return ordered[before] + (ordered[after] - ordered[before]) * (place - before)
