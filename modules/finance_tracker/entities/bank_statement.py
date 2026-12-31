"""Ce qu'Iris a lu dans un relevé de compte, avant que la personne ne le valide."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum


class ColumnRole(StrEnum):
    """À quoi sert une colonne d'un relevé."""

    DAY = "day"
    # Quand la banque écrit deux dates : celle de l'achat, et celle où elle l'a débité.
    OTHER_DAY = "other_day"
    LABEL = "label"
    # Suite du libellé, ajoutée derrière lui.
    DETAIL = "detail"
    # Montant avec son signe.
    AMOUNT = "amount"
    # Argent sorti, argent entré, quand ils ont chacun leur colonne.
    DEBIT = "debit"
    CREDIT = "credit"
    # « Débit » ou « Crédit », quand le montant n'a pas de signe.
    SIDE = "side"
    # Frais pris en plus du montant.
    FEE = "fee"
    # « Terminé », « En attente », « Annulé ».
    STATUS = "status"
    BALANCE = "balance"
    CURRENCY = "currency"
    ACCOUNT = "account"
    REFERENCE = "reference"
    IGNORED = "ignored"


@dataclass(frozen=True)
class Layout:
    """Disposition d'un relevé, retenue pour la fois suivante.

    Attributes:
        signature: Empreinte de ses intitulés : deux relevés de la même banque ont la même.
        roles: Rôle de chaque colonne, de gauche à droite.
        month_first: Vrai si le mois est écrit avant le jour, `None` si la question ne s'est pas
            posée.
        currency: Devise choisie par la personne quand le relevé ne la dit pas, vide sinon.
        is_card: Vrai si un achat y est écrit en positif, comme sur certains relevés de carte.
            `None` si la question ne s'est pas posée.
    """

    signature: str
    roles: tuple[ColumnRole, ...]
    month_first: bool | None = None
    currency: str = ""
    is_card: bool | None = None


@dataclass(frozen=True)
class Column:
    """Une colonne du tableau trouvé.

    Attributes:
        title: Son intitulé, vide s'il n'y en a pas.
        samples: Ses premières cellules remplies, écrites.
        role: Son rôle, deviné ou choisi.
    """

    title: str
    samples: tuple[str, ...] = field(repr=False)
    role: ColumnRole


class LineDoubt(StrEnum):
    """Pourquoi une ligne lue est à vérifier."""

    # Pas de jour, ou pas de montant : la ligne ne peut pas être gardée.
    NO_DAY = "no_day"
    NO_AMOUNT = "no_amount"
    # « 1,234 » vaut 1 234 dans un pays, et un peu plus de 1 dans un autre.
    TWO_READINGS = "two_readings"
    # Des frais écrits à part : peut-être déjà comptés dans le montant.
    FEES = "fees"
    # Rien ne dit si l'argent entre ou sort.
    NO_SIGN = "no_sign"
    # Seuls les mots le disent, et aucun solde ne le confirme.
    ONLY_WORDS = "only_words"
    # La banque ne dit pas dans quelle devise.
    NO_CURRENCY = "no_currency"
    # Date dans le futur.
    LATER = "later"
    # « Solde », « New Balance », « Total » : peut-être un solde ou un total, et pas une opération.
    BALANCE = "balance"
    # Un état inconnu, à côté de « Terminé » : l'opération n'a peut-être pas eu lieu.
    STATUS = "status"
    # Une case de plus que les intitulés : un libellé ou un montant coupé en deux a tout décalé.
    TOO_WIDE = "too_wide"
    # La banque l'avait déjà donnée, sur une autre page : elle se répète, ou il y en a deux.
    REPEATED = "repeated"
    # Elle est dans Iris, et la banque ne la donne plus : corrigée, ou annulée. Ce n'est pas une
    # ligne lue : elle est ajoutée aux autres pour que la personne tranche.
    GONE = "gone"


@dataclass(frozen=True)
class FoundOperation:
    """Une opération lue dans un relevé.

    Attributes:
        day: Son jour, `None` s'il est illisible.
        label: Son libellé.
        amount: Son montant, négatif quand l'argent sort, `None` s'il est illisible.
        doubts: Ce qui empêche d'en être sûr.
        reference: Référence donnée par la banque, vide sans elle.
        other: L'autre montant possible s'il se lit de deux façons, `None` s'il n'y en a qu'un.
        other_day: Son autre date, si la banque en donne deux : l'achat, et le jour où elle l'a
            débité. `None` si elle n'en donne qu'une, ou deux fois la même.
    """

    day: date | None
    label: str = field(repr=False)
    amount: Decimal | None = field(repr=False)
    doubts: tuple[LineDoubt, ...] = ()
    reference: str = field(default="", repr=False)
    other: Decimal | None = field(default=None, repr=False)
    other_day: date | None = None

    @property
    def amounts(self) -> tuple[Decimal, ...]:
        """Tous ses montants possibles, le plus probable en premier. Vide s'il est illisible."""
        return tuple(amount for amount in (self.amount, self.other) if amount is not None)

    @property
    def is_complete(self) -> bool:
        """Vrai si elle peut être gardée."""
        return self.day is not None and self.amount is not None


class BalanceCheck(StrEnum):
    """Solde de départ + opérations = solde d'arrivée ?"""

    RIGHT = "right"
    WRONG = "wrong"
    # Le relevé ne donne pas ses soldes.
    IMPOSSIBLE = "impossible"


