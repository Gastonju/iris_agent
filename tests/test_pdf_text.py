"""Tests du texte des PDF : formules rangées en désordre, police Symbol, traits dessinés."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtPdf import QPdfDocument

from shared.pdf_text.formula_layout import Glyph, write_formula
from shared.pdf_text.page_drawing import PageDrawing
from shared.pdf_text.pdf_formulas import (
    UNREADABLE_FORMULA,
    ordered_passage,
    ordered_text,
    without_shuffled_formulas,
)
from shared.pdf_text.symbol_font import readable_symbols
from tests._pdf_files import sentence, signs, write_pdf

pytestmark = pytest.mark.usefixtures("qt_app")

_PIXELS_PER_POINT = 3
_PAGE_POINTS = 200
# Ligne où sont posées les formules, et place d'un signe selon sa hauteur (en points).
_BASELINE = 100.0
_SIZES = {"normal": 8.0, "small": 5.0}


def _drawing(*bars: tuple[float, float, float], slash_at: float | None = None) -> PageDrawing:
    """Page blanche, avec des traits horizontaux `(gauche, droite, hauteur)` et une barre « / »."""
    side = _PAGE_POINTS * _PIXELS_PER_POINT
    image = QImage(side, side, QImage.Format.Format_Grayscale8)
    image.fill(255)
    painter = QPainter(image)
    painter.scale(_PIXELS_PER_POINT, _PIXELS_PER_POINT)
    for left, right, y in bars:
        painter.fillRect(QRectF(left, y - 0.3, right - left, 0.6), Qt.GlobalColor.black)
    if slash_at is not None:
        for step in range(40):
            x = slash_at + 5 - step / 8
            painter.fillRect(
                QRectF(x, _BASELINE - 10 + step * 0.3, 0.8, 0.4), QColor(Qt.GlobalColor.black)
            )
    painter.end()
    return PageDrawing(image)


def _at(text: str, left: float, *, bottom: float = _BASELINE, size: str = "normal") -> Glyph:
    """Signe posé sur la ligne, ou plus haut et plus petit pour un exposant."""
    height = _SIZES[size]
    if text in "=−+":
        middle = bottom - height * 0.36
        return Glyph(text, left, middle - 1, left + height * 0.7, middle + 1)
    return Glyph(text, left, bottom - height, left + height * 0.7, bottom)


def _row(text: str, left: float = 10, **options: str | float) -> list[Glyph]:
    """Signes côte à côte, un tous les 7 points."""
    return [
        _at(sign, left + 7 * index, **options)  # type: ignore[arg-type]
        for index, sign in enumerate(text)
        if sign != " "
    ]


_PRODUCTION = [
    *_row("Y(t) = K(t)"),
    _at("α", 87, bottom=95, size="small"),
    *_row("[AH]", 92),
    _at("1", 120, bottom=95, size="small"),
    _at("−", 124, bottom=95, size="small"),
    _at("α", 128, bottom=95, size="small"),
]


# ─── Ordre des signes ───


@pytest.mark.parametrize("order", [lambda g: g.text, lambda g: -g.left, lambda g: g.bottom])
def test_a_formula_is_written_in_reading_order(order: Callable[[Glyph], str | float]) -> None:
    shuffled = sorted(_PRODUCTION, key=order)
    assert write_formula(shuffled, _drawing()) == "$Y(t) = K(t)^{α}[AH]^{1 − α}$"


@pytest.mark.parametrize(
    ("glyphs", "formula"),
    [
        ([*_row("K"), _at("t", 16, bottom=103, size="small")], "$K_{t}$"),
        ([_at("K", 10), Glyph("˙", 12, 86, 14, 88), *_row("=sY", 20)], r"$\dot{K} = sY$"),
        ([*_row("ln", 10), *_row("(x)", 24)], r"$\ln (x)$"),
        (
            [Glyph("∑", 20, 90, 30, 102), *_row("i", 23, bottom=110.0, size="small"), _at("x", 34)],
            r"$\sum_{i} x$",
        ),
        ([*_row("K=A"), *_row("Y=B", bottom=130.0)], "$K = A$\r\n$Y = B$"),
    ],
)
def test_indices_accents_names_and_lines(glyphs: Sequence[Glyph], formula: str) -> None:
    assert write_formula(glyphs, _drawing()) == formula


def test_a_drawn_bar_makes_a_fraction_with_tall_brackets() -> None:
    glyphs = [
        *_row("Y=", 10),
        Glyph("(", 26, 86, 30, 112),
        _at("K", 33, bottom=94),
        _at("L", 33, bottom=110),
        Glyph(")", 41, 86, 45, 112),
    ]
    assert write_formula(glyphs, _drawing((32, 40, 97))) == r"$Y = \left(\frac{K}{L}\right)$"


def test_a_drawn_bar_over_one_letter_is_an_accent() -> None:
    assert write_formula(_row("L = 1"), _drawing((10, 16, 90))) == r"$\bar{L} = 1$"


def test_a_drawn_slash_is_put_back() -> None:
    glyphs = [_at("Y", 10), _at("L", 23)]
    assert write_formula(glyphs, _drawing(slash_at=16.5)) == "$Y/L$"
    assert write_formula(glyphs, _drawing()) == "$Y L$"


def test_a_tall_bracket_made_of_pieces_is_one_sign() -> None:
    glyphs = [
        *(Glyph(piece, 10, top, 14, top + 8) for piece, top in (("⎛", 84), ("⎜", 92), ("⎝", 100))),
        _at("K", 16),
        *(Glyph(piece, 24, top, 28, top + 8) for piece, top in (("⎞", 84), ("⎟", 92), ("⎠", 100))),
    ]
    assert write_formula(glyphs, _drawing()) == "$(K)$"


@pytest.mark.parametrize("nonsense", ["()=K", "K(=)", "[(K])"])
def test_a_formula_nobody_would_write_is_refused(nonsense: str) -> None:
    assert write_formula(_row(nonsense), _drawing()) is None


# ─── Police Symbol ───


def test_symbols_of_word_become_readable() -> None:
    assert readable_symbols("\uf061 \uf02b \uf0a5") == "α + ∞"
    assert readable_symbols("\uf0a7 Capital grows") == "• Capital grows"
    assert readable_symbols("cross\ufffecountry") == "cross-country"


# ─── Dans un vrai fichier ───


def _scattered_fraction(y: float) -> str:
    """`Y(t) = K(t)/L`, rangé comme dans un PDF de Word : les parenthèses d'abord."""
    letters = signs(
        *(("(", 59, y), (")", 67, y), ("(", 113, y + 8), (")", 121, y + 8), ("=", 80, y)),
        *(("Y", 50, y), ("t", 63, y), ("K", 104, y + 8), ("t", 117, y + 8), ("L", 112, y - 10)),
    )
    return f"{letters}\n100 {y + 2} 28 0.8 re f"


