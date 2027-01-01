# « Sociétés à étudier » : ce que le passé dit du tri, et de dix autres signaux

Essai fait le 31 décembre 2026, avec `python -m scripts.check_ideas DOSSIER --signals`. Toutes les
lignes sont ici, y compris celles qui échouent.

**En bref**

- **Le tri actuel perd.** Un an après, ses 104 achats de 2012 à 2025 (97 sociétés américaines) ont
  fait 16 points de moins qu'un fonds S&P 500, et 14 points de moins que des sociétés prises au
  hasard le même mois. L'application le dit avant la première société.
- **Les dix signaux ont été mesurés.** Un signal est un chiffre qui devrait aider à choisir. Quatre
  passent le filtre écrit d'avance : une action près de son plus haut d'un an (S1), peu d'actions
  créées (S7), une bonne réaction de l'action aux derniers résultats (S8) et le score de Piotroski
  (S10). Une recette sur trois le passe aussi : « Solide à prix raisonnable » (R1).
- **Leur avance est souvent bien plus petite qu'elle n'en a l'air.** Les sociétés dont Iris lit tous
  les comptes ont fait mieux que les autres, sans aucun signal. Comparés à celles-là seulement, S1,
  S7, S10 et R1 gardent entre 1 et 2 points, et leur marge d'erreur comprend zéro. R1 perd alors sur
  2012-2018. L'avance de S10 tient à un seul achat, GameStop.
- **S8 a la plus grande avance à armes égales, mais elle s'est arrêtée en 2020.** Il garde presque 4
  points, et sa marge d'erreur ne comprend pas zéro. Depuis 2021, il est pourtant derrière : −3,0
  points, ou −0,8 à armes égales. Il n'est connu que pour 42 % des sociétés, et sans ses cinq plus
  gros gains sur 3 412 achats, il lui reste moins d'un point.
- **Rien ici ne prouve donc qu'un autre tri ferait mieux.** Celui de l'application ne suit aucun de
  ces résultats. Une seule règle y a changé : la croissance achetée (partie 2).

## 1. Les règles, écrites avant les résultats

Les dix signaux, leur sens, les trois recettes et la façon de les juger sont dans
[`hypotheses.py`](../scripts/check_ideas/hypotheses.py), enregistré (`619e53c`) avant le premier
essai. Rien n'y a été ajouté, retiré ou réglé depuis. Seul le résultat du tri actuel était déjà
connu.

- **Sociétés comparées** : celles que le tri sait juger ce jour-là, disparues comprises, sans les
  banques, les assureurs ni les foncières. Il lui faut des comptes récents et lisibles, 100 millions
  de dollars de ventes par an et 60 cours en six mois.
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
obligatoire. Une recette doit aussi avoir au moins 100 achats.

**Ce qui a changé après une première lecture des résultats**, à cause de la relecture :

- Quand elle ne connaît pas un prix, la SEC écrit parfois 0,01 ou 1,00 dollar. Ces prix sont
  maintenant écartés : ils faisaient perdre 100 % à une société, ou gagner 19 000 % à une autre.
- La comparaison « à armes égales » de la partie 3 a été ajoutée. Elle ne décide de rien.
- S8 et S9 ont été mesurés après les autres, quand leurs fichiers ont été téléchargés. Leur
  définition n'a pas bougé, et leur code a été enregistré (`a9b79b4`) avant leur premier résultat.
- S8 a ensuite été corrigé (`dc7752d`). Les jours autour de l'annonce étaient comptés sur les prix du
  fonds S&P 500, qui manquent un jour sur seize : la fenêtre glissait parfois. Ils le sont maintenant
  sur le vrai calendrier de la Bourse. Son avance est passée de 3,3 à 3,9 points.

Aucune ligne n'est passée de « gardé » à « écarté », ni l'inverse. L'avance la plus touchée, celle de
S3, est passée de 3,0 à 3,6 points.

## 2. Le tri actuel, avant et après la correction

Une société rachetée pendant le trimestre d'il y a un an n'avait mis qu'une partie de ses ventes dans
ce trimestre-là : la hausse paraissait gagnée alors qu'elle était achetée. Iris compare maintenant
aussi avec le bilan qui ouvre ce trimestre, s'il est connu. La règle ne peut qu'écarter plus de
sociétés, jamais moins. Elle ne concerne que les sociétés américaines.