@dataclass(frozen=True)
class StatementPart:
    """Les opérations d'un seul compte, dans une seule devise.

    Attributes:
        name: Nom ou numéro du compte écrit dans le relevé, vide s'il n'y est pas.
        currency: Devise, `None` si le relevé ne la dit pas.
        operations: Les opérations, de la plus ancienne à la plus récente.
        check: Le contrôle du solde.
        gap: De combien il est faux, `None` sauf si `check` vaut `WRONG`.
        closing: Solde d'arrivée, `None` si le relevé ne le dit pas.
        closing_day: Jour de ce solde.
        first_day: Premier jour dont ce relevé donne toutes les opérations, `None` s'il ne le dit
            pas.
        last_day: Le dernier.
        skipped: Opérations en attente, refusées ou annulées, laissées de côté.
        bank_ids: Empreintes du compte chez sa banque, si elle l'a donné elle-même (connexion
            directe). Vide pour un fichier.
        was_left_out: Vrai si la personne n'en avait pas voulu : rien n'y est gardé d'avance.
        uncounted: Somme des opérations que `closing` ne compte pas encore : les plus récentes n'ont
            parfois pas de solde, et celles à venir n'en ont jamais.
        opening: Solde de départ écrit à part, `None` si le relevé ne le dit pas.
        is_partial: Vrai si un autre compte de la banque a le même numéro et n'a pas répondu : des
            opérations de ces jours manquent peut-être.
    """

    name: str = field(repr=False)
    currency: str | None
    operations: tuple[FoundOperation, ...]
    check: BalanceCheck = BalanceCheck.IMPOSSIBLE
    gap: Decimal | None = field(default=None, repr=False)
    closing: Decimal | None = field(default=None, repr=False)
    closing_day: date | None = None
    first_day: date | None = None
    last_day: date | None = None
    skipped: int = 0
    bank_ids: tuple[str, ...] = field(default=(), repr=False)
    was_left_out: bool = False
    uncounted: Decimal = field(default=Decimal(0), repr=False)
    opening: Decimal | None = field(default=None, repr=False)
    is_partial: bool = False


class Known(StrEnum):
    """Une opération lue est-elle déjà enregistrée ?"""

    NEW = "new"
    SAVED = "saved"
    # Même montant, jour proche, autre libellé : à la personne de dire.
    MAYBE = "maybe"
    # Même référence, ou même jour et même libellé, mais un autre montant : une correction ?
    CHANGED = "changed"
    # La personne l'a déjà effacée, ou pas voulue : elle ne revient pas d'elle-même.
    REFUSED = "refused"
    # Pareille à une qu'elle a écartée, mais l'une vient de sa banque, et l'autre d'un relevé.
    LEFT_OUT = "left_out"
    # Déjà enregistrée, mais la banque ne la donne plus : non gardée, elle est effacée.
    GONE = "gone"


@dataclass(frozen=True)
class Match:
    """Une opération lue, comparée à celles d'un compte.

    Attributes:
        known: La réponse.
        operation: Numéro de celle à qui elle ressemble, vide si elle est nouvelle.
    """

    known: Known
    operation: str = ""


@dataclass(frozen=True)
class BankStatement:
    """Un relevé.

    Attributes:
        layout: Sa disposition, devinée ou choisie.
        columns: Ses colonnes. Vides si aucun tableau n'a été trouvé, ou si la banque a donné
            elle-même les opérations.
        parts: Une par compte et par devise. Vide si Iris n'a pas compris les colonnes : la
            personne les choisit alors elle-même.
        asks_day_order: Rien dans ce relevé ne dit si « 03/04 » est le 3 avril ou le 4 mars.
        asks_if_card: La moitié au moins des montants sont positifs, sans rien d'autre pour dire que
            cet argent entre : un livret, ou une carte dont les achats sont écrits ainsi. Ou bien
            cette carte remercie d'un paiement écrit en négatif.
        is_card: La réponse, donnée à l'instant ou la fois d'avant. `None` s'il faut la demander.
        may_be_card: La question ne se pose pas, mais aucun solde ne prouve le sens des montants :
            la personne peut y répondre d'elle-même.
        unread_pages: Pages du PDF qui sont des images : il y manque peut-être des opérations. Vide
            aussi quand les soldes écrits prouvent que non.
        session: Connexion d'où viennent ces opérations, vide pour un fichier.
        read_at: Heure de cette lecture, en secondes depuis 1970, 0 pour un fichier.
    """

    layout: Layout
    columns: tuple[Column, ...]
    parts: tuple[StatementPart, ...]
    asks_day_order: bool = False
    asks_if_card: bool = False
    is_card: bool | None = None
    may_be_card: bool = False
    unread_pages: tuple[int, ...] = ()
    session: str = field(default="", repr=False)
    read_at: int = 0

    @property
    def month_first(self) -> bool | None:
        """Vrai si « 03/04 » est le 4 mars, `None` s'il faut le demander à la personne."""
        return self.layout.month_first

    @property
    def is_waiting(self) -> bool:
        """Vrai tant qu'il manque la réponse à l'une de ces deux questions."""
        waits_for_day = self.asks_day_order and self.month_first is None
        return waits_for_day or (self.asks_if_card and self.is_card is None)
