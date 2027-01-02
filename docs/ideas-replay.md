# « Sociétés à étudier » : ce que le passé dit du tri, de quatorze signaux et de trois nouveaux tris

Essais faits du 31 décembre 2026 au 2 janvier 2027, la plupart avec
`python -m scripts.check_ideas DOSSIER --signals`. Toutes les lignes sont ici, y compris celles qui
échouent.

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
- **Un nouveau tri a ensuite été écrit, puis essayé (partie 6). Il échoue de peu.** Il demande des
  comptes sans défaut visible, un secteur mieux orienté que les autres et des résultats bien reçus.
  Il aurait bien mieux fait que le tri actuel, mais son avance sur des sociétés comparables n'est pas
  sûre : +3,0 points, avec une marge d'erreur de −0,3 à +6,8. La même recette avec des ventes en
  hausse de 25 % échoue nettement. La tendance du secteur, seule, réussit, mais sans GameStop sa
  marge comprend zéro.
- **Un tri qui n'apprend que du passé a été essayé le 1er janvier 2027 (partie 7). Il échoue aussi.**
  Ses dix meilleures sociétés du mois ont 8 points d'avance, mais GameStop en fait plus de la moitié,
  et sans lui elle n'est plus sûre.
- **La liste refaite chaque année, de 2016 à 2025, perd aussi (partie 8).** 10 000 dollars seraient
  devenus environ 2 000 avec le tri actuel et 28 000 avec « Solide à prix raisonnable », contre 35 000
  dans un fonds S&P 500.
- **Un tri qui ajoute les analystes, la demande et la tendance du métier a été essayé (partie 9). Il
  n'est pas retenu, mais il fait bien mieux que le tri actuel.** Ses trois recettes ont de 2,6 à 4,8
  points d'avance sur des sociétés comparables, là où le tri actuel a 12,7 points de retard. Aucune de
  ces avances n'est sûre, et elles disparaissent sans les trois plus gros gains. Avec une autre façon
  de compter l'âge des comptes, l'une des trois passe le filtre. Sur sept ans, au départ du milieu,
  elles font comme le fonds S&P 500, ou un peu moins bien.
- **En comptant tous les essais faits sur ces années, rien n'est au-dessus de la chance**, pas même
  S8, le meilleur signal, qui est derrière depuis 2021.
- **Le tri de l'application n'a pas changé.** Il ne suit aucun de ces résultats. Une seule règle y a
  bougé : la croissance achetée (partie 2).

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

## 6. Un nouveau tri, avec le secteur et l'accueil des résultats

Le tri actuel ne regarde que les comptes et la chute de l'action. Celui-ci ajoute deux critères
publiés et retrouvés par l'étude indépendante, même en gardant l'action un an :

- **la tendance du secteur** (S11) : ce qu'a fait en six mois l'action du milieu, parmi les autres
  sociétés du même métier ;
- **la réaction aux derniers résultats** (S8).

Les règles sont dans [`new_search.py`](../scripts/check_ideas/new_search.py), enregistré (`0643cd0`)
avant le premier essai. La condition pour réussir est plus dure que celle de la partie 1. Face aux
seules sociétés pour lesquelles les mêmes chiffres sont connus le même jour, il faut :

1. au moins 100 achats ;
2. une avance dont la marge d'erreur ne comprend pas zéro ;
3. une avance sur chacune des deux périodes ;
4. une avance qui reste sans la meilleure année.

| | | Achats | Connu | Avance à armes égales (marge) | 2012-2018 | 2019-2025 | Sans la meilleure année | Réussi |
|---|---|---|---|---|---|---|---|---|
| S11 | Tendance du secteur : meilleur cinquième | 7 018 | 90 % | +1,7 (+0,4 à +3,2) | +1,2 | +2,8 | +1,2 | **oui** |
| R3 | Croissance confirmée | 115 | 20 % | +6,9 (−5,8 à +29,4) | +2,2 | +14,4 | −1,4 | non |
| R4 | Comptes solides confirmés | 798 | 20 % | +3,0 (−0,3 à +6,8) | +2,1 | +6,3 | +1,9 | **non** |

- **R4** : aucun des obstacles du tri actuel, et dans la meilleure moitié pour S11 et pour S8. Ni
  chute de l'action, ni hausse des ventes.
- **R3** : la même, avec des ventes en hausse d'au moins 25 %. Toute son avance vient de 2025, et
  surtout de Bloom Energy, multipliée par près de sept en un an.

