# Données de marché du Portfolio : fiabilisation

Rapport technique de la branche `fix/portfolio-market-data-hardening` (26 décembre 2026).
Point de départ : `master` au commit `04eeb22`, juste après la fusion de la PR #14.

**En bref**

- Chaque point du cahier des charges a été vérifié dans le code avant d'être corrigé. Sur les
  données réelles, les cours d'Euronext n'ont pas bougé, et les comptes annuels d'une seule société sur
  5 992 ont changé, parce qu'ils étaient faux.
- Un second audit a relevé huit points de plus. **Tous étaient fondés, et sont corrigés** (partie 2).
- Contrôler les données réelles a fait trouver d'autres défauts, corrigés aussi. Les plus gros
  touchaient les trimestres de 911 sociétés, et des cours que leur bourse interdit de transmettre.
- Les prix américains de la SEC ne passent plus pour des cours de clôture. **Aucune source
  gratuite, complète et republiable de cours américains en dollars n'a été trouvée.**
- Une panne, un plantage ou une coupure en pleine publication ne peut plus abîmer ce qui est en
  ligne. L'application lit une édition complète, ou la précédente.
- **Aucune publication réelle n'a encore eu lieu sur GitHub avec ce programme.** Elle a été essayée en
  entier sur un GitHub simulé ; la vraie ne peut se faire qu'après la fusion.
- **Un blocage reste ouvert** : les cours d'Euronext et de Sparcero ne peuvent pas être mis dans une
  offre payante sans accord ([`DATA_LICENSES.md`](../DATA_LICENSES.md)).
- Coût : 0 € par mois, aucune bibliothèque ajoutée.

## 1. Premier cahier des charges : points vérifiés et corrigés

### Priorité 0

| Constat vérifié dans le code | Correction |
|---|---|
| Les prix des titres non livrés de la SEC étaient publiés comme « cours de clôture » (`prices-us-*`) | Jeu à part, `sec-ftd-prices-*`, avec `source` et `kind = sec_reference` sur chaque ligne. Aucun jour manquant n'est comblé. |
| Un seul fichier mélangeait Euronext et Sparcero, sans dire d'où venait chaque cours | Un fichier par source ; `source`, `kind` et l'heure du dernier échange quand elle est connue |
| Aucun registre des licences | `DATA_LICENSES.md`, plus un blocage dans le programme (renforcé depuis, voir partie 2) |
| La tâche publiait même après un plantage de la préparation (`if: !cancelled()`) | La publication est une autre tâche, qui ne démarre que si la préparation a réussi |
| Les fichiers en ligne étaient écrasés un par un, sans contrôle | Contrôle complet de chaque fichier, puis publication sous un nouveau nom. Un fichier vide, illisible ou amputé d'un cinquième garde sa version précédente. |
| Rouge ou vert, sans détail | Quatre états par source (`success`, `partial_success`, `failed`, `skipped`), un tableau sur la page de l'exécution et un rapport `quality.json` |

### Priorité 1

| Constat vérifié dans le code | Correction |
|---|---|
| Un quatrième trimestre calculé ne se distinguait pas d'un trimestre publié | Chaque chiffre calculé garde les deux périodes de la soustraction, et si le calcul a été confirmé par les trimestres publiés |
| Un chiffre douteux disparaissait sans explication | `rejected` donne la raison : périmètre changé, somme fausse, taille invraisemblable… |
| Une valeur infinie ou « pas un nombre » n'était pas écartée partout | Refusée à la lecture et de nouveau au contrôle du fichier |
| « La SEC a répondu » valait « les comptes sont complets » | Sociétés attendues, lues, refusées (avec la raison), sans rapport annuel ou trimestriel, périmées |
| Dix jours de rattrapage : un rapport français mis en ligne tard était perdu | Fenêtre de 60 jours, et de 400 jours la première nuit et le dimanche, sans relire ce qui est déjà connu |
| Étiquettes comptables reconnues par un bout d'adresse (`"/ifrs-full" in uri`) | Adresse officielle complète. L'étiquette d'origine est publiée avec le chiffre. |
| Euronext : annulations et corrections ignorées | Rapprochées par numéro de transaction ; doublons comptés une fois ; devise contrôlée ; heure gardée |
| Divisions d'actions non traitées | Sauts de prix expliqués par les déclarations de la société, voir plus bas |
| Redirections suivies avant d'être contrôlées (sauf avec une clé) ; ni port ni identifiants vérifiés | Aucune redirection n'est suivie, port 443 seulement. Les six sources n'en ont pas besoin. |
| Réponse 429 jamais retentée, aucun rythme imposé | Quatre essais au plus, `Retry-After` respecté, cinq demandes par seconde à la SEC pour tout le programme |
| Rapport XML : entités refusées, mais pas la déclaration de type ni l'imbrication extrême | Toute déclaration interne refusée, 500 niveaux au plus. Un rapport piégé ne coûte que lui-même. |
| Une seule tâche GitHub avec tous les droits et tous les secrets ; actions suivies par numéro de version | `prepare` lit sans pouvoir écrire, `publish` écrit sans voir de secret, actions figées à un commit exact |

