"""Catalogue des indicateurs : chacun est défini ici, une seule fois.

`docs/financial-metrics-catalog.md` en est tiré : un test vérifie que les deux disent la même chose.
"""

from __future__ import annotations

from modules.portfolio.entities.business import (
    NOT_A_LENDER,
    NOT_FINANCIAL,
    ONLY_BANKS,
    ONLY_INSURERS,
)
from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.metric import (
    EVERY_KIND,
    FISCAL_YEARS,
    QUARTERS,
    Acceleration,
    Average,
    Category,
    Growth,
    Level,
    MetricDefinition,
    QuarterlyGrowth,
    Ratio,
    RatioChange,
    Unit,
)
from modules.portfolio.entities.statement import Measure, StatementKind

_FROM_LOSS = (
    "Depuis une perte ou zéro, ou vers une perte, aucun pourcentage n'a de sens : le statut le "
    "dit, et les deux montants restent visibles."
)
_BALANCE_GROWTH = "Compare deux dates, pas ce qui s'est passé entre les deux."
_BOUGHT = "Un rachat de société suffit à le faire bondir."
_SAME_LENGTH = "Deux périodes de durées différentes ne sont pas comparées."

PROFITABILITY = (
    MetricDefinition(
        "gross_margin",
        "Marge brute",
        Category.PROFITABILITY,
        Unit.PERCENT,
        Ratio(Figure.GROSS_PROFIT, Figure.REVENUE),
        "marge brute / ventes",
        "Ce qui reste d'une vente une fois payé ce qui a été vendu.",
        "Marge brute publiée ; à défaut, ventes moins coût des ventes, marqué estimé. N'existe pas "
        "pour une société qui range ses charges par nature. Chaque société choisit ce qu'elle met "
        "dans le coût des ventes.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "operating_margin",
        "Marge opérationnelle",
        Category.PROFITABILITY,
        Unit.PERCENT,
        Ratio(Figure.OPERATING_PROFIT, Figure.REVENUE),
        "résultat opérationnel / ventes",
        "Ce que l'activité rapporte avant les intérêts et l'impôt.",
        "Résultat opérationnel tel que publié. Ni les États-Unis, ni les normes internationales "
        "avant 2027, n'en donnent une définition unique : des charges exceptionnelles peuvent y "
        "être ou non.",
        kinds=EVERY_KIND,
    ),
    MetricDefinition(
        "ebitda",
        "EBITDA (résultat opérationnel + amortissements)",
        Category.PROFITABILITY,
        Unit.MONEY,
        Level(Measure.EBITDA),
        "résultat opérationnel + amortissements",
        "Ce que l'activité rapporte avant l'usure de ses équipements.",
        "Calculé par Iris, jamais repris d'une société. La SEC réserve le mot « EBITDA » à un "
        "calcul parti du bénéfice net : celui-ci laisse de côté les produits et charges hors "
        "exploitation. Ce n'est pas de l'argent encaissé. En IFRS, il est avant loyers.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "ebitda_margin",
        "Marge d'EBITDA",
        Category.PROFITABILITY,
        Unit.PERCENT,
        Ratio(Measure.EBITDA, Figure.REVENUE),
        "(résultat opérationnel + amortissements) / ventes",
        "Marge avant l'usure des équipements.",
        "Plus haute en IFRS qu'en norme américaine à activité égale : les loyers n'y sont pas "
        "déduits.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "net_margin",
        "Marge nette",
        Category.PROFITABILITY,
        Unit.PERCENT,
        Ratio(Measure.COMMON_INCOME, Figure.REVENUE),
        "bénéfice des actions ordinaires / ventes",
        "Ce qui reste d'une vente pour les actionnaires, tout payé.",
        "Part des actions ordinaires du groupe, comme pour le ROE. Un gain exceptionnel ou une "
        "activité vendue la gonfle : une réserve le signale.",
        kinds=EVERY_KIND,
    ),
    MetricDefinition(
        "return_on_assets",
        "Rentabilité de l'actif (ROA)",
        Category.PROFITABILITY,
        Unit.PERCENT,
        Ratio(Measure.TOTAL_INCOME, Average(Figure.ASSETS)),
        "bénéfice total / actif moyen",
        "Ce que rapporte chaque euro possédé, quel que soit celui qui l'a financé.",
        "Bénéfice part des minoritaires comprise, comme l'actif. Moyenne de l'ouverture et de la "
        "clôture. Aucun retraitement des intérêts.",
    ),
    MetricDefinition(
        "return_on_equity",
        "Rentabilité des capitaux propres (ROE)",
        Category.PROFITABILITY,
        Unit.PERCENT,
        Ratio(Measure.COMMON_INCOME, Average(Measure.COMMON_EQUITY)),
        "bénéfice des actions ordinaires / capitaux propres ordinaires moyens",
        "Ce que rapporte chaque euro laissé par les actionnaires.",
        "Part du groupe, sans minoritaires ni actions préférentielles, en haut comme en bas. "
        "Invalide si les capitaux propres sont négatifs. Des rachats d'actions ou beaucoup de "
        "dette le font monter sans que l'activité aille mieux.",
    ),
    MetricDefinition(
        "return_on_invested_capital",
        "Rentabilité du capital investi (ROIC)",
        Category.PROFITABILITY,
        Unit.PERCENT,
        Ratio(Measure.AFTER_TAX_OPERATING_PROFIT, Average(Measure.INVESTED_CAPITAL)),
        "résultat opérationnel × (1 − impôt / résultat avant impôt) / "
        "(capitaux propres + dette − trésorerie) moyens",
        "Ce que rapporte l'argent mis dans l'activité par les prêteurs et les actionnaires.",
        "Taux d'impôt de la période ; s'il est négatif ou dépasse 100 %, l'indicateur n'est pas "
        "donné. Loyers comptés comme une dette en IFRS seulement. Les placements à long terme "
        "restent dans le capital : le ROIC d'une société très riche est sous-estimé.",
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "asset_turnover",
        "Rotation de l'actif",
        Category.PROFITABILITY,
        Unit.TIMES,
        Ratio(Figure.REVENUE, Average(Figure.ASSETS)),
        "ventes / actif moyen",
        "Ventes faites avec chaque euro possédé. Deuxième facteur de DuPont.",
        "Très différente d'un métier à l'autre.",
    ),
    MetricDefinition(
        "inventory_turnover",
        "Rotation des stocks",
        Category.PROFITABILITY,
        Unit.TIMES,
        Ratio(Figure.COST_OF_REVENUE, Average(Figure.INVENTORY)),
        "coût des ventes / stock moyen",
        "Nombre de fois où le stock a été vendu dans l'année.",
        "Le stock de clôture est souvent bas dans le commerce, après les fêtes. Chaque société "
        "choisit ce qu'elle met dans le coût des ventes.",
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "receivables_turnover",
        "Rotation des créances",
        Category.PROFITABILITY,
        Unit.TIMES,
        Ratio(Figure.REVENUE, Average(Figure.RECEIVABLES)),
        "ventes / créances moyennes",
        "Nombre de fois où les clients ont payé leurs factures dans l'année.",
        "Les ventes payées comptant l'augmentent sans rien dire des clients à crédit.",
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "research_intensity",
        "Poids de la recherche",
        Category.PROFITABILITY,
        Unit.PERCENT,
        Ratio(Figure.RESEARCH_DEVELOPMENT, Figure.REVENUE),
        "recherche et développement / ventes",
        "Part des ventes dépensée pour les produits de demain.",
        "En IFRS, une partie du développement passe au bilan et n'est pas comptée ici.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "stock_compensation_ratio",
        "Poids des salaires en actions",
        Category.PROFITABILITY,
        Unit.PERCENT,
        Ratio(Figure.STOCK_COMPENSATION, Figure.REVENUE),
        "salaires payés en actions / ventes",
        "Part des ventes versée aux salariés en actions. La trésorerie ne la voit pas sortir, mais "
        "chaque actionnaire possède ensuite une plus petite part.",
        "Le montant dépend du prix de l'action le jour où elle a été promise.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "efficiency_ratio",
        "Coefficient d'exploitation",
        Category.PROFITABILITY,
        Unit.PERCENT,
        Ratio(Figure.NONINTEREST_EXPENSE, Measure.BANKING_INCOME),
        "charges hors intérêts / (marge d'intérêt + autres revenus)",
        "Ce que dépense la banque pour gagner un euro.",
        "Avant les pertes sur les prêts. Une charge exceptionnelle y est comprise.",
        kinds=EVERY_KIND,
        businesses=ONLY_BANKS,
    ),
    MetricDefinition(
        "net_interest_income_to_assets",
        "Marge d'intérêt sur l'actif",
        Category.PROFITABILITY,
        Unit.PERCENT,
        Ratio(Figure.NET_INTEREST_INCOME, Average(Figure.ASSETS)),
        "marge d'intérêt / actif moyen",
        "Ce que rapporte le fait de prêter plus cher qu'on n'emprunte.",
        "Ce n'est pas la marge nette d'intérêt que les banques annoncent : elle se calcule sur les "
        "seuls actifs qui portent intérêt, dont la moyenne n'est pas publiée avec une étiquette. "
        "Celle-ci est donc un peu plus basse.",
        businesses=ONLY_BANKS,
    ),
    MetricDefinition(
        "loss_ratio",
        "Sinistres sur primes",
        Category.PROFITABILITY,
        Unit.PERCENT,
        Ratio(Figure.CLAIMS, Figure.PREMIUMS_EARNED),
        "sinistres / primes acquises",
        "Part des primes reversée aux assurés.",
        "Ne compte pas les frais : ce n'est pas le ratio combiné. En assurance vie, il dépasse "
        "souvent 100 % sans perte, car les placements paient une partie des engagements.",
        kinds=EVERY_KIND,
        businesses=ONLY_INSURERS,
    ),
    MetricDefinition(
        "equity_multiplier",
        "Levier financier",
        Category.PROFITABILITY,
        Unit.TIMES,
        Ratio(Average(Figure.ASSETS), Average(Measure.COMMON_EQUITY)),
        "actif moyen / capitaux propres ordinaires moyens",
        "Part de l'actif financée par d'autres que les actionnaires. Troisième facteur de DuPont : "
        "marge nette × rotation × levier = ROE.",
        "Un levier élevé augmente le ROE et le risque en même temps.",
    ),
    MetricDefinition(
        "tax_burden",
        "Poids de l'impôt",
        Category.PROFITABILITY,
        Unit.TIMES,
        Ratio(Measure.COMMON_INCOME, Figure.PRETAX_INCOME),
        "bénéfice des actions ordinaires / résultat avant impôt",
        "Part du résultat gardée après l'impôt. DuPont en cinq facteurs : poids de l'impôt × poids "
        "des intérêts × marge opérationnelle × rotation × levier = ROE.",
        "Contient aussi les minoritaires et les activités abandonnées.",
        kinds=EVERY_KIND,
    ),
    MetricDefinition(
        "interest_burden",
        "Poids des intérêts",
        Category.PROFITABILITY,
        Unit.TIMES,
        Ratio(Figure.PRETAX_INCOME, Figure.OPERATING_PROFIT),
        "résultat avant impôt / résultat opérationnel",
        "Part du résultat gardée après les intérêts. Un des cinq facteurs de DuPont.",
        "Contient aussi les autres produits et charges hors exploitation : peut dépasser 1.",
        kinds=EVERY_KIND,
        businesses=NOT_A_LENDER,
    ),
)

