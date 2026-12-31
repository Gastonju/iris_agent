"""Liens d'Autonomous Actions : rien de ce qu'on y met ne peut en changer le sens."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import suppress
from dataclasses import replace
from datetime import date, time
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from PySide6.QtCore import QUrl, qInstallMessageHandler, qWarning
from PySide6.QtGui import QDesktopServices, QGuiApplication

from modules.autonomous_actions.adapters.desktop import QtDesktop
from modules.autonomous_actions.use_cases.links import (
    MAX_MESSAGE_CHARS,
    MAX_SEARCH_CHARS,
    booking_link,
    call_link,
    mail_link,
    whatsapp_link,
)
from shared.actions import Booking, BookingKind
from shared.i18n import translator

MAPS = "https://www.google.com/maps/search/?api=1&query="
SEARCH = "https://www.google.com/search?q="
PHONE = "+33612345678"
# Tout ce qui a un sens dans une adresse, et de quoi en changer la longueur.
TRICKY = "50 % & plus = ça ? #1 / a+b\n« Ada » 😀 'x' \"y\" @z; <b>"
TABLE = Booking(
    BookingKind.TABLE, place="Chez Ada", city="Grenoble", day=date(2027, 1, 1), time=time(20)
)


@pytest.fixture(autouse=True)
def _back_to_french() -> Iterator[None]:
    yield
    translator.set_language("fr")


@pytest.mark.parametrize(
    ("booking", "start", "words"),
    [
        (TABLE, MAPS, "Chez Ada Grenoble"),
        (replace(TABLE, place=" "), MAPS, "restaurant Grenoble"),
        (Booking(BookingKind.TABLE), MAPS, "restaurant"),
        # Le jour, sans quoi la page montre les séances d'aujourd'hui.
        (
            Booking(BookingKind.CINEMA, "Dune", "Pathé", "Grenoble", date(2027, 1, 2), people=4),
            SEARCH,
            "Dune Pathé Grenoble séances samedi 2 janvier",
        ),
        (Booking(BookingKind.CINEMA, "Dune"), SEARCH, "Dune séances"),
        # Ni film ni salle : ils se choisissent sur la page.
        (
            Booking(BookingKind.CINEMA, " ", city="Lyon", day=date(2027, 1, 1)),
            SEARCH,
            "Cinéma Lyon séances vendredi 1er janvier",
        ),
        (
            Booking(BookingKind.OTHER, "coupe de cheveux · 1 h", city="Lyon"),
            SEARCH,
            "coupe de cheveux Lyon",
        ),
    ],
)
def test_the_page_where_one_books(booking: Booking, start: str, words: str) -> None:
    """Une carte pour une table, une recherche pour le reste. Ni nom, ni nombre de places."""
    link = booking_link(booking)
    assert link.address.startswith(start)
    assert unquote(link.address.removeprefix(start)) == words
    assert " " not in link.address and "+" not in link.address
    assert not link.is_text_left_out


def test_showtimes_are_searched_in_the_language_of_the_window() -> None:
    """Les mots passent par la traduction, comme tout texte d'Iris."""
    translator.set_language("en")
    words = unquote(booking_link(Booking(BookingKind.CINEMA, day=date(2027, 1, 1))).address)
    assert words == f"{SEARCH}Cinema showtimes Friday 1 January"


def test_a_search_never_adds_a_parameter() -> None:
    """Un « & » écrit par la personne reste un mot de sa recherche."""
    link = booking_link(replace(TABLE, place="Ada & Bob?api=2#x", city=""))
    assert parse_qs(urlsplit(link.address).query) == {"api": ["1"], "query": ["Ada & Bob?api=2#x"]}


@pytest.mark.parametrize("letter", ["a", "é", "😀"])
def test_a_very_long_search_is_cut_to_what_maps_accepts(letter: str) -> None:
    """La limite se compte sur l'adresse encodée, où « é » prend six caractères."""
    address = booking_link(replace(TABLE, place=letter * 50_000)).address
    assert MAX_SEARCH_CHARS - 12 < len(address) <= MAX_SEARCH_CHARS
    assert set(unquote(address.removeprefix(MAPS))) == {letter}


def test_a_whatsapp_message() -> None:
    """Ni « + » ni zéro dans le numéro ; sans numéro, WhatsApp demande à qui écrire."""
    assert whatsapp_link(PHONE, "On se voit ?").address == (
        "https://wa.me/33612345678?text=On%20se%20voit%20%3F"
    )
    assert whatsapp_link("", "Salut").address == "https://wa.me/?text=Salut"