### Trouvés en plus

| Défaut | Correction | Effet mesuré |
|---|---|---|
| Les trimestres lisaient aussi les documents d'assemblée générale (DEF 14A). Leur tableau des salaires des dirigeants recopie le bénéfice, parfois mille fois trop grand, souvent le jour du rapport annuel. | Ces documents ne sont plus lus | 911 sociétés sur 5 099 corrigées ou complétées, dont FedEx et Consolidated Edison |
| Une annonce de résultats sautée à cause d'une panne passagère de la SEC était perdue : son jour comptait comme lu. | Second essai une fois les autres annonces lues ; sinon le numéro du dépôt est noté (`missed`) et lui seul est redemandé la nuit suivante, pendant dix jours | Observé en vrai le 26 décembre : deux annonces sur quatre jours, erreurs 502 |
| Sparcero liste les jours où il sait que des échanges manquent (`incomplete_days`) ; ces cours étaient publiés | Écartés. Le cours vient alors d'une autre bourse, ou reste absent. | Sur 656 622 cours, 9 712 changent (524 de plus de 5 %) et 4 977 disparaissent |

### Priorité 2

Fiche d'identité des titres, commencée : voir « Identité d'un titre ».

### Déjà en place avant cette branche

Conservé tel quel : HTTPS et nom de site contrôlés, taille maximale, délai d'attente, entités XML
refusées, quatrième trimestre = année moins neuf mois, vérifié et laissé vide dans le doute, comptes consolidés seulement, transactions hors carnet
d'Euronext écartées, jours sans échange de Sparcero écartés, chiffres français contrôlés selon la
précision déclarée.

## 2. Audit final de la PR

Un audit indépendant de la PR a relevé huit points. Chacun a été vérifié dans le code : **les huit
étaient fondés**, et sont corrigés.

| Constat | Correction | Preuve |
|---|---|---|
| **1. Licences.** Une seule date pour toutes les sources ; une page sur la vie privée citée comme preuve pour la SEC | Par source : statut `verified`, `restricted` ou `uncertain`, page de preuve et date. Incertaine, ou relue il y a plus de 180 jours (`--licence-max-age`) : rien de neuf n'est publié. | `TestLicences` compare le programme et `DATA_LICENSES.md`, source par source |
| **2. Contenu des JSON.** Un fichier lisible mais absurde passait | `record_checks.py` : un contrôle par famille (comptes français, américains, trimestres, annonces). Champs, types, périodes, devise, identifiants, doublons, chiffres publiés ou calculés, provenance. Un JSON sans contrôle prévu n'est jamais publié. | `test_market_records.py`, 242 cas |
| **3. Divisions d'actions.** Le nombre d'actions était pris au bout d'une liste triée | Chaque nombre garde son rapport, sa date de sortie et la mention « corrigé ». Deux nombres pour le même jour : le rapport corrigé l'emporte, sinon le saut reste `unknown`, sans prix corrigé. | `TestShareCounts`, `TestOtherSecurities` |
| **4. Annonces de résultats.** Un second essai remplaçait le jour entier | Fusion par numéro de dépôt. Une annonce lue n'est jamais perdue, et seuls les dépôts illisibles sont redemandés. | `TestRecovery` : plusieurs nuits, dépôts différents à chaque fois |
| **5. Couverture de la SEC.** Calculée sur les seuls titres qui ont un prix : 26,8 % | Calculée sur tous les titres attendus : **21,5 %**. Avertissement « jeu à trous » dans le manifeste et dans `NOTICE.txt`. | `test_coverage_is_measured_over_every_expected_security` |
| **6. Manifeste.** Peu de contrôles avant de s'y fier | Édition, édition précédente, SHA-256, tailles, nombres de lignes, noms uniques, extensions, sources et version contrôlés avant tout téléchargement et tout effacement | `TestMalformedManifest` : 40 manifestes faux, rien téléchargé, envoyé ni effacé |
| **7. Vie d'une édition.** Des scénarios n'étaient pas testés | Les dix scénarios demandés sont testés, voir « Tests ». Deux défauts trouvés en les écrivant, plus bas. | `TestPublication` |
| **8. Validation finale.** Ne pas confondre tests et publication réelle | Voir « Ce qui a été essayé, et ce qui ne l'a pas été » | — |

