"""Widgets PySide6 réutilisables pour l'écran d'accueil d'Iris.

Blocs de construction génériques (carte, badge, anneau de progression,
graphique en barres, interrupteur) utilisés par `home_window.py`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QHelpEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from shared.i18n import tr
from shared.module_status import ModuleStatus
from shared.ui_theme import colors, icons
from shared.ui_theme.theme import Theme

CARD_RADIUS_PX = 14
SHADOW_BLUR_RADIUS_PX = 18
SHADOW_OFFSET_Y_PX = 3
RESIZE_MARGIN_PX = 6


def style_frame(widget: QWidget, object_name: str, declarations: str) -> None:
    """Applique un style à un widget via un sélecteur d'ID, sans cascade aux enfants.

    En Qt, un style posé avec un sélecteur de type (`QFrame { ... }`) ou
    sans sélecteur s'applique à TOUS les descendants stylés — `QLabel`
    hérite de `QFrame`, et même un widget racine (fenêtre entière) propage
    un fond sans sélecteur à chacun de ses enfants. Ça fait apparaître un
    cadre ou un fond indésirable sur des widgets imbriqués qui n'ont rien
    demandé. Un sélecteur d'ID (`#nom`) ne cible que ce widget précis, quel
    que soit son type (`QWidget`, `QFrame`...).

    Args:
        widget: Le widget à styler.
        object_name: Nom d'objet utilisé comme sélecteur d'ID (peut être
            partagé par plusieurs instances du même rôle visuel).
        declarations: Déclarations CSS, sans accolades ni sélecteur.
    """
    widget.setObjectName(object_name)
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    widget.setStyleSheet(f"#{object_name} {{ {declarations} }}")


class Card(QFrame):
    """Carte à coins arrondis, avec légère ombre portée."""

    def __init__(
        self,
        *,
        bg: str = colors.BG_CARD,
        border: str = colors.BORDER_CARD,
        shadow: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        """Crée une carte vide.

        Args:
            bg: Couleur de fond (passer la couleur du thème actif — les
                valeurs par défaut sont figées sur le thème Clair).
            border: Couleur de bordure (idem).
            shadow: Si `True`, ajoute une légère ombre portée. À désactiver
                pour des cartes serrées côte à côte (ex. grille de tuiles) :
                l'ombre de deux cartes voisines se chevauche alors dans
                l'espacement et ressort comme un bord dur peu harmonieux,
                plutôt qu'une ombre douce.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        style_frame(
            self,
            "ui-card",
            f"background-color: {bg}; border: 1px solid {border};"
            f" border-radius: {CARD_RADIUS_PX}px;",
        )
        if shadow:
            effect = QGraphicsDropShadowEffect(self)
            effect.setBlurRadius(SHADOW_BLUR_RADIUS_PX)
            effect.setOffset(0, SHADOW_OFFSET_Y_PX)
            effect.setColor(QColor(15, 23, 42, 30))
            self.setGraphicsEffect(effect)


def make_label(
    text: str,
    *,
    color: str,
    size: int = 12,
    bold: bool = False,
    family: str = colors.FONT_FAMILY,
) -> QLabel:
    """Crée un `QLabel` stylé en une ligne.

    Args:
        text: Texte à afficher.
        color: Couleur du texte (hex).
        size: Taille de police en pixels.
        bold: Si `True`, utilise une police grasse (poids 600).
        family: Police à utiliser.

    Returns:
        Le label configuré.
    """
    label = QLabel(text)
    # Un titre de fenêtre peut contenir du HTML, que Qt interpréterait sinon.
    label.setTextFormat(Qt.TextFormat.PlainText)
    weight = QFont.Weight.DemiBold if bold else QFont.Weight.Normal
    font = QFont(family, -1, weight)
    font.setPixelSize(size)
    label.setFont(font)
    label.setStyleSheet(f"color: {color}; background: transparent;")
    return label


def make_paragraph(text: str, color: str, *, size: int = 13, bold: bool = False) -> QLabel:
    """Crée un texte qui passe à la ligne quand la place manque.

    Args:
        text: Texte à afficher.
        color: Couleur du texte (hex).
        size: Taille de police en pixels.
        bold: Si `True`, utilise une police grasse.
    """
    label = make_label(text, color=color, size=size, bold=bold)
    label.setWordWrap(True)
    return label


def make_rich_text(html: str, color: str, *, size: int = 13) -> QLabel:
    """Crée un texte dont les liens s'ouvrent dans le navigateur.

    Args:
        html: Texte à afficher. Ce qui vient d'ailleurs doit déjà être passé par `html.escape`.
        color: Couleur du texte hors des liens (hex).
        size: Taille de police en pixels.
    """
    label = make_paragraph("", color, size=size)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setText(html)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
    label.setOpenExternalLinks(True)
    return label


