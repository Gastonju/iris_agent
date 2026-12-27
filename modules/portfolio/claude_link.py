"""Liaison avec Claude Desktop, pour la fenêtre d'Iris : ce qu'il peut lire, et comment le relier.

Les deux accords sont refusés par défaut. Le programme auquel Claude parle les relit à chaque
demande : les retirer coupe l'accès tout de suite, même si Claude est ouvert.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from modules.portfolio.adapters.claude_bundle import link_command, settings_text, write_bundle
from modules.portfolio.adapters.published_file import portfolio_dir
from modules.portfolio.iris_tools import Permission
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager

_BUNDLE = "Iris.mcpb"
_FEATURES = {
    Permission.COMPANIES: ConsentFeature.LINKED_APP_COMPANIES,
    Permission.PORTFOLIO_SHARES: ConsentFeature.LINKED_APP_PORTFOLIO_SHARES,
}


class LinkPermissions:
    """Ce que la personne laisse lire à une app reliée."""

    def __init__(self, consents: ConsentManager | None = None) -> None:
        """Ne lit rien encore.

        Args:
            consents: Où sont gardés les accords.
        """
        self._given = consents

    def allows(self, permission: Permission) -> bool:
        """Vrai si l'accès est accepté. La répartition ne l'est jamais sans les fiches.

        Args:
            permission: L'accès.
        """
        return self._consents.is_granted(_FEATURES[Permission.COMPANIES]) and (
            self._consents.is_granted(_FEATURES[permission])
        )

    def set(self, permission: Permission, *, granted: bool) -> None:
        """Accorde ou retire un accès. Retirer les fiches retire tout.

        Args:
            permission: L'accès.
            granted: Vrai pour l'accorder.
        """
        is_all = permission is Permission.COMPANIES and not granted
        for one in Permission if is_all else (permission,):
            self._consents.set_consent(_FEATURES[one], granted=granted)

    @property
    def _consents(self) -> ConsentManager:
        if self._given is None:
            self._given = ConsentManager(SqliteConsentRepository())
        return self._given


class ClaudeLink(QObject):
    """La liaison, telle que l'écran la montre. Tout s'appelle depuis le fil Qt."""

    changed = Signal()

    def __init__(
        self,
        permissions: LinkPermissions | None = None,
        directory: Path | None = None,
        command: Sequence[str] | None = None,
    ) -> None:
        """Prépare la liaison, sans rien écrire.

        Args:
            permissions: Ce que la personne laisse lire.
            directory: Où écrire le fichier à installer.
            command: Commande qui lance la partie d'Iris à laquelle Claude parle.
        """
        super().__init__()
        self._permissions = permissions or LinkPermissions()
        self._path = (directory or portfolio_dir()) / _BUNDLE
        self._command = command or link_command()

    @property
    def is_available(self) -> bool:
        """Faux si cette copie d'Iris ne peut pas être appelée par une autre app."""
        return self._command is not None

    @property
    def reads_companies(self) -> bool:
        """Claude peut lire les fiches des sociétés."""
        return self._permissions.allows(Permission.COMPANIES)

    @property
    def reads_shares(self) -> bool:
        """Claude peut lire la répartition du portefeuille, en pourcentages."""
        return self._permissions.allows(Permission.PORTFOLIO_SHARES)

    def allow_companies(self, granted: bool) -> None:
        """Accorde la lecture des fiches, ou retire tous les accès."""
        self._permissions.set(Permission.COMPANIES, granted=granted)
        self.changed.emit()

    def allow_shares(self, granted: bool) -> None:
        """Accorde ou retire la lecture de la répartition du portefeuille."""
        self._permissions.set(Permission.PORTFOLIO_SHARES, granted=granted)
        self.changed.emit()

    def prepare(self) -> Path | None:
        """Écrit le fichier que Claude Desktop installe, `None` si c'est impossible."""
        if self._command is None or not write_bundle(self._path, self._command):
            return None
        return self._path

    @property
    def settings_text(self) -> str:
        """Réglages à coller dans une autre app, vides si cette copie d'Iris ne peut pas servir."""
        return "" if self._command is None else settings_text(self._command)
