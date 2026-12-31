# « Sociétés à étudier » : ce que le passé dit du tri, et de dix autres signaux

Essai fait le 31 décembre 2026, avec `python -m scripts.check_ideas DOSSIER --signals`. Toutes les
lignes sont ici, y compris celles qui échouent.

**En bref**

- **Le tri actuel perd.** Sur 104 sociétés américaines trouvées de 2012 à 2025, un an après : 16
  points de moins qu'un fonds S&P 500, et 14 points de moins que des sociétés prises au hasard le
  même mois. L'application le dit avant la première société.
- **Huit signaux sur dix ont été mesurés.** Un signal est un chiffre qui devrait aider à choisir.
  Trois passent le filtre : une action près de son plus haut d'un an (S1), peu d'actions créées (S7)
  et le score de Piotroski (S10). Deux attendent des fichiers (S8 et S9).
- **Une recette sur trois passe** : « Solide à prix raisonnable » (R1). Le tri actuel (R0) échoue, et
  « Chute avec garde-fous » (R2) trouve trop peu de sociétés pour être jugée.
- **Passer le filtre ne prouve rien.** Il sert à écarter. L'avance de R1 vient pour plus de moitié
  d'une seule année, 2020, et la marge d'erreur de S1 comprend zéro.
- **Le tri de l'application ne suit aucun de ces résultats.** Une seule règle y a changé : la
  croissance achetée (partie 2).

## 1. Les règles, écrites avant les résultats

Les dix signaux, leur sens, les trois recettes et la façon de les juger sont dans
[`hypotheses.py`](../scripts/check_ideas/hypotheses.py), enregistré (`619e53c`) avant le premier
essai. Rien n'y a été ajouté, retiré ou réglé depuis. Seul le résultat du tri actuel était déjà
connu.

- **Sociétés comparées** : toutes celles dont Iris sait lire les comptes ce jour-là, disparues
  comprises, sans les banques, les assureurs ni les foncières.
- **Achat** : le lendemain du tri, gardé un an, au plus un par société et par an, avec 0,5 % de
  frais. Seuls comptent les chiffres publiés ce jour-là.
- **Groupe d'un signal** : le meilleur cinquième des sociétés du mois.
- **Repère** : ce qu'ont rapporté en moyenne toutes les sociétés comparées, achetées le même jour. Le
  fonds S&P 500 vient en second : la plupart des actions font moins bien que lui.
- **Marge d'erreur** : neuf chances sur dix, en tirant des années entières au sort.

Un signal ou une recette est gardé si trois conditions sont réunies :

1. il est publié, et une étude indépendante l'a retrouvé ;
2. il est en avance sur les sociétés prises au hasard, frais compris ;
3. il l'est de 2012 à 2018 **et** de 2019 à 2025.

Un signal sans aucun effet passe les deux dernières une fois sur quatre. La première est donc
obligatoire.

## 2. Le tri actuel, avant et après la correction

Une société rachetée pendant le trimestre d'il y a un an n'avait mis qu'une partie de ses ventes dans
ce trimestre-là : la hausse paraissait gagnée alors qu'elle était achetée. Iris compare maintenant
aussi avec le bilan qui ouvre ce trimestre. Le tri ne peut qu'écarter plus de sociétés, jamais moins.

Un an après, face au S&P 500 :

| Groupe | Achats | Gain moyen | Gain du milieu | Avance en points (marge) | Devant | Moitié perdue |
|---|---|---|---|---|---|---|
| Idées, avant la correction | 106 | −2,3 % | −12,5 % | −15,5 (−25,8 à −4,7) | 34 % | 22 % |
| **Idées, après** | **104** | **−2,7 %** | **−12,5 %** | **−15,6 (−25,6 à −5,2)** | **34 %** | **22 %** |
| Ventes en hausse et action en chute, avant les contrôles | 1 935 | +3,6 % | −12,2 % | −6,4 (−14,3 à +5,5) | 35 % | 25 % |
| Action en chute | 5 843 | +10,8 % | −4,1 % | −2,5 (−13,7 à +12,3) | 38 % | 20 % |
| Ventes en hausse, au hasard | 904 | +4,4 % | −1,8 % | −5,9 (−10,4 à −0,2) | 38 % | 14 % |
| Toutes, au hasard | 3 295 | +8,2 % | +3,9 % | −3,9 (−8,7 à +1,7) | 40 % | 10 % |

La correction ne change que la première ligne, et presque pas son résultat : elle rend le tri plus
juste, pas meilleur. Face à un fonds Monde, dont il manque plus de cours, les idées sont à
−10,3 points (−22,1 à +2,4) sur 83 achats.

Parmi les actions en chute (−2,5), demander en plus des ventes en hausse coûte 4 points, et les
contrôles 9 de plus. Les marges d'erreur se recouvrent : c'est un constat, pas une preuve.

## 3. Les dix signaux et les trois recettes

Avance en points, un an après, sur des sociétés prises au hasard le même mois. Entre parenthèses, la
marge d'erreur, puis le nombre d'achats de chaque période.

