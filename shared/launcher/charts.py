"""Dessins des tableaux de bord : courbes, anneaux, barres et repères.

Un dessin ne calcule rien et n'écrit aucune phrase : la page lui donne ses valeurs et leurs textes.
Chacun a un nom lisible par un lecteur d'écran, et montre ses chiffres au survol.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import date
from itertools import groupby

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from shared.i18n import long_date
from shared.ui_theme.theme import Theme

_LINE_PX, _DOT_PX = 2.0, 4.0
_TEXT_PX = 11
_FOOT_PX, _TOP_PX, _END_PX, _SCALE_GAP_PX = 22, 8, 10, 8
# Quatre repères au plus : la courbe se lit, la grille se devine.
_MOST_STEPS = 4
_STEPS = (1.0, 2.0, 5.0)
_ZERO = 1e-9
_HALF_GONE = 0.6
# Opacité, sur 255, de la surface sous une courbe : en haut, puis en bas.
_FILL_TOP, _FILL_BOTTOM = 70, 6
# La même, à l'intérieur d'une barre en pointillés.
_FILL_PARTIAL = 50
# Une petite courbe qui part de zéro ne touche pas le haut : elle soulignerait le chiffre écrit
# juste au-dessus.
_HEADROOM = 1.25
_GAP_PX = 2.0
_BAR_PX, _COLUMN_PX, _PAIR_PX = 8, 34, 22
_RING_PX = 0.17


@dataclass(frozen=True)
class Series:
    """Une courbe : son nom, une valeur par jour, et son allure."""

    name: str
    values: Sequence[float]
    color: str
    is_dashed: bool = False
    is_filled: bool = False


@dataclass(frozen=True)
class Part:
    """Une part d'un tout : son nom, ce qu'elle pèse entre 0 et 1, comment l'écrire, sa couleur."""

    name: str
    share: float
    text: str
    color: str


@dataclass(frozen=True)
class Column:
    """Une barre debout.

    Attributes:
        name: Son nom, en dessous.
        value: Sa valeur, `None` si elle est inconnue.
        text: Cette valeur, écrite au-dessus.
        color: Sa couleur.
        note: Un détail, sous le nom.
        is_partial: Vrai si cette valeur est incomplète : la barre est en pointillés.
        beside: Une seconde barre, juste à droite : sa valeur et sa couleur. Le texte vaut alors
            pour les deux.
        detail: Tout ce qu'il y a à en dire, au survol et pour un lecteur d'écran.
    """

    name: str
    value: float | None
    text: str
    color: str
    note: str = ""
    is_partial: bool = False
    beside: tuple[float, str] | None = None
    detail: str = ""


@dataclass(frozen=True)
class Level:
    """Ligne à ne pas dépasser, ou à atteindre : sa valeur, et son nom."""

    value: float
    name: str


class _Drawing(QWidget):
    """Ce que tous les dessins partagent : leur police, leur hauteur, et le suivi de la souris."""

    def __init__(self, theme: Theme, height: int, spoken: str) -> None:
        super().__init__()
        self._theme = theme
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(spoken)

    def _painter(self, size: int = _TEXT_PX, *, is_bold: bool = False) -> QPainter:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._write_in(painter, size, is_bold=is_bold)
        return painter

    def _write_in(self, painter: QPainter, size: int, *, is_bold: bool = False) -> None:
        font = QFont(self._theme.font_family)
        font.setPixelSize(size)
        font.setWeight(QFont.Weight.DemiBold if is_bold else QFont.Weight.Normal)
        painter.setFont(font)