def fill_card(card: QWidget, spacing: int = 10) -> QVBoxLayout:
    """Colonne où ranger le contenu d'une carte de texte.

    Args:
        card: La carte.
        spacing: Écart entre deux éléments, en pixels.
    """
    layout = QVBoxLayout(card)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(spacing)
    return layout


def build_message_card(
    theme: Theme, title: str, text: str, button: QWidget | None = None
) -> QWidget:
    """Construit la carte qui dit pourquoi une page n'a rien à montrer.

    Args:
        theme: Thème actif.
        title: Ce qui se passe.
        text: Quoi en penser, ou quoi faire. Peut être vide.
        button: Ce que la personne peut faire tout de suite.
    """
    card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    layout = fill_card(card)
    layout.addWidget(make_label(title, color=theme.slate_900, size=16, bold=True))
    if text:
        layout.addWidget(make_paragraph(text, theme.slate_600))
    if button is not None:
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
    return card


def make_line(theme: Theme) -> QWidget:
    """Trait fin entre deux lignes d'une liste.

    Args:
        theme: Thème actif.
    """
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background-color: {theme.slate_200}; border: none;")
    return line


def make_pill(
    text: str,
    *,
    fg: str,
    bg: str,
    border: str | None = None,
    dot_color: str | None = None,
    trailing: QWidget | None = None,
    size: int = 12,
    bold: bool = True,
) -> QWidget:
    """Crée un badge en forme de pilule, avec puce de couleur optionnelle.

    Args:
        text: Texte du badge.
        fg: Couleur du texte.
        bg: Couleur de fond.
        border: Couleur de bordure optionnelle.
        dot_color: Couleur de la puce ronde affichée avant le texte, si fournie.
        trailing: Widget optionnel ajouté après le texte (ex. un interrupteur).
        size: Taille de police en pixels.
        bold: Si `True`, texte en gras.

    Returns:
        Le widget pilule assemblé.
    """
    pill = QFrame()
    layout = QHBoxLayout(pill)
    layout.setContentsMargins(11, 5, 11, 5)
    layout.setSpacing(6)
    if dot_color is not None:
        dot = QFrame()
        dot.setFixedSize(6, 6)
        dot.setStyleSheet(f"background-color: {dot_color}; border-radius: 3px;")
        layout.addWidget(dot)
    layout.addWidget(make_label(text, color=fg, size=size, bold=bold))
    if trailing is not None:
        layout.addWidget(trailing)
    border_rule = f"border: 1px solid {border};" if border else "border: none;"
    # Qt dessine des coins carrés dès que l'arrondi dépasse la moitié de la hauteur.
    radius = pill.sizeHint().height() // 2
    style_frame(
        pill, "ui-pill", f"background-color: {bg}; border-radius: {radius}px; {border_rule}"
    )
    pill.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    return pill


def make_icon_badge(
    icon_key: str, *, accent: str, tint: str, box_size: int = 44, icon_size: int = 24
) -> QLabel:
    """Crée un badge carré arrondi contenant une icône centrée.

    Args:
        icon_key: Clé de l'icône dans `shared.ui_theme.icons.ICONS`.
        accent: Couleur du trait de l'icône.
        tint: Couleur de fond du badge.
        box_size: Taille (largeur = hauteur) du badge en pixels.
        icon_size: Taille de l'icône rendue à l'intérieur.

    Returns:
        Le label contenant le badge.
    """
    badge = QLabel()
    badge.setFixedSize(box_size, box_size)
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    radius = box_size * 0.26
    badge.setStyleSheet(f"background-color: {tint}; border-radius: {radius:.0f}px;")
    badge.setPixmap(icons.icon_pixmap(icon_key, accent, icon_size))
    return badge


def make_button(text: str, *, bg: str, fg: str, border: str | None = None) -> QPushButton:
    """Crée un bouton stylé cohérent avec le design.

    Args:
        text: Libellé du bouton.
        bg: Couleur de fond.
        fg: Couleur du texte.
        border: Couleur de bordure optionnelle.

    Returns:
        Le bouton configuré.
    """
    button = QPushButton(text)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    border_rule = f"border: 1px solid {border};" if border else "border: none;"
    hover_bg = QColor(bg).darker(108).name()
    # border-radius répété dans chaque état (:hover/:pressed) : une règle
    # de pseudo-état qui ne répète pas une propriété déjà posée dans la
    # règle de base n'est pas garantie de la conserver partout (vu plus
    # tôt avec des coins qui redevenaient carrés) — ceinture et bretelles.
    button.setStyleSheet(
        f"QPushButton {{"
        f"background-color: {bg}; color: {fg}; {border_rule}"
        f"font-size: 12px; font-weight: 600; padding: 7px 15px; border-radius: 9px;"
        f"}}"
        f"QPushButton:hover {{ background-color: {hover_bg}; border-radius: 9px; {border_rule} }}"
        f"QPushButton:pressed {{ background-color: {hover_bg}; border-radius: 9px; {border_rule} }}"
    )
    return button


