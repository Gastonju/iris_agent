"""Sociétés du monde entier et leurs comptes par semestre, relevés par Sparcero dans leurs rapports.

Le compte gratuit permet cinq demandes par jour, de 300 sociétés chacune. Quatre suffisent : la
liste des sociétés, puis leurs trois états. Seuls quelques chiffres des idées montrées en sont
publiés, avec la mention `NOTICE` : redonner les comptes eux-mêmes serait refaire leur service.

La date de sortie d'un rapport n'est pas donnée, et son adresse n'est pas publique : `Filing` porte
le jour de la lecture et une adresse vide.
"""

from __future__ import annotations

import gzip
import json
import math
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, TypeGuard
from urllib.parse import urlencode

from modules.portfolio.entities.company_accounts import (
    NEVER_NEGATIVE,
    CompanyAccounts,
    Figure,
    FiledAccounts,
    Filing,
    FiscalPeriod,
    Origin,
    Rejection,
)
from modules.portfolio.entities.isin import is_valid_isin
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import DAMAGED_ARCHIVE, download

NOTICE = "Company fundamentals by Sparcero."
# Une demande ne peut pas en couvrir davantage.
MOST_COMPANIES = 300

_HOST = "fundamentals.sparcero.com"
_BASE = f"https://{_HOST}/api/1.0"
_LIST_URL = f"{_BASE}/files/company-list.json.gz"
_KEY_PARAMETER = "api_key"
_MAX_BYTES = 100_000_000
_STANDARD = "sparcero"
_INCOME, _BALANCE, _CASH = "income-statement", "balance-sheet", "cash-flow"
# Le semestre, le même un an et deux ans plus tôt, et celui d'avant : deux ans et demi.
_YEARS_BACK = 3
_SHORTEST_HALF_DAYS, _LONGEST_HALF_DAYS = 150, 215
_LARGEST_BALANCE_GAP = 0.01
_FIGURES = {
    "revenue": Figure.REVENUE,
    "income_before_tax": Figure.PRETAX_INCOME,
    "net_cash_provided_by_operating_activities": Figure.OPERATING_CASH_FLOW,
    "depreciation_and_amortization": Figure.DEPRECIATION_AMORTIZATION,
    # Positif quand la société dépense : mesuré sur leurs réponses, le 26 décembre 2026.
    "acquisitions_net": Figure.ACQUISITIONS,
    "shares_outstanding": Figure.SHARES_OUTSTANDING,
    "cash_and_equivalents": Figure.CASH,
    "total_assets": Figure.ASSETS,
    "net_receivables": Figure.RECEIVABLES,
    "inventory": Figure.INVENTORY,
    "total_debt": Figure.DEBT,
    "long_term_debt": Figure.NONCURRENT_DEBT,
    "short_term_debt": Figure.CURRENT_DEBT,
}
_PRETAX, _INTEREST = "income_before_tax", "interest_expenses"

_Row = Mapping[str, Any]


@dataclass(frozen=True)
class Profile:
    """Une société cotée, telle que Sparcero la range.

    Attributes:
        isin: Code de son action.
        name: Son nom.
        ticker: Son code en bourse, dans son pays.
        cik: Son numéro à la SEC, `None` si elle n'en a pas.
        country: Son pays, en anglais.
        sector: Son grand secteur.
        industry: Son métier.
    """

    isin: str
    name: str
    ticker: str
    cik: int | None
    country: str
    sector: str
    industry: str


def download_profiles(key: str) -> list[Profile]:
    """Lit la liste des sociétés suivies. Celles sans code ISIN ou sans métier sont ignorées.

    Args:
        key: Clé du compte Sparcero.

    Raises:
        DownloadError: Sparcero ne répond pas, ou les demandes du jour sont épuisées.
        ValueError: Sa réponse n'a pas le format attendu.
    """
    file = download(_LIST_URL, _HOST, _MAX_BYTES, key=key, key_parameter=_KEY_PARAMETER)
    try:
        rows = json.loads(gzip.decompress(file.read()))
        return [_profile(row) for row in rows if is_valid_isin(row["isin"] or "") and row["gics"]]
    except (*DAMAGED_ARCHIVE, LookupError, TypeError, AttributeError) as error:
        raise ValueError("liste des sociétés de Sparcero illisible") from error


def _profile(row: _Row) -> Profile:
    number, gics = row["cik"], row["gics"]
    return Profile(
        row["isin"],
        " ".join(row["name"].split()),
        # « VLTSA.PA » : la fin désigne la bourse, et n'est pas la même chez un courtier.
        str(row["ticker"] or "").rsplit(".", 1)[0],
        int(number) if number else None,
        str(row["country"]),
        str(gics["sector"]),
        str(gics["industry"]),
    )


