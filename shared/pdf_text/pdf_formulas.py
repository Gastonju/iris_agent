"""Remet dans l'ordre de lecture les formules qu'un PDF donne en désordre.

Une formule faite avec Word ou MathType est rangée par police, pas de gauche à
droite : `Y(t) = K(t)^α` se lit `( ) ( ) = α Y t K t`. Elle est réécrite en
LaTeX, entre signes $.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator

from PySide6.QtPdf import QPdfDocument

from shared.pdf_text.formula_layout import Glyph, write_formula
from shared.pdf_text.page_drawing import PageDrawing
from shared.pdf_text.symbol_font import readable_symbols

# Mis à la place d'une formule que le PDF donne en désordre.
UNREADABLE_FORMULA = "[formule illisible]"

_LINE_RE = re.compile(r"[^\r\n]+")
_WORD_RE = re.compile(
    r"(?!(?:exp|log|lim|max|min|sup|inf|arg|sin|cos|tan)\b)[^\W\d_][a-zß-ÿ]{2,}|[A-Z]{4,}"
    r"|^\s*(?:on|of|to|as|by|or|at|and|et|de|la|le|du|en|ou|au)\s*$"
)
# Début de ligne qui appartient encore à la formule : « − 1 − falls ».
_LAST_SIGNS_RE = re.compile(r"[\W\d_]*[=<>+−][\W\d_]*")
# Ce que seul un texte en désordre contient : police Symbol, parenthèses vides.
_SHUFFLED_PAGE_RE = re.compile(r"[\uf020-\uf0ff]|\(\s+\)|\[\s+\]")
# Sur une telle page : aussi une ligne faite d'un seul « = », ou des lettres isolées (« Y L » pour
# Y/L, dont la barre est un dessin).
_SHUFFLED_RE = re.compile(
    rf"{_SHUFFLED_PAGE_RE.pattern}|^[^\w\r\n]*[=<>≤≥≈][^\w\r\n]*$"
    r"|(?<!\w)[^\W\d_] [^\W\d_](?!\w)",
    re.MULTILINE,
)
# Parenthèses séparées de ce qu'elles contiennent, pas « f( ) ».
_SCATTERED_RE = re.compile(r"(?:^|\s)[(\[]\s+[)\]]")
# Le texte d'une page saute des signes que les positions comptent quand même.
_MAX_SHIFT = 60
# Écrits autrement selon le lecteur PDF : retours à la ligne et mots coupés.
_LAYOUT_RE = re.compile(r"[\s\-\u00ad\ufffe]+")


def ordered_text(document: QPdfDocument, page: int, start: int = 0, end: int | None = None) -> str:
    """Texte d'une page, formules remises dans l'ordre.

    Args:
        document: PDF ouvert.
        page: Numéro de la page, à partir de 0.
        start: Premier caractère voulu dans le texte brut de la page.
        end: Fin du passage voulu, celle de la page par défaut.
    """
    text = document.getAllText(page).text()[:end]
    drawing: PageDrawing | None = None
    shift = 0

    def _rewrite(first: int, last: int) -> str | None:
        nonlocal drawing, shift
        found = _find_shift(document, page, text[first:last], first, shift)
        if found is None:
            return None
        shift = found
        drawing = drawing or PageDrawing.of(document, page)
        return write_formula(
            list(_glyphs(document, page, text[first:last], first + shift)), drawing
        )

    return _with_formulas(text, start, _rewrite)


def has_shuffled_formulas(text: str) -> bool:
    """Le texte d'un PDF a peut-être des formules en désordre."""
    return _SHUFFLED_PAGE_RE.search(text) is not None


def without_shuffled_formulas(text: str) -> str:
    """Texte copié d'un PDF dont on n'a pas le fichier : rien ne dit l'ordre de ses formules."""
    return _with_formulas(text, 0, lambda _first, _last: None)


def _with_formulas(text: str, start: int, rewrite: Callable[[int, int], str | None]) -> str:
    """Remplace chaque formule en désordre. Celle qui reste illisible n'est pas donnée à l'IA.

    Une IA à qui on donne les morceaux invente une formule, même si on le lui interdit.
    """
    pieces: list[str] = []
    for first, last in _shuffled_formulas(text, start):
        formula = rewrite(first, last)
        if formula is None and _SCATTERED_RE.search(text[first:last]):
            formula = UNREADABLE_FORMULA
        if formula is not None:
            pieces += [text[start:first], formula]
            start = last
    return readable_symbols("".join([*pieces, text[start:]]))


def ordered_passage(document: QPdfDocument, passage: str) -> str | None:
    """Passage copié depuis ce PDF, formules remises dans l'ordre.

    Args:
        document: PDF ouvert.
        passage: Texte sélectionné par l'utilisateur.

    Returns:
        Le même passage, ou `None` s'il n'a rien en désordre ou n'est pas dans ce PDF.
    """
    wanted = _LAYOUT_RE.sub("", passage)
    if not has_shuffled_formulas(passage) or not wanted:
        return None
    kept: list[str] = []
    places: list[tuple[int, int]] = []
    for page in range(document.pageCount()):
        for index, character in enumerate(document.getAllText(page).text()):
            if not _LAYOUT_RE.match(character):
                kept.append(character)
                places.append((page, index))
    found = "".join(kept).find(wanted)
    if found < 0:
        return None
    first_page, start = places[found]
    last_page, last = places[found + len(wanted) - 1]
    return "\r\n".join(
        ordered_text(
            document,
            page,
            start if page == first_page else 0,
            last + 1 if page == last_page else None,
        )
        for page in range(first_page, last_page + 1)
    )


def _shuffled_formulas(text: str, start: int) -> Iterator[tuple[int, int]]:
    """Début et fin des suites de lignes sans aucun mot, dont les signes sont en désordre."""
    if not has_shuffled_formulas(text):
        return
    first = last = start
    for line in _LINE_RE.finditer(text, start):
        word = _WORD_RE.search(line[0])
        if word is None:
            first = line.start() if first == last else first
            last = line.end()
            continue
        signs = _LAST_SIGNS_RE.fullmatch(line[0], 0, word.start())
        if first < last and signs is not None:
            last = line.start() + len(signs[0].rstrip())
        if _is_shuffled(text[first:last]):
            yield first, last
        first = last = line.end()
    if _is_shuffled(text[first:last]):
        yield first, last


def _is_shuffled(formula: str) -> bool:
    return len("".join(formula.split())) > 1 and _SHUFFLED_RE.search(formula) is not None


def _find_shift(
    document: QPdfDocument, page: int, formula: str, first: int, near: int
) -> int | None:
    """Écart entre la place d'un signe dans le texte et son numéro sur la page."""
    for distance in range(_MAX_SHIFT):
        for shift in (near + distance, near - distance):
            if first + shift < 0:
                continue
            if document.getSelectionAtIndex(page, first + shift, len(formula)).text() == formula:
                return shift
    return None


def _glyphs(document: QPdfDocument, page: int, formula: str, first: int) -> Iterator[Glyph]:
    for index, character in enumerate(formula, start=first):
        if not character.isspace():
            box = document.getSelectionAtIndex(page, index, 1).boundingRectangle()
            sides = box.left(), box.top(), box.right(), box.bottom()
            yield Glyph(readable_symbols(character), *sides)
