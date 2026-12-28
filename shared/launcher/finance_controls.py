"""Ce que la fenêtre d'Iris peut lire et changer du Finance Tracker.

Les codes (catégories, rôles d'une colonne, problèmes…) sont des textes : ceux des `StrEnum` du
module, que la fenêtre ne connaît pas.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from shared.launcher.module_screen import ModuleControls


class AccountItem(Protocol):
    """Un compte."""

    @property
    def key(self) -> str:
        """Son numéro sur ce PC."""
        ...

    @property
    def name(self) -> str:
        """Nom choisi par la personne."""
        ...

    @property
    def currency(self) -> str:
        """Sa devise."""
        ...

    @property
    def balance(self) -> Decimal | None:
        """Dernier solde lu, `None` si aucun relevé ne le dit."""
        ...

    @property
    def balance_day(self) -> date | None:
        """Jour de ce solde."""
        ...


@dataclass(frozen=True)
class OperationItem:
    """Une opération, prête à montrer.

    Attributes:
        key: Son numéro.
        day: Son jour.
        label: Libellé de la banque.
        amount: Montant, négatif quand l'argent sort.
        currency: Devise du compte.
        account: Nom du compte.
        category: Sa catégorie, parmi `finance_words.CATEGORY_LABELS`.
        is_chosen: Vrai si la personne a choisi cette catégorie, pour cette ligne ou ce marchand.
        alike: Nombre d'opérations du même marchand, celle-ci comprise.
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
class UnsortedItem:
    """Un marchand qu'Iris ne sait pas classer.

    Attributes:
        key: Numéro d'une de ses opérations : la classer classe toutes les autres.
        label: Son libellé.
        count: Nombre d'opérations.
        amount: Leur somme.
        currency: Devise.
    """

    key: str
    label: str = field(repr=False)
    count: int
    amount: Decimal = field(repr=False)
    currency: str


class CategoryTotalItem(Protocol):
    """Une catégorie de dépense, pendant un mois."""

    @property
    def category(self) -> str:
        """Laquelle, « À classer » comprise."""
        ...

    @property
    def spent(self) -> Decimal:
        """Argent sorti, remboursements déduits. Négatif si l'on a reçu plus que payé."""
        ...

    @property
    def budget(self) -> Decimal | None:
        """Budget du mois, `None` sans budget."""
        ...

    @property
    def excess(self) -> Decimal:
        """De combien le budget est dépassé, zéro s'il ne l'est pas."""
        ...


class MonthReportItem(Protocol):
    """Un mois, dans une devise. `income - spent` est la somme de ses opérations."""

    @property
    def month(self) -> date:
        """Premier jour du mois."""
        ...

    @property
    def currency(self) -> str:
        """Devise."""
        ...

    @property
    def income(self) -> Decimal:
        """Argent reçu."""
        ...

    @property
    def spent(self) -> Decimal:
        """Argent sorti, remboursements déduits : la somme de `totals`."""
        ...

    @property
    def totals(self) -> Sequence[CategoryTotalItem]:
        """Une par catégorie qui a une opération ou un budget, la plus grande en premier."""
        ...

    @property
    def unsorted(self) -> int:
        """Nombre d'opérations à classer."""
        ...

    @property
    def is_complete(self) -> bool:
        """Faux si le mois n'est pas fini, ou si le relevé d'un compte s'arrête avant."""
        ...


class MonthTotalItem(Protocol):
    """Un mois, en deux chiffres."""

    @property
    def month(self) -> date:
        """Premier jour du mois."""
        ...

    @property
    def income(self) -> Decimal:
        """Argent reçu."""
        ...

    @property
    def spent(self) -> Decimal:
        """Argent sorti."""
        ...


class DueItem(Protocol):
    """Une échéance entrée par la personne."""

    @property
    def key(self) -> str:
        """Son numéro."""
        ...

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def day(self) -> date:
        """Première date."""
        ...

    @property
    def repeat(self) -> str:
        """« once », « monthly », « quarterly » ou « yearly »."""
        ...

    @property
    def currency(self) -> str:
        """Devise du montant."""
        ...

    @property
    def amount(self) -> Decimal | None:
        """Montant à payer, `None` s'il n'est pas connu."""
        ...


class UpcomingDueItem(Protocol):
    """Un paiement attendu."""

    @property
    def key(self) -> str:
        """Numéro de l'échéance, ou marchand du prélèvement repéré."""
        ...

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def day(self) -> date:
        """Jour attendu."""
        ...

    @property
    def amount(self) -> Decimal | None:
        """Montant attendu, `None` s'il n'est pas connu."""
        ...

    @property
    def currency(self) -> str:
        """Sa devise."""
        ...

    @property
    def is_guessed(self) -> bool:
        """Vrai si Iris l'a repéré dans les opérations passées."""
        ...

    @property
    def seen(self) -> int:
        """Combien de fois ce prélèvement a été vu, 0 pour une échéance entrée à la main."""
        ...


