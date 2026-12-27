# Moteur d'analyse financière : audit des données

Ce que contiennent vraiment les rapports des sociétés, mesuré le 26 décembre 2026 avant d'écrire le
moteur. Tout vient des sources déjà lues par la tâche de nuit du Portfolio, gratuites.

**En bref**

- Le bilan, le compte de résultat et le tableau de flux nécessaires aux ratios classiques sont
  **déjà dans les fichiers téléchargés** : il suffisait de lire plus d'étiquettes.
- Trois données demandent une source de plus : le **secteur** des sociétés américaines (fichier
  gratuit de la SEC), les **taux de change**, et le **nombre d'actions** des sociétés françaises.
- La dette n'est reconnaissable que chez **54 à 62 %** des sociétés, les amortissements chez **58 à
  68 %**. Le moteur doit donc savoir dire « non disponible », et pas seulement calculer.
- Un rapport ne donne que deux ou trois exercices. La croissance sur trois et cinq ans demande de
  relier les rapports successifs d'une société, déjà présents dans le fichier de la SEC.

## Comment c'est mesuré

| Colonne | Rapports lus |
|---|---|
| US annuel | Dernier rapport annuel de 5 456 sociétés cotées aux États-Unis, norme US GAAP |
| US trimestriel | Dernier rapport 10-Q de 5 163 d'entre elles |
| IFRS, États-Unis | Dernier rapport annuel de 388 groupes étrangers cotés à New York, norme IFRS |
| IFRS, France | Les 288 rapports français publiés par la tâche de nuit |

Le pourcentage est la part des rapports où au moins une des étiquettes officielles retenues existe à
la clôture, pour le groupe entier. C'est un maximum : un chiffre présent peut ensuite être refusé par
un contrôle. Les groupes étrangers n'étiquettent pas leurs trimestres, et les rapports semestriels
français ne sont pas étiquetés : **il n'y a pas de trimestres en IFRS**.

Classes, celles du cahier des charges :

1. disponible et fiable ;
2. disponible avec des limites ;
3. présent dans les sources actuelles, à extraire ;
4. demande une nouvelle source gratuite ;
5. impossible à obtenir aujourd'hui.

« Retenu » veut dire : ajouté aux fichiers communs par ce travail, parce qu'un indicateur s'en sert.

## Chiffres déjà lus avant ce travail

| Chiffre | US annuel | US trimestriel | IFRS, États-Unis | IFRS, France | Classe | Remarque |
|---|---|---|---|---|---|---|
| Ventes | 80 % | 76 % | 78 % | 81 % | 2 | Absentes surtout chez les banques, les laboratoires sans produit et les coquilles |
| Résultat opérationnel | 79 % | 80 % | 70 % | 89 % | 2 | Pas de définition commune en US GAAP, ni en IFRS avant 2027 |
| Bénéfice total | 49 % | 47 % | 97 % | 100 % | 1 | En US GAAP, étiqueté seulement s'il y a des minoritaires |
| Bénéfice du groupe | 93 % | 96 % | 56 % | 93 % | 1 | |
| Bénéfice des actions ordinaires | 34 % | 33 % | 29 % | 1 % | 2 | Étiqueté surtout s'il y a des actions préférentielles |
| BPA de base | 87 % | 86 % | 88 % | 91 % | 2 | Non corrigé des divisions d'actions après publication |
| BPA dilué | 86 % | 85 % | 86 % | 90 % | 2 | Idem |
| Moyenne diluée d'actions | 87 % | 85 % | 73 % | 16 % | 2 | Lue seulement pour les trimestres américains jusqu'ici |
| Trésorerie d'exploitation | 95 % | 97 % | 94 % | 95 % | 1 | Les intérêts payés n'y sont pas toujours en IFRS |
| Trésorerie d'investissement | 89 % | 88 % | 94 % | 95 % | 1 | |
| Trésorerie de financement | 94 % | 95 % | 96 % | 96 % | 1 | |
| Total de l'actif | 100 % | 100 % | 100 % | 100 % | 1 | |
| Total du passif | 98 % | 98 % | 90 % | 96 % | 1 | Sert de contrôle d'équilibre |
| Capitaux propres totaux | 35 % | 32 % | 97 % | 99 % | 1 | En US GAAP, étiquetés seulement s'il y a des minoritaires |
| Capitaux propres du groupe | 94 % | 93 % | 53 % | 92 % | 1 | |
| Trésorerie au bilan | 80 % | 77 % | 96 % | 93 % | 2 | Les banques américaines utilisent une autre étiquette |
| Carnet de commandes | 14 % | 13 % | — | — | 2 | Aucune étiquette équivalente en IFRS |
| Goodwill | 50 % | 49 % | 42 % | 77 % | 1 | Lu seulement pour les trimestres américains jusqu'ici |

