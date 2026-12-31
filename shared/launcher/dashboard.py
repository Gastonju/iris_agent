"""Briques d'un tableau de bord : bandeau, carte à gros chiffre, carte de graphique, légende.

Le chiffre d'abord, l'explication derrière un « i » : elle s'ouvre d'un clic, et se lit au survol.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainterPath, QRegion, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.i18n import tr
from shared.launcher.charts import Bar, Donut, Part, Sparkline
from shared.launcher.fit_row import FitRow
from shared.launcher.widgets import (
    CARD_RADIUS_PX,
    Card,
    fill_card,
    make_icon_badge,
    make_label,
    make_paragraph,
    style_frame,
)
from shared.ui_theme.theme import Theme

GAP_PX = 14
_FIGURE_PX = 25
_INFO_PX = 18
_WAVE_PX = 40


@dataclass(frozen=True)
class Figure:
    """Une carte à gros chiffre.

    Attributes:
        title: Ce que c'est, en deux ou trois mots.
        text: Le chiffre, écrit.
        note: Une ligne en dessous.
        change: Évolution, écrite.
        move: La même, en nombre : son signe donne la flèche et la couleur. 0 : ni l'une ni l'autre.
        trail: Petite courbe en bas de la carte, vide s'il n'y en a pas.
        trail_text: Ce que cette courbe montre, en mots.
        is_from_zero, partial: Son échelle, et ses valeurs incomplètes (voir `Sparkline`).
        info: Explication, derrière un « i ».
    """

    title: str
    text: str
    note: str = ""
    change: str = ""
    move: float = 0.0
    trail: Sequence[float] = ()
    trail_text: str = ""
    is_from_zero: bool = False
    partial: Collection[int] = ()
    info: str = ""


@dataclass(frozen=True)
class RankedBar:
    """Une ligne d'une liste de barres.

    Attributes:
        name: Son nom.
        value: Sa valeur.
        text: Cette valeur, écrite.
        note: Un détail, sous le nom.
        color: Sa couleur, celle des graphiques par défaut.
        first: Début de la barre dans cette couleur, la suite dans une autre (voir `Bar`).
        mark: Autre valeur, montrée par un trait.
        detail: Ce qui se lit en passant la souris sur la barre.
        note_color: Couleur du détail sous le nom, grise par défaut.
    """

    name: str
    value: float
    text: str
    note: str = ""
    color: str = ""
    first: float | None = None
    mark: float | None = None
    detail: str = ""
    note_color: str = ""


class _Wave(Sparkline):
    """Petite courbe collée au bas d'une carte : elle en suit les coins arrondis."""

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Garde la courbe dans la forme de la carte."""
        super().resizeEvent(event)
        radius = CARD_RADIUS_PX - 1
        shape = QPainterPath()
        room = QRectF(0, -radius, self.width(), self.height() + radius)
        shape.addRoundedRect(room, radius, radius)
        self.setMask(QRegion(shape.toFillPolygon().toPolygon()))


def make_section(theme: Theme, icon: str, title: str) -> QWidget:
    """Bandeau qui ouvre une partie de la page.

    Args:
        theme: Thème actif.
        icon: Clé de l'icône.
        title: Titre de la partie, déjà traduit.
    """
    band = QFrame()
    style_frame(
        band,
        "ui-section",
        f"background-color: {theme.teal_surface}; border: 1px solid {theme.teal_surface_border};"
        " border-radius: 18px;",
    )
    row = QHBoxLayout(band)
    row.setContentsMargins(4, 4, 16, 4)
    row.setSpacing(10)
    badge = make_icon_badge(icon, accent=theme.white, tint=theme.teal, box_size=28, icon_size=16)
    badge.setStyleSheet(f"background-color: {theme.teal}; border-radius: 14px;")
    row.addWidget(badge)
    row.addWidget(make_label(title, color=theme.slate_900, size=14, bold=True), 1)
    return band


def make_row(*widgets: QWidget, stretches: Sequence[int] = ()) -> QWidget:
    """Range des cartes côte à côte, sur plusieurs lignes si la fenêtre est trop étroite.

    Args:
        *widgets: Les cartes, de gauche à droite.
        stretches: Largeur de chacune par rapport aux autres (voir `FitRow`).
    """
    line = QWidget()
    row = FitRow(GAP_PX, stretches)
    line.setLayout(row)
    for widget in widgets:
        row.addWidget(widget)
    return line


def make_figure_card(
    theme: Theme, figure: Figure, color: str = "", *, is_strong: bool = False
) -> Card:
    """Carte à gros chiffre, avec sa petite courbe en bas.

    Args:
        theme: Thème actif.
        figure: Ce qu'elle montre.
        color: Couleur de la courbe. La première des graphiques par défaut.
        is_strong: Vrai pour la carte la plus importante de la page : fond plein.
    """
    ink, soft = (theme.white, theme.white) if is_strong else (theme.slate_900, theme.slate_600)
    card = Card(
        bg=theme.teal if is_strong else theme.bg_card,
        border=theme.teal if is_strong else theme.border_card,
        shadow=False,
    )
    outer = QVBoxLayout(card)
    outer.setContentsMargins(1, 14, 1, 1 if figure.trail else 14)
    outer.setSpacing(6)
    texts = QVBoxLayout()
    texts.setContentsMargins(16, 0, 12, 0)
    texts.setSpacing(3)
    hint = make_hint(theme, figure.info, soft) if figure.info else None
    top = QHBoxLayout()
    top.setSpacing(6)
    # Les gros chiffres d'une rangée restent alignés, avec ou sans « i ».
    top.addStrut(_INFO_PX)
    top.addWidget(make_paragraph(figure.title, soft, size=12, bold=True), 1)
    if hint is not None:
        top.addWidget(hint[0], 0, Qt.AlignmentFlag.AlignTop)
    texts.addLayout(top)
    texts.addWidget(make_label(figure.text, color=ink, size=_FIGURE_PX, bold=True))
    if figure.change:
        texts.addWidget(make_change(theme, figure.change, figure.move, soft if is_strong else ""))
    if figure.note:
        texts.addWidget(make_paragraph(figure.note, soft, size=11))
    if hint is not None:
        texts.addWidget(hint[1])
    outer.addLayout(texts)
    outer.addStretch(1)
    if figure.trail:
        wave = theme.white if is_strong else color or theme.chart[0]
        outer.addWidget(
            _Wave(
                theme,
                figure.trail,
                figure.trail_text,
                wave,
                height=_WAVE_PX,
                from_zero=figure.is_from_zero,
                partial=figure.partial,
            )
        )
    return card


def make_change(theme: Theme, text: str, move: float, color: str = "") -> QLabel:
    """Évolution précédée d'une flèche : la couleur ne dit rien que la flèche ne dise déjà.

    Args:
        theme: Thème actif.
        text: L'évolution, écrite.
        move: La même, en nombre : seul son signe compte.
        color: Couleur imposée, sur un fond plein.
    """
    arrow = "▲ " if move > 0 else "▼ " if move < 0 else ""
    known = theme.green_dark if move > 0 else theme.red if move < 0 else theme.slate_600
    return make_label(f"{arrow}{text}", color=color or known, size=12, bold=True)


def make_chart_card(
    theme: Theme, title: str, *, info: str = "", note: str = "", action: QWidget | None = None
) -> tuple[Card, QVBoxLayout]:
    """Carte d'un graphique : son titre, son « i », et de quoi en ouvrir plus.

    Args:
        theme: Thème actif.
        title: Titre, déjà traduit.
        info: Explication, derrière le « i ».
        note: Mise en garde : une ligne sous le titre, lue sans rien ouvrir.
        action: Bouton à droite du titre.
    """
    card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    layout = fill_card(card)
    top = QHBoxLayout()
    top.setSpacing(10)
    middle = Qt.AlignmentFlag.AlignVCenter
    top.addWidget(make_paragraph(title, theme.slate_900, size=14, bold=True), 1, middle)
    hint = make_hint(theme, info, theme.slate_600) if info else None
    if hint is not None:
        top.addWidget(hint[0], 0, middle)
    if action is not None:
        top.addWidget(action, 0, middle)
    layout.addLayout(top)
    if note:
        layout.addWidget(make_paragraph(note, theme.slate_600, size=12))
    if hint is not None:
        layout.addWidget(hint[1])
    return card, layout


def make_hint(theme: Theme, info: str, color: str) -> tuple[QPushButton, QLabel]:
    """Le « i », et l'explication qu'il ouvre.

    Args:
        theme: Thème actif.
        info: L'explication, déjà traduite.
        color: Couleur des deux.
    """
    button = QPushButton("i")
    button.setFixedSize(_INFO_PX, _INFO_PX)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip(info)
    button.setAccessibleName(tr("Explication"))
    button.setAccessibleDescription(info)
    button.setStyleSheet(
        f"QPushButton {{ color: {color}; background: transparent; border: 1px solid {color};"
        f" border-radius: {_INFO_PX // 2}px; font-size: 11px; font-weight: 600; padding: 0; }}"
        f"QPushButton:focus {{ border-width: 2px; }}"
        f"QToolTip {{ color: {theme.slate_900}; background-color: {theme.bg_card};"
        f" border: 1px solid {theme.slate_300}; padding: 6px; }}"
    )
    text = make_paragraph(info, color, size=12)
    text.hide()
    button.clicked.connect(lambda: text.setVisible(text.isHidden()))
    return button, text


def make_more_button(theme: Theme, name: str, text: str = "") -> QPushButton:
    """Bouton discret qui ouvre la suite.

    Args:
        theme: Thème actif.
        name: Ce qu'il ouvre, déjà traduit : lu par un lecteur d'écran.
        text: Son texte, « Tout voir » par défaut.
    """
    button = QPushButton(f"{text or tr('Tout voir')} →")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    # Sans marge : il finit au bord de la carte, et ne décale pas le titre.
    button.setStyleSheet(
        f"QPushButton {{ color: {theme.teal}; background: transparent; border: none; padding: 0;"
        " font-size: 12px; font-weight: 600; }"
        "QPushButton:hover, QPushButton:focus { text-decoration: underline; }"
    )
    button.setAccessibleName(f"{text or tr('Tout voir')} : {name}")
    return button


def make_dot(color: str) -> QWidget:
    """Pastille de la couleur d'une série.

    Args:
        color: Laquelle.
    """
    dot = QFrame()
    dot.setFixedSize(10, 10)
    dot.setStyleSheet(f"background-color: {color}; border: none; border-radius: 5px;")
    return dot


def _make_dashes(color: str) -> QWidget:
    """Deux traits, pour une courbe en tirets : elle se reconnaît aussi sans la couleur."""
    dashes = QFrame()
    dashes.setFixedSize(16, 10)
    row = QHBoxLayout(dashes)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(4)
    for _ in range(2):
        dash = QFrame()
        dash.setFixedSize(6, 3)
        dash.setStyleSheet(f"background-color: {color}; border: none;")
        row.addWidget(dash)
    return dashes


def make_legend(theme: Theme, names: Iterable[tuple[str, str]], *, dashed: str = "") -> QWidget:
    """Noms des courbes d'un graphique, sur une ligne.

    Args:
        theme: Thème actif.
        names: Nom et couleur de chacune.
        dashed: Nom de celle qui est dessinée en tirets.
    """
    legend = QWidget()
    row = QHBoxLayout(legend)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    for name, color in names:
        row.addWidget(_make_dashes(color) if name == dashed else make_dot(color))
        row.addWidget(make_label(name, color=theme.slate_700, size=12))
        row.addSpacing(12)
    row.addStretch(1)
    return legend


def make_shares(theme: Theme, parts: Sequence[Part], figure: str, note: str = "") -> QWidget:
    """Anneau, avec le nom et le poids de chaque part à côté.

    Args:
        theme: Thème actif.
        parts: Les parts.
        figure: Chiffre du centre.
        note: Ce qu'il est.
    """
    block = QWidget()
    row = QHBoxLayout(block)
    row.setContentsMargins(0, 4, 0, 4)
    row.setSpacing(18)
    middle = Qt.AlignmentFlag.AlignVCenter
    row.addWidget(Donut(theme, parts, figure, note), 0, middle)
    names = QGridLayout()
    names.setHorizontalSpacing(8)
    names.setVerticalSpacing(7)
    names.setColumnStretch(1, 1)
    for index, part in enumerate(parts):
        names.addWidget(make_dot(part.color), index, 0, middle)
        names.addWidget(make_paragraph(part.name, theme.slate_700, size=12), index, 1, middle)
        share = make_label(part.text, color=theme.slate_900, size=12, bold=True)
        names.addWidget(share, index, 2, Qt.AlignmentFlag.AlignRight | middle)
    row.addLayout(names, 1)
    return block


def make_ranked_bars(
    theme: Theme, bars: Sequence[RankedBar], *, is_signed: bool = False, largest: float = 0.0
) -> QWidget:
    """Liste de barres couchées : un nom, une barre, une valeur.

    Args:
        theme: Thème actif.
        bars: Les lignes, dans l'ordre où les montrer.
        is_signed: Vrai si les barres partent du milieu, à droite ou à gauche de zéro.
        largest: Valeur d'une barre pleine, dont on voit alors toute la piste. Par défaut, la plus
            grande de la liste, sans piste : elle ne vaut pas « tout ».
    """
    block = QWidget()
    grid = QGridLayout(block)
    grid.setContentsMargins(0, 2, 0, 2)
    grid.setHorizontalSpacing(12)
    grid.setVerticalSpacing(9)
    grid.setColumnStretch(0, 5)
    grid.setColumnStretch(1, 6)
    full = largest or max((max(abs(bar.value), bar.mark or 0.0) for bar in bars), default=0.0)
    middle = Qt.AlignmentFlag.AlignVCenter
    for index, bar in enumerate(bars):
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(make_paragraph(bar.name, theme.slate_700, size=12))
        if bar.note:
            names.addWidget(make_paragraph(bar.note, bar.note_color or theme.slate_500, size=11))
        grid.addLayout(names, index, 0)
        color = bar.color or theme.chart[3 if is_signed and bar.value < 0 else 0]
        drawn = Bar(
            theme,
            bar.value,
            full,
            color,
            bar.detail,
            is_signed=is_signed,
            first=bar.first,
            mark=bar.mark,
            has_track=largest > 0,
        )
        drawn.setToolTip(bar.detail)
        grid.addWidget(drawn, index, 1, middle)
        value = make_label(bar.text, color=theme.slate_900, size=12, bold=True)
        grid.addWidget(value, index, 2, Qt.AlignmentFlag.AlignRight | middle)
    return block
