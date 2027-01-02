"""Ce que la personne change elle-même. Chaque fonction rend un nouveau livre, sans l'enregistrer.

Une demande impossible lève `ValueError` : rien n'est corrigé en silence.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal

from modules.finance_tracker.entities.category import CHOICES, SPENDING, Category
from modules.finance_tracker.entities.ledger import Budget, Correction, Due, Ledger
from modules.finance_tracker.entities.operation import Operation
from modules.finance_tracker.use_cases.name_merchant import merchant_of
from shared.clean_text import one_line
from shared.typed_json import require

LONGEST_NAME = 60
# Au-delà, c'est une faute de frappe : aucun compte de particulier n'y arrive.
_LARGEST_AMOUNT = Decimal(10) ** 12
_CURRENCY = re.compile(r"[A-Z]{3}")


def list_alike(ledger: Ledger, key: str, category: Category) -> frozenset[str]:
    """Liste les opérations qui prennent cette catégorie quand elle vaut pour tout le marchand.

    « Revenus » ne vaut que pour l'argent reçu. Une fois appris, il y reste quand la personne classe
    ce qu'elle dépense chez le même marchand.

    Args:
        ledger: Le livre.
        key: Numéro de l'opération choisie.
        category: Catégorie choisie.

    Returns:
        Leurs numéros. Aucun quand ce choix n'apprend rien, et ne vaut que pour elle : son libellé
        ne nomme personne, ou « Revenus » est choisi pour de l'argent qui sort.

    Raises:
        ValueError: L'opération n'existe pas.
    """
    chosen = _operation(ledger, key)
    merchant = _learning(chosen, category)
    if not merchant:
        return frozenset()
    is_apart = _is_income_apart(ledger, chosen, category)
    return frozenset(
        line.key
        for line in ledger.operations
        if merchant_of(line.label) == merchant
        and (not is_apart or (line.amount > 0) == (chosen.amount > 0))
    )


def choose_category(ledger: Ledger, key: str, category: Category, *, for_all: bool) -> Ledger:
    """Classe une opération, ou toutes celles du même marchand.

    Args:
        ledger: Le livre.
        key: Numéro de l'opération.
        category: Catégorie choisie.
        for_all: Vrai pour toutes celles du même marchand, passées (voir `list_alike`) et à venir.

    Raises:
        ValueError: L'opération n'existe pas, ou cette catégorie ne se choisit pas.
    """
    require(category in CHOICES, "catégorie impossible")
    chosen = _operation(ledger, key)
    merchant = _learning(chosen, category) if for_all else ""
    if not merchant:
        lines = tuple(
            replace(line, choice=category) if line is chosen else line for line in ledger.operations
        )
        return replace(ledger, operations=lines, corrections=_without_old_choice(ledger, chosen))
    alike = list_alike(ledger, key, category)
    lines = tuple(
        replace(line, choice=None) if line.choice is not None and line.key in alike else line
        for line in ledger.operations
    )
    is_apart = _is_income_apart(ledger, chosen, category)
    others = tuple(
        known
        for known in ledger.corrections
        if known.merchant != merchant
        or (is_apart and (known.category is Category.INCOME) != (category is Category.INCOME))
    )
    return replace(ledger, operations=lines, corrections=(*others, Correction(merchant, category)))


def accept_guesses(ledger: Ledger, guesses: Mapping[str, Category]) -> Ledger:
    """Retient d'un coup les catégories devinées, pour ces opérations-là seulement.

    Rien n'est appris du marchand : le forfait prélevé par Orange n'est pas un achat en boutique.

    Args:
        ledger: Le livre.
        guesses: Les catégories devinées, par numéro d'opération.
    """
    lines = tuple(
        replace(line, choice=guesses[line.key]) if line.key in guesses else line
        for line in ledger.operations
    )
    return replace(ledger, operations=lines)


def remove_operation(ledger: Ledger, key: str) -> Ledger:
    """Efface une opération. Le solde du compte, donné par la banque, ne change pas.

    Elle est retenue comme refusée : la banque, ou le relevé suivant, la redonnera.
    """
    removed = _operation(ledger, key)
    lines = tuple(line for line in ledger.operations if line is not removed)
    return replace(ledger, operations=lines, refused=(*ledger.refused, removed))


def set_budget(ledger: Ledger, category: Category, currency: str, amount: Decimal | None) -> Ledger:
    """Change le budget mensuel d'une catégorie, ou le retire si `amount` vaut `None`.

    Raises:
        ValueError: Le montant n'est pas positif, ou cette catégorie n'est pas une dépense.
    """
    require(category in SPENDING and is_currency(currency), "budget impossible")
    kept = tuple(
        known
        for known in ledger.budgets
        if (known.category, known.currency) != (category, currency)
    )
    if amount is None:
        return replace(ledger, budgets=kept)
    require(is_possible(amount) and amount > 0, "montant impossible")
    return replace(ledger, budgets=(*kept, Budget(category, currency, amount)))


def rename_account(ledger: Ledger, key: str, name: str) -> Ledger:
    """Change le nom d'un compte.

    Raises:
        ValueError: Le nom est vide, ou le compte n'existe pas.
    """
    name = one_line(name, LONGEST_NAME)
    require(bool(name) and ledger.account(key) is not None, "nom vide ou compte absent")
    accounts = tuple(
        replace(account, name=name) if account.key == key else account
        for account in ledger.accounts
    )
    return replace(ledger, accounts=accounts)


def remove_account(ledger: Ledger, key: str) -> Ledger:
    """Efface un compte et toutes ses opérations.

    Une banque connectée ne le redonnera pas avant un nouvel accord.
    """
    removed = ledger.account(key)
    if removed is None:
        raise ValueError("compte absent")
    left_out = ((removed.bank_id, removed.currency),) if removed.bank_id else ()
    links = tuple(
        replace(
            link,
            accounts=tuple(known for known in link.accounts if known != key),
            skipped=(*link.skipped, *left_out),
            shown=tuple(line for line in link.shown if line.account != key),
        )
        for link in ledger.links
    )
    return replace(
        ledger,
        accounts=tuple(account for account in ledger.accounts if account is not removed),
        operations=tuple(line for line in ledger.operations if line.account != key),
        refused=tuple(line for line in ledger.refused if line.account != key),
        links=links,
    )


def save_due(ledger: Ledger, due: Due, replacing: str = "") -> Ledger:
    """Ajoute une échéance, ou en remplace une.

    Args:
        ledger: Le livre.
        due: L'échéance. Son nom est nettoyé et coupé s'il est trop long.
        replacing: Numéro de celle à remplacer, vide pour en ajouter une.

    Raises:
        ValueError: Le nom est vide, le montant n'est pas positif, ou celle à remplacer n'existe
            pas.
    """
    due = replace(due, name=one_line(due.name, LONGEST_NAME))
    require(bool(due.name) and is_currency(due.currency), "nom ou devise impossible")
    is_right = due.amount is None or (is_possible(due.amount) and due.amount > 0)
    require(is_right, "montant impossible")
    if not replacing:
        return replace(ledger, dues=(*ledger.dues, due))
    require(any(known.key == replacing for known in ledger.dues), "échéance absente")
    dues = tuple(due if known.key == replacing else known for known in ledger.dues)
    return replace(ledger, dues=dues)


def remove_due(ledger: Ledger, key: str) -> Ledger:
    """Retire une échéance entrée à la main."""
    dues = tuple(due for due in ledger.dues if due.key != key)
    require(len(dues) < len(ledger.dues), "échéance absente")
    return replace(ledger, dues=dues)


def hide_due(ledger: Ledger, key: str) -> Ledger:
    """N'annonce plus un prélèvement repéré dans les opérations passées."""
    require(bool(key), "prélèvement vide")
    if key in ledger.hidden_dues:
        return ledger
    return replace(ledger, hidden_dues=(*ledger.hidden_dues, key))


