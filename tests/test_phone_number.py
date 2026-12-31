"""Numéro de téléphone : la même ligne au bout du fil, quelle que soit la façon de l'écrire.

L'indicatif jamais deviné est vérifié dans `test_actions_contract.py`.
"""

from __future__ import annotations

import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from shared.phone_number import tidy_phone, with_plain_digits

# Écrits par leur numéro : au milieu d'une ligne, ils en retourneraient le sens.
_ARABIC = str.maketrans({str(digit): chr(0x0660 + digit) for digit in range(10)})
_WIDE = str.maketrans({str(digit): chr(0xFF10 + digit) for digit in range(10)})
_WIDE_PLUS = "\uff0b"

# Surtout des chiffres et ce qui les entoure : le hasard seul les évite.
_AWKWARD = st.text(
    st.one_of(
        st.sampled_from("0012345679+() .-/\t\n\u00a0\u200e\u202a\u202c\uff0b\u0663\uff13²a"),
        st.characters(),
    ),
    max_size=25,
)


@pytest.mark.parametrize(
    ("written", "plain"),
    [
        ("0123456789".translate(_ARABIC), "0123456789"),
        ("0123456789".translate(_WIDE), "0123456789"),
        (f"{_WIDE_PLUS}33 6", "+33 6"),
        ("le 30 à 20 h, 5 m²", "le 30 à 20 h, 5 m²"),
        ("", ""),
    ],
)
def test_digits_of_any_writing_become_plain(written: str, plain: str) -> None:
    assert with_plain_digits(written) == plain


@settings(deadline=None)
@given(_AWKWARD)
def test_plain_digits_take_the_place_of_the_others(text: str) -> None:
    """Signe pour signe : une place trouvée dans la copie est la même dans le texte."""
    plain = with_plain_digits(text)
    assert len(plain) == len(text)
    for before, after in zip(text, plain, strict=True):
        if before.isdecimal():
            assert after in "0123456789" and int(after) == int(before)
        else:
            assert after == ("+" if before == _WIDE_PLUS else before)


@pytest.mark.parametrize(
    "written",
    [
        # WhatsApp et les contacts d'un téléphone entourent un numéro de signes invisibles.
        "\u202a+33 6 12 34 56 78\u202c",
        "\u2066+33\u00a06\u00a012\u00a034\u00a056\u00a078\u2069",
        "\u200e06 12 34 56 78",
        "06\u200b12\u00ad34\u200b56\u206078",
        f"{_WIDE_PLUS}33 6 12 34 56 78",
        "06 12 34 56 78".translate(_ARABIC),
        "\u202a+33\u202c 6 12 34 56 78".translate(_WIDE),
        # Sans les deux premiers chiffres, il resterait « +612345678 » : quelqu'un, en Australie.
        f"+{'33'.translate(_ARABIC)}612345678",
        # Souvent écrit ainsi au bas d'un e-mail.
        "(+33) 6 12 34 56 78",
        " (0033) 6 12 34 56 78",
    ],
)
def test_a_copied_number_is_the_one_that_shows(written: str) -> None:
    assert tidy_phone(written, "FR") == "+33612345678"


@pytest.mark.parametrize(
    ("written", "tidy"),
    [
        ("+212 06 12 34 56 78", "+212612345678"),
        ("+32 0470 12 34 56", "+32470123456"),
        ("+44 07911 123456", "+447911123456"),
        ("0044 07911 123456", "+447911123456"),
        ("+41 079 123 45 67", "+41791234567"),
        ("+262 0692 12 34 56", "+262692123456"),
        ("+596 0696 12 34 56", "+596696123456"),
        ("+33 06 12 34 56 78", "+33612345678"),
        ("+44 (0)7911 123456", "+447911123456"),
        # Un zéro plus loin appartient au numéro.
        ("+44 7900 012345", "+447900012345"),
        ("+20 100 012 3456", "+201000123456"),
        # Deux zéros : ce n'est plus celui du numéro local.
        ("+44 007911 123456", "+44007911123456"),
    ],
)
def test_the_zero_of_a_local_number_is_not_dialed_from_abroad(written: str, tidy: str) -> None:
    """Avec lui, le lien de WhatsApp ne trouve personne."""
    assert tidy_phone(written, "FR") == tidy_phone(written, "") == tidy


@pytest.mark.parametrize(
    "code",
    [
        *("20", "27", "31", "32", "33", "40", "41", "43", "44", "46", "49", "61", "64", "81", "82"),
        *("84", "90", "91", "212", "213", "262", "353", "358", "590", "594", "596", "972"),
    ],
)
def test_where_a_number_never_starts_with_zero(code: str) -> None:
    for written in (f"+{code} 0612345678", f"00{code}0612345678", f"+{code} (0)612345678"):
        assert tidy_phone(written, "") == f"+{code}612345678"


@pytest.mark.parametrize(
    ("written", "tidy"),
    [
        ("+39 06 1234 5678", "+390612345678"),
        ("+39 (0)6 1234 5678", "+390612345678"),
        ("0039 (0)6 1234 5678", "+390612345678"),
        ("+378 (0)549 88 29 14", "+3780549882914"),
        ("+225 (0)7 12 34 56 78", "+2250712345678"),
        ("+226 (0)1 23 45 67", "+22601234567"),
        ("+229 (0)1 97 12 34 56", "+2290197123456"),
        ("+242 (0)6 123 4567", "+242061234567"),
        # Pays que rien ne dit : « (0) » s'en va, un zéro écrit sans parenthèses reste.
        ("+380 (0)44 123 45 67", "+380441234567"),
        ("+380 (0\u200b)44 123 45 67", "+380441234567"),
        ("00380 (0)44 123 45 67", "+380441234567"),
        ("+380 044 123 45 67", "+3800441234567"),
    ],
)
def test_a_zero_that_is_dialed_stays(written: str, tidy: str) -> None:
    """À Rome ou à Abidjan, sans lui, personne ne répond."""
    assert tidy_phone(written, "FR") == tidy


@pytest.mark.parametrize(
    "written",
    [
        *("#31#06 12 34 56 78", "*21*0612345678#", "＃31＃0612345678"),
        *("06 12 34 56 78,1234", "01 23 45 67 89;12", "+33 1 23 45 67 89,,4521", "0612345678，٣"),
    ],
)
def test_what_a_phone_dials_besides_a_number_does_not_join_it(written: str) -> None:
    """Collés au numéro, ces chiffres feraient celui de quelqu'un d'autre."""
    assert tidy_phone(written, "FR") == tidy_phone(written, "") == ""


def test_a_comma_after_a_number_is_not_part_of_it() -> None:
    assert tidy_phone("06 12 34 56 78, ", "FR") == "+33612345678"


@settings(deadline=None)
@given(_AWKWARD, st.sampled_from(["FR", "BE", ""]))
def test_tidying_twice_changes_nothing(text: str, country: str) -> None:
    """Une fiche remet en forme un numéro que la demande avait déjà donné."""
    tidy = tidy_phone(text, country)
    assert tidy_phone(tidy, country) == tidy
    assert re.fullmatch(r"\+?[0-9]*", tidy)
