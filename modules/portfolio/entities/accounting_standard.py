"""Normes comptables : sous quelle étiquette officielle se trouve chaque chiffre."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace

from modules.portfolio.entities.company_accounts import PER_SHARE, Figure

# Un total passe un peu sous les ventes aux clients quand s'y ajoutent des pertes de couverture.
_SMALLEST_SHARE_OF_A_PART = 0.5

# Étiquettes plus larges ou plus étroites que le chiffre cherché : qui s'en sert doit le dire.
FINANCE_COSTS = "FinanceCosts"
NONPRODUCTION_DEPRECIATION = "DepreciationAndAmortization"
DEPRECIATION_WITH_IMPAIRMENT = (
    "AdjustmentsForDepreciationAndAmortisationExpenseAndImpairmentLoss"
    "ReversalOfImpairmentLossRecognisedInProfitOrLoss",
    "DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss",
)
# Coût de tout ce qui a été vendu. `CostOfGoodsAndServicesSold` n'en est souvent qu'une partie, les
# marchandises, pour qui vend surtout des services.
WHOLE_COST_OF_SALES = ("CostOfRevenue", "CostOfSales")
# Tous les placements à court terme, actions comprises. Les autres étiquettes n'en sont qu'une part.
WHOLE_INVESTMENTS = ("ShortTermInvestments", "MarketableSecuritiesCurrent")
_LONG_TERM_DEBT_WITH_LEASES = "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"
DEBT_WITH_LEASES = (
    _LONG_TERM_DEBT_WITH_LEASES,
    "DebtAndCapitalLeaseObligations",
    "LongTermDebtAndCapitalLeaseObligations",
    "LongTermDebtAndCapitalLeaseObligationsCurrent",
)


@dataclass(frozen=True)
class AccountingStandard:
    """Étiquettes de chaque chiffre, de la meilleure à la moins bonne.

    `flows` se mesure sur un exercice, `balances` à sa clôture. Un exercice se reconnaît à la
    période du bénéfice (`profit_tags`).

    `totals` sont les chiffres qui n'ont pas de sens s'ils sont bien plus petits que sous une autre
    de leurs étiquettes : une petite ligne annexe a alors pris la place du total.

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
    totals: frozenset[Figure] = frozenset({Figure.REVENUE})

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

    def is_contradicted(self, figure: Figure, amount: float, others: Iterable[float]) -> bool:
        """Vrai pour un total bien plus petit que ce que dit une autre étiquette.

        Des sociétés rangent sous « total » une petite ligne annexe, d'autres écrivent la partie
        mille fois trop grande. Rien ne dit laquelle a raison : mieux vaut ne rien afficher.

        Args:
            figure: Chiffre lu.
            amount: Sa valeur, sous la meilleure étiquette.
            others: Ses valeurs sous les autres étiquettes, pour la même période.
        """
        return figure in self.totals and _is_below_a_part(amount, others)


def _is_below_a_part(amount: float, parts: Iterable[float]) -> bool:
    return any(amount < _SMALLEST_SHARE_OF_A_PART * part for part in parts)


# De quoi sont faites les ventes d'une banque, d'un assureur ou d'un loueur.
_PARTS_OF_REVENUE = (Figure.NET_INTEREST_INCOME, Figure.PREMIUMS_EARNED, Figure.LEASE_INCOME)


def is_partial_revenue(figures: Mapping[Figure, float]) -> bool:
    """Vrai si les ventes lues ne sont visiblement qu'une partie des ventes.

    Un loueur étiquette parfois ses seuls honoraires, et range ses loyers ailleurs. Un résultat
    opérationnel plus grand que les ventes ne prouve rien, lui : c'est souvent un vrai gain, comme
    la vente d'une filiale.

    Args:
        figures: Chiffres d'une même période.
    """
    revenue = figures.get(Figure.REVENUE)
    if revenue is None:
        return False
    parts = [figures[part] for part in _PARTS_OF_REVENUE if part in figures]
    return _is_below_a_part(revenue, parts)


