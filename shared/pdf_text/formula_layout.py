"""Réécrit une formule en LaTeX, d'après la place de ses signes sur la page."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from itertools import pairwise
from statistics import median

from shared.pdf_text.page_drawing import Bar, PageDrawing

# Une grande parenthèse est faite de plusieurs morceaux empilés.
_BRACKET_PIECES = {
    piece: bracket
    for bracket, pieces in {
        "(": "⎛⎜⎝",
        ")": "⎞⎟⎠",
        "[": "⎡⎢⎣",
        "]": "⎤⎥⎦",
        "{": "⎧⎨⎩",
        "}": "⎫⎬⎭",
        "∫": "⌠⎮⌡",
    }.items()
    for piece in pieces
}
_BRACKET_TOPS = frozenset("⎛⎞⎡⎤⎧⎫⌠")
_OPENING, _CLOSING = frozenset("([{"), frozenset(")]}")
_PAIRS = {")": "(", "]": "[", "}": "{"}
_SPACED = frozenset("=<>≤≥≠≈≡∈∝→⇒⇔+−")
# Ces noms ont leurs bornes en dessous, plus larges qu'eux.
_BOUNDED_NAMES = frozenset({"lim", "max", "min", "sup", "inf"})
_NAMES = _BOUNDED_NAMES | {"exp", "log", "sin", "cos", "tan", "ln"}
_BOUNDED = _BOUNDED_NAMES | {"∑", "∏"}
_SIGNS_OF_NUMBER = frozenset("+−")
_PUNCTUATION = frozenset(",.;:")
_PRIMES = {"′": "'", "″": "''", "'": "'"}
_STARS = frozenset("*∗")
_ACCENTS = {"˙": "\u0307", "^": "\u0302"}
_OVERLINE = "\u0304"
_ACCENT_COMMANDS = {"\u0307": r"\dot", "\u0302": r"\hat", _OVERLINE: r"\bar"}
_COMMANDS = {"∫": r"\int", "∑": r"\sum", "∏": r"\prod", "{": r"\{", "}": r"\}", "%": r"\%"}
# Descendent sous la ligne : leur bas ne dit pas où elle est.
_BELOW_LINE = frozenset("fgjpqyQβγζημξρςφϕχψ")

# Distances et tailles, comparées à la hauteur d'une majuscule.
_AXIS = 0.36
_SIGN_SHIFT = 0.3
_RAISED = 0.2
_LOWERED_TOP = 0.5
_TALL = 0.8
_FULL_FRACTION = 2.0
_WIDE_GAP = 0.3
_FRACTION_GAP = 0.9
_PART_GAP = 0.15
_OVERLINE_GAP = 0.4
_LINE_GAP = 0.7
_LINE_REACH = 1.5
_DEFAULT_HEIGHT = 10.0
# En points. Les positions données par Qt sont arrondies au point près.
_ROUNDING = 2
_PIECES_GAP = 5

# Aucune vraie formule ne s'écrit ainsi : la réécriture s'est trompée.
_IMPLAUSIBLE_RE = re.compile(r"\(\)|\[\]|[(\[{/]\s*[=<>≤≥≈.,;:]|[=<>≤≥≈]\s*[)\]}]")


_LINE_RE = re.compile(r"(?P<bullet>(?:[•▪] *)?)(?P<formula>.+)", re.DOTALL)
_USELESS_SPACE_RE = re.compile(r" +(?=[ _^/,.;:)\]}]|$)")


class _UnreadableError(Exception):
    """Des signes ne sont pas là où une formule les mettrait."""


@dataclass(frozen=True)
class Glyph:
    """Signe, ou groupe de signes déjà réécrit, à sa place sur la page (en points)."""

    text: str
    left: float
    top: float
    right: float
    bottom: float
    # Hauteur du trait, pour une fraction.
    axis: float | None = None

    @property
    def height(self) -> float:
        """Hauteur du dessin."""
        return self.bottom - self.top

    @property
    def middle(self) -> float:
        """Milieu, de haut en bas."""
        return self.axis if self.axis is not None else (self.top + self.bottom) / 2

    @property
    def center(self) -> float:
        """Milieu, de gauche à droite."""
        return (self.left + self.right) / 2

    @cached_property
    def is_letter(self) -> bool:
        """Lettre ou chiffre, accent compris."""
        return self.axis is None and self.text[0].isalnum()


@dataclass
class _Line:
    """Équation en cours de lecture. `axis` est la hauteur de ses signes « = » et « − »."""

    axis: float
    glyphs: list[Glyph] = field(default_factory=list)

    def reaches(self, glyph: Glyph, distance: float) -> bool:
        """Le signe est près de l'axe, ou à côté d'une grande parenthèse de la ligne."""
        return abs(glyph.middle - self.axis) <= distance or any(
            other.top <= glyph.bottom and glyph.top <= other.bottom for other in self.glyphs
        )


def write_formula(glyphs: Sequence[Glyph], drawing: PageDrawing) -> str | None:
    """Réécrit des signes dans l'ordre de lecture, une ligne par équation.

    Args:
        glyphs: Signes de la formule, dans n'importe quel ordre.
        drawing: Page où ils se trouvent, pour ses traits de fraction.

    Returns:
        La formule en LaTeX, entre signes $, ou `None` si le résultat n'est pas crédible.
    """
    signs_given = _join_brackets(glyphs)
    glyphs = _join_names(_with_accents(signs_given))
    height = _letter_height(glyphs)
    left, right = min(g.left for g in glyphs), max(g.right for g in glyphs)
    top, bottom = min(g.top for g in glyphs) - height, max(g.bottom for g in glyphs)
    bars = [
        bar
        for bar in drawing.bars
        if top <= bar.y <= bottom and bar.left <= right and bar.right >= left
    ]
    try:
        for bar in bars:
            glyphs = _with_bar(glyphs, bar, bars, height, drawing)
        lines = [_write(line, drawing) for line in _lines(glyphs, height)]
    except _UnreadableError:
        return None
    written = "\n".join(lines)
    if "$" in written or _IMPLAUSIBLE_RE.search(written):
        return None
    # Le texte autour peut contenir l'autre moitié d'une parenthèse.
    signs = Counter(glyph.text for glyph in signs_given if glyph.text in _OPENING | _CLOSING)
    missing = sum(abs(signs[opening] - signs[closing]) for closing, opening in _PAIRS.items())
    if len(_unmatched(written)) > missing:
        return None
    return "\r\n".join(_LINE_RE.sub(_delimited, line) for line in lines)


def _delimited(line: re.Match[str]) -> str:
    """Met une ligne entre signes $, sauf sa puce ou si c'est un numéro de page."""
    formula = _USELESS_SPACE_RE.sub("", line["formula"])
    return line["bullet"] + (formula if formula.isdigit() else f"${formula}$")


