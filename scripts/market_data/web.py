"""Téléchargement borné, pour les sources de la tâche de nuit."""

from __future__ import annotations

import http.client
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from tempfile import SpooledTemporaryFile
from typing import IO, Any
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

_TIMEOUT_S = 60
_ATTEMPTS = 3
_WAIT_S = 5
_CHUNK_BYTES = 1 << 20
# Au-delà, le fichier passe sur le disque : celui de la SEC dépasse le gigaoctet.
_MEMORY_BYTES = 200_000_000
_USER_AGENT = "market-data-job/1.0"


class DownloadError(Exception):
    """La source n'a pas donné le fichier attendu."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse toute redirection : une clé ne doit jamais suivre la demande sur un autre site."""

    def redirect_request(self, *_: Any) -> None:
        """Laisse la redirection sans suite : elle devient une réponse refusée."""


def download(url: str, host: str, max_bytes: int, contact: str = "", key: str = "") -> IO[bytes]:
    """Télécharge un fichier, avec quelques essais.

    Args:
        url: Adresse du fichier. Elle peut venir d'une réponse, donc elle est contrôlée.
        host: Seul site accepté, y compris après une redirection.
        max_bytes: Taille au-delà de laquelle le fichier est refusé.
        contact: Adresse e-mail à donner aux sites qui l'exigent d'un programme.
        key: Clé d'accès, envoyée dans l'en-tête et jamais dans l'adresse, qui finit dans les
            journaux.

    Returns:
        Le fichier, effacé tout seul une fois fermé.

    Raises:
        DownloadError: Adresse refusée, fichier trop gros ou source injoignable.
    """
    _check_address(url, host)
    for attempt in range(1, _ATTEMPTS + 1):
        try:
            return _download_once(url, host, max_bytes, contact, key)
        except urllib.error.HTTPError as error:
            # Une demande refusée le sera encore : seule une panne mérite un autre essai.
            if error.code < http.client.INTERNAL_SERVER_ERROR:
                raise DownloadError(f"réponse {error.code} de {host}") from error
            reason = f"réponse {error.code}"
        except (OSError, http.client.HTTPException) as error:
            reason = type(error).__name__
        logger.warning("%s : %s (essai %d sur %d)", host, reason, attempt, _ATTEMPTS)
        if attempt < _ATTEMPTS:
            time.sleep(_WAIT_S)
    raise DownloadError(f"{host} injoignable")


def _check_address(url: str, host: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != host:
        raise DownloadError(f"adresse refusée, {host} attendu")


def _download_once(url: str, host: str, max_bytes: int, contact: str, key: str) -> IO[bytes]:
    headers = {"User-Agent": f"{_USER_AGENT} {contact}".strip()}
    ask: Callable[..., Any] = urllib.request.urlopen
    if key:
        headers["Authorization"] = f"Bearer {key}"
        ask = urllib.request.build_opener(_NoRedirect).open
    request = urllib.request.Request(url, headers=headers)  # noqa: S310
    content = SpooledTemporaryFile(_MEMORY_BYTES)
    with ask(request, timeout=_TIMEOUT_S) as answer:
        _check_address(answer.url, host)
        while chunk := answer.read(_CHUNK_BYTES):
            content.write(chunk)
            if content.tell() > max_bytes:
                raise DownloadError(f"fichier trop gros sur {host}")
    content.seek(0)
    return content
