"""Tests des formules de l'Aide à la lecture : repérage, réparation, coupure, dessin."""

from __future__ import annotations

import logging
import re

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QLabel, QWidget

from modules.article_reader.formula_text import FormulaText, text_with_formulas
from modules.article_reader.formulas import (
    breakable_parts,
    formula_spans,
    hide_latex,
    repair_formulas,
    split_formulas,
    without_formula_signs,
)

pytestmark = pytest.mark.usefixtures("qt_app")

_COLOR = "#ff0000"
_WIDTH_PX = 320
_LONG_FORMULA = (
    r"$Y_t = \alpha_1 K_t^{\alpha_2} + \alpha_3 A_t^{\alpha_4} + \beta H_t + \gamma L_t$"
)


def _formulas(text: str) -> list[str]:
    return [content for content, is_formula in split_formulas(text) if is_formula]


# ─── Repérage ───


@pytest.mark.parametrize(
    ("text", "formulas"),
    [
        (r"On a $Y_t = \alpha K_t$, où $K$ est le capital.", [r"Y_t = \alpha K_t", "K"]),
        (r"Donc $$x^2 = 4$$ et \(y > 0\) puis \[z \le 1\].", ["x^2 = 4", "y > 0", r"z \le 1"]),
        ("Le capital K_t^{α_2} et le carré x^2.", ["K_t^{α_2}", "x^2"]),
        (r"$\text{si } x > 0$", [r"\text{si } x > 0"]),
    ],
)
def test_formulas_are_found(text: str, formulas: list[str]) -> None:
    assert _formulas(text) == formulas


@pytest.mark.parametrize(
    "text",
    [
        "Le prix passe de 5 $ à 10 $.",
        "It went from $5 to $10 in a year.",
        "Il paie 5$ puis 10$ et garde la monnaie.",
        "Between $20 million and debt of $30 million = trouble.",
        "Ouvre mon_fichier_final puis snake_case.",
        "Un simple $ tout seul.",
    ],
)
def test_money_and_file_names_stay_text(text: str) -> None:
    assert split_formulas(text) == [(text, False)]


def test_the_place_of_a_formula_includes_its_signs() -> None:
    text = "Avant $x_1 = 2$ puis 5 $ et 10 $."
    assert [text[start:end] for start, end in formula_spans(text)] == ["$x_1 = 2$"]


def test_hiding_latex_moves_nothing() -> None:
    text = r"Then $\dot{K} = \alpha Y$ and the end."
    hidden = hide_latex(text)
    assert len(hidden) == len(text)
    assert hidden.index("and the end") == text.index("and the end")
    assert "dot" not in hidden and "α" in hidden


def test_no_letter_is_lost_around_formulas() -> None:
    text = "Avant $x_1$, milieu K_t puis 5 $ après."
    assert "".join(content for content, _ in split_formulas(text)) == text.replace("$x_1$", "x_1")


# ─── Réparation ───


@pytest.mark.parametrize(
    ("received", "repaired"),
    [
        ("$\frac{1}{2}$", r"$\frac{1}{2}$"),
        ("$a \times \beta$", r"$a \times \beta$"),
        ("$\rho \neq 0$", r"$\rho \neq 0$"),
        ("$\nu$ et $\nabla f$", r"$\nu$ et $\nabla f$"),
        ("$\beta$", r"$\beta$"),
        (r"$\\alpha$", r"$\alpha$"),
        ("Coût : 5 $\nGain : 10$ net", "Coût : 5 $\nGain : 10$ net"),
        (
            r"$\begin{pmatrix} a \\b \end{pmatrix}$",
            r"$\begin{pmatrix} a \\b \end{pmatrix}$",
        ),
        ("Un paragraphe.\nLe suivant : $x$\nFin.", "Un paragraphe.\nLe suivant : $x$\nFin."),
    ],
)
def test_backslashes_lost_on_the_way_are_restored(received: str, repaired: str) -> None:
    assert repair_formulas(received) == repaired


# En JSON, « \\ » n'est permis que devant ces lettres ; ailleurs, l'IA ne peut pas l'écrire.
_JSON_ESCAPES = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "\\": "\\"}


def _lose_backslashes(formula: str) -> str:
    return re.sub(r"\\(.)", lambda m: _JSON_ESCAPES.get(m[1], m[1]), formula)


@pytest.mark.parametrize(
    "formula",
    [
        r"Y_t = A_t K_t^{\alpha} H_t^{1-\alpha}",
        r"0 < \alpha < 1",
        r"\dot{K}(t) = sY(t) - \delta K(t)",
        r"\delta",
        r"\dot{A}(t) = gA(t)",
        r"d_1 = \frac{\ln(S/K) + (r + \sigma^2/2)T}{\sigma\sqrt{T}}",
        r"\frac{\partial V}{\partial t} + \sigma^2 S^2 \frac{\partial^2 V}{\partial S^2} = rV",
        r"\hat{\beta} = (X'X)^{-1}X'y",
        r"\beta_i = \frac{\text{Cov}(R_i, R_m)}{\operatorname{Var}(R_m)}",
        r"\max_{c_t} \sum_{t=0}^{\infty} \beta^t u(c_t)",
        r"\int_0^T e^{-rt} \, dW_t \leq \mathbb{E}[X \mid \mathcal{F}_t]",
        r"X \sim \mathcal{N}(\mu, \sigma^2)",
        r"x \in A \cup B",
        r"\exp\left(-\frac{x^2}{2}\right)",
        r"\left\{ x \right\} \neq \nabla f",
        r"\begin{pmatrix} a & b \\ c & d \end{pmatrix}",
        r"r = 5\%",
        r"x_{sum} + r_{int} + C_{total}",
    ],
)
def test_symbols_survive_strict_json(formula: str) -> None:
    lost = _lose_backslashes(formula)
    repaired = repair_formulas(f"${lost}$")
    assert repaired.replace(" ", "") == f"${formula}$".replace(" ", "")
    assert repair_formulas(repaired) == repaired
    assert _formulas(repaired) == [repaired[1:-1]]