# --- Préparation des signes ---------------------------------------------------


def _join_brackets(glyphs: Sequence[Glyph]) -> list[Glyph]:
    """Un seul signe par grande parenthèse."""
    whole = [glyph for glyph in glyphs if glyph.text not in _BRACKET_PIECES]
    joined: list[Glyph] = []
    pieces = (glyph for glyph in glyphs if glyph.text in _BRACKET_PIECES)
    for piece in sorted(pieces, key=lambda g: g.top):
        bracket = _BRACKET_PIECES[piece.text]
        above = [
            (min(abs(other.left - piece.left), abs(other.right - piece.right)), index)
            for index, other in enumerate(joined)
            if other.text == bracket
            and piece.text not in _BRACKET_TOPS
            and max(other.left, piece.left) <= min(other.right, piece.right)
            and piece.top - other.bottom <= _PIECES_GAP
        ]
        if not above:
            joined.append(replace(piece, text=bracket))
            continue
        index = min(above)[1]
        other = joined[index]
        joined[index] = replace(
            other,
            left=min(other.left, piece.left),
            right=max(other.right, piece.right),
            bottom=max(other.bottom, piece.bottom),
        )
    return whole + joined


def _with_accents(glyphs: list[Glyph]) -> list[Glyph]:
    """Pose chaque accent (dérivée, estimation) sur la lettre qui est dessous."""
    letters = [glyph for glyph in glyphs if glyph.text not in _ACCENTS]
    for accent in (glyph for glyph in glyphs if glyph.text in _ACCENTS):
        under = [
            (glyph.middle, index)
            for index, glyph in enumerate(letters)
            if glyph.is_letter
            and glyph.left - _ROUNDING <= accent.center <= glyph.right + _ROUNDING
            and accent.middle <= glyph.top + _ROUNDING
        ]
        if under:
            index = min(under)[1]
            letter = letters[index]
            letters[index] = replace(letter, text=letter.text + _ACCENTS[accent.text])
        else:
            letters.append(accent)
    return letters


