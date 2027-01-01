"""Les mots du Finance Tracker : ceux de chaque code du module, d'un montant, d'un délai.

La fenêtre ne connaît pas les `StrEnum` du module : un test vérifie qu'aucun code n'est oublié ici.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from shared.i18n import long_date, month_and_year, tr
from shared.launcher import holdings_import
from shared.launcher.fund_cards import currency_name
from shared.launcher.holdings_form import typed_number
from shared.launcher.ideas_page import money, number

NAME = "Finance Tracker"
# Textes sources en français, à traduire avec `tr()`.
OVERVIEW, OPERATIONS, BUDGET = "Vue d'ensemble", "Opérations", "Budget"
DUES, ACCOUNTS = "Échéances", "Comptes"
# Titre de chaque onglet. Le premier s'ouvre d'abord.
TABS = (OVERVIEW, OPERATIONS, BUDGET, DUES, ACCOUNTS)

READING, LOCKED, EMPTY, READY = "reading", "locked", "empty", "ready"

INCOME, _INTERNAL, TO_SORT = "income", "internal", "to_sort"
CATEGORY_LABELS = {
    "groceries": "Courses",
    "housing": "Logement",
    "transport": "Transport",
    "outings": "Sorties et restaurants",
    "shopping": "Shopping",
    "subscriptions": "Abonnements",
    "health": "Santé",
    "education": "Études",
    "travel": "Voyages",
    "insurance": "Assurances",
    "taxes": "Impôts",
    "bank_fees": "Frais bancaires",
    "cash": "Retraits d'espèces",
    "transfers": "Virements à quelqu'un",
    "other": "Divers",
    INCOME: "Revenus",
    _INTERNAL: "Entre tes comptes",
    TO_SORT: "À classer",
}
# Celles qui peuvent avoir un budget, puis celles que la personne peut choisir.
SPENDING = tuple(code for code in CATEGORY_LABELS if code not in (INCOME, _INTERNAL, TO_SORT))
CHOICES = (*SPENDING, INCOME, _INTERNAL)

DAY, AMOUNT, DEBIT, CREDIT, DETAIL, IGNORED = (
    "day",
    "amount",
    "debit",
    "credit",
    "detail",
    "ignored",
)
ROLE_LABELS = {
    DAY: "Date",
    "other_day": "Autre date : achat ou débit",
    "label": "Description",
    DETAIL: "Suite de la description",
    AMOUNT: "Montant",
    DEBIT: "Argent sorti (débit)",
    CREDIT: "Argent entré (crédit)",
    "side": "Sens : débit ou crédit",
    "fee": "Frais en plus du montant",
    "status": "État : fait, en attente, annulé",
    "balance": "Solde du compte",
    "currency": "Devise",
    "account": "Nom ou numéro du compte",
    "reference": "Référence de la banque",
    IGNORED: "Ne sert pas",
}

NOTHING_FOUND = "nothing_found"
# Pourquoi un fichier ne donne rien. Une banque et un courtier ont les mêmes ennuis, sauf deux.
PROBLEM_TEXTS = {
    **holdings_import.PROBLEM_TEXTS,
    "too_long": (
        "Ce fichier est trop long pour être lu en entier, et une opération oubliée fausserait "
        "tout. Télécharge moins de mois à la fois."
    ),
    "protected": (
        "Ce fichier est protégé par un mot de passe. Ouvre-le, choisis « Imprimer », puis "
        "« Enregistrer au format PDF » : ce nouveau fichier n'en aura plus."
    ),
    "unreadable": (
        "Iris n'arrive pas à lire ce fichier : il est abîmé, ou c'est la photo d'un relevé en "
        "papier. Sur le site de ta banque, cherche « Télécharger » ou « Exporter », et prends un "
        "fichier tableau (Excel ou CSV)."
    ),
    NOTHING_FOUND: (
        "Iris n'a trouvé aucune opération dans ce fichier. Sur le site de ta banque, ouvre ton "
        "compte, cherche « Télécharger » ou « Exporter », et prends un fichier tableau (Excel ou "
        "CSV)."
    ),
}

NO_SIGN, ONLY_WORDS, MAYBE_BALANCE = "no_sign", "only_words", "balance"
# Ce qu'il faut vérifier sur une ligne, et pourquoi.
DOUBT_TEXTS = {
    "no_day": "Iris n'arrive pas à lire sa date : cette ligne ne peut pas être enregistrée.",
    "no_amount": "Iris n'arrive pas à lire son montant : cette ligne ne peut pas être enregistrée.",
    "two_readings": (
        "Ce montant se lit de deux façons : « 1,234 » vaut 1 234 dans un pays, et un peu plus de 1 "
        "dans un autre. Compare avec ton relevé."
    ),
    "fees": (
        "Des frais sont écrits à part pour cette ligne. Ils sont peut-être déjà comptés dans son "
        "montant : compare avec ton relevé."
    ),
    NO_SIGN: "Le relevé ne dit pas clairement si cet argent entre ou sort.",
    ONLY_WORDS: (
        "Iris a compris le sens de cet argent d'après les mots, sans solde pour le prouver."
    ),
    "no_currency": (
        "Ta banque ne dit pas dans quelle devise est ce montant. Active cette ligne seulement s'il "
        "est dans celle du compte."
    ),
    "later": "Sa date n'est pas encore arrivée : vérifie-la.",
    MAYBE_BALANCE: (
        "C'est peut-être un solde ou un total, et pas une opération. Compare avec ton relevé."
    ),
    "status": (
        "Iris ne connaît pas l'état que ta banque a écrit : vérifie que cette opération a bien eu "
        "lieu."
    ),
    "too_wide": (
        "Cette ligne a plus de cases que les autres : son montant est peut-être mal lu. Compare "
        "avec ton relevé."
    ),
    "repeated": (
        "Ta banque donne cette opération deux fois. Active celle-ci seulement s'il y en a vraiment "
        "eu deux."
    ),
    "gone": ("Ta banque ne donne plus cette opération : elle l'a sans doute annulée ou corrigée."),
}

# Une ligne lue est-elle déjà enregistrée ?
NEW, SAVED, MAYBE, CHANGED, REFUSED = "new", "saved", "maybe", "changed", "refused"
GONE = "gone"
# Ce que la personne doit en savoir, si elle n'est ni nouvelle ni déjà enregistrée.
KNOWN_TEXTS = {
    MAYBE: (
        "Une opération du même montant, à une date proche, est déjà enregistrée. Active celle-ci "
        "seulement si c'en est une autre."
    ),
    CHANGED: (
        "Cette opération est peut-être déjà enregistrée, avec un autre montant. Si tu actives "
        "celle-ci, elle s'ajoute, et l'ancienne reste. Si ta banque a seulement corrigé le "
        "montant, efface ensuite l'ancienne dans « Opérations »."
    ),
    REFUSED: "Tu as déjà écarté cette opération. Active-la si tu veux la garder cette fois.",
    "left_out": (
        "Tu as déjà écarté une opération pareille. Active celle-ci si elle manque dans tes "
        "opérations."
    ),
    GONE: "Désactive-la pour l'effacer d'Iris. Sinon elle reste, et Iris ne t'en reparlera plus.",
}

RIGHT, WRONG, IMPOSSIBLE = "right", "wrong", "impossible"
# Solde de départ + opérations = solde d'arrivée ?
CHECK_TEXTS = {
    RIGHT: "Le solde de départ et ces opérations donnent le solde d'arrivée, au centime près.",
    WRONG: (
        "C'est l'écart avec le solde écrit par ta banque : une ligne manque, ou se lit mal. "
        "Compare avec ton relevé."
    ),
    IMPOSSIBLE: (
        "Ce relevé ne donne pas à la fois son solde de départ et son solde d'arrivée. Compare "
        "toi-même ces totaux avec ceux de ta banque."
    ),
}

BANK_TITLE = "Connexion à ta banque"
BANK_AGREEMENT = (
    "Iris peut lire tes comptes sans relevé à importer. Il passe par Enable Banking, un service "
    "européen : tu donnes ton accord sur la page de ta banque, et ton mot de passe ne passe jamais "
    "par Iris. Enable Banking reçoit ton pays, le nom de ta banque et ta langue, et voit passer "
    "tes opérations. Iris relit tes comptes deux fois par jour. Il peut lire tes soldes et tes "
    "opérations, jamais payer. Il les garde sur ce PC, dans un fichier que seul Iris peut lire."
)
BANK_WITHDRAWAL = "Si tu retires ton accord, tes banques sont déconnectées."
# Pourquoi une banque n'a pas répondu.
BANK_PROBLEM_TEXTS = {
    "unreachable": (
        "Impossible de joindre le service. Vérifie ta connexion à Internet, puis réessaie."
    ),
    "service_down": (
        "Le service qui lit tes comptes n'a pas bien répondu. Réessaie un peu plus tard."
    ),
    "bank_down": "Ta banque ne répond pas pour l'instant. Réessaie dans quelques heures.",
    "silent_account": "Un de tes comptes n'a pas bien répondu cette fois-ci. Iris réessaiera.",
    "missing_account": "Ta banque n'a pas donné tous tes comptes cette fois-ci. Iris réessaiera.",
    "expired": "L'accord donné à ta banque est terminé.",
    "too_many": "Ta banque a reçu trop de demandes. Réessaie dans quelques heures.",
    "not_active": (
        "Ton application Enable Banking n'est pas activée, ou ce compte n'y est pas relié. Vérifie "
        "sur leur site."
    ),
    "key_refused": (
        "La clé de ce PC n'est plus acceptée. Enregistre la nouvelle, puis redémarre Iris."
    ),
    "return_address": (
        "Ton application Enable Banking n'a pas d'adresse de retour en « https:// ». Ajoutes-en "
        "une sur leur site."
    ),
    "period": (
        "Ta banque ne donne plus les jours les plus anciens. S'il manque des opérations, importe "
        "un relevé de cette période."
    ),
    "declined": "Tu as refusé l'accès, ou ta banque l'a annulé. Rien n'est connecté.",
    "wrong_address": (
        "Ce n'est pas la bonne adresse. Copie celle de la page qui ne s'affiche pas, en entier."
    ),
    "not_confirmed": (
        "Ta banque n'a pas confirmé l'accord, ou il a expiré. Recommence la connexion."
    ),
    "not_allowed": "Iris n'a pas ton accord pour passer par ce service.",
    "not_saved": "Ton PC n'a pas réussi à enregistrer. Réessaie dans un instant.",
    "maybe_open": (
        "La réponse s'est perdue en route. L'accès à la banque que tu connectais est peut-être "
        "ouvert quand même : pour le couper, retire ton accord sur son site."
    ),
    "not_closed": (
        "Iris n'a pas pu finir la déconnexion : il réessaiera tout seul. Pour ne pas attendre, "
        "retire aussi ton accord sur le site de ta banque."
    ),
    "no_key": (
        "Iris n'a plus la clé qu'il faut pour déconnecter tes banques. Retire aussi ton accord sur "
        "leur site."
    ),
    "unreadable": "Iris n'a pas compris la réponse. Réessaie plus tard, ou importe un relevé.",
}

# La déconnexion n'est pas finie : se dit aussi là où l'accord se donne et se retire.
BANK_NOT_CLOSED = ("not_closed", "no_key")
BANK_MAY_BE_OPEN, BANK_NO_KEY = BANK_PROBLEM_TEXTS["maybe_open"], BANK_PROBLEM_TEXTS["no_key"]

# Pourquoi un montant tapé est refusé.
NO_AMOUNT = "Écris un montant au-dessus de zéro, comme 250 ou 49,90."
TOO_FINE = (
    "Écris deux chiffres au plus après la virgule : « 1,234 » peut se lire 1 234, ou un peu plus "
    "de 1."
)

ONCE, YEARLY = "once", "yearly"
REPEAT_LABELS = {
    ONCE: "Une seule fois",
    "monthly": "Chaque mois",
    "quarterly": "Tous les 3 mois",
    YEARLY: "Chaque année",
}

# Proposées quand rien ne dit la devise : celles d'Europe d'abord.
CURRENCIES = (
    *("EUR", "GBP", "CHF", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF", "RON", "TRY"),
    *("USD", "CAD", "MAD", "DZD", "TND", "XOF", "XAF", "JPY", "CNY", "INR", "BRL", "AUD"),
)
_RARER_CURRENCIES = {
    "PLN": "Zloty",
    "CZK": "Couronne tchèque",
    "HUF": "Forint",
    "RON": "Leu roumain",
    "TRY": "Livre turque",
    "MAD": "Dirham marocain",
    "DZD": "Dinar algérien",
    "TND": "Dinar tunisien",
    "XOF": "Franc CFA d'Afrique de l'Ouest",
    "XAF": "Franc CFA d'Afrique centrale",
}


def category_name(code: str) -> str:
    """Nom d'une catégorie, dans la langue de la personne."""
    return tr(CATEGORY_LABELS[code])