## Chiffres qui manquaient

### Compte de résultat

| Chiffre | US annuel | US trimestriel | IFRS, États-Unis | IFRS, France | Classe | Décision |
|---|---|---|---|---|---|---|
| Marge brute publiée | 42 % | 38 % | 46 % | 18 % | 3 | Retenu. Beaucoup de groupes français présentent leurs charges par nature : elle n'existe pas |
| Coût des ventes | 51 % | 47 % | 56 % | 26 % | 3 | Retenu. Ventes moins coût redonne la marge brute publiée dans 95 à 97 % des cas : calcul marqué « estimé » |
| Recherche et développement | 41 % | 34 % | 40 % | 18 % | 3 | Retenu |
| Frais commerciaux et administratifs | 81 % | 81 % | 83 % | 35 % | 3 | Non retenu : aucun indicateur prévu ne s'en sert |
| Amortissements | 68 % | 65 % | 67 % | 58 % | 3 | Retenu. Additionner « amortissement » et « incorporels » ne redonne le total que dans 59 % des cas : ce calcul n'est pas fait |
| EBITDA publié | — | — | — | — | 5 | Aucune étiquette officielle : calculé, voir l'architecture |
| Produits d'intérêts | 37 % | 35 % | 53 % | 53 % | 3 | Non retenu : périmètre trop variable |
| Charges d'intérêts | 54 % | 51 % | 87 % | 50 % | 3 | Retenu, avec réserve : en IFRS, l'étiquette courante est « coûts financiers », plus large |
| Résultat avant impôt | 82 % | 74 % | 89 % | 63 % | 3 | Retenu |
| Impôt sur les bénéfices | 82 % | 75 % | 87 % | 99 % | 3 | Retenu |
| Activités abandonnées | 8 % | 7 % | 11 % | 29 % | 3 | Retenu : signale un bénéfice qui ne se répétera pas |

### Bilan

| Chiffre | US annuel | US trimestriel | IFRS, États-Unis | IFRS, France | Classe | Décision |
|---|---|---|---|---|---|---|
| Actif à moins d'un an | 82 % | 81 % | 87 % | 75 % | 3 | Retenu. Absent chez les banques et les assureurs, c'est normal |
| Dettes à moins d'un an | 82 % | 80 % | 86 % | 76 % | 3 | Retenu |
| Total des dettes et provisions | 89 % | 89 % | 88 % | 25 % | 3 | Retenu. Permet de prouver qu'il n'y a pas de minoritaires |
| Dette totale, d'un seul tenant | 8 % | 7 % | 48 % | 1 % | 3 | Retenu |
| Dette à plus d'un an | 48 % | 46 % | 47 % | 54 % | 3 | Retenu |
| Dette à moins d'un an | 38 % | 35 % | 53 % | 55 % | 3 | Retenu |
| *Au moins une étiquette de dette* | 54 % | 51 % | 62 % | 60 % | 2 | Sans étiquette, impossible de distinguer « pas de dette » de « dette rangée ailleurs » |
| Loyers à payer | 75 % | 42 % | 83 % | 55 % | 3 | Retenu en IFRS, où ils sont exclus de l'EBITDA |
| Créances clients | 61 % | 57 % | 77 % | 76 % | 3 | Retenu |
| Stocks | 43 % | 41 % | 58 % | 68 % | 3 | Retenu |
| Placements à court terme | 21 % | 19 % | 35 % | 35 % | 3 | Retenu. Une absence ne prouve pas qu'il n'y en a pas |
| Fournisseurs | 72 % | 71 % | 83 % | 78 % | 3 | Non retenu |
| Autres actifs à moins d'un an | 68 % | 65 % | 31 % | 27 % | 3 | Non retenu : fourre-tout non comparable |
| Autres dettes à moins d'un an | 58 % | 56 % | 30 % | 34 % | 3 | Non retenu, même raison |
| Intérêts minoritaires | 35 % | 32 % | 49 % | 86 % | 2 | Calculé : capitaux totaux moins capitaux du groupe |
| Actions préférentielles | 47 % | 47 % | 2 % | 0 % | 3 | Retenu en US GAAP, sous quatre étiquettes : les grandes banques emploient les deux plus rares. Aucune étiquette de bilan fiable en IFRS |
| Bénéfices mis en réserve | 96 % | 96 % | 79 % | 7 % | 3 | Non retenu |
| Incorporels hors goodwill | 57 % | 52 % | 46 % | 81 % | 3 | Non retenu |

