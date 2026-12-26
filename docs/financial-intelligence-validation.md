# Validation du moteur financier

Dix-sept vraies sociétés, comparées à leur rapport annuel imprimé. Lecture faite le 26 décembre 2026,
moteur en version 1.

## Ce qu'il faut retenir

- **Tous les montants lus par le moteur sont ceux du rapport**, à l'arrondi près.
- Sur 142 indicateurs comparés, **110 sont égaux à moins de 0,5 %, 7 s'écartent davantage et 25 sont
  absents**. Chaque écart et chaque absence est expliqué plus bas.
- Les sept écarts viennent tous du **nombre d'actions**, et sont marqués « estimé » à l'écran.
- La comparaison a fait trouver **quatre défauts, corrigés** : voir « Ce que la validation a changé ».

Ce rapport ne prouve pas que tout est juste ailleurs : dix-sept sociétés sur près de 6 000 ne montrent
pas toutes les façons de remplir un formulaire officiel.

## Méthode

1. Le rapport destiné aux investisseurs est téléchargé et **lu à l'œil** : ce n'est pas le fichier de
   données que lit la tâche de nuit.
2. Les valeurs imprimées sont écrites dans [`tests/_reference_reports.py`](../tests/_reference_reports.py).
3. Les indicateurs sont **recalculés sans le moteur**, avec quelques divisions écrites dans
   [`tests/test_portfolio_reference.py`](../tests/test_portfolio_reference.py).
4. Le moteur travaille de son côté sur les fichiers publics, dont un extrait est gardé dans
   [`tests/data/reference_accounts.json`](../tests/data/reference_accounts.json).
5. Un écart de plus de 0,5 % fait échouer les tests, sauf s'il figure dans la liste des écarts expliqués,
   avec sa limite et sa raison. Un écart qui disparaît fait aussi échouer : la liste reste vraie.

Aucun site financier n'a servi de référence : leurs définitions changent d'un site à l'autre, et ne sont
pas toujours écrites.

## Sociétés et périodes

Deux exercices par société, le dernier et celui d'avant. Deux normes comptables, deux devises, une
banque américaine et une française, un assureur, une foncière, des industriels, des sociétés de
technologie, deux sociétés en perte (Rivian, Figma), deux aux capitaux propres négatifs (McDonald's,
et Air France-KLM un exercice sur deux).

