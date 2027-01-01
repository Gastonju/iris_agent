"""Ce que la fenêtre d'Iris peut lire et changer du Finance Tracker.

Les codes (catégories, rôles d'une colonne, problèmes…) sont des textes : ceux des `StrEnum` du
module, que la fenêtre ne connaît pas. Leurs mots sont dans `finance_words.py`.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from shared.bookkeeping import BankLine, ConnectedBank, PartChoice, UnsortedMerchant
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

    @property
    def bank_id(self) -> str:
        """Le même compte chez une banque connectée, vide sans elle."""
        ...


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
    def since(self) -> date | None:
        """Premier jour connu, si Iris ne sait rien de ce qui précède."""
        ...

    @property
    def until(self) -> date | None:
        """Dernier jour connu, si le mois n'est pas connu jusqu'au bout."""
        ...

    @property
    def missing(self) -> Sequence[str]:
        """Noms des comptes dont il manque sans doute un relevé ce mois-là."""
        ...

    @property
    def is_complete(self) -> bool:
        """Vrai si rien ne manque : ce mois peut se comparer à un autre."""
        ...


class MonthTotalItem(Protocol):
    """Un mois dans l'historique."""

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

    @property
    def totals(self) -> Sequence[CategoryTotalItem]:
        """Une par catégorie qui a une opération ou un budget, la plus grande en premier."""
        ...

    @property
    def is_complete(self) -> bool:
        """Vrai si rien ne manque dans ce mois."""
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
        """Numéro de l'échéance, ou « marchand|jour du mois|compte » du prélèvement repéré."""
        ...

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def day(self) -> date:
        """Jour attendu. Il peut être passé de quelques jours, tant qu'aucune opération ne vient."""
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
        """Nombre de fois de suite où il a été vu, 0 pour une échéance entrée à la main."""
        ...


class SilentAccountItem(Protocol):
    """Un compte dont Iris n'annonce plus les prélèvements, faute de nouvelles."""

    @property
    def name(self) -> str:
        """Son nom."""
        ...

    @property
    def last(self) -> date:
        """Son dernier jour connu."""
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
    def other(self) -> Decimal | None:
        """L'autre montant possible, `None` s'il n'y en a qu'un."""
        ...

    @property
    def doubts(self) -> Sequence[str]:
        """Ce qui empêche d'en être sûr, parmi `finance_words.DOUBT_TEXTS`."""
        ...

    @property
    def is_complete(self) -> bool:
        """Vrai si elle peut être gardée."""
        ...


class LayoutItem(Protocol):
    """Ce qui est retenu d'un relevé pour les suivants."""

    @property
    def currency(self) -> str:
        """Devise choisie la fois d'avant, vide si la question ne s'est pas posée."""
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
    def opening(self) -> Decimal | None:
        """Solde de départ, `None` s'il n'est pas écrit."""
        ...

    @property
    def closing(self) -> Decimal | None:
        """Dernier solde écrit, `None` s'il n'y en a pas."""
        ...

    @property
    def closing_day(self) -> date | None:
        """Jour de ce solde."""
        ...

    @property
    def uncounted(self) -> Decimal:
        """Somme des opérations que ce solde ne compte pas encore."""
        ...

    @property
    def skipped(self) -> int:
        """Opérations en attente, refusées ou annulées, laissées de côté."""
        ...

    @property
    def bank_ids(self) -> Sequence[str]:
        """Le compte chez sa banque, si elle l'a donné elle-même. Vide pour un fichier."""
        ...

    @property
    def was_left_out(self) -> bool:
        """Vrai si la personne n'en avait pas voulu : rien n'y est gardé d'avance."""
        ...