**Ce qui a changé après le premier résultat.** Au premier calcul, R4 réussissait : +4,2 points (+0,5
à +8,4). La relecture a montré que le code ne suivait pas la règle écrite. Il comparait R4 à des
sociétés dont le secteur et la réaction étaient connus, mais dont une moitié avait des comptes trop
peu clairs pour que R4 puisse les juger. Une fois la règle suivie au mot, la marge comprend zéro. Le
verdict dépend donc de la façon de comparer : c'est une raison de plus de ne pas s'y fier.

Ce que chaque tri aurait donné un an après, frais compris et sans les dividendes :

| | Achats | Ont gagné de l'argent | Gain moyen | Gain du milieu | Ont perdu la moitié ou plus |
|---|---|---|---|---|---|
| Tri actuel (R0) | 104 | 46 % | −2,7 % | −12,5 % | 22 % |
| Toutes les sociétés comparées | 16 021 | 55 % | +10,3 % | +4,1 % | 10 % |
| R4 | 798 | 63 % | +14,0 % | +10,0 % | 3 % |

Ces trois lignes ne portent pas sur les mêmes jours : seules les avances se comparent vraiment.

Avance en points sur des sociétés prises au hasard, par année d'achat :

| | 2012 | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S11 | +1,6 | +1,4 | −0,1 | +1,4 | +2,5 | −2,8 | +5,2 | +17,6 | −8,5 | +8,2 | +0,3 | +1,9 | −5,9 | +17,8 |
| R3 | −0,6 | +39,0 | −3,1 | +15,5 | +5,7 | +18,1 | −36,6 | +43,9 | −30,2 | −23,1 | +5,5 | +2,8 | −73,2 | +351,6 |
| R4 | +1,3 | +5,7 | +3,9 | +5,9 | −4,9 | +4,4 | +2,6 | +13,8 | −27,1 | +0,4 | +17,0 | +6,9 | −33,7 | +135,0 |
| Achats de R4 | 108 | 98 | 175 | 115 | 81 | 26 | 33 | 22 | 27 | 31 | 39 | 24 | 10 | 9 |

### À quoi tiennent ces avances

Calculé après coup. Ces chiffres ne décident de rien, et retirer les meilleurs achats d'un seul côté
est sévère : n'importe quel groupe y perdrait.

- **Des comptes sans défaut font une bonne partie du travail.** Face aux seules sociétés sans
  obstacle, l'avance de R4 tombe à +1,7 point (−0,1 à +4,3).
- **Depuis 2019, l'avance de R4 tient à deux achats.** Sans Bloom Energy et Micron, achetés en 2025,
  elle passe de +6,3 à +0,1 point pour cette période. Quatre achats sur cinq datent d'avant 2019.
- **Sans ses dix meilleurs achats, R4 n'a plus d'avance** : −0,2 point.
- **Face au S&P 500, R4 est à +2,2 points**, mais la marge va de −1,7 à +7,2.
- **La tendance du secteur tient surtout à GameStop**, acheté le 30 juin 2020 et multiplié par 47 en
  un an. Sans lui, elle garde +1,0 point, et sa marge comprend zéro (−1,0 à +2,8).
- **L'essai n'était pas tout à fait neuf.** Le résultat de S8 sur ces mêmes années était connu quand
  les règles ont été écrites.

### Limites propres à cet essai

- **Les avis d'analystes n'y sont pas.** Aucune source gratuite trouvée le 31 décembre 2026
  n'autorise à les redonner, même sous forme de chiffre calculé. La réaction aux résultats en tient
  lieu en partie.
- **L'actualité du monde non plus.** Les titres de presse gratuits n'existent que depuis 2020
  environ, et la liste des évènements a été écrite en 2026, en connaissant la suite. La tendance du
  secteur en tient lieu en partie.
- **Le métier d'une société est le dernier connu**, pas celui du jour. Il diffère pour 3,5 % des
  sociétés-mois. D'après la relecture, le corriger augmenterait un peu les avances de S11 et de R4.
- **Deux achats de R4 ont les cours d'un autre titre** : Coherent en 2022, vendu au prix de son
  action de préférence, et NextEra Partners en 2019, qui reçoit ceux de sa mère. Corrigés, l'avance
  est de +2,8 points.
- **R4 retiendrait plus de sociétés que l'application n'en montre.** Aucune façon d'en choisir dix
  n'a été essayée.