### Trésorerie

| Chiffre | US annuel | US trimestriel | IFRS, États-Unis | IFRS, France | Classe | Décision |
|---|---|---|---|---|---|---|
| Investissements corporels, ou total | 70 % | 66 % | 79 % | 42 % | 3 | Retenu. Plus de la moitié des groupes français utilisent une étiquette maison |
| Investissements incorporels à part | 12 % | 6 % | 33 % | 20 % | 3 | Retenu, ajouté aux investissements quand il est publié |
| Logiciels développés | 6 % | 5 % | — | — | 3 | Retenu, ajouté aux investissements. Une société en publie parfois une ligne à part de ses brevets |
| Rachats de sociétés | 23 % | 20 % | 27 % | 36 % | 3 | Non retenu |
| Ventes de sociétés | 8 % | 6 % | 14 % | 23 % | 3 | Non retenu |
| Salaires payés en actions | 75 % | 73 % | 65 % | 38 % | 3 | Retenu |
| Dividendes versés | 32 % | 31 % | 40 % | 75 % | 3 | Retenu |
| Dividende par action | 20 % | 22 % | 6 % | 40 % | 3 | Retenu |
| Rachats d'actions | 38 % | 37 % | 32 % | 23 % | 3 | Non retenu |
| Emprunts reçus | 34 % | 29 % | 37 % | 66 % | 3 | Non retenu : dizaines d'étiquettes, total incertain |
| Emprunts remboursés | 34 % | 32 % | 44 % | 61 % | 3 | Non retenu, même raison |

### Banques et assurances

Part des seules 332 banques et 133 assurances américaines.

| Chiffre | Part | Classe | Décision |
|---|---|---|---|
| Revenu net d'intérêts | 97 % des banques | 3 | Retenu |
| Autres revenus, et frais généraux | 97 % des banques | 3 | Retenu |
| Dépôts des clients | 95 % des banques | 3 | Retenu |
| Crédits nets | 67 % des banques sous une étiquette | 3 | Retenu |
| Ratio de solvabilité (CET1) | — | 5 | Chiffre réglementaire, absent des étiquettes du groupe |
| Primes acquises | 73 % des assurances | 3 | Retenu |
| Sinistres | 62 % des assurances | 3 | Retenu |
| Ratio combiné | — | 5 | Les frais de souscription n'ont pas d'étiquette commune |

Les loyers encaissés sont publiés par 8 % des sociétés en norme américaine (classe 3). Retenus : ils
servent à repérer un loueur, et des ventes qui n'en sont qu'une partie.

### Marché

