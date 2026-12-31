"""Les contacts d'un compte Google (API People), en lecture seule.

L'autorisation est à part de celle de l'agenda : ni les mêmes droits, ni la même place dans le
trousseau.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial
from typing import Any

import httpx

from shared.accounts.account_access import AccountAccess, Grant
from shared.accounts.errors import UnavailableError
from shared.accounts.provider import Identity, google
from shared.accounts.sign_in import sign_in
from shared.accounts.web_api import WebApi, items, next_google_page
from shared.actions import MAX_SHORT_CHARS, Contact
from shared.clean_text import clean_line
from shared.phone_number import is_international, to_dial

PEOPLE_API_URL = "https://people.googleapis.com/v1/"
GOOGLE_CONTACTS = google("Google", "https://www.googleapis.com/auth/contacts.readonly")
# Où l'accès est rangé dans le trousseau. En changer déconnecterait tout le monde.
_VAULT_ENTRY = "contacts_google"
_PATH = "people/me/connections"
_PARAMS: dict[str, str | int] = {
    # Seulement ce qui sert : ni les photos, ni les dates de naissance ne quittent Google.
    "personFields": "names,organizations,emailAddresses,phoneNumbers",
    "pageSize": 1000,
    # Si le carnet déborde, ce sont les plus anciens qui n'y entrent pas.
    "sortOrder": "LAST_MODIFIED_DESCENDING",
}
_MOBILES = ("mobile", "workMobile")
# Personne n'y répond.
_NOT_PHONES = ("homeFax", "workFax", "otherFax", "pager", "workPager")


class GoogleContacts:
    """Un compte Google, dont Iris ne lit que les contacts."""

    def __init__(
        self,
        identity: Identity,
        client: Callable[[], httpx.Client],
        open_browser: Callable[[str], object],
    ) -> None:
        """Retrouve l'accès gardé, s'il y en a un.

        Args:
            identity: Iris auprès de Google.
            client: Donne le client réseau.
            open_browser: Ouvre une adresse dans le navigateur.
        """
        self._access = AccountAccess(GOOGLE_CONTACTS, identity, client, _VAULT_ENTRY)
        self._api = WebApi(PEOPLE_API_URL, client, self._access.token)
        self._sign_in = partial(sign_in, GOOGLE_CONTACTS, identity, client, open_browser)

    @property
    def is_signed_in(self) -> bool:
        """Un accès est gardé. Il peut avoir été retiré entre-temps chez Google."""
        return self._access.is_signed_in

    def sign_in(self, is_cancelled: Callable[[], bool]) -> Grant:
        """Ouvre la page de Google, et attend la réponse. À appeler hors du fil Qt.

        Args:
            is_cancelled: Devient vrai si la personne renonce.

        Raises:
            AccountError: Pas d'accès.
            OSError: Ce PC refuse d'ouvrir l'adresse de retour.
        """
        return self._sign_in(is_cancelled)

    def accept(self, grant: Grant) -> None:
        """Garde un nouvel accès."""
        self._access.accept(grant)

    def read(self) -> tuple[Contact, ...]:
        """Tous les contacts du compte. À appeler hors du fil Qt.

        Raises:
            AccountError: La liste n'a pas pu être lue en entier.
        """
        found: list[Contact] = []
        for page in self._api.pages(_PATH, _PARAMS, next_google_page(_PATH, _PARAMS)):
            # Un compte sans contact n'a pas de liste. D'une autre forme, elle passerait pour vide.
            if not isinstance(page.get("connections", []), list):
                raise UnavailableError("liste inattendue")
            found += map(_contact, items(page, "connections"))
        return tuple(found)

    def forget(self) -> str | None:
        """Efface l'accès de ce PC, et le rend pour `give_back`."""
        return self._access.forget()

    def give_back(self, token: str) -> None:
        """Rend un accès à Google, qui retire alors aussi celui de l'agenda. Appel réseau."""
        self._access.give_back(token)


def _contact(person: Mapping[str, Any]) -> Contact:
    phones = [one for one in items(person, "phoneNumbers") if one.get("type") not in _NOT_PHONES]
    # Un mobile reçoit aussi les messages. Sinon, le premier de la fiche.
    phones.sort(key=lambda one: one.get("type") not in _MOBILES)
    phone = next((number for one in phones if (number := _phone(one))), "")
    # Un garage ou un dentiste n'a souvent que le nom de sa société.
    names = (_main(person, "names").get("displayName"), _main(person, "organizations").get("name"))
    name = next((text for one in names if (text := clean_line(one, MAX_SHORT_CHARS))), "")
    return Contact(name, phone, _whole(_main(person, "emailAddresses").get("value")))


def _phone(phone: Mapping[str, Any]) -> str:
    """Le numéro, vide s'il ne se compose pas tel quel : le suivant de la fiche servira."""
    # Le même numéro avec l'indicatif, quand Google le connaît.
    whole = _whole(phone.get("canonicalForm"))
    return whole if is_international(whole) else to_dial(_whole(phone.get("value")))


def _main(person: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    """L'élément que Google montre lui-même, sinon le premier."""
    found = list(items(person, key))
    main = (one for one in found if _is_main(one.get("metadata")))
    return next(main, found[0] if found else {})


def _is_main(metadata: object) -> bool:
    return isinstance(metadata, dict) and metadata.get("primary") is True


def _whole(value: object) -> str:
    """Numéro ou adresse. Trop long, il est laissé vide : coupé, ce serait celui d'un autre."""
    text = clean_line(value, MAX_SHORT_CHARS + 1)
    return text if len(text) <= MAX_SHORT_CHARS else ""
