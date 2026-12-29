"""Ce que le Finance Tracker et la fenêtre d'Iris s'échangent.

Les codes (catégories…) sont des textes : ceux des `StrEnum` du module, que la fenêtre ne connaît
pas. Montants et libellés ne s'écrivent jamais dans un journal : `repr=False` partout.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True)
class BankLine:
    """Une opération, prête à montrer.

    Attributes:
        key: Son numéro.
        day: Son jour.
        label: Libellé de la banque.
        amount: Montant, négatif quand l'argent sort.
        currency: Devise du compte.
        account: Nom du compte.
        category: Sa catégorie.
        is_chosen: Vrai si la personne a choisi cette catégorie, pour cette ligne ou ce marchand.
        alike: Nombre d'opérations du même marchand, celle-ci comprise. 1 si le libellé ne nomme
            personne : elle se classe alors seule.
    """

    key: str
    day: date
    label: str = field(repr=False)
    amount: Decimal = field(repr=False)
    currency: str
    account: str = field(repr=False)
    category: str
    is_chosen: bool
    alike: int


@dataclass(frozen=True)
class UnsortedMerchant:
    """Un marchand qu'Iris ne sait pas classer.

    Attributes:
        key: Numéro de sa dernière opération : la classer pour toutes classe les autres.
        label: Libellé de cette opération.
        count: Nombre d'opérations à classer.
        amount: Leur somme, avec son signe.
        currency: Devise.
    """

    key: str
    label: str = field(repr=False)
    count: int
    amount: Decimal = field(repr=False)
    currency: str


@dataclass(frozen=True)
class PartChoice:
    """Ce que la personne décide pour un compte du relevé.

    Attributes:
        account: Numéro du compte où l'enregistrer, vide pour en créer un.
        name: Nom du nouveau compte.
        currency: Sa devise.
        kept: Lignes à garder, désignées par leur rang dans le relevé, et leur montant : celui du
            relevé, ou son opposé si la personne a corrigé le sens.
    """

    account: str
    name: str = field(repr=False)
    currency: str
    kept: Mapping[int, Decimal] = field(repr=False)


@dataclass(frozen=True)
class ConnectedBank:
    """Une banque connectée, prête à montrer.

    Attributes:
        key: Numéro de la connexion.
        name: Nom de la banque.
        country: Son pays, en deux lettres.
        until: Jour où l'accord de la personne finit.
        read_at: Heure de la dernière lecture réussie, `None` avant.
        next_read: Heure où la banque acceptera la suivante, `None` si elle l'accepte déjà.
        new_accounts: Comptes qu'elle a donnés, et qu'il faut encore ranger dans Iris.
        to_check: Opérations à vérifier dans les autres comptes.
        problem: Pourquoi la dernière lecture a échoué, ou n'a pas tout donné. Vide sinon.
    """

    key: str = field(repr=False)
    name: str
    country: str
    until: date
    read_at: datetime | None
    next_read: datetime | None
    new_accounts: int
    to_check: int
    problem: str