| | | Achats | Avance (marge) | 2012-2018 | 2019-2025 | Devant | Face au S&P 500 | Connu | Gardé |
|---|---|---|---|---|---|---|---|---|---|
| S1 | Cours / plus haut d'un an | 7 331 | +1,2 (−1,6 à +3,6) | +1,0 (5 022) | +1,6 (2 309) | 47 % | −0,4 | 99 % | **oui** |
| S2 | Hausse des ventes sur un an | 4 501 | −0,6 (−3,1 à +2,1) | −1,0 (2 978) | +0,2 (1 523) | 42 % | −2,0 | 100 % | non |
| S3 | Cash d'exploitation / capitalisation | 2 161 | +3,0 (−5,6 à +14,6) | −4,1 (1 218) | +12,3 (943) | 45 % | +2,6 | 44 % | non |
| S4 | Marge brute / actif | 1 858 | +0,2 (−4,4 à +5,8) | −0,8 (1 241) | +2,3 (617) | 43 % | −0,9 | 50 % | non |
| S5 | Bénéfice pas encaissé (le moins) | 2 330 | +2,1 (−1,9 à +8,0) | −0,7 (1 260) | +5,4 (1 070) | 43 % | +1,8 | 49 % | non |
| S6 | Hausse de l'actif (la plus faible) | 4 473 | +1,2 (−2,5 à +5,9) | −0,2 (2 911) | +4,0 (1 562) | 44 % | +0,4 | 96 % | non |
| S7 | Actions créées sur un an (le moins) | 3 651 | +1,8 (+0,2 à +3,4) | +1,6 (2 306) | +2,2 (1 345) | 51 % | −0,1 | 92 % | **oui** |
| S8 | Réaction à trois jours aux derniers résultats | pas mesuré | | | | | | | |
| S9 | Achat d'un dirigeant, hors habitude | pas mesuré | | | | | | | |
| S10 | Score de Piotroski, en neuf points | 2 005 | +5,0 (+3,1 à +6,9) | +3,3 (1 174) | +7,5 (831) | 50 % | +3,2 | 33 % | **oui** |
| R0 | Le tri actuel | 104 | −14,4 (−23,0 à −6,3) | −21,2 (51) | −7,9 (53) | 36 % | −15,6 | 100 % | non |
| R1 | Solide à prix raisonnable | 1 159 | +5,8 (+0,1 à +12,7) | +2,0 (645) | +10,5 (514) | 48 % | +4,0 | 24 % | **oui** |
| R2 | Chute avec garde-fous | 8 | −10,1 (−37,2 à +11,0) | +56,9 (1) | −19,7 (7) | 25 % | −5,5 | 25 % | pas jugé |

- **Devant** : part des achats qui ont fait mieux que la moyenne des sociétés prises au hasard.
- **Connu** : part des sociétés pour lesquelles le signal se calcule.
- **R1** : meilleur cinquième pour la moyenne des rangs de S3, S4 et S7. **R2** : le tri actuel, et
  dans la meilleure moitié de S3 et de S4. Il fallait 100 achats pour juger une recette.
- **S8** demande la date de chaque annonce de résultats (`submissions.zip` de la SEC, 1,6 Go).
  **S9** demande les achats de dirigeants trimestre par trimestre (68 fichiers de la SEC, 0,75 Go
  environ). Même s'il réussit, S9 ne pourra qu'être affiché : l'étude indépendante ne l'a pas repris.

## 4. Année par année

Avance en points sur des sociétés prises au hasard, par année d'achat.

| | 2012 | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | −2,2 | +1,7 | +2,9 | +1,5 | −1,1 | +1,8 | +3,1 | +12,8 | −23,7 | +6,2 | +4,8 | +7,7 | +2,4 | +0,9 |
| S2 | +1,8 | −4,1 | −2,2 | −4,0 | +1,6 | +3,7 | −2,4 | +17,3 | −17,6 | −2,7 | −5,0 | +2,4 | +11,4 | +22,6 |
| S3 | +3,6 | −0,1 | −6,6 | −8,2 | −1,6 | −4,5 | −19,4 | −37,2 | +72,8 | +15,1 | +2,1 | −0,4 | −6,6 | −10,7 |
| S4 | +1,3 | −7,2 | +1,5 | −0,6 | −9,7 | +12,0 | +0,7 | +15,8 | +45,5 | −18,2 | −0,7 | −4,2 | −14,0 | −31,0 |
| S5 | −1,4 | +1,4 | −3,5 | −2,3 | +9,1 | −3,9 | −4,5 | −0,2 | +38,7 | +3,7 | −5,0 | −2,4 | −1,2 | +2,5 |
| S6 | +1,7 | +2,2 | −3,3 | −3,2 | +7,4 | −2,4 | −4,6 | −14,9 | +36,4 | +13,9 | −3,3 | −3,4 | −7,4 | −4,8 |
| S7 | +2,9 | +1,8 | +2,8 | +2,0 | −1,0 | −0,8 | +1,8 | +0,1 | −5,3 | +12,4 | +5,0 | +1,9 | −2,0 | −8,8 |
| S10 | +0,1 | +6,0 | +2,2 | +5,9 | +2,4 | −2,3 | +6,5 | +10,6 | +13,1 | +3,0 | +9,5 | +7,3 | −10,7 | +9,0 |
| R0 | −36,1 | +14,0 | −7,7 | −22,1 | −1,0 | −11,2 | −33,7 | −76,9 | −20,3 | +0,3 | +6,8 | −6,5 | −44,7 | −22,9 |
| R1 | +7,0 | −3,6 | +3,6 | +5,8 | −5,8 | +2,1 | +0,3 | +2,2 | +51,8 | −2,0 | +5,2 | +14,4 | −11,1 | −24,1 |
| R2 |  | +56,9 |  |  |  |  |  |  | +4,3 | −40,5 | −41,6 | −34,2 |  |  |