def make_chip(theme: Theme, text: str, is_chosen: bool) -> QPushButton:
    """Crée un choix à cocher, coloré quand il est pris.

    Args:
        theme: Thème actif.
        text: Libellé.
        is_chosen: Vrai s'il est coché.
    """
    chip = make_button(
        text,
        bg=theme.teal if is_chosen else theme.bg_card,
        fg=theme.white if is_chosen else theme.slate_600,
        border=theme.teal if is_chosen else theme.slate_200,
    )
    chip.setCheckable(True)
    chip.setChecked(is_chosen)
    return chip


def make_choice_button(
    theme: Theme, choices: Mapping[str, str], chosen: str, on_choose: Callable[[str], None]
) -> QPushButton:
    """Crée un bouton qui montre le choix fait, et déroule les autres.

    Args:
        theme: Thème actif.
        choices: Texte de chaque choix, déjà traduit.
        chosen: Le choix fait.
        on_choose: Appelé avec le nouveau choix. Le bouton le montre déjà.
    """
    button = make_button("", bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
    menu = QMenu(button)
    menu.setStyleSheet(
        f"QMenu {{ background: {theme.bg_card}; color: {theme.slate_900};"
        f" border: 1px solid {theme.slate_200}; padding: 6px; font-size: 13px; }}"
        "QMenu::item { padding: 7px 14px; border-radius: 8px; }"
        f"QMenu::item:selected {{ background: {theme.slate_100}; }}"
    )

    def show(choice: str) -> None:
        button.setText(f"{choices[choice]}  ▾")

    def choose(choice: str) -> None:
        show(choice)
        on_choose(choice)

    for choice, text in choices.items():
        action = menu.addAction(text)
        action.triggered.connect(lambda _checked=False, choice=choice: choose(choice))
    button.clicked.connect(lambda: menu.popup(button.mapToGlobal(button.rect().bottomLeft())))
    show(chosen)
    return button


def scrollbar_style(theme: Theme) -> str:
    """Barre de défilement fine et arrondie, à ajouter au style de ce qui défile.

    Args:
        theme: Thème actif.
    """
    return (
        "QScrollBar:vertical { background: transparent; width: 8px; margin: 4px 2px 4px 0px; }"
        f"QScrollBar::handle:vertical {{ background-color: {theme.scrollbar_thumb};"
        " border-radius: 4px; min-height: 24px; }"
        f"QScrollBar::handle:vertical:hover {{ background-color: {theme.scrollbar_thumb_hover}; }}"
        "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical"
        " { height: 0px; background: none; border: none; }"
        "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }"
    )


def scroll_to(widget: QWidget) -> None:
    """Fait défiler la page jusqu'à un élément, peut-être hors de l'écran.

    Args:
        widget: L'élément à montrer.
    """
    area = scroll_area_of(widget)
    if area is not None:
        finish_layout(widget)
        area.ensureWidgetVisible(widget)


def finish_layout(widget: QWidget) -> None:
    """Donne tout de suite sa hauteur à la page d'un élément qui vient d'apparaître ou de grandir.

    Qt remonte sinon d'un étage par tour de boucle : d'ici là, la page ne peut pas défiler plus
    loin que son ancienne hauteur.

    Args:
        widget: L'élément, déjà rangé dans sa page.
    """
    part: QWidget | None = widget
    while part is not None and not isinstance(part, QScrollArea):
        if (layout := part.layout()) is not None:
            layout.activate()
        part = part.parentWidget()
    # La page a prévenu ce qui la fait défiler.
    QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)


def scroll_area_of(widget: QWidget) -> QScrollArea | None:
    """La page qui défile et contient cet élément, `None` s'il n'est dans aucune.

    Args:
        widget: L'élément.
    """
    area = widget.parentWidget()
    while area is not None and not isinstance(area, QScrollArea):
        area = area.parentWidget()
    return area


