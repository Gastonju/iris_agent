"""Phrases françaises pour chaque chiffre, chaque métier, chaque raison et chaque réserve."""

from __future__ import annotations

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.company_accounts import Figure, Rejection
from modules.portfolio.entities.comparison import PeerCaveat
from modules.portfolio.entities.statement import Caveat, Measure, Quantity, Reason

QUANTITY_NAMES: dict[Quantity, str] = {
    Figure.REVENUE: "ventes",
    Figure.OPERATING_PROFIT: "résultat opérationnel",
    Figure.NET_INCOME: "bénéfice total",
    Figure.NET_INCOME_GROUP: "bénéfice du groupe",
    Figure.NET_INCOME_COMMON: "bénéfice publié des actions ordinaires",
    Figure.EPS_BASIC: "bénéfice par action",
    Figure.EPS_DILUTED: "bénéfice dilué par action",
    Figure.DILUTED_SHARES: "nombre moyen d'actions, dilué",
    Figure.OPERATING_CASH_FLOW: "trésorerie d'exploitation",
    Figure.INVESTING_CASH_FLOW: "trésorerie d'investissement",
    Figure.FINANCING_CASH_FLOW: "trésorerie de financement",
    Figure.ASSETS: "total de l'actif",
    Figure.EQUITY_AND_LIABILITIES: "total du passif",
    Figure.EQUITY: "capitaux propres totaux",
    Figure.EQUITY_GROUP: "capitaux propres du groupe",
    Figure.CASH: "trésorerie",
    Figure.ORDER_BACKLOG: "carnet de commandes",
    Figure.GOODWILL: "goodwill",
    Figure.GROSS_PROFIT: "marge brute",
    Figure.COST_OF_REVENUE: "coût des ventes",
    Figure.RESEARCH_DEVELOPMENT: "recherche et développement",
    Figure.DEPRECIATION_AMORTIZATION: "amortissements",
    Figure.INTEREST_EXPENSE: "charges d'intérêts",
    Figure.PRETAX_INCOME: "résultat avant impôt",
    Figure.ACQUISITIONS: "rachats de sociétés",
    Figure.INCOME_TAX: "impôt sur les bénéfices",
    Figure.DISCONTINUED_INCOME: "résultat des activités abandonnées",
    Figure.CAPEX: "investissements publiés",
    Figure.CAPEX_TANGIBLE: "investissements corporels",
    Figure.CAPEX_INTANGIBLE: "investissements incorporels",
    Figure.CAPEX_SOFTWARE: "investissements en logiciels",
    Figure.INTEREST_PAID_IN_FINANCING: "intérêts payés rangés dans le financement",
    Figure.STOCK_COMPENSATION: "salaires payés en actions",
    Figure.DIVIDENDS_PAID: "dividendes versés",
    Figure.DIVIDEND_PER_SHARE: "dividende par action",
    Figure.CURRENT_ASSETS: "actif à moins d'un an",
    Figure.CURRENT_LIABILITIES: "dettes à moins d'un an",
    Figure.LIABILITIES: "total des dettes et provisions",
    Figure.SHORT_TERM_INVESTMENTS: "placements à court terme",
    Figure.CASH_AND_INVESTMENTS: "trésorerie et placements réunis",
    Figure.LISTED_SHARES: "actions d'autres sociétés",
    Figure.RECEIVABLES: "créances clients",
    Figure.INVENTORY: "stocks",
    Figure.PREFERRED_EQUITY: "actions préférentielles",
    Figure.SHARES_OUTSTANDING: "nombre d'actions",
    Figure.DEBT: "dette publiée",
    Figure.LONG_TERM_DEBT: "dette longue, part de l'année comprise",
    Figure.NONCURRENT_DEBT: "dette à plus d'un an",
    Figure.CURRENT_DEBT: "dette à moins d'un an",
    Figure.CURRENT_PORTION_OF_DEBT: "part de la dette longue due dans l'année",
    Figure.SHORT_TERM_DEBT: "emprunts à court terme",
    Figure.OTHER_CURRENT_DEBT: "autres emprunts à moins d'un an",
    Figure.LEASES: "loyers à payer",
    Figure.NONCURRENT_LEASES: "loyers à payer à plus d'un an",
    Figure.CURRENT_LEASES: "loyers à payer à moins d'un an",
    Figure.INTEREST_REVENUE: "intérêts reçus",
    Figure.NET_INTEREST_INCOME: "revenu net d'intérêts",
    Figure.NONINTEREST_INCOME: "autres revenus de la banque",
    Figure.NONINTEREST_EXPENSE: "frais généraux de la banque",
    Figure.LOANS: "crédits accordés",
    Figure.NONACCRUAL_LOANS: "prêts dont les intérêts ne sont plus comptés",
    Figure.DEPOSITS: "dépôts des clients",
    Figure.LEASE_INCOME: "loyers encaissés",
    Figure.PREMIUMS_EARNED: "primes acquises",
    Figure.CLAIMS: "sinistres",
    Measure.EBITDA: "EBITDA",
    Measure.COMMON_INCOME: "bénéfice des actions ordinaires",
    Measure.TOTAL_INCOME: "bénéfice, minoritaires compris",
    Measure.AFTER_TAX_OPERATING_PROFIT: "résultat opérationnel après impôt",
    Measure.COMMON_EQUITY: "capitaux propres ordinaires",
    Measure.TOTAL_EQUITY: "capitaux propres, minoritaires compris",
    Measure.TOTAL_DEBT: "dette totale",
    Measure.LEASE_DEBT: "dette de loyers",
    Measure.DEBT_WITH_LEASES: "dette, loyers compris",
    Measure.NET_DEBT: "dette nette",
    Measure.NET_DEBT_WITH_LEASES: "dette nette, loyers compris",
    Measure.INVESTED_CAPITAL: "capital investi",
    Measure.CAPITAL_EXPENDITURE: "investissements",
    Measure.FREE_CASH_FLOW: "trésorerie libre",
    Measure.ACCRUALS: "bénéfice non encaissé",
    Measure.LIQUID_FUNDS: "trésorerie et placements à court terme",
    Measure.QUICK_ASSETS: "actif vite disponible",
    Measure.WORKING_CAPITAL: "fonds de roulement",
    Measure.CAPITAL: "dette et capitaux propres",
    Measure.BANKING_INCOME: "revenus bancaires",
    Measure.PRICE: "cours",
    Measure.EXCHANGE_RATE: "taux de change",
    Measure.SPLIT_RATIO: "actions reçues pour une ancienne",
    Measure.SHARE_COUNT: "nombre d'actions retenu",
    Measure.MARKET_CAP: "capitalisation",
    Measure.OTHER_CLAIMS: "part des minoritaires et des actions préférentielles",
    Measure.ENTERPRISE_VALUE: "valeur d'entreprise",
    Measure.EARNINGS_PER_SHARE: "bénéfice par action retenu",
    Measure.DIVIDENDS_PER_SHARE: "dividende par action retenu",
}

