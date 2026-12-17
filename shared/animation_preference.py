"""Réglage système « Effets d'animation », une implémentation par OS (Strategy).

Lu par `OnboardingWizard` (voir `shared/launcher/onboarding_wizard.py`,
étape 3 de la passation) : si l'utilisateur a désactivé les animations au
niveau du système, les scènes de modules de la présentation s'affichent
directement dans leur état final, sans défilement automatique.

Windows : `SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION)`, lecture seule,
sans droit administrateur — la même bascule que « Afficher les animations
dans Windows » (Options d'ergonomie > Affichage). Linux : clé GNOME
`org.gnome.desktop.interface enable-animations` via `gsettings`, même choix
et mêmes limites que `modules/focus_guard/adapters/linux_notifications_gateway.py`
(YAGNI — pas de support spéculatif des autres bureaux). macOS : pas encore
implémenté, faute de Mac disponible pour vérifier un vrai comportement (voir
`shared/app_autostart.py`, même limitation documentée).

Best-effort et fail-open partout (`security.md`) : toute erreur reste un
`warning` loggé, jamais une exception qui remonterait jusqu'à l'UI — le
réglage est alors considéré activé par défaut (comportement le plus proche
de l'existant avant ce module).
"""

from __future__ import annotations

import logging
import platform
import subprocess
import sys
from typing import Protocol

logger = logging.getLogger(__name__)

_GNOME_SCHEMA = "org.gnome.desktop.interface"
_GNOME_KEY = "enable-animations"
_GNOME_DISABLED_VALUE = "false"
_GSETTINGS_TIMEOUT_S = 2
_SPI_GETCLIENTAREAANIMATION = 0x1042


class AnimationPreferenceGateway(Protocol):
    """Interroge le réglage système "Effets d'animation"."""

    def animations_enabled(self) -> bool:
        """Indique si le système autorise les effets d'animation de l'interface."""
        ...


class _WindowsAnimationGateway:
    """`SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION)`, lecture seule."""

    def animations_enabled(self) -> bool:
        # `_gateway()` n'instancie cette classe que sur Windows, mais la
        # garde explicite reste nécessaire pour `mypy --strict` (même raison
        # que `winreg` dans `app_autostart.py` : les stubs `ctypes.windll`
        # n'existent que sous `sys.platform == "win32"`).
        if sys.platform != "win32":
            return True

        import ctypes

        enabled = ctypes.c_int(1)
        try:
            succeeded = ctypes.windll.user32.SystemParametersInfoW(
                _SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0
            )
        except OSError:
            logger.warning(
                "Échec de la lecture du réglage d'animation Windows — ignoré.", exc_info=True
            )
            return True
        if not succeeded:
            return True
        return bool(enabled.value)


class _LinuxAnimationGateway:
    """Clé GNOME `enable-animations` via `gsettings`."""

    def animations_enabled(self) -> bool:
        try:
            result = subprocess.run(
                ["gsettings", "get", _GNOME_SCHEMA, _GNOME_KEY],
                capture_output=True,
                text=True,
                timeout=_GSETTINGS_TIMEOUT_S,
                check=True,
            )
            return result.stdout.strip() != _GNOME_DISABLED_VALUE
        except (OSError, subprocess.SubprocessError):
            logger.warning(
                "Échec de la lecture du réglage d'animation GNOME — ignoré.", exc_info=True
            )
            return True


class _MacAnimationGateway:
    """Pas encore implémenté : aucun Mac disponible, voir `app_autostart.py`."""

    def animations_enabled(self) -> bool:
        return True


def _gateway() -> AnimationPreferenceGateway:
    """Choisit l'implémentation selon l'OS courant (Strategy, voir `platform.system()`)."""
    system = platform.system()
    if system == "Windows":
        return _WindowsAnimationGateway()
    if system == "Linux":
        return _LinuxAnimationGateway()
    return _MacAnimationGateway()


def animations_enabled() -> bool:
    """Indique si le système autorise les effets d'animation de l'interface.

    Returns:
        `True` par défaut (fail-open) si le réglage ne peut pas être lu.
    """
    return _gateway().animations_enabled()