GROWTH = (
    MetricDefinition(
        "revenue_growth",
        "Croissance des ventes sur un an",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Figure.REVENUE),
        "ventes / ventes de la même période un an plus tôt − 1",
        "Rythme auquel l'activité grandit.",
        f"Rachats de sociétés et effets de change compris. {_SAME_LENGTH}",
        kinds=EVERY_KIND,
    ),
    MetricDefinition(
        "revenue_growth_quarterly",
        "Croissance des ventes sur un trimestre",
        Category.GROWTH,
        Unit.PERCENT,
        QuarterlyGrowth(Figure.REVENUE),
        "ventes / ventes du trimestre précédent − 1",
        "Tendance la plus récente.",
        "Non corrigée des saisons : le trimestre de Noël d'un magasin est toujours le meilleur. "
        f"{_SAME_LENGTH}",
        kinds=QUARTERS,
    ),
    MetricDefinition(
        "operating_profit_growth",
        "Croissance du résultat opérationnel",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Figure.OPERATING_PROFIT),
        "résultat opérationnel / celui d'un an plus tôt − 1",
        "Si l'activité rapporte plus qu'avant.",
        _FROM_LOSS,
        kinds=EVERY_KIND,
    ),
    MetricDefinition(
        "net_income_growth",
        "Croissance du bénéfice",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Measure.COMMON_INCOME),
        "bénéfice des actions ordinaires / celui d'un an plus tôt − 1",
        "Si les actionnaires gagnent plus qu'avant.",
        f"Sensible aux éléments exceptionnels. {_FROM_LOSS}",
        kinds=EVERY_KIND,
    ),
    MetricDefinition(
        "eps_growth",
        "Croissance du bénéfice par action",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Figure.EPS_DILUTED),
        "bénéfice dilué par action / celui d'un an plus tôt − 1",
        "Comme la croissance du bénéfice, en tenant compte des actions créées ou rachetées.",
        "Exercices entiers seulement : un trimestre ne s'obtient pas par soustraction. Une "
        "division d'actions entre deux rapports interrompt la comparaison au lieu de la fausser. "
        f"{_FROM_LOSS}",
        kinds=FISCAL_YEARS,
    ),
    MetricDefinition(
        "operating_cash_flow_growth",
        "Croissance de la trésorerie d'exploitation",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Figure.OPERATING_CASH_FLOW),
        "trésorerie d'exploitation / celle d'un an plus tôt − 1",
        "Si l'activité encaisse plus qu'avant.",
        f"Varie avec les délais de paiement. {_FROM_LOSS}",
        kinds=EVERY_KIND,
        businesses=NOT_A_LENDER,
    ),
    MetricDefinition(
        "free_cash_flow_growth",
        "Croissance de la trésorerie libre",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Measure.FREE_CASH_FLOW),
        "trésorerie libre / celle d'un an plus tôt − 1",
        "Si l'argent restant après investissement augmente.",
        "Un gros investissement la fait chuter sans que ce soit une mauvaise nouvelle. "
        f"{_FROM_LOSS}",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "revenue_growth_3y",
        "Croissance annuelle moyenne des ventes sur trois ans",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Figure.REVENUE, 3),
        "(ventes / ventes trois ans plus tôt) ^ (1/3) − 1",
        "Rythme de fond, moins sensible à une année particulière.",
        "Ne dépend que des deux années extrêmes. L'historique s'arrête si la mesure des ventes a "
        "changé.",
        kinds=FISCAL_YEARS,
    ),
    MetricDefinition(
        "revenue_growth_5y",
        "Croissance annuelle moyenne des ventes sur cinq ans",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Figure.REVENUE, 5),
        "(ventes / ventes cinq ans plus tôt) ^ (1/5) − 1",
        "Rythme de fond sur un cycle plus long.",
        "Mêmes limites que sur trois ans.",
        kinds=FISCAL_YEARS,
    ),
    MetricDefinition(
        "net_income_growth_3y",
        "Croissance annuelle moyenne du bénéfice sur trois ans",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Measure.COMMON_INCOME, 3),
        "(bénéfice / bénéfice trois ans plus tôt) ^ (1/3) − 1",
        "Rythme de fond du bénéfice.",
        f"Ne dépend que des deux années extrêmes. {_FROM_LOSS}",
        kinds=FISCAL_YEARS,
    ),
    MetricDefinition(
        "net_income_growth_5y",
        "Croissance annuelle moyenne du bénéfice sur cinq ans",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Measure.COMMON_INCOME, 5),
        "(bénéfice / bénéfice cinq ans plus tôt) ^ (1/5) − 1",
        "Rythme de fond du bénéfice sur un cycle plus long.",
        "Mêmes limites que sur trois ans.",
        kinds=FISCAL_YEARS,
    ),
    MetricDefinition(
        "revenue_growth_acceleration",
        "Accélération des ventes",
        Category.GROWTH,
        Unit.POINTS,
        Acceleration(Figure.REVENUE),
        "croissance sur un an − croissance sur un an de la période d'avant",
        "Si la croissance va plus vite ou ralentit.",
        "Période d'avant : le trimestre précédent pour un trimestre, l'année précédente sinon. En "
        "points de pourcentage.",
        kinds=EVERY_KIND,
    ),
    MetricDefinition(
        "operating_margin_change",
        "Variation de la marge opérationnelle",
        Category.GROWTH,
        Unit.POINTS,
        RatioChange(Ratio(Figure.OPERATING_PROFIT, Figure.REVENUE)),
        "marge opérationnelle − celle de la même période un an plus tôt",
        "Si chaque euro vendu rapporte plus ou moins qu'avant.",
        "Une charge exceptionnelle suffit à la faire bouger. Un trimestre est comparé au même "
        "trimestre de l'année d'avant, pour ne pas confondre une saison et une tendance.",
        kinds=EVERY_KIND,
    ),
    MetricDefinition(
        "ebitda_growth",
        "Croissance de l'EBITDA",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Measure.EBITDA),
        "EBITDA / celui d'un an plus tôt − 1",
        "Si l'activité rapporte plus qu'avant, sans l'effet des amortissements.",
        _FROM_LOSS,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "assets_growth",
        "Croissance de l'actif",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Figure.ASSETS),
        "total de l'actif / celui d'un an plus tôt − 1",
        "Si la société possède plus qu'avant.",
        _BALANCE_GROWTH,
        kinds=EVERY_KIND,
    ),
    MetricDefinition(
        "goodwill_growth",
        "Croissance du goodwill",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Figure.GOODWILL),
        "goodwill / celui d'un an plus tôt − 1",
        "Si la société a payé des rachats plus cher que ce qu'ils possédaient.",
        f"{_BALANCE_GROWTH} Une dépréciation le fait baisser d'un coup.",
        kinds=EVERY_KIND,
    ),
    MetricDefinition(
        "debt_growth",
        "Croissance de la dette",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Measure.TOTAL_DEBT),
        "emprunts / ceux d'un an plus tôt − 1",
        "Si la société doit plus à ses prêteurs qu'avant.",
        f"{_BALANCE_GROWTH} Loyers non compris.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "receivables_growth",
        "Croissance des créances clients",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Figure.RECEIVABLES),
        "créances clients / celles d'un an plus tôt − 1",
        "Si les clients doivent plus d'argent à la société qu'avant.",
        f"{_BALANCE_GROWTH} {_BOUGHT}",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "inventory_growth",
        "Croissance des stocks",
        Category.GROWTH,
        Unit.PERCENT,
        Growth(Figure.INVENTORY),
        "stocks / ceux d'un an plus tôt − 1",
        "Si la société garde plus de marchandises qu'avant.",
        f"{_BALANCE_GROWTH} {_BOUGHT} Suit aussi le prix des matières premières.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
)

