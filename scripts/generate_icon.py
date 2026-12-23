"""Génère l'icône maître d'Iris (`assets/icon/icon.png`), la même sur les 3 OS.

Le logo Iris : 3 pétales + cœur ambre (voir `shared.ui_theme.flower_geometry`,
source unique des points de contrôle et des couleurs — aussi utilisée par
l'icône de fenêtre/barre de titre, `shared.ui_theme.icons`). Pillow ne sait
pas remplir une courbe de Bézier : chaque pétale/gorge est donc échantillonnée
en polygone via `flower_geometry.sample_curve` avant d'être dessinée.

Dessiné en haute résolution (1024px) avec un facteur de suréchantillonnage
puis réduit en LANCZOS : un simple `Image.new(1024, ...)` donnerait des bords
visiblement crénelés une fois affiché en petit (favicon 16px, icône de la
barre des tâches).

Usage :
    python scripts/generate_icon.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw  # noqa: E402

from shared.ui_theme import flower_geometry  # noqa: E402

_OUTPUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "icon" / "icon.png"
# `.ico` multi-résolution, nécessaire à l'installeur NSIS (`Icon`/`UninstallIcon`
# exigent ce format sur Windows, contrairement à PyInstaller/AppImage qui
# acceptent directement le `.png` ci-dessus) — même dessin, juste un second
# format d'export (DRY : pas de 2e script qui redessinerait l'icône).
_ICO_OUTPUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "icon" / "icon.ico"
_ICO_SIZES = ((16, 16), (32, 32), (48, 48), (256, 256))
_MASTER_SIZE_PX = 1024
_SUPERSAMPLE_FACTOR = 4
_PADDING_RATIO = 0.06


def _to_pixels(point: flower_geometry.Point, *, pad: float, scale: float) -> tuple[float, float]:
    """Convertit un point du repère `flower_geometry` (viewBox 0-100) en pixels.

    Args:
        point: Point en coordonnées de la viewBox.
        pad: Marge (en pixels) laissée sur chaque bord du canevas.
        scale: Facteur d'échelle de la viewBox vers le canevas suréchantillonné.

    Returns:
        Le point en coordonnées pixels.
    """
    x, y = point
    return (pad + x * scale, pad + y * scale)


def _petal_polygon(angle_deg: float, *, pad: float, scale: float) -> list[tuple[float, float]]:
    """Échantillonne un pétale (ou une gorge) en polygone, pivoté et mis à l'échelle.

    Args:
        angle_deg: Angle de rotation du pétale (voir `flower_geometry.PETAL_ANGLES_DEG`).
        pad: Marge (en pixels) laissée sur chaque bord du canevas.
        scale: Facteur d'échelle de la viewBox vers le canevas suréchantillonné.

    Returns:
        Les sommets du polygone, en pixels.
    """
    points = [flower_geometry.PETAL_CURVES[0][0]]
    for curve in flower_geometry.PETAL_CURVES:
        points.extend(flower_geometry.sample_curve(curve))
    rotated = (flower_geometry.rotate_point(p, angle_deg) for p in points)
    return [_to_pixels(p, pad=pad, scale=scale) for p in rotated]


def _throat_polygon(angle_deg: float, *, pad: float, scale: float) -> list[tuple[float, float]]:
    """Échantillonne la gorge ambre d'un pétale en polygone, pivotée et mise à l'échelle.

    Args:
        angle_deg: Angle de rotation (même convention que `_petal_polygon`).
        pad: Marge (en pixels) laissée sur chaque bord du canevas.
        scale: Facteur d'échelle de la viewBox vers le canevas suréchantillonné.

    Returns:
        Les sommets du polygone, en pixels.
    """
    points = [flower_geometry.THROAT_CURVES[0][0]]
    for curve in flower_geometry.THROAT_CURVES:
        points.extend(flower_geometry.sample_curve(curve))
    rotated = (flower_geometry.rotate_point(p, angle_deg) for p in points)
    return [_to_pixels(p, pad=pad, scale=scale) for p in rotated]


def _render(size_px: int) -> Image.Image:
    """Dessine l'icône à `size_px`, en coordonnées suréchantillonnées.

    Args:
        size_px: Côté du canevas carré, en pixels (déjà suréchantillonné).

    Returns:
        L'image RGBA dessinée, prête à être réduite à la taille finale.
    """
    image = Image.new("RGBA", (size_px, size_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    pad = size_px * _PADDING_RATIO
    scale = (size_px - 2 * pad) / flower_geometry.VIEWBOX_SIZE

    for angle, color in zip(
        flower_geometry.PETAL_ANGLES_DEG, flower_geometry.PETAL_COLORS, strict=True
    ):
        draw.polygon(_petal_polygon(angle, pad=pad, scale=scale), fill=color)
    for angle in flower_geometry.PETAL_ANGLES_DEG:
        draw.polygon(_throat_polygon(angle, pad=pad, scale=scale), fill=flower_geometry.CORE_COLOR)

    cx, cy = _to_pixels(flower_geometry.CENTER, pad=pad, scale=scale)
    core_radius = flower_geometry.CENTER_RADIUS * scale
    draw.ellipse(
        [cx - core_radius, cy - core_radius, cx + core_radius, cy + core_radius],
        fill=flower_geometry.CORE_COLOR,
    )
    return image


def main() -> None:
    """Génère l'icône maître et l'écrit sur disque."""
    supersampled = _render(_MASTER_SIZE_PX * _SUPERSAMPLE_FACTOR)
    final = supersampled.resize((_MASTER_SIZE_PX, _MASTER_SIZE_PX), Image.Resampling.LANCZOS)
    _OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    final.save(_OUTPUT_PATH)
    final.save(_ICO_OUTPUT_PATH, sizes=_ICO_SIZES)
    print(f"Icône écrite : {_OUTPUT_PATH}")
    print(f"Icône écrite : {_ICO_OUTPUT_PATH}")


if __name__ == "__main__":
    main()
