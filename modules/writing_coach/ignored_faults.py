"""Fautes que l'utilisateur ne veut plus voir, gardées d'un lancement à l'autre.

Leurs clés contiennent ses mots, ou le nom de la personne à qui il écrit (« TON:Madame Laurent ») :
la liste est donc chiffrée dans le fichier des réglages.
"""

from __future__ import annotations

import json
import logging

from modules.writing_coach.watcher import ATTACHMENT_KEY
from shared.app_settings import SettingsStore
from shared.security.sealed_text import seal, unseal

logger = logging.getLogger(__name__)

_SETTING = "writing_coach_ignored"
_KEY_NAME = "writing_coach_ignored_key"


def load_ignored(settings: SettingsStore) -> tuple[str, ...]:
    """Lit la liste, vide si elle manque ou ne s'ouvre pas.

    Une liste écrite en clair par un Iris plus ancien est chiffrée au passage.
    """
    saved = settings.get(_SETTING)
    if isinstance(saved, str):
        return _keys(_parsed(unseal(saved, _KEY_NAME)))
    keys = _keys(saved)
    if saved:
        save_ignored(settings, keys)
    return keys


def save_ignored(settings: SettingsStore, keys: tuple[str, ...]) -> None:
    """Remplace la liste. Trousseau muet : rien n'est écrit, elle vaut jusqu'à la fermeture."""
    sealed: object = seal(json.dumps(keys), _KEY_NAME) if keys else []
    if sealed is None:
        logger.warning("Fautes ignorées non enregistrées : trousseau indisponible.")
        return
    settings.set(_SETTING, sealed)


def _parsed(text: str | None) -> object:
    try:
        return json.loads(text or "null")
    except ValueError:
        return None


def _keys(saved: object) -> tuple[str, ...]:
    if not isinstance(saved, list):
        return ()
    # Avant, ignorer une pièce jointe valait pour tous les mails : cette clé ne compte plus.
    return tuple(key for key in saved if isinstance(key, str) and key != ATTACHMENT_KEY)
