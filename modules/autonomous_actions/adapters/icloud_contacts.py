"""Les contacts d'un compte Apple, lus sur iCloud (CardDAV, RFC 6352), en lecture seule.

Apple n'ouvre pas les contacts à une petite application par une page de connexion : il faut
l'adresse du compte et un « mot de passe pour application ». Iris refuse toute autre forme de mot
de passe, et n'envoie celui-ci qu'à `icloud.com`.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict, dataclass, field
from html import escape
from xml.etree import ElementTree

import httpx

from shared.accounts.errors import SignedOutError, UnavailableError
from shared.actions import Contact
from shared.email_address import is_email
from shared.security.keyring_manager import (
    delete_long_secret,
    get_long_secret,
    set_long_secret,
)

logger = logging.getLogger(__name__)

# Où l'accès est rangé dans le trousseau. En changer déconnecterait tout le monde.
_VAULT_ENTRY = "contacts_icloud"
_START = httpx.URL("https://contacts.icloud.com/")
_APPLE = "icloud.com"
# « abcd-efgh-ijkl-mnop ». Apple exige une majuscule et un chiffre dans un vrai mot de passe : il
# n'a jamais cette forme.
_APP_PASSWORD = re.compile(r"([a-z]{4})-?([a-z]{4})-?([a-z]{4})-?([a-z]{4})")

_DEADLINE_S = 60.0
_LARGEST_ANSWER = 30_000_000
# Chaque élément prend de la mémoire, même vide.
_MOST_TAGS = 500_000
_MOST_REDIRECTS = 3
_MOST_BOOKS = 20
# iCloud n'en garde pas davantage.
_MOST_CARDS = 50_000
# Une fiche peut contenir une photo.
_CARDS_AT_ONCE = 50
_REDIRECTS = (301, 302, 307, 308)
# Une fiche peut en contenir, et le XML les interdit : une seule bloquerait toutes les autres.
_CONTROLS = re.compile(r"[\x01-\x08\x0b\x0c\x0e-\x1f]")

_DAV, _CARD = "{DAV:}", "{urn:ietf:params:xml:ns:carddav}"
_NAMESPACES = 'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav"'
_ASK_PROPERTY = f"<d:propfind {_NAMESPACES}><d:prop><{{name}}/></d:prop></d:propfind>"
_ASK_CARDS = (
    f"<c:addressbook-multiget {_NAMESPACES}><d:prop><c:address-data/></d:prop>{{cards}}"
    "</c:addressbook-multiget>"
)
# « HTTP/1.1 200 OK »
_STATUS = re.compile(r"\s*HTTP/[0-9.]+ ([0-9]{3})\b")
_GONE = ("404", "410")
# Des définitions ne peuvent être qu'avant le premier élément.
_STARTS_AT_ONCE = re.compile(r"\s*(?:<\?xml\b[^<>]*\?>\s*)?<[A-Za-z_]")


def app_password(text: str) -> str:
    """Le mot de passe pour application, écrit comme Apple l'affiche.

    Args:
        text: Ce que la personne a collé.

    Returns:
        « abcd-efgh-ijkl-mnop », ou un texte vide si ce n'en est pas un.
    """
    found = _APP_PASSWORD.fullmatch(text.strip())
    return "-".join(found.groups()) if found else ""


@dataclass(frozen=True)
class AppleLogin:
    """De quoi lire les contacts d'un compte Apple. Jamais le vrai mot de passe du compte."""

    address: str = field(repr=False)
    password: str = field(repr=False)

    def __post_init__(self) -> None:
        """Refuse toute autre forme, d'où qu'elle vienne.

        Raises:
            ValueError: Ce n'est pas une adresse, ou pas un mot de passe pour application.
        """
        is_right = self.password and app_password(self.password) == self.password
        if not is_email(self.address) or not is_right:
            raise ValueError("accès d'une forme inattendue")