@pytest.mark.parametrize("phone", ["0612345678", "+33 6", "+33612345678/x", "+1٢٣٤٥٦٧٨", "abc"])
def test_a_number_whatsapp_would_misread_stays_out(phone: str) -> None:
    """Un numéro sans indicatif désignerait quelqu'un d'autre, dans un autre pays."""
    assert whatsapp_link(phone, "Salut").address == "https://wa.me/?text=Salut"


def test_a_mail() -> None:
    """Espace en « %20 », retour à la ligne en « %0D%0A », comme le veut la norme."""
    link = mail_link(" ada@example.com ", "Ce soir", "Salut,\nà 20 h ?")
    assert link.address == (
        "mailto:ada@example.com?subject=Ce%20soir&body=Salut%2C%0D%0A%C3%A0%2020%20h%20%3F"
    )
    assert mail_link("", "", "Salut").address == "mailto:?body=Salut"
    # « + » voudrait dire une espace pour certaines applis.
    assert mail_link("ada+iris@example.com", "", "x").address.startswith("mailto:ada%2Biris@exa")


@pytest.mark.parametrize(
    "email",
    [
        "a@b.fr?cc=x@y.fr",
        "a@b.fr,x@y.fr",
        "a@b.fr;x@y.fr",
        "a@b.fr&bcc=x@y.fr",
        "a@b.fr%2Cx@y.fr",
        "a@b@c.fr",
        "Ada <a@b.fr>",
        "a..b@c.fr",
        "a@b",
        "@b.fr",
        "a@",
        "é@b.fr",
    ],
)
def test_a_strange_address_never_enters_the_mail(email: str) -> None:
    """Sinon elle ajouterait un destinataire que la personne n'a pas vu."""
    expected = "mailto:?subject=Objet&body=Salut"
    assert mail_link(email, "Objet", "Salut").address == expected


def test_an_endless_address_never_enters_the_mail() -> None:
    """Aucune adresse n'a plus de 254 caractères."""
    assert mail_link(f"{'a' * 250}@b.fr", "", "Salut").address == "mailto:?body=Salut"


def test_texts_cannot_add_a_recipient_nor_a_header() -> None:
    """Un objet tient sur une ligne : la suivante serait lue comme un en-tête."""
    address = mail_link("a@b.fr", "Salut\r\nBcc: x@y.fr", "Oui&bcc=x@y.fr#fin").address
    fields = parse_qs(urlsplit(address).query)
    assert fields == {"subject": ["Salut Bcc: x@y.fr"], "body": ["Oui&bcc=x@y.fr#fin"]}


@pytest.mark.parametrize(("letter", "size"), [("a", 1), ("é", 6), ("😀", 12)])
def test_a_long_text_is_left_out_and_said_so(letter: str, size: int) -> None:
    """La limite se mesure une fois encodée, au caractère près. Windows coupe à 2 083."""
    assert MAX_MESSAGE_CHARS < 2_083
    whatsapp, mail = "https://wa.me/33612345678", "mailto:a@b.fr?subject=Objet"
    for start, mark, write in (
        (whatsapp, "?text=", lambda text: whatsapp_link(PHONE, text)),
        (mail, "&body=", lambda text: mail_link("a@b.fr", "Objet", text)),
    ):
        room = (MAX_MESSAGE_CHARS - len(start + mark)) // size
        fits, too_long = write(letter * room), write(letter * (room + 1))
        assert not fits.is_text_left_out and len(fits.address) <= MAX_MESSAGE_CHARS
        assert too_long.is_text_left_out and too_long.address == start


def test_a_long_text_for_nobody_still_opens_the_choice_of_a_person() -> None:
    """Sans numéro ni texte, l'adresse de WhatsApp ne mène à aucune conversation."""
    link = whatsapp_link("", "a" * MAX_MESSAGE_CHARS)
    assert link.is_text_left_out and link.address == "https://wa.me/?text=%E2%80%A6"


def test_an_endless_subject_is_cut() -> None:
    """Même sans le corps, l'adresse tient dans la limite."""
    link = mail_link("a@b.fr", "é" * 5_000, "Salut")
    assert link.is_text_left_out and len(link.address) <= MAX_MESSAGE_CHARS


def test_half_an_emoji_stops_nothing() -> None:
    """Un texte coupé au milieu d'un emoji ne s'encode pas : un « ? » le remplace."""
    assert whatsapp_link(PHONE, "Salut \ud83d").address.endswith("Salut%20%3F")


def test_a_link_never_shows_its_text_in_a_log() -> None:
    """Un `repr` peut finir dans un journal."""
    assert "Salut" not in repr(whatsapp_link(PHONE, "Salut"))