@pytest.fixture
def course(tmp_path: Path) -> Iterator[QPdfDocument]:
    path = write_pdf(
        tmp_path / "Cours.pdf",
        sentence("A first page without any formula."),
        "\n".join(
            [
                sentence("The output is given by this rule:", 700),
                _scattered_fraction(650),
                sentence("where the capital grows every year.", 600),
            ]
        ),
    )
    document = QPdfDocument()
    document.load(str(path))
    yield document
    document.close()


def test_the_formulas_of_a_page_are_put_in_order(course: QPdfDocument) -> None:
    assert "( )" in course.getAllText(1).text()
    assert ordered_text(course, 1).splitlines() == [
        "The output is given by this rule:",
        r"$Y(t) = \frac{K(t)}{L}$",
        "where the capital grows every year.",
    ]


def test_a_page_without_scattered_formulas_is_left_as_is(course: QPdfDocument) -> None:
    assert ordered_text(course, 0) == course.getAllText(0).text()


def test_a_copied_passage_is_found_in_its_file(course: QPdfDocument) -> None:
    """Un autre lecteur coupe les lignes autrement."""
    text = course.getAllText(1).text()
    passage = text[text.index("this rule") : text.index("every")].replace("\r\n", "\n ")
    ordered = ordered_passage(course, passage)
    assert ordered is not None
    assert ordered.splitlines() == [
        "this rule:",
        r"$Y(t) = \frac{K(t)}{L}$",
        "where the capital grows",
    ]


@pytest.mark.parametrize("passage", ["The output is given", "( ) = Z q never written", ""])
def test_a_passage_without_formula_or_from_elsewhere_is_not_changed(
    course: QPdfDocument, passage: str
) -> None:
    assert ordered_passage(course, passage) is None


def test_without_its_file_a_scattered_formula_is_said_unreadable() -> None:
    text = "The output is:\n( ) ( )\n=\nY t K t\nwhere K is the capital."
    assert without_shuffled_formulas(text).splitlines() == [
        "The output is:",
        UNREADABLE_FORMULA,
        "where K is the capital.",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Call f( ) then g(x) = 3.",
        "Y(t) = K(t)\nwhere K is the capital.",
        "Prices rose by 4 % (see table 2).\n12\n(a) First case",
    ],
)
def test_ordinary_text_is_never_touched(text: str) -> None:
    assert without_shuffled_formulas(text) == text
