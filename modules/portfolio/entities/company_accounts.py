"""Comptes annuels d'une entreprise, tels qu'elle les a publiés."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class Figure(StrEnum):
    """Chiffres lus dans les comptes, en unités entières (jamais en milliers ou en millions)."""

    REVENUE = "revenue"
    OPERATING_PROFIT = "operating_profit"
    NET_INCOME = "net_income"
    NET_INCOME_GROUP = "net_income_group"
    # Ce qui reste aux actions ordinaires, une fois servis les actionnaires prioritaires.
    NET_INCOME_COMMON = "net_income_common"
    EPS_BASIC = "eps_basic"
    EPS_DILUTED = "eps_diluted"
    OPERATING_CASH_FLOW = "operating_cash_flow"
    INVESTING_CASH_FLOW = "investing_cash_flow"
    FINANCING_CASH_FLOW = "financing_cash_flow"
    ASSETS = "assets"
    EQUITY_AND_LIABILITIES = "equity_and_liabilities"
    EQUITY = "equity"
    EQUITY_GROUP = "equity_group"
    CASH = "cash"


@dataclass(frozen=True)
class FiscalYear:
    """Un exercice. Un chiffre absent des comptes est absent d'ici, jamais remplacé par zéro."""

    start: date
    end: date
    figures: Mapping[Figure, float]


@dataclass(frozen=True)
class CompanyAccounts:
    """Exercices trouvés dans un rapport annuel, du plus récent au plus ancien."""

    currency: str
    years: tuple[FiscalYear, ...]