| Chiffre | Disponible | Classe | Décision |
|---|---|---|---|
| Cours, France | Euronext, chaque séance ; 271 des 288 sociétés | 1 | Utilisé |
| Cours, États-Unis, en dollars | Prix de référence de la SEC : 5 290 des 5 992 sociétés en ont un depuis le 1er novembre. Publiés avec deux à quatre semaines de retard, et ce ne sont pas des clôtures | 2 | Utilisé, toujours daté et marqué « estimé » |
| Cours, États-Unis, en euros | Sparcero, 2 120 titres, chaque jour | 2 | Utilisable seulement avec un taux de change |
| Taux de change | Absent | 4 | Le moteur sait convertir avec un taux fourni, daté et sourcé ; aucun taux n'est lu aujourd'hui. La Banque centrale européenne en publie chaque jour |
| Nombre d'actions, États-Unis | 72 % à la clôture, moyenne diluée pour 87 % | 2 | Retenu. L'étiquette disparaît quand une société a plusieurs sortes d'actions |
| Nombre d'actions, France | 16 % | 4 | Les déclarations mensuelles officielles existent, en PDF. En attendant : bénéfice divisé par bénéfice par action, marqué « estimé » |
| Capitalisation | Calculée | 2 | Prix multiplié par le nombre d'actions de la bonne date |
| Flottant | Absent | 5 | |
| Divisions d'actions | États-Unis : `price-jumps-us` | 2 | Un saut de prix inexpliqué depuis la clôture interdit la capitalisation |
| Certificats américains (ADR) | Le nombre d'actions par certificat n'est publié nulle part sous forme étiquetée | 5 | Pas de capitalisation pour un certificat. Une action étrangère cotée directement à New York en a une |
| Historique des dividendes | Montant annuel seulement | 2 | |
| Secteur, États-Unis | Code SIC dans un fichier trimestriel de la SEC : 7 097 sociétés | 4 | Ajouté : `companies-us` |
| Secteur, France | Absent des rapports étiquetés | 4 | Banques et assurances reconnues à leurs comptes ; les autres restent « secteur inconnu » |

## Vérifications faites sur ces rapports

Chaque règle du moteur a d'abord été essayée sur les rapports réels.

| Question | Résultat |
|---|---|
| Ventes − coût des ventes = marge brute publiée ? | Oui à 0,5 % près pour 97,3 % des 1 128 sociétés avec `CostOfRevenue`, 95,1 % des 1 083 avec `CostOfGoodsAndServicesSold` |
| Dette à plus d'un an + part à moins d'un an = dette longue totale ? | À 1 % près pour 81 % des 868 sociétés, à 5 % près pour 91 % |
| Dette publiée d'un seul tenant = somme des morceaux ? | À 5 % près pour 83 % des 182 sociétés (US GAAP), 93 % des 68 (IFRS) |
| Actif = dettes + capitaux du groupe, donc aucun minoritaire ? | Prouvé pour 2 754 sociétés américaines qui n'étiquettent pas de minoritaires |
| Avant impôt − impôt = bénéfice ? | À 1 % près pour 90 % des 3 890 sociétés ; le reste a des activités abandonnées ou des sociétés mises en équivalence |
| Nombre d'actions au bilan et en première page du rapport : proches ? | À 5 % près pour 90 % des 3 418 sociétés |
| Une charge est-elle toujours écrite en positif ? | Presque : 36 charges d'intérêts négatives sur 1 850. Un chiffre au signe impossible est refusé |

## Après la phase 1 : ce qui a changé dans les fichiers communs

Les vrais rapports ont été relus en entier avec le nouveau code : 5 951 sociétés américaines à
l'année, 5 099 au trimestre, 288 françaises.

| Contrôle | Résultat |
|---|---|
| Chiffres déjà publiés avant, redonnés à l'identique | 178 447 sur 178 447 (États-Unis, années), 396 335 sur 396 342 (trimestres), 7 706 sur 7 706 (France) |
| Chiffres en plus | 207 710, 1 017 430 et 7 488 |
| Sociétés perdues | Aucune |
| Sociétés avec six exercices de suite | 4 366 sur 5 951, contre trois au plus avant |
| Chiffres anciens non repris, car mesurés autrement depuis | 27 972 : l'historique de ce chiffre s'arrête là |
| Charges au signe impossible, refusées | 421 à l'année, 1 685 au trimestre |
| Taille des fichiers | Années : 1,3 → 4,9 Mo ; trimestres : 2,7 → 8,8 Mo ; France : 0,1 Mo |

Les sept chiffres de trimestre disparus avaient été publiés **avant** la fin de leur période : une
échéance de dette ou une année mal tapée. Deux sociétés perdaient à cause d'eux la bonne date de
publication. Un tel chiffre est maintenant ignoré.

**Ventes partielles.** Les premiers ratios calculés sur toutes les sociétés ont fait ressortir des
ventes trop petites : un loueur qui n'étiquette que ses honoraires, une banque que ses commissions. Des
ventes inférieures à la moitié des loyers encaissés, des primes ou du revenu net d'intérêts sont
maintenant refusées (`below_part`) : 109 à l'année, dont 21 dans le dernier exercice d'une société, et
250 au trimestre, dont 16. Les autres chiffres de ces sociétés restent. Un résultat opérationnel plus
grand que les ventes ne suffit pas à refuser : c'est souvent un vrai gain, il donne une réserve.

