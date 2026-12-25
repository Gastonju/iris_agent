"""Normes comptables : sous quelle étiquette officielle se trouve chaque chiffre."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from modules.portfolio.entities.company_accounts import Figure


@dataclass(frozen=True)
class AccountingStandard:
    """Étiquettes de chaque chiffre, de la meilleure à la moins bonne.

    `flows` se mesure sur un exercice, `balances` à sa clôture. Un exercice se reconnaît à la
    période du bénéfice (`profit_tags`).
    """

    flows: Mapping[Figure, tuple[str, ...]]
    balances: Mapping[Figure, tuple[str, ...]]
    profit_tags: tuple[str, ...]

    @property
    def tags(self) -> frozenset[str]:
        """Toutes les étiquettes utiles."""
        groups = (*self.flows.values(), *self.balances.values())
        return frozenset(tag for tags in groups for tag in tags)


# Norme internationale : toute l'Europe, et la plupart des groupes étrangers cotés à New York.
IFRS = AccountingStandard(
    flows={
        Figure.REVENUE: ("Revenue", "RevenueFromContractsWithCustomers"),
        Figure.OPERATING_PROFIT: ("ProfitLossFromOperatingActivities",),
        Figure.NET_INCOME: ("ProfitLoss",),
        Figure.NET_INCOME_GROUP: ("ProfitLossAttributableToOwnersOfParent",),
        Figure.NET_INCOME_COMMON: ("ProfitLossAttributableToOrdinaryEquityHoldersOfParentEntity",),
        Figure.EPS_BASIC: ("BasicEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare"),
        Figure.EPS_DILUTED: ("DilutedEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare"),
        Figure.OPERATING_CASH_FLOW: ("CashFlowsFromUsedInOperatingActivities",),
        Figure.INVESTING_CASH_FLOW: ("CashFlowsFromUsedInInvestingActivities",),
        Figure.FINANCING_CASH_FLOW: ("CashFlowsFromUsedInFinancingActivities",),
    },
    balances={
        Figure.ASSETS: ("Assets",),
        Figure.EQUITY_AND_LIABILITIES: ("EquityAndLiabilities",),
        Figure.EQUITY: ("Equity",),
        Figure.EQUITY_GROUP: ("EquityAttributableToOwnersOfParent",),
        Figure.CASH: ("CashAndCashEquivalents",),
    },
    profit_tags=("ProfitLoss", "ProfitLossAttributableToOwnersOfParent"),
)

US_GAAP = AccountingStandard(
    flows={
        Figure.REVENUE: (
            "Revenues",
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
        ),
        Figure.OPERATING_PROFIT: ("OperatingIncomeLoss",),
        Figure.NET_INCOME: ("ProfitLoss",),
        Figure.NET_INCOME_GROUP: ("NetIncomeLoss",),
        Figure.NET_INCOME_COMMON: ("NetIncomeLossAvailableToCommonStockholdersBasic",),
        Figure.EPS_BASIC: ("EarningsPerShareBasic", "EarningsPerShareBasicAndDiluted"),
        Figure.EPS_DILUTED: ("EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"),
        Figure.OPERATING_CASH_FLOW: ("NetCashProvidedByUsedInOperatingActivities",),
        Figure.INVESTING_CASH_FLOW: ("NetCashProvidedByUsedInInvestingActivities",),
        Figure.FINANCING_CASH_FLOW: ("NetCashProvidedByUsedInFinancingActivities",),
    },
    balances={
        Figure.ASSETS: ("Assets",),
        Figure.EQUITY_AND_LIABILITIES: ("LiabilitiesAndStockholdersEquity",),
        Figure.EQUITY: ("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",),
        Figure.EQUITY_GROUP: ("StockholdersEquity",),
        Figure.CASH: ("CashAndCashEquivalentsAtCarryingValue",),
    },
    profit_tags=(
        "NetIncomeLoss",
        "ProfitLoss",
        "NetIncomeLossAvailableToCommonStockholdersBasic",
    ),
)
