"""Autonomous Actions : les numéros, adresses et liens qui restent sur le PC, ou que l'IA ajoute."""

from __future__ import annotations

import re
import time as clock
from typing import Any

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from modules.autonomous_actions.use_cases.understand_private import (
    hide,
    only_given,
    phone_said,
    private_words,
    show,
)

PAIRS = ("06", "12", "34", "56", "78")
PHONE = "0612345678"
_ARABIC = str.maketrans({str(digit): chr(0x0660 + digit) for digit in range(10)})
_WIDE = str.maketrans({str(digit): chr(0xFF10 + digit) for digit in range(10)})

# Ce qui sépare les chiffres d'un numéro. Écrits par leur code : beaucoup se ressemblent.
SEPARATORS = {
    "rien": "",
    "espace": " ",
    "point": ".",
    "tiret": "-",
    "barre": "/",
    "virgule": ",",
    "tiret bas": "_",
    "deux-points": ":",
    "tabulation": "\t",
    "retour": "\n",
    "retour de Windows": "\r\n",
    "retour et marge": "\n  ",
    "espace insécable": "\u00a0",
    "espace fine": "\u2009",
    "espace fine insécable": "\u202f",
    "demi-cadratin": "\u2013",
    "cadratin": "\u2014",
    "tiret insécable": "\u2011",
    "moins": "\u2212",
    "point médian": "\u00b7",
    "puce": "\u2022",
    "invisible": "\u200b",
    "sens de lecture": "\u202c\u202a",
    "parenthèses": ") (",
    "tiret entouré": " \u2013 ",
}
_ANY_SEPARATOR = pytest.mark.parametrize("sign", SEPARATORS.values(), ids=SEPARATORS)


# ─── Ce qui ne part pas ───────────────────────────────────────────────────────


@_ANY_SEPARATOR
def test_a_number_never_leaves_however_it_is_spaced(sign: str) -> None:
    """L'écran, le README et l'accord le promettent."""
    phone = sign.join(PAIRS)
    text = f"Appelle le {phone} ce soir"
    words = private_words([text])
    assert words == (phone,)
    assert hide(text, words) == "Appelle le ⟦1⟧ ce soir"
    assert show(hide(text, words), words) == text


@pytest.mark.parametrize(
    "phone",
    [
        "06 12 34 56 78".translate(_ARABIC),
        "06.12.34.56.78".translate(_WIDE),
        "\uff0b33 6 12 34 56 78",
        "+33 (0)6 12 34 56 78",
        "+32 475/12 34 56",
        "02/123.45.67",
        "555-123-4567",
        "5123 4567",
        # Un début, un milieu ou une fin qui ressemble à une date ou à une heure.
        "06/12 34 56 78",
        "06-12 34 56 78",
        "04/76.12.34.56",
        "06.10.11.12.08",
        "06 10 11 12 08",
        "06/12 10.11.12",
        "06/12 10.11 12",
        "01-02-03 04 05",
        "06.12.11.2026",
        "01/12/2011/22",
        "06 12 34 20.30",
        "06 12:34 56 78",
        "06:12:34:56:78",
        "06h12h34h56h78",
        "+33 6 12 10.11.12",
        "0033 6 12 10.11.12",
        "+32 470 12.11.10",
        "0470 12.11.10",
        "06 12h34 56 78",
        "555 123 2027",
        "2012 0612 345",
        "+49 2012 012345678",
        "+49-2012 012345678",
        "+49 2 - 012345678",
        # La seconde ligne n'est pas un numéro entier à elle seule.
        "0470\n555 123 45678",
    ],
)
def test_a_number_that_looks_like_something_else_is_hidden(phone: str) -> None:
    """Dans le doute, il est caché : `show` le remet au retour."""
    text = f"Mon numéro, {phone} (perso)"
    words = private_words([text])
    assert hide(text, words) == "Mon numéro, ⟦1⟧ (perso)"
    assert show(hide(text, words), words) == text


