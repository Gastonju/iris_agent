"""Lancement d'Iris au démarrage du système, une implémentation par OS (Strategy).

Windows : clé de registre `...\\CurrentVersion\\Run` (même clé que la plupart
des apps grand public — OneDrive, Discord...), simple valeur `REG_SZ`, aucun
droit administrateur requis. Linux : fichier `.desktop` XDG dans
`~/.config/autostart/` (spécification freedesktop.org, respectée par GNOME,
KDE, XFCE...). macOS : pas encore implémenté — aucun Mac disponible pour
vérifier un vrai comportement `launchd` (voir `projet.md`, roadmap
multi-plateforme) ; `_MacAutostartGateway` reste un no-op volontaire en
attendant.

Build PyInstaller (Linux, voir `packaging/linux/`) : `_launch_command()` détecte
`sys.frozen` (attribut posé par PyInstaller à l'exécution d'un exécutable
gelé) et pointe alors directement vers `sys.executable` — l'exécutable
autonome lui-même, pas l'interpréteur Python. En développement (venv), elle
relance l'interpréteur sur le chemin de `main.py`, comme avant.
"""

from __future__ import annotations

import logging
import platform
import sys
from pathlib import Path
from typing import Protocol

from shared.app_paths import app_data_dir

logger = logging.getLogger(__name__)

_WINDOWS_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_WINDOWS_VALUE_NAME = "IrisAgent"

_LINUX_AUTOSTART_DIR = Path.home() / ".config" / "autostart"
_LINUX_DESKTOP_FILE_NAME = "iris-agent.desktop"

# Marqueur du 1er lancement (voir `ensure_autostart_default_on_first_run`) :
# distingue "jamais configuré" (active par défaut) de "l'utilisateur l'a
# explicitement désactivé depuis les réglages" (ne jamais le réactiver tout
# seul).
_AUTOSTART_DEFAULT_MARKER_NAME = ".autostart_default_applied"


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


def _launch_command(*, windows_no_console: bool) -> str:
    """Commande pour relancer Iris, adaptée à un process packagé (PyInstaller) ou non.

    Args:
        windows_no_console: `True` pour relancer via `pythonw.exe` plutôt que
            `python.exe` en développement sur Windows (évite une fenêtre de
            console parasite au démarrage) — sans effet une fois packagé ou
            hors Windows.

    Returns:
        La commande complète, déjà entre guillemets si besoin.
    """
    if getattr(sys, "frozen", False):
        # PyInstaller pose cet attribut à l'exécution : `sys.executable`
        # pointe alors déjà vers l'exécutable autonome, pas l'interpréteur
        # Python — pas besoin de repasser par `main.py`.
        return f'"{sys.executable}"'
    if windows_no_console and sys.platform == "win32":
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        return f'"{pythonw}" "{_main_script_path()}"'
    return f'"{sys.executable}" "{_main_script_path()}"'


class _WindowsAutostartGateway:
    """Registre `HKEY_CURRENT_USER\\...\\Run`.

    Best-effort et fail-open (`security.md`) : toute erreur reste un
    `warning` loggé, jamais une exception qui remonterait jusqu'à l'UI.
    """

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
                        key,
                        _WINDOWS_VALUE_NAME,
                        0,
                        winreg.REG_SZ,
                        _launch_command(windows_no_console=True),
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
        command = _launch_command(windows_no_console=False)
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


def ensure_autostart_default_on_first_run(*, marker_path: Path | None = None) -> None:
    """Active le lancement au démarrage par défaut, une seule fois, à la toute première exécution.

    À appeler au lancement de l'app (`main()`). Le marqueur distingue "jamais
    configuré" de "l'utilisateur l'a explicitement désactivé depuis les
    réglages" : sans lui, chaque lancement réactiverait l'autostart même
    après un refus explicite, en ignorant ce choix (retour de Gaston,
    2026-12-16 : "par defaut mettre lancer l'app au demarrage").

    Args:
        marker_path: Fichier marqueur à utiliser (remplaçable en test, pour
            ne jamais toucher le vrai dossier de données). `None` (défaut en
            usage réel) utilise le marqueur sous `app_data_dir()`.
    """
    path = (
        marker_path if marker_path is not None else app_data_dir() / _AUTOSTART_DEFAULT_MARKER_NAME
    )
    if path.exists():
        return
    set_autostart_enabled(True)
    path.touch()
