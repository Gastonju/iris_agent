"""Un nouveau tri, écrit avant de regarder ce qu'il aurait donné.

Le tri actuel ne regarde que les comptes et la chute de l'action. Celui-ci tient aussi compte de la
tendance du secteur et de l'accueil fait aux derniers résultats. Il a été écrit le 31 décembre 2026
et enregistré avant son premier essai. Rien ne s'y ajoute et aucun seuil n'y change après coup.

Ce qui était déjà connu ce jour-là, et qui rend l'essai moins sévère qu'il n'en a l'air :

- les résultats de `hypotheses.py` sur les mêmes années, donc ceux de la réaction aux résultats
  (S8), bonne jusqu'en 2020 et mauvaise depuis ;
- le nombre d'achats de quelques combinaisons, sans leurs gains. Le tri actuel, avec une bonne
  réaction en plus, n'en ferait que 33 en quatorze ans : trop peu pour être jugé. La chute de 30 %
  n'est donc plus demandée. S1 la contredisait déjà.

Ce qui n'est pas essayé, et pourquoi :

- **L'actualité du monde.** Les titres de presse gratuits commencent vers 2020 : une période sur
  deux seulement. Et la liste des évènements a été écrite en 2026, en connaissant la suite. La
  tendance du secteur en tient lieu : c'est ce que les investisseurs ont fait de ces nouvelles.
- **Les avis d'analystes.** Aucune source gratuite et autorisée ne les donne société par société.
  La réaction aux résultats en tient lieu en partie : une bonne surprise fait monter l'action.

Tout le reste suit les règles communes de `hypotheses.py` : mêmes sociétés, mêmes jours d'achat, un
an de garde, mêmes frais, même marge d'erreur. La condition pour réussir est plus dure. Il faut,
face aux seules sociétés pour lesquelles les mêmes chiffres sont connus le même jour :

1. au moins `FEWEST_PURCHASES` achats ;
2. une avance dont la marge d'erreur ne comprend pas zéro ;
3. une avance sur chacune des deux périodes ;
4. une avance qui reste quand on retire la meilleure année.

Réussir ne prouverait pas que le tri gagnera à l'avenir. Échouer suffit pour ne pas s'en servir.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from enum import StrEnum

# La tendance d'un secteur se mesure sur six mois, comme dans l'étude.
TREND_WINDOW = timedelta(days=183)
# Chiffres du code SIC : le métier le plus précis, ou le plus large s'il a trop peu de sociétés.
SECTOR_DIGITS = (3, 2)
FEWEST_NEIGHBOURS = 5


class Choice(StrEnum):
    """Ce qui est essayé. Il n'y en a que trois."""

    SECTOR_TREND = "S11"
    CONFIRMED_GROWTH = "R3"
    CONFIRMED = "R4"


CHOICES: Mapping[Choice, str] = {
    # Moskowitz et Grinblatt (1999). +0,64 point par mois gardé un an, t = 3,71 [Hou, Xue et Zhang,
    # 2017]. L'étude pèse les sociétés par leur taille ; ici, celle du milieu compte : un seul prix
    # faux ne change rien, et l'application mesure déjà ainsi la chute d'un secteur.
    Choice.SECTOR_TREND: (
        "Tendance du secteur : évolution sur six mois de l'action du milieu, parmi les autres "
        "sociétés du même métier. Meilleur cinquième."
    ),
    # Réaction aux résultats : +0,22 point par mois gardé un an, t = 2,84 [même étude]. La hausse
    # des ventes ne prédit rien (S2) : elle est là parce que le tri actuel cherche ces sociétés.
    Choice.CONFIRMED_GROWTH: (
        "Croissance confirmée : ventes +25 %, aucun des obstacles du tri actuel, et dans la "
        "meilleure moitié pour la tendance du secteur et pour la réaction aux résultats. L'action "
        "n'a pas besoin d'avoir chuté."
    ),
    Choice.CONFIRMED: (
        "Comptes solides confirmés : la même, sans demander que les ventes montent de 25 %. Dit si "
        "cette condition aide ou gêne."
    ),
}
