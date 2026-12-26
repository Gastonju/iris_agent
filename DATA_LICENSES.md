# Licences des données du Portfolio

Registre des sources lues chaque nuit par `scripts/market_data/`, et de ce que chacune permet.
Dernière vérification de toutes les conditions : **26 décembre 2026**.

Ce document rapporte ce que disent les conditions publiées. Ce n'est pas un avis juridique : les
questions ouvertes sont listées, et chacune a une solution d'attente prudente.

## En bref

| Source (`nom` dans le manifeste) | Republier gratuitement | Dans une offre payante | Mention à afficher |
|---|---|---|---|
| Euronext (`euronext_prices`) | Oui, écrit noir sur blanc | **Non, sans contrat** | Texte imposé |
| Sparcero (`sparcero_prices`) | Oui, écrit noir sur blanc | **Non, sans licence** | « Market data by Sparcero » |
| SEC, prix de référence (`sec_reference_prices`) | Oui | Rien ne l'interdit | Citer la SEC |
| SEC, comptes (`sec_accounts`) | Oui | Rien ne l'interdit | Citer la SEC |
| SEC, annonces de résultats (`sec_releases`) | Oui, avec une question ouverte | Même question ouverte | Citer la SEC |
| info-financiere.gouv.fr (`french_accounts`) | Oui | Oui | Source et date de mise à jour |

> **Blocage avant toute offre payante.** Le Portfolio est prévu dans l'offre Pro. Les cours
> d'Euronext et de Sparcero sont gratuits tant que personne ne paie, « même un droit d'accès général
> à un service ». Avant de faire payer l'accès au Portfolio, il faut donc un accord écrit avec les
> deux, laisser ces cours hors de l'offre payante, ou les remplacer.

## Règles appliquées par le programme

- Chaque source est déclarée dans `scripts/market_data/sources.py`, avec ses conditions et le jour
  où elles ont été lues. **Sans cette date, ses fichiers ne sont pas publiés.**
- Le manifeste publié (`manifest.json`) donne pour chaque source le lien vers ses conditions, la
  mention à afficher et `free_use_only`, vrai pour Euronext et Sparcero : l'application sait ainsi
  ce qu'elle ne peut pas mettre derrière un paiement.
- `NOTICE.txt` accompagne chaque édition et reprend toutes les mentions.
- Aucun fichier de données n'est rangé dans l'historique du dépôt.
- Les données gardent les conditions de leur source, quelles que soient celles du code.

Quatre usages à ne pas confondre :

| Usage | Exemple | Euronext et Sparcero | SEC et info-financiere |
|---|---|---|---|
| Interne | La tâche de nuit lit les fichiers | Permis | Permis |
| Affichage | Un cours sur l'écran d'Iris | Permis si gratuit, avec la mention | Permis |
| Redistribution gratuite | Les fichiers de la version GitHub | Permis, avec la mention | Permis |
| Redistribution payante | Iris Pro | **Interdit sans accord** | Permis pour l'État français, non précisé par la SEC |

---

## Euronext : `euronext_prices`

- **Fournisseur** : Euronext N.V.
- **Données** : transactions différées de 15 minutes, publiées au titre du règlement européen MiFIR
  (art. 13). Iris n'en garde qu'un cours par jour et par titre : la dernière transaction du carnet
  d'ordres. Ce n'est pas le « cours de clôture officiel ».