**Trouvé en plus pendant cette reprise**

| Défaut | Correction | Effet mesuré |
|---|---|---|
| gettex interdit de transmettre ses cours, et plusieurs bourses allemandes le font payer ; Sparcero les donnait quand même | Trois bourses gardées : Tradegate, Milan, Amsterdam | 3 502 → 2 120 actions américaines avec un cours en euros |
| La première nuit ne chargeait que les rapports français des 60 derniers jours | L'année entière la première nuit, puis chaque dimanche | 22 → 288 sociétés |
| Les divisions d'une action étaient attribuées aussi à ses bons de souscription et actions de préférence | Un titre secondaire doit montrer le même saut que l'action ordinaire | Compris dans les verdicts ci-dessous |
| Une société qui cite plusieurs rapports de division en avait toujours un proche du prix | Plusieurs rapports ne prouvent plus rien sans le nombre d'actions | 81 sociétés concernées |
| Deux prix de la SEC pour le même titre le même jour : le dernier lu l'emportait | Ce jour-là n'a pas de prix | 3 cas en quinze mois |
| Des trimestres se chevauchaient (société rachetée, période de quatre mois) | Les mêmes jours ne comptent jamais deux fois | 38 sociétés |
| Un bénéfice par action plus grand que le bénéfice passait | Refusé | 1 société dans les fichiers de décembre |
| Une seule société fausse aurait bloqué le fichier de toutes les autres | Elle est laissée de côté et nommée dans `quality.json` | — |
| Un manifeste archivé à moitié envoyé pouvait servir de secours, ou bloquer le ménage | Seuls les manifestes entiers comptent | — |
| Deux publications en même temps : la plus lente écrasait l'autre | Second contrôle juste avant la bascule : elle s'arrête | — |

## 3. Les prix : ce que chaque fichier veut dire

| `kind` | Sens | Fichier |
|---|---|---|
| `last_trade` | Dernière transaction du carnet d'ordres, enchère de clôture comprise | `prices-euronext-AAAA-MM` |
| `delayed_close` | Clôture de la séance officielle, donnée après coup | `prices-sparcero-AAAA-MM` |
| `sec_reference` | Clôture de la veille citée par la SEC, certains jours seulement | `sec-ftd-prices-AAAA-MM[ab]` |

- **Aucun de ces prix n'est présenté comme un cours officiel de clôture**, faute de source qui le
  donne et permette de le republier.
- **Bourses fermées** : la tâche part à 4 h 17 UTC, après la clôture en Europe comme aux États-Unis et
  avant l'ouverture européenne. Lancée à un autre moment, elle laisse toujours de côté la journée en
  cours : un cours pris en pleine séance n'est jamais publié comme une clôture.
- **Prix absent** : il n'y a pas de ligne. Rien n'est recopié ni interpolé.
- **Prix calculé** : jamais publié. Les prix corrigés se calculent sur le PC, avec `adjust_prices`.

**Euronext.** Les fichiers n'ont pas de colonne qui désigne l'enchère de clôture. Les transactions
de l'enchère y figurent, ce sont les dernières de la séance. Sur 13 fichiers réels, l'ancien et le
nouveau code donnent les mêmes 6 531 cours. Comparés à Sparcero, qui les calcule de son côté, 6 085
cours sur 6 180 sont identiques (98,5 %), sur les sept bourses.

**SEC, titres non livrés.** La colonne `PRICE` est la clôture de la veille, et une action n'a de
ligne que si des titres n'ont pas été livrés ce jour-là. La SEC ne garantit pas ce prix. Il arrive
deux à quatre semaines plus tard. Il sert à situer une action sur un an, pas à mesurer un rendement
quotidien ni à tester une stratégie.

**Divisions d'actions.** Un prix qui passe de 1 000 à 100 est soit une division par dix, soit une
catastrophe. `price-jumps-us` donne un verdict pour chaque saut d'au moins 40 % :

- `split` : confirmée par le rapport de division déclaré, par le nombre d'actions, ou par les deux,
  sans qu'aucun rapport ne dise le contraire ;
- `market_move` : vrai mouvement, le nombre d'actions n'a pas bougé ;
- `unknown` : pas de preuve, ou des rapports qui se contredisent. Les prix d'avant ne se comparent plus à ceux d'après, et le prix
  corrigé est marqué indisponible.

