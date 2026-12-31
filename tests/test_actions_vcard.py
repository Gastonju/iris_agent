"""Contacts écrits en vCard, comme les donne iCloud : ce qu'Iris y lit. Tout y est inventé."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from modules.autonomous_actions.adapters import vcard
from modules.autonomous_actions.adapters.vcard import read_vcards
from shared.actions import MAX_SHORT_CHARS, Contact

MARTIAL = Contact("Martial Durand", "+33612345678", "martial@example.com")

ICLOUD = """BEGIN:VCARD
VERSION:3.0
PRODID:-//Apple Inc.//iPhone OS 18.0//EN
N:Durand;Martial;;;
FN:Martial Durand
item1.EMAIL;type=INTERNET;type=pref:martial@example.com
item1.X-ABLabel:_$!<HomePage>!$_
TEL;type=HOME;type=VOICE:+33 4 76 00 00 00
TEL;type=CELL;type=VOICE;type=pref:+33 6 12 34 56 78
NOTE:TEL:+33600000000
PHOTO;ENCODING=b;TYPE=JPEG:/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUG
 BwwIBwcHBw8LCwkMEQ8SEhEPERETFhwXExQaFRERGCEYGh0dHx8fExciJCIeJBweHx7/2wBDAQUF
END:VCARD
"""


def _card(*lines: str, version: str = "3.0") -> str:
    """Une fiche, avec les fins de ligne du format."""
    return "".join(
        f"{line}\r\n" for line in ("BEGIN:VCARD", f"VERSION:{version}", *lines, "END:VCARD")
    )


def _only(*lines: str, version: str = "3.0") -> Contact:
    """Le contact que donne une fiche."""
    (contact,) = read_vcards(_card(*lines, version=version))
    return contact


@pytest.mark.parametrize("text", [ICLOUD, ICLOUD.replace("\n", "\r\n"), ICLOUD.rstrip()])
def test_a_contact_of_icloud(text: str) -> None:
    """Ni la photo, ni la note, ni un numéro écrit dans la note."""
    assert read_vcards(text) == (MARTIAL,)


def test_a_card_of_the_fourth_version() -> None:
    """Numéro en lien, sorte entre guillemets, préférence en chiffres."""
    contact = _only(
        "FN:Martial Durand",
        'TEL;VALUE=uri;PREF=2;TYPE="voice,home":tel:+33-4-76-00-00-00',
        'TEL;VALUE=uri;PREF=1;TYPE="voice,work":tel:+33-6-12-34-56-78',
        "EMAIL;PREF=50:autre@example.com",
        "EMAIL;PREF=1:martial@example.com",
        version="4.0",
    )
    assert contact == MARTIAL


def test_a_card_of_an_old_phone() -> None:
    """2.1 : accents en `quoted-printable`, sur deux lignes, et sortes sans « TYPE= »."""
    contact = _only(
        "N;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Lef=C3=A8vre;H=C3=A9l=C3=A8ne;;;",
        "FN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:H=C3=A9l=",
        "=C3=A8ne Lef=C3=A8vre",
        "TEL;HOME:0476000000",
        "TEL;CELL;PREF:0612345678",
        version="2.1",
    )
    assert contact == Contact("Hélène Lefèvre", "0612345678")


@pytest.mark.parametrize(
    "line",
    [
        "FN;ENCODING=QUOTED-PRINTABLE;CHARSET=ISO-8859-1:H=E9l=E8ne",
        "FN;QUOTED-PRINTABLE:H=C3=A9l=C3=A8ne",
        # Le texte est déjà lu : son alphabet d'origine ne compte plus.
        "FN;CHARSET=ISO-8859-1:Hélène",
        *(
            f"FN;QUOTED-PRINTABLE;CHARSET={name}:H=C3=A9l=C3=A8ne"
            for name in ("inconnu", "undefined", "hex", "")
        ),
    ],
)
def test_the_letters_of_a_name(line: str) -> None:
    assert _only(line, "TEL:0612345678").name == "Hélène"


@pytest.mark.parametrize(
    ("lines", "name"),
    [
        (("FN:Martial\r\n  Durand",), "Martial Durand"),
        # Coupée au milieu d'un mot.
        (("FN:Mar\r\n\ttial",), "Martial"),
        ((r"FN:Durand\, Martial \; fils \\ p\nère",), "Durand, Martial ; fils \\ p ère"),
        (("N:Durand;Martial;Paul;Dr;",), "Martial Paul Durand"),
        (("FN:", "N:Durand;Martial;;;"), "Martial Durand"),
        (("FN: ", "N:Durand"), "Durand"),
        ((r"N:Durand\;Petit;Martial",), "Martial Durand;Petit"),
        (("item1.FN:Martial",), "Martial"),
        (("fn:Martial",), "Martial"),
        (("FN:Martial", "FN:Autre"), "Martial"),
        (("FN:Mar\u200btial\u202e",), "Martial"),
        (("FN:Martial\u2028Durand",), "Martial Durand"),
        (("FN:" + "a" * 500,), "a" * MAX_SHORT_CHARS),
    ],
)
def test_a_name_however_it_is_written(lines: tuple[str, ...], name: str) -> None:
    assert _only(*lines, "TEL:0612345678").name == name


def test_an_old_phone_folds_lines_between_two_words() -> None:
    """En 2.1, l'espace qui commence la suite fait partie du texte."""
    contact = _only("FN:Martial\r\n Durand", "TEL:0612345678", version="2.1")
    assert contact.name == "Martial Durand"