**Dette, créances, trésorerie.** Les premiers ratios de dette ont fait ressortir trois défauts :

| Constat | Correction |
|---|---|
| Des sociétés, dont Apple, publient leurs billets de trésorerie sans le total des emprunts courts | Trois étiquettes de plus : 359 exercices complétés |
| Une société sur cinq sans emprunt court trouvé en a sous une étiquette au sens flou (« notes payable ») | Lue à part (`other_current_debt`), jamais additionnée : elle rend la dette « estimée » |
| Des créances de 16 millions chez Duke Energy, qui en a 4,2 milliards | Créances inférieures à la moitié d'une étiquette plus large : refusées, dans 26 sociétés |

La trésorerie manque à 1 074 sociétés américaines, surtout des banques et des coquilles. Deux étiquettes
de secours ont été essayées et **écartées** : l'une comprend l'argent bloqué (plus d'un quart d'écart
dans 12 % des cas), l'autre n'est parfois qu'une petite partie (250 millions au lieu de 5,5 milliards
chez Target).

**Placements.** Une société range ses placements de moins d'un an sous une étiquette ou une autre : titres
négociables, obligations, titres gardés jusqu'à l'échéance, ou un seul total avec la trésorerie. La
première version n'en lisait qu'une partie : la dette nette de NVIDIA était de +3,3 milliards de dollars au
lieu de −21,1. Toutes sont lues depuis le 27 décembre 2026, et le total n'est employé que s'il dépasse la
trésorerie. Sur 5 593 sociétés, 18 montants changent et 37 de plus sont dits approchés. Les actions
cotées qu'une société détient ne sont jamais déduites : elles donnent une réserve si elles pèsent plus de
5 % de ses fonds.

**Étiquettes essayées pendant la validation, puis écartées.**

| Étiquette | Pourquoi |
|---|---|
| Bénéfice par action des seules activités conservées, en secours | Contredit le bénéfice publié dans une quinzaine de sociétés : leur dernier rapport était refusé en entier |
| Tableau des remboursements de dette par année, pour la part due dans l'année | À 5 % près dans 81 % des cas seulement, et utile à 58 sociétés |

## Ce que permettent les cours

Essai avec les vrais cours du 25 décembre 2026 : 5 677 sociétés ont à la fois un cours et douze mois de
comptes publiés avant lui. Les certificats étrangers sont refusés.

| Indicateur | France (271) | États-Unis, norme américaine (4 904) | États-Unis, IFRS (502) |
|---|---|---|---|
| Capitalisation | 73 % | 75 % | 20 % |
| Cours / bénéfice | 60 %, et 26 % en perte | 44 %, et 32 % en perte | 16 % |
| Cours / capitaux propres | 68 % | 67 % | 19 % |
| Valeur d'entreprise | 41 % | 34 % | 13 % |
| Valeur d'entreprise / EBITDA | 15 % | 17 % | 7 % |
| Rendement du dividende | 67 % | 28 % | 11 % |

Presque tout est marqué « estimé » aux États-Unis, car le prix de la SEC n'est pas une clôture. Les
premières causes de refus y sont un saut de prix inexpliqué (722 sociétés), un titre qui est ou peut être
un certificat (391), un nombre d'actions absent (environ 220) ou non confirmé (environ 100) et des comptes dans une autre devise que le
dollar (133). Pour la valeur d'entreprise, c'est la dette, introuvable dans une société sur trois.

Les valeurs médianes sont celles qu'on attend d'un marché : 19 fois le bénéfice aux États-Unis et 17 en
France ; 1,9 et 1,4 fois les capitaux propres.

## Ce que trouvent les anomalies

Dernier exercice de 6 239 sociétés, et derniers trimestres de 5 099.

| Règle | Vérifiable | Signalées, parmi les vérifiables |
|---|---|---|
| Les ventes montent, la marge baisse | 65 % | 17 % |
| Le bénéfice monte, l'argent encaissé baisse | 37 % | 10 % |
| La dette grandit plus vite que l'EBITDA | 19 % | 26 % |
| Le goodwill grandit bien plus vite que l'actif | 47 % | 9 % |
| Les créances grandissent plus vite que les ventes | 58 % | 24 % |
| Les stocks grandissent plus vite que les ventes | 43 % | 17 % |
| Le bénéfice par action n'évolue pas comme le bénéfice | 38 % | 27 % |
| Trésorerie libre négative depuis plusieurs exercices | 67 % | 34 % |
| La marge baisse depuis plusieurs trimestres | 56 % | 13 % |