def swap_widget(layout: QLayout, old: QWidget, new: QWidget) -> QWidget:
    """Met un élément à la place d'un autre, qui est détruit.

    Args:
        layout: Où ils sont rangés.
        old: L'élément à retirer.
        new: Celui qui prend sa place.

    Returns:
        Le nouvel élément.
    """
    focused = old.focusWidget()
    if focused is not None:
        # Sinon Qt passe au bouton suivant, et fait défiler la page jusqu'à lui.
        focused.clearFocus()
    layout.replaceWidget(old, new)
    if new.parentWidget() is not None:
        # Qt ne l'afficherait qu'au tour suivant : la page, vide entre-temps, remonterait tout en
        # haut à chaque clic. Sans parent, il s'ouvrirait comme une fenêtre à part.
        new.show()
    # `replaceWidget` ne détruit pas l'ancien, qui resterait affiché par-dessus.
    old.hide()
    old.deleteLater()
    return new


def make_text_field(theme: Theme, max_chars: int) -> QLineEdit:
    """Crée un champ de texte d'une ligne.

    Args:
        theme: Thème actif.
        max_chars: Longueur la plus grande.
    """
    field = QLineEdit()
    field.setMaxLength(max_chars)
    field.setStyleSheet(
        f"QLineEdit {{ background-color: {theme.slate_50}; color: {theme.slate_900};"
        f" border: 1px solid {theme.slate_200}; border-radius: 9px; padding: 8px 12px;"
        " font-size: 13px; }"
        f"QLineEdit:focus {{ border: 1px solid {theme.teal}; }}"
    )
    return field


def build_page_header(
    theme: Theme, title: str, subtitle: str, *, trailing: QWidget | None = None
) -> QWidget:
    """Construit l'en-tête d'une page (titre + sous-titre, action optionnelle à droite).

    Motif réutilisé par chaque écran navigable (Accueil excepté, qui garde
    sa propre barre de salutation) : Réglages, Modules, Bilan, Consentements.

    Args:
        theme: Thème actif.
        title: Titre de la page.
        subtitle: Sous-titre descriptif.
        trailing: Widget optionnel aligné à droite (ex. onglets, bouton).

    Returns:
        L'en-tête assemblé.
    """
    wrapper = QWidget()
    row = QHBoxLayout(wrapper)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(16)

    text_block = QVBoxLayout()
    text_block.setSpacing(4)
    text_block.addWidget(make_label(title, color=theme.slate_900, size=24, bold=True))
    subtitle_label = make_label(subtitle, color=theme.slate_500, size=13)
    subtitle_label.setWordWrap(True)
    text_block.addWidget(subtitle_label)
    row.addLayout(text_block, 1)

    if trailing is not None:
        row.addWidget(trailing, 0, Qt.AlignmentFlag.AlignTop)
    return wrapper


def make_status_pill(theme: Theme, status: ModuleStatus) -> QWidget:
    """Badge « Actif », « En pause »… d'un module.

    Args:
        theme: Thème actif.
        status: Ce que fait le module en ce moment.
    """
    if status is ModuleStatus.RUNNING:
        return make_pill(
            tr("Actif"),
            fg=theme.green_dark,
            bg=theme.green_surface,
            border=theme.green_surface_border,
            size=11,
        )
    if status is ModuleStatus.UNAVAILABLE:
        return make_pill(tr("Indisponible"), fg=theme.amber_dark, bg=theme.amber_badge_bg, size=11)
    text = tr("Démarrage…") if status is ModuleStatus.STARTING else tr("En pause")
    return make_pill(text, fg=theme.slate_500, bg=theme.slate_100, size=11)


def build_module_breadcrumb(theme: Theme, name: str, on_back: Callable[[], None]) -> QWidget:
    """Fil d'Ariane « Modules / nom » de la page de réglages d'un module.

    Args:
        theme: Thème actif.
        name: Nom du module.
        on_back: Appelé au clic sur « Modules ».
    """
    wrapper = QWidget()
    row = QHBoxLayout(wrapper)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    link = QPushButton(tr("Modules"))
    link.setCursor(Qt.CursorShape.PointingHandCursor)
    link.setStyleSheet(
        "QPushButton { border: none; background: transparent;"
        f" color: {theme.slate_500}; font-size: 11px; font-weight: 600; }}"
    )
    link.clicked.connect(lambda: on_back())
    row.addWidget(link)
    row.addWidget(make_label("/", color=theme.slate_300, size=11))
    row.addWidget(make_label(name, color=theme.slate_700, size=11, bold=True))
    row.addStretch(1)
    return wrapper


