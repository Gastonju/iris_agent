"""Pont Qt exposant le thème actif (`Theme`) aux fichiers QML.

Les composants QML de `shared/launcher/qml/` lisent leurs couleurs via le
singleton `Theme.qml`, lui-même branché sur la propriété de contexte
`ThemeBridge` posée par ce module avant de charger le QML — jamais de
couleur recopiée à la main dans un fichier `.qml` : `shared/ui_theme/theme.py`
reste l'unique source de vérité, pour les widgets Qt comme pour le QML.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal

from shared.ui_theme.theme import Theme, ThemeManager, theme_manager


def _build_color_map(theme: Theme) -> dict[str, str]:
    """Construit la carte de couleurs (clés camelCase) lue par `Theme.qml`.

    Args:
        theme: Thème actif.

    Returns:
        Les couleurs nécessaires à `Theme.qml`, indexées par clé camelCase.
    """
    return {
        "bgApp": theme.bg_app,
        "bgCard": theme.bg_card,
        "borderCard": theme.border_card,
        "divider": theme.divider,
        "trackBg": theme.track_bg,
        "slate900": theme.slate_900,
        "slate700": theme.slate_700,
        "slate600": theme.slate_600,
        "slate500": theme.slate_500,
        "slate400": theme.slate_400,
        "slate200": theme.slate_200,
        "slate100": theme.slate_100,
        "slate50": theme.slate_50,
        "teal": theme.teal,
        "tealLight": theme.teal_light,
        "tealLighter": theme.teal_lighter,
        "tealPale": theme.teal_pale,
        "tealSurface": theme.teal_surface,
        "tealSurfaceBorderStrong": theme.teal_surface_border_strong,
        "tealTintActive": theme.teal_tint_active,
        "white": theme.white,
        "amber": theme.amber,
        "amberDark": theme.amber_dark,
        "amberSurface": theme.amber_surface,
        "green": theme.green,
        "greenDark": theme.green_dark,
        "red": theme.red,
        "inactiveAccent": theme.inactive_accent,
        "inactiveTint": theme.inactive_tint,
        "inactiveIcon": theme.inactive_icon,
        "planFreeText": theme.plan_free_text,
        "planFreeBg": theme.plan_free_bg,
        "planProText": theme.plan_pro_text,
        "planProBg": theme.plan_pro_bg,
        "planPremiumText": theme.plan_premium_text,
        "planPremiumBg": theme.plan_premium_bg,
    }


class ThemeBridge(QObject):
    """Expose la palette du thème actif en propriété de contexte QML.

    Branché sur `ThemeManager.theme_changed` : `map` se met à jour et émet
    `mapChanged` dès que l'utilisateur change de thème dans les Réglages,
    pour que le QML reflète le nouveau thème sans recréer le moteur.
    """

    mapChanged = Signal()

    def __init__(
        self, manager: ThemeManager = theme_manager, parent: QObject | None = None
    ) -> None:
        """Initialise le pont sur le thème actuellement actif.

        Args:
            manager: Gestionnaire de thème à observer (`theme_manager` par défaut).
            parent: Parent Qt optionnel.
        """
        super().__init__(parent)
        self._map = _build_color_map(manager.current)
        manager.theme_changed.connect(self._on_theme_changed)

    def _on_theme_changed(self, theme: Theme) -> None:
        """Reconstruit la carte de couleurs et notifie le QML."""
        self._map = _build_color_map(theme)
        self.mapChanged.emit()

    @Property("QVariantMap", notify=mapChanged)  # type: ignore[arg-type]
    def map(self) -> dict[str, str]:
        """Couleurs du thème actif, indexées par clé camelCase."""
        return self._map