Trois séries séparées : `close_raw`, `close_split_adjusted`, `total_return_adjusted`. **La troisième
est toujours indisponible aujourd'hui** : aucune source gratuite et complète de dividendes n'a été
trouvée. Le calcul est écrit et testé.

## 4. Les comptes

- **Quatre états par chiffre d'un trimestre** : *publié* (présent dans `figures`), *calculé* (cité
  dans `derived`, avec la période entière, la période ôtée et `verified`), *refusé* (cité dans
  `rejected`, avec la raison), *manquant* (absent partout). La méthode de calcul est toujours la
  même, année moins neuf mois. L'heure du calcul est celle de l'édition, dans le manifeste.
- **Corrections** : `restated` signale un chiffre que la société a modifié depuis sa première
  publication ; la dernière version est retenue. `comparative` signale une année reprise d'un
  rapport plus récent.
- **Contrôle indépendant** : la somme de quatre trimestres est comparée à l'année, lue séparément dans
  le rapport annuel. Elle tombe juste dans 24 741 cas sur 24 887, soit **99,4 %** (bénéfices, ventes et
  trésorerie, trois exercices par société). Avant le retrait des documents d'assemblée, le bénéfice du
  groupe était faux 189 fois ; il l'est 44 fois. Les écarts restants n'ont pas été étudiés un
  par un.
- **Périmètre** : `scope = consolidated`. Les comptes d'une société seule ou d'une branche
  d'activité sont écartés à la lecture.
- **Précision** : les rapports français donnent la précision de chaque chiffre (`decimals`), et les
  contrôles en tiennent compte. Les fichiers groupés de la SEC ne la donnent pas : un écart de 0,5 %
  entre un cumul et la somme de ses trimestres y passe pour un arrondi ; au-delà, le trimestre calculé
  est refusé. Un trimestre publié qui s'écarte de plus de moitié du calcul est refusé aussi. Entre les
  deux, la dernière version publiée par la société est retenue.
- **`Decimal` n'a pas été introduit.** Sur les 8,33 millions de valeurs du fichier de la SEC, aucune
  ne dépasse 2⁵³ : un nombre ordinaire de Python les garde toutes exactes.

## 5. La publication

```text
sources ──► prepare (lecture seule) ──► contrôle ──► release/ + manifest.json
                                                          │
                                       publish (écriture) ▼
        1. nouveaux fichiers   2. vérification en ligne   3. manifeste, en dernier
```

- Un fichier publié porte l'empreinte de son contenu : `accounts-us.3f9a…c1.json.gz`. Il n'est
  jamais modifié, donc deux éditions ne se mélangent pas.
- `manifest.json` cite chaque fichier avec son empreinte SHA-256, sa taille, son nombre de lignes,
  ses dates, sa source et l'édition où il a changé ; et chaque source avec son état, sa couverture
  et ses conditions.
- Les sept dernières éditions restent en ligne. Seuls les fichiers à empreinte que plus aucune
  d'elles ne cite sont effacés. **Les fichiers d'avant cette branche ne le sont jamais.**
- **Deux publications à la fois** : le fichier GitHub Actions les met à la file (`concurrency`). Si l'une
  passait quand même, l'autre le voit avant d'envoyer, puis juste avant de basculer, et s'arrête.
- **Un manifeste douteux arrête tout** avant le premier téléchargement et le premier effacement.
- **Retour en arrière** : *Actions → Market data → Run workflow*, champ `rollback_to`. L'ancien contenu devient une édition nouvelle, avec le bilan d'idées le plus récent ; `rollback_ideas` reprend aussi les idées d'alors, et efface donc celles publiées depuis.
- **Fichiers par mois**, et non plus par jour, pour les cours et les annonces : GitHub accepte 1 000
  fichiers par version, et l'ancien rythme l'aurait atteint en neuf mois environ.

### Ce que l'application devra faire

1. Lire `manifest.json`. Refuser une valeur de `schema_version` inconnue et garder ses données.
2. Ne télécharger que les fichiers cités dont l'empreinte a changé, puis vérifier cette empreinte.
3. Ne basculer sur la nouvelle édition qu'une fois tous ses fichiers vérifiés.
4. Si un fichier ou le manifeste manque (404 pendant un remplacement), garder l'édition actuelle.
5. Afficher `attribution` à côté des données, et `caveat` quand il y en a un. Ne jamais mettre derrière
   un paiement une source marquée `free_use_only`.

### Changement de format

Aucune application ne lit encore ces fichiers. Le changement est tout de même explicite :