class LineChart(_Drawing):
    """Une ou plusieurs courbes sur la même échelle, un point par jour donné."""

    def __init__(
        self,
        theme: Theme,
        days: Sequence[date],
        series: Sequence[Series],
        written: Callable[[float], str],
        text_at: Callable[[int], str],
        *,
        height: int = 200,
    ) -> None:
        """Prépare le dessin.

        Args:
            theme: Thème actif.
            days: Jour de chaque point, du plus ancien au plus récent. Deux au moins.
            series: Les courbes, celle du dessus en dernier.
            written: Écrit une valeur de l'échelle.
            text_at: Dit ce que valent les courbes le jour de ce rang.
            height: Hauteur en pixels.
        """
        super().__init__(theme, height, text_at(len(days) - 1))
        self._days, self._series, self._written, self.text_at = days, series, written, text_at
        self._pointed: int | None = None
        self.setMinimumWidth(240)
        self.setMouseTracking(True)
        lowest = min(min(line.values) for line in series)
        highest = max(max(line.values) for line in series)
        if any(line.is_filled for line in series) and 0 < lowest < _HALF_GONE * highest:
            # Une surface part de zéro, sinon la moitié de l'argent aurait l'air d'avoir disparu.
            lowest = 0.0
        step = scale_step(lowest, highest)
        low, high = math.floor(lowest / step + _ZERO), math.ceil(highest / step - _ZERO)
        self._marks = [rank * step for rank in range(low, max(high, low + 1) + 1)]
        self._left = 0.0

    def _at(self, index: int, value: float) -> QPointF:
        width = self.width() - self._left - _END_PX
        height = self.height() - _TOP_PX - _FOOT_PX
        low, high = self._marks[0], self._marks[-1]
        return QPointF(
            self._left + width * index / (len(self._days) - 1),
            _TOP_PX + height * (high - value) / (high - low),
        )

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine la grille, puis les courbes, la principale par-dessus."""
        del event
        painter = self._painter()
        texts = [self._written(mark) for mark in self._marks]
        widest = max(painter.fontMetrics().horizontalAdvance(text) for text in texts)
        self._left = float(widest + _SCALE_GAP_PX)
        self._draw_grid(painter, texts)
        shown = len(self._days) - 1
        if self._pointed is not None:
            shown = self._pointed
            painter.setPen(QPen(QColor(self._theme.slate_300), 1))
            top, bottom = self._marks[-1], self._marks[0]
            painter.drawLine(self._at(shown, top), self._at(shown, bottom))
        for line in self._series:
            points = [self._at(index, value) for index, value in enumerate(line.values)]
            if line.is_filled:
                _fill_under(painter, points, line.color, self.height() - _FOOT_PX)
            # En pointillés : les courbes se distinguent aussi sans les couleurs.
            style = Qt.PenStyle.DashLine if line.is_dashed else Qt.PenStyle.SolidLine
            _draw_line(painter, points, line.color, style)
            # Un anneau de la couleur du fond détache le point des autres courbes.
            painter.setPen(QPen(QColor(self._theme.bg_card), _LINE_PX))
            painter.setBrush(QColor(line.color))
            painter.drawEllipse(points[shown], _DOT_PX, _DOT_PX)
        painter.end()

    def _draw_grid(self, painter: QPainter, texts: Sequence[str]) -> None:
        theme, last = self._theme, len(self._days) - 1
        middle = Qt.AlignmentFlag.AlignVCenter
        for mark, text in zip(self._marks, texts, strict=True):
            left, right = self._at(0, mark), self._at(last, mark)
            # Le zéro ressort : au-dessus on gagne, en dessous on perd.
            is_zero = abs(mark) < _ZERO
            painter.setPen(QPen(QColor(theme.slate_300 if is_zero else theme.track_bg), 1))
            painter.drawLine(left, right)
            painter.setPen(QColor(theme.slate_500))
            room = QRectF(0, left.y() - 8, self._left - _SCALE_GAP_PX, 16)
            painter.drawText(room, Qt.AlignmentFlag.AlignRight | middle, text)
        foot = self.height() - _FOOT_PX + 4
        width = (self.width() - self._left) / 2
        for day, x, side in (
            (self._days[0], self._left, Qt.AlignmentFlag.AlignLeft),
            (self._days[-1], self.width() - width, Qt.AlignmentFlag.AlignRight),
        ):
            painter.drawText(QRectF(x, foot, width, 16), side | middle, long_date(day))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Montre les valeurs du jour le plus proche de la souris."""
        last = len(self._days) - 1
        width = max(1.0, self.width() - self._left - _END_PX)
        self._pointed = min(last, max(0, round((event.position().x() - self._left) / width * last)))
        QToolTip.showText(event.globalPosition().toPoint(), self.text_at(self._pointed), self)
        self.update()

    def leaveEvent(self, event: QEvent) -> None:
        """Revient au dernier jour."""
        del event
        self._pointed = None
        self.update()


