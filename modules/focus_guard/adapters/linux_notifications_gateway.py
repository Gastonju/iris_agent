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
from pathlib import Path

from modules.focus_guard.constants import NOTIFICATIONS_CUT_MARKER_PATH

logger = logging.getLogger(__name__)

_SCHEMA = "org.gnome.desktop.notifications"
_KEY = "show-banners"
_GSETTINGS_TIMEOUT_S = 2
_TRUE = "true"
_FALSE = "false"


class LinuxNotificationsGateway:
    """Coupe/restaure les bannières de notification GNOME via `gsettings`."""

    def __init__(self, marker: Path = NOTIFICATIONS_CUT_MARKER_PATH) -> None:
        """Initialise la passerelle.

        Args:
            marker: Fichier présent tant qu'Iris a coupé les notifications
                (voir `NOTIFICATIONS_CUT_MARKER_PATH`).
        """
        self._marker = marker

    def suppress_all(self) -> None:
        """Désactive les bannières GNOME, sauf si l'utilisateur l'a déjà fait.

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
            if result.stdout.strip() == _FALSE:
                return
            # Avant de couper : un arrêt brutal juste après reste réparable.
            self._marker.touch()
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
        """Réactive les bannières si c'est Iris qui les a coupées."""
        if not self._marker.exists():
            return
        try:
            subprocess.run(
                ["gsettings", "set", _SCHEMA, _KEY, _TRUE],
                capture_output=True,
                text=True,
                timeout=_GSETTINGS_TIMEOUT_S,
                check=True,
            )
            self._marker.unlink()
            logger.info("Notifications GNOME restaurées.")
        except (OSError, subprocess.SubprocessError):
            logger.warning(
                "Échec de la restauration des notifications GNOME — ignoré.", exc_info=True
            )