R0 et R2 reposent sur très peu d'achats : un seul en 2019 pour R0, par exemple.

2020 est à part : après le krach de mars, plusieurs actions très bon marché ont été multipliées par
dix ou plus en un an. Voici ce qui reste sans cette année. C'est un calcul fait après coup, qui ne
change donc rien à la colonne « Gardé ».

| | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S10 | R0 | R1 |
|---|---|---|---|---|---|---|---|---|---|---|
| Avec 2020 | +1,2 | −0,6 | +3,0 | +0,2 | +2,1 | +1,2 | +1,8 | +5,0 | −14,4 | +5,8 |
| Sans 2020 | +2,5 | +0,4 | −3,0 | −2,2 | −0,9 | −0,9 | +2,2 | +4,4 | −13,8 | +2,3 |
| Années devant | 11/14 | 7/14 | 4/14 | 6/14 | 5/14 | 5/14 | 9/14 | 12/14 | 3/14 | 9/14 |

## 5. Ce qu'on peut en dire, et ce qu'on ne peut pas

- **Rien ici ne soutient les deux règles de base du tri actuel.** Il demande une chute de 30 %, alors
  que les actions près de leur plus haut ont fait un peu mieux (S1). Il demande des ventes en forte
  hausse, qui n'ont rien rapporté de plus (S2). Les études publiées le disaient déjà.
- **Une partie de l'avance vient des comptes, pas du signal.** Les sociétés dont Iris lit les
  comptes en entier font déjà mieux que les autres : +1,9 point pour celles qui ont un score de
  Piotroski, +1,6 pour celles que R1 peut juger. Il reste donc environ 3 points au score, et 4 à
  R1. Sans 2020, l'avance de R1 tombe à 2,3 points, cette part comprise.
- **La moyenne est tirée par quelques très gros gains.** Au mieux, un achat sur deux a fait
  mieux que la moyenne des autres sociétés. Une liste de dix peut donc faire bien pire.
- **Le hasard aurait pu en garder autant.** Sept des signaux mesurés étaient déjà retrouvés ailleurs,
  et trois sont gardés. Si aucun n'avait d'effet, on en garderait trois ou plus une fois sur quatre
  environ. Ce qui les soutient, ce sont surtout les études.

Limites de la mesure :

- Tout est gardé un an. Les études de S1, S8 et S10 parlent de six mois.
- Les dividendes ne sont comptés ni pour les sociétés, ni pour le fonds. Cela désavantage les
  sociétés qui en versent beaucoup.
- Sociétés américaines seulement. Le tri de l'application regarde aussi ailleurs.
- S3, S4, S5, S10 et R1 ne jugent qu'entre un quart et la moitié des sociétés : Iris laisse de côté
  un chiffre dès qu'il a un doute, comme dans l'application.
- Le score de Piotroski est ici sa version trimestrielle. La version annuelle d'origine ne se
  retrouve pas dans l'étude indépendante.
- Les prix viennent des titres non livrés publiés par la SEC : presque tous les jours, mais pas tous.
- Pour R0, les annonces de résultats et les autres déclarations d'alors n'ont pas pu être relues.

Étude indépendante : Hou, Xue et Zhang, « Replicating Anomalies »,
[version de 2017](https://conference.nber.org/conf_papers/f102921/f102921.pdf). Les références de
chaque signal et l'effet publié sont dans
[`hypotheses.py`](../scripts/check_ideas/hypotheses.py).

## 6. Refaire l'essai

Dans un même dossier, avec les fichiers gratuits de la SEC :

- `companyfacts.zip` : les comptes de toutes les sociétés ;
- `ftd/` : ses fichiers de titres non livrés, depuis 2011 ;
- `sub/` : le `sub.txt` de chaque trimestre depuis 2010, renommé.

```bash
python -m scripts.check_ideas DOSSIER --signals --workers 3
```

Un quart d'heure environ. Sans `--signals`, seuls les cinq groupes de la partie 2 sont refaits. Rien
n'est téléchargé, rien n'est publié.

Iris n'est pas un conseiller financier. Ces résultats portent sur le passé et ne disent pas ce que
fera une action.