class BankStatementItem(Protocol):
    """Un relevé lu, pas encore enregistré."""

    @property
    def layout(self) -> LayoutItem:
        """Sa disposition, devinée ou retenue."""
        ...

    @property
    def columns(self) -> Sequence[ColumnItem]:
        """Ses colonnes, dont la personne peut changer le rôle."""
        ...

    @property
    def parts(self) -> Sequence[StatementPartItem]:
        """Une par compte. Vide si Iris n'a pas compris les colonnes : la personne les choisit."""
        ...

    @property
    def asks_day_order(self) -> bool:
        """Rien dans ce relevé ne dit si « 03/04 » est le 3 avril ou le 4 mars."""
        ...

    @property
    def month_first(self) -> bool | None:
        """Vrai si c'est le 4 mars. `None` tant que la personne ne l'a jamais dit."""
        ...

    @property
    def asks_if_card(self) -> bool:
        """Beaucoup de montants sont positifs : de l'argent reçu, ou les achats d'une carte ?"""
        ...

    @property
    def is_card(self) -> bool | None:
        """Vrai si ce sont des achats. `None` tant que la personne ne l'a pas dit."""
        ...

    @property
    def may_be_card(self) -> bool:
        """La question ne se pose pas, mais rien ne prouve qu'un montant positif soit reçu."""
        ...

    @property
    def unread_pages(self) -> Sequence[int]:
        """Pages du PDF qui sont des images : il y manque peut-être des opérations."""
        ...


class BankControls(Protocol):
    """La connexion directe à une banque, pour qui a sa propre clé."""

    @property
    def is_allowed(self) -> bool:
        """La personne accepte qu'Iris passe par ce service."""
        ...

    def set_allowed(self, allowed: bool) -> None:
        """Donne ou retire cet accord. Le retirer déconnecte toutes les banques."""
        ...

    @property
    def step(self) -> str:
        """« idle », « asking » (réponse attendue), « waiting » (adresse à coller), « reading »."""
        ...

    @property
    def problem(self) -> str | None:
        """Pourquoi la dernière demande a échoué, parmi `finance_words.BANK_PROBLEM_TEXTS`."""
        ...

    @property
    def may_be_open(self) -> bool:
        """Un accès à une banque est peut-être ouvert, et Iris ne peut pas le fermer."""
        ...

    @property
    def country(self) -> str:
        """Pays choisi, en deux lettres. Vide avant."""
        ...

    @property
    def banks(self) -> Sequence[str]:
        """Banques de ce pays, par ordre alphabétique. Vide tant qu'elles ne sont pas connues."""
        ...

    @property
    def links(self) -> Sequence[ConnectedBank]:
        """Les banques connectées."""
        ...

    def look_up(self, country: str) -> None:
        """Demande les banques d'un pays (voir `banks`)."""
        ...

    def connect_to(self, name: str) -> None:
        """Ouvre la page d'une de ces banques dans le navigateur."""
        ...

    def finish(self, address: str) -> None:
        """Termine la connexion, avec l'adresse où la banque a renvoyé la personne."""
        ...

    def cancel(self) -> None:
        """Abandonne la connexion en cours."""
        ...

    def renew(self, key: str) -> None:
        """Redemande l'accord d'une banque déjà connectée."""
        ...

    def refresh(self, key: str) -> None:
        """Relit une banque, si elle l'accepte déjà."""
        ...

    def check(self, key: str) -> None:
        """Montre ce qu'une banque a donné et qu'Iris n'a pas rangé seul, comme un relevé."""
        ...

    def disconnect_from(self, key: str) -> None:
        """Ferme une connexion. Les comptes restent dans Iris."""
        ...