## 7. Un tri qui n'apprend que du passé

Les essais d'avant choisissaient leurs critères une fois pour toutes. Celui-ci les choisit au 1er
janvier de chaque année, d'après les seuls achats dont le résultat était déjà connu ce jour-là, puis
s'en sert pendant un an. L'année jugée n'a donc jamais servi à choisir les critères de cette
année-là. Les règles sont dans [`walk_forward.py`](../scripts/check_ideas/walk_forward.py),
enregistré (`7ef7da2`) avant le premier essai.

**Ce n'est pourtant pas un essai neuf.** La liste des critères possibles, elle, a été écrite en
connaissant leurs résultats de 2012 à 2025. Les deux meilleurs, S8 et S11, comptent beaucoup : après
coup, R6 tombe à +4,2 points sans S8 (−0,6 à +9,1) et à +2,4 sans S11 (−2,6 à +7,3). Comme dans la
partie 6, le métier d'une société est le dernier connu, pas celui du jour.

- **Critères possibles** : les huit signaux qu'une étude indépendante a retrouvés, et la tendance du
  secteur (S11). Un critère est gardé s'il était en avance jusque-là, à armes égales.
- **Note** : la moyenne des rangs d'une société pour les critères gardés. Un rang inconnu compte
  comme celui du milieu, et il en faut au moins la moitié de connus.
- **R5** achète le meilleur cinquième des notes du mois. **R6** achète les dix meilleures : c'est ce
  que l'application pourrait montrer.
- **Années jugées** : 2016 à 2025, pour avoir de quoi apprendre avant.

Une cinquième condition s'ajoute aux quatre de la partie 6. Plus on essaie de recettes sur les mêmes
années, plus l'une d'elles paraît bonne par chance : avec sept recettes sans aucun effet, cela arrive
près d'une fois sur trois. La part des tirages au sort où l'avance disparaît est donc multipliée par
le nombre d'essais de sa sorte, et il faut rester sous 5 %.

| | | Achats | Avance à armes égales (marge) | 2016-2018 | 2019-2025 | Sans la meilleure année | Cinquième condition | Réussi |
|---|---|---|---|---|---|---|---|---|
| R5 | Meilleur cinquième | 3 466 | +0,9 (−3,7 à +5,6) | −1,2 | +2,5 | −0,7 | 100 % | non |
| R6 | Dix sociétés par mois | 538 | +8,2 (+2,7 à +13,9) | +0,7 | +12,1 | +6,2 | 5,2 % | **non** |

Avance en points sur toutes les sociétés comparées, et pas à armes égales, par année d'achat :

| | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|---|---|---|---|---|
| R5 | −2,2 | −2,0 | +2,0 | +6,4 | −17,5 | +15,2 | +6,4 | +7,4 | −7,4 | +5,0 |
| R6 | −1,6 | +0,3 | +5,0 | +6,2 | +15,1 | +12,0 | +17,0 | +17,4 | −11,5 | +31,9 |
| Achats de R6 | 75 | 57 | 54 | 41 | 56 | 63 | 54 | 45 | 50 | 43 |

S1, S7, S8, S10 et S11 sont gardés tous les ans. S6 l'est aussi, sauf en 2017 et en 2021. S3 et S5
arrivent en 2022. S4 n'est jamais gardé.

**R6 échoue, et plus nettement que ce 5,2 % ne le dit.** Ce qui suit est calculé après coup et ne
décide de rien :

- **La cinquième condition est trop indulgente.** Avec dix années seulement, la part des tirages où
  l'avance disparaît est plus petite que la vraie chance. Un tri sans aucun effet paraîtrait aussi
  bon que R6 dans 2 % des cas, et non 0,7 % : 14 % en comptant les sept recettes. La règle reste celle
  qui a été enregistrée, et elle disait déjà non.
- **Un seul achat fait plus de la moitié de l'avance** : GameStop, acheté au tri du 30 avril 2020 et
  multiplié par 29 en un an. Sans lui, il reste +3,2 points, avec une marge de −5,6 à +11,4, et
  l'année 2020 passe de +15 à −33 à armes égales.
- **Sans ses cinq meilleurs achats sur 538, R6 n'a plus d'avance** : −0,7 point. Les quatre autres
  sont Western Digital, Micron, Viasat et Abercrombie & Fitch.
