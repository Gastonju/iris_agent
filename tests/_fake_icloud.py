"""Faux iCloud, en mémoire : aucun test ne parle à Apple."""

from __future__ import annotations

import base64
import re
from collections.abc import Callable
from html import escape

import httpx

from modules.autonomous_actions.adapters.icloud_contacts import AppleLogin
from shared.actions import Contact

LOGIN = AppleLogin("ada@example.com", "abcd-efgh-ijkl-mnop")
HOME = "https://p42-contacts.icloud.com:443/123/carddavhome/"
_SPACES = 'xmlns="DAV:" xmlns:card="urn:ietf:params:xml:ns:carddav"'


def read_vcards(text: str) -> tuple[Contact, ...]:
    """Lecteur de fiches simplifié : le vrai est essayé avec le carnet."""
    lines = dict(line.split(":", 1) for line in text.splitlines() if ":" in line)
    return (Contact(lines.get("FN", ""), lines.get("TEL", ""), lines.get("EMAIL", "")),)


def vcard(name: str, phone: str = "", email: str = "") -> str:
    """Une fiche."""
    return f"BEGIN:VCARD\nFN:{name}\nTEL:{phone}\nEMAIL:{email}\nEND:VCARD\n"


def multistatus(*responses: str) -> str:
    """Une réponse WebDAV."""
    found = "".join(responses)
    return f'<?xml version="1.0" encoding="UTF-8"?><multistatus {_SPACES}>{found}</multistatus>'


def response(href: str, prop: str, status: str = "200 OK") -> str:
    """Un élément de cette réponse."""
    return (
        f"<response><href>{escape(href)}</href><propstat><prop>{prop}</prop>"
        f"<status>HTTP/1.1 {status}</status></propstat></response>"
    )


def failed(href: str, status: str) -> str:
    """Un élément qu'iCloud n'a pas pu donner, ou qui n'existe plus."""
    return f"<response><href>{escape(href)}</href><status>HTTP/1.1 {status}</status></response>"


class FakeICloud:
    """Un compte et ses fiches. `answers` remplace la réponse à une question, dans l'ordre."""

    def __init__(self, *cards: str) -> None:
        self.cards = {
            f"/123/carddavhome/card/{index}&.vcf": card for index, card in enumerate(cards)
        }
        self.principal, self.home = "/123/principal/", HOME
        self.asked: list[httpx.Request] = []
        # Par numéro de question, à partir de 1.
        self.answers: dict[int, httpx.Response] = {}
        self.on_question: Callable[[int], None] = lambda _: None

    def client(self) -> httpx.Client:
        """Client branché sur ce faux service."""
        return httpx.Client(transport=httpx.MockTransport(self._handle))

    @property
    def logins(self) -> set[str]:
        """Adresses et mots de passe reçus."""
        sent = {request.headers["Authorization"].split()[1] for request in self.asked}
        return {base64.b64decode(one).decode() for one in sent}

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        self.on_question(len(self.asked))
        if prepared := self.answers.get(len(self.asked)):
            return prepared
        return httpx.Response(207, text=multistatus(*self._found(request)))

    def _found(self, request: httpx.Request) -> list[str]:
        body = request.content.decode()
        if "current-user-principal" in body:
            href = f"<current-user-principal><href>{self.principal}</href></current-user-principal>"
            return [response("/", href)]
        if "addressbook-home-set" in body:
            tag = "card:addressbook-home-set"
            return [response(self.principal, f"<{tag}><href>{self.home}</href></{tag}>")]
        book = "/123/carddavhome/card/"
        folder = "<resourcetype><collection/>{}</resourcetype>"
        this_book = response(book, folder.format("<card:addressbook/>"))
        if request.method == "REPORT":
            wanted = [href.replace("&amp;", "&") for href in re.findall("<d:href>(.*?)</", body)]
            return [
                response(
                    href, f"<card:address-data><![CDATA[{self.cards[href]}]]></card:address-data>"
                )
                if href in self.cards
                else response(href, "<card:address-data/>", "404 Not Found")
                for href in wanted
            ]
        if request.url.path.endswith("/card/"):
            return [this_book, *(response(href, "<resourcetype/>") for href in self.cards)]
        return [response("/123/carddavhome/", folder.format("")), this_book]
