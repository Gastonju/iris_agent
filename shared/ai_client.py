"""Accès à l'IA (Groq) : avec la clé personnelle du trousseau, sinon par le relais d'Iris.

Ceux qui reçoivent Iris n'ont aucune clé à entrer, et l'application n'en contient aucune :
le relais (`relay/worker.mjs`) est le seul à la connaître.
"""

from __future__ import annotations

from pathlib import Path

import groq

from shared.security.keyring_manager import get_api_key

# Toujours donnée au client : sinon un réglage du PC (`GROQ_BASE_URL`) détournerait les textes.
_GROQ_URL = "https://api.groq.com"
# Adresse donnée à la mise en ligne du relais. Jamais dans git, qui est public : n'importe qui
# userait les demandes d'Iris. Le paquet l'embarque à la même place (`iris_agent.spec`).
_RELAY_FILE = Path(__file__).resolve().parent.parent / "relay" / "address.txt"
# Le client Groq exige une clé ; le relais ignore celle-ci et met la vraie.
_NO_KEY = "iris"


def connect_to_ai(timeout_s: float) -> groq.Groq | None:
    """Prépare un client Groq.

    Args:
        timeout_s: Attente maximale d'une réponse.

    Returns:
        Le client, ou `None` sans clé personnelle ni relais.
    """
    api_key = get_api_key("groq")
    base_url = _GROQ_URL if api_key else _relay_url()
    if base_url is None:
        return None
    # Aucun nouvel essai automatique : il viderait la limite d'utilisation pour rien.
    return groq.Groq(
        api_key=api_key or _NO_KEY,
        base_url=base_url,
        timeout=timeout_s,
        max_retries=0,
    )


def _relay_url() -> str | None:
    try:
        address = _RELAY_FILE.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None
    # Jamais de texte en clair sur le réseau.
    return address if address.startswith("https://") else None