Un an après, face au S&P 500 :

| Groupe | Achats | Gain moyen | Gain du milieu | Avance en points (marge) | Devant | Moitié perdue |
|---|---|---|---|---|---|---|
| Idées, avant la correction | 106 | −2,3 % | −12,5 % | −15,5 (−25,8 à −4,7) | 34 % | 22 % |
| **Idées, après** | **104** | **−2,7 %** | **−12,5 %** | **−15,6 (−25,6 à −5,2)** | **34 %** | **22 %** |
| Ventes en hausse et action en chute, avant les contrôles | 1 937 | +3,8 % | −12,2 % | −6,2 (−14,2 à +5,8) | 36 % | 25 % |
| Action en chute | 5 845 | +11,1 % | −3,9 % | −2,2 (−13,6 à +12,6) | 38 % | 20 % |
| Ventes en hausse, au hasard | 906 | +4,4 % | −1,8 % | −5,8 (−10,3 à −0,2) | 38 % | 14 % |
| Toutes, au hasard | 3 299 | +8,2 % | +3,8 % | −3,9 (−8,7 à +1,7) | 40 % | 10 % |

La correction change à peine le résultat : elle rend le tri plus juste, pas meilleur. Face à un fonds
Monde, dont il manque plus de cours, les idées sont à −10,3 points (−22,1 à +2,4) sur 83 achats.

Un an après, 48 des 104 achats du tri ont gagné de l'argent, frais d'un demi-point compris : 46 %,
contre 55 % des 3 299 achats au hasard. Ce sont les deux grands chiffres de la page « Sociétés à
étudier ». Les 104 achats portent sur 97 sociétés, certaines trouvées deux fois. Ils n'ont pas lieu
les mêmes mois que les achats au hasard ; aux mêmes mois, le hasard donne 53 %. Cet écart de 7 points
a une marge de −16 à +2 : il peut venir de la chance, et la page l'écrit sous les deux chiffres. Le
retard sur le fonds, lui, reste un retard d'un bout à l'autre de sa marge. Ces parts ont été calculées
à part, sur les mêmes achats : la commande ne les affiche pas.

Parmi les actions en chute (−2,2), demander en plus des ventes en hausse coûte 4 points, et les
contrôles 9 de plus. Les marges d'erreur se recouvrent : c'est un constat, pas une preuve.

## 3. Les dix signaux et les trois recettes

Avance en points, un an après, sur des sociétés prises au hasard le même mois. Entre parenthèses, la
marge d'erreur, puis le nombre d'achats de chaque période.

| | | Achats | Avance (marge) | 2012-2018 | 2019-2025 | Devant | Face au S&P 500 | Gardé |
|---|---|---|---|---|---|---|---|---|
| S1 | Cours / plus haut d'un an | 7 359 | +1,3 (−1,6 à +3,7) | +1,1 (5 039) | +1,7 (2 320) | 47 % | −0,3 | **oui** |
| S2 | Hausse des ventes sur un an | 4 502 | −0,4 (−2,9 à +2,3) | −0,8 (2 978) | +0,4 (1 524) | 42 % | −1,7 | non |
| S3 | Cash d'exploitation / capitalisation | 2 164 | +3,6 (−5,1 à +15,2) | −3,5 (1 221) | +12,8 (943) | 45 % | +3,1 | non |
| S4 | Marge brute / actif | 1 858 | +0,2 (−4,4 à +5,8) | −1,0 (1 241) | +2,5 (617) | 43 % | −0,9 | non |
| S5 | Bénéfice pas encaissé (le moins) | 2 333 | +2,5 (−1,6 à +8,4) | −0,3 (1 263) | +5,8 (1 070) | 43 % | +2,3 | non |
| S6 | Hausse de l'actif (la plus faible) | 4 477 | +1,5 (−2,3 à +6,2) | −0,0 (2 915) | +4,3 (1 562) | 44 % | +0,7 | non |
| S7 | Actions créées sur un an (le moins) | 3 657 | +1,9 (+0,3 à +3,4) | +1,5 (2 310) | +2,6 (1 347) | 51 % | −0,1 | **oui** |
| S8 | Réaction à trois jours aux derniers résultats | 3 412 | +3,9 (+1,0 à +7,7) | +3,7 (2 448) | +4,2 (964) | 46 % | +2,8 | **oui** |
| S9 | Achat d'un dirigeant, hors habitude | 4 198 | −0,6 (−2,5 à +1,5) | −0,1 (2 856) | −1,7 (1 342) | 44 % | −2,0 | non |
| S10 | Score de Piotroski, en neuf points | 2 005 | +5,2 (+3,4 à +7,2) | +3,3 (1 174) | +7,9 (831) | 50 % | +3,4 | **oui** |
| R0 | Le tri actuel | 104 | −14,3 (−22,9 à −6,2) | −21,0 (51) | −8,0 (53) | 36 % | −15,6 | non |
| R1 | Solide à prix raisonnable | 1 159 | +5,8 (+0,2 à +12,6) | +1,8 (645) | +10,8 (514) | 48 % | +4,0 | **oui** |
| R2 | Chute avec garde-fous | 8 | −10,3 (−37,2 à +10,6) | +56,9 (1) | −19,9 (7) | 25 % | −5,5 | pas jugé |