def currency_text(code: str) -> str:
    """Nom d'une devise, ou ses trois lettres si elle est encore plus rare."""
    return tr(_RARER_CURRENCIES[code]) if code in _RARER_CURRENCIES else currency_name(code)


def currency_unit(code: str) -> str:
    """Comment une devise s'écrit à côté d'un montant : « € », ou ses trois lettres."""
    return money(0, code, 0).replace("0", "").strip()


def amount_text(amount: Decimal, currency: str, *, signed: bool = False) -> str:
    """Montant exact, avec sa devise si elle est connue.

    Args:
        amount: Le montant.
        currency: Ses trois lettres, vide si personne ne l'a encore dite.
        signed: Écrit aussi le signe d'une entrée d'argent.
    """
    # « 1,234 », ou un dinar tunisien : sans sa troisième décimale, ce serait un autre montant.
    value, decimals = float(amount), 2 if amount == round(amount, 2) else 3
    if not currency:
        return number(value, decimals, signed=signed)
    return money(value, currency, decimals, signed=signed)


def counted(count: int, one: str, many: str) -> str:
    """Un nombre et ce qu'il compte, accordés, comme « 3 000 opérations ».

    Args:
        count: Le nombre.
        one: Phrase pour un seul (texte source en français, avec `{n}`).
        many: Phrase pour plusieurs.
    """
    return tr(one if count == 1 else many).format(n=number(count, 0))


