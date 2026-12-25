"""Connexion à un compte dans le navigateur de l'utilisateur (OAuth 2.0, avec PKCE).

Iris ne voit jamais le mot de passe. Le navigateur revient sur une adresse de cet ordinateur,
ouverte le temps de la connexion.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from collections.abc import Callable
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import cast
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from modules.planner.adapters.account_access import Grant, ask_for_grant
from modules.planner.adapters.provider import Identity, Provider
from modules.planner.use_cases.sync_agenda import AgendaError
from shared.i18n import tr

_TIME_LIMIT_S = 300
_WAIT_S = 0.3
_SECRET_BYTES = 48


class SignInRefusedError(AgendaError):
    """L'utilisateur a refusé, a annulé, ou n'a pas répondu."""


class MissingAccessError(AgendaError):
    """L'utilisateur a décoché un des accès, dont Iris a besoin."""


def sign_in(
    provider: Provider,
    identity: Identity,
    client: Callable[[], httpx.Client],
    open_browser: Callable[[str], object],
    is_cancelled: Callable[[], bool],
) -> Grant:
    """Ouvre la page de connexion, et attend la réponse. À appeler hors du fil Qt.

    Args:
        provider: Service.
        identity: Iris auprès de ce service.
        client: Donne le client réseau.
        open_browser: Ouvre une adresse dans le navigateur.
        is_cancelled: Devient vrai si l'utilisateur renonce.

    Returns:
        L'accès accordé.

    Raises:
        AgendaError: Pas d'accès.
        OSError: Cet ordinateur refuse d'ouvrir l'adresse de retour.
    """
    verifier, state = secrets.token_urlsafe(_SECRET_BYTES), secrets.token_urlsafe(_SECRET_BYTES)
    # 127.0.0.1 : personne d'autre sur le réseau ne peut s'y adresser.
    with _ReturnServer(("127.0.0.1", 0), _ReturnHandler) as server:
        server.state = state
        return_url = f"http://{provider.return_host}:{server.server_port}"
        question = {
            "client_id": identity.client_id,
            "redirect_uri": return_url,
            "response_type": "code",
            "scope": " ".join(provider.scopes),
            "state": state,
            "code_challenge": _challenge(verifier),
            "code_challenge_method": "S256",
            **provider.extra,
        }
        open_browser(f"{provider.authorize_url}?{urlencode(question)}")
        code = _wait_for_code(server, is_cancelled)
    grant = ask_for_grant(
        provider,
        identity,
        client(),
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": return_url,
            "code_verifier": verifier,
        },
    )
    if not grant.refresh_token or not _has_every_scope(provider, grant.scope):
        raise MissingAccessError("accès incomplet")
    return grant


class _ReturnServer(HTTPServer):
    """Reçoit une seule réponse utile."""

    timeout = _WAIT_S
    # Sous Windows, un autre programme pourrait sinon s'installer sur la même adresse.
    allow_reuse_address = False
    state = ""
    code: str | None = None
    is_refused = False


class _ReturnHandler(BaseHTTPRequestHandler):
    # Une connexion ouverte sans rien envoyer ne doit pas tout bloquer.
    timeout = 5

    def do_GET(self) -> None:  # noqa: N802 - convention http.server
        """Lit la réponse du service, et dit à l'utilisateur de revenir dans Iris."""
        server = cast(_ReturnServer, self.server)
        answer = parse_qs(urlsplit(self.path).query)
        state = answer.get("state", [""])[0]
        # Une réponse sans le bon numéro ne vient pas de la page ouverte par Iris.
        if not hmac.compare_digest(state.encode(), server.state.encode()):
            self.send_error(404)
            return
        server.code = answer.get("code", [None])[0]
        server.is_refused = server.code is None
        message = tr("C'est fait. Tu peux fermer cette page et revenir dans Iris.")
        if server.is_refused:
            message = tr("Iris n'est pas connectée. Tu peux fermer cette page.")
        page = f'<!doctype html><meta charset="utf-8"><title>Iris</title><p>{escape(message)}</p>'
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(page.encode())

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - http.server
        """N'écrit rien : l'adresse contient le code de connexion."""


def _wait_for_code(server: _ReturnServer, is_cancelled: Callable[[], bool]) -> str:
    deadline = time.monotonic() + _TIME_LIMIT_S
    while server.code is None:
        if server.is_refused or is_cancelled() or time.monotonic() > deadline:
            raise SignInRefusedError("connexion refusée ou abandonnée")
        server.handle_request()
    return server.code


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _has_every_scope(provider: Provider, granted: str) -> bool:
    # Microsoft rend parfois l'accès avec son adresse devant, et ne cite pas « offline_access ».
    names = {scope.rpartition("/")[2] for scope in granted.split()}
    wanted = {scope.rpartition("/")[2] for scope in provider.scopes} - {"offline_access"}
    return wanted <= names