- **Devant** : part des achats qui ont fait mieux que la moyenne des sociétés prises au hasard. Une
  société quelconque n'y arrive que 44 % du temps, car quelques gros gains tirent cette moyenne.
- **R1** : meilleur cinquième pour la moyenne des rangs de S3, S4 et S7. **R2** : le tri actuel, et
  dans la meilleure moitié de S3 et de S4.
- **S8** : l'annonce de résultats est lue le jour de son dépôt à la SEC. Il faut le prix de l'action et
  celui du fonds S&P 500 deux jours de bourse avant, et le lendemain. S'il en manque un, S8 est
  inconnu : aucun prix voisin ne le remplace. Il l'est aussi quand l'action a sauté de plus de 40 %
  sans qu'on sache si c'est une division d'actions. Quand le lendemain n'est pas encore passé, c'est
  l'annonce d'avant qui compte.
- **S9** : dirigeants et administrateurs, d'après leurs déclarations à la SEC des 31 derniers jours,
  quand elles montrent au moins 10 000 dollars achetés le même jour. Un achat est une habitude quand
  la même personne a acheté ce mois-là chacune des trois années d'avant, comme dans l'étude citée. Il
  ne donne rien ici, et l'étude indépendante ne l'avait pas repris.

### À armes égales

Un signal ne se calcule que si les comptes sont assez complets, et ces sociétés-là ont fait mieux que
les autres. Voici les mêmes achats, comparés aux seules sociétés pour lesquelles le signal est connu
le même jour. Les deux dernières colonnes montrent à quoi tient ce qui reste.

| | Connu | Avance à armes égales (marge) | 2012-2018 | 2019-2025 | Sans 2020 | Sans le plus gros gain |
|---|---|---|---|---|---|---|
| S1 | 99 % | +1,3 (−1,6 à +3,6) | +1,2 | +1,5 | +2,6 | +0,9 |
| S2 | 100 % | −0,4 (−2,9 à +2,3) | −0,8 | +0,4 | +0,6 | −0,6 |
| S3 | 44 % | +2,1 (−6,6 à +13,3) | −4,2 | +10,3 | −3,7 | +1,1 |
| S4 | 50 % | −2,8 (−6,7 à +1,2) | −3,1 | −2,3 | −4,5 | −5,3 |
| S5 | 49 % | +1,5 (−2,9 à +7,7) | −0,4 | +3,8 | −1,7 | +0,6 |
| S6 | 96 % | +1,5 (−2,2 à +6,3) | +0,0 | +4,2 | −0,7 | +0,5 |
| S7 | 92 % | +1,4 (−0,2 à +3,1) | +0,9 | +2,3 | +1,8 | +1,3 |
| S8 | 42 % | +3,8 (+1,7 à +6,1) | +4,2 | +2,7 | +3,0 | +2,4 |
| S9 | 100 % | −0,6 (−2,5 à +1,5) | −0,1 | −1,7 | −0,4 | −0,9 |
| S10 | 32 % | +2,0 (−0,2 à +4,0) | +1,0 | +3,4 | +2,0 | −0,8 |
| R0 | 100 % | −14,3 (−22,9 à −6,2) | −21,0 | −8,0 | −13,6 | −18,0 |
| R1 | 24 % | +1,5 (−4,4 à +7,3) | −1,2 | +5,0 | −1,1 | −0,2 |

