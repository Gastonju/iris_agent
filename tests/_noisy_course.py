"""Cours de statistiques inventé, plein de ce qui n'est pas à apprendre : les noms sont fictifs.

Sert aux tests, et à `scripts/check_tutor_quality.py` pour juger la vraie IA.
"""

from __future__ import annotations

# Mots de l'habillage du cours : aucun ne doit arriver dans une fiche, une carte ou une question.
DRESSING = (
    "Delorme",
    "Valmont",
    "2025-2026",
    "Moodle",
    "Karl Marchand",
    "Éditions du Phare",
    "Gosset",
    "1908",
    "Guinness",
)

_FOOTER = "Université de Valmont — Statistique inférentielle"

_BODIES = (
    """Statistique inférentielle
Chapitre 4 : les tests d'hypothèses
Prof. Claire Delorme
claire.delorme@valmont.example
Année 2025-2026, semestre 1""",
    """Organisation du cours
Le devoir 2 est à rendre sur Moodle avant le 14 novembre.
Contrôle continu : 40 %, examen final : 60 %.
Lecture conseillée : Karl Marchand, Statistique pour tous, Éditions du Phare, 2011.""",
    """Un peu d'histoire
Le test t a été publié en 1908 par William Gosset, chimiste à la brasserie Guinness de Dublin.
Son employeur lui interdisait de publier sous son nom : il a signé « Student ».
Les tests d'hypothèses ont ensuite été développés par Fisher, puis par Neyman et Pearson.""",
    """Le principe d'un test
Un test d'hypothèse sert à décider, à partir d'un échantillon, si une affirmation sur la
population est crédible.
L'hypothèse nulle H0 est l'affirmation que l'on garde tant que les données ne la contredisent pas.
L'hypothèse alternative H1 est ce que l'on conclut si l'on rejette H0.
Ne pas rejeter H0 ne prouve pas que H0 est vraie : les données manquent peut-être.""",
    """Les deux erreurs possibles
L'erreur de première espèce consiste à rejeter H0 alors qu'elle est vraie. Sa probabilité
maximale est le niveau alpha, choisi avant de regarder les données.
L'erreur de seconde espèce consiste à garder H0 alors qu'elle est fausse. Sa probabilité est bêta.
La puissance du test vaut 1 - bêta : c'est la probabilité de détecter un effet qui existe.
À taille d'échantillon fixée, diminuer alpha augmente bêta. Seul un échantillon plus grand permet
de réduire les deux à la fois.""",
    """La valeur p
La valeur p est la probabilité, si H0 est vraie, d'obtenir un résultat au moins aussi extrême que
celui observé.
On rejette H0 quand la valeur p est inférieure ou égale à alpha.
La valeur p n'est pas la probabilité que H0 soit vraie.
Source : Claire Delorme, enquête auprès de 212 étudiants, 2019""",
    """Le test t pour une moyenne
On l'utilise pour comparer la moyenne d'une population à une valeur de référence quand l'écart-type
de la population est inconnu.
Statistique du test : t = (moyenne observée - valeur de référence) / (s / racine de n), où s est
l'écart-type de l'échantillon et n sa taille.
Conditions : observations indépendantes, et population proche d'une loi normale ou n assez grand.
Exemple 3 : 25 paquets de café pèsent en moyenne 248 g pour 250 g annoncés, avec s = 5 g. On
obtient t = -2. La valeur critique est 2,064 : on ne rejette pas H0 au niveau de 5 %.""",
    """Références
K. Marchand (2011), Statistique pour tous, Éditions du Phare.
W. Gosset (1908), The probable error of a mean, Biometrika.
https://www.valmont.example/stat/chapitre4""",
)

PAGES = tuple(
    f"{body}\n{_FOOTER}\n{number} / {len(_BODIES)}" for number, body in enumerate(_BODIES, start=1)
)