_SEASONS = "Photo d'un seul jour : la fin de l'exercice tombe souvent à un moment favorable."

LIQUIDITY = (
    MetricDefinition(
        "current_ratio",
        "Liquidité générale",
        Category.LIQUIDITY,
        Unit.TIMES,
        Ratio(Figure.CURRENT_ASSETS, Figure.CURRENT_LIABILITIES),
        "actif à moins d'un an / dettes à moins d'un an",
        "Si ce qui rentrera dans l'année couvre ce qui est à payer dans l'année.",
        f"{_SEASONS} Des stocks invendables comptent autant que de l'argent. Un magasin payé "
        "comptant vit très bien sous 1.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "quick_ratio",
        "Liquidité réduite",
        Category.LIQUIDITY,
        Unit.TIMES,
        Ratio(Measure.QUICK_ASSETS, Figure.CURRENT_LIABILITIES),
        "(trésorerie + placements à court terme + créances clients) / dettes à moins d'un an",
        "Comme la liquidité générale, sans compter sur la vente des stocks.",
        f"{_SEASONS} Pas donnée si les créances ne sont pas publiées. En IFRS, les créances en "
        "comprennent souvent d'autres que celles des clients.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "cash_ratio",
        "Liquidité immédiate",
        Category.LIQUIDITY,
        Unit.TIMES,
        Ratio(Measure.LIQUID_FUNDS, Figure.CURRENT_LIABILITIES),
        "(trésorerie + placements à court terme) / dettes à moins d'un an",
        "Part des dettes de l'année payable tout de suite.",
        f"{_SEASONS} Une partie de cet argent peut être bloquée dans des filiales.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "working_capital",
        "Fonds de roulement",
        Category.LIQUIDITY,
        Unit.MONEY,
        Level(Measure.WORKING_CAPITAL),
        "actif à moins d'un an − dettes à moins d'un an",
        "Coussin qui reste après avoir payé tout ce qui est dû dans l'année.",
        "Ne se compare pas d'une société à l'autre : il dépend de leur taille.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "loans_to_deposits",
        "Prêts sur dépôts",
        Category.LIQUIDITY,
        Unit.PERCENT,
        Ratio(Figure.LOANS, Figure.DEPOSITS),
        "crédits accordés / dépôts des clients",
        "Part des dépôts déjà prêtée. Au-delà de 100 %, la banque emprunte ailleurs pour prêter.",
        "Ne dit rien de la stabilité des dépôts. Crédits comptés après les pertes attendues.",
        kinds=EVERY_KIND,
        businesses=ONLY_BANKS,
    ),
)