- **Connu** : part des sociétés pour lesquelles le signal se calcule.
- **Sans 2020** : après le krach de mars, plusieurs actions très bon marché ont été multipliées par
  dix ou plus en un an.
- **Sans le plus gros gain** : un seul achat retiré. Pour S10, c'est GameStop, acheté le 1er avril
  2020 et multiplié par 59 en un an.

## 4. Année par année

Avance en points sur des sociétés prises au hasard, par année d'achat.

| | 2012 | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | −2,8 | +1,8 | +2,8 | +2,4 | −1,1 | +2,0 | +3,0 | +12,9 | −23,9 | +5,9 | +4,7 | +7,7 | +2,4 | +3,2 |
| S2 | +1,5 | −2,9 | −2,5 | −3,5 | +1,8 | +3,7 | −2,4 | +17,2 | −17,6 | −2,7 | −4,6 | +2,4 | +11,4 | +26,4 |
| S3 | +5,7 | −0,2 | −6,6 | −7,6 | −1,1 | −4,5 | −19,4 | −35,7 | +73,6 | +15,1 | +2,2 | −0,4 | −6,6 | −5,4 |
| S4 | +0,7 | −7,6 | +1,3 | −0,2 | −10,0 | +11,8 | +0,5 | +15,4 | +46,0 | −18,0 | −0,7 | −4,2 | −14,0 | −28,4 |
| S5 | −0,5 | +2,1 | −3,6 | −1,5 | +9,1 | −3,9 | −4,5 | −0,5 | +39,4 | +3,7 | −5,0 | −2,4 | −1,2 | +6,3 |
| S6 | +2,4 | +2,2 | −3,3 | −2,9 | +7,6 | −2,4 | −4,6 | −15,2 | +37,5 | +14,0 | −3,3 | −3,4 | −7,4 | −2,0 |
| S7 | +2,1 | +1,5 | +3,2 | +2,2 | −1,4 | −1,1 | +1,8 | +0,9 | −5,8 | +12,4 | +4,9 | +1,9 | −2,0 | −2,5 |
| S8 | +4,1 | +5,5 | +2,0 | −1,0 | +8,0 | +5,1 | +9,4 | +1,7 | +37,8 | −5,7 | −3,3 | +3,1 | −12,8 | −4,8 |
| S9 | +8,7 | −1,0 | −4,1 | −2,5 | +0,1 | +1,2 | −1,7 | −8,6 | −5,9 | −2,9 | +1,2 | +3,3 | −2,2 | −0,0 |
| S10 | +0,8 | +5,6 | +2,1 | +6,3 | +2,4 | −2,3 | +6,5 | +10,3 | +12,6 | +3,0 | +9,6 | +8,0 | −10,7 | +15,5 |
| R0 | −36,9 | +13,8 | −7,8 | −19,9 | −1,0 | −11,2 | −33,7 | −77,6 | −20,8 | +0,4 | +6,9 | −6,5 | −44,7 | −22,9 |
| R1 | +6,2 | −3,9 | +3,5 | +6,0 | −5,8 | +2,1 | +0,3 | +1,9 | +51,4 | −2,0 | +5,2 | +14,4 | −11,0 | −18,3 |
| R2 | | +56,9 | | | | | | | +3,7 | −40,5 | −41,6 | −34,2 | | |
| Sociétés comparées | 1 792 | 1 641 | 1 893 | 1 915 | 1 765 | 1 088 | 1 305 | 867 | 989 | 1 133 | 1 437 | 1 437 | 576 | 423 |

R0 et R2 reposent sur très peu d'achats : un seul en 2019 pour R0, par exemple.

## 5. Ce qu'on peut en dire, et ce qu'on ne peut pas

- **Rien ici ne soutient les deux règles de base du tri actuel.** Il demande une chute de 30 %, alors
  que les actions près de leur plus haut ont fait un peu mieux (S1). Il demande des ventes en forte
  hausse, qui n'ont rien rapporté de plus (S2). Les études publiées le disaient déjà.
