"""Catalogue des indicateurs : chacun est défini ici, une seule fois.

`docs/financial-metrics-catalog.md` en est tiré : un test vérifie que les deux disent la même chose.
"""

from __future__ import annotations

from modules.portfolio.entities.business import NOT_A_BANK, NOT_FINANCIAL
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
    Unit,
)
from modules.portfolio.entities.statement import Measure, StatementKind

_FROM_LOSS = (
    "Depuis une perte ou zéro, ou vers une perte, aucun pourcentage n'a de sens : le statut le "
    "dit, et les deux montants restent visibles."
)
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
        businesses=NOT_A_BANK,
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
        businesses=NOT_A_BANK,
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
)

CATALOG = (*PROFITABILITY, *GROWTH)


def definitions_for(kind: StatementKind) -> tuple[MetricDefinition, ...]:
    """Indicateurs qui ont un sens pour cette durée.

    Args:
        kind: Durée du relevé.
    """
    return tuple(definition for definition in CATALOG if kind in definition.kinds)
