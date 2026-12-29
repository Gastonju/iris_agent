"""Tout ce que la personne a donné au module : ce qui est gardé, chiffré, sur son PC."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum

from modules.finance_tracker.entities.bank_link import BankLink, BankToClose
from modules.finance_tracker.entities.bank_statement import Layout
from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.operation import Account, Operation


@dataclass(frozen=True)
class Correction:
    """Une catégorie apprise : elle vaut pour toutes les opérations du même marchand.

    « Revenus » ne vaut que pour l'argent reçu : un marchand peut en avoir une autre pour le reste.

    Attributes:
        merchant: Ce que leurs libellés ont en commun (voir `merchant_of`).
        category: La catégorie choisie.
    """

    merchant: str = field(repr=False)
    category: Category


@dataclass(frozen=True)
class Budget:
    """Ce que la personne veut dépenser au plus, chaque mois, dans une catégorie et une devise."""

    category: Category
    currency: str
    amount: Decimal = field(repr=False)


class Repeat(StrEnum):
    """Quand une échéance revient."""

    ONCE = "once"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


@dataclass(frozen=True)
class Due:
    """Une échéance entrée par la personne, comme un impôt.

    Attributes:
        key: Son numéro sur ce PC.
        name: Son nom.
        day: Première date.
        repeat: Quand elle revient.
        currency: Devise du montant.
        amount: Montant à payer, positif, `None` s'il n'est pas connu.
    """

    key: str
    name: str = field(repr=False)
    day: date
    repeat: Repeat
    currency: str
    amount: Decimal | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Ledger:
    """Le contenu du fichier chiffré.

    Attributes:
        accounts: Les comptes.
        operations: Leurs opérations, dans l'ordre où elles ont été ajoutées.
        corrections: Les catégories apprises.
        budgets: Une par catégorie et par devise, au plus.
        dues: Les échéances entrées à la main.
        hidden_dues: Prélèvements qu'Iris ne doit plus annoncer (voir `UpcomingDue.key`), ou
            marchands dont il ne doit plus en annoncer aucun.
        layouts: Dispositions des relevés déjà lus.
        links: Les banques connectées.
        to_close: Celles qui ne le sont plus, tant que le service ne l'a pas confirmé.
        refused: Opérations que la personne a effacées, ou pas voulu garder. La banque les redonne à
            chaque lecture, et le relevé suivant les contient parfois aussi : elles ne doivent pas
            revenir d'elles-mêmes.
    """

    accounts: tuple[Account, ...] = ()
    operations: tuple[Operation, ...] = ()
    corrections: tuple[Correction, ...] = ()
    budgets: tuple[Budget, ...] = ()
    dues: tuple[Due, ...] = ()
    hidden_dues: tuple[str, ...] = field(default=(), repr=False)
    layouts: tuple[Layout, ...] = ()
    links: tuple[BankLink, ...] = ()
    to_close: tuple[BankToClose, ...] = ()
    refused: tuple[Operation, ...] = field(default=(), repr=False)

    def account(self, key: str) -> Account | None:
        """Le compte de ce numéro.

        Args:
            key: Son numéro.
        """
        return next((account for account in self.accounts if account.key == key), None)
