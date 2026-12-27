"""Traductions anglaises de la fiche d'une société : indicateurs, raisons, réserves et constats.

Le texte français est écrit dans le module Portfolio et arrive tout fait avec la fiche.
"""

from __future__ import annotations

COMPANY_TEXTS: dict[str, str] = {
    # Indicateurs : nom, puis ce qu'il veut dire.
    "Marge brute": "Gross margin",
    "Ce qui reste d'une vente une fois payé ce qui a été vendu.": (
        "What is left of a sale once what was sold has been paid for."
    ),
    "Marge opérationnelle": "Operating margin",
    "Ce que l'activité rapporte avant les intérêts et l'impôt.": (
        "What the business earns before interest and tax."
    ),
    "EBITDA (résultat opérationnel + amortissements)": (
        "EBITDA (operating profit + depreciation and amortisation)"
    ),
    "Ce que l'activité rapporte avant l'usure de ses équipements.": (
        "What the business earns before the wear of its equipment."
    ),
    "Marge d'EBITDA": "EBITDA margin",
    "Marge avant l'usure des équipements.": "Margin before the wear of equipment.",
    "Marge nette": "Net margin",
    "Ce qui reste d'une vente pour les actionnaires, tout payé.": (
        "What is left of a sale for shareholders once everything is paid."
    ),
    "Rentabilité de l'actif (ROA)": "Return on assets (ROA)",
    "Ce que rapporte chaque euro possédé, quel que soit celui qui l'a financé.": (
        "What each euro owned earns, whoever financed it."
    ),
    "Rentabilité des capitaux propres (ROE)": "Return on equity (ROE)",
    "Ce que rapporte chaque euro laissé par les actionnaires.": (
        "What each euro left in by shareholders earns."
    ),
    "Rentabilité du capital investi (ROIC)": "Return on invested capital (ROIC)",
    "Ce que rapporte l'argent mis dans l'activité par les prêteurs et les actionnaires.": (
        "What the money put into the business by lenders and shareholders earns."
    ),
    "Rotation de l'actif": "Asset turnover",
    "Ventes faites avec chaque euro possédé. Deuxième facteur de DuPont.": (
        "Sales made with each euro owned. Second DuPont factor."
    ),
    "Rotation des stocks": "Inventory turnover",
    "Nombre de fois où le stock a été vendu dans l'année.": (
        "Number of times the stock was sold during the year."
    ),
    "Rotation des créances": "Receivables turnover",
    "Nombre de fois où les clients ont payé leurs factures dans l'année.": (
        "Number of times customers paid their bills during the year."
    ),
    "Poids de la recherche": "Weight of research",
    "Part des ventes dépensée pour les produits de demain.": (
        "Share of sales spent on tomorrow's products."
    ),
    "Poids des salaires en actions": "Weight of pay in shares",
    (
        "Part des ventes versée aux salariés en actions. La trésorerie ne la voit pas sortir, "
        "mais chaque actionnaire possède ensuite une plus petite part."
    ): (
        "Share of sales paid to employees in shares. No cash goes out, but each shareholder "
        "then owns a smaller part."
    ),
    "Coefficient d'exploitation": "Efficiency ratio",
    "Ce que dépense la banque pour gagner un euro.": "What the bank spends to earn one euro.",
    "Marge d'intérêt sur l'actif": "Net interest income on assets",
    "Ce que rapporte le fait de prêter plus cher qu'on n'emprunte.": (
        "What lending at a higher rate than borrowing earns."
    ),
    "Sinistres sur primes": "Loss ratio",
    "Part des primes reversée aux assurés.": "Share of premiums paid back to policyholders.",
    "Levier financier": "Financial leverage",
    (
        "Part de l'actif financée par d'autres que les actionnaires. Troisième facteur de "
        "DuPont : marge nette × rotation × levier = ROE."
    ): (
        "Share of assets financed by others than shareholders. Third DuPont factor: net margin "
        "× turnover × leverage = ROE."
    ),
    "Poids de l'impôt": "Tax burden",
    (
        "Part du résultat gardée après l'impôt. DuPont en cinq facteurs : poids de l'impôt × "
        "poids des intérêts × marge opérationnelle × rotation × levier = ROE."
    ): (
        "Share of profit kept after tax. Five-factor DuPont: tax burden × interest burden × "
        "operating margin × turnover × leverage = ROE."
    ),
    "Poids des intérêts": "Interest burden",
    "Part du résultat gardée après les intérêts. Un des cinq facteurs de DuPont.": (
        "Share of profit kept after interest. One of the five DuPont factors."
    ),
    "Croissance des ventes sur un an": "Sales growth over one year",
    "Rythme auquel l'activité grandit.": "How fast the business grows.",
    "Croissance des ventes sur un trimestre": "Sales growth over one quarter",
    "Tendance la plus récente.": "The most recent trend.",
    "Croissance du résultat opérationnel": "Operating profit growth",
    "Si l'activité rapporte plus qu'avant.": "Whether the business earns more than before.",
    "Croissance du bénéfice": "Profit growth",
    "Si les actionnaires gagnent plus qu'avant.": "Whether shareholders earn more than before.",
    "Croissance du bénéfice par action": "Earnings per share growth",
    "Comme la croissance du bénéfice, en tenant compte des actions créées ou rachetées.": (
        "Like profit growth, taking into account shares created or bought back."
    ),
    "Croissance de la trésorerie d'exploitation": "Operating cash flow growth",
    "Si l'activité encaisse plus qu'avant.": (
        "Whether the business brings in more cash than before."
    ),
    "Croissance de la trésorerie libre": "Free cash flow growth",
    "Si l'argent restant après investissement augmente.": (
        "Whether the money left after investment is increasing."
    ),
    "Croissance annuelle moyenne des ventes sur trois ans": (
        "Average yearly sales growth over three years"
    ),
    "Rythme de fond, moins sensible à une année particulière.": (
        "Underlying pace, less sensitive to one particular year."
    ),
    "Croissance annuelle moyenne des ventes sur cinq ans": (
        "Average yearly sales growth over five years"
    ),
    "Rythme de fond sur un cycle plus long.": "Underlying pace over a longer cycle.",
    "Croissance annuelle moyenne du bénéfice sur trois ans": (
        "Average yearly profit growth over three years"
    ),
    "Rythme de fond du bénéfice.": "Underlying pace of profit.",
    "Croissance annuelle moyenne du bénéfice sur cinq ans": (
        "Average yearly profit growth over five years"
    ),
    "Rythme de fond du bénéfice sur un cycle plus long.": (
        "Underlying pace of profit over a longer cycle."
    ),
    "Accélération des ventes": "Sales acceleration",
    "Si la croissance va plus vite ou ralentit.": "Whether growth is speeding up or slowing down.",
    "Variation de la marge opérationnelle": "Change in operating margin",
    "Si chaque euro vendu rapporte plus ou moins qu'avant.": (
        "Whether each euro sold earns more or less than before."
    ),
    "Croissance de l'EBITDA": "EBITDA growth",
    "Si l'activité rapporte plus qu'avant, sans l'effet des amortissements.": (
        "Whether the business earns more than before, leaving out depreciation."
    ),
    "Croissance de l'actif": "Asset growth",
    "Si la société possède plus qu'avant.": "Whether the company owns more than before.",
    "Croissance du goodwill": "Goodwill growth",
    "Si la société a payé des rachats plus cher que ce qu'ils possédaient.": (
        "Whether the company paid more for acquisitions than what they owned."
    ),
    "Croissance de la dette": "Debt growth",
    "Si la société doit plus à ses prêteurs qu'avant.": (
        "Whether the company owes its lenders more than before."
    ),
    "Croissance des créances clients": "Receivables growth",
    "Si les clients doivent plus d'argent à la société qu'avant.": (
        "Whether customers owe the company more money than before."
    ),
    "Croissance des stocks": "Inventory growth",
    "Si la société garde plus de marchandises qu'avant.": (
        "Whether the company keeps more goods than before."
    ),
    "Liquidité générale": "Current ratio",
    "Si ce qui rentrera dans l'année couvre ce qui est à payer dans l'année.": (
        "Whether what comes in within a year covers what is due within a year."
    ),
    "Liquidité réduite": "Quick ratio",
    "Comme la liquidité générale, sans compter sur la vente des stocks.": (
        "Like the current ratio, without counting on selling the stock."
    ),
    "Liquidité immédiate": "Cash ratio",
    "Part des dettes de l'année payable tout de suite.": (
        "Share of this year's debts that can be paid at once."
    ),
    "Fonds de roulement": "Working capital",
    "Coussin qui reste après avoir payé tout ce qui est dû dans l'année.": (
        "Cushion left after paying everything due within the year."
    ),
    "Prêts sur dépôts": "Loans to deposits",
    "Part des dépôts déjà prêtée. Au-delà de 100 %, la banque emprunte ailleurs pour prêter.": (
        "Share of deposits already lent. Above 100%, the bank borrows elsewhere to lend."
    ),
    "Dette / capitaux propres": "Debt / equity",
    "Ce que la société doit à ses prêteurs pour chaque euro de ses actionnaires.": (
        "What the company owes its lenders for each euro of its shareholders."
    ),
    "Dette / actif": "Debt / assets",
    "Part de ce que la société possède qui est financée par des emprunts.": (
        "Share of what the company owns that is financed by borrowing."
    ),
    "Dette / capital": "Debt / capital",
    "Part des prêteurs dans l'argent confié à la société.": (
        "Lenders' share of the money entrusted to the company."
    ),
    "Dette nette": "Net debt",
    (
        "Ce qui resterait dû si la société utilisait tout son argent pour rembourser. Négative "
        ": elle a plus d'argent que de dettes."
    ): (
        "What would still be owed if the company used all its cash to repay. Negative: it has "
        "more cash than debt."
    ),
    "Dette nette / EBITDA": "Net debt / EBITDA",
    "Nombre d'années d'EBITDA qu'il faudrait pour rembourser la dette.": (
        "Number of years of EBITDA needed to repay the debt."
    ),
    "Couverture des intérêts": "Interest coverage",
    "Combien de fois l'activité paie les intérêts de la dette. Sous 1, elle n'y suffit pas.": (
        "How many times the business pays the interest on its debt. Below 1, it cannot."
    ),
    "Prêts en difficulté": "Troubled loans",
    "Part des prêts que la banque ne pense plus voir remboursés normalement.": (
        "Share of loans the bank no longer expects to be repaid normally."
    ),
    "Trésorerie libre": "Free cash flow",
    "Argent encaissé par l'activité, une fois payés ses équipements.": (
        "Cash brought in by the business once its equipment is paid for."
    ),
    "Marge de trésorerie libre": "Free cash flow margin",
    "Argent restant pour chaque euro vendu.": "Cash left for each euro sold.",
    "Bénéfice encaissé": "Profit turned into cash",
    (
        "Si le bénéfice annoncé entre vraiment en caisse. Durablement sous 100 %, il mérite un "
        "examen."
    ): (
        "Whether the reported profit really comes in as cash. Below 100% for long, it deserves "
        "a look."
    ),
    "Bénéfice transformé en trésorerie libre": "Profit turned into free cash flow",
    "Part du bénéfice qui reste en argent après les investissements.": (
        "Share of profit left in cash after investments."
    ),
    "Poids des investissements": "Weight of investments",
    "Part des ventes à remettre dans les équipements et les logiciels.": (
        "Share of sales to put back into equipment and software."
    ),
    "Bénéfice non encaissé": "Profit not received in cash",
    (
        "Part du bénéfice qui n'existe que sur le papier. Plus elle est haute, moins le "
        "bénéfice a tendance à durer (Sloan, 1996)."
    ): (
        "Share of profit that only exists on paper. The higher it is, the less profit tends to "
        "last (Sloan, 1996)."
    ),
    "Capitalisation": "Market capitalisation",
    "Ce que vaut en bourse l'ensemble des actions ordinaires.": (
        "What all ordinary shares are worth on the stock market."
    ),
    "Valeur d'entreprise": "Enterprise value",
    "Prix de toute l'activité, quel que soit celui qui l'a financée.": (
        "Price of the whole business, whoever financed it."
    ),
    "Cours / bénéfice (PER)": "Price / earnings (P/E)",
    "Nombre d'années de bénéfice actuel contenues dans le cours.": (
        "Number of years of current profit contained in the share price."
    ),
    "Cours / capitaux propres (P/B)": "Price / book value (P/B)",
    "Prix payé pour chaque euro de capitaux propres inscrit au bilan.": (
        "Price paid for each euro of equity on the balance sheet."
    ),
    "Cours / ventes (P/S)": "Price / sales (P/S)",
    "Prix payé pour chaque euro de ventes, même sans bénéfice.": (
        "Price paid for each euro of sales, even without profit."
    ),
    "Valeur d'entreprise / EBITDA": "Enterprise value / EBITDA",
    "Prix de l'activité en années d'EBITDA, dette comprise.": (
        "Price of the business in years of EBITDA, debt included."
    ),
    "Valeur d'entreprise / ventes": "Enterprise value / sales",
    "Prix de l'activité pour chaque euro de ventes, dette comprise.": (
        "Price of the business for each euro of sales, debt included."
    ),
    "Rendement de la trésorerie libre": "Free cash flow yield",
    "Argent libre produit en un an pour chaque euro de bourse.": (
        "Free cash produced in a year for each euro of market value."
    ),
    "Rendement du dividende": "Dividend yield",
    "Dividende déjà versé ou décidé, pour chaque euro placé.": (
        "Dividend already paid or decided, for each euro invested."
    ),
    # Points à vérifier : ce qui est constaté, ce que cela peut indiquer, ce qui le relativise.
    "Les ventes montent, la marge opérationnelle baisse": "Sales rise, operating margin falls",
    (
        "Peut indiquer des coûts qui montent plus vite que les prix, des remises, ou des "
        "dépenses faites pour grandir. À vérifier dans le rapport."
    ): (
        "May point to costs rising faster than prices, discounts, or spending made to grow. To "
        "be checked in the report."
    ),
    (
        "Une charge exceptionnelle ou le rachat d'une activité moins rentable donnent le même "
        "constat."
    ): ("A one-off charge or buying a less profitable business gives the same finding."),
    "Le bénéfice monte, l'argent encaissé baisse": "Profit rises, cash brought in falls",
    (
        "Peut indiquer des ventes pas encore payées, des stocks qui gonflent, ou un bénéfice "
        "tiré d'éléments sans encaissement. À vérifier dans le rapport."
    ): (
        "May point to sales not yet paid for, growing stocks, or a profit drawn from items that "
        "bring no cash. To be checked in the report."
    ),
    (
        "Un gros client qui paie quelques jours après la clôture suffit. Un an ne fait pas une "
        "tendance."
    ): (
        "One big customer paying a few days after year-end is enough. One year does not make a "
        "trend."
    ),
    "La dette grandit plus vite que l'EBITDA": "Debt grows faster than EBITDA",
    (
        "Est compatible avec un remboursement plus long qu'avant. Peut aussi financer un "
        "investissement qui n'a pas encore rapporté. À vérifier dans le rapport."
    ): (
        "Is consistent with a longer repayment than before. May also finance an investment that "
        "has not paid off yet. To be checked in the report."
    ),
    (
        "Quand l'EBITDA passe en perte, la règle ne peut pas calculer d'écart : le constat est "
        "absent alors que la situation est pire."
    ): (
        "When EBITDA turns into a loss, the rule cannot compute a gap: nothing is flagged "
        "although the situation is worse."
    ),
    "Le goodwill grandit bien plus vite que l'actif": "Goodwill grows much faster than assets",
    (
        "Est compatible avec un ou plusieurs rachats de sociétés, payés plus que ce qu'elles "
        "possédaient. Une dépréciation future est possible si elles rapportent moins que prévu."
    ): (
        "Is consistent with one or more acquisitions paid above what they owned. A future "
        "write-down is possible if they earn less than expected."
    ),
    "Un goodwill qui monte ne veut pas dire que le rachat était mauvais.": (
        "Rising goodwill does not mean the acquisition was bad."
    ),
    "Les créances clients grandissent plus vite que les ventes": (
        "Receivables grow faster than sales"
    ),
    (
        "Peut indiquer des clients qui paient plus tard, ou des ventes faites juste avant la "
        "clôture. À vérifier dans le rapport."
    ): (
        "May point to customers paying later, or sales made just before year-end. To be checked "
        "in the report."
    ),
    "Une société rachetée en fin d'année apporte toutes ses créances mais peu de ventes.": (
        "A company bought at the end of the year brings all its receivables but few sales."
    ),
    "Les stocks grandissent plus vite que les ventes": "Stocks grow faster than sales",
    (
        "Peut indiquer des produits qui se vendent moins bien que prévu, ou au contraire une "
        "préparation à une forte demande. À vérifier dans le rapport."
    ): (
        "May point to products selling less well than expected or, on the contrary, to getting "
        "ready for strong demand. To be checked in the report."
    ),
    (
        "La hausse du prix des matières premières gonfle les stocks sans qu'il y ait plus de "
        "marchandises."
    ): ("Higher raw material prices inflate stocks without there being more goods."),
    "Le bénéfice par action n'évolue pas comme le bénéfice": (
        "Earnings per share do not move like profit"
    ),
    (
        "Est compatible avec un nombre d'actions qui a changé : rachats d'actions si le "
        "bénéfice par action va plus vite, création d'actions s'il va moins vite."
    ): (
        "Is consistent with a changed number of shares: buybacks if earnings per share grow "
        "faster, new shares if they grow slower."
    ),
    (
        "Un bénéfice par action très petit est arrondi au centime : l'écart peut n'être qu'un "
        "arrondi."
    ): ("Very small earnings per share are rounded to the cent: the gap may only be rounding."),
    "La trésorerie libre est négative depuis plusieurs exercices": (
        "Free cash flow has been negative for several years"
    ),
    (
        "La société dépense plus qu'elle n'encaisse. Elle devra sans doute puiser dans sa "
        "trésorerie, emprunter ou créer des actions si cela continue."
    ): (
        "The company spends more than it brings in. If this goes on, it will probably have to "
        "draw on its cash, borrow or issue shares."
    ),
    "Courant chez une jeune société ou pendant un grand chantier.": (
        "Common in a young company or during a large project."
    ),
    "La marge opérationnelle baisse depuis plusieurs trimestres": (
        "Operating margin has been falling for several quarters"
    ),
    (
        "Peut indiquer une dégradation durable plutôt qu'un accident. Requiert un examen des "
        "causes données par la société."
    ): (
        "May point to a lasting decline rather than an accident. Requires looking at the causes "
        "given by the company."
    ),
    "Le même trimestre exceptionnel de l'année d'avant peut servir de base trop haute.": (
        "One exceptional quarter the year before can make the base too high."
    ),
    # Ce qu'aucune donnée publique ne montre.
    "Ratio CET1": "CET1 ratio",
    (
        "Il est dans le rapport remis au régulateur. Moins d'une banque américaine sur trois "
        "l'étiquette aussi dans ses comptes."
    ): (
        "It is in the report given to the regulator. Fewer than one US bank in three also "
        "labels it in its accounts."
    ),
    "Marge nette d'intérêt": "Net interest margin",
    (
        "Il faudrait la moyenne des actifs qui portent intérêt, publiée sans étiquette. La "
        "marge d'intérêt sur l'actif entier s'en approche."
    ): (
        "It needs the average of interest-earning assets, published without a label. Net "
        "interest income on all assets comes close."
    ),
    "Ratio combiné": "Combined ratio",
    (
        "Il faudrait les frais d'acquisition et de gestion rapportés aux primes : chaque "
        "assureur les étiquette à sa façon."
    ): (
        "It needs acquisition and management costs relative to premiums: each insurer labels "
        "them its own way."
    ),
    "Ratio de solvabilité": "Solvency ratio",
    "Il est dans le rapport remis au régulateur, pas dans les comptes.": (
        "It is in the report given to the regulator, not in the accounts."
    ),
    "FFO, le bénéfice hors amortissement des immeubles": (
        "FFO, profit without property depreciation"
    ),
    (
        "Il faut retirer les gains sur les immeubles vendus et n'ajouter que l'amortissement "
        "des immeubles. Beaucoup de foncières n'étiquettent pas ces gains."
    ): (
        "Gains on buildings sold must be removed and only property depreciation added back. "
        "Many real estate companies do not label those gains."
    ),
    "AFFO, le FFO après travaux d'entretien": "AFFO, FFO after maintenance work",
    "Aucune définition commune : chaque foncière choisit la sienne.": (
        "No common definition: each real estate company chooses its own."
    ),
    "Actif net réévalué": "Net asset value",
    (
        "Aux États-Unis, les immeubles restent à leur prix d'achat : leur valeur d'aujourd'hui "
        "n'est pas publiée."
    ): (
        "In the United States, buildings stay at their purchase price: their value today is not "
        "published."
    ),
    "Taux d'occupation": "Occupancy rate",
    "Donné dans le texte des rapports, sans étiquette : aucun fichier public ne le range.": (
        "Given in the text of reports, without a label: no public file stores it."
    ),
    "Revenus récurrents": "Recurring revenue",
    "Ventes à magasins comparables": "Same-store sales",
    "Production": "Production",
    "Réserves prouvées": "Proven reserves",
    (
        "Publiées une fois par an, en barils et en mètres cubes, par région : aucun total "
        "commun à toutes les sociétés."
    ): (
        "Published once a year, in barrels and cubic metres, by region: no total is common to "
        "all companies."
    ),
    # Métiers.
    "banque": "bank",
    "assurance": "insurance",
    "crédit, bourse et gestion d'actifs": "credit, brokerage and asset management",
    "immobilier": "real estate",
    "technologie": "technology",
    "commerce": "retail",
    "industrie": "manufacturing",
    "énergie": "energy",
    "autre métier": "other business",
    "métier inconnu": "unknown business",
    # Pourquoi un indicateur manque.
    "Un chiffre nécessaire n'est pas dans les comptes publiés.": (
        "A necessary figure is not in the published accounts."
    ),
    "Un chiffre nécessaire a été trouvé, mais il est trop douteux.": (
        "A necessary figure was found, but it is too doubtful."
    ),
    "Les montants ne sont pas dans la même unité.": "The amounts are not in the same unit.",
    "Une partie est plus grande que le total qui devrait la contenir.": (
        "One part is larger than the total that should contain it."
    ),
    "Le taux d'impôt de la période est négatif ou dépasse 100 %.": (
        "The tax rate for the period is negative or above 100%."
    ),
    "Le diviseur est nul.": "The divisor is zero.",
    "Le diviseur est négatif : le résultat se lirait à l'envers.": (
        "The divisor is negative: the result would read backwards."
    ),
    "Le montant à diviser est nul ou négatif : le multiple se lirait à l'envers.": (
        "The amount to divide is zero or negative: the multiple would read backwards."
    ),
    "Le montant de départ est nul.": "The starting amount is zero.",
    "Une perte est devenue un gain : aucun pourcentage n'a de sens.": (
        "A loss became a gain: no percentage makes sense."
    ),
    "Un gain est devenu une perte : aucun pourcentage n'a de sens.": (
        "A gain became a loss: no percentage makes sense."
    ),
    "Montant négatif aux deux dates : aucun pourcentage n'a de sens.": (
        "Negative at both dates: no percentage makes sense."
    ),
    "Les deux périodes n'ont pas la même durée.": "The two periods do not have the same length.",
    "Le montant n'est pas fait des mêmes chiffres aux deux dates.": (
        "The amount is not made of the same figures at both dates."
    ),
    "L'exercice ne dure pas douze mois.": "The financial year does not last twelve months.",
    "Il faudrait une période plus ancienne.": "An older period would be needed.",
    "Cet indicateur n'a pas de sens pour le métier de cette société.": (
        "This indicator makes no sense for this company's business."
    ),
    "Aucun cours ne peut être rapproché de ces comptes.": (
        "No price can be compared with these accounts."
    ),
    "Le dernier cours est plus ancien que la sortie des comptes.": (
        "The last price is older than the release of the accounts."
    ),
    "Le cours et les comptes sont dans deux devises, sans taux de change du même moment.": (
        "The price and the accounts are in two currencies, with no exchange rate from the same "
        "time."
    ),
    "Le prix a changé d'échelle depuis la sortie des comptes : peut-être une division d'actions.": (
        "The price has changed scale since the accounts came out: perhaps a share split."
    ),
    "Ce titre est un certificat : le nombre d'actions qu'il représente n'est pas publié.": (
        "This security is a certificate: the number of shares it stands for is not published."
    ),
    (
        "Le nombre d'actions publié n'est pas confirmé par les autres chiffres des comptes, ou "
        "il a beaucoup changé pendant l'exercice."
    ): (
        "The published number of shares is not confirmed by the other figures in the accounts, "
        "or it changed a lot during the year."
    ),
    (
        "Ce montant par action dépasse le prix de l'action, et rien ne le confirme : c'est sans "
        "doute une erreur d'unité dans les comptes."
    ): (
        "This amount per share is above the share price and nothing confirms it: probably a "
        "unit error in the accounts."
    ),
    # Pourquoi un indicateur est approché.
    "La société a corrigé un de ces chiffres depuis sa première publication.": (
        "The company has corrected one of these figures since it was first published."
    ),
    "Un trimestre est obtenu par soustraction, sans pouvoir vérifier le calcul autrement.": (
        "One quarter is obtained by subtraction, with no other way to check it."
    ),
    "D'une date à l'autre, la société n'a pas utilisé les mêmes lignes ou les mêmes étiquettes.": (
        "From one date to the other, the company did not use the same lines or labels."
    ),
    "Une des deux périodes compte une semaine de plus.": (
        "One of the two periods has one more week."
    ),
    "Le montant de départ était presque nul : le pourcentage est énorme.": (
        "The starting amount was almost zero: the percentage is huge."
    ),
    "Bilan d'ouverture inconnu : la clôture remplace la moyenne.": (
        "Opening balance sheet unknown: the closing one replaces the average."
    ),
    "Les ventes publiées sont celles aux clients : les loyers encaissés n'y sont peut-être pas.": (
        "Published sales are those to customers: rents received may not be included."
    ),
    "Le résultat opérationnel dépasse les ventes : il contient sans doute un gain exceptionnel.": (
        "Operating profit is above sales: it probably contains a one-off gain."
    ),
    "Marge brute non publiée : ventes moins coût des ventes.": (
        "Gross margin not published: sales minus cost of sales."
    ),
    "Amortissements publiés sous une étiquette qui exclut en principe ceux de la production.": (
        "Depreciation published under a label that normally leaves out production."
    ),
    "Les amortissements comprennent des dépréciations exceptionnelles.": (
        "Depreciation includes one-off write-downs."
    ),
    "Il y a des actions préférentielles, mais ce qu'elles reçoivent n'est pas publié à part.": (
        "There are preferred shares, but what they receive is not published separately."
    ),
    (
        "Une partie du bénéfice va à d'autres titres que les actions ordinaires, mais leur part "
        "des capitaux propres n'est pas publiée : elle est peut-être comptée ici."
    ): (
        "Part of the profit goes to securities other than ordinary shares, but their share of "
        "equity is not published: it may be counted here."
    ),
    "La société ne sépare aucune part d'actionnaires minoritaires.": (
        "The company shows no share held by minority shareholders."
    ),
    "La part des minoritaires n'est pas comptée, faute de chiffre.": (
        "The minority share is not counted, for lack of a figure."
    ),
    "Aucun emprunt à court terme n'est publié : peut-être aucun.": (
        "No short-term borrowing is published: perhaps there is none."
    ),
    "Seule la dette à plus d'un an est publiée.": "Only debt due after one year is published.",
    "D'autres emprunts à moins d'un an existent, peut-être non comptés ici.": (
        "Other borrowings due within a year exist, perhaps not counted here."
    ),
    "La part à rembourser dans l'année est peut-être en plus de la dette longue publiée.": (
        "The part to repay within the year may come on top of the published long-term debt."
    ),
    "Les intérêts payés sont très élevés pour la dette publiée.": (
        "Interest paid is very high for the published debt."
    ),
    "Coûts financiers au sens large : ils comprennent sans doute plus que des intérêts.": (
        "Financial costs in a broad sense: they probably include more than interest."
    ),
    "La dette publiée comprend certains loyers.": "Published debt includes some leases.",
    "Les loyers à payer ne sont pas publiés.": "Leases to be paid are not published.",
    "Aucun placement à court terme n'est publié : peut-être aucun, peut-être rangé ailleurs.": (
        "No short-term investment is published: perhaps none, perhaps stored elsewhere."
    ),
    "Ses placements à court terme ne sont pas repérables dans ses comptes : elle a peut-être "
    "plus d'argent disponible, donc moins de dette nette.": (
        "Its short-term investments cannot be identified in its accounts: it may have more cash "
        "available, and so less net debt."
    ),
    "Les achats de logiciels et de brevets ne sont pas publiés.": (
        "Purchases of software and patents are not published."
    ),
    "Les intérêts payés sont rangés dans le financement : ce montant est avant intérêts.": (
        "Interest paid is classed under financing: this amount is before interest."
    ),
    "En IFRS, les loyers payés sont rangés dans le financement : ce montant est avant loyers.": (
        "Under IFRS, rents paid are classed under financing: this amount is before rents."
    ),
    "Le bénéfice comprend des activités vendues ou arrêtées.": (
        "Profit includes businesses sold or stopped."
    ),
    "Prix de référence publié par la SEC, pas un cours de clôture.": (
        "Reference price published by the SEC, not a closing price."
    ),
    "Le dernier cours connu date de plus d'une semaine.": (
        "The last known price is more than a week old."
    ),
    "Les comptes ont plus de quinze mois.": "The accounts are more than fifteen months old.",
    "Aucune source ne dit si les actions ont été divisées depuis la sortie des comptes.": (
        "No source says whether the shares have been split since the accounts came out."
    ),
    "Nombre d'actions moyen de la période, faute de celui du dernier jour.": (
        "Average number of shares over the period, as the last day's number is missing."
    ),
    (
        "La société a écrit son nombre d'actions en milliers ou en millions : son bénéfice par "
        "action le prouve."
    ): (
        "The company wrote its number of shares in thousands or millions: its earnings per "
        "share prove it."
    ),
    "Nombre d'actions déduit du bénéfice et du bénéfice par action.": (
        "Number of shares worked out from profit and earnings per share."
    ),
    "Sans les actions que la société devra peut-être créer.": (
        "Without the shares the company may have to create."
    ),
    "Dividende déduit de l'argent versé, actions préférentielles parfois comprises.": (
        "Dividend worked out from the cash paid, sometimes including preferred shares."
    ),
    "Aucun autre chiffre ne confirme ce montant par action.": (
        "No other figure confirms this amount per share."
    ),
    # Réserves sur la comparaison.
    "Moins de huit sociétés comparables : le milieu du groupe est fragile.": (
        "Fewer than eight comparable companies: the middle of the group is fragile."
    ),
    "Certaines sont plus de dix fois plus grandes ou plus petites, ou de taille inconnue.": (
        "Some are more than ten times larger or smaller, or of unknown size."
    ),
    (
        "Certaines suivent une autre norme comptable : les mêmes mots n'y couvrent pas toujours "
        "les mêmes montants."
    ): (
        "Some follow another accounting standard: the same words do not always cover the same "
        "amounts."
    ),
    (
        "Certaines publient dans une autre devise. Seuls des rapports sont comparés, jamais des "
        "montants."
    ): ("Some publish in another currency. Only ratios are compared, never amounts."),
    "Une partie des valeurs comparées est approchée.": (
        "Some of the values compared are approximate."
    ),
    # Ce que veut dire une hausse, puis une baisse.
    "Il reste plus d'argent de chaque vente une fois payé ce qui a été vendu.": (
        "More money is left from each sale once what was sold has been paid for."
    ),
    "Il reste moins d'argent de chaque vente une fois payé ce qui a été vendu.": (
        "Less money is left from each sale once what was sold has been paid for."
    ),
    "L'activité rapporte plus pour chaque euro vendu.": (
        "The business earns more for each euro sold."
    ),
    "L'activité rapporte moins pour chaque euro vendu.": (
        "The business earns less for each euro sold."
    ),
    "Il reste plus de bénéfice pour chaque euro vendu, tout payé.": (
        "More profit is left for each euro sold, once everything is paid."
    ),
    "Il reste moins de bénéfice pour chaque euro vendu, tout payé.": (
        "Less profit is left for each euro sold, once everything is paid."
    ),
    "La société tire plus de bénéfice de ce qu'elle possède.": (
        "The company draws more profit from what it owns."
    ),
    "La société tire moins de bénéfice de ce qu'elle possède.": (
        "The company draws less profit from what it owns."
    ),
    (
        "Chaque euro des actionnaires rapporte plus. Une hausse de la dette a le même effet : "
        "voir le multiplicateur de capitaux propres."
    ): (
        "Each euro of the shareholders earns more. More debt has the same effect: see financial "
        "leverage."
    ),
    "Chaque euro des actionnaires rapporte moins.": "Each euro of the shareholders earns less.",
    "L'argent placé dans l'activité, dette comprise, rapporte plus.": (
        "The money put into the business, debt included, earns more."
    ),
    "L'argent placé dans l'activité, dette comprise, rapporte moins.": (
        "The money put into the business, debt included, earns less."
    ),
    "La société vend plus pour chaque euro qu'elle possède.": (
        "The company sells more for each euro it owns."
    ),
    "La société vend moins pour chaque euro qu'elle possède.": (
        "The company sells less for each euro it owns."
    ),
    "Les ventes ont évolué plus favorablement que l'année d'avant.": (
        "Sales did better than the year before."
    ),
    "Les ventes ont évolué moins favorablement que l'année d'avant.": (
        "Sales did worse than the year before."
    ),
    "La société couvre mieux ce qu'elle doit payer dans l'année.": (
        "The company covers better what it must pay within the year."
    ),
    "La société couvre moins bien ce qu'elle doit payer dans l'année.": (
        "The company covers less well what it must pay within the year."
    ),
    "Une plus grande part de ce que possède la société est payée par des emprunts.": (
        "A larger share of what the company owns is paid for by borrowing."
    ),
    "Une plus petite part de ce que possède la société est payée par des emprunts.": (
        "A smaller share of what the company owns is paid for by borrowing."
    ),
    "Il faudrait plus d'années d'EBITDA pour rembourser la dette.": (
        "It would take more years of EBITDA to repay the debt."
    ),
    "Il faudrait moins d'années d'EBITDA pour rembourser la dette.": (
        "It would take fewer years of EBITDA to repay the debt."
    ),
    "L'activité paie plus facilement les intérêts.": "The business pays its interest more easily.",
    "L'activité paie moins facilement les intérêts.": "The business pays its interest less easily.",
    "Il reste plus d'argent encaissé pour chaque euro vendu, investissements payés.": (
        "More cash is left for each euro sold, once investments are paid."
    ),
    "Il reste moins d'argent encaissé pour chaque euro vendu, investissements payés.": (
        "Less cash is left for each euro sold, once investments are paid."
    ),
    "Une plus grande part du bénéfice s'est transformée en argent encaissé.": (
        "A larger share of profit turned into cash."
    ),
    "Une plus petite part du bénéfice s'est transformée en argent encaissé.": (
        "A smaller share of profit turned into cash."
    ),
    "La société investit une plus grande part de ses ventes.": (
        "The company invests a larger share of its sales."
    ),
    "La société investit une plus petite part de ses ventes.": (
        "The company invests a smaller share of its sales."
    ),
    # Montants des comptes.
    "ventes": "sales",
    "résultat opérationnel": "operating profit",
    "bénéfice total": "total profit",
    "bénéfice du groupe": "group profit",
    "bénéfice publié des actions ordinaires": "published profit of ordinary shares",
    "bénéfice par action": "earnings per share",
    "bénéfice dilué par action": "diluted earnings per share",
    "nombre moyen d'actions, dilué": "average number of shares, diluted",
    "trésorerie d'exploitation": "operating cash flow",
    "trésorerie d'investissement": "investing cash flow",
    "trésorerie de financement": "financing cash flow",
    "total de l'actif": "total assets",
    "total du passif": "total equity and liabilities",
    "capitaux propres totaux": "total equity",
    "capitaux propres du groupe": "group equity",
    "trésorerie": "cash",
    "carnet de commandes": "order backlog",
    "goodwill": "goodwill",
    "marge brute": "gross profit",
    "coût des ventes": "cost of sales",
    "recherche et développement": "research and development",
    "amortissements": "depreciation and amortisation",
    "charges d'intérêts": "interest expense",
    "résultat avant impôt": "profit before tax",
    "rachats de sociétés": "company acquisitions",
    "impôt sur les bénéfices": "income tax",
    "résultat des activités abandonnées": "result of discontinued businesses",
    "investissements publiés": "published investments",
    "investissements corporels": "investments in property and equipment",
    "investissements incorporels": "investments in intangibles",
    "investissements en logiciels": "investments in software",
    "intérêts payés rangés dans le financement": "interest paid classed under financing",
    "salaires payés en actions": "pay in shares",
    "dividendes versés": "dividends paid",
    "dividende par action": "dividend per share",
    "actif à moins d'un an": "assets due within one year",
    "dettes à moins d'un an": "debts due within one year",
    "total des dettes et provisions": "total debts and provisions",
    "placements à court terme": "short-term investments",
    "créances clients": "receivables",
    "stocks": "inventories",
    "actions préférentielles": "preferred shares",
    "nombre d'actions": "number of shares",
    "dette publiée": "published debt",
    "dette longue, part de l'année comprise": "long-term debt, including this year's part",
    "dette à plus d'un an": "debt due after one year",
    "dette à moins d'un an": "debt due within one year",
    "part de la dette longue due dans l'année": "part of long-term debt due within the year",
    "emprunts à court terme": "short-term borrowings",
    "autres emprunts à moins d'un an": "other borrowings due within one year",
    "loyers à payer": "leases to be paid",
    "loyers à payer à plus d'un an": "leases due after one year",
    "loyers à payer à moins d'un an": "leases due within one year",
    "intérêts reçus": "interest received",
    "revenu net d'intérêts": "net interest income",
    "autres revenus de la banque": "other bank income",
    "frais généraux de la banque": "bank overheads",
    "crédits accordés": "loans granted",
    "prêts dont les intérêts ne sont plus comptés": "loans no longer accruing interest",
    "dépôts des clients": "customer deposits",
    "loyers encaissés": "rents received",
    "primes acquises": "premiums earned",
    "sinistres": "claims",
    "EBITDA": "EBITDA",
    "bénéfice des actions ordinaires": "profit of ordinary shares",
    "bénéfice, minoritaires compris": "profit, minorities included",
    "résultat opérationnel après impôt": "operating profit after tax",
    "capitaux propres ordinaires": "ordinary equity",
    "capitaux propres, minoritaires compris": "equity, minorities included",
    "dette totale": "total debt",
    "dette de loyers": "lease debt",
    "dette, loyers compris": "debt, leases included",
    "dette nette": "net debt",
    "dette nette, loyers compris": "net debt, leases included",
    "capital investi": "invested capital",
    "investissements": "investments",
    "trésorerie libre": "free cash flow",
    "bénéfice non encaissé": "profit not received in cash",
    "trésorerie et placements à court terme": "cash and short-term investments",
    "actif vite disponible": "quickly available assets",
    "fonds de roulement": "working capital",
    "dette et capitaux propres": "debt and equity",
    "revenus bancaires": "banking income",
    "cours": "price",
    "taux de change": "exchange rate",
    "actions reçues pour une ancienne": "shares received for one old share",
    "nombre d'actions retenu": "number of shares used",
    "capitalisation": "market capitalisation",
    "part des minoritaires et des actions préférentielles": (
        "share of minorities and preferred shares"
    ),
    "valeur d'entreprise": "enterprise value",
    "bénéfice par action retenu": "earnings per share used",
    "dividende par action retenu": "dividend per share used",
    # Ce que la fiche n'est pas.
    (
        "Iris n'est pas un conseiller financier. Cette fiche décrit des comptes publiés : elle "
        "ne dit ni d'acheter, ni de vendre."
    ): (
        "Iris is not a financial adviser. This sheet describes published accounts: it says "
        "neither buy nor sell."
    ),
}
