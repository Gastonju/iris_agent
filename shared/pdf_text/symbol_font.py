"""Lettres et signes de la police Symbol, celle des formules faites avec Word ou MathType.

Un PDF en donne le numéro de case (U+F061) au lieu de la lettre affichée (α).
"""

from __future__ import annotations

import re

# Cases 0x20 à 0x7E puis 0xA1 à 0xFE. La case 0x26 est le point de dérivée de MathType, et
# quatre cases servent de puces dans Wingdings.
_FIRST_CELLS = (
    " !∀#∃%˙∋()∗+,−./0123456789:;<=>?"
    "≅ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ[∴]⊥_‾αβχδεφγηιϕκλμνοπθρστυϖωξψζ{|}∼"
)
_LAST_CELLS = (
    "ϒ′≤/∞ƒ•♦♥♠↔←↑→↓°±″≥×∝∂•÷≠≡≈…|—↵ℵℑℜ℘⊗⊕∅∩∪⊃⊇⊄⊂⊆∈∉∠∇®©™∏√⋅•∧∨⇔⇐⇑⇒⇓◊⟨®©™∑⎛⎜⎝⎡⎢⎣⎧⎨⎩⎪•⟩∫⌠⎮⌡⎞⎟⎠⎤⎥⎦⎫⎬⎭"
)
_LETTERS = {0xF020 + cell: letter for cell, letter in enumerate(_FIRST_CELLS)} | {
    0xF0A1 + cell: letter for cell, letter in enumerate(_LAST_CELLS)
}
# Tiret en fin de ligne, que Qt et Chrome donnent sous un numéro sans signe.
_LETTERS[0xFFFE] = "-"
# Devant un mot en début de ligne, les autres cases sont aussi des puces.
_BULLET_RE = re.compile(r"^[\uf020-\uf0ff](?=\s+[^\W\d_a-z][^\W\d_]+)", re.MULTILINE)


def readable_symbols(text: str) -> str:
    """Remplace les numéros de case par les lettres et signes affichés."""
    return _BULLET_RE.sub("•", text).translate(_LETTERS)
