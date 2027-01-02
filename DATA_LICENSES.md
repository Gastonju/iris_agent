# Licences des données du Portfolio

Registre des sources lues chaque nuit par `scripts/market_data/`, et de ce que chacune permet. Le guide
des commerces du Finance Tracker, fait une fois et livré avec Iris, a sa partie à la fin.

Ce document rapporte ce que disent les textes publiés par chaque fournisseur. **Ce n'est pas un avis
juridique.** Les questions ouvertes sont listées, et chacune a une solution d'attente prudente.

## En bref

| Source (`nom` dans le manifeste) | Statut | Relue le | Republier gratuitement | Dans une offre payante |
|---|---|---|---|---|
| Euronext (`euronext_prices`) | `restricted` | 2026-12-26 | Oui, écrit noir sur blanc | **Non, sans contrat** |
| Sparcero, cours (`sparcero_prices`) | `restricted` | 2026-12-26 | Oui, pour six bourses | **Non, sans licence** |
| Sparcero, comptes (`sparcero_accounts`) | `restricted` | 2026-12-26 | Affichage seulement, dans un petit projet | **Non, sans leur offre Business** |
| SEC, prix de référence (`sec_reference_prices`) | `verified` | 2026-12-26 | Oui | Oui |
| SEC, comptes (`sec_accounts`) | `verified` | 2026-12-26 | Oui | Oui |
| SEC, métiers et pays (`sec_companies`) | `verified` | 2026-12-26 | Oui | Oui |
| SEC, annonces de résultats (`sec_releases`) | `restricted` | 2026-12-26 | Oui, avec une question ouverte | **Pas avant d'avoir la réponse** |
| SEC, autres déclarations des sociétés (`sec_events`) | `verified` | 2026-12-30 | Oui | Oui |
| info-financiere.gouv.fr (`french_accounts`) | `verified` | 2026-12-26 | Oui | Oui |
| Banque centrale européenne (`ecb_rates`) | `verified` | 2026-12-27 | Oui | Oui, en disant à l'acheteur que c'est gratuit à la BCE |
| ESMA, liste des titres (`esma_securities`) | `restricted` | 2026-12-26 | Oui, avec une question ouverte | **Pas avant d'avoir la réponse** |
| Idées calculées par Iris (`ideas`) | `restricted` | 2026-12-26 | Oui, comme leurs sources | **Non, comme leurs sources** |
| Sparcero, frais des ETF (`sparcero_etfs`) | `restricted` | 2026-12-26 | Affichage seulement, dans un petit projet | **Non, sans leur offre Business** |
| Tendances calculées par Iris (`trends`) | `restricted` | 2026-12-26 | Oui, comme leurs sources | **Non, comme leurs sources** |
| GDELT, titres de presse (`press`) | `restricted` | 2026-12-26 | Les comptes oui ; des titres, seulement quelques-uns avec leur lien | **Pas avant un avis de juriste sur les titres** |
| Actualité calculée par Iris (`news`) | `restricted` | 2026-12-26 | Oui, comme leurs sources | **Non, comme leurs sources** |
| BCE, taux des États et taux directeur (`ecb_yields`) | `verified` | 2026-12-27 | Oui | Oui, en disant à l'acheteur que c'est gratuit à la BCE |
| Trésor américain, taux (`us_treasury`) | `restricted` | 2026-12-26 | Oui, avec une question ouverte | **Pas avant d'avoir la réponse** |
| Eurostat, hausse des prix (`eurostat`) | `verified` | 2026-12-26 | Oui | Oui |
| BLS, prix américains (`bls`) | `restricted` | 2026-12-26 | Oui, avec une question ouverte | **Pas avant d'avoir la réponse** |
| Banque mondiale, croissance (`world_bank`) | `verified` | 2026-12-26 | Oui | Oui |
| CFTC, paris des fonds (`cftc`) | `verified` | 2026-12-26 | Oui | Oui |
| EIA, gaz en réserve (`eia`) | `restricted` | 2026-12-26 | Oui, avec une question ouverte | **Pas avant d'avoir la réponse** |
| EIA, pétrole en réserve (`eia_oil`) | `restricted` | 2026-12-28 | Oui, avec une question ouverte | **Pas avant d'avoir la réponse** |
| Chiffres de l'économie réunis par Iris (`economy`) | `restricted` | 2026-12-26 | Oui, comme leurs sources | **Pas avant d'avoir ces réponses** |
| Taïwan, ventes mensuelles des sociétés (`taiwan_sales`) | `restricted` | 2027-01-02 | Oui, avec une question ouverte | **Pas avant d'avoir la réponse** |
| Cours de chaque semaine réunis par Iris (`histories`) | `restricted` | 2026-12-26 | Oui, comme leurs sources | **Non, comme leurs sources** |
| Répertoire des sociétés fait par Iris (`company_directory`) | `restricted` | 2026-12-26 | Oui, comme ses sources | **Non, comme ses sources** |
| SEC, registre des dépôts (`sec_registers`) | `verified` | 2026-12-26 | Oui | Oui |
| SEC, levées de fonds (`sec_raises`) | `verified` | 2026-12-26 | Oui | Oui |
| SEC, contenu des fonds américains (`sec_funds`) | `verified` | 2026-12-27 | Oui | Oui |
| SEC, achats et ventes des dirigeants (`sec_insiders`) | `verified` | 2026-12-27 | Oui | Oui |
| SEC, listes des grands gérants de fonds (`sec_holders`) | `verified` | 2026-12-27 | Oui | Oui |
| ETF d'un même indice comparés par Iris (`index_funds`) | `restricted` | 2026-12-26 | Oui, comme ses sources | **Non, comme ses sources** |
| CORDIS, sociétés aidées par l'Union (`cordis`) | `restricted` | 2026-12-26 | Les faits oui ; jamais le titre ni la description d'un projet | **Pas avant d'avoir la réponse sur les noms** |
| Jeunes sociétés réunies par Iris (`young_companies`) | `restricted` | 2026-12-26 | Oui, comme ses sources | **Non, comme ses sources** |

Ce que veut dire chaque statut :

- `verified` : le fournisseur permet par écrit de redistribuer, et aucune limite n'a été trouvée ;
- `restricted` : permis par écrit, mais seulement si personne ne paie, ou avec une question ouverte ;
- `uncertain` : aucun texte trouvé, ou des textes qui se contredisent. **Rien n'est publié.** Aucune
  source n'est dans ce cas aujourd'hui.

> **Blocage avant toute offre payante.** Le Portfolio est prévu dans l'offre Pro. Les cours
> d'Euronext et de Sparcero sont gratuits tant que personne ne paie, même « un droit d'accès général »
> à un service. Avant de faire payer l'accès au Portfolio, il faut donc un accord écrit avec les
> deux, laisser ces cours hors de l'offre payante, ou les remplacer.

## Règles appliquées par le programme

- Chaque source est déclarée dans `scripts/market_data/sources.py` avec son statut, **sa propre** page
  de preuve et **son propre** jour de vérification.
- **Statut `uncertain`** : la source n'est pas lue, et ses fichiers précédents sont retirés de
  l'édition suivante.
- **Vérification trop vieille** (180 jours, réglable avec `--licence-max-age`) : la source n'est plus
  lue et rien de neuf n'est publié. Ses derniers fichiers, publiés quand la vérification était
  valable, restent en ligne. La nuit finit en rouge, donc GitHub prévient par e-mail.
- Le manifeste publié (`manifest.json`) donne pour chaque source `licence`, `licence_evidence`,
  `licence_checked`, la mention à afficher et `free_use_only`. Ce dernier est vrai pour tout ce qui
  n'est pas `verified` : l'application sait ainsi ce qu'elle ne peut pas mettre derrière un paiement.
- `NOTICE.txt` accompagne chaque édition et reprend toutes les mentions.
- Aucun fichier de données n'est rangé dans l'historique du dépôt.
- Les données gardent les conditions de leur source, quelles que soient celles du code.
- **Une app que la personne a reliée**, comme Claude Desktop, lit les mêmes fiches qu'elle voit à l'écran,
  une société à la fois, gratuitement. Chaque réponse porte les mentions de ses sources. Iris ne lui
  donne ni les fichiers, ni une liste de cours.

Quatre usages à ne pas confondre :

| Usage | Exemple | `restricted` | `verified` |
|---|---|---|---|
| Interne | La tâche de nuit lit les fichiers | Permis | Permis |
| Affichage | Un cours sur l'écran d'Iris | Permis si gratuit, avec la mention | Permis |
| Redistribution gratuite | Les fichiers de la version GitHub | Permis, avec la mention | Permis |
| Redistribution payante | Iris Pro | **Interdit sans accord** | Permis |

---

## Euronext : `euronext_prices`

