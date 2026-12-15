"""Lancement d'Iris au démarrage du système, une implémentation par OS (Strategy).

Windows : clé de registre `...\\CurrentVersion\\Run` (même clé que la plupart
des apps grand public — OneDrive, Discord...), simple valeur `REG_SZ`, aucun
droit administrateur requis. Linux : fichier `.desktop` XDG dans
`~/.config/autostart/` (spécification freedesktop.org, respectée par GNOME,
KDE, XFCE...). macOS : pas encore implémenté — aucun Mac disponible pour
vérifier un vrai comportement `launchd` (voir `projet.md`, roadmap
multi-plateforme) ; `_MacAutostartGateway` reste un no-op volontaire en
attendant.

Pas encore de build PyInstaller (voir `projet.md`, roadmap « Packaging ») :
la commande enregistrée pointe directement vers l'interpréteur Python du venv
courant et le chemin absolu de `main.py` — à remplacer par le chemin du futur
exécutable une fois le packaging fait, sur chaque OS.
"""

from __future__ import annotations

import logging
import platform
import sys
from pathlib import Path
from typing import Protocol

logger = logging.getLogger(__name__)

_WINDOWS_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_WINDOWS_VALUE_NAME = "IrisAgent"

_LINUX_AUTOSTART_DIR = Path.home() / ".config" / "autostart"
_LINUX_DESKTOP_FILE_NAME = "iris-agent.desktop"


class AutostartGateway(Protocol):
    """Active/désactive et interroge le lancement d'Iris au démarrage du système."""

    def is_enabled(self) -> bool:
        """Indique si Iris est actuellement configuré pour se lancer au démarrage."""
        ...

    def set_enabled(self, enabled: bool) -> None:
        """Active ou désactive le lancement d'Iris au démarrage.

        Args:
            enabled: `True` pour activer, `False` pour désactiver.
        """
        ...


def _main_script_path() -> Path:
    """Chemin absolu de `main.py`, commun aux implémentations."""
    return Path(__file__).resolve().parent.parent / "main.py"


class _WindowsAutostartGateway:
    """Registre `HKEY_CURRENT_USER\\...\\Run`.

    Best-effort et fail-open (`security.md`) : toute erreur reste un
    `warning` loggé, jamais une exception qui remonterait jusqu'à l'UI.
    """

    def _launch_command(self) -> str:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        return f'"{pythonw}" "{_main_script_path()}"'

    def is_enabled(self) -> bool:
        # `_gateway()` n'instancie cette classe que sur Windows, mais la
        # garde explicite reste nécessaire : `winreg` n'a de stubs typeshed
        # (contrairement à `win32gui`/`win32process`, déjà `Any` partout via
        # `ignore_missing_imports`) que sous `sys.platform == "win32"` — sans
        # elle, `mypy --platform linux/darwin` échoue (cette classe est
        # statiquement atteignable, mypy ignore le dispatch à l'exécution).
        if sys.platform != "win32":
            return False

        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, _WINDOWS_KEY_PATH, 0, winreg.KEY_READ
            ) as key:
                winreg.QueryValueEx(key, _WINDOWS_VALUE_NAME)
            return True
        except OSError:
            return False

    def set_enabled(self, enabled: bool) -> None:
        if sys.platform != "win32":
            return

        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                _WINDOWS_KEY_PATH,
                0,
                winreg.KEY_READ | winreg.KEY_WRITE,
            ) as key:
                if enabled:
                    winreg.SetValueEx(
                        key, _WINDOWS_VALUE_NAME, 0, winreg.REG_SZ, self._launch_command()
                    )
                    logger.info("Lancement au démarrage de Windows activé.")
                else:
                    try:
                        winreg.DeleteValue(key, _WINDOWS_VALUE_NAME)
                    except FileNotFoundError:
                        pass
                    logger.info("Lancement au démarrage de Windows désactivé.")
        except OSError:
            logger.warning(
                "Échec de la modification du lancement au démarrage de Windows — ignoré.",
                exc_info=True,
            )


class _LinuxAutostartGateway:
    """Fichier `.desktop` XDG dans `~/.config/autostart/`.

    Présence du fichier = activé, absence = désactivé — même sémantique de
    toggle simple que le registre Windows. Best-effort et fail-open
    (`security.md`) : toute erreur I/O reste un `warning` loggé.
    """

    def _desktop_file_path(self) -> Path:
        return _LINUX_AUTOSTART_DIR / _LINUX_DESKTOP_FILE_NAME

    def _desktop_entry_content(self) -> str:
        command = f'"{sys.executable}" "{_main_script_path()}"'
        return (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Iris Agent\n"
            f"Exec={command}\n"
            "Hidden=false\n"
            "X-GNOME-Autostart-enabled=true\n"
        )

    def is_enabled(self) -> bool:
        return self._desktop_file_path().is_file()

    def set_enabled(self, enabled: bool) -> None:
        try:
            if enabled:
                _LINUX_AUTOSTART_DIR.mkdir(parents=True, exist_ok=True)
                self._desktop_file_path().write_text(
                    self._desktop_entry_content(), encoding="utf-8"
                )
                logger.info("Lancement au démarrage de Linux activé.")
            else:
                self._desktop_file_path().unlink(missing_ok=True)
                logger.info("Lancement au démarrage de Linux désactivé.")
        except OSError:
            logger.warning(
                "Échec de la modification du lancement au démarrage de Linux — ignoré.",
                exc_info=True,
            )


class _MacAutostartGateway:
    """Pas encore implémenté : aucun Mac disponible pour vérifier un vrai `launchd`.

    No-op volontaire (toujours désactivé, `set_enabled` ignoré) plutôt qu'une
    implémentation non testable — voir `projet.md`, roadmap multi-plateforme.
    """

    def is_enabled(self) -> bool:
        return False

    def set_enabled(self, enabled: bool) -> None:
        del enabled


def _gateway() -> AutostartGateway:
    """Choisit l'implémentation selon l'OS courant (Strategy, voir `platform.system()`)."""
    system = platform.system()
    if system == "Windows":
        return _WindowsAutostartGateway()
    if system == "Linux":
        return _LinuxAutostartGateway()
    return _MacAutostartGateway()


def is_autostart_enabled() -> bool:
    """Indique si Iris est actuellement configuré pour se lancer au démarrage du système."""
    return _gateway().is_enabled()


def set_autostart_enabled(enabled: bool) -> None:
    """Active ou désactive le lancement d'Iris au démarrage du système.

    Args:
        enabled: `True` pour activer, `False` pour désactiver.
    """
    _gateway().set_enabled(enabled)