_DEBT = (
    "Dette : emprunts à court et long terme, sans fournisseurs, ni provisions, ni retraites. "
    "Loyers non comptés."
)

SOLVENCY = (
    MetricDefinition(
        "debt_to_equity",
        "Dette / capitaux propres",
        Category.SOLVENCY,
        Unit.TIMES,
        Ratio(Measure.TOTAL_DEBT, Measure.TOTAL_EQUITY),
        "dette totale / capitaux propres, minoritaires compris",
        "Ce que la société doit à ses prêteurs pour chaque euro de ses actionnaires.",
        f"{_DEBT} Invalide si les capitaux propres sont négatifs.",
        kinds=EVERY_KIND,
        businesses=NOT_A_LENDER,
    ),
    MetricDefinition(
        "debt_to_assets",
        "Dette / actif",
        Category.SOLVENCY,
        Unit.PERCENT,
        Ratio(Measure.TOTAL_DEBT, Figure.ASSETS),
        "dette totale / total de l'actif",
        "Part de ce que la société possède qui est financée par des emprunts.",
        _DEBT,
        kinds=EVERY_KIND,
        businesses=NOT_A_LENDER,
    ),
    MetricDefinition(
        "debt_to_capital",
        "Dette / capital",
        Category.SOLVENCY,
        Unit.PERCENT,
        Ratio(Measure.TOTAL_DEBT, Measure.CAPITAL),
        "dette totale / (dette totale + capitaux propres, minoritaires compris)",
        "Part des prêteurs dans l'argent confié à la société.",
        f"{_DEBT} Dépasse 100 % quand les capitaux propres sont négatifs.",
        kinds=EVERY_KIND,
        businesses=NOT_A_LENDER,
    ),
    MetricDefinition(
        "net_debt",
        "Dette nette",
        Category.SOLVENCY,
        Unit.MONEY,
        Level(Measure.NET_DEBT),
        "dette totale − trésorerie − placements à court terme",
        "Ce qui resterait dû si la société utilisait tout son argent pour rembourser. Négative : "
        "elle a plus d'argent que de dettes.",
        f"{_DEBT} Les placements à plus d'un an ne sont pas déduits, même très sûrs.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "net_debt_to_ebitda",
        "Dette nette / EBITDA",
        Category.SOLVENCY,
        Unit.TIMES,
        Ratio(Measure.NET_DEBT_WITH_LEASES, Measure.EBITDA),
        "dette nette, loyers compris en IFRS / EBITDA",
        "Nombre d'années d'EBITDA qu'il faudrait pour rembourser la dette.",
        "Invalide si l'EBITDA est nul ou négatif. L'EBITDA n'est pas de l'argent disponible : il "
        "faut encore payer les impôts, les intérêts et les investissements. En IFRS, les loyers "
        "sont comptés dans la dette, puisque l'EBITDA ne les déduit pas.",
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "interest_coverage",
        "Couverture des intérêts",
        Category.SOLVENCY,
        Unit.TIMES,
        Ratio(Figure.OPERATING_PROFIT, Figure.INTEREST_EXPENSE),
        "résultat opérationnel / charges d'intérêts",
        "Combien de fois l'activité paie les intérêts de la dette. Sous 1, elle n'y suffit pas.",
        "Intérêts comptabilisés, pas payés. En IFRS, l'étiquette courante est « coûts "
        "financiers », plus large : la couverture est alors sous-estimée, et marquée estimée.",
        kinds=EVERY_KIND,
        businesses=NOT_A_LENDER,
    ),
    MetricDefinition(
        "nonaccrual_loans_ratio",
        "Prêts en difficulté",
        Category.SOLVENCY,
        Unit.PERCENT,
        Ratio(Figure.NONACCRUAL_LOANS, Figure.LOANS),
        "prêts dont les intérêts ne sont plus comptés / crédits accordés",
        "Part des prêts que la banque ne pense plus voir remboursés normalement.",
        "Un peu plus étroit que les « prêts non performants » : ceux en retard de plus de 90 jours "
        "mais encore comptés n'y sont pas. Crédits comptés après les pertes attendues.",
        kinds=EVERY_KIND,
        businesses=ONLY_BANKS,
    ),
)