| Avant | Maintenant |
|---|---|
| `prices-AAAA-MM-JJ.csv.gz` | `prices-euronext-AAAA-MM` et `prices-sparcero-AAAA-MM`, avec `day`, `traded_at`, `source`, `kind` |
| `prices-us-AAAA-MM[ab].csv.gz` | `sec-ftd-prices-AAAA-MM[ab]`, colonne `price` au lieu de `close` |
| `results-us-AAAA-MM-JJ.json.gz` | `results-us-AAAA-MM` : par jour, `releases` et `missed`, les dépôts illisibles |
| `accounts*.json.gz`, `quarters-us.json.gz` | Mêmes champs, plus la norme, le périmètre, les étiquettes et la provenance |

La première nuit reprend les anciens fichiers (`legacy.py`). Ils restent en ligne, intacts. Ce
module pourra être retiré après la première édition.

## 6. Identité d'un titre

`tickers-us` relie chaque ISIN à son code en bourse et au numéro SEC de la société, avec
`first_seen` et `replaced_on`. Un changement de code ajoute une ligne et date l'ancienne : le titre
garde son identité, l'ISIN.

Les cours européens sont déjà rangés par ISIN, avec la bourse et la devise. Reste à faire, quand
l'application en aura besoin : type de titre, radiation, catégories d'actions d'une même société.
Migration prévue : ajouter des colonnes à ce fichier et relier `sec-ftd-prices` par code **et date**,
jamais par code seul, car un code peut être réattribué. Le CUSIP n'est pas publié, pour une raison de
licence.

## 7. Sécurité

- Chaque téléchargement annonce le seul site qu'il accepte. Adresses IP, `localhost`, autre port,
  identifiants dans l'adresse et toute redirection sont refusés et testés, avec un vrai serveur local.
- La clé Sparcero ne part que dans un en-tête, vers un seul site. Elle n'apparaît ni dans les
  journaux, ni dans les erreurs, ni dans les fichiers : un test relit tout ce qui est écrit.
- Un nom de fichier lu dans un manifeste ne peut pas désigner un autre dossier.
- `ci.yml` et `pr-review.yml` suivent encore des actions par numéro de version. Ils sont hors du
  périmètre demandé ; les figer aussi est recommandé.

## 8. Couverture réelle

Mesurée le 26 décembre 2026 : une exécution complète du programme final sur les vraies sources, depuis un
PC, sans rien publier, avec l'historique des prix depuis le 10 septembre 2025. Les six sources ont
répondu. Le fichier `quality.json` de chaque édition donne les mêmes compteurs.

| Données | Attendu | Obtenu | Ce qui manque |
|---|---|---|---|
| Cours d'Euronext | 13 fichiers | 13 fichiers, 4 251 titres, 6 531 cours lus, 5 934 publiés | Rien pour ces deux séances. Un titre coté sur plusieurs places n'est publié qu'une fois, là où il s'échange le plus. |
| Comptes français | 318 sociétés, 411 dépôts en 400 jours | **288 sociétés** | 36 dépôts refusés : 21 sans page étiquetée, 12 sans exercice étiqueté, 3 avec des chiffres contradictoires |
| Comptes annuels américains | 7 935 sociétés | 5 992 | 889 absentes des données étiquetées de la SEC, 762 sans rapport annuel, 292 refusées avec leur raison. 331 des sociétés publiées ont des comptes trop anciens, et c'est signalé. |
| Trimestres américains | 7 935 sociétés | 5 098, dont 3 979 avec leurs ventes | 1 868 sans rapport trimestriel ; 1 119 sans ligne « ventes » reconnue |
| Prix de référence de la SEC | 10 314 titres × 310 séances = 3 197 340 prix possibles | 8 307 titres ont au moins un prix ; **688 951 prix, soit 21,5 %** | 2 007 titres n'ont jamais de prix ; dernier jour : 27 novembre 2026 |
| Clôtures de Sparcero | 2 120 titres sur les trois bourses permises | 2 120 titres, 518 009 cours, jusqu'au 24 décembre | 4 808 jours incomplets écartés. Avec toutes les bourses : 3 502 titres. |
| Annonces de résultats | — | 51 sur 6 jours calmes, 1 156 dépôts lus, aucun illisible ; 3 822 sur 50 jours lors d'un essai précédent | Groupes étrangers (6-K) |

**Trimestres, chiffre par chiffre** : 313 878 publiés tels quels ; 82 480 calculés, dont 50 372 confirmés
par les trimestres publiés ; 12 479 corrigés depuis par la société ; 7 544 refusés, surtout parce que
le périmètre a changé (3 720) ou que la taille est invraisemblable (2 584).

