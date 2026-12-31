"""Accès à un compte : gardé dans le trousseau du système, renouvelé quand il expire."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

import httpx

from shared.accounts.errors import MissingAccessError, SignedOutError, UnavailableError
from shared.accounts.provider import Identity, Provider
from shared.accounts.web_api import read_json
from shared.security.keyring_manager import (
    delete_long_secret,
    get_long_secret,
    set_long_secret,
)

logger = logging.getLogger(__name__)

# Renouvelé un peu avant la fin : un appel peut durer.
_MARGIN_S = 120
_SHORTEST_LIFE_S = 60


@dataclass(frozen=True)
class Grant:
    """Accès donné par un service. `refresh_token` sert à le renouveler."""

    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    scope: str
    lasts_s: float


class AccountAccess:
    """L'accès à un compte. Seul `refresh_token` est gardé, dans le trousseau."""

    def __init__(
        self,
        provider: Provider,
        identity: Identity,
        client: Callable[[], httpx.Client],
        secret_name: str,
    ) -> None:
        """Retrouve l'accès gardé, s'il y en a un.

        Args:
            provider: Service.
            identity: Iris auprès de ce service.
            client: Donne le client réseau.
            secret_name: Sous quel nom l'accès est gardé. Un par usage et par compte. En changer
                déconnecterait tout le monde.
        """
        self._provider, self._identity, self._client = provider, identity, client
        self._secret_name = secret_name
        # La lecture du compte et le bouton « Se déconnecter » sont sur deux fils.
        self._lock = threading.Lock()
        self._refresh_token = get_long_secret(self._secret_name)
        self._access_token = ""
        self._expires_at = 0.0

    @property
    def is_signed_in(self) -> bool:
        """Un accès est gardé. Il peut avoir été retiré entre-temps chez le service."""
        return self._refresh_token is not None

    def accept(self, grant: Grant) -> None:
        """Garde un nouvel accès."""
        with self._lock:
            self._store(grant)

    def token(self, refused: str = "") -> str:
        """Accès valide, renouvelé s'il le faut.

        Args:
            refused: Accès que le service vient de refuser, à remplacer même s'il semble valable.

        Raises:
            SignedOutError: L'utilisateur doit se reconnecter.
            MissingAccessError: Il doit aussi donner un accès de plus.
            UnavailableError: Le service ne répond pas.
        """
        with self._lock:
            refresh_token = self._refresh_token
            if refresh_token is None:
                raise SignedOutError("aucun accès")
            if time.monotonic() < self._expires_at and self._access_token != refused:
                return self._access_token
        question = {"grant_type": "refresh_token", "refresh_token": refresh_token}
        try:
            grant = ask_for_grant(self._provider, self._identity, self._client(), question)
        except SignedOutError:
            self.forget()
            raise
        if grant.scope and not self._provider.has_every_scope(grant.scope):
            # Connecté avec une version d'Iris qui en demandait moins.
            self.forget()
            raise MissingAccessError("accès incomplet")
        with self._lock:
            if self._refresh_token != refresh_token:
                raise SignedOutError("déconnecté entre-temps")
            self._store(grant)
            return self._access_token

    def forget(self) -> str | None:
        """Efface l'accès de cet ordinateur, et le rend pour `give_back`."""
        with self._lock:
            token = self._refresh_token
            self._refresh_token, self._access_token, self._expires_at = None, "", 0.0
            delete_long_secret(self._secret_name)
        return token

    def give_back(self, token: str) -> None:
        """Rend un accès au service, qui ne l'accepte plus ensuite. Appel réseau."""
        if self._provider.revoke_url is None:
            return
        try:
            self._client().post(self._provider.revoke_url, data={"token": token})
        except httpx.HTTPError as error:
            logger.info("Accès %s non rendu : %s.", self._provider.key, type(error).__name__)

    def _store(self, grant: Grant) -> None:
        self._access_token = grant.access_token
        self._expires_at = time.monotonic() + max(grant.lasts_s - _MARGIN_S, _SHORTEST_LIFE_S)
        if grant.refresh_token and grant.refresh_token != self._refresh_token:
            self._refresh_token = grant.refresh_token
            # Si le trousseau refuse (il le note), l'accès dure jusqu'à la fermeture d'Iris.
            set_long_secret(self._secret_name, grant.refresh_token)


def ask_for_grant(
    provider: Provider, identity: Identity, client: httpx.Client, question: Mapping[str, str]
) -> Grant:
    """Échange un code, ou un ancien accès, contre un accès valide.

    Raises:
        SignedOutError: Le service refuse pour de bon.
        UnavailableError: Il ne répond pas, ou sa réponse est illisible.
    """
    form = {**question, "client_id": identity.client_id}
    if identity.client_secret:
        form["client_secret"] = identity.client_secret
    try:
        answer = client.post(provider.token_url, data=form)
    except httpx.HTTPError as error:
        raise UnavailableError(type(error).__name__) from None
    content = read_json(answer)
    if content.get("error") == "invalid_grant":
        raise SignedOutError("accès expiré ou retiré")
    access_token = content.get("access_token")
    if not answer.is_success or not isinstance(access_token, str) or not access_token:
        # Le nom de l'erreur est public (« invalid_client »…), le reste de la réponse non.
        raise UnavailableError(f"accès non donné, réponse {answer.status_code}")
    refresh_token, lasts_s = content.get("refresh_token"), content.get("expires_in")
    return Grant(
        access_token,
        refresh_token if isinstance(refresh_token, str) else "",
        str(content.get("scope", "")),
        float(lasts_s) if isinstance(lasts_s, int | float) else 0.0,
    )
