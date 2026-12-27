# Catalogue des indicateurs financiers

> Page écrite par `python -m scripts.write_metric_catalog` à partir du code. Ne pas la modifier à la
> main : un test vérifie que les deux disent la même chose.

Version des calculs : **1**. Le numéro change dès qu'une formule ou une règle change.

Iris n'est pas un conseiller financier. Un indicateur décrit des comptes publiés ; il ne dit ni
d'acheter, ni de vendre.

## Règles communes

- Un chiffre absent n'est jamais remplacé par zéro : l'indicateur n'est pas donné, et dit pourquoi.
- Un diviseur doit être strictement positif. Pour une moyenne, l'ouverture et la clôture aussi.
- « moyen » : moyenne entre le bilan qui ouvre la période et celui qui la ferme.
- Deux périodes dont la durée diffère de plus de huit jours ne sont pas comparées.
- Deux montants d'unités différentes, dont deux devises, ne sont jamais combinés.
- Tous les chiffres sont ceux du groupe entier, dans la devise de ses comptes.
- « Douze derniers mois » : somme de quatre trimestres qui se suivent, avec le bilan du dernier.

## Rentabilité

### Marge brute

`gross_margin` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Ce qui reste d'une vente une fois payé ce qui a été vendu.

- **Formule** : marge brute / ventes
- **Chiffres nécessaires** : [marge brute](#montants-calculés) ; ventes
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Marge brute publiée ; à défaut, ventes moins coût des ventes, marqué estimé. N'existe pas pour une société qui range ses charges par nature. Chaque société choisit ce qu'elle met dans le coût des ventes.

### Marge opérationnelle

`operating_margin` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Ce que l'activité rapporte avant les intérêts et l'impôt.

- **Formule** : résultat opérationnel / ventes
- **Chiffres nécessaires** : résultat opérationnel ; ventes
- **Métiers** : tous
- **Limites** : Résultat opérationnel tel que publié. Ni les États-Unis, ni les normes internationales avant 2027, n'en donnent une définition unique : des charges exceptionnelles peuvent y être ou non.

### EBITDA (résultat opérationnel + amortissements)

`ebitda` · montant, dans la devise des comptes · exercice, douze derniers mois, trimestre

Ce que l'activité rapporte avant l'usure de ses équipements.

- **Formule** : résultat opérationnel + amortissements
- **Chiffres nécessaires** : [EBITDA](#montants-calculés)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Calculé par Iris, jamais repris d'une société. La SEC réserve le mot « EBITDA » à un calcul parti du bénéfice net : celui-ci laisse de côté les produits et charges hors exploitation. Ce n'est pas de l'argent encaissé. En IFRS, il est avant loyers.

### Marge d'EBITDA

`ebitda_margin` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Marge avant l'usure des équipements.

- **Formule** : (résultat opérationnel + amortissements) / ventes
- **Chiffres nécessaires** : [EBITDA](#montants-calculés) ; ventes
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Plus haute en IFRS qu'en norme américaine à activité égale : les loyers n'y sont pas déduits.

### Marge nette

`net_margin` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Ce qui reste d'une vente pour les actionnaires, tout payé.

- **Formule** : bénéfice des actions ordinaires / ventes
- **Chiffres nécessaires** : [bénéfice des actions ordinaires](#montants-calculés) ; ventes
- **Métiers** : tous
- **Limites** : Part des actions ordinaires du groupe, comme pour le ROE. Un gain exceptionnel ou une activité vendue la gonfle : une réserve le signale.

### Rentabilité de l'actif (ROA)

`return_on_assets` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois

Ce que rapporte chaque euro possédé, quel que soit celui qui l'a financé.

- **Formule** : bénéfice total / actif moyen
- **Chiffres nécessaires** : [bénéfice, minoritaires compris](#montants-calculés) ; total de l'actif (ouverture et clôture)
- **Métiers** : tous
- **Limites** : Bénéfice part des minoritaires comprise, comme l'actif. Moyenne de l'ouverture et de la clôture. Aucun retraitement des intérêts.

### Rentabilité des capitaux propres (ROE)

`return_on_equity` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois

Ce que rapporte chaque euro laissé par les actionnaires.

- **Formule** : bénéfice des actions ordinaires / capitaux propres ordinaires moyens
- **Chiffres nécessaires** : [bénéfice des actions ordinaires](#montants-calculés) ; [capitaux propres ordinaires](#montants-calculés) (ouverture et clôture)
- **Métiers** : tous
- **Limites** : Part du groupe, sans minoritaires ni actions préférentielles, en haut comme en bas. Invalide si les capitaux propres sont négatifs. Des rachats d'actions ou beaucoup de dette le font monter sans que l'activité aille mieux.

### Rentabilité du capital investi (ROIC)

`return_on_invested_capital` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois

Ce que rapporte l'argent mis dans l'activité par les prêteurs et les actionnaires.

- **Formule** : résultat opérationnel × (1 − impôt / résultat avant impôt) / (capitaux propres + dette − trésorerie) moyens
- **Chiffres nécessaires** : [résultat opérationnel après impôt](#montants-calculés) ; [capital investi](#montants-calculés) (ouverture et clôture)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Taux d'impôt de la période ; s'il est négatif ou dépasse 100 %, l'indicateur n'est pas donné. Loyers comptés comme une dette en IFRS seulement. Les placements à long terme restent dans le capital : le ROIC d'une société très riche est sous-estimé.

### Rotation de l'actif

`asset_turnover` · nombre de fois · exercice, douze derniers mois

Ventes faites avec chaque euro possédé. Deuxième facteur de DuPont.

- **Formule** : ventes / actif moyen
- **Chiffres nécessaires** : ventes ; total de l'actif (ouverture et clôture)
- **Métiers** : tous
- **Limites** : Très différente d'un métier à l'autre.

### Rotation des stocks

`inventory_turnover` · nombre de fois · exercice, douze derniers mois

Nombre de fois où le stock a été vendu dans l'année.

- **Formule** : coût des ventes / stock moyen
- **Chiffres nécessaires** : coût des ventes ; stocks (ouverture et clôture)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Le stock de clôture est souvent bas dans le commerce, après les fêtes. Chaque société choisit ce qu'elle met dans le coût des ventes.

### Rotation des créances

`receivables_turnover` · nombre de fois · exercice, douze derniers mois

Nombre de fois où les clients ont payé leurs factures dans l'année.

- **Formule** : ventes / créances moyennes
- **Chiffres nécessaires** : ventes ; créances clients (ouverture et clôture)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Les ventes payées comptant l'augmentent sans rien dire des clients à crédit.

### Poids de la recherche

`research_intensity` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Part des ventes dépensée pour les produits de demain.

- **Formule** : recherche et développement / ventes
- **Chiffres nécessaires** : recherche et développement ; ventes
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : En IFRS, une partie du développement passe au bilan et n'est pas comptée ici.

### Poids des salaires en actions

`stock_compensation_ratio` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Part des ventes versée aux salariés en actions. La trésorerie ne la voit pas sortir, mais chaque actionnaire possède ensuite une plus petite part.

- **Formule** : salaires payés en actions / ventes
- **Chiffres nécessaires** : salaires payés en actions ; ventes
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Le montant dépend du prix de l'action le jour où elle a été promise.

### Coefficient d'exploitation

`efficiency_ratio` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Ce que dépense la banque pour gagner un euro.

- **Formule** : charges hors intérêts / (marge d'intérêt + autres revenus)
- **Chiffres nécessaires** : frais généraux de la banque ; [revenus bancaires](#montants-calculés)
- **Métiers** : banque, métier inconnu
- **Limites** : Avant les pertes sur les prêts. Une charge exceptionnelle y est comprise.

### Marge d'intérêt sur l'actif

`net_interest_income_to_assets` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois

Ce que rapporte le fait de prêter plus cher qu'on n'emprunte.

- **Formule** : marge d'intérêt / actif moyen
- **Chiffres nécessaires** : revenu net d'intérêts ; total de l'actif (ouverture et clôture)
- **Métiers** : banque, métier inconnu
- **Limites** : Ce n'est pas la marge nette d'intérêt que les banques annoncent : elle se calcule sur les seuls actifs qui portent intérêt, dont la moyenne n'est pas publiée avec une étiquette. Celle-ci est donc un peu plus basse.

### Sinistres sur primes

`loss_ratio` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Part des primes reversée aux assurés.

- **Formule** : sinistres / primes acquises
- **Chiffres nécessaires** : sinistres ; primes acquises
- **Métiers** : assurance, métier inconnu
- **Limites** : Ne compte pas les frais : ce n'est pas le ratio combiné. En assurance vie, il dépasse souvent 100 % sans perte, car les placements paient une partie des engagements.

### Levier financier

`equity_multiplier` · nombre de fois · exercice, douze derniers mois

Part de l'actif financée par d'autres que les actionnaires. Troisième facteur de DuPont : marge nette × rotation × levier = ROE.

- **Formule** : actif moyen / capitaux propres ordinaires moyens
- **Chiffres nécessaires** : total de l'actif (ouverture et clôture) ; [capitaux propres ordinaires](#montants-calculés) (ouverture et clôture)
- **Métiers** : tous
- **Limites** : Un levier élevé augmente le ROE et le risque en même temps.

### Poids de l'impôt

`tax_burden` · nombre de fois · exercice, douze derniers mois, trimestre

Part du résultat gardée après l'impôt. DuPont en cinq facteurs : poids de l'impôt × poids des intérêts × marge opérationnelle × rotation × levier = ROE.

- **Formule** : bénéfice des actions ordinaires / résultat avant impôt
- **Chiffres nécessaires** : [bénéfice des actions ordinaires](#montants-calculés) ; résultat avant impôt
- **Métiers** : tous
- **Limites** : Contient aussi les minoritaires et les activités abandonnées.

### Poids des intérêts

`interest_burden` · nombre de fois · exercice, douze derniers mois, trimestre

Part du résultat gardée après les intérêts. Un des cinq facteurs de DuPont.

- **Formule** : résultat avant impôt / résultat opérationnel
- **Chiffres nécessaires** : résultat avant impôt ; résultat opérationnel
- **Métiers** : tous sauf banque, crédit, bourse et gestion d'actifs
- **Limites** : Contient aussi les autres produits et charges hors exploitation : peut dépasser 1.

## Croissance

### Croissance des ventes sur un an

`revenue_growth` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Rythme auquel l'activité grandit.

- **Formule** : ventes / ventes de la même période un an plus tôt − 1
- **Chiffres nécessaires** : ventes, à 1 an d'écart
- **Métiers** : tous
- **Limites** : Rachats de sociétés et effets de change compris. Deux périodes de durées différentes ne sont pas comparées.

### Croissance des ventes sur un trimestre

`revenue_growth_quarterly` · pourcentage (0,25 se lit 25 %) · trimestre

Tendance la plus récente.

- **Formule** : ventes / ventes du trimestre précédent − 1
- **Chiffres nécessaires** : ventes, deux trimestres qui se suivent
- **Métiers** : tous
- **Limites** : Non corrigée des saisons : le trimestre de Noël d'un magasin est toujours le meilleur. Deux périodes de durées différentes ne sont pas comparées.

### Croissance du résultat opérationnel

`operating_profit_growth` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Si l'activité rapporte plus qu'avant.

- **Formule** : résultat opérationnel / celui d'un an plus tôt − 1
- **Chiffres nécessaires** : résultat opérationnel, à 1 an d'écart
- **Métiers** : tous
- **Limites** : Depuis une perte ou zéro, ou vers une perte, aucun pourcentage n'a de sens : le statut le dit, et les deux montants restent visibles.

### Croissance du bénéfice

`net_income_growth` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Si les actionnaires gagnent plus qu'avant.

- **Formule** : bénéfice des actions ordinaires / celui d'un an plus tôt − 1
- **Chiffres nécessaires** : [bénéfice des actions ordinaires](#montants-calculés), à 1 an d'écart
- **Métiers** : tous
- **Limites** : Sensible aux éléments exceptionnels. Depuis une perte ou zéro, ou vers une perte, aucun pourcentage n'a de sens : le statut le dit, et les deux montants restent visibles.

### Croissance du bénéfice par action

`eps_growth` · pourcentage (0,25 se lit 25 %) · exercice

Comme la croissance du bénéfice, en tenant compte des actions créées ou rachetées.

- **Formule** : bénéfice dilué par action / celui d'un an plus tôt − 1
- **Chiffres nécessaires** : bénéfice dilué par action, à 1 an d'écart
- **Métiers** : tous
- **Limites** : Exercices entiers seulement : un trimestre ne s'obtient pas par soustraction. Une division d'actions entre deux rapports interrompt la comparaison au lieu de la fausser. Depuis une perte ou zéro, ou vers une perte, aucun pourcentage n'a de sens : le statut le dit, et les deux montants restent visibles.

### Croissance de la trésorerie d'exploitation

`operating_cash_flow_growth` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Si l'activité encaisse plus qu'avant.

- **Formule** : trésorerie d'exploitation / celle d'un an plus tôt − 1
- **Chiffres nécessaires** : trésorerie d'exploitation, à 1 an d'écart
- **Métiers** : tous sauf banque, crédit, bourse et gestion d'actifs
- **Limites** : Varie avec les délais de paiement. Depuis une perte ou zéro, ou vers une perte, aucun pourcentage n'a de sens : le statut le dit, et les deux montants restent visibles.

### Croissance de la trésorerie libre

`free_cash_flow_growth` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Si l'argent restant après investissement augmente.

- **Formule** : trésorerie libre / celle d'un an plus tôt − 1
- **Chiffres nécessaires** : [trésorerie libre](#montants-calculés), à 1 an d'écart
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Un gros investissement la fait chuter sans que ce soit une mauvaise nouvelle. Depuis une perte ou zéro, ou vers une perte, aucun pourcentage n'a de sens : le statut le dit, et les deux montants restent visibles.

### Croissance annuelle moyenne des ventes sur trois ans

`revenue_growth_3y` · pourcentage (0,25 se lit 25 %) · exercice

Rythme de fond, moins sensible à une année particulière.

- **Formule** : (ventes / ventes trois ans plus tôt) ^ (1/3) − 1
- **Chiffres nécessaires** : ventes, à 3 ans d'écart
- **Métiers** : tous
- **Limites** : Ne dépend que des deux années extrêmes. L'historique s'arrête si la mesure des ventes a changé.

### Croissance annuelle moyenne des ventes sur cinq ans

`revenue_growth_5y` · pourcentage (0,25 se lit 25 %) · exercice

Rythme de fond sur un cycle plus long.

- **Formule** : (ventes / ventes cinq ans plus tôt) ^ (1/5) − 1
- **Chiffres nécessaires** : ventes, à 5 ans d'écart
- **Métiers** : tous
- **Limites** : Mêmes limites que sur trois ans.

### Croissance annuelle moyenne du bénéfice sur trois ans

`net_income_growth_3y` · pourcentage (0,25 se lit 25 %) · exercice

Rythme de fond du bénéfice.

- **Formule** : (bénéfice / bénéfice trois ans plus tôt) ^ (1/3) − 1
- **Chiffres nécessaires** : [bénéfice des actions ordinaires](#montants-calculés), à 3 ans d'écart
- **Métiers** : tous
- **Limites** : Ne dépend que des deux années extrêmes. Depuis une perte ou zéro, ou vers une perte, aucun pourcentage n'a de sens : le statut le dit, et les deux montants restent visibles.

### Croissance annuelle moyenne du bénéfice sur cinq ans

`net_income_growth_5y` · pourcentage (0,25 se lit 25 %) · exercice

Rythme de fond du bénéfice sur un cycle plus long.

- **Formule** : (bénéfice / bénéfice cinq ans plus tôt) ^ (1/5) − 1
- **Chiffres nécessaires** : [bénéfice des actions ordinaires](#montants-calculés), à 5 ans d'écart
- **Métiers** : tous
- **Limites** : Mêmes limites que sur trois ans.

### Accélération des ventes

`revenue_growth_acceleration` · points de pourcentage (0,02 se lit 2 points) · exercice, douze derniers mois, trimestre

Si la croissance va plus vite ou ralentit.

- **Formule** : croissance sur un an − croissance sur un an de la période d'avant
- **Chiffres nécessaires** : ventes, deux croissances sur un an qui se suivent
- **Métiers** : tous
- **Limites** : Période d'avant : le trimestre précédent pour un trimestre, l'année précédente sinon. En points de pourcentage.

### Variation de la marge opérationnelle

`operating_margin_change` · points de pourcentage (0,02 se lit 2 points) · exercice, douze derniers mois, trimestre

Si chaque euro vendu rapporte plus ou moins qu'avant.

- **Formule** : marge opérationnelle − celle de la même période un an plus tôt
- **Chiffres nécessaires** : résultat opérationnel ; ventes, à 1 an d'écart
- **Métiers** : tous
- **Limites** : Une charge exceptionnelle suffit à la faire bouger. Un trimestre est comparé au même trimestre de l'année d'avant, pour ne pas confondre une saison et une tendance.

### Croissance de l'EBITDA

`ebitda_growth` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois

Si l'activité rapporte plus qu'avant, sans l'effet des amortissements.

- **Formule** : EBITDA / celui d'un an plus tôt − 1
- **Chiffres nécessaires** : [EBITDA](#montants-calculés), à 1 an d'écart
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Depuis une perte ou zéro, ou vers une perte, aucun pourcentage n'a de sens : le statut le dit, et les deux montants restent visibles.

### Croissance de l'actif

`assets_growth` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Si la société possède plus qu'avant.

- **Formule** : total de l'actif / celui d'un an plus tôt − 1
- **Chiffres nécessaires** : total de l'actif, à 1 an d'écart
- **Métiers** : tous
- **Limites** : Compare deux dates, pas ce qui s'est passé entre les deux.

### Croissance du goodwill

`goodwill_growth` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Si la société a payé des rachats plus cher que ce qu'ils possédaient.

- **Formule** : goodwill / celui d'un an plus tôt − 1
- **Chiffres nécessaires** : goodwill, à 1 an d'écart
- **Métiers** : tous
- **Limites** : Compare deux dates, pas ce qui s'est passé entre les deux. Une dépréciation le fait baisser d'un coup.

### Croissance de la dette

`debt_growth` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Si la société doit plus à ses prêteurs qu'avant.

- **Formule** : emprunts / ceux d'un an plus tôt − 1
- **Chiffres nécessaires** : [dette totale](#montants-calculés), à 1 an d'écart
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Compare deux dates, pas ce qui s'est passé entre les deux. Loyers non compris.

### Croissance des créances clients

`receivables_growth` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Si les clients doivent plus d'argent à la société qu'avant.

- **Formule** : créances clients / celles d'un an plus tôt − 1
- **Chiffres nécessaires** : créances clients, à 1 an d'écart
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Compare deux dates, pas ce qui s'est passé entre les deux. Un rachat de société suffit à le faire bondir.

### Croissance des stocks

`inventory_growth` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Si la société garde plus de marchandises qu'avant.

- **Formule** : stocks / ceux d'un an plus tôt − 1
- **Chiffres nécessaires** : stocks, à 1 an d'écart
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Compare deux dates, pas ce qui s'est passé entre les deux. Un rachat de société suffit à le faire bondir. Suit aussi le prix des matières premières.

## Liquidité

### Liquidité générale

`current_ratio` · nombre de fois · exercice, douze derniers mois, trimestre

Si ce qui rentrera dans l'année couvre ce qui est à payer dans l'année.

- **Formule** : actif à moins d'un an / dettes à moins d'un an
- **Chiffres nécessaires** : actif à moins d'un an ; dettes à moins d'un an
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Photo d'un seul jour : la fin de l'exercice tombe souvent à un moment favorable. Des stocks invendables comptent autant que de l'argent. Un magasin payé comptant vit très bien sous 1.

### Liquidité réduite

`quick_ratio` · nombre de fois · exercice, douze derniers mois, trimestre

Comme la liquidité générale, sans compter sur la vente des stocks.

- **Formule** : (trésorerie + placements à court terme + créances clients) / dettes à moins d'un an
- **Chiffres nécessaires** : [actif vite disponible](#montants-calculés) ; dettes à moins d'un an
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Photo d'un seul jour : la fin de l'exercice tombe souvent à un moment favorable. Pas donnée si les créances ne sont pas publiées. En IFRS, les créances en comprennent souvent d'autres que celles des clients.

### Liquidité immédiate

`cash_ratio` · nombre de fois · exercice, douze derniers mois, trimestre

Part des dettes de l'année payable tout de suite.

- **Formule** : (trésorerie + placements à court terme) / dettes à moins d'un an
- **Chiffres nécessaires** : [trésorerie et placements à court terme](#montants-calculés) ; dettes à moins d'un an
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Photo d'un seul jour : la fin de l'exercice tombe souvent à un moment favorable. Une partie de cet argent peut être bloquée dans des filiales.

### Fonds de roulement

`working_capital` · montant, dans la devise des comptes · exercice, douze derniers mois, trimestre

Coussin qui reste après avoir payé tout ce qui est dû dans l'année.

- **Formule** : actif à moins d'un an − dettes à moins d'un an
- **Chiffres nécessaires** : [fonds de roulement](#montants-calculés)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Ne se compare pas d'une société à l'autre : il dépend de leur taille.

### Prêts sur dépôts

`loans_to_deposits` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Part des dépôts déjà prêtée. Au-delà de 100 %, la banque emprunte ailleurs pour prêter.

- **Formule** : crédits accordés / dépôts des clients
- **Chiffres nécessaires** : crédits accordés ; dépôts des clients
- **Métiers** : banque, métier inconnu
- **Limites** : Ne dit rien de la stabilité des dépôts. Crédits comptés après les pertes attendues.

## Dettes

### Dette / capitaux propres

`debt_to_equity` · nombre de fois · exercice, douze derniers mois, trimestre

Ce que la société doit à ses prêteurs pour chaque euro de ses actionnaires.

- **Formule** : dette totale / capitaux propres, minoritaires compris
- **Chiffres nécessaires** : [dette totale](#montants-calculés) ; [capitaux propres, minoritaires compris](#montants-calculés)
- **Métiers** : tous sauf banque, crédit, bourse et gestion d'actifs
- **Limites** : Dette : emprunts à court et long terme, sans fournisseurs, ni provisions, ni retraites. Loyers non comptés. Invalide si les capitaux propres sont négatifs.

### Dette / actif

`debt_to_assets` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Part de ce que la société possède qui est financée par des emprunts.

- **Formule** : dette totale / total de l'actif
- **Chiffres nécessaires** : [dette totale](#montants-calculés) ; total de l'actif
- **Métiers** : tous sauf banque, crédit, bourse et gestion d'actifs
- **Limites** : Dette : emprunts à court et long terme, sans fournisseurs, ni provisions, ni retraites. Loyers non comptés.

### Dette / capital

`debt_to_capital` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Part des prêteurs dans l'argent confié à la société.

- **Formule** : dette totale / (dette totale + capitaux propres, minoritaires compris)
- **Chiffres nécessaires** : [dette totale](#montants-calculés) ; [dette et capitaux propres](#montants-calculés)
- **Métiers** : tous sauf banque, crédit, bourse et gestion d'actifs
- **Limites** : Dette : emprunts à court et long terme, sans fournisseurs, ni provisions, ni retraites. Loyers non comptés. Dépasse 100 % quand les capitaux propres sont négatifs.

### Dette nette

`net_debt` · montant, dans la devise des comptes · exercice, douze derniers mois, trimestre

Ce qui resterait dû si la société utilisait tout son argent pour rembourser. Négative : elle a plus d'argent que de dettes.

- **Formule** : dette totale − trésorerie − placements à court terme
- **Chiffres nécessaires** : [dette nette](#montants-calculés)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Dette : emprunts à court et long terme, sans fournisseurs, ni provisions, ni retraites. Loyers non comptés. Les placements à plus d'un an ne sont pas déduits, même très sûrs.

### Dette nette / EBITDA

`net_debt_to_ebitda` · nombre de fois · exercice, douze derniers mois

Nombre d'années d'EBITDA qu'il faudrait pour rembourser la dette.

- **Formule** : dette nette, loyers compris en IFRS / EBITDA
- **Chiffres nécessaires** : [dette nette, loyers compris](#montants-calculés) ; [EBITDA](#montants-calculés)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Invalide si l'EBITDA est nul ou négatif. L'EBITDA n'est pas de l'argent disponible : il faut encore payer les impôts, les intérêts et les investissements. En IFRS, les loyers sont comptés dans la dette, puisque l'EBITDA ne les déduit pas.

### Couverture des intérêts

`interest_coverage` · nombre de fois · exercice, douze derniers mois, trimestre

Combien de fois l'activité paie les intérêts de la dette. Sous 1, elle n'y suffit pas.

- **Formule** : résultat opérationnel / charges d'intérêts
- **Chiffres nécessaires** : résultat opérationnel ; charges d'intérêts
- **Métiers** : tous sauf banque, crédit, bourse et gestion d'actifs
- **Limites** : Intérêts comptabilisés, pas payés. En IFRS, l'étiquette courante est « coûts financiers », plus large : la couverture est alors sous-estimée, et marquée estimée.

### Prêts en difficulté

`nonaccrual_loans_ratio` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Part des prêts que la banque ne pense plus voir remboursés normalement.

- **Formule** : prêts dont les intérêts ne sont plus comptés / crédits accordés
- **Chiffres nécessaires** : prêts dont les intérêts ne sont plus comptés ; crédits accordés
- **Métiers** : banque, métier inconnu
- **Limites** : Un peu plus étroit que les « prêts non performants » : ceux en retard de plus de 90 jours mais encore comptés n'y sont pas. Crédits comptés après les pertes attendues.

## Qualité de la trésorerie

### Trésorerie libre

`free_cash_flow` · montant, dans la devise des comptes · exercice, douze derniers mois, trimestre

Argent encaissé par l'activité, une fois payés ses équipements.

- **Formule** : trésorerie d'exploitation − investissements
- **Chiffres nécessaires** : [trésorerie libre](#montants-calculés)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Les remboursements de dettes et les achats de sociétés n'en sont pas retirés : ce n'est pas de l'argent libre de tout engagement. En IFRS, elle est avant loyers, et parfois avant intérêts : une réserve le dit.

### Marge de trésorerie libre

`free_cash_flow_margin` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Argent restant pour chaque euro vendu.

- **Formule** : (trésorerie d'exploitation − investissements) / ventes
- **Chiffres nécessaires** : [trésorerie libre](#montants-calculés) ; ventes
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Varie beaucoup d'une année à l'autre avec les investissements. Les remboursements de dettes et les achats de sociétés n'en sont pas retirés : ce n'est pas de l'argent libre de tout engagement.

### Bénéfice encaissé

`cash_conversion` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Si le bénéfice annoncé entre vraiment en caisse. Durablement sous 100 %, il mérite un examen.

- **Formule** : trésorerie d'exploitation / bénéfice, minoritaires compris
- **Chiffres nécessaires** : trésorerie d'exploitation ; [bénéfice, minoritaires compris](#montants-calculés)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Invalide pour une perte ou un bénéfice nul. Les amortissements et les salaires en actions la placent d'ordinaire au-dessus de 100 %. Très instable quand le bénéfice est petit.

### Bénéfice transformé en trésorerie libre

`free_cash_flow_conversion` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Part du bénéfice qui reste en argent après les investissements.

- **Formule** : (trésorerie d'exploitation − investissements) / bénéfice, minoritaires compris
- **Chiffres nécessaires** : [trésorerie libre](#montants-calculés) ; [bénéfice, minoritaires compris](#montants-calculés)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Basse chez une société qui investit pour grandir. Invalide pour une perte ou un bénéfice nul.

### Poids des investissements

`capex_intensity` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois, trimestre

Part des ventes à remettre dans les équipements et les logiciels.

- **Formule** : investissements / ventes
- **Chiffres nécessaires** : [investissements](#montants-calculés) ; ventes
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Ne sépare pas ce qui entretient de ce qui agrandit. Les équipements loués n'y sont pas.

### Bénéfice non encaissé

`accruals_ratio` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois

Part du bénéfice qui n'existe que sur le papier. Plus elle est haute, moins le bénéfice a tendance à durer (Sloan, 1996).

- **Formule** : (bénéfice, minoritaires compris − trésorerie d'exploitation) / actif moyen
- **Chiffres nécessaires** : [bénéfice non encaissé](#montants-calculés) ; total de l'actif (ouverture et clôture)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : D'ordinaire négative, à cause des amortissements. Mesurée sur le tableau de trésorerie, et non sur les bilans, qu'un rachat de société fausse. Un constat moyen sur des milliers de sociétés ne prouve rien sur une seule.

## Valorisation

### Capitalisation

`market_cap` · montant, dans la devise des comptes · exercice, douze derniers mois

Ce que vaut en bourse l'ensemble des actions ordinaires.

- **Formule** : cours × nombre d'actions
- **Chiffres nécessaires** : [capitalisation](#montants-calculés)
- **Métiers** : tous
- **Limites** : Nombre d'actions du dernier bilan, sans celles à créer. Une division d'actions prouvée depuis les comptes est corrigée ; un doute annule tout. Pas donnée pour un certificat étranger, qui ne vaut pas toujours une action.

### Valeur d'entreprise

`enterprise_value` · montant, dans la devise des comptes · exercice, douze derniers mois

Prix de toute l'activité, quel que soit celui qui l'a financée.

- **Formule** : capitalisation + dette + actions préférentielles + minoritaires − trésorerie et placements à court terme
- **Chiffres nécessaires** : [valeur d'entreprise](#montants-calculés)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Dette et minoritaires au montant du bilan, pas à leur prix de marché. Loyers comptés comme une dette en IFRS seulement. Les retraites à verser n'y sont pas.

### Cours / bénéfice (PER)

`price_to_earnings` · nombre de fois · exercice, douze derniers mois

Nombre d'années de bénéfice actuel contenues dans le cours.

- **Formule** : cours / bénéfice dilué par action
- **Chiffres nécessaires** : [cours](#montants-calculés) ; [bénéfice par action retenu](#montants-calculés)
- **Métiers** : tous
- **Limites** : Exercice : bénéfice dilué publié. Douze derniers mois : bénéfice divisé par les actions existantes. Bénéfice passé, jamais prévu. Invalide pour une perte. Une division d'actions prouvée depuis les comptes est corrigée ; un doute annule tout. Un multiple bas ne prouve pas qu'une action est bon marché.

### Cours / capitaux propres (P/B)

`price_to_book` · nombre de fois · exercice, douze derniers mois

Prix payé pour chaque euro de capitaux propres inscrit au bilan.

- **Formule** : capitalisation / capitaux propres ordinaires
- **Chiffres nécessaires** : [capitalisation](#montants-calculés) ; [capitaux propres ordinaires](#montants-calculés)
- **Métiers** : tous
- **Limites** : Une marque ou un logiciel créé par la société n'est pas au bilan : le multiple est alors très haut sans être anormal. Invalide si les capitaux propres sont négatifs. Un multiple bas ne prouve pas qu'une action est bon marché.

### Cours / ventes (P/S)

`price_to_sales` · nombre de fois · exercice, douze derniers mois

Prix payé pour chaque euro de ventes, même sans bénéfice.

- **Formule** : capitalisation / ventes
- **Chiffres nécessaires** : [capitalisation](#montants-calculés) ; ventes
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Ignore la dette et la marge : ne se compare qu'entre métiers proches. Un multiple bas ne prouve pas qu'une action est bon marché.

### Valeur d'entreprise / EBITDA

`ev_to_ebitda` · nombre de fois · exercice, douze derniers mois

Prix de l'activité en années d'EBITDA, dette comprise.

- **Formule** : valeur d'entreprise / (résultat opérationnel + amortissements)
- **Chiffres nécessaires** : [valeur d'entreprise](#montants-calculés) ; [EBITDA](#montants-calculés)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Invalide si l'un des deux est nul ou négatif. À comparer avec prudence entre IFRS et norme américaine, où les loyers ne sont pas traités pareil. Un multiple bas ne prouve pas qu'une action est bon marché.

### Valeur d'entreprise / ventes

`ev_to_sales` · nombre de fois · exercice, douze derniers mois

Prix de l'activité pour chaque euro de ventes, dette comprise.

- **Formule** : valeur d'entreprise / ventes
- **Chiffres nécessaires** : [valeur d'entreprise](#montants-calculés) ; ventes
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Ne dit rien de la marge. Invalide si la valeur d'entreprise est négative. Un multiple bas ne prouve pas qu'une action est bon marché.

### Rendement de la trésorerie libre

`free_cash_flow_yield` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois

Argent libre produit en un an pour chaque euro de bourse.

- **Formule** : (trésorerie d'exploitation − investissements) / capitalisation
- **Chiffres nécessaires** : [trésorerie libre](#montants-calculés) ; [capitalisation](#montants-calculés)
- **Métiers** : tous sauf banque, assurance, crédit, bourse et gestion d'actifs
- **Limites** : Une année d'investissements exceptionnels, ou exceptionnellement faibles, le déforme. Négatif quand la société dépense plus qu'elle n'encaisse.

### Rendement du dividende

`dividend_yield` · pourcentage (0,25 se lit 25 %) · exercice, douze derniers mois

Dividende déjà versé ou décidé, pour chaque euro placé.

- **Formule** : dividende par action de la période / cours
- **Chiffres nécessaires** : [dividende par action retenu](#montants-calculés) ; [cours](#montants-calculés)
- **Métiers** : tous
- **Limites** : Dividende passé, qui peut baisser. Sans dividende publié, l'indicateur manque : cela ne veut pas dire qu'il n'y en a pas. Une division d'actions prouvée depuis les comptes est corrigée ; un doute annule tout.

## Anomalies

Un écart entre deux indicateurs qui devraient aller ensemble, ou une situation qui dure. Une
anomalie est une question à poser, pas une réponse : elle ne dit jamais pourquoi. Sa gravité mesure
la taille de l'écart, pas le danger pour la société. Une règle impossible à vérifier est signalée
comme telle (`not_checked`) : elle n'est jamais confondue avec « rien à signaler » (`clear`).

### Les ventes montent, la marge opérationnelle baisse

`revenue_up_margin_down` · exercice, douze derniers mois

Peut indiquer des coûts qui montent plus vite que les prix, des remises, ou des dépenses faites pour grandir. À vérifier dans le rapport.

- **Règle** : Ventes en hausse d'au moins 2 % et marge en baisse d'au moins 1 point (moyenne à partir de 3, forte à partir de 6).
- **Limites** : Une charge exceptionnelle ou le rachat d'une activité moins rentable donnent le même constat.

### Le bénéfice monte, l'argent encaissé baisse

`income_up_cash_down` · exercice, douze derniers mois

Peut indiquer des ventes pas encore payées, des stocks qui gonflent, ou un bénéfice tiré d'éléments sans encaissement. À vérifier dans le rapport.

- **Règle** : Bénéfice en hausse d'au moins 5 % et trésorerie d'exploitation en baisse d'au moins 10 % (moyenne à partir de 25 %, forte à partir de 50 %).
- **Limites** : Un gros client qui paie quelques jours après la clôture suffit. Un an ne fait pas une tendance.

### La dette grandit plus vite que l'EBITDA

`debt_faster_than_ebitda` · exercice, douze derniers mois

Est compatible avec un remboursement plus long qu'avant. Peut aussi financer un investissement qui n'a pas encore rapporté. À vérifier dans le rapport.

- **Règle** : Dette en hausse, d'au moins 10 points de plus que l'EBITDA (moyenne à partir de 25, forte à partir de 50). Seulement si la dette dépasse six mois d'EBITDA.
- **Limites** : Quand l'EBITDA passe en perte, la règle ne peut pas calculer d'écart : le constat est absent alors que la situation est pire.

### Le goodwill grandit bien plus vite que l'actif

`goodwill_faster_than_assets` · exercice, douze derniers mois

Est compatible avec un ou plusieurs rachats de sociétés, payés plus que ce qu'elles possédaient. Une dépréciation future est possible si elles rapportent moins que prévu.

- **Règle** : Goodwill en hausse, d'au moins 10 points de plus que l'actif (moyenne à partir de 25, forte à partir de 50). Seulement s'il pèse au moins 5 % de l'actif.
- **Limites** : Un goodwill qui monte ne veut pas dire que le rachat était mauvais.

### Les créances clients grandissent plus vite que les ventes

`receivables_faster_than_revenue` · exercice, douze derniers mois

Peut indiquer des clients qui paient plus tard, ou des ventes faites juste avant la clôture. À vérifier dans le rapport.

- **Règle** : Créances en hausse, d'au moins 10 points de plus que les ventes (moyenne à partir de 25, forte à partir de 50). Seulement si elles pèsent au moins 5 % des ventes.
- **Limites** : Une société rachetée en fin d'année apporte toutes ses créances mais peu de ventes.

### Les stocks grandissent plus vite que les ventes

`inventory_faster_than_revenue` · exercice, douze derniers mois

Peut indiquer des produits qui se vendent moins bien que prévu, ou au contraire une préparation à une forte demande. À vérifier dans le rapport.

- **Règle** : Stocks en hausse, d'au moins 10 points de plus que les ventes (moyenne à partir de 25, forte à partir de 50). Seulement s'ils pèsent au moins 5 % des ventes.
- **Limites** : La hausse du prix des matières premières gonfle les stocks sans qu'il y ait plus de marchandises.

### Le bénéfice par action n'évolue pas comme le bénéfice

`eps_differs_from_income` · exercice

Est compatible avec un nombre d'actions qui a changé : rachats d'actions si le bénéfice par action va plus vite, création d'actions s'il va moins vite.

- **Règle** : Au moins 5 points d'écart entre les deux croissances (moyen à partir de 15, fort à partir de 30).
- **Limites** : Un bénéfice par action très petit est arrondi au centime : l'écart peut n'être qu'un arrondi.

### La trésorerie libre est négative depuis plusieurs exercices

`negative_free_cash_flow` · exercice

La société dépense plus qu'elle n'encaisse. Elle devra sans doute puiser dans sa trésorerie, emprunter ou créer des actions si cela continue.

- **Règle** : Trésorerie libre négative deux exercices de suite (moyenne à partir de trois, forte à partir de cinq).
- **Limites** : Courant chez une jeune société ou pendant un grand chantier.

### La marge opérationnelle baisse depuis plusieurs trimestres

`margin_keeps_falling` · trimestre

Peut indiquer une dégradation durable plutôt qu'un accident. Requiert un examen des causes données par la société.

- **Règle** : Marge inférieure d'au moins un demi-point à celle du même trimestre un an plus tôt, trois trimestres de suite (moyenne à partir de quatre, forte à partir de six).
- **Limites** : Le même trimestre exceptionnel de l'année d'avant peut servir de base trop haute.

## Métiers

Ce qu'il faut regarder d'abord dans chaque métier, sans note ni classement. Un indicateur que les
analystes suivent, mais que les données publiques ne permettent pas de calculer, est annoncé absent
avec sa raison.

### Banque

- **À regarder** : Coefficient d'exploitation ; Marge d'intérêt sur l'actif ; Rentabilité des capitaux propres (ROE) ; Prêts sur dépôts ; Prêts en difficulté ; Levier financier ; Cours / capitaux propres (P/B)
- **Ratio CET1** (`cet1_ratio`), absent : Il est dans le rapport remis au régulateur. Moins d'une banque américaine sur trois l'étiquette aussi dans ses comptes.
- **Marge nette d'intérêt** (`net_interest_margin`), absent : Il faudrait la moyenne des actifs qui portent intérêt, publiée sans étiquette. La marge d'intérêt sur l'actif entier s'en approche.

### Assurance

- **À regarder** : Sinistres sur primes ; Rentabilité des capitaux propres (ROE) ; Levier financier ; Cours / capitaux propres (P/B)
- **Ratio combiné** (`combined_ratio`), absent : Il faudrait les frais d'acquisition et de gestion rapportés aux primes : chaque assureur les étiquette à sa façon.
- **Ratio de solvabilité** (`solvency_ratio`), absent : Il est dans le rapport remis au régulateur, pas dans les comptes.

### Crédit, bourse et gestion d'actifs

- **À regarder** : Rentabilité des capitaux propres (ROE) ; Rentabilité de l'actif (ROA) ; Levier financier ; Cours / capitaux propres (P/B)

### Technologie

- **À regarder** : Croissance des ventes sur un an ; Marge brute ; Poids de la recherche ; Poids des salaires en actions ; Marge de trésorerie libre
- **Revenus récurrents** (`recurring_revenue`), absent : Donné dans le texte des rapports, sans étiquette : aucun fichier public ne le range.

### Commerce

- **À regarder** : Croissance des ventes sur un an ; Marge brute ; Marge opérationnelle ; Rotation des stocks ; Rotation des créances
- **Ventes à magasins comparables** (`same_store_sales`), absent : Donné dans le texte des rapports, sans étiquette : aucun fichier public ne le range.

### Industrie

- **À regarder** : Marge opérationnelle ; Rentabilité du capital investi (ROIC) ; Poids des investissements ; Rotation de l'actif ; Rotation des stocks ; Fonds de roulement ; Poids de la recherche

### Immobilier

- **À regarder** : Dette nette / EBITDA ; Dette / actif ; Couverture des intérêts ; Rendement du dividende
- **FFO, le bénéfice hors amortissement des immeubles** (`ffo`), absent : Il faut retirer les gains sur les immeubles vendus et n'ajouter que l'amortissement des immeubles. Beaucoup de foncières n'étiquettent pas ces gains.
- **AFFO, le FFO après travaux d'entretien** (`affo`), absent : Aucune définition commune : chaque foncière choisit la sienne.
- **Actif net réévalué** (`nav`), absent : Aux États-Unis, les immeubles restent à leur prix d'achat : leur valeur d'aujourd'hui n'est pas publiée.
- **Taux d'occupation** (`occupancy`), absent : Donné dans le texte des rapports, sans étiquette : aucun fichier public ne le range.

### Énergie

- **À regarder** : Marge opérationnelle ; Poids des investissements ; Trésorerie libre ; Dette nette ; Dette nette / EBITDA
- **Production** (`production`), absent : Donné dans le texte des rapports, sans étiquette : aucun fichier public ne le range.
- **Réserves prouvées** (`reserves`), absent : Publiées une fois par an, en barils et en mètres cubes, par région : aucun total commun à toutes les sociétés.

## Comparaison avec d'autres sociétés

- Même code d'activité de la SEC. Sans ce code, seules les banques et les assurances se comparent.
- Douze mois qui se terminent à six mois d'écart au plus.
- Les trente plus proches en taille : ventes, ou actif d'une société financière.
- Jamais de montants : seulement des rapports, des multiples et des croissances.
- Milieu du groupe à partir de trois valeurs. Quarts et rang à partir de huit.
- Le rang est la part des autres qui ont une valeur plus basse. Haut ne veut pas dire bon, et un
  multiple plus bas que celui des autres ne prouve pas qu'une action est bon marché.

| Réserve | Phrase |
| --- | --- |
| `small_group` | Moins de huit sociétés comparables : le milieu du groupe est fragile. |
| `sizes_not_comparable` | Certaines sont plus de dix fois plus grandes ou plus petites, ou de taille inconnue. |
| `other_accounting_standard` | Certaines suivent une autre norme comptable : les mêmes mots n'y couvrent pas toujours les mêmes montants. |
| `other_currency` | Certaines publient dans une autre devise. Seuls des rapports sont comparés, jamais des montants. |
| `some_values_are_estimated` | Une partie des valeurs comparées est approchée. |

## Montants calculés

| Montant | Code | Calcul |
| --- | --- | --- |
| Marge brute | `gross_profit` | Marge brute publiée ; sinon ventes − coût des ventes, si l'étiquette couvre tout ce qui a été vendu. |
| EBITDA | `ebitda` | Résultat opérationnel + amortissements. |
| Bénéfice des actions ordinaires | `common_income` | Bénéfice publié des actions ordinaires ; sinon bénéfice du groupe ; sinon bénéfice total, si aucun minoritaire n'est publié. |
| Bénéfice, minoritaires compris | `total_income` | Bénéfice total ; sinon bénéfice du groupe. |
| Résultat opérationnel après impôt | `after_tax_operating_profit` | Résultat opérationnel × (1 − impôt / résultat avant impôt). Une perte ne paie pas d'impôt. |
| Capitaux propres ordinaires | `common_equity` | Capitaux propres du groupe − actions préférentielles ; sinon capitaux propres totaux, si aucun minoritaire n'est publié. |
| Capitaux propres, minoritaires compris | `total_equity` | Capitaux propres totaux ; sinon ceux du groupe. |
| Dette totale | `total_debt` | Dette publiée ; sinon dette à plus d'un an + dette à moins d'un an ; sinon dette à plus d'un an + part de l'année + emprunts à court terme ; sinon dette longue + emprunts à court terme ; sinon dette à plus d'un an. Jamais le total des dettes et provisions. |
| Dette de loyers | `lease_debt` | Loyers à payer ; sinon part à plus d'un an + part à moins d'un an. |
| Dette, loyers compris | `debt_with_leases` | En IFRS, dette totale + dette de loyers. Sinon, dette totale. |
| Trésorerie et placements à court terme | `liquid_funds` | Trésorerie + placements à court terme, s'ils sont publiés ; sinon trésorerie et placements réunis. |
| Dette nette | `net_debt` | Dette totale − trésorerie et placements à court terme. |
| Dette nette, loyers compris | `net_debt_with_leases` | Dette, loyers compris en IFRS − trésorerie et placements à court terme. |
| Capital investi | `invested_capital` | Capitaux propres, minoritaires compris + dette nette, loyers compris en IFRS. |
| Investissements | `capital_expenditure` | Investissements publiés ; sinon investissements corporels + incorporels + logiciels. Compté en positif, comme dans les rapports. |
| Trésorerie libre | `free_cash_flow` | Trésorerie d'exploitation − investissements. |
| Bénéfice non encaissé | `accruals` | Bénéfice, minoritaires compris − trésorerie d'exploitation. |
| Actif vite disponible | `quick_assets` | Trésorerie et placements à court terme + créances clients. |
| Fonds de roulement | `working_capital` | Actif à moins d'un an − dettes à moins d'un an. |
| Dette et capitaux propres | `capital` | Dette totale + capitaux propres, minoritaires compris. |
| Revenus bancaires | `banking_income` | Marge d'intérêt + autres revenus, avant les pertes sur les prêts. |
| Cours | `price` | Dernier cours connu, converti dans la devise des comptes si besoin. |
| Taux de change | `exchange_rate` | Taux fourni avec sa date et sa source, à une semaine près du cours. |
| Actions reçues pour une ancienne | `split_ratio` | Divisions et regroupements d'actions prouvés depuis la publication. |
| Nombre d'actions retenu | `share_count` | Actions à la clôture ; sinon moyenne diluée ; sinon bénéfice / bénéfice par action. Les deux premiers ne servent que si un autre de ces chiffres les confirme. Une moyenne ne sert pas si elle a changé de plus d'un quart depuis l'exercice d'avant. |
| Capitalisation | `market_cap` | Cours × nombre d'actions retenu. |
| Part des minoritaires et des actions préférentielles | `other_claims` | Actif − dettes − capitaux propres du groupe ; sinon capitaux propres totaux − ceux du groupe. Plus les actions préférentielles. |
| Valeur d'entreprise | `enterprise_value` | Capitalisation + dette nette, loyers compris en IFRS + part des minoritaires et des actions préférentielles. |
| Bénéfice par action retenu | `earnings_per_share` | Bénéfice dilué par action publié ; sinon bénéfice des actions ordinaires / nombre d'actions retenu. |
| Dividende par action retenu | `dividends_per_share` | Dividende par action publié ; sinon dividendes versés / nombre d'actions retenu. |

## Statuts

| Statut | Sens |
| --- | --- |
| `calculated` | Calculé sur des chiffres publiés. |
| `estimated` | Calculé, mais une réserve le rend approché. |
| `unavailable` | Il manque un chiffre, ou il est trop douteux. |
| `invalid` | Les chiffres sont là, mais le résultat n'aurait pas de sens. |
| `insufficient_history` | Il faudrait des comptes plus anciens. |
| `not_applicable` | L'indicateur n'a pas de sens pour ce métier. |

## Raisons d'une absence

| Raison | Statut | Phrase |
| --- | --- | --- |
| `missing_figure` | `unavailable` | Un chiffre nécessaire n'est pas dans les comptes publiés. |
| `rejected_figure` | `unavailable` | Un chiffre nécessaire a été trouvé, mais il est trop douteux. |
| `mixed_units` | `unavailable` | Les montants ne sont pas dans la même unité. |
| `parts_above_total` | `unavailable` | Une partie est plus grande que le total qui devrait la contenir. |
| `tax_rate_unusable` | `unavailable` | Le taux d'impôt de la période est négatif ou dépasse 100 %. |
| `zero_denominator` | `invalid` | Le diviseur est nul. |
| `negative_denominator` | `invalid` | Le diviseur est négatif : le résultat se lirait à l'envers. |
| `negative_numerator` | `invalid` | Le montant à diviser est nul ou négatif : le multiple se lirait à l'envers. |
| `zero_base` | `invalid` | Le montant de départ est nul. |
| `loss_to_profit` | `invalid` | Une perte est devenue un gain : aucun pourcentage n'a de sens. |
| `profit_to_loss` | `invalid` | Un gain est devenu une perte : aucun pourcentage n'a de sens. |
| `still_loss` | `invalid` | Montant négatif aux deux dates : aucun pourcentage n'a de sens. |
| `different_lengths` | `invalid` | Les deux périodes n'ont pas la même durée. |
| `different_contents` | `invalid` | Le montant n'est pas fait des mêmes chiffres aux deux dates. |
| `irregular_year` | `invalid` | L'exercice ne dure pas douze mois. |
| `no_earlier_period` | `insufficient_history` | Il faudrait une période plus ancienne. |
| `other_business` | `not_applicable` | Cet indicateur n'a pas de sens pour le métier de cette société. |
| `no_price` | `unavailable` | Aucun cours ne peut être rapproché de ces comptes. |
| `price_before_accounts` | `unavailable` | Le dernier cours est plus ancien que la sortie des comptes. |
| `no_exchange_rate` | `unavailable` | Le cours et les comptes sont dans deux devises, sans taux de change du même moment. |
| `unexplained_price_jump` | `unavailable` | Le prix a changé d'échelle depuis la sortie des comptes : peut-être une division d'actions. |
| `unknown_share_ratio` | `unavailable` | Ce titre est un certificat : le nombre d'actions qu'il représente n'est pas publié. |
| `unconfirmed_share_count` | `unavailable` | Le nombre d'actions publié n'est pas confirmé par les autres chiffres des comptes, ou il a beaucoup changé pendant l'exercice. |
| `unconfirmed_per_share_amount` | `unavailable` | Ce montant par action dépasse le prix de l'action, et rien ne le confirme : c'est sans doute une erreur d'unité dans les comptes. |

## Réserves

| Réserve | Rend le résultat approché | Phrase |
| --- | --- | --- |
| `restated_since_first_published` | non | La société a corrigé un de ces chiffres depuis sa première publication. |
| `computed_by_unverified_subtraction` | non | Un trimestre est obtenu par soustraction, sans pouvoir vérifier le calcul autrement. |
| `tag_differs_between_periods` | oui | D'une date à l'autre, la société n'a pas utilisé les mêmes lignes ou les mêmes étiquettes. |
| `one_more_week_in_one_period` | non | Une des deux périodes compte une semaine de plus. |
| `very_small_starting_value` | non | Le montant de départ était presque nul : le pourcentage est énorme. |
| `opening_balance_missing` | oui | Bilan d'ouverture inconnu : la clôture remplace la moyenne. |
| `lease_income_may_be_outside_revenue` | oui | Les ventes publiées sont celles aux clients : les loyers encaissés n'y sont peut-être pas. |
| `operating_profit_above_revenue` | non | Le résultat opérationnel dépasse les ventes : il contient sans doute un gain exceptionnel. |
| `gross_profit_from_cost_of_revenue` | oui | Marge brute non publiée : ventes moins coût des ventes. |
| `depreciation_outside_production_only` | oui | Amortissements publiés sous une étiquette qui exclut en principe ceux de la production. |
| `depreciation_includes_impairment` | non | Les amortissements comprennent des dépréciations exceptionnelles. |
| `preferred_dividends_unknown` | oui | Il y a des actions préférentielles, mais ce qu'elles reçoivent n'est pas publié à part. |
| `preferred_equity_may_be_left_in` | oui | Une partie du bénéfice va à d'autres titres que les actions ordinaires, mais leur part des capitaux propres n'est pas publiée : elle est peut-être comptée ici. |
| `no_minority_interest_shown` | non | La société ne sépare aucune part d'actionnaires minoritaires. |
| `minority_share_left_out` | oui | La part des minoritaires n'est pas comptée, faute de chiffre. |
| `short_term_debt_not_shown` | non | Aucun emprunt à court terme n'est publié : peut-être aucun. |
| `long_term_debt_only` | oui | Seule la dette à plus d'un an est publiée. |
| `some_short_term_debt_left_out` | oui | D'autres emprunts à moins d'un an existent, peut-être non comptés ici. |
| `current_portion_may_be_left_out` | oui | La part à rembourser dans l'année est peut-être en plus de la dette longue publiée. |
| `debt_small_for_its_interest` | oui | Les intérêts payés sont très élevés pour la dette publiée. |
| `interest_includes_other_finance_costs` | oui | Coûts financiers au sens large : ils comprennent sans doute plus que des intérêts. |
| `some_leases_counted_in_debt` | non | La dette publiée comprend certains loyers. |
| `leases_not_shown` | oui | Les loyers à payer ne sont pas publiés. |
| `short_term_investments_not_shown` | non | Aucun placement à court terme n'est publié : peut-être aucun, peut-être rangé ailleurs. |
| `short_term_investments_never_tagged` | oui | Ses placements à court terme ne sont pas repérables dans ses comptes : elle a peut-être plus d'argent disponible, donc moins de dette nette. |
| `listed_shares_left_out` | oui | Elle détient aussi des actions d'autres sociétés, qui ne sont pas comptées ici : elle a peut-être plus d'argent disponible, donc moins de dette nette. |
| `intangible_purchases_not_shown` | non | Les achats de logiciels et de brevets ne sont pas publiés. |
| `interest_paid_outside_operating_cash_flow` | non | Les intérêts payés sont rangés dans le financement : ce montant est avant intérêts. |
| `rents_paid_outside_operating_cash_flow` | non | En IFRS, les loyers payés sont rangés dans le financement : ce montant est avant loyers. |
| `discontinued_operations_included` | non | Le bénéfice comprend des activités vendues ou arrêtées. |
| `price_is_not_an_official_close` | oui | Prix de référence publié par la SEC, pas un cours de clôture. |
| `price_older_than_a_week` | non | Le dernier cours connu date de plus d'une semaine. |
| `accounts_older_than_fifteen_months` | non | Les comptes ont plus de quinze mois. |
| `share_splits_not_checked` | non | Aucune source ne dit si les actions ont été divisées depuis la sortie des comptes. |
| `average_share_count` | oui | Nombre d'actions moyen de la période, faute de celui du dernier jour. |
| `share_count_written_in_thousands_or_millions` | non | La société a écrit son nombre d'actions en milliers ou en millions : son bénéfice par action le prouve. |
| `share_count_from_earnings_per_share` | oui | Nombre d'actions déduit du bénéfice et du bénéfice par action. |
| `future_shares_not_counted` | non | Sans les actions que la société devra peut-être créer. |
| `dividends_from_cash_paid` | oui | Dividende déduit de l'argent versé, actions préférentielles parfois comprises. |
| `per_share_amount_not_confirmed` | oui | Aucun autre chiffre ne confirme ce montant par action. |
