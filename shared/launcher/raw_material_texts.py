"""Ce qu'achète vraiment un produit de matières premières : le métal, des contrats, ou des sociétés.

Trois produits du même nom peuvent finir l'année loin les uns des autres. Le tableau des contrats
est un calcul sur des cas ronds, jamais une mesure : la page le dit.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout

from shared.i18n import tr
from shared.launcher.ideas_page import percent
from shared.launcher.trends_controls import ContractStudyItem
from shared.launcher.widgets import make_label
from shared.ui_theme.theme import Theme

RAW_MATERIAL = "raw_material"
# Sujet qui suit les sociétés qui vendent cette matière première.
PRODUCERS = {
    "oil": "energy",
    "gas": "energy",
    "european_gas": "energy",
    "gold": "gold_miners",
}


def vault_text() -> str:
    """Pour les produits qui détiennent le métal."""
    return tr(
        "Ces produits gardent le métal dans un coffre : ils suivent son prix, moins leurs frais. "
        "Il n'y a pas de contrat à renouveler."
    )


def switch_text() -> str:
    """Pour les produits qui suivent des contrats à terme."""
    return tr(
        "Un contrat à terme a une date de fin. Presque chaque mois, le produit vend celui qui "
        "finit et achète le suivant. Si le suivant coûte plus cher, il en achète un peu moins à "
        "chaque fois : il perd, même quand le prix ne bouge pas."
    )


def producers_text(topic: str) -> str:
    """Ce qui change quand on achète les sociétés.

    Args:
        topic: Nom du sujet qui les suit, vide s'il n'y en a pas.
    """
    text = tr(
        "Acheter les sociétés qui en vendent, c'est autre chose : leur action dépend aussi de "
        "leurs coûts, de leurs dettes et de toute la bourse."
    )
    return f"{text} {tr('Voir le sujet « {topic} ».').format(topic=topic)}" if topic else text


def build_contract_grid(theme: Theme, study: ContractStudyItem) -> QGridLayout:
    """Résultat du produit après un an : une ligne par écart, une colonne par évolution du prix.

    Args:
        theme: Thème actif.
        study: Les cas calculés.
    """
    grid = QGridLayout()
    grid.setHorizontalSpacing(24)
    grid.setVerticalSpacing(6)
    grid.setColumnStretch(0, 1)
    corner = tr("Résultat du produit après un an")
    grid.addWidget(make_label(corner, color=theme.slate_500, size=12), 0, 0)
    for column, change in enumerate(study.price_changes, 1):
        label = make_label(_price_title(change), color=theme.slate_500, size=12)
        grid.addWidget(label, 0, column, Qt.AlignmentFlag.AlignRight)
    for row, case in enumerate(study.cases, 1):
        grid.addWidget(make_label(_gap_title(case.gap), color=theme.slate_900, size=13), row, 0)
        for column, result in enumerate(case.results, 1):
            figure = percent(result, signed=True)
            label = make_label(figure, color=theme.slate_900, size=13, bold=True)
            grid.addWidget(label, row, column, Qt.AlignmentFlag.AlignRight)
    return grid


def study_text(study: ContractStudyItem) -> str:
    """Ce qui est compté dans ces cas, et ce qu'ils ne sont pas.

    Args:
        study: Les cas calculés.
    """
    counted = []
    if study.fee is not None:
        fee = percent(study.fee, decimals=2)
        counted.append(tr("{fee} de frais par an").format(fee=fee))
    if study.interest is not None:
        rate = percent(study.interest, decimals=1)
        counted.append(
            tr(
                "l'argent qui attend, placé à {rate} par an comme un prêt de trois mois à l'État"
            ).format(rate=rate)
        )
    texts = [tr("Cas imaginés et calculés par Iris, pas une prévision.")]
    if counted:
        texts.append(tr("Compté : {parts}.").format(parts=" ; ".join(counted)))
    texts.append(
        tr(
            "Iris n'a pas le vrai écart du jour : aucune source gratuite ne permet de redonner les "
            "prix à terme."
        )
    )
    return " ".join(texts)


def _price_title(change: float) -> str:
    if not change:
        return tr("Prix stable")
    return tr("Prix {change}").format(change=percent(change, signed=True))


def _gap_title(gap: float) -> str:
    if not gap:
        return tr("Le contrat suivant coûte autant")
    share = percent(abs(gap))
    return (
        tr("Le contrat suivant coûte {share} de plus, chaque mois").format(share=share)
        if gap > 0
        else tr("Le contrat suivant coûte {share} de moins, chaque mois").format(share=share)
    )