- **Adresse** : `https://marketdata.euronext.com/data-reporting-service/trades-file/download/…`
- **Conditions** : [Terms and Conditions for Delayed Trade Data](https://www.euronext.com/sites/default/files/stld/terms_and_conditions_for_delayed_data.pdf) (2019)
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

## Sparcero : `sparcero_prices`

- **Fournisseur** : Sparcero, qui rassemble les transactions différées de bourses européennes.
- **Données** : clôture du jour en euros des actions américaines échangées en Europe, depuis
  septembre 2025. « *Prices are not adjusted for splits or dividends.* »
- **Adresses** : `https://mifid.sparcero.com/api/1.0/files/last-prices.json.gz` et
  `https://mifid.sparcero.com/api/1.0/cgi/candles/`
- **Conditions** : [licence des données MiFID II](https://sparcero.com/mifid-ii-data-licence/) (au
  23 décembre 2026), [conditions générales](https://sparcero.com/terms-and-conditions/),
  [documentation](https://sparcero.com/documentation/mifid-ii-api/)
- **Republier** : permis. « *Redistribute the data, as long as you redistribute it free of
  charge.* » La limite des offres gratuites aux petits projets ne joue pas ici : « *This does not
  apply to MiFID II data, which has its own licence.* »
- **Mention** : « *Wherever you show this data, in an app, on a website or in a report, add a
  visible credit to Sparcero as text.* » Texte proposé : « Market data by Sparcero ».
- **Limite commerciale** : « *you need no licence from LSEG as long as you do not charge for the
  data or for a service that uses it* ». Vendre les données, ou un accès à celles-ci, est interdit.
- **Nombre de demandes** : 50 000 par jour et 2 Go par jour. Au-delà, réponse 429 avec
  `Retry-After`, que le programme respecte.
- **Clé** : un compte gratuit par personne, clé jamais partagée ni publiée. Elle ne sert donc qu'à
  la tâche de nuit : ni dans l'application, ni dans le relais, ni dans un fichier publié.
- **Exactitude** : « *Data may be incomplete or incorrect.* » Les jours que Sparcero marque
  incomplets ne sont pas publiés.
- **Questions ouvertes** :
  1. **Codes ISIN.** La licence couvre les ISIN « *distributed within the delayed pre-trade and
     post-trade data* », mais pas ceux « *obtained from other sources* ». Iris retrouve l'ISIN d'une
     action américaine à partir de fichiers de la SEC. En attendant une réponse, le programme ne
     publie que les ISIN présents dans les données de Sparcero, et **jamais de numéro CUSIP**, dont
     la base est protégée.
  2. Les conditions de chaque bourse passent avant celles de Sparcero. Elles n'ont pas toutes été
     lues une par une ; Iris s'appuie sur le résumé de Sparcero.

## SEC : `sec_reference_prices`, `sec_accounts`, `sec_releases`

- **Fournisseur** : U.S. Securities and Exchange Commission, l'autorité boursière américaine.
- **Données et adresses** :
  - `sec_reference_prices` : [titres non livrés à temps](https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data)
    (*Fails-to-Deliver*). Chaque ligne porte le prix de clôture de la veille, seulement les jours
    où des titres n'ont pas été livrés. **Ce n'est pas un historique de cours** ;
  - `sec_accounts` : comptes étiquetés de toutes les sociétés (`companyfacts.zip`) et rapports
    annuels des groupes étrangers ;
  - `sec_releases` : annonces de résultats jointes aux formulaires 8-K.
- **Conditions** : [politique du site](https://www.sec.gov/privacy) (revue le 7 décembre 2026) et
  [questions fréquentes](https://www.sec.gov/about/webmaster-frequently-asked-questions) (revues le
  20 novembre 2026)
- **Republier** : permis. Le contenu du site « *may be copied or further distributed by users of the
  web site without the SEC's permission* », et « *All Government-created content on sec.gov and
  EDGAR public filing content are free to access and reuse.* »
- **Mention** : « *Please consider appropriate citation to the SEC as the source.* » Ni logo ni
  sceau de la SEC.
- **Limite commerciale** : aucune trouvée pour le contenu.
- **Nombre de demandes** : dix par seconde au plus, avec un contact déclaré dans chaque demande.
  Iris se limite à **cinq par seconde**, toutes tâches confondues.
- **Exactitude**, pour les titres non livrés : « *We cannot guarantee the accuracy of the data* », et
  « *we cannot guarantee that this price matches closing prices available from other sources* ».
- **Question ouverte** : une annonce de résultats est écrite par l'entreprise, qui peut garder des
  droits sur son texte. La SEC dit que le contenu des dépôts est libre de réutilisation, ce qui
  fonde la publication actuelle. Par prudence, Iris garde le lien vers l'original, et l'application
  affichera des extraits courts plutôt que le texte entier. À confirmer avant une offre payante.

## Comptes français : `french_accounts`

- **Fournisseur** : Direction de l'information légale et administrative (DILA), sur
  [info-financiere.gouv.fr](https://www.info-financiere.gouv.fr).
- **Données** : rapports annuels étiquetés (format européen ESEF) des sociétés cotées en France.
- **Adresses** : `https://www.info-financiere.gouv.fr/api/explore/v2.1/…`, puis les fichiers sur
  `https://fr.ftp.opendatasoft.com`
- **Conditions** : [Licence Ouverte 2.0](https://github.com/etalab/licence-ouverte/blob/master/LO.md) ;
  le site indique : « Sauf mention contraire, tous les contenus de ce site sont sous licence
  etalab-2.0 ».
- **Republier** : permis, « à des fins commerciales ou non ».
- **Mention** : la source et « la date de la dernière mise à jour ». Chaque société publiée porte la
  date et l'adresse de son rapport.
- **Nombre de demandes** : aucune limite écrite trouvée. Iris fait quatre téléchargements à la fois
  au plus, et ne relit pas un rapport déjà lu.
- **Question ouverte** : aucune.

---

## Sources écartées

| Source | Pourquoi |
|---|---|
| Yahoo Finance, par programme | Pas d'accès officiel ni de droit de republier |
| Euronext Live | Accès protégé, réservé à l'affichage sur leur site |
| [Alpha Vantage](https://www.alphavantage.co/realtime_data_policy/), [EODData](https://eoddata.com/products/Default.aspx), [EODHD](https://eodhd.com/pricing), [Marketstack](https://marketstack.com/pricing), [Intrinio](https://intrinio.com/guides/stock-prices-bronze) | Aucun droit de republier gratuitement trouvé. Conditions pas étudiées en détail |
| [IEX, historique](https://iextrading.com/trading/market-data/) | Gratuit, mais une seule bourse américaine et des conditions propres, pas encore lues |

**Conséquence** : il n'y a pas aujourd'hui de source gratuite, complète et republiable des cours de
clôture américains en dollars. Iris publie donc deux jeux incomplets et présentés comme tels : les
prix de référence de la SEC, en dollars et à trous, et la clôture en euros sur les bourses
européennes.

## Refaire cette vérification

À refaire tous les six mois, avant d'ajouter une source, et avant toute offre payante :

1. relire chaque page de conditions citée ici ;
2. mettre à jour ce fichier et la date `terms_checked` de `scripts/market_data/sources.py` ;
3. en cas de doute, vider cette date : la source n'est plus publiée, et ses derniers fichiers
   restent en ligne jusqu'à ce qu'on les retire à la main.
