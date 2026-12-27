"""La fiche d'une société en données simples : ce que l'écran lit, et ce qui se garde sur disque.

Tout y est texte, nombre entier, liste ou dictionnaire. Les montants sont des textes : un nombre à
virgule de l'ordinateur perdrait leur valeur exacte. Chacun porte ses preuves jusqu'aux chiffres
publiés, si bien que la fiche se recalcule sans aucun autre fichier.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any, TypeVar

from modules.portfolio.adapters.typed_json import plain
from modules.portfolio.entities.anomaly import AnomalyCheck
from modules.portfolio.entities.big_holder import HolderBook
from modules.portfolio.entities.comparison import (
    Distribution,
    PastComparison,
    PeerComparison,
    PeerMetric,
)
from modules.portfolio.entities.insider_trade import InsiderSummary
from modules.portfolio.entities.insight import Insight, Trend
from modules.portfolio.entities.metric import ENGINE_VERSION, Category, Metric
from modules.portfolio.entities.price_story import Expectation
from modules.portfolio.entities.profile import EarlierView, FinancialProfile
from modules.portfolio.entities.statement import Amount, Caveat, Quantity, Reason, Statement
from modules.portfolio.entities.wording import (
    BUSINESS_NAMES,
    CAVEATS,
    PEER_CAVEATS,
    QUANTITY_NAMES,
    REASONS,
    REJECTIONS,
)
from modules.portfolio.use_cases.expect_growth import GROWTH_YEARS, LATER_GROWTH

# À augmenter si une clé change de nom ou de sens. En ajouter une ne casse aucun lecteur.
FORMAT_VERSION = 1
DISCLAIMER = (
    "Iris n'est pas un conseiller financier. Cette fiche décrit des comptes publiés : elle ne dit "
    "ni d'acheter, ni de vendre."
)
# Toutes les déclarations des dirigeants d'une société, sur le site de la SEC.
_HOLDERS_PAGE = "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets"
_INSIDERS_PAGE = (
    "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={company}&type=4&owner=only"
)
SCOPE = "Comptes consolidés : la société et toutes ses filiales, jamais la maison mère seule."

Row = dict[str, Any]
_Key = TypeVar("_Key", bound=StrEnum)


class Nature(StrEnum):
    """D'où vient un montant."""

    REPORTED = "reported"  # Écrit tel quel dans un rapport, ou cours d'une bourse.
    DERIVED = "derived"  # Calculé par Iris.


def export_profile(profile: FinancialProfile) -> Row:
    """Range une fiche dans ses douze parties.

    Args:
        profile: Fiche calculée.

    Returns:
        Un dictionnaire que `json.dumps` écrit tel quel. Le même calcul donne toujours le même.
    """
    return {
        "format_version": FORMAT_VERSION,
        "engine_version": ENGINE_VERSION,
        "calculated_on": profile.day.isoformat(),
        "disclaimer": DISCLAIMER,
        "company_overview": _overview(profile),
        "financial_statements": _statements(profile),
        **{category.value: _category(profile, category) for category in Category},
        "historical_trends": [_trend(t, _past_of(profile, t)) for t in profile.trends],
        "financial_insights": _insights(profile),
        "outlook": _outlook(profile),
        "data_quality": _quality(profile),
    }


def export_earlier_view(view: EarlierView) -> Row:
    """Ce que ses comptes disaient un jour passé, avec les mêmes lignes que la fiche.

    Args:
        view: Calculé par `look_back`.
    """
    return {
        "period": _period(view.statement),
        "metrics": [_metric(metric) for metric in view.metrics],
    }


def _overview(profile: FinancialProfile) -> Row:
    company, quote = profile.company, profile.quote
    return {
        "company": company.company,
        "name": company.name,
        "business": {"id": company.business.value, "name": BUSINESS_NAMES[company.business]},
        "sic": company.sic or None,
        "accounting_standard": company.standard,
        "currency": company.currency,
        "period": _period(profile.statement),
        "price": quote
        and {
            "value": _text(quote.price),
            "currency": quote.currency,
            "day": quote.day.isoformat(),
            "kind": quote.kind.value,
            "source": quote.source,
        },
        # Ce qu'il faut regarder d'abord dans ce métier, et ce qu'aucune donnée publique ne montre.
        "key_metrics": list(profile.sector.metrics),
        "impossible_metrics": [
            {"id": missing.id, "name": missing.name, "why": missing.why}
            for missing in profile.sector.missing
        ],
    }


