"""Un compte en banque et ses opérations."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from modules.finance_tracker.entities.category import Category


@dataclass(frozen=True)
class Period:
    """Des jours dont Iris connaît toutes les opérations.

    Attributes:
        first: Le premier.
        last: Le dernier.
        opening: Solde du compte juste avant, `None` si rien ne le dit.
        closing: Solde juste après.
    """

    first: date
    last: date
    opening: Decimal | None = field(default=None, repr=False)
    closing: Decimal | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Account:
    """Un compte de la personne.

    Attributes:
        key: Son numéro sur ce PC.
        name: Nom choisi par la personne.
        currency: Sa devise, en trois lettres.
        balance: Dernier solde lu, `None` si aucun relevé ne le dit.
        balance_day: Jour de ce solde.
        statement_name: Nom ou numéro écrit par la banque dans ses relevés, vide s'il n'y est pas :
            le relevé suivant du même compte se reconnaît ainsi.
        bank_id: Le même compte chez le prestataire de la connexion directe, vide sans elle.
        bank_day: Dernier jour lu chez sa banque sans que rien n'y attende, `None` avant cela.
        known: Les jours que ses relevés couvrent, du plus ancien au plus récent : entre deux, il
            manque peut-être un relevé (voir `known_days.py`).
    """

    key: str
    name: str = field(repr=False)
    currency: str
    balance: Decimal | None = field(default=None, repr=False)
    balance_day: date | None = None
    statement_name: str = field(default="", repr=False)
    bank_id: str = field(default="", repr=False)
    bank_day: date | None = None
    known: tuple[Period, ...] = ()


@dataclass(frozen=True)
class Operation:
    """Une ligne de compte.

    Attributes:
        key: Son numéro sur ce PC.
        account: Numéro du compte.
        day: Jour de l'opération.
        label: Libellé écrit par la banque.
        amount: Montant exact, négatif quand l'argent sort.
        choice: Catégorie choisie par la personne pour cette seule ligne, `None` sinon.
        reference: Référence donnée par la banque, unique dans ce compte, vide sans elle.
        other_day: Son autre date, si la banque en donne deux : l'achat, et le jour où elle l'a
            débité. Une autre source ne donnera peut-être que celle-là.
        is_from_bank: Vrai si sa banque l'a donnée elle-même : elle la redonne tant que ces jours
            sont relus. Faux si elle vient d'un relevé, ou si la personne l'a gardée alors que sa
            banque ne la donnait plus.
    """

    key: str
    account: str
    day: date
    label: str = field(repr=False)
    amount: Decimal = field(repr=False)
    choice: Category | None = None
    reference: str = field(default="", repr=False)
    other_day: date | None = None
    is_from_bank: bool = False