class Sparkline(_Drawing):
    """Petite courbe sans échelle : elle montre une allure, les chiffres sont écrits à côté."""

    def __init__(
        self,
        theme: Theme,
        values: Sequence[float],
        spoken: str,
        color: str,
        *,
        height: int = 44,
        from_zero: bool = False,
        partial: Collection[int] = (),
    ) -> None:
        """Prépare le dessin.

        Args:
            theme: Thème actif.
            values: Les valeurs, deux au moins.
            spoken: Ce que la courbe montre, en mots.
            color: Sa couleur.
            height: Hauteur en pixels.
            from_zero: Vrai pour des montants, où deux fois plus haut veut dire deux fois plus.
                Sinon, la courbe va de sa plus petite valeur à la plus grande.
            partial: Rangs des valeurs incomplètes : la courbe y est en pointillés.
        """
        super().__init__(theme, height, spoken)
        self._values, self._color = values, color
        self._from_zero, self._partial = from_zero, partial
        self.setToolTip(spoken)
        self.setMinimumWidth(40)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine la courbe et la surface en dessous."""
        del event
        painter = self._painter()
        low, high = min(self._values), max(self._values)
        if self._from_zero:
            low, high = min(0.0, low), max(_ZERO, high * _HEADROOM)
        room = self.height() - 2 * _LINE_PX - 2
        points = [
            QPointF(
                self.width() * index / (len(self._values) - 1),
                # Une valeur qui ne bouge pas se dessine au milieu, pas tout en bas.
                _LINE_PX + room * ((high - value) / (high - low) if high > low else 0.5),
            )
            for index, value in enumerate(self._values)
        ]
        _fill_under(painter, points, self._color, self.height())
        ends = range(1, len(points))
        for is_partial, group in groupby(ends, lambda end: bool({end - 1, end} & {*self._partial})):
            stretch = list(group)
            part = points[stretch[0] - 1 : stretch[-1] + 1]
            if is_partial:
                painter.setPen(_make_dashes(self._color))
                painter.drawPolyline(QPolygonF(part))
            else:
                _draw_line(painter, part, self._color, Qt.PenStyle.SolidLine)
        painter.end()


class Donut(_Drawing):
    """Anneau des parts d'un tout, avec un chiffre au centre."""

    def __init__(
        self, theme: Theme, parts: Sequence[Part], figure: str, note: str = "", *, size: int = 148
    ) -> None:
        """Prépare le dessin.

        Args:
            theme: Thème actif.
            parts: Les parts, dans l'ordre où les dessiner. Ce qui manque pour faire 1 reste gris.
            figure: Chiffre écrit au centre.
            note: Ce qu'il est, en un ou deux mots.
            size: Largeur et hauteur en pixels.
        """
        super().__init__(theme, size, ", ".join(f"{part.name} {part.text}" for part in parts))
        self.setFixedWidth(size)
        self.setMouseTracking(True)
        self._parts, self._figure, self._note = parts, figure, note
        self._pointed: int | None = None

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine les parts à partir du haut, puis le chiffre."""
        del event
        theme, size = self._theme, float(self.width())
        painter = self._painter()
        thick = size * _RING_PX
        ring = QRectF(0, 0, size, size).adjusted(1, 1, -1, -1)
        hole = ring.adjusted(thick, thick, -thick, -thick)
        # Deux pixels de vide entre deux parts, quelle que soit la taille de l'anneau.
        gap = math.degrees(_GAP_PX / (size / 2)) if len(self._parts) > 1 else 0.0
        start = 90.0
        painter.setPen(Qt.PenStyle.NoPen)
        rest = max(0.0, 1 - sum(part.share for part in self._parts))
        empty = Part("", rest, "", theme.track_bg)
        for index, part in enumerate((*self._parts, *((empty,) if rest > _ZERO else ()))):
            span = 360 * part.share
            color = QColor(part.color)
            if self._pointed not in (None, index):
                color.setAlpha(110)
            painter.setBrush(color)
            painter.drawPath(_ring_piece(ring, hole, start, max(span - gap, 0.4)))
            start -= span
        painter.setPen(QColor(theme.slate_900))
        fits = round(size * 0.15)
        self._write_in(painter, fits, is_bold=True)
        while fits > _TEXT_PX and painter.fontMetrics().horizontalAdvance(self._figure) > (
            hole.width() - 10
        ):
            fits -= 1
            self._write_in(painter, fits, is_bold=True)
        lift = 8 if self._note else 0
        centre = Qt.AlignmentFlag.AlignCenter
        painter.drawText(ring.translated(0, -lift), centre, self._figure)
        if self._note:
            painter.setPen(QColor(theme.slate_500))
            self._write_in(painter, _TEXT_PX)
            painter.drawText(ring.translated(0, lift + 4), centre, self._note)
        painter.end()

    def part_at(self, x: float, y: float) -> int | None:
        """Rang de la part sous ce point, `None` dans le trou, en dehors ou sur le gris.

        Args:
            x: Distance au bord gauche, en pixels.
            y: Distance au bord haut.
        """
        middle = self.width() / 2
        away = math.hypot(x - middle, y - middle)
        if not middle - self.width() * _RING_PX <= away <= middle:
            return None
        turn = math.atan2(x - middle, middle - y) / math.tau % 1
        for index, part in enumerate(self._parts):
            if turn < part.share:
                return index
            turn -= part.share
        return None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Fait ressortir la part sous la souris, et écrit ce qu'elle vaut."""
        self._pointed = self.part_at(event.position().x(), event.position().y())
        if self._pointed is None:
            QToolTip.hideText()
        else:
            part = self._parts[self._pointed]
            QToolTip.showText(event.globalPosition().toPoint(), f"{part.name} : {part.text}", self)
        self.update()

    def leaveEvent(self, event: QEvent) -> None:
        """Remet toutes les parts à la même intensité."""
        del event
        self._pointed = None
        self.update()