# Comment chaque montant est calculé, dans l'ordre où les réponses sont essayées.
CALCULATIONS: dict[Quantity, str] = {
    Figure.GROSS_PROFIT: (
        "Marge brute publiée ; sinon ventes − coût des ventes, si l'étiquette couvre tout ce qui a "
        "été vendu."
    ),
    Measure.EBITDA: "Résultat opérationnel + amortissements.",
    Measure.COMMON_INCOME: (
        "Bénéfice publié des actions ordinaires ; sinon bénéfice du groupe ; sinon bénéfice total, "
        "si aucun minoritaire n'est publié."
    ),
    Measure.TOTAL_INCOME: "Bénéfice total ; sinon bénéfice du groupe.",
    Measure.AFTER_TAX_OPERATING_PROFIT: (
        "Résultat opérationnel × (1 − impôt / résultat avant impôt). Une perte ne paie pas d'impôt."
    ),
    Measure.COMMON_EQUITY: (
        "Capitaux propres du groupe − actions préférentielles ; sinon capitaux propres totaux, si "
        "aucun minoritaire n'est publié."
    ),
    Measure.TOTAL_EQUITY: "Capitaux propres totaux ; sinon ceux du groupe.",
    Measure.TOTAL_DEBT: (
        "Dette publiée ; sinon dette à plus d'un an + dette à moins d'un an ; sinon dette à plus "
        "d'un an + part de l'année + emprunts à court terme ; sinon dette longue + emprunts à "
        "court terme ; sinon dette à plus d'un an. Jamais le total des dettes et provisions."
    ),
    Measure.LEASE_DEBT: "Loyers à payer ; sinon part à plus d'un an + part à moins d'un an.",
    Measure.DEBT_WITH_LEASES: "En IFRS, dette totale + dette de loyers. Sinon, dette totale.",
    Measure.LIQUID_FUNDS: (
        "Trésorerie + placements à court terme, s'ils sont publiés ; sinon trésorerie et "
        "placements réunis."
    ),
    Measure.NET_DEBT: "Dette totale − trésorerie et placements à court terme.",
    Measure.NET_DEBT_WITH_LEASES: (
        "Dette, loyers compris en IFRS − trésorerie et placements à court terme."
    ),
    Measure.INVESTED_CAPITAL: (
        "Capitaux propres, minoritaires compris + dette nette, loyers compris en IFRS."
    ),
    Measure.CAPITAL_EXPENDITURE: (
        "Investissements publiés ; sinon investissements corporels + incorporels + logiciels. "
        "Compté en positif, comme dans les rapports."
    ),
    Measure.FREE_CASH_FLOW: "Trésorerie d'exploitation − investissements.",
    Measure.ACCRUALS: "Bénéfice, minoritaires compris − trésorerie d'exploitation.",
    Measure.QUICK_ASSETS: "Trésorerie et placements à court terme + créances clients.",
    Measure.WORKING_CAPITAL: "Actif à moins d'un an − dettes à moins d'un an.",
    Measure.CAPITAL: "Dette totale + capitaux propres, minoritaires compris.",
    Measure.BANKING_INCOME: "Marge d'intérêt + autres revenus, avant les pertes sur les prêts.",
    Measure.PRICE: "Dernier cours connu, converti dans la devise des comptes si besoin.",
    Measure.EXCHANGE_RATE: "Taux fourni avec sa date et sa source, à une semaine près du cours.",
    Measure.SPLIT_RATIO: "Divisions et regroupements d'actions prouvés depuis la publication.",
    Measure.SHARE_COUNT: (
        "Actions à la clôture ; sinon moyenne diluée ; sinon bénéfice / bénéfice par action. Les "
        "deux premiers ne servent que si un autre de ces chiffres les confirme. Une moyenne ne "
        "sert pas si elle a changé de plus d'un quart depuis l'exercice d'avant."
    ),
    Measure.MARKET_CAP: "Cours × nombre d'actions retenu.",
    Measure.OTHER_CLAIMS: (
        "Actif − dettes − capitaux propres du groupe ; sinon capitaux propres totaux − ceux du "
        "groupe. Plus les actions préférentielles."
    ),
    Measure.ENTERPRISE_VALUE: (
        "Capitalisation + dette nette, loyers compris en IFRS + part des minoritaires et des "
        "actions préférentielles."
    ),
    Measure.EARNINGS_PER_SHARE: (
        "Bénéfice dilué par action publié ; sinon bénéfice des actions ordinaires / nombre "
        "d'actions retenu."
    ),
    Measure.DIVIDENDS_PER_SHARE: (
        "Dividende par action publié ; sinon dividendes versés / nombre d'actions retenu."
    ),
}

