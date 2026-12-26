"""Comptes inventés pour les tests du moteur, et rejeu d'une formule à partir de sa preuve."""

from __future__ import annotations

import ast
import operator
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

from modules.portfolio.entities.accounting_standard import IFRS, US_GAAP, US_GAAP_QUARTERS
from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    FiledAccounts,
    Filing,
    FiscalPeriod,
    Origin,
    Rejection,
)
from modules.portfolio.entities.daily_price import PriceKind
from modules.portfolio.entities.metric import Metric
from modules.portfolio.entities.quote import ExchangeRate, Quote
from modules.portfolio.entities.statement import (
    Amount,
    Statement,
    StatementHistory,
    StatementKind,
)
from modules.portfolio.use_cases.calculate_metrics import calculate_metric
from modules.portfolio.use_cases.metric_catalog import CATALOG
from modules.portfolio.use_cases.prepare_statements import prepare_history
from modules.portfolio.use_cases.value_statement import choose_statement, value_statement

TODAY = date(2026, 12, 26)
_TAGS = {s.name: {**s.flows, **s.balances} for s in (IFRS, US_GAAP)}
_FILING = Filing(date(2026, 2, 20), "https://example.com/rapport-2025")


def filed_years(
    *years: Mapping[str, float],
    standard: str = US_GAAP.name,
    currency: str = "USD",
    tags: Mapping[str, str] | None = None,
    rejected: Sequence[str] = (),
) -> FiledAccounts:
    """Exercices civils, du plus récent (2025) au plus ancien, avec l'étiquette habituelle."""
    names = {figure: found[0] for figure, found in _TAGS[standard].items()} | dict(tags or {})
    periods = tuple(
        FiscalPeriod(
            date(2025 - rank, 1, 1),
            date(2025 - rank, 12, 31),
            {Figure(name): value for name, value in figures.items()},
            {Figure(name): Origin(names[Figure(name)]) for name in figures},
            {Figure(name): Rejection.SELF_CONTRADICTED for name in rejected if rank == 0},
        )
        for rank, figures in enumerate(years)
    )
    return FiledAccounts(CompanyAccounts(currency, periods, standard), _FILING)


def filed_quarters(*quarters: Mapping[str, float], days: Sequence[int] = ()) -> FiledAccounts:
    """Trimestres qui se suivent, du plus récent au plus ancien, de 91 jours sauf mention."""
    names = {**US_GAAP_QUARTERS.flows, **US_GAAP_QUARTERS.balances}
    periods, end = [], date(2026, 9, 30)
    for rank, figures in enumerate(quarters):
        start = end - timedelta((days[rank] if rank < len(days) else 91) - 1)
        periods.append(
            FiscalPeriod(
                start,
                end,
                {Figure(name): value for name, value in figures.items()},
                {Figure(name): Origin(names[Figure(name)][0]) for name in figures},
            )
        )
        end = start - timedelta(1)
    filing = Filing(date(2026, 11, 5), "https://example.com/trimestre")
    return FiledAccounts(CompanyAccounts("USD", tuple(periods), US_GAAP.name), filing)


def measure(
    metric: str,
    years: FiledAccounts | None = None,
    quarters: FiledAccounts | None = None,
    kind: StatementKind | None = None,
) -> Metric:
    """Calcule un indicateur du catalogue sur la période la plus récente."""
    history = prepare_history(years, quarters, TODAY)
    return measure_in(
        history, metric, kind or (StatementKind.YEAR if years else StatementKind.QUARTER)
    )


def measure_in(history: StatementHistory, metric: str, kind: StatementKind) -> Metric:
    """Calcule un indicateur du catalogue, sur le relevé le plus récent de cette durée."""
    definition = next(definition for definition in CATALOG if definition.id == metric)
    statements = history.of_kind(kind)
    return calculate_metric(definition, statements[0], statements)


def quoted(price: str = "20", **changes: object) -> Quote:
    """Cours de clôture d'avant-hier, sans division d'actions connue."""
    base = Quote(Decimal(price), "USD", date(2026, 12, 24), PriceKind.LAST_TRADE, "bourse", ())
    return replace(base, **changes)  # type: ignore[arg-type]


def valued(
    quote: Quote,
    years: FiledAccounts | None = None,
    quarters: FiledAccounts | None = None,
    rate: ExchangeRate | None = None,
) -> Statement:
    """Douze derniers mois connus le jour du cours, avec leurs montants de marché."""
    history = prepare_history(years, quarters, TODAY)
    statement = choose_statement(history, quote.day)
    assert statement is not None
    others = (*history.years, *history.trailing_years)
    return value_statement(statement, quote, TODAY, rate, others)


def measure_on(statement: Statement, metric: str) -> Metric:
    """Calcule un indicateur du catalogue sur un seul relevé."""
    definition = next(definition for definition in CATALOG if definition.id == metric)
    return calculate_metric(definition, statement, (statement,))


_OPERATIONS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}


def replay(formula: str, parts: Sequence[Amount]) -> Decimal:
    """Refait un calcul à partir de sa seule preuve, en remontant jusqu'aux chiffres publiés.

    Rien du moteur n'est réutilisé : si la formule écrite n'est pas celle qui a servi, les deux
    résultats diffèrent.
    """
    values = [replay(part.formula, part.parts) if part.parts else part.value for part in parts]
    return evaluate(formula, values)


def evaluate(formula: str, values: Sequence[Decimal]) -> Decimal:
    """Calcule une formule écrite, où `{0}` est la première des valeurs."""
    text = formula.format(*(f"v{index}" for index in range(len(values))))
    return _evaluate(ast.parse(text, mode="eval").body, values)


def _evaluate(node: ast.expr, values: Sequence[Decimal]) -> Decimal:
    if isinstance(node, ast.BinOp):
        left, right = _evaluate(node.left, values), _evaluate(node.right, values)
        return _OPERATIONS[type(node.op)](left, right)
    if isinstance(node, ast.Name):
        return values[int(node.id.removeprefix("v"))]
    assert isinstance(node, ast.Constant), ast.dump(node)
    return Decimal(node.value)