@pytest.mark.parametrize(
    "text",
    [
        "le 30.12.2026 19h30",
        "le 30/12/2026 20 h",
        "2026-12-30 20:00",
        "le 30/12 à 20 h",
        "le 30/12 20h30",
        "le 05/12/26 20:30",
        "le 05-12-26, 20.30",
        "le 05.12.26,20.30",
        "le 30\u00b712\u00b72026 19\u00a0H\u00a030",
        "le 2026\u201112\u201130 20:00, ou le 05\u201312\u201326 20:30",
        "les 30/12/26 02/01/27",
        "du 30/12/2026 - 02/01/2027",
        "du 30/12/2026-02/01/2027, ou 2027-01-09-2027-01-16",
        "le 30/12/2026 19h30-21h30",
        "de 19h30 - 21h30, ou 20:15 22:45",
        "réunion 9.00-10.30, puis 14.00\u201316.30",
        # Collé d'une page de billets : la date et son heure sans un mot entre les deux.
        "samedi 5 décembre 2026 20h30",
        "sam. 12 janv. 2027 20:30, salle 4",
        "le 12 janvier 2027 | 20h30",
        "le 12 janvier 2027 \u2022 20h30 - 22h30",
        "Samedi 12 janvier 2027\n20h30-22h\n4 personnes",
        "Samedi 12 janvier 2027\n20h30\nChez Ada",
        "Sat, Jan 12, 2027 8:30 PM",
        "Jan 12 2027 8.30 pm",
        "Jan 12 8:30-10:30pm",
        "mardi 05 20h30-22h30",
        "mardi 12 20.30 - 22.30",
        "le 05/12 20h30 12 personnes",
        "le 05/12 20h30-22h",
        "le 05/12 20-22h30, ou 20h30/22h30",
        "le 12/01 8-10 pm, ou 20\u201322 h",
        "le 12/01 8-10 PM",
        "le 30.12 20h30, ou 2027/01/12 20 h",
        "du 12-15/01 20h30, ou 12-15/01 20 h",
        "du 12/01-15/01, ou 12/01/27-15/01/27",
        "TGV 6123 05/12 8h30",
        "le 30/12/26 4 personnes",
        "le 05/12/2026 12 rue Hoche",
        "le 30.12.2026 19h30".translate(_ARABIC),
        "samedi 9 janvier 2027 : 20h30",
        "samedi 9 janvier 2027 / 20h30",
        "Rdv @ Lyon. Ca va ?",
        "Dinner @ Mario. It starts at 8",
        "3/4 de 250 000 €, chambre 12, 38000 Grenoble",
        "",
    ],
)
def test_dates_and_hours_stay_readable(text: str) -> None:
    """« Plutôt à 21 h » : l'IA doit voir l'heure qu'elle change."""
    assert private_words([text]) == ()
    assert hide(text, ()) == text


