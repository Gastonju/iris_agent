"""Géométrie et couleurs du logo Iris (3 pétales + cœur ambre).

Source unique des points de contrôle, repris du prototype de Gaston
(`Claude outputs/Iris fleur animation.html`, 2026-12-17) : le SVG in-app
(`shared.ui_theme.icons`) construit son tracé `d="M... C... Z"` à partir
d'ici, et l'icône packagée (`scripts/generate_icon.py`, Pillow — qui ne
sait pas remplir une courbe de Bézier) échantillonne les mêmes courbes en
polygone via `sample_curve`. Un seul endroit à corriger si le dessin change.

Couleurs fixes (jamais celles du `Theme` actif, qui varient selon le thème
clair/sombre choisi) : le logo est une identité visuelle, pas un élément
d'interface (même règle que `shared.ui_theme.icons.build_app_icon`).
"""

from __future__ import annotations

import math

from shared.ui_theme import colors

Point = tuple[float, float]
BezierCurve = tuple[Point, Point, Point, Point]

VIEWBOX_SIZE = 100
CENTER: Point = (50.0, 57.0)
CENTER_RADIUS = 13.0

# Chaque courbe est `(départ, contrôle 1, contrôle 2, arrivée)`. Les deux
# courbes d'un même tuple se suivent (l'arrivée de l'une est le départ de
# l'autre) et forment un contour fermé une fois la 2e courbe terminée.
PETAL_CURVES: tuple[BezierCurve, BezierCurve] = (
    ((50, 57), (28, 47), (24, 17), (50, 5)),
    ((50, 5), (76, 17), (72, 47), (50, 57)),
)
THROAT_CURVES: tuple[BezierCurve, BezierCurve] = (
    ((50, 57), (43, 49), (43, 39), (50, 29)),
    ((50, 29), (57, 39), (57, 49), (50, 57)),
)
PETAL_ANGLES_DEG: tuple[float, float, float] = (0, 120, 240)
PETAL_COLORS: tuple[str, str, str] = (colors.TEAL_LIGHTER, colors.TEAL_LIGHT, colors.TEAL)
CORE_COLOR = colors.AMBER


def curves_to_svg_path(curves: tuple[BezierCurve, ...]) -> str:
    """Sérialise une suite de courbes de Bézier cubiques connectées en tracé SVG.

    Args:
        curves: Courbes à la suite (voir `PETAL_CURVES`/`THROAT_CURVES`).

    Returns:
        La valeur d'un attribut `d` SVG (`M... C... C... Z`).
    """
    start_x, start_y = curves[0][0]
    segments = "".join(
        f" C{c[1][0]} {c[1][1]} {c[2][0]} {c[2][1]} {c[3][0]} {c[3][1]}" for c in curves
    )
    return f"M{start_x} {start_y}{segments} Z"


def sample_curve(curve: BezierCurve, *, steps: int = 24) -> list[Point]:
    """Échantillonne une courbe de Bézier cubique en polygone.

    Pour un moteur de rendu sans tracé de Bézier (Pillow, dans
    `scripts/generate_icon.py`) : approxime la courbe par des segments
    droits, assez nombreux pour rester lisse une fois suréchantillonnée.

    Args:
        curve: Courbe `(départ, contrôle 1, contrôle 2, arrivée)`.
        steps: Nombre de segments. N'inclut pas le point de départ (pour
            enchaîner plusieurs courbes sans dupliquer les jointures).

    Returns:
        `steps` points le long de la courbe, départ exclu.
    """
    p0, p1, p2, p3 = curve
    points: list[Point] = []
    for step in range(1, steps + 1):
        t = step / steps
        mt = 1 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        points.append((x, y))
    return points


def rotate_point(point: Point, angle_deg: float, center: Point = CENTER) -> Point:
    """Fait pivoter un point autour de `center`.

    Args:
        point: Point à faire pivoter.
        angle_deg: Angle de rotation, en degrés, sens horaire (convention SVG).
        center: Centre de rotation.

    Returns:
        Le point pivoté.
    """
    angle = math.radians(angle_deg)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    x, y = point[0] - center[0], point[1] - center[1]
    return (x * cos_a - y * sin_a + center[0], x * sin_a + y * cos_a + center[1])