- **Face au S&P 500**, son avance de 8,5 points n'est pas sûre non plus : la marge va de −0,7 à +20,4.
- **Ce n'est pas le hasard du tirage** : avec 200 000 tirages au lieu de 5 000, la cinquième
  condition donne 5,1 %.
- **Ce qui est encourageant** : 323 achats sur 538 ont gagné de l'argent, 60 %, contre 52 % des
  sociétés jugées les mêmes mois ; 4 % ont perdu la moitié ou plus.

### Les essais d'avant, avec la même correction

Chance de paraître aussi bon sans aucun effet, à armes égales. Sans effet, chaque année aurait pu
donner aussi bien l'avance contraire : toutes ces combinaisons sont comptées.

| | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | R0 | R1 | R2 | R3 | R4 | R5 | R6 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Un seul essai | 24 % | 60 % | 46 % | 87 % | 44 % | 33 % | 11 % | 1,0 % | 67 % | 8 % | 3,2 % | 99 % | 35 % | 88 % | 31 % | 8 % | 38 % | 2,0 % |
| Tous essais comptés | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 11 % | 100 % | 90 % | 35 % | 100 % | 100 % | 100 % | 100 % | 54 % | 100 % | 14 % |

Aucun ne reste sous 5 %. Multiplier est sévère : cela fait comme si les essais n'avaient rien en
commun, alors que R1, R4, R5 et R6 se servent des mêmes signaux. Mais les signaux et les recettes sont
comptés à part, 11 et 7, ce qui l'est moins. Ce tableau ne change aucun des verdicts déjà donnés plus
haut, qui suivaient leurs propres règles.

### D'où viennent ces deux idées

