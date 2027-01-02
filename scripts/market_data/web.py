"""Téléchargement borné, pour les sources de la tâche de nuit."""

from __future__ import annotations

import http.client
import logging
import lzma
import threading
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from tempfile import SpooledTemporaryFile
from typing import IO, Any
from urllib.parse import urlencode, urlsplit

logger = logging.getLogger(__name__)

# Tout ce que `zipfile` et `gzip` lèvent en ouvrant ou en lisant un fichier abîmé. Une seule de ces
# erreurs oubliée par une source arrête toute la nuit.
DAMAGED_ARCHIVE = (
    zipfile.BadZipFile,
    zlib.error,
    lzma.LZMAError,
    EOFError,
    OSError,
    NotImplementedError,
    RuntimeError,
)

_TIMEOUT_S = 60
# Un site qui envoie au compte-gouttes ne dépasse jamais le délai d'une lecture. Le plus gros
# fichier, celui de la SEC, arrive en quelques minutes.
_LONGEST_DOWNLOAD_S = 1_800
# Après deux fichiers trop lents, un site n'est plus demandé : à treize fichiers, celui d'Euronext
# prendrait plus que les 350 minutes accordées à la nuit entière.
_MOST_SLOW_FILES = 2
_ATTEMPTS = 4
_FIRST_WAIT_S = 5
# Un site qui demande d'attendre plus longtemps ne répondra pas cette nuit.
_LONGEST_WAIT_S = 120
_CHUNK_BYTES = 1 << 20
# Au-delà, le fichier passe sur le disque : celui de la SEC dépasse le gigaoctet.
_MEMORY_BYTES = 200_000_000
_USER_AGENT = "market-data-job/1.0"
_HTTPS_PORT = 443
# Écart entre deux demandes au même site, toutes tâches confondues. La SEC refuse au-delà de dix
# par seconde, et bloque alors l'adresse : cinq laissent de la marge. L'agence de l'énergie n'en
# veut pas plusieurs dans la même seconde.
_SPACING_S = {"www.sec.gov": 0.2, "data.sec.gov": 0.2, "ir.eia.gov": 2.0}


class DownloadError(Exception):
    """La source n'a pas donné le fichier attendu."""


class MissingFileError(DownloadError):
    """La source répond que ce fichier n'existe pas."""


@dataclass(frozen=True)
class Usage:
    """Ce qu'un site a coûté cette nuit."""

    requests: int = 0
    bytes: int = 0


class _Traffic:
    """Rythme et volume des demandes, partagés par toutes les tâches du programme."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next: dict[str, float] = {}
        self._usage: dict[str, Usage] = defaultdict(Usage)
        self._slow_files: dict[str, int] = defaultdict(int)

    def wait_turn(self, host: str) -> None:
        """Attend que ce site puisse recevoir une demande de plus."""
        with self._lock:
            now = time.monotonic()
            turn = max(now, self._next.get(host, now))
            self._next[host] = turn + _SPACING_S.get(host, 0.0)
        if turn > now:
            time.sleep(turn - now)

    def count(self, host: str, *, requests: int = 0, size: int = 0) -> None:
        """Ajoute une demande ou des octets reçus."""
        with self._lock:
            known = self._usage[host]
            self._usage[host] = Usage(known.requests + requests, known.bytes + size)

    def note_slow_file(self, host: str) -> None:
        """Retient qu'un fichier de ce site n'est pas arrivé à temps."""
        with self._lock:
            self._slow_files[host] += 1

    def is_too_slow(self, host: str) -> bool:
        """Vrai si ce site ne vaut plus la peine d'être demandé cette nuit."""
        with self._lock:
            return self._slow_files[host] >= _MOST_SLOW_FILES

    def usage(self) -> dict[str, Usage]:
        """Total de chaque site depuis le début."""
        with self._lock:
            return dict(self._usage)


_traffic = _Traffic()