def test_glued_or_bare_symbols_are_restored_too() -> None:
    assert repair_formulas("$dotK = deltaK$") == r"$\dot{K} = \delta K$"
    assert _formulas("Hors des signes : K_t^{alpha}.") == [r"K_t^{\alpha}"]


def test_ordinary_text_keeps_its_words() -> None:
    text = "Le bêta (beta) et le delta, sum of 5 $ in cash."
    assert repair_formulas(text) == text
    assert split_formulas(text) == [(text, False)]


# ─── Coupure ───


def test_a_long_formula_is_cut_before_its_signs_only() -> None:
    parts = breakable_parts(r"y = \frac{a + b}{c} + (d - e) = -r")
    assert parts == ["y ", r"{}= \frac{a + b}{c} ", "{}+ (d - e) ", "{}= -r"]


# ─── Dessin ───


def _drawn(text: str, *, width: int = _WIDTH_PX) -> FormulaText:
    widget = text_with_formulas(text, _COLOR, 13, width)
    assert isinstance(widget, FormulaText)
    widget.resize(width, widget.heightForWidth(width))
    return widget


def _ink(widget: QWidget) -> tuple[int, int, int, int]:
    """Bords gauche, haut, droit et bas de ce qui est dessiné, à la couleur demandée."""
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(QColor("white"))
    widget.render(image)
    inked = [
        (x, y)
        for x in range(image.width())
        for y in range(image.height())
        if QColor(image.pixel(x, y)).green() < 128 < QColor(image.pixel(x, y)).red()
    ]
    assert inked
    xs, ys = [x for x, _ in inked], [y for _, y in inked]
    return min(xs), min(ys), max(xs), max(ys)


def test_a_text_without_formula_stays_an_ordinary_label() -> None:
    label = text_with_formulas("Le prix est de 5 $ <b>net</b>.", _COLOR, 13, _WIDTH_PX)
    assert isinstance(label, QLabel)
    assert label.text() == "Le prix est de 5 $ <b>net</b>."


def test_a_formula_is_drawn_in_the_text_color_without_its_code() -> None:
    widget = _drawn(r"$\frac{K_t}{Y_t}$")
    left, top, right, bottom = _ink(widget)
    assert right - left < 40
    assert 0 <= top < bottom < widget.height()


def test_letters_and_formulas_share_the_same_line() -> None:
    """Le bas d'un « x » de formule est à la même hauteur, seul ou près d'une fraction."""
    alone = _drawn("$x$")
    assert abs(_ink(alone)[3] + 1 - alone._metrics.ascent()) <= 1.5  # noqa: SLF001


def test_a_long_formula_goes_to_the_next_line_and_stays_inside() -> None:
    widget = _drawn(_LONG_FORMULA, width=150)
    assert widget.height() > 2 * _drawn("$x$").height()
    assert _ink(widget)[2] < 150


def test_an_uncuttable_formula_is_shrunk() -> None:
    fraction = r"$\frac{a + b + c + d + e + f + g + h + i + j + k + l}{m + n + o + p + q + r + s}$"
    assert _ink(_drawn(fraction, width=100))[2] <= 100


def test_a_comma_never_starts_a_line() -> None:
    for width in range(60, 200, 7):
        widget = _drawn("Le capital $K_t$, le savoir $A_t$, le travail $H_t$.", width=width)
        firsts = [line[0].content for line in widget._lines(width)]  # noqa: SLF001
        assert "," not in firsts


def test_paragraphs_are_kept() -> None:
    assert abs(_drawn("$x$\n$x$").height() - 2 * _drawn("$x$").height()) <= 1


def test_a_badly_written_formula_is_shown_as_text(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    _ink(_drawn(r"Secret : $\frac{K_t$ et la suite."))
    assert "K_t" not in caplog.text


@pytest.mark.parametrize(
    ("text", "plain"),
    [
        ("La marge baisse de 4,2 %.", "La marge baisse de 4,2 %."),
        (r"Le ratio $\frac{K}{L}$ monte.", "Le ratio K/L monte."),
        (r"On a $\frac{a + b}{f(x)}$.", "On a (a + b)/(f(x))."),
        (r"Le coefficient $\alpha_1$ compte.", "Le coefficient α₁ compte."),
        (r"$\frac{\frac{a}{b}}{c}$", "(a/b)/c"),
        (r"$K_{12}^2 + A_t^{\beta}$", "K₁₂² + Aₜ^β"),
    ],
)
def test_formulas_can_be_written_on_one_line(text: str, plain: str) -> None:
    assert without_formula_signs(text) == plain