def build_module_header(
    theme: Theme,
    *,
    icon_key: str,
    name: str,
    status: ModuleStatus,
    toggle: QWidget,
) -> QWidget:
    """En-tête de la page de réglages d'un module : icône, nom, état, interrupteur.

    Args:
        theme: Thème actif.
        icon_key: Icône du module.
        name: Nom du module.
        status: Ce que fait le module en ce moment.
        toggle: Interrupteur « Module activé ».
    """
    card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    layout = QHBoxLayout(card)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(14)
    layout.addWidget(
        make_icon_badge(
            icon_key, accent=theme.teal, tint=theme.teal_tint_active, box_size=48, icon_size=24
        )
    )
    text_block = QVBoxLayout()
    text_block.setSpacing(3)
    title_row = QHBoxLayout()
    title_row.setSpacing(8)
    title_row.addWidget(make_label(name, color=theme.slate_900, size=18, bold=True))
    title_row.addWidget(make_status_pill(theme, status))
    title_row.addStretch(1)
    text_block.addLayout(title_row)
    text_block.addWidget(
        make_label(
            tr("Réglages du module. Les changements sont enregistrés automatiquement."),
            color=theme.slate_500,
            size=12,
        )
    )
    layout.addLayout(text_block, 1)
    control_block = QVBoxLayout()
    control_block.setSpacing(4)
    right = Qt.AlignmentFlag.AlignRight
    control_block.addWidget(
        make_label(tr("Module activé"), color=theme.slate_400, size=10, bold=True), 0, right
    )
    control_block.addWidget(toggle, 0, right)
    layout.addLayout(control_block)
    return card


def build_settings_row(theme: Theme, title: str, description: str, control: QWidget) -> QWidget:
    """Construit une ligne de réglage (titre + description à gauche, contrôle à droite).

    Args:
        theme: Thème actif.
        title: Titre du réglage.
        description: Description courte sous le titre (vide : titre seul).
        control: Widget de contrôle (interrupteur, bouton...) aligné à droite.

    Returns:
        La ligne assemblée (sans bordure ni fond — à placer dans une
        `build_settings_section`, qui fournit la carte et les séparateurs).
    """
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 14, 0, 14)
    layout.setSpacing(16)

    text_block = QVBoxLayout()
    text_block.setSpacing(2)
    text_block.addWidget(make_label(title, color=theme.slate_900, size=13, bold=True))
    if description:
        description_label = make_label(description, color=theme.slate_500, size=12)
        description_label.setWordWrap(True)
        text_block.addWidget(description_label)
    layout.addLayout(text_block, 1)

    layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


def build_settings_section(theme: Theme, label: str | None, rows: list[QWidget]) -> QWidget:
    """Construit une section de réglages : libellé en majuscules + carte à lignes séparées.

    Args:
        theme: Thème actif.
        label: Libellé de section (ex. "Général"). `None` pour omettre le
            libellé (carte autonome, sans catégorie nommée).
        rows: Lignes à empiler (généralement issues de `build_settings_row`),
            séparées par un fin trait de division.

    Returns:
        La section assemblée.
    """
    container = QWidget()
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    if label is not None:
        layout.addWidget(make_label(label.upper(), color=theme.slate_400, size=11, bold=True))

    card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    card_layout = QVBoxLayout(card)
    card_layout.setContentsMargins(18, 2, 18, 2)
    card_layout.setSpacing(0)
    for index, row in enumerate(rows):
        if index > 0:
            divider = QFrame()
            divider.setFixedHeight(1)
            divider.setStyleSheet(f"background-color: {theme.divider};")
            card_layout.addWidget(divider)
        card_layout.addWidget(row)
    layout.addWidget(card)
    return container


class ToggleSwitch(QWidget):
    """Interrupteur à bascule (pilule + poignée), cliquable."""

    toggled = Signal(bool)

    def __init__(
        self,
        checked: bool = False,
        *,
        on_color: str = colors.TEAL,
        off_color: str = colors.SLATE_200,
        knob_color: str = colors.WHITE,
        width: int = 36,
        height: int = 21,
        parent: QWidget | None = None,
    ) -> None:
        """Crée un interrupteur.

        Args:
            checked: État initial (activé ou non).
            on_color: Couleur de la piste à l'état activé.
            off_color: Couleur de la piste à l'état désactivé.
            knob_color: Couleur de la poignée.
            width: Largeur totale en pixels.
            height: Hauteur totale en pixels.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self._checked = checked
        self._on_color = on_color
        self._off_color = off_color
        self._knob_color = knob_color
        self.setFixedSize(width, height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def isChecked(self) -> bool:  # noqa: N802 - convention Qt (cf. QAbstractButton)
        """Retourne l'état courant de l'interrupteur."""
        return self._checked

    def setChecked(self, checked: bool) -> None:  # noqa: N802 - convention Qt
        """Définit l'état de l'interrupteur et redessine.

        Args:
            checked: Nouvel état.
        """
        if checked == self._checked:
            return
        self._checked = checked
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Bascule l'état au clic et émet `toggled`."""
        self._checked = not self._checked
        self.update()
        self.toggled.emit(self._checked)
        super().mousePressEvent(event)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine la piste puis la poignée."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track_color = QColor(self._on_color if self._checked else self._off_color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track_color)
        painter.drawRoundedRect(self.rect(), self.height() / 2, self.height() / 2)

        knob_diameter = self.height() - 5
        knob_x = self.width() - knob_diameter - 2.5 if self._checked else 2.5
        painter.setBrush(QColor(self._knob_color))
        painter.drawEllipse(QRectF(knob_x, 2.5, knob_diameter, knob_diameter))
        painter.end()