class ICloudContacts:
    """Un compte Apple, dont Iris ne lit que les contacts."""

    def __init__(
        self,
        client: Callable[[], httpx.Client],
        read_vcards: Callable[[str], tuple[Contact, ...]],
    ) -> None:
        """Retrouve l'accès gardé, s'il y en a un.

        Args:
            client: Donne le client réseau.
            read_vcards: Lit une fiche de contact.
        """
        self._client, self._read_vcards = client, read_vcards
        self._login = _kept_login()

    @property
    def login(self) -> AppleLogin | None:
        """L'accès gardé. Apple a pu le retirer entre-temps."""
        return self._login

    def accept(self, login: AppleLogin) -> None:
        """Garde un accès, dans le trousseau seulement."""
        self._login = login
        # Si le trousseau refuse (il le note), l'accès dure jusqu'à la fermeture d'Iris.
        set_long_secret(_VAULT_ENTRY, json.dumps(asdict(login)))

    def forget(self) -> bool:
        """Efface l'accès de ce PC. Seule la personne peut le retirer chez Apple.

        Returns:
            Faux si le trousseau refuse : il ne sert plus, mais il y est toujours.
        """
        self._login = None
        return delete_long_secret(_VAULT_ENTRY)

    def read(self, login: AppleLogin, is_cancelled: Callable[[], bool]) -> tuple[Contact, ...]:
        """Tous les contacts du compte. À appeler hors du fil Qt.

        Args:
            login: L'accès, gardé ou à essayer.
            is_cancelled: Devient vrai si la personne renonce ou se déconnecte.

        Raises:
            AccountError: La liste n'a pas pu être lue en entier.
        """
        site = _Site(self._client(), login, is_cancelled)
        principal = site.address_in(_START, "d:current-user-principal", _DAV)
        home = site.address_in(principal, "c:addressbook-home-set", _CARD)
        books = {
            _apple_url(home, href): None
            for href, kinds in site.inside(home)
            if f"{_CARD}addressbook" in kinds
        }
        # Aucun carnet n'est pas un carnet vide : les contacts d'avant s'effaceraient.
        if not 0 < len(books) <= _MOST_BOOKS:
            raise UnavailableError("nombre de carnets inattendu")
        return tuple(
            contact
            for book in books
            for card in site.cards(book)
            for contact in self._read_vcards(card)
        )


class _Site:
    """iCloud, interrogé avec l'accès d'une personne."""

    def __init__(
        self, client: httpx.Client, login: AppleLogin, is_cancelled: Callable[[], bool]
    ) -> None:
        self._client, self._login, self._is_cancelled = client, login, is_cancelled

    def address_in(self, url: httpx.URL, name: str, namespace: str) -> httpx.URL:
        """L'adresse que donne une propriété, comme celle du carnet de la personne."""
        place, answer = self._ask("PROPFIND", url, _ASK_PROPERTY.format(name=name), "0")
        path = f"{namespace}{name.partition(':')[2]}/{_DAV}href"
        for _, properties in _elements(answer):
            for one in properties:
                if href := one.findtext(path, "").strip():
                    return _apple_url(place, href)
        raise UnavailableError("adresse absente")

    def inside(self, url: httpx.URL) -> list[tuple[str, set[str]]]:
        """Ce que contient un dossier : l'adresse de chaque élément, et ses sortes."""
        _, answer = self._ask("PROPFIND", url, _ASK_PROPERTY.format(name="d:resourcetype"), "1")
        found = [
            (
                href,
                {kind.tag for one in properties for kind in one.iterfind(f"{_DAV}resourcetype/*")},
            )
            for href, properties in _elements(answer)
            if href
        ]
        # Un dossier est toujours dans sa propre liste, même vide.
        if not any(f"{_DAV}collection" in kinds for _, kinds in found):
            raise UnavailableError("liste incomplète")
        return found

    def cards(self, book: httpx.URL) -> Iterator[str]:
        """Chaque fiche d'un carnet."""
        places = [href for href, kinds in self.inside(book) if f"{_DAV}collection" not in kinds]
        if len(places) > _MOST_CARDS:
            raise UnavailableError("trop de fiches")
        for start in range(0, len(places), _CARDS_AT_ONCE):
            yield from self._some_cards(book, places[start : start + _CARDS_AT_ONCE])

    def _some_cards(self, book: httpx.URL, places: Sequence[str]) -> Iterator[str]:
        cards = "".join(f"<d:href>{escape(place)}</d:href>" for place in places)
        _, answer = self._ask("REPORT", book, _ASK_CARDS.format(cards=cards))
        # Une fiche effacée entre-temps a aussi sa réponse. Une de moins : la liste est coupée.
        if len(answer.findall(f"{_DAV}response")) < len(places):
            raise UnavailableError("réponse incomplète")
        for _, properties in _elements(answer):
            for one in properties:
                if card := one.findtext(f"{_CARD}address-data"):
                    yield card

    def _ask(
        self, method: str, url: httpx.URL, body: str, depth: str | None = None
    ) -> tuple[httpx.URL, ElementTree.Element]:
        """Pose une question, et rend l'adresse qui a répondu avec sa réponse."""
        headers = {"Content-Type": "application/xml; charset=utf-8"}
        if depth is not None:
            headers["Depth"] = depth
        content = f'<?xml version="1.0" encoding="utf-8"?>{body}'.encode()
        for _ in range(_MOST_REDIRECTS + 1):
            if self._is_cancelled():
                raise SignedOutError("déconnecté entre-temps")
            next_place, data = self._send(method, url, content, headers)
            if next_place is None:
                return url, _read_xml(data)
            # Suivi à la main : l'accès n'est renvoyé que si la nouvelle adresse est chez Apple.
            url = _apple_url(url, next_place)
        raise UnavailableError("renvois sans fin")

    def _send(
        self, method: str, url: httpx.URL, content: bytes, headers: dict[str, str]
    ) -> tuple[str | None, bytes]:
        """Adresse où recommencer, ou `None` et la réponse."""
        data, deadline = bytearray(), time.monotonic() + _DEADLINE_S
        access = (self._login.address, self._login.password)
        try:
            with self._client.stream(
                method, url, content=content, headers=headers, auth=access, follow_redirects=False
            ) as answer:
                if answer.status_code in _REDIRECTS:
                    return answer.headers.get("Location", ""), b""
                if answer.status_code == httpx.codes.UNAUTHORIZED:
                    raise SignedOutError("accès refusé")
                if answer.status_code != httpx.codes.MULTI_STATUS:
                    raise UnavailableError(f"réponse {answer.status_code}")
                for chunk in answer.iter_bytes():
                    data += chunk
                    if len(data) > _LARGEST_ANSWER or time.monotonic() > deadline:
                        raise UnavailableError("réponse trop longue")
        except httpx.HTTPError as error:
            raise UnavailableError(type(error).__name__) from None
        return None, bytes(data)