@pytest.mark.parametrize(
    ("lines", "phone"),
    [
        # Le mobile, puis le préféré, puis le premier.
        (("TEL;TYPE=HOME,PREF:0476000000", "TEL;TYPE=CELL:0612345678"), "0612345678"),
        (("TEL;TYPE=HOME:0476000000", "TEL;TYPE=WORK,pref:0612345678"), "0612345678"),
        (("TEL;TYPE=WORK:0612345678", "TEL;TYPE=HOME:0476000000"), "0612345678"),
        (("TEL;CELL:0612345678", "TEL;CELL:0600000000"), "0612345678"),
        (("TEL;CELL:0600000000", "TEL;CELL;PREF:0612345678"), "0612345678"),
        # Un fax ne répond pas.
        (("TEL;TYPE=WORK,FAX:0476000000", "TEL;TYPE=WORK:0612345678"), "0612345678"),
        # Illisible, il laisse la place au suivant.
        (("TEL;CELL:06 12 34 5O", "TEL:0612345678"), "0612345678"),
        (("TEL:\u202a+33 6 12 34 56 78\u202c",), "+33612345678"),
        (("TEL:+33 (0)6.12.34.56.78",), "+33612345678"),
        (("TEL;VALUE=uri:tel:+33%206%2012345678",), "+33612345678"),
        (("TEL:3949",), "3949"),
        # Le pays n'est jamais deviné.
        (("TEL:06 12 34 56 78",), "0612345678"),
    ],
)
def test_which_number_is_kept(lines: tuple[str, ...], phone: str) -> None:
    assert _only("FN:Martial", *lines).phone == phone


@pytest.mark.parametrize(
    "number",
    [
        # Un code du téléphone : sans son dièse, ce serait un autre numéro.
        "#123#",
        "*21*0612345678#",
        # Un numéro, puis ce que le téléphone compose après une pause.
        "0476000000,,1234",
        "0476000000;1234",
        "0476000000p12",
        "tel:+33476000000;ext=12",
        "tel:12;phone-context=example.com",
        "0612345678 / 0476000000",
        "sip:martial@example.com",
        "",
        "()",
        "1" * 5_000,
    ],
)
def test_a_number_that_would_be_another_one_is_not_kept(number: str) -> None:
    contact = _only("FN:Martial", f"TEL:{number}", "EMAIL:martial@example.com")
    assert contact == Contact("Martial", "", "martial@example.com")


@pytest.mark.parametrize("email", ["martial", "martial@example", "a@b@c.fr", "a" * 130 + "@b.fr"])
def test_an_email_that_cannot_be_written_to_is_not_kept(email: str) -> None:
    lines = ("FN:Martial", "TEL:0612345678", f"EMAIL:{email}")
    assert _only(*lines) == Contact("Martial", "0612345678")
    assert _only(*lines, "EMAIL:m@example.com").email == "m@example.com"


