"""Lancement d'Iris au démarrage de Windows, via le registre (`HKEY_CURRENT_USER`).

Même clé `...\\CurrentVersion\\Run` que la plupart des apps grand public
(OneDrive, Discord...) : simple valeur `REG_SZ`, prend effet au prochain
démarrage, aucun droit administrateur requis. Pas encore de build PyInstaller
(voir `projet.md`, roadmap « Packaging ») : la commande enregistrée pointe
directement vers l'interpréteur Python du venv courant (`pythonw.exe`, sans
fenêtre de console) et le chemin absolu de `main.py` — à remplacer par le
chemin du futur `.exe` une fois le packaging fait.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_VALUE_NAME = "IrisAgent"


def _launch_command() -> str:
    """Commande à enregistrer pour relancer Iris au démarrage de Windows."""
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    main_script = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{pythonw}" "{main_script}"'


def is_autostart_enabled() -> bool:
    """Indique si Iris est actuellement configuré pour se lancer au démarrage de Windows.

    Toujours `False` hors Windows : pas encore d'implémentation macOS
    (`launchd`)/Linux (autostart XDG) — roadmap multi-plateforme, voir
    `projet.md`. La condition `sys.platform` (reconnue par mypy comme
    spéciale, voir sa doc sur les vérifications de plateforme) rend le
    reste de la fonction inatteignable hors Windows, pour ne jamais
    type-checker un appel `winreg` sur un OS où ce module n'existe pas.
    """
    if sys.platform != "win32":
        return False

    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _KEY_PATH, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, _VALUE_NAME)
        return True
    except OSError:
        return False


def set_autostart_enabled(enabled: bool) -> None:
    """Active ou désactive le lancement d'Iris au démarrage de Windows.

    Best-effort et fail-open (`security.md`) : toute erreur reste un
    `warning` loggé, jamais une exception qui remonterait jusqu'à l'UI.

    Args:
        enabled: `True` pour activer, `False` pour désactiver.
    """
    if sys.platform != "win32":
        return

    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _KEY_PATH, 0, winreg.KEY_READ | winreg.KEY_WRITE
        ) as key:
            if enabled:
                winreg.SetValueEx(key, _VALUE_NAME, 0, winreg.REG_SZ, _launch_command())
                logger.info("Lancement au démarrage de Windows activé.")
            else:
                try:
                    winreg.DeleteValue(key, _VALUE_NAME)
                except FileNotFoundError:
                    pass
                logger.info("Lancement au démarrage de Windows désactivé.")
    except OSError:
        logger.warning(
            "Échec de la modification du lancement au démarrage de Windows — ignoré.",
            exc_info=True,
        )