class FocusRing(QWidget):
    """Anneau de progression circulaire (type "donut") avec pourcentage au centre."""

    def __init__(
        self,
        percent: int,
        *,
        label: str = "concentré",
        diameter: int = 150,
        track_color: str = colors.TRACK_BG,
        progress_color: str = colors.TEAL,
        value_color: str = colors.SLATE_900,
        label_color: str = colors.SLATE_400,
        parent: QWidget | None = None,
    ) -> None:
        """Crée l'anneau.

        Args:
            percent: Valeur affichée (0 à 100).
            label: Légende sous le pourcentage.
            diameter: Diamètre du widget en pixels.
            track_color: Couleur de la piste de fond.
            progress_color: Couleur de l'arc de progression.
            value_color: Couleur du pourcentage central.
            label_color: Couleur de la légende.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self._percent = max(0, min(100, percent))
        self._label = label
        self._track_color = track_color
        self._progress_color = progress_color
        self._value_color = value_color
        self._label_color = label_color
        self.setFixedSize(diameter, diameter)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine la piste, l'arc de progression puis les textes centraux."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        stroke_width = self.width() * 0.087
        margin = stroke_width / 2 + 2
        rect = QRectF(margin, margin, self.width() - 2 * margin, self.height() - 2 * margin)

        track_pen = QPen(QColor(self._track_color), stroke_width)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.drawArc(rect, 0, 360 * 16)

        progress_pen = QPen(QColor(self._progress_color), stroke_width)
        progress_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(progress_pen)
        span = -int(self._percent / 100 * 360 * 16)
        painter.drawArc(rect, 90 * 16, span)

        painter.setPen(QColor(self._value_color))
        percent_font = QFont(colors.FONT_FAMILY, -1, QFont.Weight.Bold)
        percent_font.setPixelSize(int(self.width() * 0.2))
        painter.setFont(percent_font)
        text_rect = QRectF(0, self.height() * 0.32, self.width(), self.height() * 0.28)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, f"{self._percent}%")

        painter.setPen(QColor(self._label_color))
        label_font = QFont(colors.FONT_FAMILY)
        label_font.setPixelSize(int(self.width() * 0.08))
        painter.setFont(label_font)
        label_rect = QRectF(0, self.height() * 0.58, self.width(), self.height() * 0.2)
        painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, self._label)
        painter.end()


class HourlyBars(QWidget):
    """Graphique en barres verticales (ex. concentration par heure)."""

    def __init__(
        self,
        values: list[tuple[float, str]],
        *,
        tooltips: list[str] | None = None,
        height: int = 96,
        gap: float = 8.0,
        parent: QWidget | None = None,
    ) -> None:
        """Crée le graphique.

        Args:
            values: Liste de `(valeur relative 0..1, couleur hex)`, une par barre.
            tooltips: Texte affiché au survol de chaque barre (même ordre/
                longueur que `values`), ou `None` pour aucune info-bulle.
            height: Hauteur du widget en pixels.
            gap: Écart entre deux barres, en pixels.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self._values = values
        self._tooltips = tooltips
        self._gap = gap
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine chaque barre proportionnellement à sa valeur."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        bar_count = len(self._values)
        if bar_count == 0:
            painter.end()
            return

        bar_width = self._bar_width(bar_count)
        radius = min(4.0, bar_width / 2)

        for index, (value, color) in enumerate(self._values):
            bar_height = max(2.0, self.height() * max(0.0, min(1.0, value)))
            x = index * (bar_width + self._gap)
            y = self.height() - bar_height
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(QRectF(x, y, bar_width, bar_height), radius, radius)
        painter.end()

    def _bar_width(self, bar_count: int) -> float:
        total_gap = self._gap * (bar_count - 1)
        return (self.width() - total_gap) / bar_count

    def _bar_index_at(self, x: float) -> int | None:
        """Index de la barre sous `x` (coordonnées widget), ou `None` si dans un interstice."""
        bar_count = len(self._values)
        if bar_count == 0:
            return None
        bar_width = self._bar_width(bar_count)
        index, x_in_bar = divmod(x, bar_width + self._gap)
        if not (0 <= x_in_bar <= bar_width):
            return None
        if not (0 <= index < bar_count):
            return None
        return int(index)

    def event(self, event: QEvent) -> bool:
        """Affiche l'info-bulle de la barre survolée (durée exacte, voir `_tooltips`)."""
        if isinstance(event, QHelpEvent) and event.type() == QEvent.Type.ToolTip:
            index = self._bar_index_at(event.pos().x())
            if self._tooltips is not None and index is not None and index < len(self._tooltips):
                QToolTip.showText(event.globalPos(), self._tooltips[index], self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)


