"""Icônes SVG (style trait, inspirées de Feather) utilisées dans l'interface Iris.

Chaque icône est décrite comme une liste de formes SVG (`IconSpec`) rendues à
la demande avec la couleur voulue, puis mises en cache sous forme de
`QPixmap` pour éviter de re-parser le SVG à chaque repaint.
"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from shared.ui_theme import flower_geometry

IconShape = tuple[str, dict[str, str]]
IconSpec = list[IconShape]

DEFAULT_STROKE_WIDTH = 1.7

ICONS: dict[str, IconSpec] = {
    "focus": [
        ("circle", {"cx": "12", "cy": "12", "r": "9"}),
        ("circle", {"cx": "12", "cy": "12", "r": "4.4"}),
        ("circle", {"cx": "12", "cy": "12", "r": "1.3", "fill": "currentColor", "stroke": "none"}),
    ],
    "play": [
        ("path", {"d": "M7 4.5v15l12-7.5z", "fill": "currentColor"}),
    ],
    "writing": [
        ("path", {"d": "M12 20h9"}),
        ("path", {"d": "M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4 12.5-12.5z"}),
    ],
    "article": [
        ("path", {"d": "M3 5.5h6a3 3 0 0 1 3 3V20a2.4 2.4 0 0 0-2.4-2.4H3z"}),
        ("path", {"d": "M21 5.5h-6a3 3 0 0 0-3 3V20a2.4 2.4 0 0 1 2.4-2.4H21z"}),
    ],
    "email": [
        ("rect", {"x": "3", "y": "5", "width": "18", "height": "14", "rx": "2.4"}),
        ("path", {"d": "M3.6 6.5 12 12.7l8.4-6.2"}),
    ],
    "paperclip": [
        (
            "path",
            {
                "d": "M21.4 11.05l-9.2 9.2a6 6 0 0 1-8.5-8.5l9.2-9.2a4 4 0 0 1 5.66 5.66"
                "l-9.2 9.2a2 2 0 0 1-2.83-2.83l8.5-8.48"
            },
        ),
    ],
    "picture": [
        ("rect", {"x": "3", "y": "4.5", "width": "18", "height": "15", "rx": "2.4"}),
        ("circle", {"cx": "8.6", "cy": "9.6", "r": "1.5"}),
        ("path", {"d": "M4 17.6l4.8-4.4 3.4 3 3.6-4 4.6 4.4"}),
    ],
    "meeting": [
        ("rect", {"x": "3", "y": "4.6", "width": "18", "height": "16", "rx": "2.4"}),
        ("path", {"d": "M3 9.3h18"}),
        ("path", {"d": "M8 2.8v3.4"}),
        ("path", {"d": "M16 2.8v3.4"}),
    ],
    "tutor": [
        ("path", {"d": "M12 4 2 9l10 5 10-5-10-5z"}),
        ("path", {"d": "M6.2 11.3V16c0 1.4 2.6 3 5.8 3s5.8-1.6 5.8-3v-4.7"}),
    ],
    "call": [
        (
            "path",
            {
                "d": (
                    "M6.3 3.6c.5 0 .95.33 1.08.82l.82 3.02a1.2 1.2 0 0 1-.32 1.16L6.5 9.9"
                    "a12.5 12.5 0 0 0 5.6 5.6l1.3-1.4a1.2 1.2 0 0 1 1.16-.32l3.02.82"
                    "c.49.13.82.58.82 1.08V19a2 2 0 0 1-2.1 2A15.8 15.8 0 0 1 4 6.1 2 2 0 0 1 6 4z"
                )
            },
        ),
    ],
    "finance": [
        ("rect", {"x": "3", "y": "6", "width": "18", "height": "12.5", "rx": "2.4"}),
        ("path", {"d": "M16 10.6h5v4.2h-5a2.1 2.1 0 0 1 0-4.2z"}),
        ("path", {"d": "M3 9.2h11"}),
    ],
    "portfolio": [
        ("path", {"d": "M4 4v16h16"}),
        ("path", {"d": "M7 14.5l3.6-4.2 3 2.6L20 7"}),
    ],
    "search": [
        ("circle", {"cx": "10.5", "cy": "10.5", "r": "6.5"}),
        ("path", {"d": "M15.4 15.4L20.5 20.5"}),
    ],
    "autonomous": [
        ("rect", {"x": "5", "y": "8", "width": "14", "height": "11", "rx": "3.2"}),
        ("path", {"d": "M12 5.2v2.6"}),
        ("circle", {"cx": "12", "cy": "4", "r": "1.35"}),
        (
            "circle",
            {"cx": "9.6", "cy": "13.2", "r": "1.15", "fill": "currentColor", "stroke": "none"},
        ),
        (
            "circle",
            {"cx": "14.4", "cy": "13.2", "r": "1.15", "fill": "currentColor", "stroke": "none"},
        ),
        ("path", {"d": "M9 17h6"}),
    ],
    "gear": [
        ("circle", {"cx": "12", "cy": "12", "r": "3.2"}),
        (
            "path",
            {
                "d": (
                    "M19 12a7 7 0 0 0-.1-1.1l1.7-1.3-1.7-3-2 .8a7 7 0 0 0-1.9-1.1l-.3-2.1H9.5"
                    "l-.3 2.1a7 7 0 0 0-1.9 1.1l-2-.8-1.7 3 1.7 1.3A7 7 0 0 0 5 12c0 .4 0 .7.1 1.1"
                    "l-1.7 1.3 1.7 3 2-.8c.6.5 1.2.8 1.9 1.1l.3 2.1h3.4l.3-2.1c.7-.3 1.3-.6 1.9-1.1"
                    "l2 .8 1.7-3-1.7-1.3c.1-.4.1-.7.1-1.1z"
                )
            },
        ),
    ],
    "home": [
        ("path", {"d": "M4 11.5 12 5l8 6.5"}),
        ("path", {"d": "M6 10.5V19h12v-8.5"}),
    ],
    "todo": [
        ("rect", {"x": "3.5", "y": "3.5", "width": "17", "height": "17", "rx": "4"}),
        ("path", {"d": "M8 12.2l2.8 2.8L16.2 9.4"}),
    ],
    "chart": [
        ("path", {"d": "M5 20V11"}),
        ("path", {"d": "M12 20V5"}),
        ("path", {"d": "M19 20v-6"}),
    ],
    "grid": [
        ("rect", {"x": "4", "y": "4", "width": "7", "height": "7", "rx": "1.6"}),
        ("rect", {"x": "13", "y": "4", "width": "7", "height": "7", "rx": "1.6"}),
        ("rect", {"x": "4", "y": "13", "width": "7", "height": "7", "rx": "1.6"}),
        ("rect", {"x": "13", "y": "13", "width": "7", "height": "7", "rx": "1.6"}),
    ],
    "shield": [
        ("path", {"d": "M12 3l7 3v5c0 4.2-3 7.3-7 8-4-.7-7-3.8-7-8V6z"}),
    ],
    "screen": [
        ("rect", {"x": "3", "y": "4", "width": "18", "height": "12", "rx": "2"}),
        ("path", {"d": "M8 20h8"}),
        ("path", {"d": "M12 16v4"}),
    ],
    "window": [
        ("rect", {"x": "3", "y": "4", "width": "18", "height": "16", "rx": "2"}),
        ("path", {"d": "M3 9h18"}),
        (
            "circle",
            {"cx": "6.3", "cy": "6.5", "r": "0.6", "fill": "currentColor", "stroke": "none"},
        ),
        (
            "circle",
            {"cx": "8.3", "cy": "6.5", "r": "0.6", "fill": "currentColor", "stroke": "none"},
        ),
    ],
    "microphone": [
        ("rect", {"x": "9", "y": "2", "width": "6", "height": "11", "rx": "3"}),
        ("path", {"d": "M5 10a7 7 0 0 0 14 0"}),
        ("path", {"d": "M12 17v4"}),
        ("path", {"d": "M8 21h8"}),
    ],
    "lock": [
        ("rect", {"x": "5", "y": "11", "width": "14", "height": "9", "rx": "2"}),
        ("path", {"d": "M8 11V8a4 4 0 0 1 8 0v3"}),
    ],
    "pomodoro": [
        ("circle", {"cx": "12", "cy": "13.5", "r": "7.5"}),
        ("path", {"d": "M12 13.5V9.5"}),
        ("path", {"d": "M9.5 3h5"}),
    ],
    # Boutons de la barre de titre personnalisée (fenêtre sans bordure
    # native). Coordonnées x2 par rapport au design d'origine (viewBox
    # 0 0 12 12, trait 1.2) pour tenir dans le repère standard 0 0 24 24.
    "window_minimize": [("path", {"d": "M3 12h18"})],
    "window_maximize": [("rect", {"x": "4", "y": "4", "width": "16", "height": "16", "rx": "1"})],
    # Icône "restaurer" (fenêtre agrandie) : deux carrés superposés — seuls
    # le haut et la droite du carré arrière sont visibles, le reste étant
    # masqué par le carré avant (convention Windows du bouton de restauration).
    "window_restore": [
        ("rect", {"x": "4", "y": "7", "width": "13", "height": "13", "rx": "1"}),
        ("path", {"d": "M7 4h13v13"}),
    ],
    "window_close": [("path", {"d": "M4 4l16 16"}), ("path", {"d": "M20 4l-16 16"})],
}

_pixmap_cache: dict[tuple[str, str, int, float, float], QPixmap] = {}


def _shape_to_svg(tag: str, attrs: dict[str, str], color: str) -> str:
    """Sérialise une forme en balise SVG, en substituant ``currentColor``.

    Args:
        tag: Nom de la balise SVG (``circle``, ``path`` ou ``rect``).
        attrs: Attributs de la forme ; ``currentColor`` y est remplacé par
            la couleur demandée.
        color: Couleur hexadécimale à appliquer.

    Returns:
        La balise SVG correspondante, en chaîne de caractères.
    """
    rendered = {
        key: ("none" if value == "none" else color if value == "currentColor" else value)
        for key, value in attrs.items()
    }
    attrs_str = " ".join(f'{key}="{value}"' for key, value in rendered.items())
    return f"<{tag} {attrs_str} />"


def build_icon_svg(icon_key: str, color: str, stroke_width: float = DEFAULT_STROKE_WIDTH) -> str:
    """Construit le document SVG complet d'une icône.

    Args:
        icon_key: Clé de l'icône dans `ICONS`.
        color: Couleur du trait (et des formes pleines éventuelles).
        stroke_width: Épaisseur du trait.

    Returns:
        Le SVG complet (viewBox 0 0 24 24), prêt à être rendu.

    Raises:
        KeyError: Si `icon_key` n'est pas une icône connue.
    """
    shapes = "".join(_shape_to_svg(tag, attrs, color) for tag, attrs in ICONS[icon_key])
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="{stroke_width}" '
        'stroke-linecap="round" stroke-linejoin="round">'
        f"{shapes}</svg>"
    )


def primary_device_pixel_ratio() -> float:
    """Facteur d'échelle (DPI) de l'écran principal, `1.0` si indisponible."""
    screen = QGuiApplication.primaryScreen()
    return screen.devicePixelRatio() if screen is not None else 1.0


def _render_svg_pixmap(svg: str, size: int, device_pixel_ratio: float) -> QPixmap:
    """Rastérise un document SVG en `QPixmap` carré, à la résolution physique de l'écran.

    Rendue à la résolution physique (`devicePixelRatio`) plutôt qu'en
    pixels logiques : sans ça, Qt ré-échantillonne le pixmap à l'affichage
    sur un écran mis à l'échelle (125 %, 150 %...), ce qui rend les icônes
    floues. Le dessin se fait en pixels physiques bruts, avec un rectangle
    cible explicite passé à `render()` et `setDevicePixelRatio` posé
    seulement une fois le dessin terminé — le poser avant peindrait le
    rendu une seconde fois (en plus de l'étirement du SVG vers la taille
    du pixmap), ce qui zoomerait et recadrerait l'icône au lieu de
    simplement l'affiner.

    Args:
        svg: Document SVG complet.
        size: Taille (largeur = hauteur) du pixmap en pixels logiques.
        device_pixel_ratio: Facteur d'échelle de l'écran (voir
            `primary_device_pixel_ratio`).

    Returns:
        Le pixmap rendu, avec fond transparent.
    """
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    physical_size = max(1, round(size * device_pixel_ratio))
    pixmap = QPixmap(physical_size, physical_size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, physical_size, physical_size))
    painter.end()
    pixmap.setDevicePixelRatio(device_pixel_ratio)
    return pixmap


def icon_pixmap(
    icon_key: str, color: str, size: int, stroke_width: float = DEFAULT_STROKE_WIDTH
) -> QPixmap:
    """Rend une icône en `QPixmap` carrée, avec mise en cache.

    Args:
        icon_key: Clé de l'icône dans `ICONS`.
        color: Couleur du trait.
        size: Taille (largeur = hauteur) du pixmap en pixels logiques.
        stroke_width: Épaisseur du trait.

    Returns:
        Le pixmap rendu, avec fond transparent.
    """
    device_pixel_ratio = primary_device_pixel_ratio()
    cache_key = (icon_key, color, size, stroke_width, device_pixel_ratio)
    cached = _pixmap_cache.get(cache_key)
    if cached is not None:
        return cached

    pixmap = _render_svg_pixmap(
        build_icon_svg(icon_key, color, stroke_width), size, device_pixel_ratio
    )
    _pixmap_cache[cache_key] = pixmap
    return pixmap


_flower_pixmap_cache: dict[tuple[bool, int, float], QPixmap] = {}


def build_flower_svg(*, with_throat: bool = True) -> str:
    """Construit le SVG du logo Iris (3 pétales + cœur ambre).

    Args:
        with_throat: Ajoute la gorge ambre au centre de chaque pétale (voir
            `flower_geometry.THROAT_CURVES`) — réservé aux rendus assez
            grands pour que le détail reste lisible ; `flower_pixmap`
            l'omet par défaut aux petites tailles (icône de fenêtre, barre
            de titre), comme le prototype d'origine.

    Returns:
        Le SVG complet (viewBox carrée, voir `flower_geometry.VIEWBOX_SIZE`).
    """
    cx, cy = flower_geometry.CENTER
    petal_path = flower_geometry.curves_to_svg_path(flower_geometry.PETAL_CURVES)
    throat_path = (
        flower_geometry.curves_to_svg_path(flower_geometry.THROAT_CURVES) if with_throat else None
    )
    shapes: list[str] = []
    for angle, color in zip(
        flower_geometry.PETAL_ANGLES_DEG, flower_geometry.PETAL_COLORS, strict=True
    ):
        shapes.append(
            f'<path d="{petal_path}" fill="{color}" transform="rotate({angle} {cx} {cy})" />'
        )
        if throat_path is not None:
            shapes.append(
                f'<path d="{throat_path}" fill="{flower_geometry.CORE_COLOR}" '
                f'transform="rotate({angle} {cx} {cy})" />'
            )
    shapes.append(
        f'<circle cx="{cx}" cy="{cy}" r="{flower_geometry.CENTER_RADIUS}" '
        f'fill="{flower_geometry.CORE_COLOR}" />'
    )
    size = flower_geometry.VIEWBOX_SIZE
    body = "".join(shapes)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}">{body}</svg>'


def flower_pixmap(size: int, *, with_throat: bool = False) -> QPixmap:
    """Rend le logo Iris en `QPixmap` carré, avec mise en cache.

    Args:
        size: Taille (largeur = hauteur) du pixmap en pixels logiques.
        with_throat: Voir `build_flower_svg`.

    Returns:
        Le pixmap rendu, avec fond transparent.
    """
    device_pixel_ratio = primary_device_pixel_ratio()
    cache_key = (with_throat, size, device_pixel_ratio)
    cached = _flower_pixmap_cache.get(cache_key)
    if cached is not None:
        return cached

    pixmap = _render_svg_pixmap(build_flower_svg(with_throat=with_throat), size, device_pixel_ratio)
    _flower_pixmap_cache[cache_key] = pixmap
    return pixmap


def build_app_icon() -> QIcon:
    """Construit l'icône de l'app (le logo Iris : 3 pétales + cœur ambre).

    Partagée par toute fenêtre de haut niveau (`HomeWindow`, `OnboardingWizard`
    — DRY, déplacée ici depuis `home_window.py` quand ce 2e appelant est
    apparu) ainsi que par `AppTrayIcon` (via `window.windowIcon()`, voir
    `main.py`). Couleurs de marque fixes (`flower_geometry.PETAL_COLORS`/
    `CORE_COLOR`), jamais celles du `Theme` actif : le logo est une identité
    visuelle, pas un élément d'interface — il ne doit pas changer avec le
    thème (retour de Gaston, 2026-12-16).
    """
    return QIcon(flower_pixmap(28))
