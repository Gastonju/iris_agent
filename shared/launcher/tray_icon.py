"""Icône de barre d'état système d'Iris (ouvrir, lancer au démarrage, quitter).

Sans cette icône, fermer `HomeWindow` (qui se masque au lieu de quitter, voir
`HomeWindow.closeEvent`) laisserait Iris tourner en arrière-plan sans aucun
moyen de rouvrir la fenêtre ou de quitter proprement — retour de Gaston,
2026-12-15 : "je veux que l'app continue en arrière-plan" après fermeture,
"l'utilisateur pourra tuer le process après" (couvert ici par "Quitter", pas
besoin du gestionnaire des tâches dans l'usage normal).
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget

from shared.i18n import tr


def _require_action(action: QAction | None) -> QAction:
    """Lève si `None` : `QMenu.addAction(str)` ne le renvoie jamais en pratique.

    Sert uniquement à satisfaire `mypy --strict` (les stubs PySide6 déclarent
    `QAction | None` pour couvrir d'autres surcharges de `addAction`).

    Args:
        action: Valeur renvoyée par `QMenu.addAction`.

    Returns:
        La même action, typée sans `None`.

    Raises:
        RuntimeError: Si `action` est `None`.
    """
    if action is None:
        raise RuntimeError("QMenu.addAction a renvoyé None de façon inattendue.")
    return action


class AppTrayIcon(QSystemTrayIcon):
    """Icône de barre d'état système : clic pour rouvrir, menu pour le reste."""

    def __init__(
        self,
        icon: QIcon,
        *,
        on_open: Callable[[], None],
        on_quit: Callable[[], None],
        autostart_enabled_provider: Callable[[], bool],
        on_autostart_toggled: Callable[[bool], None],
        on_show_picture: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        """Construit l'icône et son menu contextuel.

        Args:
            icon: Icône affichée dans la barre d'état système (même icône
                que la fenêtre principale, voir `HomeWindow.windowIcon()`).
            on_open: Appelé pour ramener la fenêtre principale au premier plan.
            on_quit: Appelé pour quitter réellement l'application.
            autostart_enabled_provider: État courant du lancement au
                démarrage de Windows, lu une fois à la construction.
            on_autostart_toggled: Appelé avec le nouvel état quand
                l'utilisateur coche/décoche l'option depuis le menu.
            on_show_picture: Appelé pour entourer une image à l'écran et la
                faire expliquer, `None` là où ce module n'existe pas.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(icon, parent)
        self._on_open = on_open
        self.setToolTip("Iris")

        # Référencé sur `self` : `setContextMenu` ne prend pas possession du
        # menu côté Qt, une variable locale serait récupérée par le GC Python
        # dès la fin de `__init__` et viderait le menu (ou plantait).
        self._menu = QMenu()
        open_action = _require_action(self._menu.addAction(tr("Ouvrir Iris")))
        open_action.triggered.connect(on_open)

        if on_show_picture is not None:
            picture_action = _require_action(self._menu.addAction(tr("Expliquer une image")))
            picture_action.triggered.connect(on_show_picture)

        autostart_action = _require_action(
            self._menu.addAction(tr("Lancer au démarrage de Windows"))
        )
        autostart_action.setCheckable(True)
        autostart_action.setChecked(autostart_enabled_provider())
        autostart_action.toggled.connect(on_autostart_toggled)

        self._menu.addSeparator()
        quit_action = _require_action(self._menu.addAction(tr("Quitter")))
        quit_action.triggered.connect(on_quit)

        self.setContextMenu(self._menu)
        self.activated.connect(self._on_activated)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        """Clic simple ou double clic sur l'icône : ramène la fenêtre au premier plan."""
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._on_open()