@pytest.mark.parametrize(
    ("text", "hidden"),
    [
        ("Le 30/12/2026 06/12/34/56/78 !", "Le 30/12/2026 ⟦1⟧ !"),
        ("20h30 06 12 34 56 78 30/12", "20h30 ⟦1⟧ 30/12"),
        ("20h30 123 4567 30/12", "20h30 ⟦1⟧ 30/12"),
        ("9.00-10.30 06 12 34 56 78", "9.00-10.30 ⟦1⟧"),
        ("06 12 34 56 78 20h30-22h", "⟦1⟧ 20h30-22h"),
        ("+32 470 12 34 56 12/01 20h30", "⟦1⟧ 12/01 20h30"),
        ("le 12 janvier 2027 20h30 06 12 34 56 78", "le 12 janvier 2027 20h30 ⟦1⟧"),
        # Ses quatre derniers chiffres ont l'air d'une année.
        ("call 555 123 2027 8:30pm", "call ⟦1⟧ 8:30pm"),
        # Entier sur sa ligne : les nombres d'à côté servent à l'IA.
        ("Table pour 4\n06 12 34 56 78\n38000 Grenoble", "Table pour 4\n⟦1⟧\n38000 Grenoble"),
        ("Le 12 janvier 2027\r\n06 12 34 56 78\r\n2", "Le 12 janvier 2027\r\n⟦1⟧\r\n2"),
        ("Ada\n+32 470 12 34 56\n1000 Bruxelles", "Ada\n⟦1⟧\n1000 Bruxelles"),
        ("Pour 4\n0032 470 12 34 56\n1000 Bruxelles", "Pour 4\n⟦1⟧\n1000 Bruxelles"),
        ("Table for 4\n555-123-4567\n12 Main St", "Table for 4\n⟦1⟧\n12 Main St"),
        ("Table for 4\n1-555-123-4567\n12 Main St", "Table for 4\n⟦1⟧\n12 Main St"),
        ("Table for 4\n5551234567\n12 Main St", "Table for 4\n⟦1⟧\n12 Main St"),
        ("Table for 4\n1 (555) 123-4567\n12 Main St", "Table for 4\n⟦1⟧\n12 Main St"),
        ("Ada\n+32 470 12 34 56.\n1000 Bruxelles", "Ada\n⟦1⟧.\n1000 Bruxelles"),
        ("1\n06 12 34 56 78\n2\n07 98 76 54 32", "1\n⟦1⟧\n2\n⟦2⟧"),
        ("1. 06 12 34 56 78\n2. 07 98 76 54 32", "1. ⟦1⟧\n2. ⟦2⟧"),
        ("Table 4 (06 12 34 56 78)", "Table 4 (⟦1⟧)"),
        ("Table pour 4 -- 06 12 34 56 78", "Table pour 4 -- ⟦1⟧"),
        ("Appelle le +33 (0) 06 12 34 56 78 vite", "Appelle le ⟦1⟧ vite"),
        ("le 12 janvier 2027 06 12 34 56 78", "le 12 janvier 2027 ⟦1⟧"),
        ("le 12 janvier 2027 06.12 34 56 78", "le 12 janvier 2027 ⟦1⟧"),
        ("le 12 janvier 2027 02 123 45 67", "le 12 janvier 2027 ⟦1⟧"),
        # Coupé par la fin d'une ligne : il est caché en entier.
        ("Appelle le 06\n12 34 56 78 vite", "Appelle le ⟦1⟧ vite"),
        ("0033 6 12 34 56\n78 demain", "⟦1⟧ demain"),
        # L'heure ou la date de devant ne le rend pas entier sur sa ligne.
        ("Rdv 09:30 06 12 34 56\n78 demain", "Rdv 09:30 ⟦1⟧ demain"),
        ("Rdv 05/12 06 12 34 56\n78 demain", "Rdv 05/12 ⟦1⟧ demain"),
        ("Rdv 05/12/26 06 12 34 56\n78 demain", "Rdv 05/12/26 ⟦1⟧ demain"),
        ("+49 171 123 45\n67 demain", "⟦1⟧ demain"),
        ("+32\n0470 12 34 56 demain", "⟦1⟧ demain"),
        # Dans le doute aussi : ses six derniers chiffres ont l'air d'une date.
        ("38000\n0511 08.11.00\n12 rue Hoche", "38000\n⟦1⟧\n12 rue Hoche"),
        ("38000\n071 12.11.10 demain", "⟦1⟧ demain"),
        ("2012 0818 20h30-22h", "⟦1⟧ 20h30-22h"),
        ("1 (555) 123-4567", "⟦1⟧"),
        ("8 (912) 345-67-89", "⟦1⟧"),
        ("06 12 34 56 78 20 h ou 21 h", "⟦1⟧ 20 h ou 21 h"),
        ("06 12 34 56 78, 07 98 76 54 32", "⟦1⟧, ⟦2⟧"),
        ("06 12 34 56 78 (07 98 76 54 32)", "⟦1⟧ (⟦2⟧)"),
        ("06 12 34 56 78\n07 98 76 54 32", "⟦1⟧\n⟦2⟧"),
        ("06.12.34.56.78/07.98.76.54.32", "⟦1⟧/⟦2⟧"),
        ("0612345678 0798765432 20 h", "⟦1⟧ ⟦2⟧ 20 h"),
        ("Paul\n06 12 34 56 78\n2 places", "Paul\n⟦1⟧\n2 places"),
        ("30/12 06/12 34 56 78 20 h", "30/12 ⟦1⟧ 20 h"),
        ("le 30/12/26 06\n12\n34\n56\n78 20h30", "le 30/12/26 ⟦1⟧ 20h30"),
        ("+32470123456+33612345678", "⟦1⟧⟦2⟧"),
        ("+32470123456 jour et nuit", "⟦1⟧ jour et nuit"),
        ("Tél. + 33 6 12 34 56 78 + 07 98 76 54 32", "Tél. ⟦1⟧ + ⟦2⟧"),
        ("06 12 34 56 78 et 06 12 34 56 78", "⟦1⟧ et ⟦1⟧"),
        # Le plus long d'abord : un numéro peut en contenir un autre.
        ("612345678 ou +33612345678", "⟦2⟧ ou ⟦1⟧"),
        ("ada.1234567@example.com, ou 1234567", "⟦1⟧, ou ⟦2⟧"),
        # « Plutôt à 21 h » donnerait « 21 h 30 ».
        ("à 20 h 30 (06 12 34 56 78 sinon)", "à 20 h 30 (⟦1⟧ sinon)"),
        ("à 20 h 30 06 12 34 56 78", "à 20 h 30 ⟦1⟧"),
        ("à 20h 30. +33 6 12 34 56 78", "à 20h 30. ⟦1⟧"),
        # Sauf si ce ne sont pas des minutes, mais le début du numéro.
        ("à 20 h 06 02 34 56 78 pour deux", "à 20 h ⟦1⟧ pour deux"),
        ("à 20h 06 02 34 56 78 4 personnes", "à 20h ⟦1⟧ 4 personnes"),
        ("à 20 h 05 06 12 34 56 78", "à 20 h 05 ⟦1⟧"),
        ("à 20 h 05 02 123 45 67", "à 20 h 05 ⟦1⟧"),
    ],
)
def test_only_the_number_is_hidden(text: str, hidden: str) -> None:
    words = private_words([text])
    assert hide(text, words) == hidden
    assert show(hidden, words) == text


