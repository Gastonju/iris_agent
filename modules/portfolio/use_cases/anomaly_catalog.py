"""Catalogue des anomalies : chaque règle, ses seuils, et ce qu'elle ne prouve pas.

Les seuils viennent d'un essai sur 6 239 exercices réels : chaque règle signale entre 7 et 34 % des
sociétés qu'elle peut vérifier.
"""

from __future__ import annotations

from decimal import Decimal

from modules.portfolio.entities.anomaly import (
    AnomalyRule,
    Differs,
    GrowsFaster,
    KeepsBelow,
    MovesApart,
)
from modules.portfolio.entities.metric import FISCAL_YEARS, QUARTERS


def _levels(low: str, medium: str, high: str) -> tuple[Decimal, Decimal, Decimal]:
    return Decimal(low), Decimal(medium), Decimal(high)


_POINTS_APART = _levels("0.10", "0.25", "0.50")
_SMALL_SHARE = Decimal("0.05")
_CHECK = "À vérifier dans le rapport."

ANOMALIES = (
    AnomalyRule(
        "revenue_up_margin_down",
        "Les ventes montent, la marge opérationnelle baisse",
        "operating_margin_change",
        MovesApart("revenue_growth", "operating_margin_change", Decimal("0.02")),
        _levels("0.01", "0.03", "0.06"),
        "Ventes en hausse d'au moins 2 % et marge en baisse d'au moins 1 point (moyenne à partir "
        "de 3, forte à partir de 6).",
        "Peut indiquer des coûts qui montent plus vite que les prix, des remises, ou des dépenses "
        f"faites pour grandir. {_CHECK}",
        "Une charge exceptionnelle ou le rachat d'une activité moins rentable donnent le même "
        "constat.",
    ),
    AnomalyRule(
        "income_up_cash_down",
        "Le bénéfice monte, l'argent encaissé baisse",
        "operating_cash_flow_growth",
        MovesApart("net_income_growth", "operating_cash_flow_growth", Decimal("0.05")),
        _levels("0.10", "0.25", "0.50"),
        "Bénéfice en hausse d'au moins 5 % et trésorerie d'exploitation en baisse d'au moins 10 % "
        "(moyenne à partir de 25 %, forte à partir de 50 %).",
        "Peut indiquer des ventes pas encore payées, des stocks qui gonflent, ou un bénéfice tiré "
        f"d'éléments sans encaissement. {_CHECK}",
        "Un gros client qui paie quelques jours après la clôture suffit. Un an ne fait pas une "
        "tendance.",
    ),
    AnomalyRule(
        "debt_faster_than_ebitda",
        "La dette grandit plus vite que l'EBITDA",
        "debt_growth",
        GrowsFaster("debt_growth", "ebitda_growth", Decimal("0.5")),
        _POINTS_APART,
        "Dette en hausse, d'au moins 10 points de plus que l'EBITDA (moyenne à partir de 25, forte "
        "à partir de 50). Seulement si la dette dépasse six mois d'EBITDA.",
        "Est compatible avec un remboursement plus long qu'avant. Peut aussi financer un "
        f"investissement qui n'a pas encore rapporté. {_CHECK}",
        "Quand l'EBITDA passe en perte, la règle ne peut pas calculer d'écart : le constat est "
        "absent alors que la situation est pire.",
    ),
    AnomalyRule(
        "goodwill_faster_than_assets",
        "Le goodwill grandit bien plus vite que l'actif",
        "goodwill_growth",
        GrowsFaster("goodwill_growth", "assets_growth", _SMALL_SHARE),
        _POINTS_APART,
        "Goodwill en hausse, d'au moins 10 points de plus que l'actif (moyenne à partir de 25, "
        "forte à partir de 50). Seulement s'il pèse au moins 5 % de l'actif.",
        "Est compatible avec un ou plusieurs rachats de sociétés, payés plus que ce qu'elles "
        "possédaient. Une dépréciation future est possible si elles rapportent moins que prévu.",
        "Un goodwill qui monte ne veut pas dire que le rachat était mauvais.",
    ),
    AnomalyRule(
        "receivables_faster_than_revenue",
        "Les créances clients grandissent plus vite que les ventes",
        "receivables_growth",
        GrowsFaster("receivables_growth", "revenue_growth", _SMALL_SHARE),
        _POINTS_APART,
        "Créances en hausse, d'au moins 10 points de plus que les ventes (moyenne à partir de 25, "
        "forte à partir de 50). Seulement si elles pèsent au moins 5 % des ventes.",
        "Peut indiquer des clients qui paient plus tard, ou des ventes faites juste avant la "
        f"clôture. {_CHECK}",
        "Une société rachetée en fin d'année apporte toutes ses créances mais peu de ventes.",
    ),
    AnomalyRule(
        "inventory_faster_than_revenue",
        "Les stocks grandissent plus vite que les ventes",
        "inventory_growth",
        GrowsFaster("inventory_growth", "revenue_growth", _SMALL_SHARE),
        _POINTS_APART,
        "Stocks en hausse, d'au moins 10 points de plus que les ventes (moyenne à partir de 25, "
        "forte à partir de 50). Seulement s'ils pèsent au moins 5 % des ventes.",
        "Peut indiquer des produits qui se vendent moins bien que prévu, ou au contraire une "
        f"préparation à une forte demande. {_CHECK}",
        "La hausse du prix des matières premières gonfle les stocks sans qu'il y ait plus de "
        "marchandises.",
    ),
    AnomalyRule(
        "eps_differs_from_income",
        "Le bénéfice par action n'évolue pas comme le bénéfice",
        "eps_growth",
        Differs("eps_growth", "net_income_growth"),
        _levels("0.05", "0.15", "0.30"),
        "Au moins 5 points d'écart entre les deux croissances (moyen à partir de 15, fort à partir "
        "de 30).",
        "Est compatible avec un nombre d'actions qui a changé : rachats d'actions si le bénéfice "
        "par action va plus vite, création d'actions s'il va moins vite.",
        "Un bénéfice par action très petit est arrondi au centime : l'écart peut n'être qu'un "
        "arrondi.",
        kinds=FISCAL_YEARS,
    ),
    AnomalyRule(
        "negative_free_cash_flow",
        "La trésorerie libre est négative depuis plusieurs exercices",
        "free_cash_flow",
        KeepsBelow("free_cash_flow", Decimal(0)),
        _levels("2", "3", "5"),
        "Trésorerie libre négative deux exercices de suite (moyenne à partir de trois, forte à "
        "partir de cinq).",
        "La société dépense plus qu'elle n'encaisse. Elle devra sans doute puiser dans sa "
        "trésorerie, emprunter ou créer des actions si cela continue.",
        "Courant chez une jeune société ou pendant un grand chantier.",
        kinds=FISCAL_YEARS,
    ),
    AnomalyRule(
        "margin_keeps_falling",
        "La marge opérationnelle baisse depuis plusieurs trimestres",
        "operating_margin_change",
        KeepsBelow("operating_margin_change", Decimal("-0.005")),
        _levels("3", "4", "6"),
        "Marge inférieure d'au moins un demi-point à celle du même trimestre un an plus tôt, trois "
        "trimestres de suite (moyenne à partir de quatre, forte à partir de six).",
        "Peut indiquer une dégradation durable plutôt qu'un accident. Requiert un examen des "
        "causes données par la société.",
        "Le même trimestre exceptionnel de l'année d'avant peut servir de base trop haute.",
        kinds=QUARTERS,
    ),
)
