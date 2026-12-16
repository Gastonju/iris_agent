"""Implémentation Linux du port `SystemNotificationController`.

Bascule la clé GNOME `org.gnome.desktop.notifications show-banners` via
`gsettings` : coupe les bannières de notification de toute l'appli (Slack,
mail, etc.), pas seulement les alertes d'Iris — même portée que
`WindowsNotificationsGateway`. Choix fait faute de standard freedesktop
unique couvrant toutes les distributions : le protocole D-Bus
`org.freedesktop.Notifications` définit l'affichage d'une notification
(`Notify`) mais aucune méthode « couper tout » — chaque démon (GNOME Shell,
`dunst`, `mako`, `xfce4-notifyd`...) gère son propre mécanisme, s'il existe.
GNOME est le bureau Linux le plus répandu (dont Ubuntu, utilisé par la CI) ;
`gsettings` est donc le choix le plus couvrant pour un effort raisonnable
(YAGNI — pas de support spéculatif de tous les bureaux possibles).

Best-effort et fail-open à chaque étage (`security.md`), comme son équivalent
Windows : `gsettings` absent (bureau non-GNOME, WM minimaliste, environnement
sans schéma GNOME) ou erreur quelconque restent un `warning` loggé, jamais une
exception qui remonterait jusqu'à `FocusGuard` et bloquerait Deep Work.
"""

from __future__ import annotations

import logging
import subprocess

logger = logging.getLogger(__name__)

_SCHEMA = "org.gnome.desktop.notifications"
_KEY = "show-banners"
_GSETTINGS_TIMEOUT_S = 2
_TRUE = "true"
_FALSE = "false"


class LinuxNotificationsGateway:
    """Coupe/restaure les bannières de notification GNOME via `gsettings`."""

    def __init__(self) -> None:
        """Initialise la passerelle, sans valeur précédente mémorisée."""
        self._previous_value: str | None = None

    def suppress_all(self) -> None:
        """Désactive les bannières GNOME, en mémorisant la valeur précédente.

        No-op silencieux si `gsettings` est absent ou si le schéma GNOME
        n'est pas installé (bureau non-GNOME) — limitation documentée, pas
        un bug.
        """
        try:
            result = subprocess.run(
                ["gsettings", "get", _SCHEMA, _KEY],
                capture_output=True,
                text=True,
                timeout=_GSETTINGS_TIMEOUT_S,
                check=True,
            )
            self._previous_value = result.stdout.strip()
            subprocess.run(
                ["gsettings", "set", _SCHEMA, _KEY, _FALSE],
                capture_output=True,
                text=True,
                timeout=_GSETTINGS_TIMEOUT_S,
                check=True,
            )
            logger.info("Notifications GNOME coupées (Deep Work).")
        except (OSError, subprocess.SubprocessError):
            logger.warning("Échec de la coupure des notifications GNOME — ignoré.", exc_info=True)

    def restore(self) -> None:
        """Restaure la valeur de `show-banners` précédant `suppress_all()`."""
        value = self._previous_value or _TRUE
        try:
            subprocess.run(
                ["gsettings", "set", _SCHEMA, _KEY, value],
                capture_output=True,
                text=True,
                timeout=_GSETTINGS_TIMEOUT_S,
                check=True,
            )
            logger.info("Notifications GNOME restaurées.")
        except (OSError, subprocess.SubprocessError):
            logger.warning(
                "Échec de la restauration des notifications GNOME — ignoré.", exc_info=True
            )
        finally:
            self._previous_value = None
