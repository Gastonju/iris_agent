"""Texte venu d'ailleurs : ce qui est retiré, ce qui reste."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from shared.clean_text import clean_line, several_lines

_FAMILY = "👨\u200d👩\u200d👧"
_PERSIAN = "می\u200cخواهم"

# Surtout des signes invisibles, des espaces et de quoi les entourer : le hasard seul les évite.
_AWKWARD = st.text(
    st.one_of(
        st.sampled_from("ab.@/ \t\n\r\u00a0\u2028\u200b\u200c\u200d\u202a\u202e\ufeff👩é٣"),
        st.characters(),
    ),
    max_size=40,
)


@pytest.mark.parametrize(
    ("written", "seen"),
    [
        ("  Ciné \t avec\n Thomas ", "Ciné avec Thomas"),
        ("Le\u00a0Petit\u2028Bistrot", "Le Petit Bistrot"),
        # Il retourne le sens de lecture : « moc.elpmaxe » se lirait « example.com ».
        ("\u202emoc.elpmaxe\u202c", "moc.elpmaxe"),
        ("06\x00 12\u200b34", "06 1234"),
        ("\ufeffFilm", "Film"),
    ],
)
def test_what_does_not_show_is_removed(written: str, seen: str) -> None:
    assert clean_line(written, 100) == seen


@pytest.mark.parametrize("text", [_FAMILY, _PERSIAN, f"Soirée {_FAMILY} !"])
def test_a_family_emoji_and_a_persian_word_stay_whole(text: str) -> None:
    assert clean_line(text, 100) == text
    assert several_lines(text, 100) == text


@pytest.mark.parametrize(
    "written",
    ["exa\u200dmple.com", "exam\u200c\u200dple.com", "\u200dexample.com", "example.com\u200c"],
)
def test_nothing_hides_inside_an_address(written: str) -> None:
    """« exa·mple.com » se lit comme le vrai site, et n'y mène pas."""
    assert clean_line(written, 100) == "example.com"


@pytest.mark.parametrize("value", [None, 12, 1.5, True, ["Dune"], {"a": 1}, b"Dune"])
def test_only_a_text_is_read(value: object) -> None:
    assert clean_line(value, 100) == ""
    assert several_lines(value, 100) == ""


def test_a_long_text_is_cut_and_never_ends_on_a_hole() -> None:
    assert clean_line("abc def", 4) == "abc"
    # Coupé juste après un signe de liaison, l'emoji ne garde que ce qui se voit.
    assert clean_line(_FAMILY, 2) == "👨"
    assert several_lines("abc\n\ndef", 5) == "abc"


def test_lines_are_kept_but_not_the_holes_between_them() -> None:
    assert several_lines("\nBonjour,\r\n\r\n\r\n\r\n  à  demain \n", 100) == "Bonjour,\n\nà demain"


@given(_AWKWARD, st.integers(1, 45))
def test_cleaning_twice_changes_nothing(text: str, longest: int) -> None:
    """Un titre envoyé à un agenda en ligne puis relu doit rester le même."""
    line, lines = clean_line(text, longest), several_lines(text, longest)
    assert clean_line(line, longest) == line
    assert several_lines(lines, longest) == lines
    assert len(line) <= longest
    assert len(lines) <= longest