def _kept_login() -> AppleLogin | None:
    text = get_long_secret(_VAULT_ENTRY)
    if text is None:
        return None
    try:
        saved = json.loads(text)
        return AppleLogin(saved["address"], saved["password"])
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        logger.warning("Accès iCloud illisible : %s.", type(error).__name__)
        return None


def _apple_url(base: httpx.URL, href: str) -> httpx.URL:
    """Une adresse donnée par iCloud, à qui l'accès peut être envoyé.

    Raises:
        UnavailableError: Elle est illisible, ou mène ailleurs que chez Apple.
    """
    try:
        url = base.join(href)
    except httpx.InvalidURL:
        raise UnavailableError("adresse illisible") from None
    # L'hôte tel qu'il sera appelé, pas tel qu'il s'affiche.
    host = url.raw_host.decode("ascii")
    is_apple = host == _APPLE or host.endswith(f".{_APPLE}")
    if url.scheme != "https" or not is_apple or url.port is not None or url.userinfo:
        raise UnavailableError("adresse hors d'iCloud")
    return url


def _elements(answer: ElementTree.Element) -> Iterator[tuple[str, list[ElementTree.Element]]]:
    """Ce qu'iCloud a trouvé : l'adresse de chaque élément, et ses propriétés.

    Raises:
        UnavailableError: L'un d'eux est en panne.
    """
    for item in answer.iterfind(f"{_DAV}response"):
        if _is_there(item):
            parts = [part for part in item.iterfind(f"{_DAV}propstat") if _is_there(part)]
            properties = [one for part in parts for one in part.iterfind(f"{_DAV}prop")]
            yield item.findtext(f"{_DAV}href", "").strip(), properties


def _is_there(part: ElementTree.Element) -> bool:
    """Faux si cela n'existe pas, ou plus.

    Raises:
        UnavailableError: iCloud n'a pas pu le dire. Pris pour une absence, il effacerait des
            contacts qui existent toujours.
    """
    status = part.findtext(f"{_DAV}status")
    if status is None:
        return True
    found = _STATUS.match(status)
    code = found[1] if found else ""
    if code not in _GONE and not code.startswith("2"):
        raise UnavailableError("élément en panne")
    return code not in _GONE


def _read_xml(data: bytes) -> ElementTree.Element:
    """Lit une réponse, sans rien suivre de ce qu'elle pourrait cacher.

    Raises:
        UnavailableError: Elle est illisible, démesurée, ou contient des définitions.
    """
    text = _CONTROLS.sub("", data.decode("utf-8-sig", errors="replace"))
    # Sans définitions, il ne reste rien à détourner : ni entité externe, ni bombe d'entités. Plus
    # loin, « <!DOCTYPE » est le texte d'une fiche, ou une faute que le lecteur refuse lui-même.
    if not _STARTS_AT_ONCE.match(text):
        raise UnavailableError("début inattendu")
    if text.count("<") > _MOST_TAGS:
        raise UnavailableError("réponse trop longue")
    try:
        return ElementTree.fromstring(text)  # noqa: S314  # nosec B314
    except ElementTree.ParseError:
        raise UnavailableError("réponse illisible") from None