class Bar(_Drawing):
    """Barre couchée, pleine ou de part et d'autre de zéro."""

    def __init__(
        self,
        theme: Theme,
        value: float,
        largest: float,
        color: str,
        spoken: str = "",
        *,
        is_signed: bool = False,
        first: float | None = None,
        mark: float | None = None,
        has_track: bool = True,
    ) -> None:
        """Prépare le dessin.

        Args:
            theme: Thème actif.
            value: Ce qu'elle montre.
            largest: Valeur qui la remplit en entier.
            color: Sa couleur.
            spoken: Ce qu'elle montre, en mots, si ce n'est pas écrit à côté.
            is_signed: Vrai pour partir du milieu : à droite si c'est positif, à gauche sinon.
            first: Début de la barre à garder dans sa couleur : la suite prend la deuxième des
                graphiques. `None` pour une seule couleur.
            mark: Autre valeur, montrée par un trait, à comparer avec celle-ci.
            has_track: Vrai pour montrer aussi ce qui manque jusqu'à la barre pleine.
        """
        super().__init__(theme, _BAR_PX if mark is None else _BAR_PX + 6, spoken)
        self._first = None if first is None or value <= 0 else min(1.0, first / value)
        self._mark = None if mark is None or largest <= 0 else min(1.0, mark / largest)
        self._share = min(1.0, abs(value) / largest) if largest > 0 else 0.0
        self._is_left, self._is_signed, self._color = value < 0, is_signed, color
        self._has_track = has_track
        self.setMinimumWidth(40)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine la piste, puis la barre."""
        del event
        painter = self._painter()
        painter.setPen(Qt.PenStyle.NoPen)
        width, height, radius = float(self.width()), float(_BAR_PX), _BAR_PX / 2
        painter.translate(0, (self.height() - height) / 2)
        if self._has_track:
            painter.setBrush(QColor(self._theme.track_bg))
            painter.drawRoundedRect(QRectF(0, 0, width, height), radius, radius)
        if self._is_signed:
            middle, length = width / 2, (width / 2) * self._share
            painter.setBrush(QColor(self._theme.slate_300))
            painter.drawRect(QRectF(middle - 0.5, 0, 1, height))
            left = middle - length if self._is_left else middle
            shape = QRectF(left, 0, length, height)
        else:
            shape = QRectF(0, 0, width * self._share, height)
        # Une valeur minuscule reste visible, une valeur nulle ne dessine rien.
        if self._share > 0:
            shape.setWidth(max(shape.width(), 2.0))
            painter.setBrush(QColor(self._color))
            corner = min(radius, shape.width() / 2)
            painter.drawRoundedRect(shape, corner, corner)
            if self._first is not None and self._first < 1:
                self._draw_second(painter, shape, corner)
        if self._mark is not None:
            painter.setBrush(QColor(self._theme.slate_700))
            painter.drawRoundedRect(QRectF((width - 3) * self._mark, -3, 3, height + 6), 1.5, 1.5)
        painter.end()

    def _draw_second(self, painter: QPainter, shape: QRectF, corner: float) -> None:
        """Recouvre la fin de la barre avec la deuxième couleur, après deux pixels de vide."""
        start = shape.left() + shape.width() * (self._first or 0.0)
        whole = QPainterPath()
        whole.addRoundedRect(shape, corner, corner)
        painter.save()
        painter.setClipPath(whole)
        if self._first:
            painter.setBrush(QColor(self._theme.bg_card))
            painter.drawRect(QRectF(start, 0, _GAP_PX, shape.height()))
            start += _GAP_PX
        painter.setBrush(QColor(self._theme.chart[1]))
        painter.drawRect(QRectF(start, 0, shape.right() - start, shape.height()))
        painter.restore()


class ZoneBar(_Drawing):
    """Où se trouve une mesure entre « bien », « à surveiller » et « attention »."""

    def __init__(
        self, theme: Theme, value: float, limits: tuple[float, float], end: float, spoken: str
    ) -> None:
        """Prépare le dessin.

        Args:
            theme: Thème actif.
            value: La mesure.
            limits: Où commencent l'orange et le rouge. À l'envers si plus haut veut dire mieux ;
                avec zéro en second, il n'y a alors pas de rouge.
            end: Fin de l'échelle, qui commence à zéro. Au-delà, le repère reste au bord.
            spoken: Ce que cela veut dire, en mots.
        """
        super().__init__(theme, 18, spoken)
        self._value, self._limits, self._end = value, limits, end
        self.setMinimumWidth(80)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine les trois zones, puis le repère."""
        del event
        theme, width = self._theme, float(self.width())
        painter = self._painter()
        painter.setPen(Qt.PenStyle.NoPen)
        colors = [theme.green, theme.amber, theme.red]
        first, second = self._limits
        if first > second:
            first, second = second, first
            colors.reverse()
        top, height = 6.0, 6.0
        edges = [0.0, first / self._end * width, second / self._end * width, width]
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, top, width, height), height / 2, height / 2)
        painter.setClipPath(clip)
        for color, left, right in zip(colors, edges[:-1], edges[1:], strict=True):
            if right <= left:
                continue
            painter.setBrush(QColor(color))
            gap = _GAP_PX if right < width else 0.0
            painter.drawRect(QRectF(left, top, right - left - gap, height))
        painter.setClipping(False)
        # Au bord, le repère reste entier. Partout ailleurs, il est pile sur sa valeur.
        x = min(max(self._value / self._end * width, 7.0), width - 7.0)
        painter.setBrush(QColor(theme.slate_900))
        painter.setPen(QPen(QColor(theme.bg_card), _LINE_PX))
        painter.drawEllipse(QPointF(x, top + height / 2), 6.5, 6.5)
        painter.end()


