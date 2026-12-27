"""Assemble la fiche d'une société : une seule porte d'entrée pour l'écran."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.comparison import ComparableCompany, PeerComparison
from modules.portfolio.entities.insight import Insight
from modules.portfolio.entities.metric import FISCAL_YEARS, Metric
from modules.portfolio.entities.profile import CompanyRecord, FinancialProfile
from modules.portfolio.entities.quote import Quote
from modules.portfolio.entities.statement import Statement, StatementHistory, StatementKind
from modules.portfolio.use_cases.calculate_metrics import calculate_metric
from modules.portfolio.use_cases.compare_companies import (
    closest_statement,
    compare_with_past,
    compare_with_peers,
    find_peers,
)
from modules.portfolio.use_cases.detect_anomalies import detect_anomalies
from modules.portfolio.use_cases.expect_growth import expect_growth
from modules.portfolio.use_cases.explain_price import next_report, share_growth
from modules.portfolio.use_cases.find_trends import find_trend
from modules.portfolio.use_cases.interpret_metrics import interpret
from modules.portfolio.use_cases.measure_company import describe_company, measure_company
from modules.portfolio.use_cases.metric_catalog import CATALOG, definitions_for
from modules.portfolio.use_cases.sector_catalog import sector_profile
from modules.portfolio.use_cases.value_statement import choose_statement, value_statement


def build_financial_profile(
    record: CompanyRecord, today: date, others: Iterable[CompanyRecord] = ()
) -> FinancialProfile | None:
    """Calcule tout ce que le moteur sait dire d'une société.

    Args:
        record: La société, avec ses comptes préparés pour ce même jour.
        today: Jour du calcul.
        others: Sociétés auxquelles la comparer. Celles d'un autre métier sont laissées de côté :
            ne donner que celles du même code SIC suffit, et va bien plus vite.

    Returns:
        La fiche, ou `None` si aucun compte de douze mois n'est encore publié.
    """
    history = record.history
    statement = choose_statement(history, today)
    if statement is None:
        return None
    company = _describe(record, statement)
    metrics = _measure(record, statement, company.business, today)
    of_year = _measure_fiscal_year(history, statement, company.business)
    same_length = history.of_kind(statement.kind)
    quarters = history.quarters
    past = tuple(
        found
        for definition in definitions_for(StatementKind.YEAR)
        if (found := compare_with_past(definition, history.years, company.business))
    )
    return FinancialProfile(
        today,
        company,
        statement,
        history,
        sector_profile(company.business),
        tuple({**metrics, **of_year}.values()),
        tuple(measure_company(quarters[0], quarters, company.business).values())
        if quarters
        else (),
        _known_quote(record, today),
        tuple(
            trend
            for definition in definitions_for(StatementKind.YEAR)
            if (trend := find_trend(definition, history.years, company.business))
        ),
        past,
        _insights(same_length, quarters, company.business),
        detect_anomalies(same_length, company.business)
        + detect_anomalies(quarters, company.business),
        _compare(company, metrics, others, today),
        expect_growth({**metrics, **of_year}, past, company.business),
        share_growth(statement, history),
        next_report(history, today),
    )


def _insights(
    year: Sequence[Statement], quarters: Sequence[Statement], business: BusinessType
) -> tuple[Insight, ...]:
    """Constats sur douze mois, puis sur le trimestre, sans commenter deux fois un même bilan."""
    found = interpret(year, business)
    known = {(insight.current.definition.id, insight.current.value) for insight in found}
    return found + tuple(
        insight
        for insight in interpret(quarters, business)
        if (insight.current.definition.id, insight.current.value) not in known
    )


def _describe(record: CompanyRecord, statement: Statement) -> ComparableCompany:
    return describe_company(record.company, record.name, statement, record.sic)


def _known_quote(record: CompanyRecord, today: date) -> Quote | None:
    """Le cours, sauf s'il est d'un jour qui n'est pas encore arrivé."""
    return record.quote if record.quote and record.quote.day <= today else None


def _measure(
    record: CompanyRecord, statement: Statement, business: BusinessType, today: date
) -> dict[str, Metric]:
    """Indicateurs d'une période. Le cours est rapproché des comptes connus le même jour que lui."""
    history, quote = record.history, _known_quote(record, today)
    valued = None
    if quote is not None:
        known = statement
        if statement.filing.published > quote.day:
            known = choose_statement(history, quote.day) or statement
        every_year = (*history.years, *history.trailing_years)
        valued = value_statement(known, quote, today, record.rate, every_year)
    return measure_company(statement, history.of_kind(statement.kind), business, valued)


def _measure_fiscal_year(
    history: StatementHistory, statement: Statement, business: BusinessType
) -> dict[str, Metric]:
    """Indicateurs qui n'existent que sur un exercice, quand la période mesurée n'en est pas un."""
    if statement.kind is StatementKind.YEAR or not history.years:
        return {}
    return {
        definition.id: calculate_metric(definition, history.years[0], history.years, business)
        for definition in CATALOG
        if definition.kinds == FISCAL_YEARS
    }


def _compare(
    company: ComparableCompany,
    metrics: Mapping[str, Metric],
    others: Iterable[CompanyRecord],
    today: date,
) -> PeerComparison | None:
    """Situe la société parmi les autres, chacune mesurée à la même époque qu'elle."""
    known: dict[str, tuple[CompanyRecord, Statement]] = {}
    described = []
    for other in others:
        statement = closest_statement(other.history, company.end)
        if statement is None:
            continue
        known[other.company] = other, statement
        described.append(_describe(other, statement))
    if not described:
        return None
    measured = [
        (peer, _measure(*known[peer.company], peer.business, today))
        for peer in find_peers(company, described)
    ]
    return compare_with_peers(company, metrics, measured)
