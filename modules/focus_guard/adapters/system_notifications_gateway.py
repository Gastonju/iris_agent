"""Choisit l'implémentation de `SystemNotificationController` selon l'OS courant.

Strategy (voir `platform.system()`), même approche que `shared/app_autostart.py`
et `modules/focus_guard/window_watcher.py` : les modules appelants (ici
`FocusGuard`) dépendent du port `SystemNotificationController`, jamais d'un
adapter concret importé directement (Dependency Inversion).
"""

from __future__ import annotations

import platform

from modules.focus_guard.adapters.linux_notifications_gateway import LinuxNotificationsGateway
from modules.focus_guard.adapters.mac_notifications_gateway import MacNotificationsGateway
from modules.focus_guard.adapters.windows_notifications_gateway import WindowsNotificationsGateway
from modules.focus_guard.use_cases.system_notification_controller import (
    SystemNotificationController,
)


def system_notifications_gateway() -> SystemNotificationController:
    """Retourne l'implémentation réelle adaptée à l'OS courant.

    Returns:
        `WindowsNotificationsGateway` sur Windows, `LinuxNotificationsGateway`
        sur Linux, `MacNotificationsGateway` (no-op) ailleurs.
    """
    system = platform.system()
    if system == "Windows":
        return WindowsNotificationsGateway()
    if system == "Linux":
        return LinuxNotificationsGateway()
    return MacNotificationsGateway()