BUSINESS_NAMES = {
    BusinessType.BANK: "banque",
    BusinessType.INSURER: "assurance",
    BusinessType.FINANCE: "crédit, bourse et gestion d'actifs",
    BusinessType.REAL_ESTATE: "immobilier",
    BusinessType.TECHNOLOGY: "technologie",
    BusinessType.RETAIL: "commerce",
    BusinessType.MANUFACTURING: "industrie",
    BusinessType.ENERGY: "énergie",
    BusinessType.OTHER: "autre métier",
    BusinessType.UNKNOWN: "métier inconnu",
}

REASONS = {
    Reason.MISSING_FIGURE: "Un chiffre nécessaire n'est pas dans les comptes publiés.",
    Reason.REJECTED_FIGURE: "Un chiffre nécessaire a été trouvé, mais il est trop douteux.",
    Reason.MIXED_UNITS: "Les montants ne sont pas dans la même unité.",
    Reason.PARTS_ABOVE_TOTAL: "Une partie est plus grande que le total qui devrait la contenir.",
    Reason.TAX_RATE_UNUSABLE: "Le taux d'impôt de la période est négatif ou dépasse 100 %.",
    Reason.ZERO_DENOMINATOR: "Le diviseur est nul.",
    Reason.NEGATIVE_DENOMINATOR: "Le diviseur est négatif : le résultat se lirait à l'envers.",
    Reason.NEGATIVE_NUMERATOR: (
        "Le montant à diviser est nul ou négatif : le multiple se lirait à l'envers."
    ),
    Reason.ZERO_BASE: "Le montant de départ est nul.",
    Reason.LOSS_TO_PROFIT: "Une perte est devenue un gain : aucun pourcentage n'a de sens.",
    Reason.PROFIT_TO_LOSS: "Un gain est devenu une perte : aucun pourcentage n'a de sens.",
    Reason.STILL_LOSS: "Montant négatif aux deux dates : aucun pourcentage n'a de sens.",
    Reason.DIFFERENT_LENGTHS: "Les deux périodes n'ont pas la même durée.",
    Reason.DIFFERENT_CONTENTS: "Le montant n'est pas fait des mêmes chiffres aux deux dates.",
    Reason.IRREGULAR_YEAR: "L'exercice ne dure pas douze mois.",
    Reason.NO_EARLIER_PERIOD: "Il faudrait une période plus ancienne.",
    Reason.OTHER_BUSINESS: "Cet indicateur n'a pas de sens pour le métier de cette société.",
    Reason.NO_PRICE: "Aucun cours ne peut être rapproché de ces comptes.",
    Reason.PRICE_BEFORE_ACCOUNTS: "Le dernier cours est plus ancien que la sortie des comptes.",
    Reason.NO_EXCHANGE_RATE: (
        "Le cours et les comptes sont dans deux devises, sans taux de change du même moment."
    ),
    Reason.UNEXPLAINED_PRICE_JUMP: (
        "Le prix a changé d'échelle depuis la sortie des comptes : peut-être une division "
        "d'actions."
    ),
    Reason.UNKNOWN_SHARE_RATIO: (
        "Ce titre est un certificat : le nombre d'actions qu'il représente n'est pas publié."
    ),
    Reason.UNCONFIRMED_SHARE_COUNT: (
        "Le nombre d'actions publié n'est pas confirmé par les autres chiffres des comptes, ou il "
        "a beaucoup changé pendant l'exercice."
    ),
    Reason.UNCONFIRMED_PER_SHARE: (
        "Ce montant par action dépasse le prix de l'action, et rien ne le confirme : c'est sans "
        "doute une erreur d'unité dans les comptes."
    ),
}