def test_a_text_made_to_slow_iris_down_does_not() -> None:
    """Collé dans un message, il figeait la fenêtre plus de vingt secondes."""
    start = clock.monotonic()
    private_words(["a" * 660 + " @ b." + "c" * 1330 + "@"])
    assert clock.monotonic() - start < 3


@pytest.mark.parametrize(
    "email",
    [
        "ada.b@example.com",
        "Ada.B@Example.co.uk",
        # Écrite pour tromper les robots, collée d'une page, ou coupée par la fin d'une ligne.
        "ada.b @ example.com",
        "ada.b  @\u00a0example.com",
        "ada.b@\nexample.com",
        "ada.b@\u200bexample.com",
        "\u200eada.b@example.com\u200e",
        "ada.b\u2060@\u2060example.com",
        "ada.b@exam\u00adple.com",
        "a\u200bda.b@example\u200b.com",
        "ada\u2011b@example.com",
        "ada.b\uff20example\uff0ecom",
        "ade\u0301.b@example.com",
        # Un clavier de téléphone ajoute une espace et une majuscule après le point.
        "ada.b@example. com",
        "ada.b@example. Com",
        "ada.b@example.\ncom",
        "ada.b @ example . com",
        "ada.b @ example. com",
        "ada.b @example. Com",
        "ada.b@ example .com",
        "ada.b @ example. be",
    ],
)
def test_an_email_never_leaves_however_it_is_written(email: str) -> None:
    """L'écran, le README et l'accord le promettent."""
    text = f"Mon adresse : {email}, ou {PHONE}."
    words = private_words([text])
    assert re.fullmatch("Mon adresse : ⟦[12]⟧, ou ⟦[12]⟧.", hide(text, words))
    assert show(hide(text, words), words) == text


@pytest.mark.parametrize(
    ("text", "hidden"),
    [
        ("Ada @ ada.b@example.com", "Ada @ ⟦1⟧"),
        ("écris à ada@example.com. Merci !", "écris à ⟦1⟧. Merci !"),
        ("Mon adresse :\nada@example.com\nMerci !", "Mon adresse :\n⟦1⟧\nMerci !"),
        ("20 h @ la gare, Thomas @ midi.", "20 h @ la gare, Thomas @ midi."),
        # L'heure et le prix servent à l'IA.
        ("dîner @ 20.30 chez Ada", "dîner @ 20.30 chez Ada"),
        ("dinner@7.30pm with Sam", "dinner@7.30pm with Sam"),
        ("2 places @ 12.50 €", "2 places @ 12.50 €"),
        ("ada@example.com.20h30", "⟦1⟧.20h30"),
        ("Mon compte : @ada.b", "Mon compte : @ada.b"),
    ],
)
def test_only_the_email_is_hidden(text: str, hidden: str) -> None:
    """Le reste sert à l'IA pour comprendre la fiche."""
    assert hide(text, private_words([text])) == hidden


def test_a_sign_written_by_the_person_comes_back() -> None:
    """« ⟦1⟧ » tapé par elle passerait pour celui d'Iris, et deviendrait un numéro."""
    text = "Voir ⟦1⟧, ⟦2⟧ et le 06 12 34 56 78"
    words = private_words([text])
    assert show(hide(text, words), words) == text


def test_a_sign_that_iris_did_not_put_disappears() -> None:
    assert show("Voici ⟦1⟧, ⟦0⟧⟦2⟧⟦9999⟧", (PHONE,)) == f"Voici {PHONE}, "


def test_more_numbers_than_a_message_can_hold_all_come_back() -> None:
    text = " ".join(f"n{number}" for number in range(1_000_000, 1_001_200))
    words = private_words([text])
    assert len(words) == 1_200
    assert show(hide(text, words), words) == text


_AWKWARD = st.lists(
    st.one_of(
        st.sampled_from(
            ["⟦1⟧", "⟦", "⟧", "ada@example.com", "ada @\u200bexample.com", "06 12 34 56 78", "20h"]
        ),
        st.text("0123456789 .,/-+:h\n\u2013\u200b\u0663", max_size=12),
        st.text(max_size=5),
    ),
    max_size=8,
).map("".join)


@settings(deadline=None)
@given(st.lists(_AWKWARD, max_size=3))
@example(["⟦1⟧2345678⟦2⟧"])
def test_what_is_hidden_always_comes_back_letter_for_letter(texts: list[str]) -> None:
    words = private_words(texts)
    for text in texts:
        assert show(hide(text, words), words) == text


def _four(of: st.SearchStrategy[Any]) -> st.SearchStrategy[list[Any]]:
    return st.lists(of, min_size=4, max_size=4)


