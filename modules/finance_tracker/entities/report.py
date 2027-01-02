"""Ce qui est montré : un mois, une année, et ce qui est à payer bientôt."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from modules.finance_tracker.entities.category import Category


@dataclass(frozen=True)
class CategoryTotal:
    """Une catégorie, pendant un mois.

    Attributes:
        category: Laquelle, « À classer » comprise.
        spent: Argent sorti, remboursements déduits. Négatif si l'on a reçu plus que payé.
        budget: Budget du mois, `None` sans budget.
    """

    category: Category
    spent: Decimal = field(repr=False)
    budget: Decimal | None = field(default=None, repr=False)

    @property
    def excess(self) -> Decimal:
        """De combien le budget est dépassé, zéro s'il ne l'est pas."""
        over = Decimal(0) if self.budget is None else self.spent - self.budget
        return max(over, Decimal(0))


@dataclass(frozen=True)
class MonthReport:
    """Un mois, dans une devise. `income - spent` est toujours la somme de ses opérations.

    Attributes:
        month: Premier jour du mois.
        currency: Devise.
        income: Argent reçu, ce qui n'est pas classé compris.
        spent: Argent sorti, remboursements déduits : la somme de `totals`.
        totals: Une par catégorie de dépense qui a une opération ou un budget, de la plus grande à
            la plus petite.
        unsorted: Nombre d'opérations à classer.
        since: Premier jour connu, si Iris ne sait rien de ce qui précède. `None` sinon.
        until: Dernier jour connu : le mois n'est pas fini, ou le relevé d'un compte s'arrête avant
            sa fin. `None` sinon.
        missing: Noms des comptes dont il manque sans doute un relevé.
    """

    month: date
    currency: str
    income: Decimal = field(repr=False)
    spent: Decimal = field(repr=False)
    totals: tuple[CategoryTotal, ...]
    unsorted: int
    since: date | None = None
    until: date | None = None
    missing: tuple[str, ...] = field(default=(), repr=False)

    @property
    def is_complete(self) -> bool:
        """Vrai si rien ne manque : ce mois peut se comparer à un autre."""
        return self.since is None and self.until is None and not self.missing


@dataclass(frozen=True)
class MonthTotal:
    """Un mois dans l'historique. Ses champs disent la même chose que ceux de `MonthReport`."""

    month: date
    income: Decimal = field(repr=False)
    spent: Decimal = field(repr=False)
    is_complete: bool
    totals: tuple[CategoryTotal, ...]


@dataclass(frozen=True)
class SilentAccount:
    """Un compte dont Iris n'annonce plus les prélèvements : il en est sans nouvelles.

    Attributes:
        name: Son nom.
        last: Son dernier jour connu.
    """

    name: str = field(repr=False)
    last: date


@dataclass(frozen=True)
class UpcomingDue:
    """Un paiement attendu.

    Attributes:
        key: Numéro de l'échéance entrée par la personne, ou « marchand|jour du mois|compte » du
            prélèvement repéré.
        name: Son nom.
        day: Jour attendu. Prévu un samedi, un paiement passe le lundi : ce jour peut donc être
            passé, de quatre jours au plus.
        amount: Montant attendu, positif, `None` s'il n'est pas connu.
        currency: Sa devise.
        is_guessed: Vrai si Iris l'a repéré dans les opérations passées.
        seen: Combien de fois de suite ce prélèvement a été vu, 0 pour une échéance entrée à la
            main.
    """

    key: str = field(repr=False)
    name: str = field(repr=False)
    day: date
    amount: Decimal | None = field(repr=False)
    currency: str
    is_guessed: bool
    seen: int = 0