# Pourquoi un chiffre trouvé dans les comptes n'est pas montré.
REJECTIONS = {
    Rejection.SELF_CONTRADICTED: "Le rapport donne deux valeurs différentes du même chiffre.",
    Rejection.BELOW_PART: "Ce total est plus petit qu'une de ses parties.",
    Rejection.YEAR_MISMATCH: "Les trimestres ne retombent pas sur l'exercice publié.",
    Rejection.SCOPE_CHANGED: "La société a changé de périmètre ou de méthode entre deux rapports.",
    Rejection.PARTS_MISMATCH: "Les trimestres publiés ne retombent pas sur leur cumul.",
    Rejection.UNLIKELY_SIZE: "Ce montant est bien trop grand à côté des autres trimestres.",
    Rejection.NEGATIVE_SALES: "Des ventes négatives n'existent pas.",
    Rejection.UNEXPECTED_SIGN: "Ce montant a le mauvais signe.",
}

CAVEATS = {
    Caveat.RESTATED: "La société a corrigé un de ces chiffres depuis sa première publication.",
    Caveat.SUBTRACTED: (
        "Un trimestre est obtenu par soustraction, sans pouvoir vérifier le calcul autrement."
    ),
    Caveat.OTHER_TAG: (
        "D'une date à l'autre, la société n'a pas utilisé les mêmes lignes ou les mêmes étiquettes."
    ),
    Caveat.EXTRA_WEEK: "Une des deux périodes compte une semaine de plus.",
    Caveat.TINY_BASE: "Le montant de départ était presque nul : le pourcentage est énorme.",
    Caveat.CLOSING_ONLY: "Bilan d'ouverture inconnu : la clôture remplace la moyenne.",
    Caveat.RENTS_OUTSIDE_SALES: (
        "Les ventes publiées sont celles aux clients : les loyers encaissés n'y sont peut-être pas."
    ),
    Caveat.PROFIT_ABOVE_SALES: (
        "Le résultat opérationnel dépasse les ventes : il contient sans doute un gain exceptionnel."
    ),
    Caveat.GROSS_FROM_COST: "Marge brute non publiée : ventes moins coût des ventes.",
    Caveat.PARTIAL_DEPRECIATION: (
        "Amortissements publiés sous une étiquette qui exclut en principe ceux de la production."
    ),
    Caveat.IMPAIRMENT_INCLUDED: "Les amortissements comprennent des dépréciations exceptionnelles.",
    Caveat.PREFERRED_DIVIDENDS_UNKNOWN: (
        "Il y a des actions préférentielles, mais ce qu'elles reçoivent n'est pas publié à part."
    ),
    Caveat.PREFERRED_NOT_SHOWN: (
        "Une partie du bénéfice va à d'autres titres que les actions ordinaires, mais leur part "
        "des capitaux propres n'est pas publiée : elle est peut-être comptée ici."
    ),
    Caveat.NO_MINORITY_SHOWN: "La société ne sépare aucune part d'actionnaires minoritaires.",
    Caveat.MINORITY_LEFT_OUT: "La part des minoritaires n'est pas comptée, faute de chiffre.",
    Caveat.SHORT_TERM_DEBT_NOT_SHOWN: "Aucun emprunt à court terme n'est publié : peut-être aucun.",
    Caveat.LONG_TERM_DEBT_ONLY: "Seule la dette à plus d'un an est publiée.",
    Caveat.SHORT_TERM_DEBT_LEFT_OUT: (
        "D'autres emprunts à moins d'un an existent, peut-être non comptés ici."
    ),
    Caveat.CURRENT_PORTION_UNCLEAR: (
        "La part à rembourser dans l'année est peut-être en plus de la dette longue publiée."
    ),
    Caveat.DEBT_LOOKS_INCOMPLETE: "Les intérêts payés sont très élevés pour la dette publiée.",
    Caveat.WIDER_INTEREST: (
        "Coûts financiers au sens large : ils comprennent sans doute plus que des intérêts."
    ),
    Caveat.LEASES_IN_DEBT: "La dette publiée comprend certains loyers.",
    Caveat.LEASES_NOT_SHOWN: "Les loyers à payer ne sont pas publiés.",
    Caveat.INVESTMENTS_NOT_SHOWN: (
        "Aucun placement à court terme n'est publié : peut-être aucun, peut-être rangé ailleurs."
    ),
    Caveat.INVESTMENTS_UNTAGGED: (
        "Ses placements à court terme ne sont pas repérables dans ses comptes : elle a peut-être "
        "plus d'argent disponible, donc moins de dette nette."
    ),
    Caveat.LISTED_SHARES_LEFT_OUT: (
        "Elle détient aussi des actions d'autres sociétés, qui ne sont pas comptées ici : elle a "
        "peut-être plus d'argent disponible, donc moins de dette nette."
    ),
    Caveat.INTANGIBLES_NOT_SHOWN: "Les achats de logiciels et de brevets ne sont pas publiés.",
    Caveat.INTEREST_OUTSIDE_OPERATIONS: (
        "Les intérêts payés sont rangés dans le financement : ce montant est avant intérêts."
    ),
    Caveat.RENTS_OUTSIDE_OPERATIONS: (
        "En IFRS, les loyers payés sont rangés dans le financement : ce montant est avant loyers."
    ),
    Caveat.DISCONTINUED_INCLUDED: "Le bénéfice comprend des activités vendues ou arrêtées.",
    Caveat.REFERENCE_PRICE: "Prix de référence publié par la SEC, pas un cours de clôture.",
    Caveat.OLD_PRICE: "Le dernier cours connu date de plus d'une semaine.",
    Caveat.OLD_ACCOUNTS: "Les comptes ont plus de quinze mois.",
    Caveat.SPLITS_NOT_CHECKED: (
        "Aucune source ne dit si les actions ont été divisées depuis la sortie des comptes."
    ),
    Caveat.AVERAGE_SHARES: "Nombre d'actions moyen de la période, faute de celui du dernier jour.",
    Caveat.SHARES_IN_THOUSANDS: (
        "La société a écrit son nombre d'actions en milliers ou en millions : son bénéfice par "
        "action le prouve."
    ),
    Caveat.SHARES_FROM_EPS: "Nombre d'actions déduit du bénéfice et du bénéfice par action.",
    Caveat.NOT_DILUTED: "Sans les actions que la société devra peut-être créer.",
    Caveat.DIVIDENDS_FROM_CASH: (
        "Dividende déduit de l'argent versé, actions préférentielles parfois comprises."
    ),
    Caveat.PER_SHARE_NOT_CONFIRMED: "Aucun autre chiffre ne confirme ce montant par action.",
}