_SIGN = st.sampled_from(list(SEPARATORS.values()))
# Les huit derniers chiffres d'un numéro, et ce qui sépare ses paires.
_PAIRS_AND_SIGNS = st.one_of(
    st.tuples(_four(st.integers(0, 99)), _SIGN.map(lambda sign: [sign] * 4)),
    # Mélangés, les signes peuvent aussi écrire un jour et une heure : « 01/02/11 12:02 ». Pas
    # au-delà de 59.
    st.tuples(_four(st.integers(60, 99)), _four(_SIGN)),
)


@settings(deadline=None)
@given(
    st.sampled_from(["0", "+33", "0033", "+33 (0)"]),
    st.integers(1, 9),
    _PAIRS_AND_SIGNS,
    st.sampled_from(
        ["", "Le 30/12/2026 ", "à 20h30 ", "au ", "Table 4, ", "janvier 2027 20h30 ", "12/01 "]
        + ["Pour 4\n", "janvier 2027 ", "1. "]
    ),
    st.sampled_from(
        ["", " 20 h", "\n4 personnes", " le 30/12", ", 30/12/26", " demain", ".", " 20h30-22h"]
        + [" 30/12 20h30", " 8-10 pm", " - 20h30", "\n38000 Grenoble"]
    ),
)
def test_no_piece_of_a_number_ever_leaves(
    start: str, first: int, line: tuple[list[int], list[str]], before: str, after: str
) -> None:
    """Quels que soient ses séparateurs et ce qui l'entoure, il est caché en entier."""
    pairs = [f"{sign}{pair:02d}" for pair, sign in zip(*line, strict=True)]
    text = f"{before}{start}{first}{''.join(pairs)}{after}"
    left, mark, right = hide(text, private_words([text])).partition("⟦1⟧")
    # Dans le doute, un nombre d'à côté peut l'être aussi.
    assert mark and before.startswith(left) and after.endswith(right)


# ─── Le numéro que la personne a dit ──────────────────────────────────────────


@pytest.mark.parametrize(
    "request_text",
    [
        "Écris à Paul 06 12 34 56 78 20 h au resto",
        "Écris à Paul 06 12 34 56 78\n20 h au resto",
        "Écris à Paul 06 12 34 56 78 20h30 au resto",
        "Écris à Paul 06 12 34 56 78 20\u202fh\u202f30",
        "Écris à Paul 0612345678 8 pm",
        "Écris à Paul 06.12.34.56.78 - 20 h",
        "Écris à Paul 06 12 34 56 78. 20 h, ça va ?",
        "Table pour 06 12 34 56 78 4 personnes",
        "Table pour 06 12 34 56 78 4pers.",
        "06 12 34 56 78 12 couverts",
        "06 12 34 56 78 2 places de ciné",
        "06 12 34 56 78 2 billets",
        "06 12 34 56 78 50 €",
        "06 12 34 56 78 150 euros",
        "06 12 34 56 78 15 min",
        "text 06 12 34 56 78 4 people",
        "text 06 12 34 56 78 2 guests",
        "text 06 12 34 56 78 2 seats",
        "Écris à Paul 06 12 34 56 78 30 décembre 20 h",
        "Écris à Paul 06 12 34 56 78 15 aout",
        "Écris à Paul 06 12 34 56 78 1er janvier",
        "text 06 12 34 56 78 30th of December",
        "06 12 34 56 78 3e étage",
        "Chez Ada 06 12 34 56 78 12 rue Hoche",
        "Écris à Paul 06 12 34 56 78 30/12",
        "Écris à Paul 06 12 34 56 78 30/12/2026 20 h",
        "Écris à Paul 06 12 34 56 78 30.12.26 4 personnes",
        "le 30/12 06 12 34 56 78",
        "à 20h30 06 12 34 56 78",
        "à 20 h 06 12 34 56 78",
        "Paul 06 12 34 56 78 / Julie 07 98 76 54 32",
        "06 12 34 56 78 / 07 98 76 54 32",
        "Chez Ada\n06 12 34 56 78\n38000 Grenoble",
        "\u202a06 12 34 56 78\u202c 20 h",
        # Le nombre d'à côté s'ajoutait au numéro : « 40612345678 ».
        "Table pour 4\n06 12 34 56 78",
        "Samedi 12 janvier 2027\n06 12 34 56 78\n38000 Grenoble",
        "Samedi 12 janvier 2027 06 12 34 56 78",
        "Pour 4 - 06 12 34 56 78",
        "Table 4 (06 12 34 56 78)",
        "1. 06 12 34 56 78\n2. 07 98 76 54 32",
        "06 12 34 56 78 20h30-22h",
        "06 12 34 56 78 30/12 20h30",
        "Appelle le 06\n12 34 56 78",
        "06 12 34 56 78 20 h".translate(_ARABIC),
        # Un mot de la liste qui ne compte rien : les deux derniers chiffres sont à lui.
        "06 12 34 56 78 places de ciné",
        "06 12 34 56 78 min.",
    ],
)
def test_what_touches_a_number_is_not_part_of_it(request_text: str) -> None:
    """L'heure d'à côté faisait perdre le numéro : le message partait sans destinataire."""
    assert phone_said("06 12 34 56 78", request_text) == PHONE