_NOT_SPENDABLE = (
    "Les remboursements de dettes et les achats de sociétés n'en sont pas retirés : ce n'est pas "
    "de l'argent libre de tout engagement."
)

CASH_FLOW = (
    MetricDefinition(
        "free_cash_flow",
        "Trésorerie libre",
        Category.CASH_FLOW,
        Unit.MONEY,
        Level(Measure.FREE_CASH_FLOW),
        "trésorerie d'exploitation − investissements",
        "Argent encaissé par l'activité, une fois payés ses équipements.",
        f"{_NOT_SPENDABLE} En IFRS, elle est avant loyers, et parfois avant intérêts : une réserve "
        "le dit.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "free_cash_flow_margin",
        "Marge de trésorerie libre",
        Category.CASH_FLOW,
        Unit.PERCENT,
        Ratio(Measure.FREE_CASH_FLOW, Figure.REVENUE),
        "(trésorerie d'exploitation − investissements) / ventes",
        "Argent restant pour chaque euro vendu.",
        f"Varie beaucoup d'une année à l'autre avec les investissements. {_NOT_SPENDABLE}",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "cash_conversion",
        "Bénéfice encaissé",
        Category.CASH_FLOW,
        Unit.PERCENT,
        Ratio(Figure.OPERATING_CASH_FLOW, Measure.TOTAL_INCOME),
        "trésorerie d'exploitation / bénéfice, minoritaires compris",
        "Si le bénéfice annoncé entre vraiment en caisse. Durablement sous 100 %, il mérite un "
        "examen.",
        "Invalide pour une perte ou un bénéfice nul. Les amortissements et les salaires en actions "
        "la placent d'ordinaire au-dessus de 100 %. Très instable quand le bénéfice est petit.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "free_cash_flow_conversion",
        "Bénéfice transformé en trésorerie libre",
        Category.CASH_FLOW,
        Unit.PERCENT,
        Ratio(Measure.FREE_CASH_FLOW, Measure.TOTAL_INCOME),
        "(trésorerie d'exploitation − investissements) / bénéfice, minoritaires compris",
        "Part du bénéfice qui reste en argent après les investissements.",
        "Basse chez une société qui investit pour grandir. Invalide pour une perte ou un bénéfice "
        "nul.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "capex_intensity",
        "Poids des investissements",
        Category.CASH_FLOW,
        Unit.PERCENT,
        Ratio(Measure.CAPITAL_EXPENDITURE, Figure.REVENUE),
        "investissements / ventes",
        "Part des ventes à remettre dans les équipements et les logiciels.",
        "Ne sépare pas ce qui entretient de ce qui agrandit. Les équipements loués n'y sont pas.",
        kinds=EVERY_KIND,
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "accruals_ratio",
        "Bénéfice non encaissé",
        Category.CASH_FLOW,
        Unit.PERCENT,
        Ratio(Measure.ACCRUALS, Average(Figure.ASSETS)),
        "(bénéfice, minoritaires compris − trésorerie d'exploitation) / actif moyen",
        "Part du bénéfice qui n'existe que sur le papier. Plus elle est haute, moins le bénéfice "
        "a tendance à durer (Sloan, 1996).",
        "D'ordinaire négative, à cause des amortissements. Mesurée sur le tableau de trésorerie, "
        "et non sur les bilans, qu'un rachat de société fausse. Un constat moyen sur des milliers "
        "de sociétés ne prouve rien sur une seule.",
        businesses=NOT_FINANCIAL,
    ),
)

