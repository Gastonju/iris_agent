"""Va chercher un fichier sur un site : le PDF ou la page que l'utilisateur a sous les yeux.

Sans son compte ni ses cookies : une page qui demande un mot de passe reste fermée. L'adresse
n'est donnée qu'au site lui-même, et jamais écrite dans un log. Rien n'est écrit sur le disque.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
import time
from dataclasses import dataclass, field
from threading import Event

import httpx

from shared.web_address import split_address

logger = logging.getLogger(__name__)

_USER_AGENT = "Iris/1.0"
# Wikipédia refuse un programme qui ne dit pas où joindre son auteur (https://w.wiki/4wJS).
_CONTACT_USER_AGENT = "Iris/1.0 (https://github.com/Gastonju/iris_agent)"
_CONTACT_SITES = ("wikipedia.org", "wikimedia.org")
_TIMEOUT_S = 10.0
# Un site lent, morceau par morceau, ne doit pas retenir Iris.
_DEADLINE_S = 30.0
_MAX_PDF_BYTES = 50_000_000
_PDF_START = b"%PDF-"
_MAX_REDIRECTS = 5
_PORTS = {"http": 80, "https": 443}


@dataclass(frozen=True)
class WebFile:
    """Fichier reçu. `address` est celle d'arrivée, après les renvois du site."""

    address: str = field(repr=False)
    data: bytes = field(repr=False)


def web_pdf(address: str, cancelled: Event | None = None) -> bytes | None:
    """Contenu d'un PDF, `None` si le site ne le donne pas : il demande souvent un compte."""
    file = web_file(address, _MAX_PDF_BYTES, cancelled, start=_PDF_START)
    return None if file is None else file.data


def web_file(
    address: str,
    max_bytes: int,
    cancelled: Event | None = None,
    *,
    start: bytes = b"",
    deadline_s: float = _DEADLINE_S,
) -> WebFile | None:
    """Télécharge un fichier en mémoire. Bloquant : jamais sur le fil Qt.

    Args:
        address: Adresse `http` ou `https`.
        max_bytes: Un fichier plus lourd est abandonné.
        cancelled: Arrête le téléchargement.
        start: Un fichier qui ne commence pas ainsi est abandonné sans attendre la suite.
        deadline_s: Durée totale au plus, même si le site répond petit à petit.

    Returns:
        `None` si le site refuse, ne répond pas, ou se trouve sur le réseau de l'utilisateur.
    """
    cancelled = cancelled or Event()
    deadline = time.monotonic() + deadline_s
    try:
        with _client() as client:
            for _ in range(_MAX_REDIRECTS + 1):
                if cancelled.is_set() or not _is_public(address):
                    return None
                with client.stream("GET", address, headers=_introduction(address)) as answer:
                    if answer.next_request is not None:
                        address = str(answer.next_request.url)
                        continue
                    if answer.status_code != httpx.codes.OK:
                        logger.info("Fichier refusé par son site : %d.", answer.status_code)
                        return None
                    data = bytearray()
                    for chunk in answer.iter_bytes():
                        data += chunk
                        too_late = time.monotonic() > deadline or cancelled.is_set()
                        is_other = not data.startswith(start) and len(data) >= len(start)
                        if too_late or is_other or len(data) > max_bytes:
                            return None
                    return WebFile(address, bytes(data)) if data.startswith(start) else None
    # `ValueError` : adresse que `httpx` ne sait pas écrire.
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
        logger.info("Site injoignable : %s.", type(error).__name__)
    return None


def _client() -> httpx.Client:
    return httpx.Client(timeout=_TIMEOUT_S)


def _introduction(address: str) -> dict[str, str]:
    """Comment Iris se présente à un site. Jamais rien sur l'utilisateur."""
    host = split_address(address).hostname or ""
    wants_contact = any(host == site or host.endswith(f".{site}") for site in _CONTACT_SITES)
    return {"User-Agent": _CONTACT_USER_AGENT if wants_contact else _USER_AGENT}


def _is_public(address: str) -> bool:
    """Faux pour un appareil du réseau de l'utilisateur : une page piégée pourrait le viser."""
    parts = split_address(address)
    if parts.scheme not in _PORTS or not parts.hostname:
        return False
    try:
        port = parts.port or _PORTS[parts.scheme]
        found = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
    except (OSError, ValueError):
        return False
    hosts = [str(host[4][0]).partition("%")[0] for host in found]
    return bool(hosts) and all(ipaddress.ip_address(host).is_global for host in hosts)