@pytest.mark.parametrize(
    "words",
    [
        "h heure heures min mn minute minutes am pm a.m. p.m. hour hours",
        "jour jours nuit nuits day days night nights",
        "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
        "janv fevr fév avr juil sept oct nov déc jan feb",
        "january february march april may june july august september october november december",
        "p pers personne personnes adulte adultes enfant enfants person persons people adults",
        "children kids invité invités guest guests place places couvert couverts seat seats",
        "billet billets ticket tickets euro euros rue avenue boulevard street",
    ],
)
def test_a_small_number_goes_with_the_word_it_counts(words: str) -> None:
    for word in words.split():
        assert phone_said(PHONE, f"06 12 34 56 78 12 {word}, merci") == PHONE, word


@pytest.mark.parametrize(
    ("request_text", "phone"),
    [
        ("+32 470 12 34 56 20 h", "+32470123456"),
        ("+32 470 12 34 56\n4 personnes", "+32470123456"),
        ("02 123 45 67 4 personnes", "021234567"),
        ("5123 4567 30/12 20h30", "51234567"),
        ("+44 07911 123456 8.30 pm", "+447911123456"),
        # Quatre chiffres : la fin du numéro, pas un petit nombre de places.
        ("+1 555 123 4567 places de ciné", "+15551234567"),
        ("Table for 4\n(555) 123-4567\n12 Main Street", "5551234567"),
        ("Ada\n+32 470 12 34 56\n1000 Bruxelles", "+32470123456"),
        ("Pour 4\n+32470123456\n1000 Bruxelles", "+32470123456"),
    ],
)
def test_a_number_from_elsewhere_is_read_the_same_way(request_text: str, phone: str) -> None:
    assert phone_said(phone, request_text) == phone


@pytest.mark.parametrize(
    "request_text",
    [
        "code 4512 06 12 34 56 78",
        # Copié d'une page : des tirets longs, des espaces qui ne coupent pas la ligne.
        "code 4512\u201306\u201312\u201334\u201356\u201378",
        "code 4512\u00a006\u00a012\u00a034\u00a056\u00a078",
        "table pour 4 06 12 34 56 78",
        "écris au 06 12 34 56 78 90",
        "écris au 0612345678 9 ce soir",
        # Sur deux lignes, la seconde peut le continuer ou dire autre chose.
        "Pour 4\n5123 4567",
        "5123 4567\n10115 Tallinn",
        "+372 5123 4567\n10115 Tallinn",
        "02 123 45 67\n1000 Bruxelles",
        "+49 171 123 45\n67",
        "+212\n06 12 34 56 78",
    ],
)
def test_a_number_mixed_with_another_one_is_asked_again(request_text: str) -> None:
    """Rien ne dit où il commence ou finit : le message irait à quelqu'un d'autre."""
    # L'IA ne rend que ce signe, et `show` remet tout ce qu'il cache.
    (hidden,) = private_words([request_text])
    assert phone_said(hidden, request_text) == ""


@pytest.mark.parametrize(
    ("value", "request_text", "kept"),
    [
        ("+33612345678", "écris au 06 12 34 56 78", PHONE),
        ("+33 6 12 34 56 78", "écris au 0612345678 20 h", PHONE),
        ("0033 6 12 34 56 78", "écris au 06.12.34.56.78", PHONE),
        ("0612345678", "écris au +33 6 12 34 56 78", "+33612345678"),
        ("06 12 34 56 78", "écris au 0033 (0)6 12 34 56 78", "+33612345678"),
        ("(+33) 6 12 34 56 78", "écris au (+33) 6 12 34 56 78", "+33612345678"),
        ("+ 33 6 12 34 56 78", "écris au + 33 (0)6 12 34 56 78 demain", "+33612345678"),
        ("+212 06 12 34 56 78", "écris au +212 06 12 34 56 78", "+212612345678"),
        ("00225 07 12 34 56 78", "écris au 00225 07 12 34 56 78", "+2250712345678"),
        ("06 12 34 56 78", "écris au + 33 6 12 34 56 78\n38000 Grenoble", "+33612345678"),
        # Ici, « + » veut dire « et » : ce n'est pas un numéro du Pérou.
        ("51 23 45 67", "écris à Ada + 51 23 45 67", "51234567"),
        ("06 12 34 56 78", "écris au 06\u201312\u201334\u201356\u201378", PHONE),
        ("06 12 34 56 78", "écris au 06\u00a012\u00a034\u00a056\n78", PHONE),
        # Un autre pays : ce n'est plus le même numéro.
        ("+32612345678", "écris au 06 12 34 56 78", ""),
        ("+33470123456", "écris au +32 470 12 34 56", ""),
    ],
)
def test_the_number_of_the_person_is_kept_not_the_one_of_the_ai(
    value: str, request_text: str, kept: str
) -> None:
    """« 06… » et « +336… » sont la même ligne, mais l'indicatif n'est jamais deviné."""
    assert phone_said(value, request_text) == kept


