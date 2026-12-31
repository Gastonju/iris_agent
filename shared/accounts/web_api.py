"""Appels aux comptes en ligne : délai, erreurs traduites, et aucun contenu dans les messages."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from functools import cache
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any

import httpx

from shared.accounts.errors import (
    NotAllowedError,
    NotFoundError,
    SignedOutError,
    UnavailableError,
)

TIMEOUT_S = 20
# Un compte ne remplit jamais autant de pages : la suite annoncée tourne en rond.
_MAX_PAGES = 100


@cache
def network() -> httpx.Client:
    """Client réseau des comptes, créé à la première demande : il coûte 0,3 s.

    Il ne suit aucune redirection : l'accès partirait ailleurs. Il refuse tout cookie : un compte
    déconnecté resterait reconnu jusqu'à la fermeture d'Iris.
    """
    no_cookie = CookieJar(DefaultCookiePolicy(allowed_domains=[]))
    return httpx.Client(timeout=TIMEOUT_S, follow_redirects=False, cookies=no_cookie)


class WebApi:
    """Un service, appelé au nom de l'utilisateur."""

    def __init__(
        self, base_url: str, client: Callable[[], httpx.Client], access_token: Callable[[str], str]
    ) -> None:
        """Prépare les appels.

        Args:
            base_url: Début de toutes les adresses. L'accès n'est jamais envoyé ailleurs.
            client: Donne le client réseau.
            access_token: Donne un accès valide, autre que celui qui vient d'être refusé, ou lève
                `AccountError`.
        """
        self._base_url, self._client, self._access_token = base_url, client, access_token

    def call(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str | int] | None = None,
        body: Mapping[str, object] | None = None,
    ) -> dict[str, Any]:
        """Appelle le service. Aucun nouvel essai automatique : la limite s'userait pour rien.

        Seule exception, un accès refusé avant l'heure prévue est renouvelé une fois.

        Args:
            method: Méthode HTTP.
            path: Suite de l'adresse, ou adresse complète du même service (page suivante).
            params: Paramètres de l'adresse.
            body: Contenu envoyé en JSON.

        Returns:
            La réponse, vide si le service n'en donne pas.

        Raises:
            SignedOutError: L'accès est refusé.
            NotFoundError: L'objet n'existe plus.
            NotAllowedError: Le service refuse cette demande à Iris.
            UnavailableError: Toute autre panne.
        """
        url = path if path.startswith("https://") else self._base_url + path
        if not url.startswith(self._base_url):
            raise UnavailableError("adresse d'un autre service")
        token = self._access_token("")
        answer = self._send(token, method, url, params, body)
        if answer.status_code == httpx.codes.UNAUTHORIZED:
            answer = self._send(self._access_token(token), method, url, params, body)
        if answer.status_code == httpx.codes.UNAUTHORIZED:
            raise SignedOutError("accès refusé")
        if answer.status_code in (httpx.codes.NOT_FOUND, httpx.codes.GONE):
            raise NotFoundError("objet absent")
        if answer.status_code == httpx.codes.FORBIDDEN:
            raise NotAllowedError(f"réponse {answer.status_code}")
        if not answer.is_success:
            raise UnavailableError(f"réponse {answer.status_code}")
        return read_json(answer) if answer.content else {}

    def _send(
        self,
        token: str,
        method: str,
        url: str,
        params: Mapping[str, str | int] | None,
        body: Mapping[str, object] | None,
    ) -> httpx.Response:
        headers = {"Authorization": f"Bearer {token}"}
        try:
            return self._client().request(method, url, params=params, json=body, headers=headers)
        except httpx.HTTPError as error:
            raise UnavailableError(type(error).__name__) from None

    def pages(
        self, path: str, params: Mapping[str, str | int], next_page: Callable[[Any], Any]
    ) -> Iterator[dict[str, Any]]:
        """Toutes les pages d'une liste.

        Args:
            path: Suite de l'adresse.
            params: Paramètres de la première page.
            next_page: Tire d'une page l'adresse et les paramètres de la suivante, ou `None`.
        """
        step: tuple[str, Mapping[str, str | int] | None] | None = (path, params)
        for _ in range(_MAX_PAGES):
            if step is None:
                return
            page = self.call("GET", step[0], params=step[1])
            yield page
            step = next_page(page)
        raise UnavailableError("liste sans fin")


def next_google_page(path: str, params: Mapping[str, str | int]) -> Callable[[Any], Any]:
    """Comment passer à la page suivante d'une liste, chez Google (voir `WebApi.pages`).

    Args:
        path: Suite de l'adresse.
        params: Paramètres de la première page. Google demande les mêmes à chaque page.
    """

    def _page_after(page: Mapping[str, Any]) -> tuple[str, dict[str, str | int]] | None:
        token = page.get("nextPageToken")
        return (path, {**params, "pageToken": token}) if isinstance(token, str) else None

    return _page_after


def read_json(answer: httpx.Response) -> dict[str, Any]:
    """Contenu d'une réponse, qui doit être un objet JSON.

    Raises:
        UnavailableError: Ce n'en est pas un (page d'erreur, portail Wi-Fi d'un hôtel…).
    """
    try:
        content = answer.json()
    except ValueError:
        raise UnavailableError("réponse illisible") from None
    if not isinstance(content, dict):
        raise UnavailableError("réponse inattendue")
    return content


def items(page: Mapping[str, Any], key: str) -> Iterator[dict[str, Any]]:
    """Éléments d'une liste, sans ceux qui n'ont pas la forme attendue."""
    found = page.get(key)
    return (
        (item for item in found if isinstance(item, dict)) if isinstance(found, list) else iter(())
    )


def identifier(answer: Mapping[str, Any]) -> str:
    """Identifiant de ce qui vient d'être créé.

    Raises:
        UnavailableError: Le service n'en donne pas.
    """
    created = answer.get("id")
    if not isinstance(created, str) or not created:
        raise UnavailableError("réponse sans identifiant")
    return created