def usage() -> dict[str, Usage]:
    """Demandes envoyées et octets reçus, par site, depuis le début du programme."""
    return _traffic.usage()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Ne suit aucune redirection : elle devient une réponse refusée, comme une page absente.

    Si une source déménage, son adresse se corrige ici, à la main.
    """

    def redirect_request(
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> None:
        """Laisse la redirection sans suite."""


class _RedirectToItself(urllib.request.HTTPRedirectHandler):
    """Suit un site qui renvoie vers une adresse signée, sans jamais en sortir."""

    max_redirections = 1

    def __init__(self, host: str) -> None:
        self._host = host

    def redirect_request(
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        """Refuse toute adresse d'un autre site. C'est une demande de plus, à son tour."""
        # Ce qui accompagne un renvoi ne sert à rien, et rien n'en borne la taille ni la durée.
        fp.close()
        _check_address(newurl, self._host)
        _traffic.wait_turn(self._host)
        _traffic.count(self._host, requests=1)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(
    url: str,
    host: str,
    max_bytes: int,
    contact: str = "",
    key: str = "",
    key_parameter: str = "",
    redirects_to_itself: bool = False,
) -> IO[bytes]:
    """Télécharge un fichier, avec quelques essais de plus en plus espacés.

    Args:
        url: Adresse du fichier. Elle peut venir d'une réponse, donc elle est contrôlée.
        host: Seul site accepté. Il vient toujours d'une constante du programme, jamais d'une
            réponse.
        max_bytes: Taille au-delà de laquelle le fichier est refusé.
        contact: Adresse e-mail à donner aux sites qui l'exigent d'un programme.
        key: Clé d'accès, envoyée dans l'en-tête et non dans l'adresse, qui finit dans les
            journaux.
        key_parameter: Pour un site qui n'accepte la clé que dans l'adresse, nom sous lequel il
            l'attend. Elle y est ajoutée au dernier moment : ni les journaux ni les erreurs de ce
            programme ne la contiennent.
        redirects_to_itself: Vrai pour un site qui renvoie vers une autre de ses adresses. Une seule
            redirection est alors suivie. Sinon, aucune.

    Returns:
        Le fichier, effacé tout seul une fois fermé.

    Raises:
        MissingFileError: Le fichier n'existe pas.
        DownloadError: Adresse refusée, fichier trop gros, source injoignable ou trop lente.
    """
    _check_address(url, host)
    if _traffic.is_too_slow(host):
        raise DownloadError(f"{host} trop lent, laissé de côté cette nuit")
    wait = float(_FIRST_WAIT_S)
    for attempt in range(1, _ATTEMPTS + 1):
        asked_wait = None
        try:
            opener = urllib.request.build_opener(
                _RedirectToItself(host) if redirects_to_itself else _NoRedirect
            )
            return _download_once(opener, url, host, max_bytes, contact, key, key_parameter)
        except urllib.error.HTTPError as error:
            # Une demande refusée le sera encore : seule une panne, ou un site qui demande de
            # ralentir, mérite un autre essai.
            if not _is_temporary(error.code):
                refusal = MissingFileError if error.code == http.client.NOT_FOUND else DownloadError
                raise refusal(f"réponse {error.code} de {host}") from error
            asked_wait = _retry_after(error.headers)
            reason = f"réponse {error.code}"
        except (OSError, http.client.HTTPException) as error:
            reason = type(error).__name__
        logger.warning("%s : %s (essai %d sur %d)", host, reason, attempt, _ATTEMPTS)
        if asked_wait is not None and asked_wait > _LONGEST_WAIT_S:
            raise DownloadError(f"{host} demande d'attendre {asked_wait:.0f} secondes")
        if attempt < _ATTEMPTS:
            time.sleep(max(wait, asked_wait or 0.0))
            wait *= 2
    raise DownloadError(f"{host} injoignable")


def _is_temporary(code: int) -> bool:
    return code == http.client.TOO_MANY_REQUESTS or code >= http.client.INTERNAL_SERVER_ERROR


def _retry_after(headers: Any) -> float | None:
    """Attente demandée par le site, en secondes : un nombre, ou une date."""
    text = str(headers.get("Retry-After") or "").strip() if headers else ""
    if text.isdecimal():
        return float(text)
    try:
        moment = parsedate_to_datetime(text)
    except (ValueError, OverflowError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return max(0.0, (moment - datetime.now(UTC)).total_seconds())


def _check_address(url: str, host: str) -> None:
    """Refuse tout ce qui n'est pas une adresse ordinaire du site attendu.

    Raises:
        DownloadError: Autre site, autre protocole, autre port, ou identifiants dans l'adresse.
    """
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as error:
        raise DownloadError(f"adresse refusée, {host} attendu") from error
    if (
        parts.scheme != "https"
        or parts.hostname != host
        or port not in (None, _HTTPS_PORT)
        or parts.username is not None
        or parts.password is not None
    ):
        raise DownloadError(f"adresse refusée, {host} attendu")


def _download_once(
    opener: urllib.request.OpenerDirector,
    url: str,
    host: str,
    max_bytes: int,
    contact: str,
    key: str,
    key_parameter: str,
) -> IO[bytes]:
    headers = {"User-Agent": f"{_USER_AGENT} {contact}".strip()}
    if key_parameter:
        url += f"{'&' if urlsplit(url).query else '?'}{urlencode({key_parameter: key})}"
    elif key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(url, headers=headers)  # noqa: S310
    _traffic.wait_turn(host)
    _traffic.count(host, requests=1)
    content = SpooledTemporaryFile(_MEMORY_BYTES)
    deadline = time.monotonic() + _LONGEST_DOWNLOAD_S
    with opener.open(request, timeout=_TIMEOUT_S) as answer:
        _check_address(answer.url, host)
        expected = _announced_bytes(answer.headers)
        if expected is not None and expected > max_bytes:
            raise DownloadError(f"fichier trop gros sur {host}")
        # `read` attendrait le morceau entier : l'heure ne serait plus regardée.
        while chunk := answer.read1(_CHUNK_BYTES):
            content.write(chunk)
            _traffic.count(host, size=len(chunk))
            if content.tell() > max_bytes:
                raise DownloadError(f"fichier trop gros sur {host}")
            if time.monotonic() > deadline:
                _traffic.note_slow_file(host)
                raise DownloadError(f"{host} trop lent")
    # Une connexion coupée ne lève pas d'erreur toute seule quand on lit par morceaux.
    if expected is not None and content.tell() != expected:
        raise ConnectionError("fichier coupé")
    content.seek(0)
    return content


def _announced_bytes(headers: Any) -> int | None:
    text = str(headers.get("Content-Length") or "") if headers else ""
    return int(text) if text.isdecimal() else None