@pytest.mark.parametrize(
    "lines",
    [
        (),
        ("FN:Martial",),
        ("TEL:0612345678",),
        ("FN:\u200b", "N:;;;;", "TEL:0612345678"),
        ("FN:Martial", "TEL:abc", "EMAIL:abc"),
        # Une ligne abîmée n'est pas devinée.
        ("FN:Martial", "TEL 0612345678", 'TEL;TYPE="CELL:0612345678', "TEL;TYPE=CELL"),
    ],
)
def test_a_card_that_reaches_nobody_is_left(lines: tuple[str, ...]) -> None:
    assert read_vcards(_card(*lines) + ICLOUD) == (MARTIAL,)


def test_a_cut_answer_gives_no_half_number() -> None:
    """Réponse interrompue : le dernier numéro serait celui de quelqu'un d'autre."""
    cut = "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Zoé\r\nTEL:+33 6 12 34"
    assert read_vcards(ICLOUD + cut) == (MARTIAL,)
    assert read_vcards(f"{cut}\r\n{ICLOUD}") == (MARTIAL,)


def test_two_people_of_the_same_name_are_both_there() -> None:
    text = _card("FN:Zoé", "TEL:0611111111") + _card("FN:Zoé", "TEL:0622222222")
    assert read_vcards(text) == (Contact("Zoé", "0611111111"), Contact("Zoé", "0622222222"))


# ─── Un texte qui n'est pas fiable ────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    ["", "\n\n", "\0", "bonjour", "BEGIN:VCALENDAR\r\nEND:VCALENDAR", "END:VCARD", "BEGIN:VCARD"],
)
def test_another_text_has_no_contact(text: str) -> None:
    assert read_vcards(text) == ()


def test_the_number_of_contacts_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vcard, "MAX_CONTACTS", 2)
    text = "".join(_card(f"FN:n{n}", "TEL:0612345678") for n in range(5))
    assert [one.name for one in read_vcards(text)] == ["n0", "n1"]


def test_a_long_line_is_not_read_in_pieces() -> None:
    """Une note sans fin donnerait un numéro qu'elle ne fait que citer."""
    trap = "TEL;TYPE=CELL:0600000000"
    for before in ("NOTE:", "PHOTO;ENCODING=b:", "FN:"):
        for size in (vcard._MAX_LINE_CHARS, 2 * vcard._MAX_LINE_CHARS):
            long_line = before + "x" * (size - len(before)) + trap
            assert _only("FN:Zoé", long_line, "TEL:0612345678") == Contact("Zoé", "0612345678")


def test_a_photo_is_not_put_together() -> None:
    """Elle tient sur des milliers de lignes, et ne sert à rien ici."""
    photo = "PHOTO;ENCODING=b;TYPE=JPEG:" + "\r\n ".join(["A" * 74] * 5_000)
    text = _card("FN:Martial", photo, "TEL:0612345678")
    assert max(map(len, vcard._lines(text))) < 2 * vcard._MAX_LINE_CHARS
    assert read_vcards(text) == (Contact("Martial", "0612345678"),)


@pytest.mark.parametrize(
    "line",
    [
        "TEL" + ";TYPE=CELL" * 700 + '"',
        "TEL" + ';"a"' * 1_900 + "x",
        "a." * 3_900,
        "FN:" + "\\" * 7_000,
        "N:" + ";" * 7_000,
        "TEL:" + "+" * 7_000,
        "EMAIL:" + "a." * 3_500,
        "EMAIL:" + "a" * 3_500 + "@" * 3_500,
    ],
)
def test_a_trapped_line_does_not_slow_down(line: str) -> None:
    """Répétée, elle ne doit pas occuper le PC."""
    assert MARTIAL in read_vcards(_card(*[line] * 200) + ICLOUD)


_PIECES = st.sampled_from(
    [
        *("BEGIN:VCARD\n", "END:VCARD\n", "VERSION:2.1\n", "FN:", "N:", "TEL", "EMAIL:", "\r\n"),
        *(";TYPE=CELL", ";PREF=", "0612345678", "a@b.fr", ":", ";", "=", '"', " ", "\\", "tel:"),
        *(";QUOTED-PRINTABLE", ";CHARSET=", "=C3", "%", "\ud800", "\0", "é"),
    ]
)


@given(st.lists(st.one_of(_PIECES, st.text(max_size=5)), max_size=40).map("".join))
def test_no_text_makes_it_fail(text: str) -> None:
    for contact in read_vcards(text):
        assert contact.name and (contact.phone or contact.email)