# ─── L'ouverture (`adapters/desktop.py`) ──────────────────────────────────────


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[QUrl]:
    """Ce que Qt aurait ouvert : rien ne s'ouvre pendant les tests."""
    found: list[QUrl] = []

    def open_url(url: QUrl) -> bool:
        found.append(url)
        return True

    monkeypatch.setattr(QDesktopServices, "openUrl", open_url)
    return found


def test_qt_opens_exactly_the_address(opened: list[QUrl]) -> None:
    """Qt relit l'adresse : il ne doit rien décoder au passage."""
    links = [
        booking_link(replace(TABLE, place=TRICKY)),
        booking_link(Booking(BookingKind.CINEMA, TRICKY)),
        whatsapp_link(PHONE, TRICKY),
        whatsapp_link("", TRICKY),
        mail_link("a+b@c.fr", TRICKY, TRICKY),
        mail_link("", "", TRICKY),
        *filter(None, map(call_link, (PHONE, "04 76 00 00 00", "3631"))),
    ]
    assert len(links) == 9
    assert all(QtDesktop().open(link.address) for link in links)
    seen = [url.toString(QUrl.ComponentFormattingOption.FullyEncoded) for url in opened]
    assert seen == [link.address for link in links]


@pytest.mark.parametrize(
    "address",
    [
        "",
        "http://www.google.com/search?q=a",
        "https://google.com.evil.example/",
        "https://evilwa.me/33612345678",
        "https://www.google.com.evil.example/",
        "https://www.google.com@evil.example/",
        "https://evil@www.google.com/",
        "https://www.google.com:8443/",
        "https://evil.example/https://wa.me/",
        "https:wa.me",
        "//wa.me/336",
        "file:///C:/Windows/System32/calc.exe",
        "C:\\Windows\\System32\\calc.exe",
        "calc.exe",
        "javascript:alert(1)",
        "ms-settings:privacy",
        # Un numéro seul s'appelle. Le reste commanderait le téléphone, ou en cacherait un autre.
        "tel:",
        "tel:*21*0612345678#",
        "tel:%2A21%2A0612345678%23",
        "tel:0612345678#31",
        "tel:0612345678?call=0700000000",
        "tel:0612345678;ext=12",
        "tel:0612345678,0700000000",
        "tel:06 12 34 56 78",
        "tel://0612345678",
        "tel:abc",
        "sms:+33612345678",
        "ms-phone:calling",
    ],
)
def test_nothing_else_opens(
    opened: list[QUrl], caplog: pytest.LogCaptureFixture, address: str
) -> None:
    """Ni un autre site, ni un programme du PC. Le lien refusé n'est pas écrit dans le journal."""
    assert not QtDesktop().open(address)
    assert opened == []
    assert not address or address not in caplog.text


def test_iris_says_when_nothing_opens(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aucune appli de mail sur ce PC."""
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda _url: False)
    assert not QtDesktop().open("mailto:a@b.fr")


@pytest.fixture
def written_by_qt() -> Iterator[list[str]]:
    """Ce que Qt écrit sur la console, ou au canal de débogage de Windows."""
    messages: list[str] = []
    before = qInstallMessageHandler(lambda _kind, _context, message: messages.append(message))
    yield messages
    qInstallMessageHandler(before)


@pytest.mark.parametrize("fails", [False, True])
def test_qt_never_writes_the_link(
    monkeypatch: pytest.MonkeyPatch, written_by_qt: list[str], fails: bool
) -> None:
    """Quand rien ne s'ouvre, il l'écrirait en entier : destinataire, numéro et texte."""

    def open_url(url: QUrl) -> bool:
        qWarning(f"Rien n'ouvre {url.toString()}")
        if fails:
            raise RuntimeError
        return False

    monkeypatch.setattr(QDesktopServices, "openUrl", open_url)
    with suppress(RuntimeError):
        assert not QtDesktop().open(whatsapp_link(PHONE, "Salut").address)
    # Le reste de l'appli garde ses messages.
    qWarning("La suite")
    assert written_by_qt == ["La suite"]


def test_a_text_goes_to_the_clipboard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Dans un faux presse-papiers : celui de la personne n'est pas touché."""
    copied: list[str] = []

    class FakeClipboard:
        def setText(self, text: str) -> None:  # noqa: N802
            copied.append(text)

    monkeypatch.setattr(QGuiApplication, "clipboard", FakeClipboard)
    QtDesktop().copy(TRICKY)
    assert copied == [TRICKY]