def download_half_years(
    key: str, isins: Collection[str], today: date, report: SourceReport
) -> dict[str, FiledAccounts]:
    """Lit les comptes semestriels de 300 sociétés au plus, en trois demandes.

    Args:
        key: Clé du compte Sparcero.
        isins: Sociétés voulues.
        today: Jour en cours.
        report: Compte rendu à remplir.

    Returns:
        Les comptes de chaque société qui en a, sous son code ISIN.

    Raises:
        DownloadError: Sparcero ne répond pas, ou les demandes du jour sont épuisées.
        ValueError: Sa réponse n'a pas le format attendu.
    """
    question = {
        "isins": ",".join(sorted(isins)),
        "period": "semi_annual",
        "from": today.year - _YEARS_BACK,
    }
    statements: dict[str, dict[str, Sequence[_Row]]] = defaultdict(dict)
    for statement in (_INCOME, _BALANCE, _CASH):
        url = f"{_BASE}/cgi/{statement}/?{urlencode(question)}"
        file = download(url, _HOST, _MAX_BYTES, key=key, key_parameter=_KEY_PARAMETER)
        try:
            for company in json.load(file)["data"]:
                if company["company"]["isin"] in isins:
                    statements[company["company"]["isin"]][statement] = company["data"]
        except (LookupError, TypeError) as error:
            raise ValueError(f"{statement} de Sparcero illisible") from error
    found = {}
    for isin, tables in statements.items():
        try:
            accounts = _read_accounts(tables, today)
        except (LookupError, TypeError, ValueError, AttributeError) as error:
            report.reject(isin, f"comptes semestriels illisibles ({type(error).__name__})")
            continue
        if accounts.periods:
            found[isin] = FiledAccounts(accounts, Filing(today, ""))
    report.measure(accounts_asked=len(isins), accounts_received=len(found))
    return found


def _read_accounts(tables: Mapping[str, Sequence[_Row]], today: date) -> CompanyAccounts:
    """Réunit les trois états de chaque semestre, dans la devise du plus récent."""
    incomes = sorted(tables.get(_INCOME, ()), key=lambda row: row["period_end"], reverse=True)
    if not incomes:
        return CompanyAccounts("", ())
    currency = str(incomes[0]["currency"])
    balances, cash_flows = (
        {row["period_end"]: row for row in tables.get(name, ()) if row["currency"] == currency}
        for name in (_BALANCE, _CASH)
    )
    periods = []
    for income in incomes:
        if income.get("currency") != currency or not income.get("period_start"):
            continue
        start, end = (date.fromisoformat(income[day]) for day in ("period_start", "period_end"))
        if end > today or not _SHORTEST_HALF_DAYS <= (end - start).days <= _LONGEST_HALF_DAYS:
            continue
        cash = cash_flows.get(income["period_end"], {})
        if cash.get("period_start") != income["period_start"]:
            cash = {}
        periods.append(_period(start, end, income, balances.get(income["period_end"], {}), cash))
    return CompanyAccounts(currency, tuple(periods), _STANDARD)


def _period(start: date, end: date, income: _Row, balance: _Row, cash: _Row) -> FiscalPeriod:
    read = {
        figure: (float(row[name]), name)
        for row in (cash, balance, income)
        for name, figure in _FIGURES.items()
        if _is_number(row.get(name))
    }
    if profit := _operating_profit(income):
        read[Figure.OPERATING_PROFIT] = profit
    rejected = dict(_doubtful({figure: value for figure, (value, _) in read.items()}, balance))
    kept = {figure: found for figure, found in read.items() if figure not in rejected}
    return FiscalPeriod(
        start,
        end,
        {figure: value for figure, (value, _) in kept.items()},
        {figure: Origin(name) for figure, (_, name) in kept.items()},
        rejected,
    )


def _operating_profit(income: _Row) -> tuple[float, str] | None:
    """Résultat avant intérêts et impôt, et le nom de ce qui a servi à le calculer.

    Sparcero ne relève pas le résultat opérationnel. Celui-ci comprend les gains exceptionnels : la
    page le dit. Comparé aux comptes officiels de douze sociétés, il s'en écarte de deux points de
    marge au plus pour huit d'entre elles, et de trois à six points pour trois autres.

    Sans les intérêts, le nom change : le moteur sait alors que deux semestres ne se comparent pas.
    """
    pretax, interest = income.get(_PRETAX), income.get(_INTEREST)
    if not _is_number(pretax):
        return None
    if _is_number(interest) and interest >= 0:
        return float(pretax + interest), f"{_PRETAX}+{_INTEREST}"
    return float(pretax), _PRETAX


def _doubtful(figures: Mapping[Figure, float], balance: _Row) -> Iterator[tuple[Figure, Rejection]]:
    """Chiffres à ne pas utiliser, et pourquoi."""
    for figure, value in figures.items():
        if value >= 0:
            continue
        if figure is Figure.REVENUE:
            yield figure, Rejection.NEGATIVE_SALES
        elif figure in NEVER_NEGATIVE:
            yield figure, Rejection.UNEXPECTED_SIGN
    assets = figures.get(Figure.ASSETS)
    owed, owned = balance.get("total_liabilities"), balance.get("total_equity")
    if assets is None or not _is_number(owed) or not _is_number(owned):
        return
    if abs(assets - owed - owned) > _LARGEST_BALANCE_GAP * abs(assets):
        yield Figure.ASSETS, Rejection.SELF_CONTRADICTED


def _is_number(value: Any) -> TypeGuard[float]:
    return type(value) in (int, float) and math.isfinite(value)
