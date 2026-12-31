"""Ce qui est essayé sur le passé, écrit avant de regarder le moindre résultat.

Les dix signaux, leur sens et les trois recettes ont été choisis le 29 décembre 2026, d'après des
études publiées ; la façon exacte de les mesurer, le 31 décembre. Seul le résultat du tri actuel
(R0) était déjà connu. Ce fichier a été enregistré avant le premier essai : l'historique du projet
le montre. Rien ne s'y ajoute, rien ne s'en retire et aucun seuil n'y change après coup, sinon
l'essai ne vaut plus rien : en cherchant assez, on trouve toujours une recette qui aurait marché.

Règles communes :

- Sociétés comparées : celles que le tri sait lire ce jour-là, sans les banques, les assureurs ni
  les foncières, qu'il écarte toujours et que l'étude de référence laisse aussi de côté.
- Achat : le lendemain du tri, gardé un an, au plus un par société et par an. Une société disparue
  compte avec son dernier cours.
- Groupe d'un signal : le meilleur cinquième des sociétés du mois. À égalité, le rang du milieu.
- Repère : ce qu'ont rapporté en moyenne toutes les sociétés comparées, achetées le même jour. Les
  frais sont les mêmes des deux côtés. Un fonds ne vient qu'en second : la plupart des actions font
  moins bien que l'indice, donc perdre contre lui ne dit rien d'un signal.
- Marge d'erreur : en tirant des années entières au sort, comme pour le tri actuel.

Un signal est gardé si trois conditions sont vraies : il est publié et une étude indépendante l'a
retrouvé, il est en avance sur les sociétés prises au hasard, et il l'est sur les deux périodes. Un
signal sans aucun effet passe les deux dernières une fois sur quatre : le passé sert à dire non,
jamais à prouver.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

BEST_FIFTH = 0.2
BEST_HALF = 0.5
# Années d'achat, comprises.
PERIODS = ((2012, 2018), (2019, 2025))
# En dessous, une recette n'est pas jugée.
FEWEST_PURCHASES = 100

_REPLICATION = "Hou, Xue et Zhang, « Replicating Anomalies » (2017)"


class Signal(StrEnum):
    """Un critère mesuré sur chaque société, chaque mois."""

    NEAR_HIGH = "S1"
    SALES_GROWTH = "S2"
    CASH_YIELD = "S3"
    GROSS_PROFIT = "S4"
    ACCRUALS = "S5"
    ASSETS_GROWTH = "S6"
    NEW_SHARES = "S7"
    RESULTS_REACTION = "S8"
    INSIDER_PURCHASE = "S9"
    PIOTROSKI = "S10"


class Better(StrEnum):
    """Côté qui devrait rapporter le plus."""

    HIGH = "haut"
    LOW = "bas"
    YES = "oui"


@dataclass(frozen=True)
class Hypothesis:
    """Un signal, et ce qu'on en attend.

    Attributes:
        signal: Le signal.
        title: Son nom en clair.
        measure: Ce qui est calculé, avec ce qui était connu ce jour-là.
        better: Le côté acheté.
        is_replicated: Vrai si une étude indépendante l'a retrouvé.
        evidence: Écart publié entre les extrêmes, en points par mois.
    """

    signal: Signal
    title: str
    measure: str
    better: Better
    is_replicated: bool
    evidence: str


HYPOTHESES = (
    Hypothesis(
        Signal.NEAR_HIGH,
        "Cours / plus haut d'un an",
        "Dernier cours / plus haut des douze derniers mois, divisions d'actions corrigées.",
        Better.HIGH,
        True,
        "George et Hwang (2004). +0,57 gardé six mois, t = 2,02 ; un an, t = 1,88 seulement "
        f"[{_REPLICATION}]. Contredit la règle « -30 % » du tri.",
    ),
    Hypothesis(
        Signal.SALES_GROWTH,
        "Hausse des ventes sur un an",
        "Ventes du dernier trimestre / celles du même trimestre un an plus tôt - 1.",
        # Aucun effet n'est attendu. Le côté essayé est celui que le tri actuel recherche.
        Better.HIGH,
        False,
        f"-0,01, t = -0,08 : ne prédit rien [{_REPLICATION}]. Contredit la règle « +25 % » du tri.",
    ),
    Hypothesis(
        Signal.CASH_YIELD,
        "Cash d'exploitation / capitalisation",
        "Trésorerie d'exploitation de douze mois / valeur en bourse du jour.",
        Better.HIGH,
        True,
        f"+0,77, t = 3,50 [{_REPLICATION}].",
    ),
    Hypothesis(
        Signal.GROSS_PROFIT,
        "Marge brute / actif",
        "Ventes moins coût des ventes, sur douze mois / total de l'actif.",
        Better.HIGH,
        True,
        f"Novy-Marx (2013). +0,38, t = 2,62 [{_REPLICATION}].",
    ),
    Hypothesis(
        Signal.ACCRUALS,
        "Bénéfice pas encaissé",
        "(Bénéfice - trésorerie d'exploitation) de douze mois / actif moyen.",
        Better.LOW,
        True,
        f"Sloan (1996). -0,27, t = -2,13 [{_REPLICATION}].",
    ),
    Hypothesis(
        Signal.ASSETS_GROWTH,
        "Hausse de l'actif",
        "Total de l'actif / celui d'un an plus tôt - 1.",
        Better.LOW,
        True,
        f"Cooper, Gulen et Schill (2008). -0,46, t = -2,92 [{_REPLICATION}].",
    ),
    Hypothesis(
        Signal.NEW_SHARES,
        "Actions créées sur un an",
        "Nombre moyen d'actions / celui d'un an plus tôt - 1, divisions d'actions corrigées. "
        "Inconnu si plus d'un cinquième des actions a disparu : c'est alors un regroupement.",
        Better.LOW,
        True,
        f"Pontiff et Woodgate (2008). -0,66, t = -4,45 [{_REPLICATION}].",
    ),
    Hypothesis(
        Signal.RESULTS_REACTION,
        "Réaction à trois jours aux derniers résultats",
        "Évolution de l'action de deux jours avant l'annonce au lendemain, moins celle d'un fonds "
        "S&P 500. Annonce : dernier 8-K, rubrique 2.02, de moins de six mois.",
        Better.HIGH,
        True,
        f"Chan, Jegadeesh et Lakonishok (1996). +0,30 gardé six mois, t = 3,24 [{_REPLICATION}].",
    ),
    Hypothesis(
        Signal.INSIDER_PURCHASE,
        "Achat d'un dirigeant, hors habitude",
        "Achat en bourse d'au moins 10 000 dollars, déclaré depuis un mois, par une personne qui "
        "n'a pas acheté ce même mois de l'année les trois années d'avant.",
        Better.YES,
        False,
        "+0,82 [Cohen, Malloy et Pomorski (2012)]. Pas retrouvé par une étude indépendante ici.",
    ),
    Hypothesis(
        Signal.PIOTROSKI,
        "Score de Piotroski, en neuf points",
        "Neuf questions sur le dernier trimestre, face au même un an plus tôt : bénéfice, "
        "trésorerie d'exploitation, bénéfice en hausse, encaissé, dette, liquidité, actions, "
        "marge brute, rotation de l'actif. Un point n'est donné que s'il est prouvé. Le score est "
        "inconnu si une réponse manque, sauf la dette : sans aucune ligne de dette, pas de point.",
        Better.HIGH,
        True,
        f"+0,53 gardé six mois, t = 2,52 pour le score trimestriel [{_REPLICATION}]. Le score "
        "annuel d'origine (Piotroski, 2000) ne s'y retrouve pas : +0,29, t = 1,06.",
    ),
)


class Recipe(StrEnum):
    """Une façon de choisir des sociétés. Il n'y en a que trois."""

    TODAY = "R0"
    SOLID = "R1"
    GUARDED = "R2"


RECIPES = {
    Recipe.TODAY: "Le tri actuel : ventes +25 %, action -30 %, aucune raison visible.",
    Recipe.SOLID: (
        "Solide à prix raisonnable : meilleur cinquième pour la moyenne des rangs de S3, S4 et S7, "
        "sans condition de chute ni de croissance."
    ),
    Recipe.GUARDED: (
        "Chute avec garde-fous : le tri actuel, et dans la meilleure moitié de S3 et de S4."
    ),
}
# Pour une recette, « publié et retrouvé » porte sur ce qu'elle ajoute au hasard ou au tri actuel :
# S3, S4 et S7 le sont. Le tri actuel ne l'est pas : S1 et S2 contredisent ses deux règles.
REPLICATED_RECIPES = frozenset({Recipe.SOLID, Recipe.GUARDED})