def show_due(ledger: Ledger, key: str) -> Ledger:
    """Annonce à nouveau un prélèvement caché par `hide_due`."""
    require(key in ledger.hidden_dues, "prélèvement absent")
    hidden = tuple(known for known in ledger.hidden_dues if known != key)
    return replace(ledger, hidden_dues=hidden)


def is_possible(amount: Decimal) -> bool:
    """Vrai pour un vrai montant : ni infini, ni absurde."""
    return amount.is_finite() and abs(amount) < _LARGEST_AMOUNT


def is_currency(text: str) -> bool:
    """Vrai pour un code en trois lettres, comme « EUR »."""
    return _CURRENCY.fullmatch(text) is not None


def _operation(ledger: Ledger, key: str) -> Operation:
    found = next((line for line in ledger.operations if line.key == key), None)
    if found is None:
        raise ValueError("opération absente")
    return found


def _learning(chosen: Operation, category: Category) -> str:
    """Le marchand qui retient cette catégorie, vide si elle ne vaut que pour cette opération."""
    # De l'argent rendu à un employeur est un revenu en moins, et n'apprend rien de lui.
    is_income_paid = category is Category.INCOME and chosen.amount <= 0
    return "" if is_income_paid else merchant_of(chosen.label)


def _without_old_choice(ledger: Ledger, chosen: Operation) -> tuple[Correction, ...]:
    """Ce qu'Iris a appris, sauf de ce marchand si plus aucune autre opération ne le suit.

    La personne vient de changer d'avis : la suivante reprendrait sinon le choix abandonné.
    """
    merchant = merchant_of(chosen.label)
    is_followed = any(
        line is not chosen and line.choice is None and merchant_of(line.label) == merchant
        for line in ledger.operations
    )
    if is_followed:
        return ledger.corrections
    return tuple(known for known in ledger.corrections if known.merchant != merchant)


def _is_income_apart(ledger: Ledger, chosen: Operation, category: Category) -> bool:
    """Vrai si ce choix laisse à part ce que le marchand paie, ou ce qu'il reçoit."""
    if category is Category.INCOME:
        return True
    income = Correction(merchant_of(chosen.label), Category.INCOME)
    return chosen.amount <= 0 and income in ledger.corrections