# Norme internationale : toute l'Europe, et la plupart des groupes étrangers cotés à New York.
IFRS = AccountingStandard(
    name="ifrs-full",
    flows={
        Figure.REVENUE: ("Revenue", "RevenueFromContractsWithCustomers"),
        Figure.OPERATING_PROFIT: ("ProfitLossFromOperatingActivities",),
        Figure.NET_INCOME: ("ProfitLoss",),
        Figure.NET_INCOME_GROUP: ("ProfitLossAttributableToOwnersOfParent",),
        Figure.NET_INCOME_COMMON: ("ProfitLossAttributableToOrdinaryEquityHoldersOfParentEntity",),
        # Jamais le bénéfice par action des seules activités poursuivies : après la vente d'une
        # filiale, ce n'est plus le même bénéfice.
        Figure.EPS_BASIC: ("BasicEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare"),
        Figure.EPS_DILUTED: ("DilutedEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare"),
        Figure.OPERATING_CASH_FLOW: ("CashFlowsFromUsedInOperatingActivities",),
        Figure.INVESTING_CASH_FLOW: ("CashFlowsFromUsedInInvestingActivities",),
        Figure.FINANCING_CASH_FLOW: ("CashFlowsFromUsedInFinancingActivities",),
        Figure.DILUTED_SHARES: ("AdjustedWeightedAverageShares",),
        Figure.GROSS_PROFIT: ("GrossProfit",),
        Figure.COST_OF_REVENUE: ("CostOfSales",),
        Figure.RESEARCH_DEVELOPMENT: ("ResearchAndDevelopmentExpense",),
        # Le tableau de flux d'abord : la ligne du résultat n'en montre parfois qu'une partie.
        # Les deux dernières étiquettes comprennent aussi les dépréciations.
        Figure.DEPRECIATION_AMORTIZATION: (
            "AdjustmentsForDepreciationAndAmortisationExpense",
            "DepreciationAndAmortisationExpense",
            *DEPRECIATION_WITH_IMPAIRMENT,
        ),
        # `FinanceCosts` comprend souvent plus que des intérêts : change, frais, désactualisation.
        Figure.INTEREST_EXPENSE: (
            "InterestExpense",
            "InterestExpenseOnBorrowings",
            FINANCE_COSTS,
        ),
        Figure.PRETAX_INCOME: ("ProfitLossBeforeTax",),
        Figure.INCOME_TAX: ("IncomeTaxExpenseContinuingOperations",),
        Figure.DISCONTINUED_INCOME: ("ProfitLossFromDiscontinuedOperations",),
        Figure.CAPEX: (
            "PurchaseOfPropertyPlantAndEquipment"
            "IntangibleAssetsOtherThanGoodwill"
            "InvestmentPropertyAndOtherNoncurrentAssets",
        ),
        Figure.CAPEX_TANGIBLE: (
            "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
        ),
        Figure.CAPEX_INTANGIBLE: ("PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities",),
        Figure.INTEREST_PAID_IN_FINANCING: ("InterestPaidClassifiedAsFinancingActivities",),
        Figure.STOCK_COMPENSATION: ("AdjustmentsForSharebasedPayments",),
        Figure.DIVIDENDS_PAID: (
            "DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities",
            "DividendsPaidClassifiedAsFinancingActivities",
        ),
        Figure.DIVIDEND_PER_SHARE: ("DividendsRecognisedAsDistributionsToOwnersPerShare",),
        Figure.INTEREST_REVENUE: ("RevenueFromInterest",),
        Figure.NET_INTEREST_INCOME: ("InterestRevenueExpense",),
        Figure.PREMIUMS_EARNED: ("InsuranceRevenue",),
    },
    balances={
        Figure.ASSETS: ("Assets",),
        Figure.EQUITY_AND_LIABILITIES: ("EquityAndLiabilities",),
        Figure.EQUITY: ("Equity",),
        Figure.EQUITY_GROUP: ("EquityAttributableToOwnersOfParent",),
        Figure.CASH: ("CashAndCashEquivalents",),
        Figure.CURRENT_ASSETS: ("CurrentAssets",),
        Figure.CURRENT_LIABILITIES: ("CurrentLiabilities",),
        Figure.LIABILITIES: ("Liabilities",),
        Figure.SHORT_TERM_INVESTMENTS: ("CurrentInvestments",),
        Figure.RECEIVABLES: ("CurrentTradeReceivables", "TradeAndOtherCurrentReceivables"),
        Figure.INVENTORY: ("Inventories",),
        Figure.GOODWILL: ("Goodwill",),
        Figure.DEBT: ("Borrowings",),
        # Malgré son nom, cette étiquette ne contient pas la part remboursée dans l'année.
        Figure.NONCURRENT_DEBT: ("LongtermBorrowings",),
        Figure.CURRENT_DEBT: ("CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings",),
        Figure.CURRENT_PORTION_OF_DEBT: ("CurrentPortionOfLongtermBorrowings",),
        Figure.SHORT_TERM_DEBT: ("ShorttermBorrowings",),
        Figure.LEASES: ("LeaseLiabilities",),
        Figure.NONCURRENT_LEASES: ("NoncurrentLeaseLiabilities",),
        Figure.CURRENT_LEASES: ("CurrentLeaseLiabilities",),
        Figure.SHARES_OUTSTANDING: ("NumberOfSharesOutstanding",),
        Figure.LOANS: (
            "LoansAndAdvancesToCustomersAtAmortisedCost",
            "LoansAndAdvancesToCustomers",
        ),
        Figure.DEPOSITS: ("DepositsFromCustomersAtAmortisedCost", "DepositsFromCustomers"),
    },
    profit_tags=("ProfitLoss", "ProfitLossAttributableToOwnersOfParent"),
)