def _period(statement: Statement) -> Row:
    return {
        "kind": statement.kind.value,
        "start": statement.start.isoformat(),
        "end": statement.end.isoformat(),
        "published": statement.filing.published.isoformat(),
        "source": statement.filing.source,
    }


def _statements(profile: FinancialProfile) -> Row:
    history = profile.history
    return {
        "years": [_statement(each) for each in history.years],
        "quarters": [_statement(each) for each in history.quarters],
        "trailing_year": _statement(history.trailing_years[0]) if history.trailing_years else None,
    }


def _statement(statement: Statement) -> Row:
    return {
        **_period(statement),
        "currency": statement.currency,
        "figures": [_amount(amount) for _, amount in sorted(statement.amounts.items())],
        # Trouvés dans les comptes, mais trop douteux pour être montrés.
        "rejected": [
            {**_named(figure), "reason": why.value, "reason_text": REJECTIONS[why]}
            for figure, why in sorted(statement.rejected.items())
        ],
    }


def _category(profile: FinancialProfile, category: Category) -> Row:
    return {
        "metrics": [_metric(m) for m in profile.metrics if m.definition.category is category],
        "latest_quarter": [
            _metric(m) for m in profile.quarter_metrics if m.definition.category is category
        ],
    }


def _metric(metric: Metric) -> Row:
    definition = metric.definition
    return {
        "id": definition.id,
        "name": definition.name,
        "status": metric.status.value,
        "value": _optional(metric.value),
        "unit": definition.unit.value,
        "currency": metric.currency or None,
        "confidence": metric.confidence and metric.confidence.value,
        "start": metric.start.isoformat(),
        "end": metric.end.isoformat(),
        "definition": definition.formula,
        "meaning": definition.meaning,
        "limits": definition.limits,
        "formula": metric.formula or None,
        "inputs": [_amount(amount) for amount in metric.inputs],
        **_absence(metric.reason, metric.missing),
        "caveats": _caveats(metric.caveats),
    }


def _absence(reason: Reason | None, missing: Iterable[Quantity]) -> Row:
    return {
        "reason": reason and reason.value,
        "reason_text": reason and REASONS[reason],
        "missing": [_named(quantity) for quantity in missing],
    }


def _amount(amount: Amount) -> Row:
    """Un montant et sa preuve : l'étiquette et le rapport, ou l'opération et ses morceaux."""
    origin, filing = amount.origin, amount.filing
    derived = bool(amount.parts) or (origin is not None and origin.derived)
    row: Row = {
        **_named(amount.quantity),
        "value": _text(amount.value),
        "unit": amount.unit,
        "start": amount.start and amount.start.isoformat(),
        "end": amount.end.isoformat(),
        "nature": (Nature.DERIVED if derived else Nature.REPORTED).value,
        "estimated": amount.estimated,
        "caveats": sorted(caveat.value for caveat in amount.caveats),
    }
    if amount.parts:
        return {**row, "formula": amount.formula, "inputs": [_amount(p) for p in amount.parts]}
    if origin is not None:
        row["tag"] = origin.tag
    if origin is not None and origin.whole and origin.part:
        # Un trimestre jamais publié seul : une longue période, moins son début.
        row["subtraction"] = {"whole": _days(origin.whole), "minus": _days(origin.part)}
    if filing is not None:
        row |= {"published": filing.published.isoformat(), "source": filing.source}
    return row


def _trend(trend: Trend, past: PastComparison | None) -> Row:
    definition = trend.points[0].definition
    return {
        "id": definition.id,
        "name": definition.name,
        "unit": definition.unit.value,
        "direction": trend.direction.value,
        "streak": trend.streak,
        # Du plus récent au plus ancien, sans trou : une année absente arrête la suite.
        "points": [
            {
                "start": point.start.isoformat(),
                "end": point.end.isoformat(),
                "value": _optional(point.value),
                "status": point.status.value,
            }
            for point in trend.points
        ],
        "past": past
        and {
            **_distribution(past.distribution),
            "lowest": _text(past.lowest),
            "highest": _text(past.highest),
        },
    }