class RangeBar(_Drawing):
    """Une valeur, la fourchette où elle peut vraiment se trouver, et un repère à comparer."""

    def __init__(
        self,
        theme: Theme,
        ends: tuple[float, float],
        likely: tuple[float, float],
        value: float,
        reference: float | None,
        spoken: str,
    ) -> None:
        """Prépare le dessin.

        Args:
            theme: Thème actif.
            ends: Début et fin de l'échelle.
            likely: Bas et haut de la fourchette.
            value: La valeur.
            reference: Repère, `None` s'il n'y en a pas.
            spoken: Ce que cela veut dire, en mots.
        """
        super().__init__(theme, 22, spoken)
        self._ends, self._likely = ends, likely
        self._value, self._reference = value, reference
        self.setMinimumWidth(120)

    def _x(self, value: float) -> float:
        low, high = self._ends
        share = (value - low) / (high - low) if high > low else 0.5
        return 7 + min(max(share, 0.0), 1.0) * (self.width() - 14)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine l'échelle, la fourchette, le repère, puis la valeur."""
        del event
        theme, middle = self._theme, self.height() / 2
        painter = self._painter()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.track_bg))
        painter.drawRoundedRect(QRectF(0, middle - 4, self.width(), 8), 4, 4)
        left, right = (self._x(value) for value in self._likely)
        likely = QColor(theme.chart[0])
        likely.setAlpha(90)
        painter.setBrush(likely)
        painter.drawRoundedRect(QRectF(left, middle - 4, max(8.0, right - left), 8), 4, 4)
        if self._reference is not None:
            painter.setBrush(QColor(theme.slate_500))
            x = self._x(self._reference)
            painter.drawRoundedRect(QRectF(x - 1.5, 1, 3, self.height() - 2), 1.5, 1.5)
        painter.setPen(QPen(QColor(theme.bg_card), _LINE_PX))
        painter.setBrush(QColor(theme.chart[0]))
        painter.drawEllipse(QPointF(self._x(self._value), middle), 7, 7)
        painter.end()


