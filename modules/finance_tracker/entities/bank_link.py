"""Une banque connectée, pour qui a sa propre clé d'accès."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from modules.finance_tracker.entities.bank_statement import FoundOperation


class BankProblem(StrEnum):
    """Pourquoi la banque n'a pas répondu."""

    # Pas d'Internet : aucune demande n'a pu partir.
    UNREACHABLE = "unreachable"
    # Le service a reçu la demande, mais n'a pas répondu à temps, ou pas comme il faut.
    SERVICE_DOWN = "service_down"
    # Le service répond, la banque non.
    BANK_DOWN = "bank_down"
    # Un seul des comptes n'a pas bien répondu : les autres ont été lus.
    SILENT_ACCOUNT = "silent_account"
    # La banque n'a pas donné un compte qu'Iris suit.
    MISSING_ACCOUNT = "missing_account"
    # L'accord est fini, ou retiré chez la banque : il faut se reconnecter.
    EXPIRED = "expired"
    # Trop de lectures : la suivante attendra.
    TOO_MANY = "too_many"
    # L'application déclarée chez le service n'est pas encore activée.
    NOT_ACTIVE = "not_active"
    # La clé de ce PC n'est pas, ou plus, celle de l'application.
    KEY_REFUSED = "key_refused"
    # L'adresse de retour n'est pas déclarée chez le service.
    RETURN_ADDRESS = "return_address"
    # La banque ne donne plus les opérations de cette période.
    PERIOD = "period"
    # La personne a refusé, ou annulé, sur la page de sa banque.
    DECLINED = "declined"
    # L'adresse collée n'est pas celle du retour de la banque.
    WRONG_ADDRESS = "wrong_address"
    # L'accord a déjà servi, il est trop vieux, ou personne n'est revenu de la page de la banque.
    NOT_CONFIRMED = "not_confirmed"
    # L'accord donné dans Iris a été retiré.
    NOT_ALLOWED = "not_allowed"
    # Le PC a refusé d'enregistrer la réponse.
    NOT_SAVED = "not_saved"
    # La réponse à l'ouverture s'est perdue : l'accès est peut-être ouvert, et Iris n'a pas son
    # numéro pour le fermer.
    MAYBE_OPEN = "maybe_open"
    # La déconnexion n'est pas finie : Iris recommencera.
    NOT_CLOSED = "not_closed"
    # Elle est impossible : la clé n'est plus sur ce PC.
    NO_KEY = "no_key"
    UNREADABLE = "unreadable"


# La demande n'est jamais partie : la banque n'a rien compté.
NEVER_LEFT = (BankProblem.UNREACHABLE, BankProblem.NOT_ALLOWED)


class BankError(Exception):
    """La banque n'a pas répondu. Le texte n'a jamais rien d'un compte."""

    def __init__(self, problem: BankProblem, *, was_refused: bool = False) -> None:
        """Retient la raison.

        Args:
            problem: Laquelle.
            was_refused: Le service a répondu non : il n'a rien fait de la demande.
        """
        super().__init__(problem.value)
        self.problem, self.was_refused = problem, was_refused


@dataclass(frozen=True)
class ShownLine:
    """Une ligne sans jour ou sans montant, déjà montrée : elle ne se montre pas deux fois.

    Attributes:
        account: Numéro du compte.
        line: Cette ligne, telle que la banque la donne.
    """

    account: str
    line: FoundOperation = field(repr=False)


@dataclass(frozen=True)
class BankToClose:
    """Une connexion dont la personne ne veut plus, pas encore fermée par le service.

    Attributes:
        session: Son numéro.
        until: Jour où l'accord finit : après, il n'y a plus rien à fermer.
    """

    session: str = field(repr=False)
    until: date


@dataclass(frozen=True)
class BankLink:
    """Une banque connectée. Les heures sont en secondes depuis 1970.

    Attributes:
        session: Numéro de la connexion chez le service.
        bank: Nom de la banque.
        country: Son pays, en deux lettres.
        until: Jour où l'accord finit.
        reads: Heures des dernières demandes, même restées sans réponse : les banques en acceptent
            quatre par jour.
        read_at: Heure de la dernière lecture réussie, 0 avant.
        settled: Heure de la dernière lecture dont il ne reste rien à vérifier, 0 avant.
        paused_until: Aucune lecture avant cette heure, 0 si rien ne l'empêche.
        accounts: Numéros des comptes d'Iris qu'elle suit : elle ne les donne pas tous chaque fois.
        skipped: Comptes que la personne n'a pas voulu garder dans Iris : l'empreinte et la devise
            de chacun, vide si la banque ne la dit pas.
        offered_again: Ceux qui l'étaient avant un nouvel accord. Ils se rangent à nouveau, mais
            rien n'y est gardé d'avance.
        shown: Lignes qui ne peuvent pas être gardées, et que la personne a déjà vues.
    """

    session: str = field(repr=False)
    bank: str
    country: str
    until: date
    reads: tuple[int, ...] = ()
    read_at: int = 0
    settled: int = 0
    paused_until: int = 0
    accounts: tuple[str, ...] = ()
    skipped: tuple[tuple[str, str], ...] = field(default=(), repr=False)
    offered_again: tuple[tuple[str, str], ...] = field(default=(), repr=False)
    shown: tuple[ShownLine, ...] = ()