- **S8 sépare bien les deux bouts, mais plus depuis 2021.** À armes égales, les sociétés qui ont le
  mieux réagi gagnent 3,8 points et celles qui ont le plus mal réagi en perdent 2,1. Mais une seule
  des cinq dernières années est positive, et toute l'avance de 2019 à 2025 vient de 2020 : sans elle,
  il reste −2,2 points, ou −0,6 à armes égales. Et comme souvent en bourse, quelques gros gains font
  l'avance : l'achat du milieu fait 2 points de moins que la moyenne.
- **S1 et S7 sont petits, mais tiennent.** Il leur reste entre 0,9 et 2,6 points quand on
  retire 2020 ou leur plus gros gain. Leur marge d'erreur comprend quand même zéro.
- **R1 et S10 tiennent à très peu de choses.** R1 perd sans 2020, et S10 sans GameStop.
- **Le hasard aurait pu en garder presque autant.** Huit des signaux mesurés étaient déjà retrouvés
  ailleurs, et quatre sont gardés. Si aucun n'avait d'effet, on en garderait quatre ou plus une fois
  sur neuf environ. Ce qui les soutient, ce sont surtout les études.

Limites de la mesure :

- **Les sociétés comparées ne sont pas toutes les sociétés, et il y en a de moins en moins.** Les prix
  viennent des livraisons en retard publiées par la SEC, donc pas de tous les jours : la société du
  milieu en a six jours sur dix en 2015, un sur quatre en 2025. Le tri en demande 60 en six mois, ce
  qui laisse 63 % des sociétés en 2015 et 16 % en 2025. Le sens de ce biais n'est pas connu.
- Tout est gardé un an. Les études de S1, S8 et S10 parlent de six mois.
- Les dividendes ne sont comptés ni pour les sociétés, ni pour le fonds. Une filiale donnée aux
  actionnaires passe pour une perte.
- Sociétés américaines seulement. Le tri de l'application regarde aussi ailleurs.
- S3, S4, S5, S10 et R1 ne jugent qu'entre un quart et la moitié des sociétés : Iris laisse de côté
  un chiffre dès qu'il a un doute, comme dans l'application.
- Il reste de fausses valeurs, trouvées par la relecture : un nombre d'actions faux pour environ 0,5 %
  des valeurs de S3 (McDonald's en 2024), les cours d'une autre société pour quelques-unes (Herc
  reçoit ceux de Hertz), et environ 1 % d'achats possibles en double, souvent une mère et sa filiale.
  D'après la relecture, les retirer change les avances d'un point au plus.
- Le score de Piotroski est ici sa version trimestrielle. La version annuelle d'origine ne se
  retrouve pas dans l'étude indépendante.
- Pour R0, les annonces de résultats et les autres déclarations d'alors n'ont pas pu être relues.

Étude indépendante : Hou, Xue et Zhang, « Replicating Anomalies »,
[version de 2017](https://conference.nber.org/conf_papers/f102921/f102921.pdf). Les références de
chaque signal et l'effet publié sont dans
[`hypotheses.py`](../scripts/check_ideas/hypotheses.py).

## 6. Refaire l'essai

Dans un même dossier, avec les fichiers gratuits de la SEC :

- `companyfacts.zip` : les comptes de toutes les sociétés ;
- `ftd/` : ses fichiers de livraisons en retard, depuis 2011 ;
- `sub/` : le `sub.txt` de chaque trimestre depuis 2010, renommé ;
- `submissions.zip` : la liste des dépôts de chaque société (1,6 Go) ;
- `form345/` : les déclarations des dirigeants, un fichier par trimestre depuis 2009.

```bash
python -m scripts.check_ideas DOSSIER --signals --workers 3
```

Une demi-heure environ. La commande affiche tous les tableaux, sauf « Sans 2020 », « Sans le plus gros
gain », les 44 % et les chiffres « depuis 2021 », calculés à part. Sans `--signals`, seuls les cinq groupes de la partie 2 sont
refaits. Rien n'est téléchargé, rien n'est publié.

Iris n'est pas un conseiller financier. Ces résultats portent sur le passé et ne disent pas ce que
fera une action.