« Le bénéfice monte » et « bénéfice par action » ne se vérifient pas pour une société en perte : quatre
sociétés américaines sur dix le sont. La dette manque dans une société sur deux.

## Métiers et comparaisons

**Métiers reconnus**, sur 5 951 sociétés américaines : industrie 1 914, autre 1 802, technologie 766,
banque 373, commerce 256, immobilier 251, crédit et gestion 216, énergie 187, assurance 107, inconnu 79.

**Nature des titres.** La description de la SEC tranche pour 4 711 des 7 727 titres : 4 296 actions, 415
certificats. Les 3 016 autres sont mal décrits. Ils comptent pour des actions si la société est américaine
ou canadienne ; sinon la capitalisation est refusée. Cette prudence en prive 77 sociétés, dont SLB, qui
cote pourtant ses vraies actions.

| Métier | Indicateurs propres, part des sociétés où ils se calculent |
|---|---|
| Banque | Coefficient d'exploitation 75 %, marge d'intérêt 90 %, prêts sur dépôts 61 %, prêts en difficulté 46 % |
| Assurance | Sinistres sur primes 54 % |
| Technologie | Recherche 65 %, salaires en actions 71 % |
| Commerce | Rotation des stocks 53 %, des créances 68 % |
| Industrie | Fonds de roulement 96 %, rotation de l'actif 72 %, ROIC 25 % |
| Immobilier | Dette sur actif 58 %, dette nette / EBITDA 20 % |
| Énergie | Dette nette 64 %, investissements 45 % |

**Cherchés et écartés** : le ratio CET1 n'est étiqueté que par 30 % des banques ; la moyenne des actifs
portant intérêt, les réserves, la production, le FFO et le taux d'occupation par presque personne ; le
nombre de magasins par 20 % des commerces.

## Trous connus

- **Douze derniers mois.** 4 283 des 5 099 sociétés à trimestres les ont. Pour 633, il manque un quatrième
  trimestre : il s'obtient par soustraction, et la tâche de nuit refuse ce calcul quand la société a
  corrigé ses comptes entre-temps (Tesla, Bank of America). Le dernier exercice sert alors à la place.
- **Une société qui change de numéro à la SEC** perd ses comptes : Exxon a créé une nouvelle société mère,
  ses anciens rapports restent sous l'ancien numéro.
- **Des comptes sortis après le dernier cours connu** ne sont pas valorisés. Le prix de la SEC a deux à
  quatre semaines de retard : juste après une publication, les multiples utilisent les comptes d'avant.

## Points d'attention entre les deux normes

- **Loyers.** En IFRS, un loyer devient un amortissement et un intérêt ; en US GAAP, un loyer
  d'exploitation reste une charge ordinaire. L'EBITDA d'un groupe IFRS est donc plus haut à activité
  égale ([KPMG](https://kpmg.com/us/en/articles/2022/lease-accounting-ifrs-standards-us-gaap.html)).
- **Intérêts payés.** Toujours dans la trésorerie d'exploitation en US GAAP ; au choix de la société en
  IFRS jusqu'en 2026 ([Deloitte](https://dart.deloitte.com/USDART/home/codification/presentation/asc230-10/roadmap-statement-cash-flow/appendix-e-differences-between-us-gaap/appendix-e-differences-between-us-gaap)).
  43 % des rapports français les rangent dans le financement : leur trésorerie libre est avant intérêts.
- **IFRS 18, à partir de 2027.** Le résultat opérationnel aura enfin une définition, et les intérêts
  payés iront dans le financement ([KPMG](https://kpmg.com/us/en/articles/2026/ifrs-18-changes-statement-cash-flows.html)).
  Les comparaisons à cheval sur 2026 et 2027 seront à lire avec prudence.
- **Développement.** Une partie est mise à l'actif en IFRS, presque tout passe en charge en US GAAP :
  la marge et la trésorerie d'exploitation ne se comparent pas directement.