Apprendre seulement du passé et compter tous les essais sont des méthodes connues (Bailey et López de
Prado, « The Deflated Sharpe Ratio », 2014 ; Harvey et Liu, « Backtesting », 2015). Elles sont
rappelées par deux recueils d'outils pour assistants, [LLMQuant/skills](https://github.com/LLMQuant/skills)
et [quantskills](https://github.com/quantskills), lus le 1er janvier 2027. Aucun code n'en a été
repris : celui du second est sous licence GPL. Les recettes vues dans ces recueils n'ont pas de
résultat vérifiable pour des actions américaines gardées un an, ou demandent des données payantes ou
réservées à un compte.

### Et en direct, à partir de 2027 ?

Écrit le 1er janvier 2027, avant le premier achat concerné. Les règles de R6 sont figées, et la
commande de la partie 10 refait le tri d'un jour passé avec les seuls comptes déposés ce jour-là. Les
achats de 2027 et d'après pourront donc être jugés plus tard sans rien noter d'ici là, à condition de
reprendre le code d'aujourd'hui, que l'historique du projet garde.

- **Premier tri jugé** : le 31 janvier 2027. Son résultat sera connu en février 2028.
- **Critères de 2027** : la règle garde tout sauf S4. Aucun des autres n'est près d'être écarté :
  leur avance passée va de 1,3 à 3,8 points.
- **Une année ne dira presque rien.** En tirant au sort des années parmi celles de 2016 à 2025, un
  tri sans aucun effet est en avance une fois sur deux après un an ; R6, s'il vaut vraiment ce qu'il
  a montré, deux fois sur trois.
- **Il faudrait une dizaine d'années pour trancher** : la marge d'erreur de R6 serait alors au-dessus
  de zéro huit fois sur dix. Si GameStop était un coup de chance, ce ne serait que trois fois sur dix.

D'ici là, une bonne année ne prouve rien et une mauvaise ne condamne rien. Les dix sociétés du mois ne
sont publiées nulle part : une liste ressemblerait à une recommandation. Le tri montré dans
l'application, lui, est déjà suivi en direct par son bilan public.

## 8. La liste refaite une fois par an, de 2016 à 2025

Essai fait le 2 janvier 2027. Les parties d'avant jugent chaque achat seul, gardé un an. Celle-ci
suit un portefeuille : acheter la liste au début de 2016, la refaire chaque année avec les mêmes
critères, garder les sociétés qui y sont encore, vendre les autres. Deux tris ont été essayés, sans
rien y régler : celui de l'application, puis « Solide à prix raisonnable » (R1, partie 3), dont les
critères durent plus longtemps qu'une chute de l'action.

- **Parts égales**, 0,5 % de frais par société achetée, aucun pour une société gardée. Sans les
  dividendes, fonds compris.
- **Liste vide** : l'argent attend dans le fonds S&P 500.
- **Départ principal** : la liste du 31 décembre 2015, puis celle de chaque 31 décembre. Le même
  essai part aussi des onze autres mois, car un seul mois ne prouve rien.
- **Condition pour R1, écrite avant son résultat** : devant le fonds, et devant les sociétés jugées
  sur les mêmes chiffres, pour au moins 10 départs sur 12, avec et sans GameStop.

Ce que deviennent 10 000 dollars après dix ans :

| | Liste du 31 décembre | Douze départs | Départ du milieu | Devant le fonds |
|---|---|---|---|---|
| Fonds S&P 500 | 34 590 | 31 772 à 37 017 | 35 011 | |
| Toutes les sociétés lisibles | 25 237 | 22 578 à 35 613 | 26 656 | 1 sur 12 |
| **Tri de l'application** | **1 967** | 288 à 24 334 | 6 497 | **0 sur 12** |
| Le même, sociétés sans nouvelles gardées | 15 516 | 764 à 114 229 | 13 862 | 2 sur 12 |
| Le même, 10 % au plus par société | 21 928 | 21 928 à 34 855 | 27 955 | 0 sur 12 |
| Ventes en hausse et action en chute, avant les contrôles | 6 357 | 6 357 à 49 295 | 20 112 | 3 sur 12 |
| **R1, tout le meilleur cinquième** | **28 020** | 19 779 à 67 303 | 32 210 | **5 sur 12** |
| La même, sociétés sans nouvelles gardées | 26 946 | 17 866 à 35 637 | 26 609 | 0 sur 12 |
| R1, les dix premières | 16 072 | 16 072 à 37 575 | 25 243 | 1 sur 12 |
| La même, sociétés sans nouvelles gardées | 18 526 | 12 286 à 30 405 | 19 146 | 0 sur 12 |

**Le tri de l'application perd presque tout.** Il achète 24 sociétés au départ principal, la moitié
gagnantes, mais certaines années n'en ont qu'une ou deux, et les perdantes perdent beaucoup. Trois de
ses dix listes sont vides, et 50 sur 120 en comptant les douze départs : sans le fonds pour attendre,
il resterait 1 209. « 10 % au plus par société » met le reste dans le fonds : c'est moins brutal, et
toujours derrière. Autant de sociétés tirées au hasard font mieux 93 fois sur 100.

**R1 échoue.** Devant les sociétés jugées sur les mêmes chiffres, elle ne l'est qu'une fois sur 12.
Sans GameStop, elle est devant le fonds 4 fois sur 12, et toujours une seule fois devant elles. Ces
sociétés, toutes achetées à parts égales et sans compter de frais, donnent 38 192 au départ principal.
Ce n'est pas un tri gagnant : elles battent le fonds 12 fois sur 12 dans la première façon de compter,
5 fois sur 12 quand les sociétés sans nouvelles sont gardées. Au départ principal, autant de sociétés
tirées au hasard parmi elles font mieux que R1 72 fois sur 100.

**Garder une société tant qu'elle reste dans la liste** ne sert à rien avec le tri actuel. Sur 200 cas
de 2012 à 2024, 104 pouvaient être jugés un an après : aucun n'était encore dans la liste. L'action
chutait encore de 30 % dans 39 cas, les ventes montaient encore d'un quart dans 17, et les deux à la
fois dans 2. Avec R1, 70 % de celles que l'on peut encore juger un an après y sont toujours.

**Ce qui a changé après les premiers résultats :**

- **« Sociétés sans nouvelles gardées » a été ajouté.** Dans la première façon de compter, une société
  était vendue dès qu'il manquait ses cours ou ses comptes le jour de la liste. C'était le cas de 2 087
  des 2 413 sorties de R1. Une société est maintenant gardée tant que son action a des cours, et vendue
  seulement si elle est jugée et n'est plus dans la liste. Les hausses de plus de 40 % d'un cours au
  suivant, que le rejeu ne compte pas quand il ne sait pas les expliquer, le sont aussi en dessous de
  90 %. Elles changent R1 de 2 % au plus, et le tri de l'application de 32 % au plus.
- **Ces trois lignes suivent le portefeuille sans interruption**, d'une liste à la suivante. Le fonds
  suivi de même donne 33 987 au départ principal. Les deux départs où le tri de l'application passe
  devant sont fragiles : l'un tient à 1,5 %, et s'inverse si l'on vend une action remplacée après une
  faillite.
- **« 10 % au plus par société » aussi.**

**Limites.** Ce sont deux essais de plus sur des années déjà beaucoup regardées, et les douze départs
partagent presque les mêmes années : ce ne sont pas douze preuves. Les listes sont courtes, et ne
portent que sur une partie des sociétés américaines : 1 774 lisibles à la fin de 2015, 215 à la fin de
2024, dont 277 puis 66 jugées par R1. Le meilleur départ du tri de l'application, 114 229, tient à deux
années avec une ou deux sociétés en tout. Les règles ont été
écrites avant chaque résultat, mais pas enregistrées dans le projet, et le calcul a été fait à part :
la commande de la partie 10 ne l'affiche pas.

## 9. Analystes, demande et tendance ensemble

Règles écrites et enregistrées le 2 janvier 2027, avant de regarder le moindre gain. Rien ne s'y
ajoute et aucun seuil n'y change après coup.

**La question.** Le tri de l'application ne regarde que les comptes et la chute de l'action. Et s'il
tenait compte de ce que pensent les analystes, de la demande et de la tendance du métier ?

**Ce qui est mesuré**, avec ce qui était connu ce jour-là :

- **S12, demande du métier** : hausse des ventes sur un an de la société du milieu, parmi les autres
  du même métier. Toutes celles qui déposent des comptes trimestriels à la SEC comptent, même sans
  cours lisible. Il en faut au moins cinq, sur les trois premiers chiffres du code de métier, sinon
  sur les deux premiers. La demande **accélère** si cette hausse est plus forte que six mois plus tôt.
- **S13, prévision des analystes** : ce que le bénéfice attendu pour l'exercice en cours a gagné ou
  perdu en six mois, divisé par le cours de l'action. Il faut au moins trois analystes, les deux fois.
  Inconnu si une division d'action a pu se glisser entre les deux.
- **S14, note « Strong Buy »** : la meilleure des cinq notes données par l'auteur de ces prévisions.
- **S11, tendance du métier** : celle de la partie 6, déjà essayée. **Surchauffe** : l'action du milieu
  du métier a doublé en deux ans, et fait 100 points de mieux que le fonds S&P 500. Inconnue, elle
  n'écarte pas.

Un rang se donne parmi toutes les sociétés comparées du mois pour lesquelles le chiffre est connu.
Une recette ne juge que celles pour lesquelles les trois chiffres le sont, avec des comptes assez
clairs pour chercher les obstacles.

**Ce qui est essayé** :

- **S12, S13 et S14 seuls** : le meilleur cinquième du mois, ou « Strong Buy ».
- **R7, tout à la fois** : aucun des obstacles du tri actuel, demande qui accélère, prévision relevée,
  métier pas en surchauffe, et dans la meilleure moitié pour S11, S12 et S13.
- **R8, en moyenne** : aucun obstacle, pas de surchauffe, puis, parmi celles qui restent, le meilleur
  cinquième pour la moyenne des rangs de S11, S12 et S13.
- **R9, dix sociétés** : les dix meilleures moyennes du mois, calculées comme pour R8, même quand son
  cinquième en compte moins. Même réussie, elle n'irait pas dans l'application sans une source qui le
  permet.

**Comment c'est jugé.** Listes de chaque fin de mois, d'avril 2018 à octobre 2025 : les prévisions
datées commencent fin octobre 2017. Achat le lendemain, gardé un an, 0,5 % de frais, un achat par
société et par an. Les quatre conditions de la partie 6, face aux seules sociétés pour lesquelles les
mêmes chiffres sont connus le même jour, avec deux périodes : 2018-2021 et 2022-2025.

- **Les quatre réunies** : l'essai est encourageant. En rater une suffit pour ne pas s'en servir.
- **Une cinquième** dit s'il est sûr : la chance de faire aussi bien sans aucun effet, multipliée par
  le nombre d'essais de la même sorte faits sur ce passé, 14 signaux et 10 recettes, doit rester sous
  5 %. Avec huit années, cela demande une avance presque chaque année.
- **10 000 dollars** : la liste refaite une fois par an pendant sept ans, comme dans la partie 8, avec
  la première façon de compter. C'est une image, pas un jugement.

**Ce qui était déjà connu**, et rend l'essai moins sévère qu'il n'en a l'air : les résultats de S11 et
de toutes les recettes d'avant sur ces mêmes années. L'étude de référence trouve un effet aux prévisions relevées quand l'action est gardée six mois
(+0,54 point par mois, t = 2,49), mais pas assez net sur un an (+0,28, t = 1,47) : l'application, elle,
suit ses sociétés un an. Aucune étude indépendante n'a été trouvée pour la demande du métier mesurée
ainsi, ni pour la note « Strong Buy ».

**Ce qui n'est pas essayé** : la géopolitique. Aucune donnée datée et gratuite ne dit, société par
société, ce qu'un évènement lui coûtait ou lui apportait. L'écrire aujourd'hui pour 2018 serait
tricher : la suite est connue.

**D'où viennent les prévisions.** De la base publique
[`post-no-preference/earnings`](https://www.dolthub.com/repositories/post-no-preference/earnings) sur
DoltHub, copiée le 2 janvier 2027 et affichée sous licence
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) : une photo par semaine, environ 3 700
sociétés cotées à New York. Ses documents ne disent pas d'où viennent ces chiffres, qui appartiennent
peut-être à un fournisseur qui ne permet pas de les redonner. Ils ont servi à ce seul essai, sur un PC,
et cette page n'en donne que des résultats d'ensemble, calculés par Iris. Ils ne sont ni publiés, ni
lus par la tâche de nuit, ni montrés dans l'application.

### Résultat : mieux que le tri actuel, mais rien de sûr

**Aucune des trois recettes ne réunit les quatre conditions.** Elles font bien mieux que le tri de
l'application, qui a 12,7 points de retard sur les mêmes années. Mais pour chacune, la marge d'erreur
de l'avance comprend zéro.

| Après un an, en points | Achats | Avance à armes égales (marge) | 2018-2021 | 2022-2025 | Sans la meilleure année |
|---|---|---|---|---|---|
| S11, tendance du métier | 2 626 | +2,9 (−0,0 à +6,2) | +5,0 | +0,4 | +1,8 |
| S12, demande du métier | 2 099 | −1,8 (−6,5 à +3,1) | −3,9 | +0,7 | −3,4 |
| S13, prévision relevée | 1 585 | +0,8 (−3,1 à +5,7) | −1,2 | +3,4 | −0,7 |
| S14, « Strong Buy » | 1 097 | +2,2 (−5,4 à +9,6) | −1,5 | +7,2 | −0,6 |
| **R7, tout à la fois** | 182 | **+4,8** (−1,4 à +11,6) | +3,8 | +7,0 | +2,8 |
| **R8, en moyenne** | 318 | **+3,2** (−2,5 à +8,8) | +0,0 | +7,5 | +1,1 |
| **R9, dix sociétés** | 383 | **+2,6** (−2,3 à +6,9) | +0,3 | +5,2 | +1,5 |
| Tri de l'application | 66 | −12,7 (−25,6 à −3,0) | −19,4 | −4,7 | −18,5 |

Les recettes ont jugé 1 336 sociétés, soit 38 % de ce qui est comparé chaque mois.

**Un détail que la règle n'avait pas écrit change le verdict de R7** : à partir de quand des comptes
sont trop vieux pour dire la demande du moment. Le tableau compte 200 jours depuis leur dépôt ;
l'application les compte depuis la fin du trimestre. De cette seconde façon, R7 réunit les quatre
conditions : +6,4 points, avec une marge de +0,4 à +13,6. R8 (+4,8, de −1,3 à +10,7) et R9 (+3,0, de
−1,8 à +7,0) échouent encore. Retenir la façon qui réussit, une fois le résultat connu, serait
tricher. Et la cinquième condition reste loin dans les deux cas : 74 % au mieux, pour moins de 5 %
demandés.

**L'avance tient à quelques achats.** Trois sociétés ont été multipliées par sept à neuf en un an. Sans
ses trois plus gros gains, chaque recette du tableau passe derrière : −0,4 point pour R7, −1,9 pour
R8, −2,4 pour R9. Des listes de même taille, tirées au sort parmi les sociétés jugées, font aussi bien
une fois sur dix environ.

**Face au fonds S&P 500**, R7 fait jeu égal (+0,1 point), R8 est un peu derrière (−0,5) et R9 un peu
devant (+2,1), avec des marges qui comprennent toutes zéro.

Ce que deviennent 10 000 dollars après sept ans :

| | Liste du 31 décembre 2018 | Douze départs | Départ du milieu | Devant le fonds |
|---|---|---|---|---|
| Fonds S&P 500 | 27 449 | 20 890 à 27 449 | 22 862 | |
| Toutes les sociétés comparées | 21 178 | 14 055 à 24 119 | 17 726 | 2 sur 12 |
| Celles que les recettes ont jugées | 27 833 | 15 960 à 27 833 | 19 288 | 4 sur 12 |
| Tri de l'application | 3 297 | 355 à 23 127 | 8 860 | 1 sur 12 |
| S13 seul | 33 325 | 13 254 à 34 676 | 23 536 | 5 sur 12 |
| **R7** | 58 286 | 8 370 à 69 383 | 23 213 | 6 sur 12 |
| **R8** | 55 602 | 12 825 à 98 718 | 20 862 | 4 sur 12 |
| **R9** | 65 503 | 12 375 à 65 503 | 20 819 | 4 sur 12 |

**La première colonne est trompeuse.** C'est l'un des meilleurs départs des douze pour tout le monde,
le fonds compris, et R7 n'y achète que quelques sociétés par an. Au départ du milieu, les trois
recettes arrivent au même endroit que le fonds, ou un peu derrière.

**Ce que l'essai apprend :**

- **Les analystes seuls n'apportent rien de sûr**, ni par leurs prévisions relevées, ni par « Strong
  Buy ».
- **La demande seule est plutôt derrière.** Acheter dans les métiers dont les ventes montent le plus
  vite n'a pas payé : le cours en tenait peut-être déjà compte.
- **Le tri de l'application est le seul dont le résultat est net**, et il est mauvais.

**Ce qui a changé après le premier résultat.** Les trois recettes échouaient déjà, avec +4,9, +5,1 et
+3,9 points. Un calcul refait à part a ensuite montré que les mesures s'écartaient de la règle écrite.
Elles ont été refaites, sans toucher à la règle :

- les prévisions de neuf listes sur 91 venaient d'une photo incomplète, ou décalée d'une colonne dans
  la base ;
- 2 230 sociétés-mois étaient mises de côté pour une division d'action possible : neuf fois sur dix, il
  n'y en avait pas ;
- la demande oubliait les 2 604 sociétés, sur 11 350, qui n'ont pas de cours lisible ;
- le code en bourse de certaines sociétés manquait, ou était celui d'une autre ;
- la surchauffe multipliait les milieux de quatre semestres, au lieu de prendre le milieu des hausses
  sur deux ans.

Deux phrases ont aussi été réécrites plus haut : d'où viennent les prévisions, et ce qu'il faudrait pour
montrer R9 dans l'application. Les deux calculs, faits séparément avec la même table de codes en
bourse, donnent maintenant les mêmes prévisions pour 29 017 sociétés-mois sur 29 083, et les mêmes
verdicts.

**Limites.** Huit années seulement : les prévisions datées ne remontent qu'à la fin de 2017. Il faut au
moins trois analystes, donc ce sont surtout de grandes sociétés. Le métier d'une société est le dernier
connu, pas celui de l'époque. Quelques sociétés nées d'une séparation sont suivies avec le cours de
l'autre moitié : 2 des 383 achats de R9. Le calcul a été fait à part : la commande de la partie 10 ne
l'affiche pas.

## 10. Refaire l'essai

Dans un même dossier, avec les fichiers gratuits de la SEC :

- `companyfacts.zip` : les comptes de toutes les sociétés ;
- `ftd/` : ses fichiers de livraisons en retard, depuis 2011 ;
- `sub/` : le `sub.txt` de chaque trimestre depuis 2010, renommé ;
- `submissions.zip` : la liste des dépôts de chaque société (1,6 Go) ;
- `form345/` : les déclarations des dirigeants, un fichier par trimestre depuis 2009.

```bash
python -m scripts.check_ideas DOSSIER --signals --workers 3
```

Une demi-heure environ. La commande affiche tous les tableaux, sauf « Sans 2020 », « Sans le plus
gros gain », les 44 %, les chiffres « depuis 2021 », les parts d'achats gagnants, « À quoi
tiennent ces avances », « Et en direct » et toutes les parties 8 et 9, calculés à part. Sans
`--signals`, seuls les cinq groupes de la partie 2 sont refaits. Rien n'est téléchargé, rien n'est
publié.

Iris n'est pas un conseiller financier. Ces résultats portent sur le passé et ne disent pas ce que
fera une action.