def _past_of(profile: FinancialProfile, trend: Trend) -> PastComparison | None:
    wanted = trend.points[0].definition.id
    return next((past for past in profile.past if past.current.definition.id == wanted), None)


def _insights(profile: FinancialProfile) -> Row:
    return {
        "observations": [_insight(insight) for insight in profile.insights],
        "anomalies": [_anomaly(check) for check in profile.anomalies],
        "peers": profile.peers and _peers(profile.peers),
    }


def _insight(insight: Insight) -> Row:
    return {
        "metric": insight.current.definition.id,
        "start": insight.current.start.isoformat(),
        "end": insight.current.end.isoformat(),
        "compared_to": insight.previous.end.isoformat(),
        "current": _optional(insight.current.value),
        "previous": _optional(insight.previous.value),
        "direction": insight.direction.value,
        # Bon signe, mauvais signe, ou `None` : d'ordinaire seulement, jamais une certitude.
        "is_better": insight.is_better,
        "observation": insight.observation,
        "interpretation": insight.interpretation,
        "confidence": insight.confidence.value,
        "limitations": list(insight.limitations),
        "evidence": [_amount(amount) for amount in insight.evidence],
    }


def _outlook(profile: FinancialProfile) -> Row:
    """Ce qui regarde la suite : jamais une prévision, seulement ce que le prix suppose."""
    return {
        "expectation": profile.expectation and _expectation(profile.expectation),
        "share_growth": write_share(profile.share_growth),
        "next_report": profile.next_report and profile.next_report.isoformat(),
    }


def _expectation(found: Expectation) -> Row:
    return {
        "method": found.method.value,
        "cases": [
            {"wanted": write_share(case.wanted), "needed": write_share(case.needed)}
            for case in found.cases
        ],
        "growth_years": GROWTH_YEARS,
        "later_growth": write_share(LATER_GROWTH),
        "actual": write_share(found.actual),
        "actual_years": found.actual_years,
        "unusual": write_share(found.unusual),
        "is_cyclical": found.is_cyclical,
        "reason": found.reason and found.reason.value,
    }


def _anomaly(check: AnomalyCheck) -> Row:
    return {
        "id": check.rule.id,
        "name": check.rule.name,
        "outcome": check.outcome.value,
        "severity": check.severity and check.severity.value,
        "gap": _optional(check.gap),
        "start": check.start.isoformat(),
        "end": check.end.isoformat(),
        "compared_to": check.compared_to and check.compared_to.isoformat(),
        "confidence": check.confidence and check.confidence.value,
        "rule": check.rule.rule,
        "explanation": check.rule.explanation,
        "limits": check.rule.limits,
        "evidence": [_metric(metric) for metric in check.evidence],
        **_absence(check.reason, check.missing),
    }


def _peers(comparison: PeerComparison) -> Row:
    return {
        "companies": [
            {"company": peer.company, "name": peer.name, "end": peer.end.isoformat()}
            for peer in comparison.peers
        ],
        "metrics": [_peer_metric(found) for found in comparison.metrics],
        "caveats": _texts(comparison.caveats, PEER_CAVEATS),
    }


def _peer_metric(found: PeerMetric) -> Row:
    return {
        "id": found.metric.definition.id,
        "value": _optional(found.metric.value),
        "peers": found.distribution and _distribution(found.distribution),
        # Part des autres qui sont plus bas. Haut ne veut pas dire bon.
        "rank": _optional(found.rank),
        "without_value": list(found.missing),
        "caveats": _texts(found.caveats, PEER_CAVEATS),
    }


def _distribution(distribution: Distribution) -> Row:
    return {
        "count": distribution.count,
        "median": _text(distribution.median),
        "lower_quartile": _optional(distribution.lower_quartile),
        "upper_quartile": _optional(distribution.upper_quartile),
    }


