# Moteur d'analyse financière : architecture

Proposition écrite avant le code, puis tenue à jour à chaque phase. Voir aussi l'[audit des
données](financial-intelligence-data-audit.md), le [catalogue des
indicateurs](financial-metrics-catalog.md) et la [validation](financial-intelligence-validation.md).

## But

Transformer les comptes et les cours déjà rassemblés en constats justes, datés et vérifiables. Le
moteur calcule sur le PC de l'utilisateur, sans serveur, sans abonnement et sans IA.

**Un chiffre lu juste, ou pas du tout.** Un indicateur impossible à calculer le dit, avec la raison. Il
ne vaut jamais zéro par défaut.

## Ce qui existait, et ne change pas

La tâche de nuit (`scripts/market_data/`) lit les sources officielles, contrôle chaque chiffre et
publie des fichiers communs. Le module `modules/portfolio/` contient déjà les étiquettes des deux
normes comptables, la lecture des rapports, le rangement par exercice ou par trimestre et les
contrôles.

Le moteur s'ajoute par-dessus. Côté tâche de nuit, il ne demande que des extensions :

| Extension | Effet sur les fichiers publiés |
|---|---|
| Lire plus d'étiquettes dans les mêmes rapports | Plus de noms possibles dans `figures`. Forme inchangée |
| Relier les rapports annuels successifs d'une société américaine | Jusqu'à six exercices au lieu de trois. Ceux venus d'un rapport plus ancien portent `source` et `published` |
| Refuser une charge au signe impossible | Une raison de plus possible dans `rejected` : `unexpected_sign` |
| Dire quelle version du programme a lu un rapport | Un champ de plus par société, `reading`. Un rapport lu par une version plus ancienne est relu, une fois |
| Métier et pays des sociétés américaines | Un fichier de plus, `companies-us.csv.gz` |
| Dire si un titre est une action ou un certificat | Un fichier de plus, `share-kinds-us.csv.gz` |

Ces changements ne font qu'ajouter. Iris ignore un nom qu'elle ne connaît pas, et demande une mise à jour si un fichier a une forme plus récente que la sienne.

## Les couches

```
fichiers communs ──► adapters ──► use_cases ──► fiche de la société ───► écran, PDF
  (tâche de nuit)     lecture      calculs           données                aucun calcul
                                      │
                                   entities : ce qu'est un relevé, un montant, un indicateur, un constat
```