def _join_names(glyphs: list[Glyph]) -> list[Glyph]:
    """Un seul signe pour « lim » ou « ln »."""
    glyphs = sorted(glyphs, key=lambda g: (g.bottom, g.left))
    joined: list[Glyph] = []
    while glyphs:
        for count in (3, 2):
            letters = glyphs[:count]
            name = "".join(glyph.text for glyph in letters)
            gaps = [right.left - left.right for left, right in pairwise(letters)]
            if name in _NAMES and max(gaps) <= _ROUNDING:
                top = min(glyph.top for glyph in letters)
                joined.append(
                    Glyph(name, letters[0].left, top, letters[-1].right, letters[-1].bottom)
                )
                glyphs = glyphs[count:]
                break
        else:
            joined.append(glyphs.pop(0))
    return joined


# --- Traits horizontaux -------------------------------------------------------


def _with_bar(
    glyphs: list[Glyph], bar: Bar, bars: list[Bar], height: float, drawing: PageDrawing
) -> list[Glyph]:
    """Applique un trait : barre d'une lettre (`L̄`), ou fraction faite de ce qui le touche."""
    if any(_draws(glyph, bar) for glyph in glyphs):
        return glyphs
    inside = [g for g in glyphs if bar.left - 1 <= g.center <= bar.right + 1]
    letter = _overlined(inside, bar, bars, height)
    if letter is not None:
        barred = replace(letter, text=letter.text + _OVERLINE, top=bar.y)
        return [barred if glyph is letter else glyph for glyph in glyphs]
    above = _touching([g for g in inside if g.middle < bar.y], bar.y, height, up=True)
    below = _touching([g for g in inside if g.middle > bar.y], bar.y, height, up=False)
    parts = above + below
    too_wide = any(g.left < bar.left - _ROUNDING or g.right > bar.right + _ROUNDING for g in parts)
    if not above or not below or too_wide:
        return glyphs
    fraction = Glyph(
        rf"\frac{_grouped(_write(above, drawing))}{_grouped(_write(below, drawing))}",
        bar.left,
        min(g.top for g in parts),
        bar.right,
        max(g.bottom for g in parts),
        axis=bar.y,
    )
    return [g for g in glyphs if g not in parts] + [fraction]


def _draws(glyph: Glyph, bar: Bar) -> bool:
    """Le trait est un morceau de ce signe : « − », « = », « T »."""
    return (
        glyph.left - _ROUNDING <= bar.left
        and bar.right <= glyph.right + _ROUNDING
        and glyph.top - _ROUNDING / 2 <= bar.y <= glyph.bottom + _ROUNDING
    )


def _overlined(glyphs: list[Glyph], bar: Bar, bars: list[Bar], height: float) -> Glyph | None:
    """Lettre seule sous un trait à sa largeur, sans rien juste au-dessus."""
    under = [g for g in glyphs if -1 <= g.top - bar.y <= _OVERLINE_GAP * height]
    if len(under) != 1 or not under[0].is_letter or _OVERLINE in under[0].text:
        return None
    letter = under[0]
    if abs(bar.left - letter.left) + abs(bar.right - letter.right) > 4 * _ROUNDING:
        return None
    # Une fraction peut séparer la lettre barrée de ce qui est au-dessus d'elle.
    ceiling = max((b.y for b in bars if b.y < bar.y and b.covers(bar)), default=float("-inf"))
    close = _FRACTION_GAP * height
    crowded = any(ceiling < g.middle < bar.y <= g.bottom + close for g in glyphs)
    return None if crowded else letter


