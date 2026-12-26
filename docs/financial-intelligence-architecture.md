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
| Secteur des sociétés américaines | Un fichier de plus, `companies-us.csv.gz` |

Rien n'a encore été publié avec ce format : aucun lecteur existant ne peut être surpris.

## Les couches

```
fichiers communs ──► adapters ──► use_cases ──► profil de la société ──► écran (plus tard)
  (tâche de nuit)     lecture      calculs           données                aucun calcul
                                      │
                                   entities : ce qu'est un relevé, un montant, un indicateur, un constat
```

| Couche du cahier des charges | Où |
|---|---|
| A. Données | `adapters/published_accounts.py` relit les fichiers communs ; `use_cases/prepare_statements.py` en fait des relevés (exercice, trimestre, douze derniers mois) |
| B. Calculs | `use_cases/metric_catalog.py` définit chaque indicateur ; `derive_amounts.py` et `calculate_metrics.py` calculent |
| C. Interprétation | `use_cases/detect_anomalies.py`, `interpret_metrics.py`, `compare_companies.py` |
| D. Profil | `use_cases/build_financial_profile.py`, `adapters/profile_export.py` |
| E. Écran | Rien pour l'instant. L'écran lira le profil et n'y ajoutera aucun calcul |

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
| Trésorerie libre | Trésorerie d'exploitation − investissements corporels et incorporels | Calcul courant, d'après la SEC (question 102.07), qui rappelle qu'il n'est pas uniforme et qu'il ne dit pas ce qui reste à dépenser librement. Jamais donnée par action |
| ROIC | Résultat opérationnel après impôt / (dette + capitaux propres − trésorerie), moyenne | Définition de [Damodaran](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/variable.htm). Le taux d'impôt est celui de l'exercice |
| Valeur d'entreprise | Capitalisation + dette + préférentielles + minoritaires − trésorerie | Minoritaires et actions remboursables = actif − dettes − capitaux du groupe : une égalité comptable, pas une supposition |
| Marge brute non publiée | Ventes − coût des ventes, `estimated`, seulement si l'étiquette couvre tout ce qui a été vendu | Chez un loueur, « coût des marchandises » n'est qu'une petite partie : la marge sortirait à 96 % |
| Moyenne d'un bilan passé par un montant négatif | `invalid` | Des capitaux propres de −100 puis +102 font une moyenne de 1 : le ROE sortirait à plusieurs milliers de % |
| Montant fait de lignes différentes d'une année à l'autre | Pas de croissance (`different_contents`) | Une dette publiée avec une ligne de plus semblerait avoir bondi |
| Croissance depuis une base nulle ou négative | Pas de pourcentage : un mot (`loss_to_profit`…) et les deux montants | +300 % depuis une perte ne veut rien dire |

**Une composante optionnelle absente n'est jamais supposée nulle en silence.** Pour la dette, les
placements ou les incorporels, le calcul porte une réserve qui la nomme.

## Le temps

Quatre dates ne se confondent jamais : fin de la période, publication du rapport, jour du cours, jour
du calcul.

- Un profil est calculé **à une date donnée**. Un rapport publié après, ou un cours plus récent, est
  ignoré.
- Une valorisation refuse un cours antérieur à la publication des comptes utilisés.
- Un cours de plus de sept jours est signalé ancien.
- Les exercices de durées différentes ne se comparent pas ; les trimestres se comparent au même
  trimestre de l'année d'avant.

**Historique.** Les rapports annuels successifs sont reliés chiffre par chiffre. Un chiffre d'un rapport
ancien n'est repris que si les deux rapports donnent la même valeur pour un exercice commun, à 0,5 %
près. Sinon le périmètre ou la règle a changé : l'historique de ce chiffre s'arrête là, avec la raison
`scope_changed_between_reports`.

**Rejouer un ancien calcul.** Le profil exporté contient tous les montants utilisés, le rapport d'où ils
viennent, la formule et la version du moteur. Il se recalcule sans autre fichier, même si la société a
corrigé ses comptes depuis.

## Les métiers

Le métier change les calculs, pas seulement leur lecture. Il vient du code SIC de la SEC, ou à défaut
des comptes eux-mêmes : des dépôts de clients désignent une banque, des primes acquises un assureur.
Chaque profil dit quels indicateurs s'ajoutent, lesquels n'ont pas de sens, et lesquels manqueraient à
un analyste mais ne sont pas publiés.

## Devises

Aucune conversion implicite. Un cours et des comptes dans deux devises donnent `unavailable`, sauf si un
taux est fourni avec sa date et sa source ; il figure alors dans la preuve.

## Ce que le moteur ne fait pas

- Aucun conseil d'achat ou de vente, aucune note globale, aucun prix cible.
- Aucune prévision, aucun multiple sur bénéfice futur.
- Aucune explication causale : « peut indiquer », « à vérifier ».
- Aucun appel à une IA. Une IA pourra plus tard reformuler les constats, jamais changer un chiffre.
- Aucun téléchargement : lire l'édition en ligne sera le travail de l'écran.

## Coût et vitesse

Bibliothèque standard seule : ni NumPy ni Pandas, le calcul porte sur quelques dizaines de nombres par
société. Aucun service payant. Pas de cache tant que les mesures n'en montrent pas le besoin ; elles
sont dans le document de validation.

## Phases

| Phase | Contenu | État |
|---|---|---|
| 0 | Audit et architecture | fait |
| 1 | Nouveaux chiffres et historique | fait |
| 2 | Rentabilité et croissance | fait |
| 3 | Liquidité, solvabilité, qualité de la trésorerie | fait |
| 4 | Valorisation | à faire |
| 5 | Tendances et anomalies | à faire |
| 6 | Comparaisons et métiers | à faire |
| 7 | Validation sur de vraies sociétés | à faire |
| 8 | Profil exporté et documentation | à faire |