_SPLITS = "Une division d'actions prouvée depuis les comptes est corrigée ; un doute annule tout."
_CHEAP = "Un multiple bas ne prouve pas qu'une action est bon marché."

VALUATION = (
    MetricDefinition(
        "market_cap",
        "Capitalisation",
        Category.VALUATION,
        Unit.MONEY,
        Level(Measure.MARKET_CAP),
        "cours × nombre d'actions",
        "Ce que vaut en bourse l'ensemble des actions ordinaires.",
        f"Nombre d'actions du dernier bilan, sans celles à créer. {_SPLITS} Pas donnée pour un "
        "certificat étranger, qui ne vaut pas toujours une action.",
    ),
    MetricDefinition(
        "enterprise_value",
        "Valeur d'entreprise",
        Category.VALUATION,
        Unit.MONEY,
        Level(Measure.ENTERPRISE_VALUE),
        "capitalisation + dette + actions préférentielles + minoritaires − trésorerie et "
        "placements à court terme",
        "Prix de toute l'activité, quel que soit celui qui l'a financée.",
        "Dette et minoritaires au montant du bilan, pas à leur prix de marché. Loyers comptés "
        "comme une dette en IFRS seulement. Les retraites à verser n'y sont pas.",
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "price_to_earnings",
        "Cours / bénéfice (PER)",
        Category.VALUATION,
        Unit.TIMES,
        Ratio(Measure.PRICE, Measure.EARNINGS_PER_SHARE),
        "cours / bénéfice dilué par action",
        "Nombre d'années de bénéfice actuel contenues dans le cours.",
        "Exercice : bénéfice dilué publié. Douze derniers mois : bénéfice divisé par les actions "
        f"existantes. Bénéfice passé, jamais prévu. Invalide pour une perte. {_SPLITS} {_CHEAP}",
    ),
    MetricDefinition(
        "price_to_book",
        "Cours / capitaux propres (P/B)",
        Category.VALUATION,
        Unit.TIMES,
        Ratio(Measure.MARKET_CAP, Measure.COMMON_EQUITY),
        "capitalisation / capitaux propres ordinaires",
        "Prix payé pour chaque euro de capitaux propres inscrit au bilan.",
        "Une marque ou un logiciel créé par la société n'est pas au bilan : le multiple est alors "
        f"très haut sans être anormal. Invalide si les capitaux propres sont négatifs. {_CHEAP}",
    ),
    MetricDefinition(
        "price_to_sales",
        "Cours / ventes (P/S)",
        Category.VALUATION,
        Unit.TIMES,
        Ratio(Measure.MARKET_CAP, Figure.REVENUE),
        "capitalisation / ventes",
        "Prix payé pour chaque euro de ventes, même sans bénéfice.",
        f"Ignore la dette et la marge : ne se compare qu'entre métiers proches. {_CHEAP}",
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "ev_to_ebitda",
        "Valeur d'entreprise / EBITDA",
        Category.VALUATION,
        Unit.TIMES,
        Ratio(Measure.ENTERPRISE_VALUE, Measure.EBITDA, positive=True),
        "valeur d'entreprise / (résultat opérationnel + amortissements)",
        "Prix de l'activité en années d'EBITDA, dette comprise.",
        "Invalide si l'un des deux est nul ou négatif. À comparer avec prudence entre IFRS et "
        f"norme américaine, où les loyers ne sont pas traités pareil. {_CHEAP}",
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "ev_to_sales",
        "Valeur d'entreprise / ventes",
        Category.VALUATION,
        Unit.TIMES,
        Ratio(Measure.ENTERPRISE_VALUE, Figure.REVENUE, positive=True),
        "valeur d'entreprise / ventes",
        "Prix de l'activité pour chaque euro de ventes, dette comprise.",
        f"Ne dit rien de la marge. Invalide si la valeur d'entreprise est négative. {_CHEAP}",
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "free_cash_flow_yield",
        "Rendement de la trésorerie libre",
        Category.VALUATION,
        Unit.PERCENT,
        Ratio(Measure.FREE_CASH_FLOW, Measure.MARKET_CAP),
        "(trésorerie d'exploitation − investissements) / capitalisation",
        "Argent libre produit en un an pour chaque euro de bourse.",
        "Une année d'investissements exceptionnels, ou exceptionnellement faibles, le déforme. "
        "Négatif quand la société dépense plus qu'elle n'encaisse.",
        businesses=NOT_FINANCIAL,
    ),
    MetricDefinition(
        "dividend_yield",
        "Rendement du dividende",
        Category.VALUATION,
        Unit.PERCENT,
        Ratio(Measure.DIVIDENDS_PER_SHARE, Measure.PRICE),
        "dividende par action de la période / cours",
        "Dividende déjà versé ou décidé, pour chaque euro placé.",
        "Dividende passé, qui peut baisser. Sans dividende publié, l'indicateur manque : cela ne "
        f"veut pas dire qu'il n'y en a pas. {_SPLITS}",
    ),
)

CATALOG = (*PROFITABILITY, *GROWTH, *LIQUIDITY, *SOLVENCY, *CASH_FLOW, *VALUATION)


def definitions_for(kind: StatementKind) -> tuple[MetricDefinition, ...]:
    """Indicateurs qui ont un sens pour cette durée.

    Args:
        kind: Durée du relevé.
    """
    return tuple(definition for definition in CATALOG if kind in definition.kinds)