**Sauts de prix américains** : 112 divisions ou regroupements prouvés, 3 099 vrais mouvements,
7 636 sans preuve suffisante, donc sans prix corrigé. Avant le second audit : 120, 3 955 et 6 772.

**Comparée à l'exécution d'avant le second audit**, là où la règle n'a pas changé, tout est identique :

- cours d'Euronext et prix de référence de la SEC : aucun écart, sauf 3 jours de la SEC retirés parce que
  deux prix s'y contredisaient ;
- comptes français déjà lus : 485 chiffres sur 485 ;
- comptes annuels américains : une seule société change sur 5 992. Sentinel Holdings affichait un bénéfice
  de 4 770 000 $ par action ; son rapport précédent, cohérent, est publié à la place ;
- trimestres : deux sociétés affichaient « zéro action » et une troisième n'avait aucun chiffre.

**Une deuxième nuit** avait été enchaînée avant le second audit, un jour férié : seuls `manifest.json` et
`quality.json` avaient changé. Elle avait été classée incomplète pour 12 séries muettes de Sparcero sur
18 079. C'est normal chez eux : ils sautent un titre sans aucun cours. L'alerte ne part donc plus
qu'au-delà de 1 %.

## 9. Coût et ressources

| | Première nuit (15 mois de prix, un an de rapports français) | Nuit suivante (jour férié, avant le second audit) |
|---|---|---|
| Durée | 32 min | 8 min |
| Requêtes | 2 321, dont 1 934 à la SEC | 319, dont 121 à la SEC |
| Téléchargé | 11,75 Go, dont 8 Go de rapports français | 1,58 Go |
| Mis en ligne | 13,5 Mo, 55 fichiers | Seulement ce qui change |

Mesuré sur un PC occupé par d'autres essais ; GitHub peut être plus ou moins rapide. Rattraper deux mois
d'annonces ajoute environ une heure, une seule fois. Données les plus lourdes : Sparcero 5,0 Mo, prix de la
SEC 4,2 Mo, trimestres 2,7 Mo.

- **0 € par mois** : dépôt public (GitHub Actions gratuit), version GitHub pour les fichiers, sources
  gratuites, calculs sur le PC de chacun.
- Ce coût ne dépend pas du nombre d'utilisateurs **pour la préparation**. Pour le téléchargement, il
  repose sur GitHub, qui n'annonce pas de limite de trafic pour les versions mais se réserve le droit
  d'arrêter un usage excessif. À surveiller si Iris dépasse quelques milliers d'utilisateurs.
- GitHub arrête une tâche planifiée après 60 jours sans activité dans le dépôt.

## 10. Ce qui reste incertain ou incomplet

1. **Licences** : questions ouvertes de `DATA_LICENSES.md`, dont le blocage avant l'offre payante. Les
   six sont à relire avant le 24 juin 2027 ; sinon plus rien de neuf n'est publié. Ce blocage est voulu.
2. **Cours américains** : pas d'historique quotidien complet en dollars.
3. **Divisions** : un saut inférieur à 40 % n'est pas cherché ; une division de trois pour deux sans
   déclaration reste `unknown` ; les groupes étrangers et les fonds n'ont pas de preuve ; la
   confirmation peut attendre cinq mois, le temps du rapport trimestriel. Les règles plus strictes ont
   aussi perdu de vraies divisions (codes GRI, KITT, SMTK…), rendues à `unknown` : le doute est
   préféré à un prix faux.
4. **Dividendes** : aucune source, donc pas de rendement total.
5. **Résultats des groupes étrangers** cotés aux États-Unis (formulaire 6-K) : pas lus.
6. **Comptes français** : pas de trimestres, et un rapport sans étiquettes est ignoré.
7. **Cours d'Euronext** : dernier échange du carnet, presque toujours égal au cours officiel, sans
   pouvoir le prouver à chaque fois.
8. **Nuit en échec** : GitHub prévient par e-mail la personne qui a modifié la planification en
   dernier. Aucune autre alerte.
9. **Fichiers de la SEC corrigés après coup** : une correction est reprise si elle paraît dans la
   fenêtre relue (170 jours pour les prix), pas au-delà.
10. **Panne de plus de deux jours** : Euronext ne donne que les deux dernières séances. Les cours des
    jours d'avant seraient perdus.
11. **Bascule** : quelques secondes séparent le dernier contrôle du remplacement du manifeste. Seule la
    mise à la file de GitHub Actions (`concurrency`) protège cet instant.