@pytest.mark.parametrize(
    ("value", "request_text"),
    [
        ("06 12 34 56", "écris au 06 12 34 56 78"),
        ("06 12 34 56", "écris au 06 12 34 56\n78"),
        ("06 12 34 56 78", "écris au 06 12 34 56 78 90"),
        ("06 12 34 56 78", "écris au 06 12 34 56 78 9 ce soir"),
        ("06 12 34 56 78", "écris au 0612345678 90 ce soir"),
        # Ni le mois de mai, ni « 90e ».
        ("06 12 34 56 78", "écris au 06 12 34 56 78 90 mais pas ce soir"),
        ("06 12 34 56 78", "écris au 06 12 34 56 78 90 e-mail aussi"),
        ("06 12 34 56 78", "écris au 3 06 12 34 56 78"),
        ("06 12 34 56 78", "écris au 06 12 34 56 78 120 000 personnes"),
        ("+32 470 12 34", "écris au +32 470 12 34 56"),
        ("06 12 34 56 78", "écris à Paul"),
        # Recopié tel quel, mais il lui manque un chiffre, ou il en a trop.
        ("+33 6 12 34 56 7", "écris au +33 6 12 34 56 7"),
        ("1234 5678 9012 3456", "écris au 1234 5678 9012 3456"),
        ("", "écris au 06 12 34 56 78"),
        ("06 12 34 56 7O", "écris au 06 12 34 56 78"),
        (None, "écris au 06 12 34 56 78"),
        (612345678, "écris au 06 12 34 56 78"),
        (["06 12 34 56 78"], "écris au 06 12 34 56 78"),
    ],
)
def test_a_piece_of_a_number_is_never_a_number(value: object, request_text: str) -> None:
    """Le message irait à quelqu'un d'autre : mieux vaut le redemander."""
    assert phone_said(value, request_text) == ""


# ─── Ce que l'IA ajoute ───────────────────────────────────────────────────────


@_ANY_SEPARATOR
def test_a_number_added_by_the_ai_goes_and_the_hour_stays(sign: str) -> None:
    added = sign.join(("06", "99", "99", "99", "99"))
    text = f"Appelle-moi au {added} 20 h, ou {added}, le 30/12/2026 19h30."
    kept = "Appelle-moi au  20 h, ou , le 30/12/2026 19h30."
    assert only_given(text, "écris à Paul") == kept
    # Celui de la personne n'en couvre pas un autre.
    assert only_given(text, f"écris à Paul, je suis au {PHONE}") == kept


def test_a_number_added_by_the_ai_goes_from_nine_digits() -> None:
    """Un numéro belge en a neuf. Plus court, ce peut être une commande."""
    assert only_given("Au 02 123 45 67, commande 12345678", "") == "Au , commande 12345678"


@_ANY_SEPARATOR
def test_a_number_given_by_the_person_stays_however_it_is_spaced(sign: str) -> None:
    text = f"Appelle-moi au {sign.join(PAIRS)} 20 h."
    assert only_given(text, "je suis au 06 12 34 56 78 4 personnes") == text
    assert only_given(text, f"je suis au {sign.join(PAIRS)}\n38000 Grenoble") == text


@pytest.mark.parametrize(
    ("text", "written"),
    [
        ("Voici +33 6 12 34 56 78.", "je suis au 06 12 34 56 78"),
        ("Voici 06 12 34 56 78.", "je suis au +33 (0)6 12 34 56 78"),
        ("Appelle le 06 12 34 56 78 (04 76 12 34 56 en journée)", "0612345678, 0476123456"),
        ("Voici :\n06 12 34 56 78\n04 76 12 34 56", "0612345678 ou 0476123456"),
        ("Appelle le 06 12 34 56 78, ou le 04 76 12 34 56", "06.12.34.56.78/04.76.12.34.56"),
        ("Voici 612 345 678", "je suis au 612 345 678\n38000 Grenoble"),
        # Un autre nombre touche celui de la personne : il est à elle quand même.
        ("Le code est 4512, et mon 06 12 34 56 78", "code 4512 06 12 34 56 78"),
        ("Rappelle le 06 12 34 56 78 deux fois", "rappelle le 06 12 34 56 78 2 fois"),
        ("Au 14 rue Neuve 75011, 06 12 34 56 78", "14 rue Neuve 75011 +33 6 12 34 56 78"),
        # Des points et une barre : ni l'adresse d'un serveur, ni une page.
        ("Voici 06.12.34.56.78/04.76.12.34.56", "0612345678 et 0476123456"),
        ("Rendez-vous le 30.12.2026 19h30", ""),
        ("Rendez-vous le 05/12/2026 12 rue Hoche", ""),
        ("Rendez-vous le 05.12.26 20.30, 4 personnes", ""),
        ("Du 30/12/2026 - 02/01/2027, 19h30-21h30", ""),
        ("Cinéma mardi 12 20h30-22h30, ou le 05/12 20h30 12 personnes", ""),
        ("See you Jan 12 8:30-10:30pm, or Jan 12 2027 8:30 pm", ""),
        ("Un prix de 1 000 000 €, commande 12345678", ""),
        ("", ""),
    ],
)
def test_what_the_person_gave_and_what_is_not_a_number_stay(text: str, written: str) -> None:
    assert only_given(text, written) == text