| Couche du cahier des charges | Où |
|---|---|
| A. Données | `adapters/published_accounts.py` relit les fichiers communs ; `use_cases/prepare_statements.py` en fait des relevés (exercice, trimestre, douze derniers mois) |
| B. Calculs | `use_cases/metric_catalog.py` définit chaque indicateur ; `derive_amounts.py` et `calculate_metrics.py` calculent ; `value_statement.py` ajoute à un relevé ce qui dépend d'un cours |
| C. Interprétation | `use_cases/anomaly_catalog.py` définit les anomalies, `detect_anomalies.py` les cherche ; `find_trends.py`, `interpret_metrics.py` ; `identify_business.py`, `sector_catalog.py`, `compare_companies.py` |
| D. Profil | `use_cases/build_financial_profile.py`, `adapters/profile_export.py` |
| E. Écran | `company_sheets.py` prépare une fiche à la demande ; `shared/launcher/company_texts.py` en écrit les phrases, `company_page.py` et `company_report.py` les montrent à l'écran et en PDF. Aucun calcul : voir [Contrat avec l'écran](#contrat-avec-lécran) |

Les noms proposés dans le cahier des charges sont adaptés sur un point : **pas un fichier par famille de
ratios**. Marge, rentabilité, liquidité et solvabilité sont toutes « un montant divisé par un autre »,
avec les mêmes cas à traiter (absent, nul, négatif, moyenne, période). Une seule fonction les calcule à
partir du catalogue. Une règle corrigée l'est donc partout. La page du catalogue est écrite par le code
(`python -m scripts.write_metric_catalog`), et un test refuse qu'elle s'en écarte.

## Les objets

**Relevé** (`Statement`) : une société, une période, une devise, une norme, un rapport. Trois sortes :
`year`, `quarter`, `trailing_year` (somme de quatre trimestres qui se suivent, bilan du dernier). Il
connaît le relevé d'ouverture, pour les moyennes de bilan.

**Montant** (`Amount`) : un nombre décimal exact (`Decimal`), sa période, sa devise, et sa preuve. Soit un
chiffre publié, avec son étiquette ; soit un calcul, avec sa formule et les montants qui le composent.
On peut toujours redescendre jusqu'aux chiffres du rapport.

**Manque** (`Gap`) : à la place d'un montant, pourquoi il n'y en a pas, et quels chiffres font défaut.

**Indicateur** (`Metric`) : une définition du catalogue, un statut, une valeur ou une raison, les montants
utilisés, les réserves.

| Statut | Sens |
|---|---|
| `calculated` | Calculé avec des chiffres publiés et complets |
| `estimated` | Calculé, mais un des éléments est approché ou peut-être incomplet. La réserve dit lequel |
| `unavailable` | Un chiffre nécessaire manque, ou a été refusé par un contrôle |
| `invalid` | Les chiffres sont là, mais le résultat n'aurait pas de sens (diviseur nul ou négatif) |
| `insufficient_history` | Il faudrait des périodes plus anciennes |
| `not_applicable` | L'indicateur n'a pas de sens pour ce métier (liquidité d'une banque) |

## Les conventions qui comptent

Les définitions complètes sont dans le catalogue. Voici les choix discutables, et leur raison.

| Sujet | Choix | Raison |
|---|---|---|
| Bénéfice des ratios par action et du ROE | Part des actions ordinaires du groupe | Le numérateur et le dénominateur parlent des mêmes propriétaires |
| Marge nette | Même bénéfice que le ROE | La décomposition DuPont tombe juste, à l'arrondi décimal près |
| ROA | Bénéfice total, minoritaires compris | L'actif aussi est compté à 100 % |
| Moyennes de bilan | (ouverture + clôture) / 2 ; si l'ouverture manque, clôture seule et `estimated` | Un bénéfice s'étale sur l'année, un bilan est une photo |
| Dette | Emprunts à court et long terme. Ni fournisseurs, ni provisions, ni loyers | Le total des dettes du bilan mélange tout |
| Dette longue et part de l'année | Quand rien ne dit si la première comprend la seconde, elle est supposée comprise, `estimated` | Vrai cinq fois sur six dans les rapports qui publient les trois montants. Tesla fait partie des exceptions |
| Bénéfice encaissé | Trésorerie d'exploitation / bénéfice, minoritaires compris | Les deux montants sont ceux du groupe entier |
| Bénéfice non encaissé | (bénéfice − trésorerie d'exploitation) / actif moyen, sur le tableau de trésorerie | La version tirée des bilans est faussée par chaque achat de société |
| Dette face à l'EBITDA et à la valeur d'entreprise | Loyers ajoutés en IFRS | L'EBITDA IFRS ne déduit pas les loyers : il faut les compter d'un côté ou de l'autre |
| EBITDA | Résultat opérationnel + amortissements | C'est la mesure que [l'ESMA rapproche d'IAS 36](https://www.esma.europa.eu/sites/default/files/2026-02/ESMA32-193237008-9180_Public_Statement_IFRS_18.pdf). La SEC réserve le mot EBITDA à un calcul parti du bénéfice net ([question 103.01](https://www.sec.gov/corpfin/non-gaap-financial-measures.htm)) : le nom affiché le précise |
| Trésorerie libre | Trésorerie d'exploitation − investissements : équipements, brevets et logiciels développés | Calcul courant, d'après la SEC (question 102.07), qui rappelle qu'il n'est pas uniforme et qu'il ne dit pas ce qui reste à dépenser librement. Jamais donnée par action |
| ROIC | Résultat opérationnel après impôt / (dette + capitaux propres − trésorerie), moyenne | Définition de [Damodaran](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/variable.htm). Le taux d'impôt est celui de l'exercice |
| Valeur d'entreprise | Capitalisation + dette + préférentielles + minoritaires − trésorerie | Minoritaires et actions remboursables = actif − dettes − capitaux du groupe : une égalité comptable, pas une supposition |
| Marge brute non publiée | Ventes − coût des ventes, `estimated`, seulement si l'étiquette couvre tout ce qui a été vendu | Chez un loueur, « coût des marchandises » n'est qu'une petite partie : la marge sortirait à 96 % |
| Moyenne d'un bilan passé par un montant négatif | `invalid` | Des capitaux propres de −100 puis +102 font une moyenne de 1 : le ROE sortirait à plusieurs milliers de % |
| Capitaux des actions ordinaires | Capitaux du groupe − actions préférentielles. Si le bénéfice montre qu'il y en a et que le bilan n'en dit rien, `estimated` | Chez JPMorgan Chase, les oublier faisait passer le ROE de 16,7 à 15,8 % |
| Montant fait de lignes différentes d'une année à l'autre | Pas de croissance (`different_contents`) | Une dette publiée avec une ligne de plus semblerait avoir bondi |
| Croissance depuis une base nulle ou négative | Pas de pourcentage : un mot (`loss_to_profit`…) et les deux montants | +300 % depuis une perte ne veut rien dire |

**Une composante optionnelle absente n'est jamais supposée nulle en silence.** Pour la dette, les
placements ou les incorporels, le calcul porte une réserve qui la nomme.

## Le nombre d'actions

C'est l'entrée la plus fragile d'une valorisation : une erreur d'unité multiplie tout par mille. Un
nombre d'actions ne sert donc que si **un autre chiffre le confirme**, à un facteur 2,5 près.

1. Celui du bilan, confirmé par la moyenne diluée, par « bénéfice / bénéfice par action », ou par le
   rapport annuel précédent.
2. Sinon la moyenne diluée, confirmée de la même façon (`estimated`).
3. Sinon « bénéfice / bénéfice par action » (`estimated`), si l'arrondi au centime ne le fausse pas.

| Piège rencontré dans les vrais rapports | Réponse |
|---|---|
| Tout est écrit en milliers ou en millions (McDonald's, Nutanix) : les deux comptages se confirment à tort | Corrigé si le bénéfice par action le prouve, avec la réserve `share_count_written_in_thousands_or_millions` |
| La même erreur, sans bénéfice par action pour la prouver | Refusé si la société vaut moins de 5 % de ses capitaux propres, ou plus de mille fois son actif |
| La moyenne d'un exercice où le nombre d'actions a beaucoup bougé (Figma, entrée en bourse : 337 millions au lieu de 522) | Refusée au-delà d'un quart d'écart avec l'exercice d'avant, faute de nombre au dernier jour. Les douze derniers mois emploient la moyenne du dernier trimestre, bien plus proche |
| Une seule sorte d'actions étiquetée | Le nombre est loin de la moyenne : c'est elle qui sert |
| Bénéfice par action mille fois trop grand (NRJ Group : 1 080 € pour un titre à 6 €) | Un montant par action au-dessus du cours, que rien ne confirme, est refusé |
| Division d'actions depuis la publication | Appliquée si elle est prouvée ; un saut de prix inexpliqué bloque toute la valorisation |
| Certificat étranger : Sanofi vaut 52 $ à New York et 101 € à Paris, car un certificat représente une demi-action | Pas de capitalisation (`unknown_share_ratio`). Un titre mal décrit n'est pris pour une action que si la société est américaine ou canadienne |

## Le temps

Quatre dates ne se confondent jamais : fin de la période, publication du rapport, jour du cours, jour
du calcul.

- Un profil est calculé **à une date donnée**. Un rapport publié après, ou un cours plus récent, est
  ignoré.
- Une valorisation refuse un cours antérieur à la publication des comptes utilisés.
- Un cours de plus de sept jours est signalé ancien.
- Les exercices de durées différentes ne se comparent pas ; les trimestres se comparent au même
  trimestre de l'année d'avant.

**Exercice et trimestres.** Quatre trimestres doivent retomber sur l'exercice publié, à 1 % près et à
étiquette égale. Sinon le dernier, celui qui ferme l'exercice, perd ce chiffre
(`quarter_contradicts_the_year`), et les douze mois qui le contiennent aussi.

**Historique.** Les rapports annuels successifs sont reliés chiffre par chiffre. Un chiffre d'un rapport
ancien n'est repris que si les deux rapports donnent la même valeur pour un exercice commun, à 0,5 %
près. Sinon le périmètre ou la règle a changé : l'historique de ce chiffre s'arrête là, avec la raison
`scope_changed_between_reports`.

**Rejouer un ancien calcul.** Le profil exporté contient tous les montants utilisés, le rapport d'où ils
viennent, la formule et la version du moteur. Il se recalcule sans autre fichier, même si la société a
corrigé ses comptes depuis.

## Tendances, anomalies et constats

Trois lectures des mêmes indicateurs, toutes à règles fixes : les mêmes comptes donnent toujours les
mêmes phrases, sans aucune IA.

| Lecture | Question | Garde-fou |
|---|---|---|
| Tendance (`Trend`) | Dans quel sens, depuis combien de périodes ? | Trois périodes qui se suivent au moins. Un trou, ou un montant fait d'autres lignes, arrête la série. Moins d'un demi-point, ou de 2 % d'un montant, compte pour stable |
| Anomalie (`AnomalyCheck`) | Deux indicateurs se contredisent-ils ? | Seuils fixes, écrits dans le [catalogue](financial-metrics-catalog.md#anomalies). « Pas vérifiable » n'est jamais rendu comme « rien à signaler » |
| Constat (`Insight`) | Qu'est-ce qui a changé, et qu'est-ce que cela veut dire ? | Deux valeurs, les montants dont elles viennent, les limites. Jamais de cause |

La **gravité** mesure la taille de l'écart, pas le danger. La **confiance** est celle du moins solide des
montants utilisés. Un trimestre se compare au même trimestre un an plus tôt, sinon une saison passerait
pour une tendance.

Les seuils ont été choisis en regardant les écarts de 6 239 exercices réels, pour que chaque règle
signale une minorité de sociétés (de 7 à 34 %). Ce sont des choix, pas des lois.

## Les métiers

Le métier change les calculs, pas seulement leur lecture : le fonds de roulement d'une banque ne veut
rien dire. `identify_business.py` le trouve ainsi :

1. **Le code d'activité (SIC)** que la SEC donne à chaque société américaine.
2. **Les comptes, quand ils contredisent ce code ou qu'il n'y en a pas.** Les codes datent parfois de la
   naissance de la société.

| Ce que montrent les comptes | Conclusion |
|---|---|
| Les intérêts font plus de la moitié des revenus et plus de 1 % de l'actif, et le bilan n'est pas rangé entre court et long terme | La société vit de ses prêts. Avec des dépôts : une banque. Sans dépôts : crédit, bourse et gestion d'actifs |
| Des primes acquises, et un bilan qui n'est pas rangé par terme | Un assureur, si aucun code ne dit autre chose |
| Un code de banque, mais un bilan rangé par terme | Ancien code : métier inconnu |
| Un code immobilier, mais la société vit d'intérêts | Elle prête sur des immeubles sans en posséder |

Les sociétés françaises n'ont pas de code. Les 18 banques et les 4 assurances sont reconnues ; les 266
autres gardent un métier inconnu. Un métier inconnu n'écarte aucun indicateur.

Chaque [profil de métier](financial-metrics-catalog.md#métiers) dit ce qu'il faut regarder d'abord, et ce
qu'un analyste suivrait mais que les données publiques ne donnent pas, avec la raison. **Aucune note.**

## Les comparaisons

**Avec les autres** (`compare_with_peers`). Le but est de ne comparer que ce qui se compare :

| Règle | Raison |
|---|---|
| Même métier **et** même code d'activité. Sans code, seulement entre banques ou entre assurances | « Technologie » réunit des logiciels et des puces |
| Douze mois qui se terminent à moins de six mois d'écart | Chaque société comparée est remesurée à l'époque de celle qu'on regarde |
| Les trente plus proches en taille | Bank of America se compare à Citigroup, pas à une caisse locale |
| Jamais de montants, donc aucune conversion de devise | Une marge n'a pas de devise |
| Milieu à partir de trois valeurs, quarts et rang à partir de huit | En dessous, un quart ne contiendrait qu'une société |
| Les sociétés sans valeur sont nommées, et pas comptées | Une absence n'est pas un zéro |

Le groupe porte des réserves : trop petit, tailles très différentes, autre norme comptable, autre devise,
valeurs approchées. Le rang est la part des autres qui ont une valeur plus basse. Il ne dit pas si c'est
bien, et **un multiple plus bas que celui des autres ne prouve pas qu'une action est bon marché**.

**Avec son propre passé** (`compare_with_past`). Même résumé, sur les exercices précédents, trois au
moins. Une année calculée avec d'autres lignes de comptes est laissée de côté.

## La fiche d'une société

Une seule porte d'entrée, `build_financial_profile`, puis `export_profile` pour en faire un document.

```python
# Une société des fichiers communs, sans rien de ce qui est sorti après `today`.
published = read_company(code, entry)
history = prepare_history(published.filed, quarters, today)
record = CompanyRecord(code, published.name, history, sic, quote)
document = export_profile(build_financial_profile(record, today, others))
```

`others` sert aux comparaisons : donner les sociétés du même code SIC suffit. Sans aucun compte de douze
mois, `build_financial_profile` répond `None`.

Le document a toujours ces douze parties, dans cet ordre :

| Clé | Contenu |
|---|---|
| `company_overview` | Nom, métier, norme, devise, période mesurée, cours, indicateurs à regarder d'abord dans ce métier, et ceux qu'aucune donnée publique ne permet |
| `financial_statements` | `years`, `quarters`, `trailing_year` : chaque chiffre lu, et chaque chiffre refusé avec sa raison |
| `profitability`, `growth`, `liquidity`, `solvency`, `cash_flow`, `valuation` | `metrics` sur douze mois, `latest_quarter` sur le dernier trimestre |
| `historical_trends` | Exercices qui se suivent, sens, et place dans le passé de la société |
| `financial_insights` | `observations`, `anomalies`, `peers` |
| `outlook` | `expectation` (ce que le prix suppose), `share_growth` (nombre d'actions en un an), `next_report` (prochains comptes, estimés) |
| `data_quality` | Quatre dates, rapports lus, nombre d'indicateurs par statut et par confiance, chiffres manquants et ce qu'ils empêchent, réserves |

S'y ajoutent `format_version`, `engine_version`, `calculated_on` et `disclaimer`, puis `market` quand
les cours sont là (`export_market`) : ses mouvements face à un fonds Monde, pourquoi son cours a bougé,
et la place de son prix parmi ceux d'un an, dans la devise de la personne.

**Pourquoi un cours a bougé** (`explain_price`). Un cours est un multiple fois un bénéfice. Son mouvement
est donc exactement celui des bénéfices, fois celui du multiple, puis celui de la monnaie :
`1 + total = (1 + bénéfices) × (1 + multiple) × (1 + monnaie)`. À chaque date, seuls les comptes déjà
sortis servent. Iris ne conclut pas si le nombre d'actions a changé de plus de 10 % en un an, ou s'il y a
moins de treize semaines de cours. Sans bénéfice, les ventes le remplacent.

**Ce que le prix suppose** (`expect_growth`). Le calcul part du prix, qui est connu, et cherche la
croissance qui le justifie : dix ans à ce rythme, puis 2 % par an.

| Métier | Lecture | Sans résultat |
|---|---|---|
| La plupart | Trésorerie libre, sinon bénéfice (la croissance trouvée est alors un minimum) | Elle dépense plus qu'elle n'encaisse, ou le prix est trop loin de ses gains |
| Banque, assurance, crédit | Rentabilité du capital : `capital × (gain voulu − 2 %) + 2 %` | Pas de capital publié |
| Énergie | Comme la plupart, avec un avertissement : une année ne suffit pas | |
| Immobilier | Aucune | Toujours : les achats d'immeubles faussent la trésorerie libre |

Trois gains voulus, 7, 9 et 11 % par an : ce sont des choix, sans probabilité.

**Preuve.** Chaque montant dit s'il est `reported` (écrit dans un rapport, ou cours d'une bourse) ou
`derived` (calculé), et `estimated` s'il est approché. Un montant calculé contient sa formule et ses
morceaux, jusqu'aux chiffres publiés, qui portent leur étiquette, la date et l'adresse du rapport. La
fiche se recalcule donc seule, sans autre fichier : un test le fait pour dix-sept vraies sociétés.

**Nombres.** Ce sont des textes, à convertir en `Decimal` : un nombre à virgule perdrait leur valeur
exacte.

## Contrat avec l'écran

L'interface d'Iris (`shared/launcher/`) n'importe jamais un module. Chaque module a son fichier
`<module>_screen.py`, qui décrit dans un `Protocol` ce qu'il lit et demande ; `main.py` fait le lien.
L'écran du portefeuille suit ce modèle : il reçoit le document de `export_profile`, fait de textes,
d'entiers, de listes et de dictionnaires, et n'importe rien de `modules/portfolio/`
(`shared/launcher/company_controls.py`).

| Règle pour l'écran | Raison |
|---|---|
| Aucun calcul, sauf la mise en forme (`percent` : fois cent ; `points`, `times`, `money`) | Un seul endroit calcule |
| Afficher `estimated` avec un signe visible et ses réserves | Approché n'est pas exact |
| Sans valeur : un tiret et `reason_text`, jamais zéro ni case vide | Une absence a toujours une raison |
| Un graphique seulement pour une série présente dans `historical_trends` | Elle a au moins trois exercices qui se suivent. Les autres n'y sont pas |
| Afficher la source et la date de publication, en petit | Chaque chiffre publié les porte |
| Toujours montrer `disclaimer` | Iris n'est pas un conseiller financier |
| Demander la fiche hors du fil de l'interface | Avec les comparaisons, le calcul prend jusqu'à une seconde |
| Refuser un `format_version` inconnu | Une clé ajoutée ne change pas ce numéro ; une clé changée, si |

**Constats.** `observation` contient des nombres écrits en français : l'écran refait cette phrase à
partir de `metric`, `previous` et `current`. `is_better` dit si le changement est d'ordinaire bon signe
(`true`), mauvais signe (`false`), ou ne dit rien tout seul (`null`, pour le poids des
investissements) : ce tri est un calcul, donc il est fait ici et pas à l'écran.

**Anglais.** Les phrases fixes du moteur sont traduites dans `shared/i18n/company_texts.py`. Un test
refuse un indicateur, une raison ou une réserve sans traduction.

## D'où vient une fiche

1. **La nuit**, `scripts/market_data/company_files.py` range les comptes américains par grand métier
   (les deux premiers chiffres du code SIC), et écrit un répertoire : chaque société, ses titres, leur
   dernier cours en euros, et le fichier où sont ses comptes. Les comptes français ont déjà le leur.
   Un groupe étranger qui dépose ses comptes à la SEC y a aussi l'action de son pays
   (`use_cases/link_titles.py`) : aucun fichier libre ne donne la correspondance, elle se déduit donc
   du nom, de la forme juridique et du pays, et seulement si une seule réponse est possible.
2. **À l'ouverture** de « Sociétés à étudier » ou d'« Actions et ETF », le PC prend le répertoire (40 ko). Le bouton
   « Voir sa fiche » apparaît seulement pour les sociétés qui y sont.
3. **Au clic**, il prend les comptes de tout le métier (2 Mo au plus), puis calcule la fiche et celles
   des semblables, hors du fil de l'interface.

| Mesuré les 26 et 27 décembre 2026, sur les vrais fichiers | |
|---|---|
| Sociétés avec une fiche | 2 364, dont 1 807 américaines, 292 françaises et 265 d'autres pays |
| Fichiers par métier | 71, 13,3 Mo en tout, le plus gros 1,9 Mo |
| Préparation, la nuit | 17 s, et 21 s pour tout relire avant de publier |
| Fiche prête, une fois le fichier là | moins d'une seconde d'ordinaire, 2,4 s au pire (535 semblables) |

La demande ne dit donc à personne quelle société est lue, seulement son métier.

Une société d'un autre pays qui ne dépose rien à la SEC n'a pas de comptes ici : ceux de Sparcero ne
peuvent pas être redonnés. Si elle est cotée en Europe, la personne peut ouvrir elle-même son rapport
annuel officiel, au format ESEF (`own_reports.py`, `use_cases/add_report.py`). `report_reader.py`, le
lecteur des comptes français, le lit sur ce PC, puis tout suit le même chemin. Trois prudences :

- **La bonne société** : le code LEI écrit dans le rapport est comparé à celui que l'ESMA donne pour
  l'action. S'ils diffèrent, Iris demande : sur 30 vrais rapports français, un portait celui d'une filiale.
- **La date** : le fichier ne dit pas quel jour il est sorti. Iris retient le plus tard que la loi
  permet, quatre mois après la fin de l'exercice. Une division d'actions entre les deux est douteuse,
  donc aucune valeur en bourse n'est calculée.
- **L'âge** : une fois passé le délai du rapport suivant, le cours n'est plus comparé à ces comptes.

Le document porte alors `own_report` (`is_verified`, `is_outdated`), et n'annonce aucune prochaine date.

## Ce que font ses dirigeants

Le document porte `insiders` quand Iris sait ce que les dirigeants ont acheté ou vendu : la période lue
(`since`, `until`), puis pour chaque côté (`buyers`, `sellers`) le nombre de personnes, le montant en
dollars et la part prévue à l'avance, ou `null` si personne n'y est.

- **La clé manque** pour une société qui ne dépose rien à la SEC, ou dont les dirigeants n'ont jamais rien
  déclaré : ceux d'Europe, par exemple, en sont dispensés. « Aucun achat » serait alors une invention.
- **Ce n'est pas un signal** : la fiche dit les faits et pourquoi un dirigeant vend d'ordinaire. Le tri des
  « Sociétés à étudier » ne les lit pas, et rien n'a été essayé dans ce sens.
- **Un seul fichier pour toutes les sociétés**, pris avec le répertoire : la demande ne dit pas laquelle
  est lue. `scripts/market_data/insiders.py` le complète chaque nuit, un jour entier à la fois. Un jour
  lu à moitié ne compterait que la moitié des ventes.

## Ce que font les grands fonds

Le document porte `holders` quand au moins dix gérants déclarent détenir l'action : le jour décrit (`day`,
une fin de trimestre), leur nombre (`managers`), leur montant en dollars (`value`), les trois plus gros
(`largest`), et `moves` : combien en ont pris (`more`), cédé (`fewer`), et l'évolution du nombre d'actions
(`change`). `moves` vaut `null` si l'action n'est plus la même : divisée, ou renumérotée par une fusion.

- **Les erreurs des listes** : une sur vingt donne ses montants en milliers de dollars, et quelques-unes
  écrivent un montant à la place d'un nombre d'actions. Le prix déduit de chaque ligne est donc comparé à
  celui du gérant du milieu (`use_cases/sum_up_holders.py`).
- **Une liste absente n'est pas une vente** : seuls les gérants qui ont déposé leur liste aux deux
  trimestres sont comparés.
- **Reconnaître l'action** : les listes ne donnent que son numéro CUSIP. Il est contenu dans le code ISIN
  d'une action américaine ou canadienne ; pour les autres (ASML, Accenture…), il est lu en face de leur
  code en bourse dans un autre fichier de la SEC. Il n'est jamais publié.

| Mesuré le 27 décembre 2026, sur les vrais fichiers | |
|---|---|
| Gérants | 8 881 au 30 septembre 2026, dont 8 792 avaient aussi donné leur liste au 30 juin |
| Sociétés | 2 026 sur les 2 072 du répertoire qui déposent à la SEC, dont 29 sans comparaison |
| Durée | 36 s quand il faut relire, moins d'une seconde les autres nuits |

## La même fiche, lue par une IA

`company_dossier.py` rassemble une fiche une seule fois, pour l'écran comme pour une IA.
`shared/launcher/company_brief.py` l'écrit en texte, avec les phrases de l'écran : une IA lit donc les
mêmes chiffres, les mêmes réserves et les mêmes sources qu'une personne.

| Qui la lit | Comment | Ce qui protège |
|---|---|---|
| L'app Claude de la personne | `iris_mcp.py` offre des outils en lecture seule (`iris_tools.py`, `adapters/mcp_server.py`), par l'entrée et la sortie du programme, sans port | Accord revérifié à chaque demande ; un second pour la répartition du portefeuille, en pourcentages |
| L'IA d'Iris, avec une méthode ajoutée | `adapters/method_writer.py`, derrière `shared/ask_ai.py` | `use_cases/check_answer.py` retire toute phrase dont un nombre n'est pas dans la fiche, tout conseil et tout lien ; l'IA n'a aucun outil |

Une source de données branchée par la personne (`data_sources.py`, `adapters/mcp_client.py`) ne passe pas
par le moteur : sa réponse est montrée à part, et n'entre dans aucun calcul.

## Devises

Aucune conversion implicite. Un cours et des comptes dans deux devises donnent `unavailable`, sauf si un
taux est fourni avec sa date et sa source ; il figure alors dans la preuve.

## Ce que le moteur ne fait pas

- Aucun conseil d'achat ou de vente, aucune note globale, aucun prix cible.
- Aucune prévision, aucun multiple sur bénéfice futur.
- Aucune explication causale : « peut indiquer », « à vérifier ».
- Aucun appel à une IA. Une IA peut lire la fiche et la commenter (ci-dessous), jamais changer un chiffre.
- Aucun téléchargement : c'est `adapters/company_feed.py` qui apporte les comptes et les cours.

## Coût et vitesse

Bibliothèque standard seule : ni NumPy ni Pandas, le calcul porte sur quelques dizaines de nombres par
société. Aucun service payant. Pas de cache : une fiche se refait en 23 millisecondes ([mesures](financial-intelligence-validation.md#vitesse-et-mémoire)).

## Phases

| Phase | Contenu | État |
|---|---|---|
| 0 | Audit et architecture | fait |
| 1 | Nouveaux chiffres et historique | fait |
| 2 | Rentabilité et croissance | fait |
| 3 | Liquidité, solvabilité, qualité de la trésorerie | fait |
| 4 | Valorisation | fait |
| 5 | Tendances, anomalies et constats rédigés | fait |
| 6 | Comparaisons et métiers | fait |
| 7 | [Validation sur de vraies sociétés](financial-intelligence-validation.md) | fait |
| 8 | Fiche exportée, contrat avec l'écran et documentation | fait |
| 9 | Fiche à l'écran et en PDF, en français et en anglais | fait |
| 10 | Fiche lue par Claude, ou par l'IA d'Iris avec une méthode ajoutée | fait |