def month_title(month: date) -> str:
    """Mois en toutes lettres, avec une majuscule : « Décembre 2026 »."""
    name = month_and_year(month)
    return name[:1].upper() + name[1:]


def until_text(until: date | None, since: date | None = None) -> str:
    """Les jours que couvrent les chiffres d'un mois. Vide s'ils le couvrent en entier.

    Args:
        until: Dernier jour connu, `None` si c'est le dernier du mois.
        since: Premier jour connu, `None` si c'est le premier du mois.
    """
    if since is None:
        return tr("Chiffres jusqu'au {day}").format(day=long_date(until)) if until else ""
    if until is None:
        return tr("Chiffres à partir du {day}").format(day=long_date(since))
    return tr("Chiffres du {first} au {last}").format(first=long_date(since), last=long_date(until))


def missing_text(names: Sequence[str]) -> str:
    """Prévient qu'il manque un relevé de certains comptes. Vide s'il n'en manque aucun."""
    if not names:
        return ""
    return tr(
        "Il manque sans doute un relevé de ce mois pour : {names}. Ces chiffres sont donc "
        "incomplets."
    ).format(names=", ".join(names))


def over_text(excess: Decimal, currency: str) -> str:
    """De combien un budget est dépassé, en clair."""
    return tr("dépassé de {amount}").format(amount=amount_text(excess, currency))


def due_amount(amount: Decimal | None, currency: str, *, is_guessed: bool = False) -> str:
    """Montant d'un paiement attendu.

    Args:
        amount: Le montant, `None` s'il n'est pas connu.
        currency: Ses trois lettres.
        is_guessed: Vrai si Iris a repéré ce paiement : son montant change alors à chaque fois.
            Sinon, la personne a laissé la case vide.
    """
    if amount is not None:
        return amount_text(amount, currency)
    return tr("montant variable" if is_guessed else "montant non précisé")


def refused_amount_text(text: str) -> str:
    """Pourquoi un montant tapé est refusé.

    Args:
        text: Ce que la personne a tapé.
    """
    return tr(TOO_FINE if typed_number(text) else NO_AMOUNT)


def when_text(day: date, today: date) -> str:
    """Délai avant un paiement : « demain », « dans 3 jours », ou « attendu depuis 2 jours »."""
    days = (day - today).days
    if days < 0:
        return counted(-days, "attendu depuis hier", "attendu depuis {n} jours")
    return tr({0: "aujourd'hui", 1: "demain"}.get(days, "dans {n} jours")).format(n=days)