12. **Retour en arrière coupé en plein remplacement** : l'application lirait la dernière édition
    archivée, donc la plus récente, jusqu'à ce qu'on le relance.
13. **Un manifeste gardé qui devient douteux** arrête le ménage : rien n'est effacé, mais les fichiers
    s'accumulent jusqu'à ce que quelqu'un regarde. L'alerte est dans le journal de la nuit.

## 11. Demandes du cahier des charges non suivies

| Demande | Décision |
|---|---|
| Parquet | CSV et JSON compressés gardés : il faudrait une bibliothèque de plusieurs dizaines de Mo, pour vingt Mo de données |
| Numéro CUSIP dans la fiche des titres | Pas publié, base protégée |
| Heure de calcul sur chaque trimestre | Une seule, celle de l'édition : une heure par ligne ferait changer le fichier chaque nuit |
| `decimals` de la SEC | Absent du fichier groupé. L'obtenir demanderait des milliers de téléchargements par nuit. |

## 12. Tests

Suite complète du projet : **3 891 tests réussis, 4 ignorés** (les ignorés ne concernent pas cette branche), dont
791 pour le Portfolio. `ruff`, `mypy --strict`, `bandit`, `semgrep` et `detect-secrets` ne
signalent rien. `actionlint` valide le fichier GitHub Actions.

**Les tests ont eux-mêmes été vérifiés** : 83 règles ont été cassées une par une dans une copie du projet
(contrôle retiré, ordre inversé, licence ignorée…). 79 étaient repérées du premier coup. Les cas ajoutés
pour les 4 autres les repèrent aussi.

### Ce qui a été essayé, et ce qui ne l'a pas été

| | Essayé |
|---|---|
| Lecture des six vraies sources, contrôle et fabrication d'une édition complète | Oui, en entier, sur un PC : six sources sur six, aucun fichier refusé |
| Publication de cette édition, relecture de ses 55 fichiers, reprise pour la nuit suivante | Oui, sur un **GitHub simulé** (un dossier local derrière une fausse commande `gh`) |
| Interruptions, retours en arrière, publications en même temps | Oui, sur le même GitHub simulé |
| **Publication réelle dans la version GitHub `market-data`** | **Non.** Elle demande la fusion dans `master`. |
| **Exécution réelle de `market-data.yml` sur GitHub** | **Non**, pour la même raison |

Les tests réussis ne valent donc pas validation de la publication réelle. À la première nuit : vérifier
les trois tâches au vert, `manifest.json` en ligne, et un fichier au hasard contre son empreinte.

### Les dix scénarios d'une édition

| Scénario | Test (`TestPublication`) |
|---|---|
| 1. Première publication | `test_first_publication_sends_the_manifest_last` |
| 2. Nuit normale | `test_two_nights` |
| 3. Rien de neuf | `test_night_without_anything_new_only_changes_the_manifest` |
| 4. Envoi d'un fichier coupé | `test_line_cut_at_any_moment_never_breaks_the_reading`, `test_half_sent_file_is_sent_again` |
| 5. Envoi du manifeste coupé | `test_interrupted_upload_is_repaired_the_next_night` |
| 6. Retour à une ancienne édition | `test_going_back_to_an_earlier_edition` |
| 7. Retour après un manifeste abîmé | `test_going_back_repairs_a_corrupted_current_manifest` |
| 8. Sept éditions gardées | `test_old_editions_are_forgotten_but_nothing_else`, `test_cleaning_after_a_rollback_keeps_what_the_active_edition_uses` |
| 9. Ménage en échec | `test_failed_cleaning_does_not_fail_the_night`, `test_doubtful_kept_manifest_stops_the_cleaning` |
| 10. Publications en même temps | `test_edition_published_during_the_upload_wins`, `test_rollback_during_the_upload_wins` |

Après chaque ménage, ces tests vérifient que tous les fichiers cités par l'édition en service et par les
éditions gardées sont encore en ligne et entiers.

### Où sont les autres