class TimelineBar(QWidget):
    """Barre de chronologie horizontale (segments contigus, ex. répartition d'une journée).

    Les segments sont dessinés en rectangles adjacents, puis l'ensemble est
    découpé (`setClipPath`) par un rectangle à coins arrondis : plus simple
    et plus fiable qu'arrondir chaque segment individuellement (seuls les
    deux segments aux extrémités auraient de toute façon des coins visibles).
    """

    def __init__(
        self, segments: list[tuple[float, str]], *, height: int = 32, parent: QWidget | None = None
    ) -> None:
        """Crée la barre.

        Args:
            segments: Liste de `(fraction 0..1, couleur hex)`, dans l'ordre
                d'affichage de gauche à droite. Les fractions devraient
                sommer à 1.0 pour couvrir toute la largeur.
            height: Hauteur du widget en pixels.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self._segments = segments
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine les segments adjacents, découpés par un contour arrondi."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        radius = self.height() / 2
        clip_path = QPainterPath()
        clip_path.addRoundedRect(QRectF(0, 0, self.width(), self.height()), radius, radius)
        painter.setClipPath(clip_path)

        x = 0.0
        for fraction, color in self._segments:
            segment_width = self.width() * max(0.0, fraction)
            painter.setBrush(QColor(color))
            painter.drawRect(QRectF(x, 0, segment_width + 1, self.height()))
            x += segment_width
        painter.end()


class LabeledProgress(QWidget):
    """Ligne "libellé + valeur" au-dessus d'une barre de progression fine."""

    def __init__(
        self,
        label: str,
        value_text: str,
        fraction: float,
        *,
        bar_color: str,
        label_color: str = colors.SLATE_700,
        value_color: str = colors.SLATE_500,
        track_color: str = colors.TRACK_BG,
        parent: QWidget | None = None,
    ) -> None:
        """Crée la ligne de progression.

        Args:
            label: Libellé affiché à gauche (ex. nom de l'application).
            value_text: Valeur affichée à droite (ex. durée).
            fraction: Remplissage de la barre, de 0.0 à 1.0.
            bar_color: Couleur de la portion remplie.
            label_color: Couleur du libellé.
            value_color: Couleur de la valeur.
            track_color: Couleur de fond de la piste.
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        fraction = max(0.0, min(1.0, fraction))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        header = QHBoxLayout()
        header.addWidget(make_label(label, color=label_color, size=13))
        header.addStretch(1)
        header.addWidget(make_label(value_text, color=value_color, size=12))
        layout.addLayout(header)

        track = QFrame()
        track.setFixedHeight(6)
        style_frame(track, "ui-track", f"background-color: {track_color}; border-radius: 3px;")
        track_layout = QHBoxLayout(track)
        track_layout.setContentsMargins(0, 0, 0, 0)
        track_layout.setSpacing(0)

        filled = QFrame()
        filled.setStyleSheet(f"background-color: {bar_color}; border-radius: 3px;")
        remainder = QFrame()
        remainder.setStyleSheet("background: transparent;")
        track_layout.addWidget(filled, max(1, round(fraction * 1000)))
        if fraction < 1.0:
            track_layout.addWidget(remainder, max(1, round((1 - fraction) * 1000)))

        layout.addWidget(track)


def _resize_edges_at(pos: QPointF, width: int, height: int, margin: int) -> Qt.Edge:
    """Détermine les bords de redimensionnement concernés par une position.

    Args:
        pos: Position du curseur dans le widget.
        width: Largeur du widget.
        height: Hauteur du widget.
        margin: Épaisseur de la zone sensible, en pixels.

    Returns:
        La combinaison de `Qt.Edge` concernée (vide si `pos` est à l'intérieur).
    """
    edges = Qt.Edge(0)
    if pos.x() <= margin:
        edges |= Qt.Edge.LeftEdge
    elif pos.x() >= width - margin:
        edges |= Qt.Edge.RightEdge
    if pos.y() <= margin:
        edges |= Qt.Edge.TopEdge
    elif pos.y() >= height - margin:
        edges |= Qt.Edge.BottomEdge
    return edges


_DIAGONAL_TOP_LEFT = Qt.Edge.LeftEdge | Qt.Edge.TopEdge
_DIAGONAL_BOTTOM_RIGHT = Qt.Edge.RightEdge | Qt.Edge.BottomEdge
_DIAGONAL_TOP_RIGHT = Qt.Edge.RightEdge | Qt.Edge.TopEdge
_DIAGONAL_BOTTOM_LEFT = Qt.Edge.LeftEdge | Qt.Edge.BottomEdge


def _cursor_for_edges(edges: Qt.Edge) -> Qt.CursorShape:
    """Choisit la forme de curseur correspondant aux bords survolés."""
    if edges == _DIAGONAL_TOP_LEFT or edges == _DIAGONAL_BOTTOM_RIGHT:
        return Qt.CursorShape.SizeFDiagCursor
    if edges == _DIAGONAL_TOP_RIGHT or edges == _DIAGONAL_BOTTOM_LEFT:
        return Qt.CursorShape.SizeBDiagCursor
    if edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge):
        return Qt.CursorShape.SizeHorCursor
    if edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge):
        return Qt.CursorShape.SizeVerCursor
    return Qt.CursorShape.ArrowCursor


class FramelessWindowBody(QWidget):
    """Widget central d'une fenêtre sans bordure native (`FramelessWindowHint`).

    Réserve une fine marge tout autour (`RESIZE_MARGIN_PX`), invisible
    (même couleur que le contenu — retour de Gaston, 2026-12-16 : une
    bordure visible y faisait tache), qui sert de zone de
    redimensionnement : `QWindow.startSystemResize()` délègue le
    redimensionnement à l'OS, sans code Win32 spécifique ni calcul manuel
    de delta. Le vrai contenu se place dans `content_layout`.
    """

    def __init__(self, *, bg: str, border: str, parent: QWidget | None = None) -> None:
        """Crée le corps de fenêtre.

        Args:
            bg: Couleur de fond du contenu.
            border: Couleur de la marge de redimensionnement (généralement
                la même que `bg`, pour qu'elle reste invisible).
            parent: Widget parent, le cas échéant.
        """
        super().__init__(parent)
        self.setMouseTracking(True)
        # `style_frame` (sélecteur d'ID), jamais un fond posé sans sélecteur :
        # `self` est l'ancêtre de TOUTE l'application (central widget), un
        # fond sans sélecteur d'ID s'infiltrerait dans chaque descendant
        # stylé (même logique que le bug de cascade déjà rencontré avec
        # `QLabel`/`QFrame`, mais ici au niveau racine de toute la fenêtre).
        style_frame(self, "ui-frameless-body", f"background-color: {border};")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(
            RESIZE_MARGIN_PX, RESIZE_MARGIN_PX, RESIZE_MARGIN_PX, RESIZE_MARGIN_PX
        )
        outer.setSpacing(0)

        inner = QWidget()
        style_frame(inner, "ui-frameless-body-content", f"background-color: {bg};")
        # Sans curseur à lui, tout le contenu prendrait celui du bord, qui y resterait.
        inner.setCursor(Qt.CursorShape.ArrowCursor)
        self.content_layout = QVBoxLayout(inner)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(0)
        outer.addWidget(inner)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Démarre un redimensionnement système si le clic est sur un bord."""
        window = self.window()
        if event.button() == Qt.MouseButton.LeftButton and window is not None:
            if not window.isMaximized():
                edges = _resize_edges_at(
                    event.position(), self.width(), self.height(), RESIZE_MARGIN_PX
                )
                handle = window.windowHandle()
                if edges != Qt.Edge(0) and handle is not None:
                    handle.startSystemResize(edges)
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Met à jour le curseur selon la proximité d'un bord."""
        if event.buttons() == Qt.MouseButton.NoButton:
            edges = _resize_edges_at(
                event.position(), self.width(), self.height(), RESIZE_MARGIN_PX
            )
            self.setCursor(_cursor_for_edges(edges))
        super().mouseMoveEvent(event)