_LENDER_INCOME = ("InterestAndDividendIncomeOperating",)
CUSTOMER_SALES = (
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
            *CUSTOMER_SALES,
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
        Figure.DILUTED_SHARES: (
            "WeightedAverageNumberOfDilutedSharesOutstanding",
            "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
        ),
        Figure.GROSS_PROFIT: ("GrossProfit",),
        Figure.COST_OF_REVENUE: ("CostOfRevenue", "CostOfGoodsAndServicesSold"),
        Figure.RESEARCH_DEVELOPMENT: ("ResearchAndDevelopmentExpense",),
        # La dernière ne compte officiellement que les amortissements hors production.
        Figure.DEPRECIATION_AMORTIZATION: (
            "DepreciationDepletionAndAmortization",
            "DepreciationAmortizationAndAccretionNet",
            NONPRODUCTION_DEPRECIATION,
        ),
        Figure.INTEREST_EXPENSE: (
            "InterestExpenseNonoperating",
            "InterestExpense",
            "InterestExpenseDebt",
        ),
        Figure.PRETAX_INCOME: (
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
            "ExtraordinaryItemsNoncontrollingInterest",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
            "MinorityInterestAndIncomeLossFromEquityMethodInvestments",
        ),
        Figure.INCOME_TAX: ("IncomeTaxExpenseBenefit",),
        Figure.DISCONTINUED_INCOME: (
            "IncomeLossFromDiscontinuedOperationsNetOfTax",
            "IncomeLossFromDiscontinuedOperationsNetOfTaxAttributableToReportingEntity",
        ),
        Figure.CAPEX: ("PaymentsToAcquireProductiveAssets",),
        Figure.CAPEX_TANGIBLE: ("PaymentsToAcquirePropertyPlantAndEquipment",),
        Figure.CAPEX_INTANGIBLE: ("PaymentsToAcquireIntangibleAssets",),
        Figure.CAPEX_SOFTWARE: ("PaymentsToDevelopSoftware", "PaymentsForSoftware"),
        Figure.STOCK_COMPENSATION: ("ShareBasedCompensation",),
        Figure.DIVIDENDS_PAID: ("PaymentsOfDividendsCommonStock", "PaymentsOfDividends"),
        Figure.DIVIDEND_PER_SHARE: ("CommonStockDividendsPerShareDeclared",),
        Figure.INTEREST_REVENUE: _LENDER_INCOME,
        Figure.NET_INTEREST_INCOME: ("InterestIncomeExpenseNet",),
        Figure.NONINTEREST_INCOME: ("NoninterestIncome",),
        Figure.NONINTEREST_EXPENSE: ("NoninterestExpense",),
        Figure.LEASE_INCOME: (
            "OperatingLeaseLeaseIncome",
            "LeaseIncome",
            "OperatingLeaseLeaseIncomeLeasePayments",
        ),
        Figure.PREMIUMS_EARNED: ("PremiumsEarnedNet",),
        Figure.CLAIMS: ("PolicyholderBenefitsAndClaimsIncurredNet",),
    },
    balances={
        Figure.ASSETS: ("Assets",),
        Figure.EQUITY_AND_LIABILITIES: ("LiabilitiesAndStockholdersEquity",),
        Figure.EQUITY: ("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",),
        Figure.EQUITY_GROUP: ("StockholdersEquity",),
        Figure.CASH: ("CashAndCashEquivalentsAtCarryingValue",),
        Figure.CURRENT_ASSETS: ("AssetsCurrent",),
        Figure.CURRENT_LIABILITIES: ("LiabilitiesCurrent",),
        Figure.LIABILITIES: ("Liabilities",),
        Figure.SHORT_TERM_INVESTMENTS: (
            *WHOLE_INVESTMENTS,
            "DebtSecuritiesCurrent",
            "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
            "DebtSecuritiesAvailableForSaleExcludingAccruedInterestCurrent",
            "DebtSecuritiesHeldToMaturityAmortizedCostAfterAllowanceForCreditLossCurrent",
            "HeldToMaturitySecuritiesCurrent",
            "OtherShortTermInvestments",
        ),
        Figure.CASH_AND_INVESTMENTS: ("CashCashEquivalentsAndShortTermInvestments",),
        Figure.LISTED_SHARES: ("EquitySecuritiesFvNi",),
        Figure.RECEIVABLES: (
            "AccountsReceivableNetCurrent",
            "ReceivablesNetCurrent",
            "AccountsAndOtherReceivablesNetCurrent",
        ),
        Figure.INVENTORY: ("InventoryNet",),
        Figure.GOODWILL: ("Goodwill",),
        Figure.PREFERRED_EQUITY: (
            "PreferredStockValue",
            "PreferredStockValueOutstanding",
            "PreferredStockIncludingAdditionalPaidInCapitalNetOfDiscount",
            "PreferredStockIncludingAdditionalPaidInCapital",
        ),
        Figure.DEBT: ("DebtLongtermAndShorttermCombinedAmount", "DebtAndCapitalLeaseObligations"),
        Figure.LONG_TERM_DEBT: ("LongTermDebt", _LONG_TERM_DEBT_WITH_LEASES),
        Figure.NONCURRENT_DEBT: (
            "LongTermDebtNoncurrent",
            "LongTermDebtAndCapitalLeaseObligations",
        ),
        Figure.CURRENT_DEBT: ("DebtCurrent",),
        Figure.CURRENT_PORTION_OF_DEBT: (
            "LongTermDebtCurrent",
            "LongTermDebtAndCapitalLeaseObligationsCurrent",
        ),
        # Les suivantes sont des morceaux de la première, publiés par qui n'en a pas d'autres.
        Figure.SHORT_TERM_DEBT: (
            "ShortTermBorrowings",
            "CommercialPaper",
            "ShortTermBankLoansAndNotesPayable",
            "OtherShortTermBorrowings",
        ),
        # Rien ne dit si ces dettes sont déjà dans la part de l'année de la dette longue.
        Figure.OTHER_CURRENT_DEBT: (
            "NotesPayableCurrent",
            "LinesOfCreditCurrent",
            "LoansPayableCurrent",
            "LoansPayableToBankCurrent",
            "ConvertibleNotesPayableCurrent",
            "ConvertibleDebtCurrent",
            "NotesAndLoansPayableCurrent",
            "SecuredDebtCurrent",
            "UnsecuredDebtCurrent",
            "OtherLongTermDebtCurrent",
        ),
        Figure.SHARES_OUTSTANDING: ("CommonStockSharesOutstanding",),
        Figure.LOANS: (
            "LoansAndLeasesReceivableNetReportedAmount",
            "FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss",
        ),
        Figure.NONACCRUAL_LOANS: (
            "FinancingReceivableExcludingAccruedInterestNonaccrual",
            "FinancingReceivableRecordedInvestmentNonaccrualStatus",
        ),
        Figure.DEPOSITS: ("Deposits",),
    },
    profit_tags=(
        "NetIncomeLoss",
        "ProfitLoss",
        "NetIncomeLossAvailableToCommonStockholdersBasic",
    ),
    customer_sales=frozenset(CUSTOMER_SALES),
    interest_income=frozenset(_LENDER_INCOME),
    totals=frozenset({Figure.REVENUE, Figure.RECEIVABLES}),
)

# Les rapports trimestriels américains ont les mêmes étiquettes, plus le carnet de commandes. Les
# montants par action n'y sont lus que pour une année.
US_GAAP_QUARTERS = replace(
    US_GAAP,
    flows={figure: tags for figure, tags in US_GAAP.flows.items() if figure not in PER_SHARE},
    balances={
        **US_GAAP.balances,
        Figure.ORDER_BACKLOG: ("RevenueRemainingPerformanceObligation",),
    },
)

# Chiffres mesurés à une date, et non sur une période.
BALANCES = IFRS.balances.keys() | US_GAAP_QUARTERS.balances.keys()