| Sujet | Où |
|---|---|
| Trimestres : calendrier décalé, 52 et 53 semaines, trimestre manquant, correction, périmètre changé, étiquettes incompatibles, documents d'assemblée | `test_portfolio_quarters.py`, `test_american_accounts.py` |
| Comptes : arrondis, valeurs infinies, groupe ou société seule, provenance | `test_portfolio_accounts.py` |
| Cours : enchère de clôture sur les sept bourses, annulation, correction, doublon, devise, séance manquante, prix faux, volume nul, réponse incomplète | `test_market_data.py`, `test_sparcero_prices.py` |
| Contenu des JSON, famille par famille | `test_market_records.py` |
| Divisions par 2 et par 10, regroupement, dividende, information manquante, rapports corrigés ou contradictoires, titres secondaires | `test_portfolio_splits.py` |
| Annonces : nuits successives, dépôts illisibles ; couverture de la SEC | `test_american_market.py` |
| Adresses piégées, redirections, ports, taille, erreur 429, fuite de clé | `test_market_download.py`, `test_sparcero_prices.py` |
| XML piégé : entités, fichier externe, imbrication, archive abîmée | `test_portfolio_accounts.py` |
| Publication : succès, une ou plusieurs sources en panne, plantage, secret absent, fichier invalide ou raccourci, coupure à chacune des écritures, retour en arrière, anciens fichiers | `test_market_release.py` |

Des tests existants ont changé parce que la règle qu'ils vérifiaient a changé :

- `test_exit_code` et `test_one_american_source_down_does_not_stop_the_others` sont remplacés par la
  classe `TestJob` : une source en panne donne maintenant le code 3, et non plus 1 ;
- `test_prices_have_one_file_per_day_and_never_change_for_nothing` vérifie désormais un fichier par mois ;
- une réponse 429 est maintenant retentée, comme demandé : le test qui attendait un seul essai en attend
  quatre ;
- les redirections ne sont plus suivies du tout : `test_no_address_is_ever_followed` remplace
  `test_same_site_is_followed` ;
- un jour d'annonces incomplet n'est plus relu en entier : `TestRecovery` remplace
  `test_day_with_a_missing_release_is_read_again_the_next_night` ;
- `TestLicences` remplace les deux tests sur la date unique des licences.

## 13. Fichiers modifiés

**Module Portfolio** (`modules/portfolio/`)

| Fichier | Rôle dans cette branche |
|---|---|
| `adapters/report_reader.py` | Adresses officielles des normes, XML piégé refusé |
| `entities/accounting_standard.py`, `entities/company_accounts.py` | Nom de la norme, provenance et refus de chaque chiffre |
| `entities/daily_price.py` | Genre de prix, heure du dernier échange |
| `entities/corporate_action.py` *(nouveau)* | Division, regroupement, dividende, saut de prix |
| `use_cases/build_accounts.py`, `use_cases/build_quarters.py` | Provenance et raisons de refus ; des trimestres ne se chevauchent plus |
| `use_cases/check_accounts.py` | Bénéfice par action plus grand que le bénéfice refusé |
| `use_cases/find_splits.py` *(nouveau)* | Division ou vrai mouvement du marché |
| `use_cases/adjust_prices.py` *(nouveau)* | Prix brut, corrigé des divisions, rendement total |

**Tâche de nuit** (`scripts/market_data/`)

| Fichier | Rôle dans cette branche |
|---|---|
| `__main__.py` | Déroulé de la nuit, codes de sortie |
| `web.py` | Téléchargements : adresses, aucune redirection, rythme, essais, taille |
| `sources.py` *(nouveau)* | Fournisseur, statut et preuve de licence, date de vérification, mention et genre de prix de chaque source |
| `record_checks.py` *(nouveau)* | Contrôle du contenu de chaque famille de JSON |
| `run_report.py` *(nouveau)* | États, couverture, ressources |
| `datasets.py`, `manifest.py`, `release.py` *(nouveaux)* | Contrôle des fichiers, manifeste, publication et retour en arrière |
| `legacy.py` *(nouveau, provisoire)* | Reprise des anciens fichiers |
| `publish.py` | Écriture des fichiers, par source et par mois |
| `american_prices.py`, `american_splits.py` *(nouveau)* | Prix de référence de la SEC, preuves de division |
| `american_accounts.py`, `american_quarters.py`, `american_results.py`, `sec.py` | Couverture, documents d'assemblée écartés, annonces relues, valeurs infinies refusées |
| `euronext_prices.py`, `sparcero_prices.py`, `french_accounts.py` | Annulations, jours incomplets, rapports tardifs |

**Autour** : `.github/workflows/market-data.yml`, `README.md`, `DATA_LICENSES.md` *(nouveau)*, ce rapport
*(nouveau)*.

**Tests** : `_market_samples.py`, `test_market_download.py`, `test_market_records.py`,
`test_market_release.py` et `test_portfolio_splits.py` *(nouveaux)* ; `test_american_accounts.py`, `test_american_market.py`, `test_market_data.py`,
`test_portfolio_accounts.py`, `test_portfolio_quarters.py` et `test_sparcero_prices.py` complétés.