def _touching(glyphs: list[Glyph], y: float, height: float, *, up: bool) -> list[Glyph]:
    """Signes qui se suivent à partir du trait, sans l'espace qui sépare deux lignes."""
    kept: list[Glyph] = []
    for glyph in sorted(glyphs, key=lambda g: -g.bottom if up else g.top):
        gap = y - glyph.bottom if up else glyph.top - y
        if gap > (_PART_GAP if kept else _FRACTION_GAP) * height:
            break
        kept.append(glyph)
        y = min(y, glyph.top) if up else max(y, glyph.bottom)
    return kept


# --- Lignes, exposants et indices ---------------------------------------------


def _lines(glyphs: list[Glyph], height: float) -> list[list[Glyph]]:
    """Sépare les équations écrites les unes sous les autres."""
    lines: list[_Line] = []
    for axis in sorted(_axes(glyphs, height)):
        if not lines or axis - lines[-1].axis > _LINE_GAP * height:
            lines.append(_Line(axis))
    # Du plus proche au plus loin : l'exposant d'une grande parenthèse vient après elle.
    distances = [min((abs(g.middle - x.axis) for x in lines), default=0.0) for g in glyphs]
    for _, glyph in sorted(zip(distances, glyphs, strict=True), key=lambda item: item[0]):
        line = min(lines, key=lambda x: abs(glyph.middle - x.axis), default=None)
        if line is None or not line.reaches(glyph, _LINE_REACH * height):
            line = _Line(glyph.middle)
            lines.append(line)
        line.glyphs.append(glyph)
    return [line.glyphs for line in sorted(lines, key=lambda x: x.axis) if line.glyphs]


def _write(glyphs: Sequence[Glyph], drawing: PageDrawing) -> str:
    """Réécrit une ligne de gauche à droite."""
    bounded = [g for g in glyphs if g.text in _BOUNDED]
    glyphs = sorted(glyphs, key=lambda g: (_place(g, bounded), g.left))
    height = _letter_height(glyphs)
    axis = _main_axis(glyphs, height)
    reach = _SIGN_SHIFT * height
    written = ""
    raised: list[Glyph] = []
    lowered: list[Glyph] = []
    right = glyphs[0].left
    for glyph in glyphs:
        level = _level(glyph, axis, height)
        if glyph.text in _PUNCTUATION and not raised:
            level = 0
        if level and written:
            (raised if level > 0 else lowered).append(glyph)
        else:
            written += _scripts(lowered, raised, drawing)
            raised, lowered = [], []
            if written and drawing.has_slash(right, glyph.left, axis - reach, axis + reach):
                written += "/"
            elif written:
                written += _space(written, glyph.text, glyph.left - right > _WIDE_GAP * height)
            written += _latex(glyph.text)
        right = max(right, glyph.right)
    return _with_tall_brackets(written + _scripts(lowered, raised, drawing))


def _place(glyph: Glyph, bounded: list[Glyph]) -> float:
    """Où lire ce signe : les bornes d'une somme viennent après elle."""
    for sign in bounded:
        width = sign.right - sign.left
        is_under = glyph.top >= sign.bottom - _ROUNDING
        is_over = glyph.bottom <= sign.top + _ROUNDING and sign.text not in _BOUNDED_NAMES
        if sign.left - width <= glyph.center <= sign.right + width and (is_under or is_over):
            return sign.right
    return glyph.left


def _scripts(lowered: list[Glyph], raised: list[Glyph], drawing: PageDrawing) -> str:
    """Indice puis exposant, même s'ils sont l'un au-dessus de l'autre."""
    return "".join(
        sign + _grouped(_write(glyphs, drawing))
        for sign, glyphs in (("_", lowered), ("^", raised))
        if glyphs
    )


def _space(written: str, following: str, is_wide: bool) -> str:
    previous = written[-1]
    if previous in _OPENING or written in _SIGNS_OF_NUMBER or previous + following == "=>":
        return ""
    return " " if is_wide or previous in _SPACED or following in _SPACED else ""