class Marks(_Drawing):
    """Une valeur sur une piste, avec deux repères : son habitude, et ses semblables."""

    def __init__(
        self,
        theme: Theme,
        value: float,
        usual: float | None,
        peers: float | None,
        spoken: str,
    ) -> None:
        """Prépare le dessin.

        Args:
            theme: Thème actif.
            value: La valeur, un rond plein.
            usual: Son habitude, un trait. `None` si elle est inconnue.
            peers: Ses semblables, un rond vide. `None` s'il n'y en a pas.
            spoken: Les trois, en mots.
        """
        super().__init__(theme, 18, spoken)
        self._value, self._usual, self._peers = value, usual, peers
        known = [mark for mark in (value, usual, peers) if mark is not None]
        self._low, self._high = min(0.0, *known), max(0.0, *known)
        self.setMinimumWidth(70)

    def _x(self, value: float) -> float:
        share = (value - self._low) / ((self._high - self._low) or 1.0)
        return 6 + share * (self.width() - 12)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine la piste, les repères, puis la valeur par-dessus."""
        del event
        theme, middle = self._theme, self.height() / 2
        painter = self._painter()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.track_bg))
        painter.drawRoundedRect(QRectF(0, middle - 2, self.width(), 4), 2, 2)
        if self._usual is not None:
            painter.setBrush(QColor(theme.slate_500))
            painter.drawRoundedRect(QRectF(self._x(self._usual) - 1.5, 1, 3, 16), 1.5, 1.5)
        if self._peers is not None:
            painter.setPen(QPen(QColor(theme.chart[1]), _LINE_PX))
            painter.setBrush(QColor(theme.bg_card))
            painter.drawEllipse(QPointF(self._x(self._peers), middle), 5, 5)
        painter.setPen(QPen(QColor(theme.bg_card), _LINE_PX))
        painter.setBrush(QColor(theme.chart[0]))
        painter.drawEllipse(QPointF(self._x(self._value), middle), 6, 6)
        painter.end()


class Columns(_Drawing):
    """Barres debout, leur valeur au-dessus et leur nom en dessous."""

    def __init__(
        self,
        theme: Theme,
        columns: Sequence[Column],
        *,
        height: int = 150,
        highest: float = 0.0,
        lowest: float = 0.0,
        level: Level | None = None,
        chosen: int | None = None,
        on_choose: Callable[[int], None] | None = None,
    ) -> None:
        """Prépare le dessin.

        Args:
            theme: Thème actif.
            columns: Les barres, de gauche à droite.
            height: Hauteur en pixels.
            highest: Valeur en haut du dessin, la même pour deux graphiques à comparer. La plus
                grande des barres par défaut.
            lowest: Valeur tout en bas, de la même façon.
            level: Ligne à montrer en travers.
            chosen: Rang de la barre à faire ressortir.
            on_choose: Appelé avec le rang de la barre cliquée.
        """
        spoken = ", ".join(c.detail or f"{c.name} {c.text} {c.note}".strip() for c in columns)
        super().__init__(theme, height, spoken)
        self._columns, self._level = columns, level
        self._highest, self._lowest = highest, lowest
        self._chosen, self._on_choose = chosen, on_choose
        # Largeur que les barres se partagent, connue une fois dessinée.
        self._across = 0.0
        self.setMinimumWidth(40 * len(columns))
        self.setMouseTracking(any(column.detail for column in columns))
        if on_choose is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _rank_at(self, x: float) -> int:
        last = len(self._columns) - 1
        return min(last, max(0, int(x / (self._across or self.width()) * (last + 1))))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Dit tout de la barre survolée."""
        detail = self._columns[self._rank_at(event.position().x())].detail
        QToolTip.showText(event.globalPosition().toPoint(), detail, self)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Choisit la barre cliquée, ou sa place si elle est trop courte pour la viser."""
        if self._on_choose is not None and event.button() is Qt.MouseButton.LeftButton:
            self._on_choose(self._rank_at(event.position().x()))
        else:
            super().mousePressEvent(event)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine les barres à partir de zéro, vers le haut ou vers le bas."""
        del event
        theme, painter = self._theme, self._painter()
        known = [column.value for column in self._columns if column.value is not None]
        known += [column.beside[0] for column in self._columns if column.beside]
        limit = self._level.value if self._level else 0.0
        high = max((0.0, self._highest, limit, *known))
        low = min((0.0, self._lowest, *known))
        has_notes = any(column.note for column in self._columns)
        text_px, name_px = 18.0, 34.0 if has_notes else 20.0
        # Une barre vers le bas a sa valeur en dessous d'elle : il lui faut aussi sa place.
        room = self.height() - name_px - text_px * (2 if low < 0 else 1)
        scale = room / ((high - low) or 1.0)
        zero = text_px + high * scale
        # Le nom de la ligne a sa place à droite : aucune barre ne passe dessous.
        side = 0.0
        if self._level is not None:
            self._write_in(painter, _TEXT_PX)
            side = painter.fontMetrics().horizontalAdvance(self._level.name) + 10.0
        across = self._across = self.width() - side
        slot = across / max(1, len(self._columns))
        centre = Qt.AlignmentFlag.AlignCenter
        values: list[tuple[QRectF, str, str]] = []
        for index, column in enumerate(self._columns):
            x, is_chosen = slot * index, index == self._chosen
            if is_chosen:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.slate_100))
                painter.drawRoundedRect(QRectF(x + 1, 0, slot - 2, self.height()), 8, 8)
            bars = [(column.value or 0.0, column.color)]
            if column.beside:
                bars.append(column.beside)
            wide = min(_COLUMN_PX, slot * 0.6) if len(bars) == 1 else min(_PAIR_PX, slot * 0.34)
            left = x + (slot - len(bars) * wide - (len(bars) - 1) * _GAP_PX) / 2
            for rank, (value, color) in enumerate(bars):
                tall = abs(value) * scale
                top = zero - tall if value >= 0 else zero
                bar = QRectF(left + rank * (wide + _GAP_PX), top, wide, max(tall, 2.0))
                if tall:
                    _draw_bar(painter, bar, color, is_up=value >= 0, is_partial=column.is_partial)
            value = max(value for value, _color in bars)
            above = zero - value * scale - text_px if value >= 0 else zero - value * scale
            behind = theme.slate_100 if is_chosen else theme.bg_card
            values.append((QRectF(x, above, slot, text_px), column.text, behind))
            self._write_in(painter, _TEXT_PX, is_bold=is_chosen)
            painter.setPen(QColor(theme.slate_900 if is_chosen else theme.slate_600))
            name, note = (
                painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(slot) - 4)
                for text in (column.name, column.note)
            )
            foot = self.height() - name_px + 3
            painter.drawText(QRectF(x, foot, slot, 15), centre, name)
            painter.setPen(QColor(theme.slate_500))
            painter.drawText(QRectF(x, foot + 15, slot, 15), centre, note)
        painter.setPen(QPen(QColor(theme.slate_300), 1))
        painter.drawLine(QPointF(0, zero), QPointF(self.width(), zero))
        if self._level is not None:
            y = zero - limit * scale
            painter.setPen(QPen(QColor(theme.slate_600), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(0, y), QPointF(across, y))
            aside = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            self._write_in(painter, _TEXT_PX)
            painter.drawText(QRectF(across, y - 8, side, 16), aside, self._level.name)
        self._write_in(painter, 12, is_bold=True)
        painter.setPen(QColor(theme.slate_900))
        for place, text, behind in values:
            if self._level is not None:
                # La ligne s'arrête de part et d'autre d'un montant, au lieu de le barrer.
                taken = painter.boundingRect(place, centre, text).adjusted(-3, 1, 3, -1)
                painter.fillRect(taken, QColor(behind))
            painter.drawText(place, centre, text)
        painter.end()


def scale_step(low: float, high: float) -> float:
    """Écart rond entre deux repères : 1, 2 ou 5, avec les zéros qu'il faut.

    Args:
        low: Plus petite valeur à montrer.
        high: Plus grande valeur.
    """
    smallest = max(high - low, 0.01) / _MOST_STEPS
    power = 10.0 ** math.floor(math.log10(smallest))
    return next(
        (step * power for step in _STEPS if step * power >= smallest * (1 - 1e-9)), 10 * power
    )


def _draw_line(
    painter: QPainter, points: Sequence[QPointF], color: str, style: Qt.PenStyle
) -> None:
    pen = QPen(QColor(color), _LINE_PX, style)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPolyline(QPolygonF(points))


def _make_dashes(color: str) -> QPen:
    """Trait d'une valeur incomplète : les vides sont aussi longs que les traits, donc visibles."""
    pen = QPen(QColor(color), _LINE_PX)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    pen.setDashPattern([2, 2])
    return pen


def _fill_under(painter: QPainter, points: Sequence[QPointF], color: str, bottom: float) -> None:
    """Surface sous une courbe, qui s'efface vers le bas."""
    fade = QLinearGradient(0, min(point.y() for point in points), 0, bottom)
    for place, alpha in ((0.0, _FILL_TOP), (1.0, _FILL_BOTTOM)):
        shade = QColor(color)
        shade.setAlpha(alpha)
        fade.setColorAt(place, shade)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(fade)
    corners = [QPointF(points[-1].x(), bottom), QPointF(points[0].x(), bottom)]
    painter.drawPolygon(QPolygonF([*points, *corners]))


def _ring_piece(ring: QRectF, hole: QRectF, start: float, span: float) -> QPainterPath:
    """Morceau d'anneau, dans le sens des aiguilles d'une montre."""
    piece = QPainterPath()
    piece.arcMoveTo(ring, start)
    piece.arcTo(ring, start, -span)
    piece.arcTo(hole, start - span, span)
    piece.closeSubpath()
    return piece


def _draw_bar(painter: QPainter, bar: QRectF, color: str, *, is_up: bool, is_partial: bool) -> None:
    """Barre pleine, ou en pointillés si sa valeur est incomplète."""
    fill = QColor(color)
    painter.setPen(Qt.PenStyle.NoPen)
    if is_partial:
        painter.setPen(_make_dashes(color))
        # Le trait déborde des deux côtés : la barre garde ainsi sa largeur.
        bar = bar.adjusted(_LINE_PX / 2, _LINE_PX / 2, -_LINE_PX / 2, 0)
        fill.setAlpha(_FILL_PARTIAL)
    painter.setBrush(fill)
    painter.drawPath(_open_bar(bar, is_up=is_up))


def _open_bar(bar: QRectF, *, is_up: bool) -> QPainterPath:
    """Barre dont seul le bout est arrondi : l'autre est posé sur le zéro."""
    radius = min(4.0, bar.width() / 2, bar.height())
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    path.addRoundedRect(bar, radius, radius)
    flat = bar.adjusted(0, radius, 0, 0) if is_up else bar.adjusted(0, 0, 0, -radius)
    path.addRect(flat)
    return path.simplified()