- **Statut** : `restricted`, relu le 2026-12-26.
- **Preuve** : [Terms and Conditions for Delayed Trade Data](https://www.euronext.com/sites/default/files/stld/terms_and_conditions_for_delayed_data.pdf) (2019)
- **Fournisseur** : Euronext N.V.
- **Données** : transactions différées de 15 minutes, publiées au titre du règlement européen MiFIR
  (art. 13). Iris n'en garde qu'un cours par jour et par titre : la dernière transaction du carnet
  d'ordres. Ce n'est pas le « cours de clôture officiel ».
- **Adresse** : `https://marketdata.euronext.com/data-reporting-service/trades-file/download/…`
- **Republier** : permis. L'article 1 dit : « *The right to Use the Data is free of charge and these
  Terms do not impose any restrictions on the Use, except in the event of distribution* ». Le mot
  *Use* comprend « *distributing and/or otherwise providing access* ».
- **Mention** (art. 5) : citer Euronext et reproduire un avertissement mot pour mot. Il est dans
  `NOTICE.txt`, avec l'année en cours.
- **Limite commerciale** (art. 6) : « *the Data may not be further distributed or otherwise made
  available to third parties subject to a fee, including but not limited to a general fee for
  accessing the Data through a service* ». Les articles 7 et 8 demandent un contrat (EMDA) à qui
  « *otherwise intends to commercially benefit from the distribution* ».
  Contact : databyeuronext@euronext.com.
- **Nombre de demandes** : aucune limite écrite. Iris fait treize téléchargements par nuit.
- **Exactitude** : « *Euronext does not warrant that the Data is complete, accurate and timely
  received* ».
- **Questions ouvertes** :
  1. L'avertissement imposé dit aussi que les données « *may not be copied or further disseminated
     […] except as specifically authorized by Euronext* ». Iris comprend que les articles 1 et 5
     sont cette autorisation, puisqu'ils règlent la distribution. À confirmer par écrit avant une
     diffusion à grande échelle.
  2. Une application gratuite qui vend aussi une offre Pro sans ces cours « tire-t-elle un
     avantage commercial » de leur distribution (art. 7) ? À demander avant de lancer l'offre Pro.

## Sparcero, cours : `sparcero_prices`

- **Statut** : `restricted`, relu le 2026-12-26.
- **Preuve** : [documentation de Sparcero, « License and attribution »](https://sparcero.com/documentation/mifid-ii-api/#licence).
  Voir aussi leur page sur [la licence des données MiFID II](https://sparcero.com/mifid-ii-data-licence/)
  et leurs [conditions générales](https://sparcero.com/terms-and-conditions/).
- **Fournisseur** : Sparcero, qui rassemble les transactions différées de bourses européennes.
- **Données** : clôture du jour en euros des actions échangées en Europe, **sur six bourses
  seulement** (tableau plus bas). Prix non corrigés des divisions ni des dividendes. Ceux des
  actions américaines sont publiés jour par jour, depuis septembre 2025. Ceux de tous les autres
  titres, un par semaine, dans les [cours de chaque semaine](#cours-de-chaque-semaine-réunis-par-iris--histories).
- **Adresses** : `https://mifid.sparcero.com/api/1.0/cgi/candles/`, où chaque titre est demandé sur
  les six bourses, et `https://mifid.sparcero.com/api/1.0/files/last-prices.json.gz`, qui ne sert
  que de contrôle : cette liste ne couvre que quatre jours.
- **Republier** : permis. « *You may Redistribute the data, as long as you redistribute it free of
  charge.* »
- **Mention** : « *Wherever you show this data, in an app, on a website or in a report, add a visible
  credit to Sparcero as text.* » Texte demandé : « Market data by Sparcero ».
- **Limite commerciale** : « *You may not Resell the data.* » Cela comprend un droit d'accès général,
  ou un paiement pour l'afficher.
- **Nombre de demandes** : 50 000 par jour et 2 Go par jour. Au-delà, réponse 429 avec
  `Retry-After`, que le programme respecte. La tâche de nuit en fait moins de 5 000.
- **Clé** : un compte gratuit par personne, clé jamais partagée ni publiée. Elle ne sert donc qu'à
  la tâche de nuit : ni dans l'application, ni dans le relais, ni dans un fichier publié.
- **Exactitude** : non garantie. Les jours que Sparcero marque incomplets ne sont pas publiés.

### Les conditions de chaque bourse

Sparcero écrit que les règles s'appliquent dans cet ordre : la loi, puis les conditions de la bourse
d'où vient la donnée, puis les siennes. Les conditions des bourses ont donc été lues une par une.
**Le programme ne garde que celles qui permettent elles-mêmes de redistribuer sans frais.**

| Bourse | Code | Ce que disent ses conditions | Gardée |
|---|---|---|---|
| Tradegate | `TGAT` | [Tarif 16.1 de Deutsche Börse](https://mds.deutsche-boerse.com/resource/blob/5353328/480628e5e12c9126a6a67030377d2a6e/data/MDDA_Price_List_16_1.pdf) : transactions « *no charge until further notice* », et « *The Onward Dissemination is permitted within Open User Groups* » | Oui |
| Milan | `XMIL` | Groupe Euronext : [mêmes conditions que plus haut](https://www.euronext.com/sites/default/files/stld/terms_and_conditions_for_delayed_data.pdf) | Oui |
| Amsterdam, Paris, Bruxelles, Lisbonne | `XAMS`, `XPAR`, `XBRU`, `XLIS` | Groupe Euronext : mêmes conditions | Oui |
| gettex (Munich) | `XMUN` | [Conditions](https://www.gettex.de/en/trading/delayed-data/) : « *The User may not disclose the delayed data to third parties* » | **Non** |
| Xetra, Francfort | `XETR`, `XFRA` | Même tarif 16.1 : redistribuer les transactions différées coûte 743 € et 372 € par mois | **Non** |
| Düsseldorf, Munich, Hambourg, Hanovre | `XDUS`, `XMUN`… | Même tarif 16.1 : 96 € par mois et par bourse | **Non** |
| Lang & Schwarz | `LSSI` | [Publication des tarifs](https://www.ls-tc.de/media/site/service/wissen/OffenlegungMarktdaten20250101.pdf) : 0 €, mais rien sur la redistribution | **Non** |
| Cboe Europe | `CEUX`… | [Page des données](https://www.cboe.com/markets/eu/equities/transparency-data) : rien sur la redistribution | **Non** |
| Stuttgart, Vienne | `XSTU`, `XWBO` | Conditions illisibles : leurs sites refusent la lecture par un programme | **Non** |

Ce choix coûte de la couverture : 2 120 actions américaines avec un cours en euros au lieu de 3 502
(compté avec Tradegate, Milan et Amsterdam).

**Questions ouvertes**

1. **L'avis du régulateur européen.** Sparcero rapporte que l'ESMA lui « *has confirmed […] that venues may
   not charge for redistributing market data delayed by 15 minutes when it is redistributed free of
   charge* », et en conclut : « *A venue's terms therefore cannot take away a right that the law gives
   you* ». Si c'est exact, toutes les bourses de l'Union redeviennent utilisables. Mais cette réponse
   est privée, et rapportée par Sparcero seul. En attendant une copie écrite, le tableau ci-dessus
   s'applique.
2. **Tradegate et la redistribution par les utilisateurs.** Un « *Open User Group* » est un groupe
   d'utilisateurs « *granted access to Information […] without registration being required* » : c'est le cas
   d'Iris. Mais les conditions générales de Deutsche Börse demandent de signaler aux utilisateurs
   qu'ils ne doivent pas redistribuer à leur tour. Elles visent les clients sous contrat, ce qu'Iris
   n'est pas. Que des fichiers publics soient permis au même titre qu'un affichage reste à confirmer.
3. **Codes ISIN.** L'ESMA, toujours selon Sparcero, couvre les ISIN « *distributed within the delayed
   pre-trade and post-trade data* », mais pas ceux « *obtained from other sources* ». Iris retrouve
   l'ISIN d'une action américaine à partir de fichiers de la SEC. En attendant une réponse, le
   programme ne publie que les ISIN présents dans les données de Sparcero, et **jamais de numéro
   CUSIP**, dont la base est protégée.

## Sparcero, comptes : `sparcero_accounts`

- **Statut** : `restricted`, relu le 2026-12-26.
- **Preuve** : [conditions générales de Sparcero](https://sparcero.com/terms-and-conditions/). Voir aussi la
  [documentation des comptes](https://sparcero.com/documentation/company-fundamentals/).
- **Données** : comptes semestriels des sociétés cotées hors des États-Unis, relevés par Sparcero dans leurs
  rapports, pour 300 sociétés par nuit au plus : celles dont l'action a beaucoup baissé. La liste des
  sociétés donne aussi l'ISIN de celles qui sont cotées à New York mais enregistrées ailleurs, comme
  Linde ou Accenture, que les fichiers de la SEC ne donnent pas. Il sert à demander leurs cours, la
  nuit même. Cette liste n'est écrite dans aucun fichier publié : seul le code d'une société qui sort
  du tri l'est, avec son idée, comme pour les autres pays.
- **Adresses** : `https://fundamentals.sparcero.com/api/1.0/files/company-list.json.gz` et
  `https://fundamentals.sparcero.com/api/1.0/cgi/…`
- **Afficher** : permis dans un petit projet. « *Personal plans (Free, Starter and Growth) allow you to
  display Sparcero data in small projects only.* » Un petit projet « *is run by a single individual, not by a
  company* » et « *makes less than $500 USD per month in sales or revenue* ».
- **Redonner les données** : interdit de les transmettre « *as a competing data service* ». Iris ne publie
  donc **jamais les comptes reçus** : ni dans un fichier, ni dans ceux qu'une exécution GitHub garde.
  Seuls quelques chiffres de chaque idée le sont : ventes, hausse, marge, et le chiffre d'un argument.
- **Mention** : « *you must add a visible credit to Sparcero as text* ». Texte de cette documentation :
  « Company fundamentals by Sparcero ». Il est affiché sous les idées.
- **Limite commerciale** : une société, ou 500 dollars de ventes par mois, et il faut leur offre
  Business. À revoir **avant** la première offre payante ou la création d'une société.
- **Nombre de demandes** : cinq par jour dans l'offre gratuite, présentée comme un essai. Iris en
  fait quatre. Une panne ou un quota épuisé n'arrête que la recherche hors des États-Unis et, si la
  liste des sociétés manque aussi, celle des sociétés cotées à New York mais enregistrées ailleurs.
- **Clé** : la même que pour les cours, réservée elle aussi à la tâche de nuit. Ce service ne
  l'accepte que dans l'adresse : elle y est ajoutée au dernier moment, et n'est jamais écrite dans
  un journal ni dans une erreur.
- **Exactitude** : « *Values are as first reported, not restated* », et « *Data may be incomplete or
  incorrect* ». Iris les compare au dernier exercice officiel quand elle l'a (France et SEC) : un
  écart de plus de 2 % entre les ventes, et la société est écartée.
- **Question ouverte** : une application gratuite installée par des milliers de personnes reste-t-elle un
  « petit projet » ? La définition ne parle que de qui la gère et de ce qu'elle rapporte, donc oui
  à la lettre. À demander à Sparcero avant une diffusion à grande échelle.

## SEC, prix de référence : `sec_reference_prices`

- **Statut** : `verified`, relu le 2026-12-26.
- **Preuve** : le [catalogue officiel des données de la SEC](https://www.sec.gov/data.json) range
  « *Fails-to-Deliver Data* » dans les données publiques ouvertes de l'État américain, avec pour licence
  [usa.gov/government-copyright](https://www.usa.gov/government-copyright).
- **Fournisseur** : U.S. Securities and Exchange Commission, l'autorité boursière américaine.
- **Données** : [titres non livrés à temps](https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data).
  Chaque ligne porte le prix de clôture de la veille, seulement les jours où des titres n'ont pas été
  livrés. **C'est un jeu de référence à trous, jamais un historique quotidien complet.** Cet
  avertissement est écrit dans le manifeste (`caveat`) et dans `NOTICE.txt`.
- **Action ou certificat** : le numéro américain du titre (CUSIP) et son libellé servent à le deviner.
  Seule la réponse est publiée (`share-kinds-us`), **jamais le numéro**, dont la base est protégée.
- **Mention** : « *Please consider appropriate citation to the SEC as the source.* » Ni logo ni sceau.
- **Exactitude** : « *We cannot guarantee the accuracy of the data* », et « *we cannot guarantee that this
  price matches closing prices available from other sources* ».
- **Question ouverte** : la SEC tient ces prix d'autres organismes, sans dire lesquels. Son catalogue n'en
  fait pas une exception.

## SEC, comptes : `sec_accounts`

- **Statut** : `verified`, relu le 2026-12-26.
- **Preuve** : [questions fréquentes de la SEC](https://www.sec.gov/about/webmaster-frequently-asked-questions)
  (mises à jour le 20 novembre 2026) : « *All Government-created content on sec.gov and EDGAR public
  filing content are free to access and reuse.* »
- **Données** : chiffres étiquetés de toutes les sociétés (`companyfacts.zip`), et ceux des rapports qui
  y manquent, lus un par un : rapports annuels des groupes étrangers, et rapports américains, surtout
  ceux qu'un groupe dépose avec ses filiales. Ces derniers sont gardés d'une nuit à l'autre
  (`missing-reports-us.csv.gz`), pour ne jamais les redemander. Iris publie des chiffres et leur
  source, jamais le texte des rapports.
- **Deux rangements des mêmes chiffres** : toutes les sociétés ensemble (`accounts-us.json.gz`,
  `quarters-us.json.gz`), et un fichier par grand métier (`accounts-us-28.json.gz` pour la chimie et
  la pharmacie). La fiche d'une société ne télécharge que celui de son métier.
- **Limite commerciale** : aucune trouvée.
- **Nombre de demandes**, pour toute la SEC : dix par seconde au plus, avec un contact déclaré dans
  chaque demande. Iris se limite à **cinq par seconde**, toutes tâches confondues.
- **À l'appui** : le [catalogue de la SEC](https://www.sec.gov/data.json) range ses propres fichiers de
  chiffres étiquetés (« *Financial Statement Data Sets* ») dans les données publiques ouvertes.
- **Question ouverte** : le même catalogue note, pour les formulaires 10-K, 10-Q et 20-F, que « *the
  agency has not yet determined if the data asset is subject to open license requirements* ». Ce n'est ni un
  refus ni une autorisation. C'est la phrase citée en preuve, qui vise ces dépôts, qui fonde la
  publication.

## SEC, métiers et pays : `sec_companies`

- **Statut** : `verified`, relu le 2026-12-26.
- **Preuve** : le [catalogue officiel des données de la SEC](https://www.sec.gov/data.json) range
  « *Financial Statement Data Sets* » (numéro 7836) dans les données publiques ouvertes de l'État
  américain, avec pour licence [usa.gov/government-copyright](https://www.usa.gov/government-copyright).
- **Données** : [archives trimestrielles](https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets).
  Iris n'y lit que la fiche de chaque rapport, et ne publie que le numéro de la société, le code de son
  métier (SIC), son pays et la date du dépôt.
- **Exactitude** : « *we cannot guarantee the accuracy of the data sets* », et ces archives « *are not a
  substitute for such filings* ». Le métier d'une société est celui que la SEC lui a donné, parfois il
  y a longtemps.
- **Limite commerciale** : aucune trouvée.

## SEC, annonces de résultats : `sec_releases`

- **Statut** : `restricted`, relu le 2026-12-26.
- **Preuve** : la même page, [questions fréquentes de la SEC](https://www.sec.gov/about/webmaster-frequently-asked-questions).
- **Données** : titre, points forts et prévisions des annonces jointes aux formulaires 8-K, **dans les
  mots de la société**, avec le lien vers l'original.
- **Question ouverte** : une annonce est un texte écrit par l'entreprise, qui peut garder des droits
  dessus. La SEC dit ce contenu libre de réutilisation, mais son catalogue ne tranche pas pour les
  formulaires 8-K. Par prudence, ces textes restent hors de toute offre payante, et l'application
  affichera des extraits courts plutôt que le texte entier.

## SEC, autres déclarations des sociétés : `sec_events`

- **Statut** : `verified`, relu le 2026-12-30.
- **Preuve** : [questions fréquentes de la SEC](https://www.sec.gov/about/webmaster-frequently-asked-questions) :
  « *All Government-created content on sec.gov and EDGAR public filing content are free to access and
  reuse.* »
- **Données** : la liste des dépôts de chaque société, donnée par le
  [service officiel de la SEC](https://www.sec.gov/search-filings/edgar-application-programming-interfaces),
  sans clé. Iris en garde le nom du formulaire (8-K, ou NT 10-Q et NT 10-K pour des comptes en retard),
  le numéro des rubriques, le jour et l'adresse (`events-us.json.gz`). **Jamais le texte**, ni un nom de
  personne : aucun de ces documents n'est ouvert, et aucun texte écrit par une société n'est repris.
- **Quelles sociétés** : seulement celles dont l'action a chuté et dont les ventes montent, une centaine
  par nuit, une demande chacune.
- **Nombre de demandes** : la même limite que pour les comptes, dix par seconde au plus pour toute la SEC.
  Iris se limite à **cinq par seconde**.
- **Question ouverte** : la même que pour les comptes. Le [catalogue de la SEC](https://www.sec.gov/data.json)
  ne dit pas encore si les formulaires 8-K suivent une licence ouverte. C'est la phrase citée en preuve,
  qui vise ces dépôts, qui fonde la publication.
- **Exactitude** : un numéro de rubrique dit de quoi parle la déclaration, pas si c'est grave. La carte
  donne le lien vers l'original.
- **Limite commerciale** : aucune trouvée.

## Comptes français : `french_accounts`

- **Statut** : `verified`, relu le 2026-12-26.
- **Preuve** : [mentions légales d'info-financiere.gouv.fr](https://www.info-financiere.gouv.fr/pages/mentions-legales/) :
  « Sauf mention contraire, tous les contenus de ce site sont sous licence etalab-2.0 », soit la
  [Licence Ouverte 2.0](https://github.com/etalab/licence-ouverte/blob/master/LO.md).
- **Fournisseur** : Direction de l'information légale et administrative (DILA).
- **Données** : chiffres des rapports annuels étiquetés (format européen ESEF) des sociétés cotées en
  France. Pour les idées françaises, aussi l'adresse et la date de leur dernier rapport et de leur
  dernière annonce, sans les ouvrir.
- **Adresses** : `https://www.info-financiere.gouv.fr/api/explore/v2.1/…`, puis les fichiers sur
  `https://fr.ftp.opendatasoft.com`
- **Republier** : permis, « à des fins commerciales ou non ».
- **Mention** : la source et « la date de la dernière mise à jour ». Chaque société publiée porte la
  date et l'adresse de son rapport.
- **Nombre de demandes** : aucune limite écrite trouvée. Iris fait quatre téléchargements à la fois
  au plus, et ne relit pas un rapport déjà lu.
- **Question ouverte** : la fiche du jeu de données lui-même laisse le champ « licence » vide. C'est la
  phrase valable pour tout le site qui fonde la publication.

## Banque centrale européenne : `ecb_rates`

- **Statut** : `verified`, relu le 2026-12-27.
- **Preuve** : [politique de réutilisation des statistiques](https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/html/usage_policy.en.html) :
  « *All publicly available ESCB statistics may be reused free of charge on the condition that the source
  is quoted […] and that the statistics (including metadata) are not modified* », « *irrespective of any
  subsequent commercial or non-commercial use* ». Cette page renvoie aux
  [conditions du site](https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html),
  relues le 2026-12-27, qui en ajoutent deux :
  - un chiffre transformé doit le dire : « *If the information is modified by the user (e.g. by seasonal
    adjustment of statistical data or calculation of growth rates) this must be stated explicitly* » ;
  - dans un document vendu, « *the natural or legal person publishing the information must inform buyers,
    both before they pay any subscription or fee and each time they access the information taken from
    this website, that the information may be obtained free of charge through this website* ».
- **Données** : [taux de change de référence du jour](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html).
  Ils servent à comparer la taille des sociétés, à passer les cours dans une autre devise, chacun au
  taux de son jour, et à dire à une personne ce qui, dans le gain d'un titre, vient de sa monnaie.
  Ceux de tous les jours depuis 1999, pour les devises que la BCE suit encore, sont republiés **sans
  aucun calcul ni arrondi** (`exchange-rates.json.gz`), comme la BCE le demande.
- **Ce qu'Iris en calcule** : la hausse ou la baisse d'une devise, et tout montant passé d'une monnaie à
  l'autre. Les écrans le disent (« Tendances », « Ton portefeuille », fiche d'un titre) ; la BCE n'est citée
  que pour les taux.
- **Mention** : « Source: ECB statistics. »
- **Exactitude** : ces taux sont publiés « *for information purposes only* ». La BCE déconseille fortement
  de s'en servir pour une transaction, ce qu'Iris ne fait pas.
- **Dans une offre payante** : permis, à condition de dire à l'acheteur, **avant qu'il paie et chaque fois
  qu'il voit ces taux**, qu'ils sont gratuits sur le site de la BCE. Iris ne le dit pas encore : à faire
  avant la première offre payante. La même règle vaut pour `ecb_yields`.

## ESMA, liste des titres : `esma_securities`

- **Statut** : `restricted`, relu le 2026-12-26, à cause de la question ouverte plus bas.
- **Preuve** : [mentions légales des registres de l'ESMA](https://registers.esma.europa.eu/publication/legalNoticePage) :
  « *Reproduction of all information on this site (REGISTERS information) is authorised except as
  otherwise stated, provided the source is acknowledged* ».
- **Fournisseur** : ESMA, l'autorité européenne des marchés financiers. Chaque bourse d'Europe doit
  lui déclarer les titres qu'elle échange (registre FIRDS).
- **Données** : code ISIN, nom, nature (action, certificat d'action étrangère, ETF), ce que l'ETF fait
  de ses dividendes, nombre de bourses où il s'échange, et, pour une action, le numéro officiel de la
  société (code LEI). Aucun cours, aucun code américain CUSIP ou
  britannique SEDOL à part.
- **Adresses** : `https://registers.esma.europa.eu/solr/esma_registers_firds_files/select` pour la
  liste des fichiers, puis `https://firds.esma.europa.eu/firds/…`
- **Republier** : permis en citant la source. Un contenu transformé doit le dire (« *must be stated
  explicitly* »), et un document vendu doit préciser que l'information « *may be obtained free of charge
  through the REGISTERS* ».
- **Mention** : « Source: ESMA, FIRDS register. List selected and simplified by Iris. »
- **Nombre de demandes** : aucune limite écrite trouvée. La liste sort une fois par semaine : Iris ne
  télécharge ses trois fichiers que s'ils sont nouveaux.
- **Question ouverte** : l'ESMA réserve les droits d'autrui (« *Where copyright vests in a third
  party, permission for reproduction must be obtained from this copyright holder* »). Or le code ISIN
  d'un titre américain ou canadien contient son code CUSIP, dont l'éditeur vend l'usage. Ici, le code
  vient tel quel d'un registre public officiel ; Iris n'en calcule aucun et ne publie pas de code
  CUSIP. À éclaircir avant toute offre payante.

## Idées calculées par Iris : `ideas`

- **Statut** : `restricted`, comme la plus stricte de ses sources, relues le 2026-12-26.
- **Preuve** : ce registre, https://github.com/Gastonju/iris_agent/blob/master/DATA_LICENSES.md
- **Données** : la liste du jour et le bilan des idées passées (`ideas.json.gz`). Rien n'est
  téléchargé pour elles seules : tout est calculé avec les sources de ce registre. Le fichier cite
  quelques cours et quelques chiffres par société, l'adresse des documents officiels quand elle est
  publique, et aucun texte des annonces.
- **Republier** : aux conditions des sources, avec leurs mentions. Tant que des cours d'Euronext, ou
  des cours et des comptes de Sparcero, servent au calcul, **pas dans une offre payante sans leur
  accord**.
- **Question ouverte, avant de les montrer à beaucoup de monde** : publier des idées sur des actions
  est encadré en Europe, même quand elles sont les mêmes pour tous et gratuites. L'avis de l'AMF ou
  d'un juriste est à demander. Ce registre ne le remplace pas.

## Sparcero, frais des ETF : `sparcero_etfs`

- **Statut** : `restricted`, relu le 2026-12-26.
- **Preuve** : [conditions générales de Sparcero](https://sparcero.com/terms-and-conditions/). Voir aussi la
  [documentation des ETF](https://sparcero.com/documentation/etf-details/).
- **Données** : les frais annuels des 79 ETF et produits cotés que suivent les tendances. La liste
  entière en compte plus de 16 000.
- **Adresse** : `https://etfs.sparcero.com/api/1.0/files/etf-list.json`
- **Afficher** : comme leurs comptes, permis dans un petit projet, avec la mention « ETF data by
  Sparcero ».
- **Redonner les données** : interdit « *as a competing data service* ». Iris ne publie **jamais la
  liste** : seulement ces quelques frais. Elle contient aussi des codes CUSIP et SEDOL, protégés, qui
  ne sont ni lus ni publiés.
- **Nombre de demandes** : cinq par jour dans l'offre gratuite. Iris en fait une. En panne, les
  tendances sortent quand même, et la page dit que les frais sont à vérifier.
- **Clé** : la même que pour les comptes, avec les mêmes précautions.
- **Exactitude** : « *Data may be incomplete or incorrect* ». Seul un total des frais est montré ;
  quand le gérant ne donne que ses frais de gestion, plus bas que le total, Iris le dit inconnu.
- **Limite commerciale** : la même que pour les comptes.
- **Question ouverte** : les conditions ne nomment pas les données d'ETF à part. Iris leur applique la
  règle la plus stricte de ce fournisseur.

## Tendances calculées par Iris : `trends`

- **Statut** : `restricted`, comme la plus stricte de leurs sources, relues le 2026-12-26.
- **Preuve** : ce registre, https://github.com/Gastonju/iris_agent/blob/master/DATA_LICENSES.md
- **Données** : pour chaque matière première, secteur, pays, emprunt d'État et devise, l'évolution de
  son prix en pourcentage, et la force de ses liens avec les autres (`trends.json.gz`). Les cours de
  Sparcero et les taux de la BCE servent au calcul : **aucun n'est publié**.
- **Republier** : aux conditions des sources, avec leurs mentions, donc **pas dans une offre payante
  sans l'accord de Sparcero et d'Euronext**.
- **Question ouverte** : la même que pour les idées. L'avis de l'AMF ou d'un juriste est à demander
  avant de les montrer à beaucoup de monde.

## Titres de presse relevés par GDELT : `press`

- **Statut** : `restricted`, vérifié le 2026-12-26.
- **Preuve** : https://gdeltproject.org/about.html
- **Ce que le texte permet** : « *unlimited and unrestricted use for any academic, commercial, or
  governmental use of any kind without fee* », et redonner les données, avec la mention et un lien.
- **Données** : les relevés publics GKG 2.1, déposés toutes les quinze minutes, sans clé. Iris en lit
  huit par jour pour la dernière semaine et un par jour pour le reste de l'année, puis ne garde que
  des nombres de titres par jour et par sujet (`press-counts.csv.gz`).
- **Pourquoi `restricted`** : GDELT ne possède pas les titres, qui restent à leurs journaux. Iris n'en
  montre que quelques-uns par sujet, avec le nom du site et le lien vers l'article. Le texte des
  articles n'est ni lu, ni gardé, ni résumé.
- **Sites montrés** : seulement une liste écrite à la main d'agences et de journaux reconnus. Les
  autres sont comptés, jamais proposés : on y trouve des communiqués payés et des copies.
- **Mention** : « *Press titles found by The GDELT Project (https://www.gdeltproject.org/).* »
- **Exactitude** : un échantillon de titres en anglais, reconnus par des mots. Il sert à comparer un
  mois à l'autre, pas à compter juste.
- **Question ouverte** : dans l'Union, les éditeurs ont un droit propre sur leurs articles. Un lien et
  de très courts extraits en sont exclus, mais un titre entier n'est pas nommé à part. À demander à un
  juriste avant une offre payante.

## Actualité calculée par Iris : `news`

- **Statut** : `restricted`, comme la plus stricte de leurs sources, relues le 2026-12-26.
- **Preuve** : ce registre, https://github.com/Gastonju/iris_agent/blob/master/DATA_LICENSES.md
- **Données** : la place de chaque sujet dans la presse, les événements en cours, quelques titres avec
  leur lien, et l'évolution en pourcentage des prix que ces événements devraient toucher
  (`news.json.gz`). **Aucun cours n'y est publié.**
- **Republier** : aux conditions des sources, avec leurs mentions, donc **pas dans une offre payante
  sans l'accord de Sparcero et d'Euronext**.
- **Question ouverte** : la même que pour les idées. Les suppositions sur un événement sont écrites
  d'avance et les mêmes pour tous ; l'avis de l'AMF ou d'un juriste est à demander avant de les
  montrer à beaucoup de monde.

## BCE, taux des États et taux directeur : `ecb_yields`

- **Statut** : `verified`, relu le 2026-12-27.
- **Preuve** : la même [politique de réutilisation](https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/html/usage_policy.en.html)
  et les mêmes conditions du site que pour ses taux de change : gratuit, commercial compris, source citée,
  chiffres non modifiés, acheteur prévenu dans une offre payante.
- **Données** : taux à trois mois, deux ans et dix ans des États de la zone euro notés AAA, et taux des
  dépôts des banques à la BCE. Le dernier jour, et celui d'un an plus tôt. Republiés **sans arrondi** ;
  l'écran les montre avec une ou deux décimales.
- **Ce qu'Iris en calcule** : l'évolution sur un an, et l'écart avec le taux américain. L'onglet « Économie » le dit.
- **Adresse** : `https://data-api.ecb.europa.eu/service/data/…`, sans clé.
- **Mention** : « Source: ECB statistics. »

## Trésor américain, taux : `us_treasury`

- **Statut** : `restricted`, relu le 2026-12-26.
- **Preuve** : [fiche du catalogue public américain](https://catalog.data.gov/dataset/interest-rate-statistics-daily-treasury-yield-curve-rates),
  qui range ces taux sous la licence Creative Commons CC0, donc sans condition.
- **Données** : taux à trois mois, deux ans et dix ans, et taux à dix ans une fois retirée l'inflation
  attendue. Fichiers publics du site du Trésor, sans clé.
- **Question ouverte** : le site du Trésor lui-même ne dit rien de la réutilisation. La seule preuve
  est celle du catalogue.

## Eurostat, hausse des prix : `eurostat`

- **Statut** : `verified`, relu le 2026-12-26.
- **Preuve** : https://ec.europa.eu/eurostat/help/copyright-notice : réutilisation permise, commerciale
  comprise, si la source est citée et si un changement est signalé.
- **Données** : hausse des prix sur un an (indice harmonisé) de la zone euro, de la France, de
  l'Allemagne, de l'Italie, de l'Espagne et de la Belgique.
- **Limite** : la page exclut de l'usage commercial certaines données de pays hors de l'Union. Iris
  n'en lit aucune.
- **Mention** : « *Source: Eurostat. Selected and rounded by Iris.* »

## BLS, prix américains : `bls`

- **Statut** : `restricted`, relu le 2026-12-26.
- **Preuve** : https://www.bls.gov/bls/linksite.htm : les chiffres du BLS sont dans le domaine public,
  avec une demande de citer la source.
- **Données** : l'indice des prix à la consommation américain, par l'accès public sans clé. Iris en
  calcule la hausse sur un an.
- **Mention** : les [conditions de cet accès](https://www.bls.gov/developers/termsOfService.htm)
  imposent la phrase « *BLS.gov cannot vouch for the data or analyses derived from these data after the
  data have been retrieved from BLS.gov.* »
- **Question ouverte** : le site refuse les programmes. Ces deux textes ont été lus à travers un moteur
  de recherche ; **une personne doit les relire sur le site**.

## Banque mondiale, croissance : `world_bank`

- **Statut** : `verified`, relu le 2026-12-26.
- **Preuve** : https://datacatalog.worldbank.org/public-licenses : les indicateurs du développement
  mondial sont sous licence Creative Commons CC BY 4.0, commerciale comprise, avec la source.
- **Données** : croissance et hausse des prix de quinze pays, dernière année connue.
- **Limite** : ses prix mensuels des matières premières ont une autre page, sans licence claire
  trouvée. Iris ne les lit pas.
- **Mention** : « *World Development Indicators, The World Bank, CC BY 4.0.* »

## CFTC, paris des fonds : `cftc`

- **Statut** : `verified`, relu le 2026-12-26.
- **Preuve** : https://www.cftc.gov/WebPolicy/index.htm : textes et chiffres dans le domaine public ; la
  CFTC demande à être citée.
- **Données** : ce que les fonds spéculatifs détiennent chaque mardi sur les contrats à terme de sept
  matières premières et huit monnaies. Iris publie l'écart entre achats et ventes, et sa place dans
  les trois dernières années.
- **Adresse** : `https://publicreporting.cftc.gov/resource/…`, sans clé.

## EIA, gaz en réserve : `eia`

- **Statut** : `restricted`, relu le 2026-12-26.
- **Preuve** : https://www.eia.gov/about/copyrights_reuse.php : domaine public, avec la source et la date.
- **Données** : le gaz en réserve aux États-Unis chaque semaine, comparé à la moyenne de cinq ans.
- **Adresse** : `https://ir.eia.gov/ngs/wngsr.json`, sans clé.
- **Question ouverte** : la page de preuve est sur `www.eia.gov`, qui refuse les programmes. Elle a été lue à
  travers un moteur de recherche ; **une personne doit la relire sur le site**.
- **Pétrole** : dans un autre fichier de `ir.eia.gov`, sans clé lui aussi. Voir `eia_oil`, juste après, qui dit
  aussi ce que l'agence demande aux robots.

## EIA, pétrole en réserve : `eia_oil`

- **Statut** : `restricted`, relu le 2026-12-28.
- **Preuve** : https://www.eia.gov/about/copyrights_reuse.php : domaine public, avec la source et la date.
- **Données** : le pétrole brut en réserve aux États-Unis chaque semaine, chez les sociétés (`WCESTUS1`) et
  dans la réserve d'urgence de l'État (`WCSSTUS1`). Iris calcule leur écart avec la moyenne des cinq années
  d'avant à la même date, et ne publie que cet écart et sa date.
- **Adresse** : `https://ir.eia.gov/wpsr/psw01.2.xlsx`, sans clé, au format en place depuis le 9 décembre 2026.
- **Mention** : « *Petroleum stocks: U.S. Energy Information Administration.* »
- **Robots**, pour le gaz aussi : permis sur `ir.eia.gov`, où l'agence donne elle-même la liste des fichiers des
  deux relevés que lisent des programmes (https://ir.eia.gov/ngs/notice.html, page de 2020, lue le 2026-12-28).
  Ils ne doivent pas trop charger le site : elle interdit par exemple plusieurs demandes par seconde, et peut
  bloquer un robot qui ne donne pas d'adresse de contact (https://www.eia.gov/about/privacy_security_policy.php).
  Le nôtre lit un fichier de chaque sorte par nuit, avec deux secondes entre deux demandes, sous un nom général,
  sans adresse. S'il est bloqué un jour, la nuit le signale, et les derniers chiffres restent jusqu'aux trente
  jours de leur relevé.
- **Question ouverte** : la même que pour le gaz. Les deux pages de `www.eia.gov` ont été lues à travers un moteur
  de recherche ; **une personne doit les relire sur le site**.

## Chiffres de l'économie réunis par Iris : `economy`

- **Statut** : `restricted`, comme la plus stricte de ses sources, relues le 2026-12-26.
- **Preuve** : ce registre, https://github.com/Gastonju/iris_agent/blob/master/DATA_LICENSES.md
- **Données** : les chiffres des huit sources au-dessus, dans un seul fichier (`economy.json.gz`). Si
  l'une est en panne, ses derniers chiffres restent, avec leur date, puis disparaissent.
- **Mentions** : celles des huit sources, toutes affichées en bas de l'onglet « Économie ».

## Taïwan, ventes mensuelles des sociétés : `taiwan_sales`

- **Statut** : `restricted`, vérifié le 2027-01-02.
- **Preuve** : les fiches officielles des deux listes sur la plateforme de données ouvertes de Taïwan,
  https://data.gov.tw/dataset/18420 (bourse TWSE) et https://data.gov.tw/dataset/56510 (bourse TPEx).
  Leur champ « 授權方式 » (licence) dit « 政府資料開放授權條款-第1版 », et l'accès est gratuit.
- **Ce que le texte permet** : [Open Government Data License, version 1.0](https://data.gov.tw/license) :
  « *perpetual, worldwide, non-exclusive, irrevocable, royalty-free copyright license to reproduce,
  distribute, publicly transmit […] either as products or services.* »
- **Condition** : citer la source. « 未盡顯名標示義務者，視為自始未取得開放資料之授權。 » : sans la mention,
  la licence est réputée n'avoir jamais été accordée. Elle est due aussi pour **tout ce qui est tiré**
  de ces données : un calcul ou un écran qui s'en sert devra la montrer.
- **Données** : ventes du dernier mois de chaque société cotée, et celles du même mois un an avant, en
  milliers de dollars de Taïwan, avec son code, son nom et son métier (`taiwan-sales.csv.gz`). Les
  bourses ne donnent que le dernier mois : Iris garde les précédents. L'application n'en montre rien.
- **Adresses** : celles que donnent les deux fiches, `https://mopsfin.twse.com.tw/opendata/t187ap05_L.csv`
  (TWSE) et `https://mopsfin.twse.com.tw/opendata/t187ap05_O.csv` (TPEx), sans clé. Une lecture par
  fichier et par nuit, avec trois nouveaux essais au plus si le site est en panne ou demande de
  ralentir ; aucune limite de demandes trouvée. Le site propre de TPEx a une adresse semblable, sans
  licence écrite : Iris ne la lit pas.
- **Question ouverte** : elle porte sur la façon de lire, pas sur le droit de redonner, qui est écrit.
  Les conditions de [TWSE](https://www.twse.com.tw/zh/page/terms/use.html) et de
  [TPEx](https://www.tpex.org.tw/web/inc/gtsm_disclaimer.php?l=zh-tw) interdisent la copie sans accord,
  sauf pour les données autorisées sur la plateforme de données ouvertes, ce qui est le cas ici. Elles
  interdisent aussi les programmes, sauf par une méthode que la bourse accepte : « 非依臺灣證券交易所
  同意之方式或經臺灣證券交易所同意者，禁止透過包括但不限於自動化裝置、指令碼、自動程式 […] 下載本網站之
  軟體或資料 ». Les deux fiches donnent ces adresses pour télécharger, et la
  [page de l'API](https://openapi.twse.com.tw/) qu'elles citent dit « 歡迎各位介接使用 » (chacun est
  bienvenu pour s'y connecter), mais rien n'écrit noir sur blanc quelle est cette méthode. En
  attendant : deux petits fichiers par nuit, et aucun nouvel essai après un refus.
- **Mention** : « *Securities and Futures Bureau, Financial Supervisory Commission, Executive Yuan,
  R.O.C., [année] — Monthly Summary of Operating Income of Listed Companies; List of monthly operating
  revenues for over-the-counter companies. The Open Data is made available to the public under the
  Open Government Data License, User can make use of it when complying to the condition and obligation
  of its terms. Open Government Data License: https://data.gov.tw/license* », avec l'année de
  l'édition. Elle est dans le manifeste et dans `NOTICE.txt`, publiés avec chaque édition.
- **Exactitude** : ce que chaque société déclare elle-même, et peut corriger. Les ventes négatives, comme
  celles d'une maison de titres qui perd en bourse, sont gardées telles quelles. Une case vide pour
  l'année d'avant veut dire que la bourse y écrit zéro : elle l'écrit aussi pour une société qui
  n'existait pas.

## Cours de chaque semaine réunis par Iris : `histories`

- **Statut** : `restricted`, comme la plus stricte de ses sources, relues le 2026-12-26.
- **Preuve** : ce registre, https://github.com/Gastonju/iris_agent/blob/master/DATA_LICENSES.md
- **Données** : le dernier cours en euros de chaque semaine, depuis septembre 2025, d'environ 8 400
  actions et fonds (`histories.json.gz`). Ce sont des cours de Sparcero, sur les six bourses gardées
  plus haut, dont cinq du groupe Euronext. Les divisions d'actions prouvées avec
  les prix de référence de la SEC sont corrigées ; un saut inexpliqué coupe l'historique.
- **À quoi ils servent** : à chiffrer le portefeuille d'une personne et son risque, sur son PC. Chaque
  PC reçoit la liste entière : demander quelques titres seulement dirait à quelqu'un ce qu'elle a.
- **Republier** : aux conditions de Sparcero et d'Euronext, avec leurs mentions, donc **pas dans une
  offre payante sans leur accord**. Seuls les codes ISIN présents dans les données de Sparcero y sont.
- **Mentions** : celles de Sparcero, d'Euronext, de la SEC et de la BCE, affichées en bas de l'onglet
  « Ton portefeuille ».

---

## Répertoire des sociétés fait par Iris : `company_directory`

- **Statut** : `restricted`, comme la plus stricte de ses sources, relues le 2026-12-26.
- **Preuve** : ce registre, https://github.com/Gastonju/iris_agent/blob/master/DATA_LICENSES.md
- **Données** : pour chaque société dont Iris a les comptes et un cours en euros récent, ses codes ISIN,
  le dernier cours de chacun, les divisions d'actions prouvées par la SEC, et le fichier où sont ses
  comptes (`company-directory.json.gz`). S'y ajoutent les taux de la BCE des derniers jours, tels
  quels. Un groupe étranger qui dépose ses comptes à la SEC (ASML, Toyota…) y a aussi l'action de son
  pays : Iris la reconnaît à son nom dans la liste de l'ESMA, et prend son cours dans l'historique de
  Sparcero. Le 27 décembre 2026 : 2 364 sociétés, dont 292 françaises et 265 d'autres pays.
- **À quoi il sert** : à faire la fiche d'une société, sur le PC. Chaque PC reçoit le répertoire entier,
  puis les comptes de tout un métier : la demande ne dit pas quelle société intéresse la personne.
- **Ce qui n'y est pas** : les sociétés dont les comptes viennent de Sparcero. Les redonner tels quels
  n'est pas permis, donc elles n'ont pas de fiche.
- **Republier** : aux conditions de Sparcero et d'Euronext, avec leurs mentions, donc **pas dans une
  offre payante sans leur accord**. Les comptes seuls, eux, restent libres.
- **Mentions** : celles de la SEC ou de l'État français, de Sparcero, d'Euronext et de la BCE,
  affichées en bas de la fiche et à la fin du rapport à enregistrer.

## SEC, registre des dépôts : `sec_registers`

- **Statut** : `verified`, relu le 2026-12-26.
- **Preuve** : la même page que pour ses comptes, [questions fréquentes de la SEC](https://www.sec.gov/about/webmaster-frequently-asked-questions).
- **Données** : la [liste de tous les documents déposés](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data),
  un fichier par trimestre. Iris y cherche les entrées en bourse, et n'en publie que le numéro de la
  société, le jour de son prospectus et le lien vers l'original. **Jamais le texte du prospectus.**
- **Limite commerciale** : aucune trouvée.

## SEC, levées de fonds : `sec_raises`

- **Statut** : `verified`, relu le 2026-12-26.
- **Preuve** : le [catalogue officiel des données de la SEC](https://www.sec.gov/data.json) range les
  « *Form D Data Sets* » (numéro 24001) dans ses données publiques, avec pour licence
  [usa.gov/government-copyright](https://www.usa.gov/government-copyright).
- **Données** : [un fichier par trimestre](https://www.sec.gov/data-research/sec-markets-data/form-d-data-sets).
  Iris n'y garde que les sociétés qui ont vendu leurs propres actions pour 10 millions de dollars ou
  plus en un an : nom, pays, domaine, année de création, somme reçue, date et lien. **Les noms des
  dirigeants et les adresses, présents dans ces fichiers, ne sont ni gardés ni publiés.**
- **Exactitude** : les sociétés remplissent elles-mêmes cette déclaration, et la SEC écrit « *we cannot
  guarantee the accuracy of the data sets* ». La page le dit : c'est ce qu'elles ont déclaré.
- **Limite commerciale** : aucune trouvée.

## SEC, contenu des fonds américains : `sec_funds`

- **Statut** : `verified`, relu le 2026-12-27.
- **Preuve** : la même page que pour les comptes des sociétés, [questions fréquentes de la SEC](https://www.sec.gov/about/webmaster-frequently-asked-questions) :
  « *All Government-created content on sec.gov and EDGAR public filing content are free to access and
  reuse.* »
- **Données** : les [rapports N-PORT](https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets)
  de 33 fonds américains, que chacun dépose quatre fois par an avec la liste de ses lignes. Iris publie
  le nom de ces fonds, la date et le lien de chaque rapport, leurs 500 plus grosses sociétés avec leur
  part, et la part de chaque pays et de chaque monnaie.
- **Ce qui n'est jamais publié** : les numéros CUSIP, qui appartiennent à une société qui les vend, ni
  un code ISIN lu dans ces rapports. Les seuls codes gardés sont déjà dans la liste de l'ESMA.
- **Ce n'est pas la composition officielle d'un indice.** Les sociétés qui fabriquent les indices (MSCI,
  S&P, FTSE Russell…) vendent leurs listes. Iris montre ce qu'un fonds a déclaré détenir, et cite le nom de
  l'indice seulement pour dire ce que ce fonds suit. **À faire confirmer par un juriste avant une offre
  payante**, avec le reste.
- **Exactitude** : un fonds européen qui suit le même indice peut contenir autre chose. La page écrit donc
  « estimation », donne la date du rapport, et dit quand il s'agit d'un indice voisin.
- **Limite commerciale** : aucune trouvée chez la SEC.

## SEC, achats et ventes des dirigeants : `sec_insiders`

- **Statut** : `verified`, relu le 2026-12-27.
- **Preuve** : la même page que pour les comptes des sociétés, [questions fréquentes de la SEC](https://www.sec.gov/about/webmaster-frequently-asked-questions) :
  « *All Government-created content on sec.gov and EDGAR public filing content are free to access and
  reuse.* »
- **Données** : le « formulaire 4 », que les dirigeants et administrateurs déposent dans les deux jours
  ouvrés quand ils achètent ou vendent des actions de leur société. Iris publie, pour chaque société de
  son répertoire et sur six mois, le jour, le sens et le montant de ces opérations, et si elles étaient
  prévues à l'avance par un calendrier (`insider-trades.json.gz`).
- **Ce qui n'est jamais publié ni gardé : le nom de ces personnes**, leur adresse, leur fonction et leur
  signature. Une marque de huit signes, différente d'une société à l'autre, sert seulement à compter une
  personne une fois. Ces déclarations restent publiques à la SEC, et la fiche y mène.
- **Ce qui n'y est pas** : les actions reçues comme salaire, les dons, les impôts payés en actions, les
  opérations de moins de 10 000 dollars, celles d'un gros actionnaire qui ne dirige rien, et les
  déclarations corrigées après coup (« 4/A »).
- **Le silence n'est pas une réponse** : les dirigeants des groupes d'Europe, du Royaume-Uni, de Suisse, du
  Canada, de Corée et du Chili en sont [dispensés par la SEC](https://www.federalregister.gov/documents/2026/03/10/2026-04613/order-granting-directors-and-officers-of-certain-foreign-private-issuers-an-exemption-from-the),
  parce qu'ils déclarent dans leur pays. La fiche ne dit donc « aucun achat » que pour une société dont
  les dirigeants ont déjà déposé quelque chose.
- **Exactitude** : ces personnes remplissent elles-mêmes le formulaire. Un prix sans rapport avec le cours,
  ou une date à venir, fait écarter la déclaration entière.
- **Limite commerciale** : aucune trouvée.

## SEC, listes des grands gérants de fonds : `sec_holders`

- **Statut** : `verified`, relu le 2026-12-27.
- **Preuve** : la même page que pour les comptes des sociétés, [questions fréquentes de la SEC](https://www.sec.gov/about/webmaster-frequently-asked-questions) :
  « *All Government-created content on sec.gov and EDGAR public filing content are free to access and
  reuse.* »
- **Données** : le « formulaire 13F ». Un gérant qui place plus de 100 millions de dollars en actions
  cotées aux États-Unis donne sa liste à la SEC, 45 jours au plus après chaque trimestre. La SEC réunit
  toutes ces listes dans [un fichier par trimestre](https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets).
  Iris en publie, pour chaque société de son répertoire, combien de gérants la détiennent, pour combien
  en tout, le nom et le montant des trois plus gros, combien en ont pris ou cédé en trois mois, et
  l'évolution du nombre d'actions (`big-holders.json.gz`). Le nom est celui qu'ils ont déclaré : celui
  d'une société de gestion, très rarement celui d'un gérant qui exerce sous son propre nom.
- **Ce qui n'est jamais publié** : les numéros CUSIP. Ils appartiennent à une société qui les vend ; le
  robot s'en sert seulement pour reconnaître les actions pendant la lecture.
- **Ce qui n'y est pas** : les options, les obligations, les paris à la baisse, les fonds qui n'ont pas à
  déposer cette liste (la plupart de ceux d'Europe), et une société dont moins de dix gérants parlent.
- **Exactitude** : « *we cannot guarantee the accuracy of the data sets* ». Une ligne dont le prix déduit
  n'est pas celui des autres gérants est écartée. Quand une action a été divisée ou a changé de numéro,
  aucune comparaison n'est faite avec le trimestre d'avant.
- **Limite commerciale** : aucune trouvée.

## ETF d'un même indice comparés par Iris : `index_funds`

- **Statut** : `restricted`, comme la plus stricte de ses sources, relues le 2026-12-26.
- **Preuve** : ce registre, https://github.com/Gastonju/iris_agent/blob/master/DATA_LICENSES.md
- **Données** : pour chaque ETF dont le nom dit clairement quel grand indice il suit, son écart par an
  avec le milieu des autres et l'erreur possible, mesurés sur un an de cours ; et combien d'années de
  bénéfices coûtent les sociétés de cet indice (`index-funds.json.gz`). Le 27 décembre 2026 : 428 ETF,
  dont 149 comparés, et 4 indices. **Aucun cours n'y est.**
- **Ce que ce n'est pas** : ni les frais annoncés par les fonds, ni un chiffre donné par ceux qui
  fabriquent les indices. La page le dit.
- **Republier** : ces chiffres sont calculés avec des cours de Sparcero, donc **pas dans une offre
  payante sans son accord**.
- **Mentions** : celles de l'ESMA, de la SEC, de l'État français, de Sparcero et de la BCE, affichées en
  bas de la fiche du titre et du portefeuille.

## CORDIS, sociétés aidées par l'Union européenne : `cordis`

- **Statut** : `restricted`, relu le 2026-12-26.
- **Preuve** : la [notice juridique de CORDIS](https://cordis.europa.eu/about/legal). Ce qui appartient à
  l'Union est réutilisable (CC BY 4.0), même dans un commerce, avec la source et les changements. Le
  [catalogue de l'Union](https://data.europa.eu/data/datasets/cordis-eu-research-projects-under-horizon-europe-2021-2027)
  range ce fichier sous sa décision de réutilisation 2011/833/UE.
- **Données** : les sociétés choisies depuis trois ans par l'Accélérateur du Conseil européen de
  l'innovation. Iris publie le nom, le pays, le domaine, la somme, la date et le lien.
- **Ce qui n'est jamais repris** : le titre et l'objectif des projets. La notice dit que ces textes,
  écrits par les sociétés, « *may only be used according to the terms and conditions applicable to the
  respective grant* ».
- **Question ouverte** : la notice met à part les noms et les logos protégés. Citer le nom d'une
  société pour parler d'elle est l'usage normal d'un nom, mais aucun texte ne le dit. D'où
  `restricted`.
- **Mention** : « *CORDIS, © European Union. Facts selected and reorganised by Iris.* », affichée en bas
  de l'onglet « Jeunes sociétés ».

## Jeunes sociétés réunies par Iris : `young_companies`

- **Statut** : `restricted`, comme la plus stricte de ses sources, relues le 2026-12-26.
- **Preuve** : ce registre, https://github.com/Gastonju/iris_agent/blob/master/DATA_LICENSES.md
- **Données** : trois listes (`young-companies.json.gz`) : les entrées en bourse américaines de moins de
  deux ans dont l'action a un cours en Europe, les levées de fonds et les sociétés aidées par
  l'Union. Le 26 décembre 2026 : 37, 892 et 344 sociétés.
- **Republier** : le cours des sociétés cotées vient de Sparcero, donc **pas dans une offre payante sans
  son accord**. Les deux autres listes n'en contiennent aucun.
- **Mentions** : celles de la SEC, de CORDIS, de Sparcero, d'Euronext et de la BCE, affichées en bas de
  l'onglet « Jeunes sociétés ».

---

## Sources écartées

| Source | Pourquoi |
|---|---|
| Yahoo Finance, par programme | Pas d'accès officiel ni de droit de republier |
| Euronext Live | Accès protégé, réservé à l'affichage sur leur site |
| [Alpha Vantage](https://www.alphavantage.co/realtime_data_policy/), [EODData](https://eoddata.com/products/Default.aspx), [EODHD](https://eodhd.com/pricing), [Marketstack](https://marketstack.com/pricing), [Intrinio](https://intrinio.com/guides/stock-prices-bronze) | Aucun droit de republier gratuitement trouvé. Conditions pas étudiées en détail |
| Inde, [NSE](https://www.nseindia.com/nse-terms-of-use) | Republier demande leur accord écrit |
| [IEX, historique](https://iextrading.com/trading/market-data/) | Gratuit, mais une seule bourse américaine et des conditions propres, pas encore lues |

Étudiées pour l'économie et les matières premières, et pas lues :

| Source | Pourquoi |
|---|---|
| Réserve fédérale de Saint-Louis (FRED, ALFRED) | Usage personnel par défaut, et beaucoup de ses séries appartiennent à d'autres. Iris va chercher les mêmes chiffres à leur source |
| FMI | Le site refuse les programmes ; un usage commercial demande son accord |
| OCDE, Agence internationale de l'énergie | Conditions différentes selon les séries, pas encore étudiées une par une |
| [FAO](https://www.fao.org/faostat/en/#home) | Données libres, mais interdites dans tout ce qui fait la promotion d'une entreprise |
| Office européen des brevets | Contrat et quotas ; pas de droit simple de redonner les données |

Étudiées pour les jeunes sociétés, et pas lues :

| Source | Pourquoi |
|---|---|
| Crunchbase, PitchBook, Dealroom | Bases privées. Aucun droit de republier gratuitement trouvé. Conditions pas étudiées en détail |
| ESMA, pour les entrées en bourse en Europe | Sa date est celle de la dernière bourse ajoutée, pas celle de la première : de vieilles sociétés passeraient pour nouvelles |
| Texte des prospectus américains (S-1, 424B4) | Écrit par les sociétés, long et sans format commun. Iris donne le lien |

Étudiées pour compléter Sparcero hors des États-Unis, et gardées en réserve :

| Source | Ce qu'elle permet | Pourquoi pas maintenant |
|---|---|---|
| Japon, [EDINET](https://disclosure2dl.edinet-fsa.go.jp/guide/static/submit/WZEK0030.html) | Rapports officiels, réutilisables avec la mention | Demande une clé de plus ; Sparcero couvre déjà ces sociétés |
| Taïwan, [bourse TWSE](https://data.gov.tw/en/license) | Comptes officiels et [clôtures du jour](https://data.gov.tw/en/datasets/11549), licence ouverte, sans clé | Peu de ces actions ont un cours en euros. Les clôtures ne donnent que le dernier jour : il faudrait six mois de relevés avant de mesurer une baisse |
| Corée du Sud, [OpenDART](https://opendart.fss.or.kr/intro/terms.do) | Rapports officiels, avec une clé | Rien sur le droit de redonner les données |
| Corée du Sud, [cours sur data.go.kr](https://www.data.go.kr/en/data/15094808/openapi.do) | Cours officiels, gratuits | Demande une clé de plus, et impose de republier aux mêmes conditions |
| Europe, [point d'accès unique ESAP](https://www.esma.europa.eu/node/223341) | Tous les rapports de l'Union | N'ouvre qu'en juillet 2027 |

**Conséquence** : il n'y a pas aujourd'hui de source gratuite, complète et republiable des cours de
clôture américains en dollars. Iris publie donc deux jeux incomplets et présentés comme tels : les
prix de référence de la SEC, en dollars et à trous, et la clôture en euros sur les bourses
européennes.

## Guide des commerces du Finance Tracker

`modules/finance_tracker/shops.bin` dit à quoi sert un commerce d'après son nom. Il est calculé par
`scripts/build_shop_guide.py` et livré dans Iris. **Aucun nom n'y est écrit** : un numéro calculé pour
chacun, sa catégorie, et un petit modèle. On ne peut pas y lire les noms, mais on peut vérifier si un
nom donné y figure. Relu le 2026-12-31.

| Source | Licence | Ce qu'elle demande | Ce que fait Iris |
|---|---|---|---|
| [Base Sirene, Insee](https://www.data.gouv.fr/datasets/base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret/), fichiers du 1er janvier 2027 (provisoires), mis à jour le 31 décembre 2026 | [Licence Ouverte 2.0](https://github.com/etalab/licence-ouverte/blob/master/LO.md) | « mentionner la paternité de l'Information : sa source […] et la date de la dernière mise à jour » | Citée avec sa date dans `packaging/THIRD_PARTY_NOTICES.txt` |
| [Overture Maps, Places](https://docs.overturemaps.org/attribution/), monde entier, édition 2026-12-16.0 | [CDLA Permissive 2.0](https://cdla.dev/permissive-2-0/) | Rien pour un résultat : « This agreement does not impose any restriction or obligations with respect to the use, modification, or sharing of Results », dont « machine learning models » | Citée quand même, avec ceux qui lui donnent leurs données |
| Foursquare, dans Overture | [Apache 2.0](https://opensource.foursquare.com/places-notice-txt/) | « if you use, modify, or distribute the Data » : donner le texte de la licence, dire ce qui a changé, garder son nom et toute sa notice | Notice entière dans `packaging/THIRD_PARTY_NOTICES.txt`, licence dans `packaging/APACHE-2.0.txt`, livrées avec Iris |
| AllThePlaces, dans Overture | CC0 1.0 | Rien | Cité |

**Vie privée.** L'Insee demande de respecter ceux qui se sont opposés à la diffusion : le programme ne
lit que le statut « O », jamais « P ». Il ne lit ni adresse, ni dirigeant, ni la raison sociale d'un
entrepreneur individuel, qui est le nom d'une personne ; seulement son enseigne et son nom d'usage.
Des personnes qui exercent sous leur propre nom, comme des médecins ou des artisans, y figurent donc,
par un numéro et un métier, d'après ces sources publiques. Hors de France, l'annuaire ne retient que
les noms portés par deux lieux au moins.

**OpenStreetMap** ne fournit ni nom ni lieu au guide : sa licence s'étendrait à la base qui en serait
tirée. Il sert à le mesurer et à régler ses 35 seuils (`scripts/measure_shop_guide.py`). Ces seuils et
les chiffres du README contiennent des informations d'[OpenStreetMap](https://www.openstreetmap.org/copyright),
mises à disposition sous [licence ODbL](https://opendatacommons.org/licenses/odbl/1-0/).

**Avant de le refaire** : reprendre les fichiers du moment, car des personnes se sont peut-être opposées
depuis à la diffusion de leur nom. Le 5 janvier 2027, l'Insee passe à une nouvelle liste de métiers
(NAF 2025). La table de `scripts/shop_kinds.py` suit l'ancienne : la revoir d'abord, puis mesurer.

## Refaire cette vérification

À refaire tous les six mois, avant d'ajouter une source, et avant toute offre payante. Sans cela, le
programme cesse de publier du neuf au bout de 180 jours. **Une source à la fois** :

1. relire sa page de preuve, et pour les cours de Sparcero les conditions de Tradegate et d'Euronext ;
2. mettre à jour sa section dans ce fichier, et son `checked` dans `scripts/market_data/sources.py` ;
3. si le texte a changé, corriger aussi `licence` ; en cas de doute, mettre `Licence.UNCERTAIN` : la
   source n'est plus publiée, et l'édition suivante ne cite plus ses fichiers. **Copier d'abord
   ailleurs ceux dont le passé ne se redemande pas**, comme `taiwan-sales.csv.gz` : ils sont effacés
   au bout de sept éditions.

Un test vérifie que ce registre et le programme disent la même chose pour chaque source.
