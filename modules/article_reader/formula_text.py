"""Texte du panneau où les formules sont dessinées comme dans un livre de maths."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPaintEvent
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QSizePolicy, QWidget

from modules.article_reader.formulas import breakable_parts, split_formulas
from shared.side_panel.parts import panel_label
from shared.ui_theme.theme import theme_manager

logger = logging.getLogger(__name__)

# À taille égale, la police des formules paraît plus petite que celle du texte.
_FORMULA_SCALE = 1.15
_LINE_GAP_PX = 1.0
_CACHE_SIZE = 256
# Une espace insécable reste dans son mot.
_WORD_RE = re.compile(r"\n| +|[^ \n]+")


def text_with_formulas(
    text: str,
    color: str,
    size_px: int,
    width_px: int,
    *,
    bold: bool = False,
    italic: bool = False,
) -> QWidget:
    """Texte de l'IA ou du document, avec ses formules dessinées s'il en contient.

    Args:
        text: Texte déjà traduit, formules en LaTeX entre signes $.
        color: Couleur du thème courant.
        size_px: Taille des lettres.
        width_px: Largeur disponible ; une formule plus large est coupée ou réduite.
        bold: Texte en gras.
        italic: Texte en italique.
    """
    pieces = split_formulas(text)
    if any(is_formula for _, is_formula in pieces):
        return FormulaText(pieces, color, size_px, width_px, bold=bold, italic=italic)
    label = panel_label(text, color, size_px, bold=bold)
    if italic:
        label.setStyleSheet(f"{label.styleSheet()} font-style: italic;")
    return label


@dataclass(frozen=True)
class _Drawing:
    """Formule dessinée. `ascent`, `descent` : hauteurs au-dessus et au-dessous de la ligne."""

    renderer: QSvgRenderer
    width: float
    ascent: float
    descent: float


@dataclass(frozen=True)
class _Box:
    """Mot ou formule. `gap` le sépare du précédent ; sans `can_break`, il lui reste collé."""

    content: str | _Drawing
    width: float
    ascent: float
    descent: float
    gap: float
    can_break: bool
    new_line: bool


class FormulaText(QWidget):
    """Paragraphe où mots et formules partagent la même ligne d'écriture."""

    def __init__(
        self,
        pieces: list[tuple[str, bool]],
        color: str,
        size_px: int,
        width_px: int,
        *,
        bold: bool = False,
        italic: bool = False,
    ) -> None:
        """Prépare le texte (voir `text_with_formulas`).

        Args:
            pieces: Résultat de `split_formulas`.
            color: Couleur du texte et des formules.
            size_px: Taille des lettres.
            width_px: Largeur disponible.
            bold: Texte en gras.
            italic: Texte en italique.
        """
        super().__init__()
        self._color = color
        self._width = width_px
        self._font = QFont(theme_manager.current.font_family)
        self._font.setPixelSize(size_px)
        self._font.setBold(bold)
        self._font.setItalic(italic)
        self._metrics = QFontMetricsF(self._font)
        self._boxes: list[_Box] = []
        self._gap = 0.0
        self._new_line = False
        for content, is_formula in pieces:
            if is_formula:
                self._add_formula(content, size_px * _FORMULA_SCALE)
            else:
                self._add_words(content)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setAccessibleName("".join(content for content, _ in pieces))

    def hasHeightForWidth(self) -> bool:
        """La hauteur dépend des retours à la ligne."""
        return True

    def heightForWidth(self, width: int) -> int:
        """Hauteur du paragraphe pour cette largeur."""
        return round(sum(self._line_height(line) for line in self._lines(width)))

    def sizeHint(self) -> QSize:
        """Toute la largeur disponible."""
        return QSize(self._width, self.heightForWidth(self._width))

    def minimumSizeHint(self) -> QSize:
        """Une ligne ; la largeur est décidée par le panneau."""
        return QSize(1, round(self._metrics.height()))

    def paintEvent(self, event: QPaintEvent) -> None:
        """Écrit chaque ligne, formules comprises."""
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self._font)
        painter.setPen(QColor(self._color))
        top = 0.0
        for line in self._lines(self.width()):
            baseline = top + max([self._metrics.ascent(), *(box.ascent for box in line)])
            x = 0.0
            for index, box in enumerate(line):
                x += box.gap if index else 0.0
                if isinstance(box.content, str):
                    painter.drawText(QPointF(x, baseline), box.content)
                else:
                    area = QRectF(x, baseline - box.ascent, box.width, box.ascent + box.descent)
                    box.content.renderer.render(painter, area)
                x += box.width
            top += self._line_height(line)
        painter.end()

    def _line_height(self, line: list[_Box]) -> float:
        ascent = max([self._metrics.ascent(), *(box.ascent for box in line)])
        descent = max([self._metrics.descent(), *(box.descent for box in line)])
        return ascent + descent + _LINE_GAP_PX

    def _lines(self, width: int) -> list[list[_Box]]:
        """Répartit les mots sur des lignes, sans séparer ceux qui se touchent."""
        groups: list[list[_Box]] = []
        for box in self._boxes:
            if groups and not box.can_break:
                groups[-1].append(box)
            else:
                groups.append([box])
        lines: list[list[_Box]] = []
        used = 0.0
        for group in groups:
            size = sum(box.gap + box.width for box in group)
            if not lines or group[0].new_line or used + size > width:
                lines.append([])
                used = -group[0].gap
            lines[-1] += group
            used += size
        return lines

    def _add_words(self, text: str) -> None:
        for word in _WORD_RE.findall(text):
            if word == "\n":
                self._new_line = True
            elif word.isspace() and "\u00a0" not in word:
                self._gap = self._metrics.horizontalAdvance(" ")
            else:
                self._add(
                    word,
                    self._metrics.horizontalAdvance(word),
                    self._metrics.ascent(),
                    self._metrics.descent(),
                )

    def _add_formula(self, formula: str, size_px: float) -> None:
        whole = _draw(formula, self._color, size_px)
        if whole is None:
            self._add_words(formula)
            return
        drawings = [whole]
        if whole.width > self._width:
            parts = [_draw(part, self._color, size_px) for part in breakable_parts(formula)]
            drawings = [part for part in parts if part is not None]
            if len(drawings) < len(parts):
                drawings = [whole]
        for index, drawing in enumerate(drawings):
            scale = min(1.0, self._width / drawing.width) if drawing.width else 1.0
            self._add(
                drawing,
                drawing.width * scale,
                drawing.ascent * scale,
                drawing.descent * scale,
                can_break=index > 0,
            )

    def _add(
        self,
        content: str | _Drawing,
        width: float,
        ascent: float,
        descent: float,
        *,
        can_break: bool = False,
    ) -> None:
        can_break = can_break or self._gap > 0 or self._new_line
        box = _Box(content, width, ascent, descent, self._gap, can_break, self._new_line)
        self._boxes.append(box)
        self._gap, self._new_line = 0.0, False


@lru_cache(maxsize=_CACHE_SIZE)
def _draw(formula: str, color: str, size_px: float) -> _Drawing | None:
    """Dessine une formule, `None` si elle est mal écrite."""
    # Import tardif : 0,3 s, inutile tant qu'aucune formule n'apparaît.
    from ziafont.config import config
    from ziamath.zmath import Latex

    # Qt ne sait pas dessiner les symboles réutilisables de SVG 2.
    config.svg2 = False
    try:
        latex = Latex(formula, size=size_px, color=color, inline=True)
        width, height = latex.getsize()
        descent = -latex.getyofst()
        renderer = QSvgRenderer(QByteArray(latex.svg().encode()))
    except Exception as error:
        # La bibliothèque lève toutes sortes d'erreurs sur une formule mal écrite.
        logger.info("Formule non dessinée : %s.", type(error).__name__)
        return None
    if not renderer.isValid():
        return None
    return _Drawing(renderer, width, height - descent, descent)