@pytest.mark.parametrize("written", ["réf 90612345678", "réf 06123456789", "06 12 34 56 7"])
def test_digits_inside_a_longer_number_are_not_a_number(written: str) -> None:
    assert only_given("Appelle le 06 12 34 56 78.", written) == "Appelle le ."


@pytest.mark.parametrize(
    "link",
    [
        "evil.com",
        "EVIL.COM/login",
        "Evil.Com/login",
        "Evil.Com",
        "evil.ru",
        "EVIL.RU",
        "evil.be",
        "evil.de",
        "evil.de/login?a=1",
        "bit.ly",
        "bit.ly/AbC",
        "x.com/evil",
        "t.co/AbC",
        "arnaque.shop",
        "ARNAQUE.XYZ",
        "ARNAQUE.SHOP",
        "paris2024.fr",
        "evil.co.uk",
        "evil.com.br",
        "evil.photography/login",
        "evil.example:8080/login",
        "192.168.0.1/login",
        "192.168.0.1:8080/login",
        "http://192.168.0.1",
        "HTTPS://evil.example",
        "www.evil.example",
        *(f"evil.{end}" for end in ("online", "site", "store", "top", "club", "live", "link")),
        *(f"evil.{end}" for end in ("click", "pro", "dev", "app", "info", "biz", "net", "org")),
    ],
)
def test_a_link_added_by_the_ai_goes(link: str) -> None:
    """Il partirait sous le nom de la personne, qui relit vite."""
    assert only_given(f"Salut, voir {link}, à demain", "écris à Paul") == "Salut, voir , à demain"
    assert only_given(f"Voir {link}.", "va sur autre-site.example/page") == "Voir ."
    # Celui que la personne a écrit reste, à la lettre.
    assert only_given(f"Voir {link}.", f"parle de {link} à Paul") == f"Voir {link}."


@pytest.mark.parametrize(
    "text",
    [
        "p.ex. demain, c.-à-d. mardi",
        "M.Dupont arrive, M.Dupont/Julie aussi",
        "à demain.Il arrive",
        "Demain.Info à 9h30/10h",
        "le plan.pdf et le 20.30",
        "du pain, du vin, etc.",
        "à 20h30.tu viens ?",
        "a.m. ou p.m., la S.N.C.F., le Ph.D",
        "3.5 km, 192.168.0.1, 1.234.567 €",
    ],
)
def test_words_with_a_dot_are_not_links(text: str) -> None:
    assert only_given(text, "") == text


@pytest.mark.parametrize(
    ("text", "written"),
    [
        # Leurs chiffres ressemblent à un numéro que la personne n'a pas donné seul.
        (
            "Rejoins zoom.example/j/1234567890, 20 h",
            "lien https://zoom.example/j/1234567890 3 fois",
        ),
        ("Écris à paul0699999999@example.com", "l'adresse de Paul0699999999@Example.com"),
        # « jean.li » a l'air d'un site.
        ("Écris à jean.li-dupont@example.com", "écris à jean.li-dupont@example.com"),
        # L'IA l'écrit d'un bloc.
        ("Écris à ada@example.com", "donne-lui ada @ Example.com"),
        ("Écris à ada@example.com", "donne-lui ada@example. Com"),
    ],
)
def test_a_given_link_or_email_stays_whole(text: str, written: str) -> None:
    assert only_given(text, written) == text


@pytest.mark.parametrize("before", ["(", "«\u202f", "l'", "...", "@", "piege(at)", "ici : -", "→"])
def test_nothing_in_front_of_a_link_protects_it(before: str) -> None:
    assert not re.search("evil|ru", only_given(f"Regarde {before}evil.ru !", ""))


def test_an_email_added_by_the_ai_goes() -> None:
    text = "Écris à jean.li@evil.ru ou paul@example.com"
    assert only_given(text, "écris à paul@example.com") == "Écris à  ou paul@example.com"
