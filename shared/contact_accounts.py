"""Comptes d'où viennent les contacts, partagés par Autonomous Actions et la fenêtre d'Iris."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol


class ContactSource(StrEnum):
    """Où sont les contacts. Les valeurs sont enregistrées : ne pas les changer."""

    GOOGLE = "google"
    ICLOUD = "icloud"


class ContactAccountStatus(StrEnum):
    """Où en est un compte."""

    ABSENT = "absent"
    # Iris attend la réponse du navigateur.
    SIGNING_IN = "signing_in"
    READING = "reading"
    CONNECTED = "connected"
    # Ses contacts sont encore là, mais Iris n'a plus d'accès pour les relire.
    EXPIRED = "expired"


class ContactAccountProblem(StrEnum):
    """Pourquoi la dernière demande n'a pas abouti. Les contacts d'avant sont toujours là."""

    # La personne a refusé, fermé la page, ou n'a pas répondu.
    REFUSED = "refused"
    MISSING_ACCESS = "missing_access"
    # Le service n'ouvre pas encore ses contacts à Iris : la personne n'y peut rien.
    NOT_ALLOWED = "not_allowed"
    # Accès expiré, retiré, ou mot de passe refusé.
    SIGNED_OUT = "signed_out"
    UNREACHABLE = "unreachable"
    WRONG_ADDRESS = "wrong_address"
    # Ce n'est pas un mot de passe pour application : il n'a pas été envoyé.
    WRONG_FORM = "wrong_form"
    # Le carnet n'a pas pu être écrit.
    NOT_KEPT = "not_kept"
    NOT_REMOVED = "not_removed"


@dataclass(frozen=True)
class ContactAccount:
    """Un compte, et ce qu'Iris y a lu la dernière fois."""

    source: ContactSource
    status: ContactAccountStatus = ContactAccountStatus.ABSENT
    count: int = 0
    # `None` : ses contacts n'ont pas encore été lus.
    read_at: datetime | None = None
    problem: ContactAccountProblem | None = None


class ContactAccountControls(Protocol):
    """Ce que la fenêtre d'Iris peut lire et demander. Tout sur le fil Qt."""

    @property
    def changed(self) -> Any:
        """Signal Qt sans argument."""
        ...

    def accounts(self) -> Sequence[ContactAccount]:
        """Les comptes possibles, connectés ou non."""
        ...

    def connect_google(self) -> None:
        """Ouvre la page de connexion dans le navigateur, puis lit les contacts."""
        ...

    def connect_icloud(self, address: str, password: str) -> None:
        """Essaie cet accès, et ne le garde que s'il marche.

        Args:
            address: Adresse du compte Apple.
            password: Mot de passe pour application. Un autre n'est ni envoyé ni gardé.
        """
        ...

    def cancel(self, source: ContactSource) -> None:
        """N'attend plus la réponse en cours."""
        ...

    def refresh(self, source: ContactSource) -> None:
        """Relit les contacts, sans attendre."""
        ...

    def disconnect_from(self, source: ContactSource) -> None:
        """Oublie l'accès et retire les contacts du compte. À n'appeler qu'après confirmation."""
        ...