class FinanceControls(ModuleControls, Protocol):
    """Le module Finance Tracker."""

    @property
    def changed(self) -> Any:
        """Signal émis quand quelque chose a changé : l'écran se met à jour."""
        ...

    @property
    def connection(self) -> BankControls | None:
        """La connexion directe, `None` si ce PC n'a pas de clé : rien ne s'en montre alors."""
        ...

    @property
    def agreement(self) -> BankControls | None:
        """La même, pour l'accord seulement : tant qu'il est donné, il se retire, même sans clé."""
        ...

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
    def balance(self) -> Decimal | None:
        """Somme des soldes connus dans la devise montrée, `None` si aucun ne l'est."""
        ...

    @property
    def months(self) -> Sequence[date]:
        """Premier jour de chaque mois, du premier au dernier qui a une opération, sans trou."""
        ...

    def report(self, month: date, currency: str = "") -> MonthReportItem:
        """Un mois, dans une devise.

        Args:
            month: Son premier jour.
            currency: Celle qui est montrée par défaut.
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
    ) -> Sequence[BankLine]:
        """Opérations dans la devise montrée, de la plus récente à la plus ancienne.

        Args:
            month: Premier jour du mois, tous par défaut.
            category: Une seule catégorie, toutes par défaut.
            account: Numéro d'un seul compte, tous par défaut.
            text: Morceau du libellé, sans tenir compte des accents ni des majuscules.
        """
        ...

    @property
    def unsorted(self) -> Sequence[UnsortedMerchant]:
        """Marchands à classer dont Iris ne sait rien, ceux qui pèsent le plus en premier."""
        ...

    @property
    def guessed(self) -> Sequence[UnsortedMerchant]:
        """Marchands dont Iris a deviné la catégorie, ceux qui pèsent le plus en premier."""
        ...

    @property
    def proposed(self) -> Sequence[UnsortedMerchant]:
        """Marchands à classer dont Iris propose la catégorie, sans l'avoir comptée."""
        ...

    @property
    def unsorted_count(self) -> int:
        """Nombre d'opérations à classer, dans toutes les devises."""
        ...

    def count_alike(self, key: str, category: str) -> int:
        """Nombre d'opérations qui prendraient cette catégorie si elle valait pour le marchand.

        0 si ce choix n'apprend rien : il ne vaudra que pour elle.

        Args:
            key: Numéro de l'opération choisie.
            category: Catégorie choisie.
        """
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

    def accept_guesses(self) -> bool:
        """Retient d'un coup tout ce qu'Iris a deviné dans la devise montrée."""
        ...

    def accept_proposals(self) -> bool:
        """Retient d'un coup tout ce qu'Iris propose dans la devise montrée."""
        ...

    def remove_operation(self, key: str) -> bool:
        """Efface une opération."""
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
        """Repart de zéro quand le coffre est fermé. L'ancien fichier est mis de côté, gardé."""
        ...

    def erase_all(self) -> bool:
        """Efface pour de bon les comptes, les opérations, le budget et les échéances."""
        ...

    # ─── Les échéances ────────────────────────────────────────────────────────

    @property
    def upcoming(self) -> Sequence[UpcomingDueItem]:
        """Paiements attendus dans les 60 jours, du plus proche au plus lointain."""
        ...

    @property
    def silent_accounts(self) -> Sequence[SilentAccountItem]:
        """Comptes sans nouvelles, dont les prélèvements manquent à `upcoming`."""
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

    @property
    def hidden_dues(self) -> Sequence[str]:
        """Prélèvements qui ne sont plus annoncés : leur clé, ou un marchand caché en entier."""
        ...

    def show_due(self, key: str) -> bool:
        """Annonce à nouveau un prélèvement (voir `hidden_dues`)."""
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

    def choose_if_card(self, is_card: bool) -> None:
        """Relit le même relevé, une fois dit si ses montants positifs sont des achats."""
        ...

    def usual_account(self, part: int) -> str:
        """Compte où ce relevé va sans doute, vide si rien ne le prouve : la personne choisit alors.

        Args:
            part: Rang de ce compte dans le relevé.
        """
        ...

    def compare(self, part: int, account: str) -> Sequence[str]:
        """Ce que ce compte sait déjà de chaque ligne.

        Args:
            part: Rang de ce compte dans le relevé.
            account: Numéro du compte où l'enregistrer, vide pour un nouveau.

        Returns:
            Pour chacune : « new », « saved » (déjà enregistrée), « maybe », « changed » ou
            « left_out » (à vérifier), « refused » (déjà écartée par la personne), « gone »
            (enregistrée, mais la banque ne la donne plus : effacée si elle n'est pas gardée).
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

    @property
    def last_saved(self) -> int:
        """Opérations ajoutées par le dernier relevé, tant que ça peut s'annuler. 0 sinon."""
        ...

    def undo_statement(self) -> bool:
        """Retire tout ce que le dernier relevé a ajouté."""
        ...
