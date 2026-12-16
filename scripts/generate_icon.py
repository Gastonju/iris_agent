"""Génère l'icône maître d'Iris (`assets/icon/icon.png`), la même sur les 3 OS.

Design "pulsation" : anneaux concentriques teal autour d'un cœur ambre — évoque
une présence ambiante, sans la connotation de surveillance d'un motif "œil"
(écarté lors du choix avec Gaston, 2026-12-16 : Focus Guard observe déjà les
fenêtres actives, un œil aurait renforcé cette lecture). Couleurs reprises de
`shared.ui_theme.colors` (source de vérité unique, jamais dupliquées en dur) :
seul `_BG` (fond du carré arrondi) n'y est pas défini tel quel — c'est `colors.SLATE_900`.

Dessiné en haute résolution (1024px) avec un facteur de suréchantillonnage
puis réduit en LANCZOS : un simple `Image.new(1024, ...)` donnerait des bords
de cercle visiblement crénelés une fois affiché en petit (favicon 16px,
icône de la barre des tâches).

Usage :
    python scripts/generate_icon.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw  # noqa: E402

from shared.ui_theme import colors  # noqa: E402

_OUTPUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "icon" / "icon.png"
# `.ico` multi-résolution, nécessaire à l'installeur NSIS (`Icon`/`UninstallIcon`
# exigent ce format sur Windows, contrairement à PyInstaller/AppImage qui
# acceptent directement le `.png` ci-dessus) — même dessin, juste un second
# format d'export (DRY : pas de 2e script qui redessinerait l'icône).
_ICO_OUTPUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "icon" / "icon.ico"
_ICO_SIZES = ((16, 16), (32, 32), (48, 48), (256, 256))
_MASTER_SIZE_PX = 1024
_SUPERSAMPLE_FACTOR = 4
_BG = colors.SLATE_900
_RING_COLORS = (colors.TEAL, colors.TEAL_LIGHT, colors.TEAL_LIGHTER)
_CORE_COLOR = colors.AMBER
_CORNER_RADIUS_RATIO = 0.22
_PADDING_RATIO = 0.06
_RING_RADIUS_RATIOS = (0.40, 0.30, 0.20)
_CORE_RADIUS_RATIO = 0.09


def _render(size_px: int) -> Image.Image:
    """Dessine l'icône à `size_px`, en coordonnées suréchantillonnées.

    Args:
        size_px: Côté du canevas carré, en pixels (déjà suréchantillonné).

    Returns:
        L'image RGBA dessinée, prête à être réduite à la taille finale.
    """
    image = Image.new("RGBA", (size_px, size_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    pad = int(size_px * _PADDING_RATIO)
    draw.rounded_rectangle(
        [pad, pad, size_px - pad, size_px - pad],
        radius=int(size_px * _CORNER_RADIUS_RATIO),
        fill=_BG,
    )
    center = size_px // 2
    for radius_ratio, color in zip(_RING_RADIUS_RATIOS, _RING_COLORS, strict=True):
        radius = int(size_px * radius_ratio)
        draw.ellipse(
            [center - radius, center - radius, center + radius, center + radius], fill=color
        )
    core_radius = int(size_px * _CORE_RADIUS_RATIO)
    draw.ellipse(
        [center - core_radius, center - core_radius, center + core_radius, center + core_radius],
        fill=_CORE_COLOR,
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
