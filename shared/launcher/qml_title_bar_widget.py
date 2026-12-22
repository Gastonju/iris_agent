"""Widget QtQuick hébergeant la barre de titre QML de `HomeWindow`.

Charge `shared/launcher/qml/TitleBar.qml` dans un `QQuickWidget`, avec les
mêmes ponts (thème/icônes) et pour la même raison que `AccueilQmlWidget`
(`shared/launcher/qml_accueil_widget.py`) — voir ce module pour le détail du
pourquoi des ponts et de la garde `rootObject()`.

`HomeWindow` passe en `FramelessWindowHint` : ni QML ni ce widget n'ont accès
à cette fenêtre top-level pour démarrer un déplacement/agrandissement
système — seul Python le peut (`QWindow.startSystemMove()`). Ce widget
s'expose donc lui-même comme pont `WindowBridge` à son propre moteur QML
(même principe que `shared/launcher/onboarding_wizard.py::_OnboardingWindowBridge`,
déjà utilisé pour le glissé-déplacer de la présentation de premier lancement).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Slot
from PySide6.QtGui import QColor, QShowEvent
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QWidget

from shared.launcher.qml_icon_bridge import IconBridge
from shared.ui_theme.theme import Theme, theme_manager
from shared.ui_theme.theme_bridge import ThemeBridge

QML_DIR = Path(__file__).parent / "qml"
TITLE_BAR_QML = QML_DIR / "TitleBar.qml"
TITLE_BAR_HEIGHT_PX = 42


class TitleBarQmlWidget(QQuickWidget):
    """Héberge `TitleBar.qml`, avec le thème actif poussé en direct.

    Hauteur fixe (`TITLE_BAR_HEIGHT_PX`, comme l'ancien widget) ; la largeur
    est laissée au `QVBoxLayout` qui l'héberge (`HomeWindow._build_ui`) — ici
    c'est l'inverse de la sidebar (largeur fixe, hauteur laissée au layout).
    """

    def __init__(
        self,
        title: str,
        subtitle: str,
        *,
        parent: QWidget | None = None,
    ) -> None:
        """Charge la barre de titre QML.

        Args:
            title: Nom affiché en gras (ex. `"Iris"`).
            subtitle: Sous-titre affiché à côté du nom.
            parent: Parent Qt optionnel.
        """
        super().__init__(parent)
        self._theme_bridge = ThemeBridge(parent=self)
        self._icon_bridge = IconBridge(parent=self)
        self.engine().rootContext().setContextProperty("ThemeBridge", self._theme_bridge)
        self.engine().rootContext().setContextProperty("IconBridge", self._icon_bridge)
        self.engine().rootContext().setContextProperty("WindowBridge", self)
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self._apply_clear_color(theme_manager.current)
        theme_manager.theme_changed.connect(self._apply_clear_color)
        self.setFixedHeight(TITLE_BAR_HEIGHT_PX)
        self.setInitialProperties({"titleText": title, "subtitleText": subtitle})
        self.setSource(QUrl.fromLocalFile(str(TITLE_BAR_QML)))

    def _apply_clear_color(self, theme: Theme) -> None:
        """Aligne le fond de la scène QtQuick sur celui de la barre (`bg_card`)."""
        self.setClearColor(QColor(theme.bg_card))

    def sync_maximize_icon(self) -> None:
        """Aligne l'icône du bouton central sur l'état réel de la fenêtre.

        Carré simple quand la fenêtre peut être agrandie, carrés superposés
        ("restaurer") quand elle est déjà agrandie — sinon l'icône reste
        figée et ne reflète plus ce que fera un clic. Public : `HomeWindow`
        doit pouvoir la rappeler depuis son propre `changeEvent`, car un
        changement d'état déclenché hors de ce bouton (ex. `showMaximized()`
        appelé juste après `show()` au lancement, Aero Snap, restauration
        depuis la barre des tâches) ne passe jamais par `requestMaximizeToggle`.
        """
        root: QQuickItem | None = self.rootObject()
        if root is None:
            return
        window = self.window()
        maximized = window is not None and window.isMaximized()
        root.setProperty("maximized", maximized)

    def showEvent(self, event: QShowEvent) -> None:
        """Resynchronise l'icône à l'affichage (ex. fenêtre ouverte en plein écran)."""
        super().showEvent(event)
        self.sync_maximize_icon()

    @Slot()
    def requestMove(self) -> None:  # noqa: N802 - nom lu par QML
        """Démarre un déplacement système de la fenêtre (glissé-déplacer)."""
        window = self.window()
        if window is None:
            return
        handle = window.windowHandle()
        if handle is not None:
            handle.startSystemMove()

    @Slot()
    def requestMinimize(self) -> None:  # noqa: N802 - nom lu par QML
        """Réduit la fenêtre dans la barre des tâches."""
        window = self.window()
        if window is not None:
            window.showMinimized()

    @Slot()
    def requestMaximizeToggle(self) -> None:  # noqa: N802 - nom lu par QML
        """Bascule entre agrandi et restauré."""
        window = self.window()
        if window is None:
            return
        if window.isMaximized():
            window.showNormal()
        else:
            window.showMaximized()
        self.sync_maximize_icon()

    @Slot()
    def requestClose(self) -> None:  # noqa: N802 - nom lu par QML
        """Ferme la fenêtre."""
        window = self.window()
        if window is not None:
            window.close()