def _quality(profile: FinancialProfile) -> Row:
    """Ce qui permet de juger la fiche : dates, rapports, chiffres absents ou douteux."""
    metrics = (*profile.metrics, *profile.quarter_metrics)
    history, quote = profile.history, profile.quote
    blocked: dict[Quantity, set[str]] = defaultdict(set)
    cautious: dict[Caveat, set[str]] = defaultdict(set)
    for metric in metrics:
        for quantity in metric.missing:
            blocked[quantity].add(metric.definition.id)
        for caveat in metric.caveats:
            cautious[caveat].add(metric.definition.id)
    filings = {each.filing for each in (*history.years, *history.quarters)}
    return {
        "scope": SCOPE,
        # Des dates différentes, jamais confondues.
        "dates": {
            "period_end": profile.statement.end.isoformat(),
            "published": profile.statement.filing.published.isoformat(),
            "price": quote and quote.day.isoformat(),
            "calculated_on": profile.day.isoformat(),
            "newer_period_end": _newer_period_end(profile),
        },
        "metrics_by_status": _count(metric.status.value for metric in metrics),
        "metrics_by_confidence": _count(m.confidence.value for m in metrics if m.confidence),
        "missing_figures": [
            {**_named(quantity), "blocks": sorted(names)}
            for quantity, names in sorted(blocked.items())
        ],
        "caveats": [
            {"id": caveat.value, "text": CAVEATS[caveat], "metrics": sorted(names)}
            for caveat, names in sorted(cautious.items())
        ],
        "filings": [
            {"published": filing.published.isoformat(), "source": filing.source}
            for filing in sorted(filings, key=lambda f: (f.published, f.source), reverse=True)
        ],
    }


def export_insiders(summary: InsiderSummary, company: str) -> Row:
    """Ce que les dirigeants ont acheté et vendu, en données simples.

    Args:
        summary: Leurs opérations.
        company: Numéro de la société à la SEC.

    Returns:
        La période, le nombre de personnes et les montants en dollars de chaque côté, `None` si
        personne n'y est, et l'adresse de leurs déclarations.
    """
    return {
        "since": summary.since.isoformat(),
        "until": summary.until.isoformat(),
        "buyers": asdict(summary.buyers) if summary.buyers else None,
        "sellers": asdict(summary.sellers) if summary.sellers else None,
        "source": _INSIDERS_PAGE.format(company=company),
    }


def export_holders(book: HolderBook, company: str) -> Row | None:
    """Les grands gérants de fonds qui la détiennent, en données simples.

    Args:
        book: Ceux de toutes les sociétés.
        company: Numéro de la société à la SEC.

    Returns:
        La fin du trimestre décrit, puis ce que dit `CompanyHolders`, et la page de leurs listes.
        `None` si Iris n'en connaît pas.
    """
    known = book.companies.get(company)
    if known is None:
        return None
    return {"day": book.day.isoformat(), **plain(asdict(known)), "source": _HOLDERS_PAGE}


def _newer_period_end(profile: FinancialProfile) -> str | None:
    """Fin d'un trimestre plus récent que les douze mois mesurés, faute d'avoir ceux d'avant."""
    end = max((quarter.end for quarter in profile.history.quarters), default=None)
    return end.isoformat() if end and end > profile.statement.end else None


def _count(names: Iterable[str]) -> dict[str, int]:
    return dict(sorted(Counter(names).items()))


def _named(quantity: Quantity) -> Row:
    return {"id": quantity.value, "name": QUANTITY_NAMES[quantity]}


def _caveats(caveats: Iterable[Caveat]) -> list[Row]:
    return _texts(caveats, CAVEATS)


def _texts(found: Iterable[_Key], texts: Mapping[_Key, str]) -> list[Row]:
    return [{"id": each.value, "text": texts[each]} for each in sorted(found)]


def _days(period: tuple[date, date]) -> list[str]:
    return [day.isoformat() for day in period]


def write_share(value: float | None) -> str | None:
    """Part ou multiple tiré d'un cours, à quatre décimales : la suite n'aurait aucun sens.

    Args:
        value: Le nombre, `None` s'il est inconnu.
    """
    return None if value is None else _text(Decimal(f"{value:.4f}"))


def _optional(value: Decimal | None) -> str | None:
    return None if value is None else _text(value)


def _text(value: Decimal) -> str:
    """Le nombre exact, sans exposant ni zéro inutile, et sans « moins zéro »."""
    return format(value.normalize() if value else Decimal(0), "f")
