"""Widget QtQuick hébergeant la sidebar QML de navigation.

Charge `shared/launcher/qml/Sidebar.qml` dans un `QQuickWidget`, avec les
mêmes ponts (thème/icônes/traductions) et pour la même raison que
`AccueilQmlWidget` (`shared/launcher/qml_accueil_widget.py`) — voir ce
module pour le détail du pourquoi des ponts et de la garde `rootObject()`.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QWidget

from shared.launcher.qml_icon_bridge import IconBridge
from shared.launcher.qml_translator_bridge import TranslatorBridge
from shared.ui_theme.theme import Theme, theme_manager
from shared.ui_theme.theme_bridge import ThemeBridge

QML_DIR = Path(__file__).parent / "qml"
SIDEBAR_QML = QML_DIR / "Sidebar.qml"
SIDEBAR_WIDTH_PX = 232


class SidebarQmlWidget(QQuickWidget):
    """Héberge `Sidebar.qml`, avec le thème actif poussé en direct.

    Largeur fixe (`SIDEBAR_WIDTH_PX`, comme l'ancien widget) ; la hauteur est
    laissée au `QHBoxLayout` qui l'héberge (`HomeWindow._build_ui`), pas
    reprise du contenu QML comme `AccueilQmlWidget` : ici c'est la taille
    *extérieure* qui s'impose dans les deux sens (`SizeRootObjectToView`).
    """

    def __init__(
        self,
        sidebar_payload: dict[str, object],
        *,
        on_nav_requested: Callable[[str], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        """Charge la sidebar QML avec les données de navigation fournies.

        Args:
            sidebar_payload: Données attendues par `Sidebar.qml`
                (`navItems`, `surveillanceLabel`, `planBadgeLabel`,
                `planName`, `planDescription`, `upgradeLabel` — voir
                `HomeWindow._build_sidebar`).
            on_nav_requested: Appelé avec la clé d'écran cliquée (signal
                `navRequested` de `Sidebar.qml`).
            parent: Parent Qt optionnel.
        """
        super().__init__(parent)
        self._theme_bridge = ThemeBridge(parent=self)
        self._icon_bridge = IconBridge(parent=self)
        self._translator_bridge = TranslatorBridge(parent=self)
        self.engine().rootContext().setContextProperty("ThemeBridge", self._theme_bridge)
        self.engine().rootContext().setContextProperty("IconBridge", self._icon_bridge)
        self.engine().rootContext().setContextProperty("Tr", self._translator_bridge)
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self._apply_clear_color(theme_manager.current)
        theme_manager.theme_changed.connect(self._apply_clear_color)
        self.setFixedWidth(SIDEBAR_WIDTH_PX)
        self.setInitialProperties(sidebar_payload)
        self.setSource(QUrl.fromLocalFile(str(SIDEBAR_QML)))

        # `rootObject()` peut renvoyer `None` si le QML ne charge pas (voir
        # `AccueilQmlWidget`, même garde) même si ses stubs le déclarent non
        # optionnel.
        root: QQuickItem | None = self.rootObject()
        if root is not None and on_nav_requested is not None:
            # Signal défini dans `Sidebar.qml`, pas dans les stubs statiques
            # de `QQuickItem` : accès dynamique, via `getattr`, pour que
            # `mypy --strict` ne le rejette pas comme inexistant.
            getattr(root, "navRequested").connect(on_nav_requested)

    def _apply_clear_color(self, theme: Theme) -> None:
        """Aligne le fond de la scène QtQuick sur celui de la sidebar (`bg_card`)."""
        self.setClearColor(QColor(theme.bg_card))
