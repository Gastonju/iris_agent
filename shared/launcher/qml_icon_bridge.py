"""Pont Qt exposant les icônes SVG d'Iris aux fichiers QML.

`Icon.qml` lit ses icônes via `IconBridge.dataUri(name, color)` — jamais de
table de tracés SVG recopiée à la main dans un fichier `.qml` :
`shared/ui_theme/icons.py::ICONS` reste l'unique source de vérité, pour les
widgets Qt (`icon_pixmap()`) comme pour le QML.
"""

from __future__ import annotations

import base64

from PySide6.QtCore import QObject, Slot

from shared.ui_theme.icons import build_flower_svg, build_icon_svg


class IconBridge(QObject):
    """Rend une icône de `shared.ui_theme.icons.ICONS` en URI de données SVG."""

    @Slot(str, str, result=str)
    def dataUri(self, icon_key: str, color: str) -> str:  # noqa: N802 - nom lu par QML
        """Construit l'URI de données (`data:image/svg+xml;base64,...`) d'une icône.

        Args:
            icon_key: Clé de l'icône dans `ICONS`.
            color: Couleur du trait, au format hexadécimal (ex. `"#0F766E"`).

        Returns:
            L'URI de données prête à être passée à une `Image` QML, ou une
            chaîne vide si `icon_key` est inconnue (icône manquante plutôt
            que crash QML).
        """
        try:
            svg = build_icon_svg(icon_key, color)
        except KeyError:
            return ""
        encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
        return f"data:image/svg+xml;base64,{encoded}"

    @Slot(result=str)
    def flowerDataUri(self) -> str:  # noqa: N802 - nom lu par QML
        """Construit l'URI de données du logo Iris (3 pétales + cœur ambre).

        Couleurs de marque fixes (`build_flower_svg`), jamais celles du
        thème actif — le logo est une identité visuelle, pas un élément
        d'interface (retour de Gaston, 2026-12-16, voir `icons.build_app_icon`).
        `with_throat=False` : même choix que `icons.flower_pixmap` par
        défaut, réservé aux petits rendus (badge de barre de titre).

        Returns:
            L'URI de données prête à être passée à une `Image` QML.
        """
        svg = build_flower_svg(with_throat=False)
        encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
        return f"data:image/svg+xml;base64,{encoded}"