class ColumnItem(Protocol):
    """Une colonne du relevé."""

    @property
    def title(self) -> str:
        """Son intitulé, vide s'il n'y en a pas."""
        ...

    @property
    def samples(self) -> Sequence[str]:
        """Ses premières cellules remplies."""
        ...

    @property
    def role(self) -> str:
        """Son rôle, parmi `finance_words.ROLE_LABELS`."""
        ...


class FoundOperationItem(Protocol):
    """Une opération lue dans un relevé."""

    @property
    def day(self) -> date | None:
        """Son jour, `None` s'il est illisible."""
        ...

    @property
    def label(self) -> str:
        """Son libellé."""
        ...

    @property
    def amount(self) -> Decimal | None:
        """Son montant, négatif quand l'argent sort, `None` s'il est illisible."""
        ...

    @property
    def doubts(self) -> Sequence[str]:
        """Ce qui empêche d'en être sûr, parmi `finance_words.DOUBT_TEXTS`."""
        ...

    @property
    def is_complete(self) -> bool:
        """Vrai si elle peut être gardée."""
        ...


class StatementPartItem(Protocol):
    """Les opérations d'un seul compte, dans une seule devise."""

    @property
    def name(self) -> str:
        """Nom ou numéro du compte écrit dans le relevé, vide s'il n'y est pas."""
        ...

    @property
    def currency(self) -> str | None:
        """Devise, `None` si le relevé ne la dit pas : il faut la demander."""
        ...

    @property
    def operations(self) -> Sequence[FoundOperationItem]:
        """Les opérations, de la plus ancienne à la plus récente."""
        ...

    @property
    def check(self) -> str:
        """« right », « wrong » ou « impossible » : solde de départ + opérations = arrivée ?"""
        ...

    @property
    def gap(self) -> Decimal | None:
        """De combien le contrôle est faux."""
        ...

    @property
    def closing(self) -> Decimal | None:
        """Solde après la dernière opération."""
        ...


class BankStatementItem(Protocol):
    """Un relevé lu, pas encore enregistré."""

    @property
    def columns(self) -> Sequence[ColumnItem]:
        """Ses colonnes, vides pour un PDF."""
        ...

    @property
    def parts(self) -> Sequence[StatementPartItem]:
        """Une par compte. Vide si Iris n'a pas compris les colonnes : la personne les choisit."""
        ...

    @property
    def asks_day_order(self) -> bool:
        """Rien ne dit si « 03/04 » est le 3 avril ou le 4 mars : il faut demander."""
        ...


@dataclass(frozen=True)
class PartChoice:
    """Ce que la personne décide pour un compte du relevé.

    Attributes:
        account: Numéro du compte où l'enregistrer, vide pour en créer un.
        name: Nom du nouveau compte.
        currency: Sa devise.
        kept: Lignes à garder, désignées par leur rang dans `operations`, et leur montant : celui du
            relevé, ou son opposé si la personne a corrigé le sens.
    """

    account: str
    name: str = field(repr=False)
    currency: str
    kept: Mapping[int, Decimal] = field(repr=False)


