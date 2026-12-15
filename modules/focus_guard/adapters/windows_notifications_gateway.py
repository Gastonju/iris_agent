"""Implémentation Windows du port `SystemNotificationController`.

Bascule la clé de registre `HKCU\\...\\PushNotifications\\ToastEnabled` :
désactive tous les toasts système (Slack, mail, etc.), pas seulement les
alertes d'Iris. Préférée au blob Focus Assist `quiethourssettings` (option
envisagée mais écartée) : ce dernier n'est pas documenté par Microsoft et
exige de redémarrer `explorer.exe` pour s'appliquer, alors que `ToastEnabled`
est une valeur simple, prend effet immédiatement, et ne requiert aucun droit
administrateur (clé sous `HKEY_CURRENT_USER`).

Best-effort et fail-open à chaque étage (`security.md`) : toute erreur reste
un `warning` loggé, jamais une exception qui remonterait jusqu'à `FocusGuard`
et bloquerait Deep Work.
"""

from __future__ import annotations

import logging
import sys

logger = logging.getLogger(__name__)

_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\PushNotifications"
_VALUE_NAME = "ToastEnabled"
_ENABLED = 1
_DISABLED = 0


class WindowsNotificationsGateway:
    """Coupe/restaure les toasts Windows via le registre (`HKEY_CURRENT_USER`)."""

    def __init__(self) -> None:
        """Initialise la passerelle, sans valeur précédente mémorisée."""
        self._previous_value: int | None = None

    def suppress_all(self) -> None:
        """Désactive tous les toasts Windows, en mémorisant la valeur précédente.

        No-op hors Windows : pas encore d'implémentation macOS/Linux
        (roadmap multi-plateforme, voir `projet.md`) — `if sys.platform`
        rend le reste de la méthode inatteignable pour mypy sur un OS où
        `winreg` n'existe pas.
        """
        if sys.platform != "win32":
            return

        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, _KEY_PATH, 0, winreg.KEY_READ | winreg.KEY_WRITE
            ) as key:
                try:
                    value, _ = winreg.QueryValueEx(key, _VALUE_NAME)
                    self._previous_value = int(value)
                except FileNotFoundError:
                    self._previous_value = _ENABLED
                winreg.SetValueEx(key, _VALUE_NAME, 0, winreg.REG_DWORD, _DISABLED)
            logger.info("Notifications Windows coupées (Deep Work).")
        except OSError:
            logger.warning("Échec de la coupure des notifications Windows — ignoré.", exc_info=True)

    def restore(self) -> None:
        """Restaure la valeur de `ToastEnabled` précédant `suppress_all()`. No-op hors Windows."""
        if sys.platform != "win32":
            self._previous_value = None
            return

        import winreg

        value = _ENABLED if self._previous_value is None else self._previous_value
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, _KEY_PATH, 0, winreg.KEY_READ | winreg.KEY_WRITE
            ) as key:
                winreg.SetValueEx(key, _VALUE_NAME, 0, winreg.REG_DWORD, value)
            logger.info("Notifications Windows restaurées.")
        except OSError:
            logger.warning(
                "Échec de la restauration des notifications Windows — ignoré.", exc_info=True
            )
        finally:
            self._previous_value = None