| Société | Exercice clos le | Comptes | Publié le | Cours employé |
|---|---|---|---|---|
| [Apple](https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/0000320193-26-000026-index.htm) | 2026-09-26 | us-gaap, USD | 2026-11-03 | 358,54 USD, 2026-11-27 |
| [Microsoft](https://www.sec.gov/Archives/edgar/data/789019/000119312526323660/0001193125-26-323660-index.htm) | 2026-06-30 | us-gaap, USD | 2026-07-29 | 492,85 USD, 2026-11-27 |
| [JPMorgan Chase](https://www.sec.gov/Archives/edgar/data/19617/000162828026008131/0001628280-26-008131-index.htm) | 2025-12-31 | us-gaap, USD | 2026-02-13 | 322,96 USD, 2026-11-27 |
| [Walmart](https://www.sec.gov/Archives/edgar/data/104169/000010416926000055/0000104169-26-000055-index.htm) | 2026-01-31 | us-gaap, USD | 2026-03-13 | 133,13 USD, 2026-11-27 |
| [Caterpillar](https://www.sec.gov/Archives/edgar/data/18230/000001823026000008/0000018230-26-000008-index.htm) | 2025-12-31 | us-gaap, USD | 2026-02-13 | 561,74 USD, 2026-11-27 |
| [McDonald's](https://www.sec.gov/Archives/edgar/data/63908/000006390826000035/0000063908-26-000035-index.htm) | 2025-12-31 | us-gaap, USD | 2026-02-24 | 282,62 USD, 2026-11-27 |
| [Progressive](https://www.sec.gov/Archives/edgar/data/80661/000008066126000086/0000080661-26-000086-index.htm) | 2025-12-31 | us-gaap, USD | 2026-03-02 | 239,14 USD, 2026-11-27 |
| [Realty Income](https://www.sec.gov/Archives/edgar/data/726728/000072672826000011/0000726728-26-000011-index.htm) | 2025-12-31 | us-gaap, USD | 2026-02-25 | 60,51 USD, 2026-11-27 |
| [Chevron](https://www.sec.gov/Archives/edgar/data/93410/000009341026000078/0000093410-26-000078-index.htm) | 2025-12-31 | us-gaap, USD | 2026-02-24 | 212,45 USD, 2026-11-27 |
| [Rivian](https://www.sec.gov/Archives/edgar/data/1874178/000187417826000008/0001874178-26-000008-index.htm) | 2025-12-31 | us-gaap, USD | 2026-02-12 | 12,18 USD, 2026-11-27 |
| [Figma](https://www.sec.gov/Archives/edgar/data/1579878/000162828026009228/0001628280-26-009228-index.htm) | 2025-12-31 | us-gaap, USD | 2026-02-18 | 17,73 USD, 2026-11-27 |
| [Spotify](https://www.sec.gov/Archives/edgar/data/1639920/000162828026006874/0001628280-26-006874-index.htm) | 2025-12-31 | ifrs-full, EUR | 2026-02-10 | 616,46 USD, 2026-11-25 |
| [Shell](https://www.sec.gov/Archives/edgar/data/1306965/000162828026017024/0001628280-26-017024-index.htm) | 2025-12-31 | ifrs-full, USD | 2026-03-12 | 94,13 USD, 2026-11-25 |
| [L'Oréal](https://fr.ftp.opendatasoft.com/datadila/INFOFI/144/8888/01/FC144619472_20260318.zip) | 2025-12-31 | ifrs-full, EUR | 2026-03-18 | 100 EUR, prix d’essai |
| [BNP Paribas](https://fr.ftp.opendatasoft.com/datadila/INFOFI/303/8888/01/FC303619755_20260319.zip) | 2025-12-31 | ifrs-full, EUR | 2026-03-19 | 100 EUR, prix d’essai |
| [TotalEnergies](https://fr.ftp.opendatasoft.com/datadila/INFOFI/298/8888/01/FC298621412_20260327.zip) | 2025-12-31 | ifrs-full, USD | 2026-03-27 | 100 EUR, prix d’essai |
| [Air France-KLM](https://fr.ftp.opendatasoft.com/datadila/INFOFI/310/8888/01/FC310620743_20260324.xbri) | 2025-12-31 | ifrs-full, EUR | 2026-03-24 | 100 EUR, prix d’essai |

Les cours américains viennent de la SEC, avec un mois de retard. Pour les sociétés françaises, un **prix
d'essai de 100 €** remplace le cours : la licence d'Euronext impose des conditions à qui le republie, et
le calcul à vérifier est le même. Leurs multiples ci-dessous n'ont donc aucun sens économique.

Les données de la SEC sont dans le domaine public ; les comptes français viennent de la DILA
(info-financiere.gouv.fr), sous Licence Ouverte 2.0.

## Résultats

« Rapport » : calculé à la main depuis les chiffres imprimés. « Absent » : le moteur refuse de répondre.
« Sans objet » : le résultat n'aurait aucun sens. « Deux devises » et « certificat » : même à la main, le
calcul demande un taux de change, ou le nombre d'actions par certificat.

### Croissance des ventes

| Société | Rapport | Moteur | Écart |
|---|---:|---:|---:|
| Apple | 15,06 % | 15,06 % | 0 |
| Microsoft | 17,79 % | 17,79 % | 0 |
| JPMorgan Chase | 2,75 % | 2,75 % | 0 |
| Walmart | 4,73 % | 4,73 % | 0 |
| Caterpillar | 4,29 % | 4,29 % | 0 |
| McDonald's | 3,72 % | 3,72 % | 0 |
| Progressive | 16,32 % | 16,32 % | 0 |
| Realty Income | 9,07 % | 9,07 % | 0 |
| Chevron | −6,79 % | −6,79 % | 0 |
| Rivian | 8,39 % | 8,39 % | 0 |
| Figma | 40,96 % | 40,96 % | 0 |
| Spotify | 9,65 % | 9,65 % | 0 |
| Shell | −6,13 % | −6,13 % | 0 |
| L'Oréal | 1,30 % | 1,30 % | 0 |
| BNP Paribas | 4,90 % | — | absent |
| TotalEnergies | −6,22 % | −6,22 % | 0 |
| Air France-KLM | 4,92 % | 4,92 % | 0 |

### Marge opérationnelle

| Société | Rapport | Moteur | Écart |
|---|---:|---:|---:|
| Apple | 33,01 % | 33,01 % | 0 |
| Microsoft | 46,78 % | 46,78 % | 0 |
| Walmart | 4,18 % | 4,18 % | 0 |
| Caterpillar | 16,50 % | 16,50 % | 0 |
| McDonald's | 46,10 % | 46,10 % | 0 |
| Rivian | −66,55 % | −66,55 % | 0 |
| Figma | −122,23 % | −122,23 % | 0 |
| Spotify | 12,79 % | 12,79 % | 0 |
| L'Oréal | 19,04 % | 19,04 % | 0 |
| Air France-KLM | 6,07 % | 6,07 % | 0 |

### Marge nette

| Société | Rapport | Moteur | Écart |
|---|---:|---:|---:|
| Apple | 27,60 % | 27,60 % | 0 |
| Microsoft | 40,31 % | 40,31 % | 0 |
| JPMorgan Chase | 30,52 % | 30,52 % | 0 |
| Walmart | 3,07 % | 3,07 % | 0 |
| Caterpillar | 13,14 % | 13,14 % | 0 |
| McDonald's | 31,85 % | 31,85 % | 0 |
| Progressive | 12,90 % | 12,90 % | 0 |
| Realty Income | 18,41 % | 18,41 % | 0 |
| Chevron | 6,51 % | 6,51 % | 0 |
| Rivian | −67,68 % | −67,68 % | 0 |
| Figma | −118,44 % | −118,44 % | 0 |
| Spotify | 12,87 % | 12,87 % | 0 |
| Shell | 6,68 % | 6,68 % | 0 |
| L'Oréal | 13,91 % | 13,91 % | 0 |
| BNP Paribas | 23,87 % | — | absent |
| TotalEnergies | 6,52 % | 6,52 % | 0 |
| Air France-KLM | 4,83 % | 4,83 % | 0 |

### ROE

| Société | Rapport | Moteur | Écart |
|---|---:|---:|---:|
| Apple | 142,26 % | 142,26 % | 0 |
| Microsoft | 34,04 % | 34,04 % | 0 |
| JPMorgan Chase | 16,69 % | 16,69 % | 0 |
| Walmart | 22,97 % | 22,97 % | 0 |
| Caterpillar | 43,54 % | 43,54 % | 0 |
| McDonald's | sans objet | — | absent |
| Progressive | 40,45 % | 40,45 % | 0 |
| Realty Income | 2,70 % | 2,70 % | 0 |
| Chevron | 7,26 % | 7,26 % | 0 |
| Rivian | −65,36 % | −65,36 % | 0 |
| Figma | −99,83 % | −99,83 % | 0 |
| Spotify | 31,93 % | 31,93 % | 0 |
| Shell | 10,11 % | 10,11 % | 0 |
| L'Oréal | 18,00 % | 18,00 % | 0 |
| BNP Paribas | 9,64 % | 9,64 % | 0 |
| TotalEnergies | 11,28 % | 11,28 % | 0 |
| Air France-KLM | sans objet | — | absent |

### Croissance du bénéfice par action

| Société | Rapport | Moteur | Écart |
|---|---:|---:|---:|
| Apple | 20,38 % | 20,38 % | 0 |
| Microsoft | 31,60 % | 31,60 % | 0 |
| JPMorgan Chase | 1,37 % | 1,37 % | 0 |
| Walmart | 13,28 % | 13,28 % | 0 |
| Caterpillar | −14,69 % | −14,69 % | 0 |
| McDonald's | 4,92 % | 4,92 % | 0 |
| Progressive | 33,54 % | 33,54 % | 0 |
| Realty Income | 19,39 % | 19,39 % | 0 |
| Chevron | −31,79 % | −31,79 % | 0 |
| Rivian | sans objet | — | absent |
| Figma | sans objet | — | absent |
| Spotify | 91,09 % | 91,09 % | 0 |
| Shell | 18,58 % | — | absent |
| L'Oréal | −4,27 % | −4,27 % | 0 |
| BNP Paribas | 7,52 % | 7,52 % | 0 |
| TotalEnergies | −13,60 % | −13,60 % | 0 |
| Air France-KLM | 491,40 % | 491,40 % | 0 |

### Trésorerie disponible (millions)

| Société | Rapport | Moteur | Écart |
|---|---:|---:|---:|
| Apple | 136 056 | 136 056 | 0 |
| Microsoft | 66 987 | 66 987 | 0 |
| Walmart | 14 923 | 14 923 | 0 |
| Caterpillar | 8 918 | 8 918 | 0 |
| McDonald's | 7 186 | 7 186 | 0 |
| Chevron | 16 592 | 16 592 | 0 |
| Rivian | −2 489 | −2 489 | 0 |
| Figma | 237 | 237 | 0 |
| Spotify | 2 872 | 2 872 | 0 |
| Shell | 23 916 | — | absent |
| L'Oréal | 7 162 | — | absent |
| TotalEnergies | 10 390 | — | absent |
| Air France-KLM | 606 | — | absent |

### Capitalisation (milliards)

| Société | Rapport | Moteur | Écart |
|---|---:|---:|---:|
| Apple | 5 210,4 | 5 210,4 | 0 |
| Microsoft | 3 659,7 | 3 660,4 | 0,02 % |
| JPMorgan Chase | 871,0 | 870,8 | −0,03 % |
| Walmart | 1 061,4 | 1 068,0 | 0,62 % |
| Caterpillar | 261,4 | 261,4 | 0 |
| McDonald's | 200,8 | 202,5 | 0,84 % |
| Progressive | 140,1 | 140,6 | 0,36 % |
| Realty Income | 56,4 | 56,5 | 0,16 % |
| Chevron | 423,9 | 394,3 | −6,99 % |
| Rivian | 15,1 | 15,1 | −0,08 % |
| Figma | 9,3 | — | absent |
| Spotify | deux devises | — | absent |
| Shell | certificat | — | absent |
| L'Oréal | 53,4 | 53,4 | 0 |
| BNP Paribas | 110,2 | 118,8 | 7,85 % |
| TotalEnergies | deux devises | — | absent |
| Air France-KLM | 26,3 | 26,3 | 0 |

### Cours / bénéfice

| Société | Rapport | Moteur | Écart |
|---|---:|---:|---:|
| Apple | 39,93 | 39,93 | 0 |
| Microsoft | 27,46 | 27,46 | 0 |
| JPMorgan Chase | 16,13 | 16,13 | 0 |
| Walmart | 48,77 | 48,77 | 0 |
| Caterpillar | 29,86 | 29,86 | 0 |
| McDonald's | 23,65 | 23,65 | 0 |
| Progressive | 12,44 | 12,44 | 0 |
| Realty Income | 51,72 | 51,72 | 0 |
| Chevron | 32,04 | 32,04 | 0 |
| Rivian | sans objet | — | absent |
| Figma | sans objet | — | absent |
| Spotify | deux devises | — | absent |
| Shell | certificat | — | absent |
| L'Oréal | 8,74 | 8,74 | 0 |
| BNP Paribas | 9,72 | 9,72 | 0 |
| TotalEnergies | deux devises | — | absent |
| Air France-KLM | 18,18 | 18,18 | 0 |

### Cours / capitaux propres

| Société | Rapport | Moteur | Écart |
|---|---:|---:|---:|
| Apple | 46,48 | 46,48 | 0 |
| Microsoft | 8,27 | 8,27 | 0,02 % |
| JPMorgan Chase | 2,54 | 2,54 | −0,03 % |
| Walmart | 10,65 | 10,72 | 0,62 % |
| Caterpillar | 12,26 | 12,26 | 0 |
| McDonald's | sans objet | — | absent |
| Progressive | 4,62 | 4,64 | 0,36 % |
| Realty Income | 1,43 | 1,43 | 0,16 % |
| Chevron | 2,27 | 2,11 | −6,99 % |
| Rivian | 3,29 | 3,29 | −0,08 % |
| Figma | 6,12 | — | absent |
| Spotify | deux devises | — | absent |
| Shell | certificat | — | absent |
| L'Oréal | 1,53 | 1,53 | 0 |
| BNP Paribas | 0,88 | 0,95 | 7,85 % |
| TotalEnergies | deux devises | — | absent |
| Air France-KLM | 88,18 | 88,18 | 0 |

### Quelques ratios que les sociétés impriment elles-mêmes

| Société | Ratio | Imprimé | Moteur |
|---|---|---:|---:|
| Caterpillar | Marge opérationnelle | 16,5 % | 16,5 % |
| McDonald's | Marge opérationnelle | 46,1 % | 46,1 % |
| L'Oréal | Marge brute | 74,3 % | 74,3 % |
| Chevron | ROE | 7,3 % | 7,3 % |
| Walmart | Rentabilité de l'actif | 8,2 % | 8,2 % |
| JPMorgan Chase | Coefficient d'exploitation | 52 % | 52 % |
| Walmart, Chevron | Trésorerie disponible (millions) | 14 923 ; 16 592 | 14 923 ; 16 592 |

## Écarts expliqués

| Société | Indicateur | Raison |
|---|---|---|
| Chevron | Capitalisation, cours / capitaux propres (−7 %) | Hess a été payé en actions en juillet 2025. La moyenne de l'exercice en compte moins qu'au dernier jour. Avec les douze derniers mois, que l'application emploie d'abord, la moyenne est celle du dernier trimestre : 417 milliards, 2 % sous ce décompte de février |
| BNP Paribas | Capitalisation, cours / capitaux propres (+8 %) | Aucun nombre d'actions étiqueté. Il est déduit du bénéfice par action, dont la banque ôte d'abord les coupons de ses titres hybrides, qui ne sont pas étiquetés non plus |
| McDonald's, Walmart | Capitalisation (moins de 1 %) | Moyenne de l'exercice, alors que ces sociétés rachètent leurs actions |

## Absences expliquées

| Société | Indicateur | Raison |
|---|---|---|
| Shell, L'Oréal, TotalEnergies, Air France-KLM | Trésorerie disponible | Leurs investissements sont rangés sous une étiquette inventée par la société. La deviner exposerait à lire un autre chiffre |
| BNP Paribas | Ventes, croissance, marge | Même raison pour son produit net bancaire |
| Shell | Bénéfice par action | Seul celui des activités conservées est étiqueté. Essayé en secours, il a abîmé une quinzaine d'autres sociétés, et a été retiré |
| Shell | Cours et multiples | Le titre coté à New York vaut deux actions, ce que les fichiers de la SEC ne disent pas |
| Spotify, TotalEnergies | Cours et multiples | Comptes et cours dans deux devises. Aucun taux de change n'est encore branché |
| Figma | Capitalisation | Entrée en bourse en 2025 : la moyenne de l'exercice (337 millions) est loin du nombre réel (522 millions) |
| Figma, Rivian | Cours / bénéfice | Société en perte |
| McDonald's, Air France-KLM | ROE, ou cours / capitaux propres | Capitaux propres négatifs |

## Même chiffre, autre définition

Des sociétés publient un indicateur du même nom, calculé autrement. Le moteur garde une seule formule
pour toutes, sinon elles ne se compareraient plus.

| Société | Indicateur | Imprimé | Moteur | Différence de définition |
|---|---|---:|---:|---|
| BNP Paribas | ROE | 10,4 % | 9,6 % | La banque ôte ses titres hybrides et leurs coupons |
| JPMorgan Chase | ROE | 17 % | 16,7 % | Elle emploie la moyenne de chaque jour, le moteur celle du début et de la fin |
| Shell | Trésorerie disponible (millions) | 26 052 | absent | Elle ajoute les ventes d'actifs. Selon la formule du moteur : 23 916 |
| Figma | Trésorerie disponible (millions) | 242,7 | 237,4 | Elle laisse de côté 5,2 millions d'achats de brevets et de marques |
| Spotify | Trésorerie disponible (millions) | 2 874 | 2 872 | Elle ajoute la variation de l'argent bloqué |
| Walmart | Marge opérationnelle | 4,2 % des ventes nettes | 4,18 % | Le moteur part de toutes ses ventes, abonnements compris |
| Chevron | Ventes (millions) | 184 432 | 189 031 | Le moteur lit le total, autres produits compris |
| TotalEnergies | Ventes (millions) | 182 344 hors accises | 201 196 | Le moteur lit le chiffre d'affaires, accises comprises |
| JPMorgan Chase | Prêts sur dépôts | 58 % | 57 % | Le moteur part des prêts après provisions |

Un cas reste imparfait : la dette de **Caterpillar** (36,2 milliards au lieu de 43,3), car la part à
rembourser dans l'année n'est étiquetée que par filiale. Le chiffre est marqué « estimé ».

## Ce que la validation a changé

| Défaut trouvé | Où | Correction |
|---|---|---|
| Actions préférentielles non lues, sans aucun signal : ROE de 15,8 % au lieu de 16,7 % | JPMorgan Chase | Deux étiquettes de plus. Si le bénéfice révèle des actions préférentielles absentes du bilan, le résultat est marqué « estimé » |
| Logiciels développés par la société oubliés dans les investissements | Figma | Nouveau chiffre `capex_software`, ajouté aux investissements |
| Capitalisation calculée sur 337 millions d'actions au lieu de 522 | Figma | La moyenne d'un exercice où elle a bougé de plus d'un quart est refusée |
| Quatrième trimestre faux : la société a daté de travers une colonne de son rapport suivant | FitLife Brands | Les quatre trimestres d'un exercice doivent retomber sur l'exercice publié, à 1 % près. Sinon le dernier est retiré, et les douze mois qui le contiennent aussi |

Le quatrième vient d'un contrôle sur **toutes** les sociétés américaines : là où douze mois finissent le
même jour qu'un exercice, leurs montants doivent être égaux. Sur 8 806 couples et 184 653 montants,
99,3 % l'étaient déjà. À étiquette égale, 363 montants de 191 sociétés manquaient de plus de 1 %, dont 93
entraient dans des comptes montrés aujourd'hui. Il n'en reste aucun.

Pour le nombre d'actions, la limite d'un quart vient d'une mesure sur toutes les sociétés dont les deux
nombres sont connus. Si la moyenne a grandi de moins de 10 %, elle est fausse de plus de 20 % dans 3 % des
cas. Entre un quart et la moitié de hausse, dans 28 %. Au-delà du double, dans 71 %.

## Ce que couvrent les tests

| Demande | Où | Portée |
|---|---|---|
| Chaque formule, cas normal | `test_portfolio_metrics`, `test_portfolio_balance`, `test_portfolio_valuation` | Les 65 indicateurs : une valeur attendue calculée de tête, et chaque formule écrite est refaite par un autre calculateur |
| Diviseur nul ou négatif, perte, capitaux négatifs | Les mêmes | Une raison nommée à la place du résultat |
| Chiffre absent, infini ou refusé | Les mêmes, `test_portfolio_published` | Jamais zéro |
| Valeurs extrêmes | `test_portfolio_properties` | Montants tirés au hasard, du millième à mille milliards |
| Devises, périodes, durées différentes | `test_portfolio_metrics`, `test_portfolio_valuation` | Refus, ou taux donné et cité |
| Identités comptables | `test_portfolio_properties` | DuPont, trésorerie libre, capitalisation = prix × actions, croissance, sur des comptes tirés au hasard |
| Douze mois et exercice | `test_portfolio_metrics` | Les trimestres retombent sur l'année, sinon le chiffre est retiré |
| Rien de publié après la date demandée | `test_portfolio_metrics`, `test_portfolio_valuation`, `test_portfolio_profile` | Comptes et cours |
| Métiers, comparaisons, anomalies, constats | `test_portfolio_sectors`, `test_portfolio_comparison`, `test_portfolio_insights` | Chaque constat porte ses montants |
| Vraies sociétés | `test_portfolio_reference` | 17 rapports : IFRS et US GAAP, banque, assureur, foncière, industrie, technologie, pertes, capitaux négatifs, historique d'un seul exercice |
| Fiche exportée | `test_portfolio_profile` | Les indicateurs des 17 sociétés sont refaits à partir du seul document |

## Ce que le moteur sait calculer, sur toutes les vraies sociétés

Part des sociétés qui obtiennent une valeur, parmi celles dont le métier admet l'indicateur. Mesure du
26 décembre 2026 sur 6 300 fiches : 5 481 sociétés en norme américaine, 539 aux normes IFRS cotées aux
États-Unis, 280 françaises. Une part basse vient surtout des chiffres que les sociétés n'étiquettent pas,
et pour les croissances du bénéfice, des sociétés en perte. Les coquilles sans activité sont comptées.

| Famille | Indicateur | Norme américaine | IFRS, États-Unis | France |
|---|---|---:|---:|---:|
| Rentabilité | Marge brute | 46 % | 66 % | 28 % |
|  | Marge opérationnelle | 59 % | 61 % | 71 % |
|  | EBITDA (résultat opérationnel + amortissements) | 52 % | 56 % | 53 % |
|  | Marge d'EBITDA | 47 % | 51 % | 47 % |
|  | Marge nette | 69 % | 82 % | 79 % |
|  | Rentabilité de l'actif (ROA) | 96 % | 99 % | 100 % |
|  | Rentabilité des capitaux propres (ROE) | 77 % | 90 % | 90 % |
|  | Rentabilité du capital investi (ROIC) | 25 % | 39 % | 32 % |
|  | Rotation de l'actif | 71 % | 82 % | 81 % |
|  | Rotation des stocks | 35 % | 50 % | 22 % |
|  | Rotation des créances | 60 % | 78 % | 72 % |
|  | Poids de la recherche | 29 % | 36 % | 17 % |
|  | Poids des salaires en actions | 56 % | 52 % | 35 % |
|  | Coefficient d'exploitation | 71 % | 0 % | — |
|  | Marge d'intérêt sur l'actif | 78 % | 60 % | — |
|  | Sinistres sur primes | 34 % | 0 % | — |
|  | Levier financier | 77 % | 89 % | 90 % |
|  | Poids de l'impôt | 41 % | 56 % | 47 % |
|  | Poids des intérêts | 33 % | 46 % | 37 % |
| Croissance | Croissance des ventes sur un an | 64 % | 81 % | 80 % |
|  | Croissance du résultat opérationnel | 28 % | 40 % | 60 % |
|  | Croissance du bénéfice | 39 % | 49 % | 65 % |
|  | Croissance du bénéfice par action | 37 % | 43 % | 55 % |
|  | Croissance de la trésorerie d'exploitation | 36 % | 57 % | 76 % |
|  | Croissance de la trésorerie libre | 20 % | 36 % | 26 % |
|  | Croissance annuelle moyenne des ventes sur trois ans | 62 % | 60 % | 0 % |
|  | Croissance annuelle moyenne des ventes sur cinq ans | 48 % | 43 % | 0 % |
|  | Croissance annuelle moyenne du bénéfice sur trois ans | 34 % | 37 % | 0 % |
|  | Croissance annuelle moyenne du bénéfice sur cinq ans | 26 % | 25 % | 0 % |
|  | Accélération des ventes | 55 % | 75 % | 2 % |
|  | Variation de la marge opérationnelle | 53 % | 60 % | 71 % |
|  | Croissance de l'EBITDA | 27 % | 38 % | 42 % |
|  | Croissance de l'actif | 92 % | 99 % | 100 % |
|  | Croissance du goodwill | 44 % | 39 % | 70 % |
|  | Croissance de la dette | 34 % | 57 % | 58 % |
|  | Croissance des créances clients | 62 % | 85 % | 81 % |
|  | Croissance des stocks | 45 % | 65 % | 71 % |
| Liquidité | Liquidité générale | 92 % | 94 % | 80 % |
|  | Liquidité réduite | 59 % | 82 % | 67 % |
|  | Liquidité immédiate | 77 % | 94 % | 82 % |
|  | Fonds de roulement | 92 % | 94 % | 80 % |
|  | Prêts sur dépôts | 53 % | 35 % | — |
| Solvabilité | Dette / capitaux propres | 40 % | 60 % | 54 % |
|  | Dette / actif | 46 % | 62 % | 58 % |
|  | Dette / capital | 44 % | 62 % | 56 % |
|  | Dette nette | 41 % | 62 % | 58 % |
|  | Dette nette / EBITDA | 19 % | 31 % | 25 % |
|  | Couverture des intérêts | 41 % | 68 % | 41 % |
|  | Prêts en difficulté | 45 % | 0 % | — |
| Trésorerie | Trésorerie libre | 50 % | 81 % | 42 % |
|  | Marge de trésorerie libre | 45 % | 70 % | 35 % |
|  | Bénéfice encaissé | 39 % | 53 % | 66 % |
|  | Bénéfice transformé en trésorerie libre | 27 % | 45 % | 28 % |
|  | Poids des investissements | 50 % | 73 % | 38 % |
|  | Bénéfice non encaissé | 82 % | 95 % | 95 % |
| Valorisation | Capitalisation | 67 % | 19 % | 70 % |
|  | Valeur d'entreprise | 32 % | 13 % | 42 % |
|  | Cours / bénéfice (PER) | 40 % | 16 % | 58 % |
|  | Cours / capitaux propres (P/B) | 60 % | 18 % | 65 % |
|  | Cours / ventes (P/S) | 53 % | 18 % | 63 % |
|  | Valeur d'entreprise / EBITDA | 16 % | 7 % | 16 % |
|  | Valeur d'entreprise / ventes | 28 % | 13 % | 36 % |
|  | Rendement de la trésorerie libre | 37 % | 17 % | 33 % |
|  | Rendement du dividende | 25 % | 10 % | 64 % |

Les indicateurs réservés aux banques et aux assureurs ne sont pas donnés pour la France, où le métier de
la plupart des sociétés est inconnu. La croissance depuis le trimestre précédent n'existe que sur un
trimestre : elle n'est pas dans ce tableau.

## Vitesse et mémoire

Mesurées sur le PC de développement, avec les vrais fichiers.

| Mesure | Valeur |
|---|---|
| Lire les comptes d'une société, déjà téléchargés | 4 ms (5 ms pour les plus longues) |
| Calculer sa fiche | 11 ms (17 ms) |
| L'écrire en document | 8 ms (13 ms) |
| Comparer à ses semblables | De 0,1 à 0,9 seconde, pour lire et mesurer jusqu'à 88 sociétés |
| Mémoire d'une fiche | 2,2 Mo |
| Taille du document | 370 Ko, 860 Ko au plus |
| Toutes les sociétés, sur huit cœurs | 38 secondes |
| Indicateurs avec une valeur, par société américaine | 43, dont 5 estimés ; 27 de confiance forte |
| Indicateurs sans valeur, par société américaine | 56 : 32 indisponibles, 15 sans objet pour le métier, 8 sans signification, 1 faute d'historique |

Les indicateurs sont comptés deux fois : sur douze mois et sur le dernier trimestre.

**Aucun cache.** Une fiche se refait en un quarantième de seconde : la garder ferait courir le risque de
montrer un ancien chiffre, sans rien accélérer de visible. Il n'y a donc ni règle d'effacement à écrire,
ni taux de réussite à mesurer. Le calcul est déjà par société : une nouvelle édition des fichiers ne fait
rien recalculer tant qu'une fiche n'est pas ouverte.

**Aucun coût.** Ni service payant, ni serveur, ni bibliothèque de plus pour l'application.

## Limites

- Le quatrième contrôle ne voit rien si l'exercice et les trimestres portent deux étiquettes différentes.
- Un exercice et ses trimestres faux ensemble, de la même façon, passeraient.
- La validation porte sur les comptes annuels. Les douze derniers mois reposent sur le contrôle général
  ci-dessus, et non sur une lecture à l'œil.
- Les comptes français ne couvrent que l'année : il n'y a pas de fichier officiel pour les semestres.

## Refaire la comparaison

```bash
pytest tests/test_portfolio_reference.py
```