class FinanceControls(ModuleControls, Protocol):
    """Le module Finance Tracker."""

    changed: Any
    """Signal Qt : quelque chose a changé, l'écran se met à jour."""

    # ─── Ce qu'il sait ────────────────────────────────────────────────────────

    @property
    def state(self) -> str:
        """« reading », « locked » (coffre fermé), « empty » ou « ready »."""
        ...

    @property
    def today(self) -> date:
        """Date du jour."""
        ...

    @property
    def currencies(self) -> Sequence[str]:
        """Devises des comptes, la plus utilisée en premier."""
        ...

    @property
    def chosen_currency(self) -> str:
        """Celle qui est montrée, vide sans compte."""
        ...

    def choose_currency(self, currency: str) -> None:
        """Montre une autre devise."""
        ...

    @property
    def accounts(self) -> Sequence[AccountItem]:
        """Tous les comptes."""
        ...

    @property
    def months(self) -> Sequence[date]:
        """Premier jour de chaque mois, du premier au dernier qui a une opération, sans trou."""
        ...

    def report(self, month: date) -> MonthReportItem:
        """Un mois, dans la devise montrée.

        Args:
            month: Son premier jour.
        """
        ...

    def history(self, until: date) -> Sequence[MonthTotalItem]:
        """Les douze mois jusqu'à celui-ci, sans ceux d'avant la première opération.

        Args:
            until: Premier jour du dernier mois.
        """
        ...

    def operations(
        self, *, month: date | None = None, category: str = "", account: str = "", text: str = ""
    ) -> Sequence[OperationItem]:
        """Opérations dans la devise montrée, de la plus récente à la plus ancienne.

        Args:
            month: Premier jour du mois, tous par défaut.
            category: Une seule catégorie, toutes par défaut.
            account: Numéro d'un seul compte, tous par défaut.
            text: Morceau du libellé, sans tenir compte des accents ni des majuscules.
        """
        ...

    @property
    def unsorted(self) -> Sequence[UnsortedItem]:
        """Marchands à classer, ceux qui pèsent le plus en premier."""
        ...

    # ─── Ce qu'on y change : faux si le PC a refusé, et rien n'a changé ───────

    def choose_category(self, key: str, category: str, *, for_all: bool) -> bool:
        """Classe une opération.

        Args:
            key: Son numéro.
            category: Catégorie choisie.
            for_all: Vrai pour toutes celles du même marchand, passées et à venir.
        """
        ...

    def set_budget(self, category: str, amount: Decimal | None) -> bool:
        """Change le budget mensuel d'une catégorie, dans la devise montrée.

        Args:
            category: Laquelle.
            amount: Montant positif, `None` pour ne plus en avoir.
        """
        ...

    def rename_account(self, key: str, name: str) -> bool:
        """Change le nom d'un compte."""
        ...

    def remove_account(self, key: str) -> bool:
        """Efface un compte et toutes ses opérations."""
        ...

    def start_over(self) -> bool:
        """Repart de zéro. L'ancien fichier est mis de côté, pas effacé."""
        ...

    # ─── Les échéances ────────────────────────────────────────────────────────

    @property
    def upcoming(self) -> Sequence[UpcomingDueItem]:
        """Paiements attendus dans les 60 jours, du plus proche au plus lointain."""
        ...

    @property
    def dues(self) -> Sequence[DueItem]:
        """Échéances entrées par la personne."""
        ...

    def save_due(
        self,
        name: str,
        day: date,
        repeat: str,
        amount: Decimal | None,
        currency: str,
        replacing: str = "",
    ) -> bool:
        """Ajoute une échéance, ou en remplace une.

        Args:
            name: Son nom.
            day: Première date.
            repeat: Quand elle revient.
            amount: Montant positif, `None` s'il n'est pas connu.
            currency: Sa devise.
            replacing: Numéro de celle à remplacer, vide pour en ajouter une.
        """
        ...

    def remove_due(self, key: str) -> bool:
        """Retire une échéance entrée à la main."""
        ...

    def hide_due(self, key: str) -> bool:
        """N'annonce plus un prélèvement repéré par Iris."""
        ...

    # ─── Le relevé ────────────────────────────────────────────────────────────

    @property
    def is_reading_file(self) -> bool:
        """Un relevé est en train d'être lu."""
        ...

    @property
    def statement(self) -> BankStatementItem | None:
        """Le relevé lu, à vérifier."""
        ...

    @property
    def file_problem(self) -> str | None:
        """Pourquoi le dernier fichier n'a rien donné, parmi `finance_words.PROBLEM_TEXTS`."""
        ...

    def read_file(self, path: Path) -> None:
        """Lit un relevé, sans rien enregistrer."""
        ...

    def choose_columns(self, roles: Sequence[str]) -> None:
        """Relit le même relevé avec le rôle de chaque colonne choisi par la personne."""
        ...

    def choose_day_order(self, month_first: bool) -> None:
        """Relit le même relevé, une fois l'ordre du jour et du mois connu."""
        ...

    def usual_account(self, part: int) -> str:
        """Compte où ce relevé va d'habitude, vide si Iris n'en sait rien.

        Args:
            part: Rang de ce compte dans le relevé.
        """
        ...

    def already_saved(self, part: int, account: str) -> Sequence[bool]:
        """Pour chaque ligne, vrai si elle est déjà dans ce compte.

        Args:
            part: Rang de ce compte dans le relevé.
            account: Numéro du compte où l'enregistrer.
        """
        ...

    def save_statement(self, choices: Sequence[PartChoice]) -> bool:
        """Enregistre les lignes gardées, puis oublie le relevé.

        Args:
            choices: Une par compte du relevé, dans le même ordre.
        """
        ...

    def forget_file(self) -> None:
        """Oublie le relevé lu, sans rien enregistrer."""
        ...