def _latex(text: str) -> str:
    """Écrit un signe en LaTeX. Une fraction l'est déjà."""
    if text in _NAMES:
        return rf"\{text} "
    if text in _PRIMES:
        return _PRIMES[text]
    if text in _COMMANDS:
        command = _COMMANDS[text]
        return f"{command} " if command[-1].isalpha() else command
    letter, accents = text[:1], text[1:]
    if not all(accent in _ACCENT_COMMANDS for accent in accents):
        return text
    for accent in accents:
        letter = f"{_ACCENT_COMMANDS[accent]}{{{letter}}}"
    return letter


def _with_tall_brackets(written: str) -> str:
    """Agrandit les parenthèses qui entourent une fraction."""
    opened: list[int] = []
    tall: dict[int, str] = {}
    for index, character in enumerate(written):
        is_grouping = character in "{}" and written[index - 1 : index] != "\\"
        if is_grouping or written[:index].endswith((r"\left", r"\right")):
            continue
        if character in _OPENING:
            opened.append(index)
        elif character in _CLOSING and opened:
            start = opened.pop()
            if r"\frac" in written[start:index]:
                tall |= {start: r"\left", index: r"\right"}
    for index in sorted(tall, reverse=True):
        # L'accolade s'écrit `\{` : la commande se place avant.
        place = index - (written[index] in "{}")
        written = written[:place] + tall[index] + written[place:]
    return written


def _level(glyph: Glyph, axis: float, height: float) -> int:
    """1 pour un exposant, -1 pour un indice, 0 sur la ligne."""
    if glyph.text in _PRIMES:
        return 0
    if glyph.text in _STARS:
        return 1
    if glyph.is_letter or glyph.text in _PUNCTUATION | _OPENING | _CLOSING:
        baseline = axis + _AXIS * height
        if baseline - glyph.bottom > _RAISED * height:
            return 1
        is_low = baseline - glyph.top < _LOWERED_TOP * height
        return -1 if is_low and glyph.text not in _PUNCTUATION else 0
    shift = axis - glyph.middle
    if abs(shift) <= _SIGN_SHIFT * height:
        return 0
    return 1 if shift > 0 else -1


def _letter_height(glyphs: Iterable[Glyph]) -> float:
    letters = [g for g in glyphs if g.is_letter]
    upright = [g for g in letters if g.text[0] not in _BELOW_LINE] or letters
    return max((g.height for g in upright), default=0) or _DEFAULT_HEIGHT


def _axes(glyphs: Iterable[Glyph], height: float) -> list[float]:
    """Hauteurs données par ce qui est sûrement sur la ligne : grandes lettres et fractions."""
    glyphs = list(glyphs)
    letters = [
        g.bottom - _AXIS * height
        for g in glyphs
        if g.is_letter and g.text[0] not in _BELOW_LINE and g.height >= _TALL * height
    ]
    return letters + [g.middle for g in _full_fractions(glyphs, height)]


def _full_fractions(glyphs: Iterable[Glyph], height: float) -> list[Glyph]:
    """Fractions en taille normale, pas celles d'un exposant."""
    fractions = [g for g in glyphs if g.axis is not None]
    tallest = max((g.height for g in fractions), default=0.0)
    limit = max(_FULL_FRACTION * height, _TALL * tallest)
    return [g for g in fractions if g.height >= limit]


def _main_axis(glyphs: Sequence[Glyph], height: float) -> float:
    fractions = _full_fractions(glyphs, height)
    if fractions:
        return median(g.middle for g in fractions)
    signs = [g.middle for g in glyphs if g.text in _SPACED or g.axis is not None]
    letters = [g.bottom - _AXIS * height for g in glyphs if g.is_letter]
    return median(_axes(glyphs, height) or signs or letters or [g.middle for g in glyphs])


# --- Parenthèses --------------------------------------------------------------


def _grouped(text: str) -> str:
    _check(text)
    return f"{{{text}}}"


def _check(text: str) -> None:
    if _unmatched(text):
        raise _UnreadableError


def _unmatched(text: str) -> str:
    """Parenthèses sans l'autre moitié, dans l'ordre. `[` ne se ferme pas avec `)`."""
    waiting = ""
    for character in text:
        if character in _PAIRS and waiting.endswith(_PAIRS[character]):
            waiting = waiting[:-1]
        elif character in _OPENING | _CLOSING:
            waiting += character
    return waiting