PEER_CAVEATS = {
    PeerCaveat.SMALL_GROUP: "Moins de huit sociétés comparables : le milieu du groupe est fragile.",
    PeerCaveat.ANY_SIZE: (
        "Certaines sont plus de dix fois plus grandes ou plus petites, ou de taille inconnue."
    ),
    PeerCaveat.OTHER_STANDARD: (
        "Certaines suivent une autre norme comptable : les mêmes mots n'y couvrent pas toujours "
        "les mêmes montants."
    ),
    PeerCaveat.OTHER_CURRENCY: (
        "Certaines publient dans une autre devise. Seuls des rapports sont comparés, jamais des "
        "montants."
    ),
    PeerCaveat.ESTIMATED_VALUES: "Une partie des valeurs comparées est approchée.",
}

# Ce que veut dire une hausse, puis une baisse. Jamais pourquoi : les comptes ne le disent pas.
READINGS = {
    "gross_margin": (
        "Il reste plus d'argent de chaque vente une fois payé ce qui a été vendu.",
        "Il reste moins d'argent de chaque vente une fois payé ce qui a été vendu.",
    ),
    "operating_margin": (
        "L'activité rapporte plus pour chaque euro vendu.",
        "L'activité rapporte moins pour chaque euro vendu.",
    ),
    "net_margin": (
        "Il reste plus de bénéfice pour chaque euro vendu, tout payé.",
        "Il reste moins de bénéfice pour chaque euro vendu, tout payé.",
    ),
    "return_on_assets": (
        "La société tire plus de bénéfice de ce qu'elle possède.",
        "La société tire moins de bénéfice de ce qu'elle possède.",
    ),
    "return_on_equity": (
        "Chaque euro des actionnaires rapporte plus. Une hausse de la dette a le même effet : voir "
        "le multiplicateur de capitaux propres.",
        "Chaque euro des actionnaires rapporte moins.",
    ),
    "return_on_invested_capital": (
        "L'argent placé dans l'activité, dette comprise, rapporte plus.",
        "L'argent placé dans l'activité, dette comprise, rapporte moins.",
    ),
    "asset_turnover": (
        "La société vend plus pour chaque euro qu'elle possède.",
        "La société vend moins pour chaque euro qu'elle possède.",
    ),
    "revenue_growth": (
        "Les ventes ont évolué plus favorablement que l'année d'avant.",
        "Les ventes ont évolué moins favorablement que l'année d'avant.",
    ),
    "current_ratio": (
        "La société couvre mieux ce qu'elle doit payer dans l'année.",
        "La société couvre moins bien ce qu'elle doit payer dans l'année.",
    ),
    "debt_to_assets": (
        "Une plus grande part de ce que possède la société est payée par des emprunts.",
        "Une plus petite part de ce que possède la société est payée par des emprunts.",
    ),
    "net_debt_to_ebitda": (
        "Il faudrait plus d'années d'EBITDA pour rembourser la dette.",
        "Il faudrait moins d'années d'EBITDA pour rembourser la dette.",
    ),
    "interest_coverage": (
        "L'activité paie plus facilement les intérêts.",
        "L'activité paie moins facilement les intérêts.",
    ),
    "free_cash_flow_margin": (
        "Il reste plus d'argent encaissé pour chaque euro vendu, investissements payés.",
        "Il reste moins d'argent encaissé pour chaque euro vendu, investissements payés.",
    ),
    "cash_conversion": (
        "Une plus grande part du bénéfice s'est transformée en argent encaissé.",
        "Une plus petite part du bénéfice s'est transformée en argent encaissé.",
    ),
    "capex_intensity": (
        "La société investit une plus grande part de ses ventes.",
        "La société investit une plus petite part de ses ventes.",
    ),
}
