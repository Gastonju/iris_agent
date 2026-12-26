"""Normes comptables : sous quelle étiquette officielle se trouve chaque chiffre."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass

from modules.portfolio.entities.company_accounts import Figure

# Un total passe un peu sous les ventes aux clients quand s'y ajoutent des pertes de couverture.
_SMALLEST_SHARE_OF_A_PART = 0.5


@dataclass(frozen=True)
class AccountingStandard:
    """Étiquettes de chaque chiffre, de la meilleure à la moins bonne.

    `flows` se mesure sur un exercice, `balances` à sa clôture. Un exercice se reconnaît à la
    période du bénéfice (`profit_tags`).

    `customer_sales` ne compte que les ventes aux clients. Pour une société qui vit surtout
    d'intérêts, reconnue à `interest_income`, ce n'est qu'une partie des revenus.

    `name` est le nom officiel de la norme, celui qui précède ses étiquettes.
    """

    name: str
    flows: Mapping[Figure, tuple[str, ...]]
    balances: Mapping[Figure, tuple[str, ...]]
    profit_tags: tuple[str, ...]
    customer_sales: frozenset[str] = frozenset()
    interest_income: frozenset[str] = frozenset()

    @property
    def tags(self) -> frozenset[str]:
        """Toutes les étiquettes utiles."""
        groups = (*self.flows.values(), *self.balances.values())
        return frozenset(tag for tags in groups for tag in tags) | self.interest_income

    def misleading(self, found: Collection[str]) -> frozenset[str]:
        """Étiquettes à ne pas croire dans des comptes, vu les autres qui s'y trouvent.

        Args:
            found: Toutes les étiquettes présentes.
        """
        return self.customer_sales if self.interest_income.intersection(found) else frozenset()


def is_contradicted(figure: Figure, amount: float, others: Iterable[float]) -> bool:
    """Vrai pour des ventes totales bien plus petites qu'une de leurs parties.

    Des sociétés rangent sous « total » une petite ligne annexe, d'autres écrivent la partie
    mille fois trop grande. Rien ne dit laquelle a raison : mieux vaut ne rien afficher.

    Args:
        figure: Chiffre lu.
        amount: Sa valeur, sous la meilleure étiquette.
        others: Ses valeurs sous les autres étiquettes, pour la même période.
    """
    return figure is Figure.REVENUE and any(
        amount < _SMALLEST_SHARE_OF_A_PART * other for other in others
    )


# Norme internationale : toute l'Europe, et la plupart des groupes étrangers cotés à New York.
IFRS = AccountingStandard(
    name="ifrs-full",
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

_CUSTOMER_SALES = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
)

US_GAAP = AccountingStandard(
    name="us-gaap",
    flows={
        Figure.REVENUE: (
            "Revenues",
            # Le total des banques et des courtiers. Jamais en premier : des sociétés
            # ordinaires y rangent autre chose, et des prêteurs en ôtent leurs pertes.
            "RevenuesNetOfInterestExpense",
            *_CUSTOMER_SALES,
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
    customer_sales=frozenset(_CUSTOMER_SALES),
    interest_income=frozenset(("InterestAndDividendIncomeOperating",)),
)

# Les rapports trimestriels américains : de quoi voir une accélération et ce qui la gâche.
US_GAAP_QUARTERS = AccountingStandard(
    name=US_GAAP.name,
    flows={
        **{
            figure: US_GAAP.flows[figure]
            for figure in (
                Figure.REVENUE,
                Figure.OPERATING_PROFIT,
                Figure.NET_INCOME,
                Figure.NET_INCOME_GROUP,
                Figure.NET_INCOME_COMMON,
                Figure.OPERATING_CASH_FLOW,
            )
        },
        Figure.DILUTED_SHARES: (
            "WeightedAverageNumberOfDilutedSharesOutstanding",
            "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
        ),
    },
    balances={
        Figure.ASSETS: US_GAAP.balances[Figure.ASSETS],
        Figure.GOODWILL: ("Goodwill",),
        Figure.ORDER_BACKLOG: ("RevenueRemainingPerformanceObligation",),
    },
    profit_tags=US_GAAP.profit_tags,
    customer_sales=US_GAAP.customer_sales,
    interest_income=US_GAAP.interest_income,
)
