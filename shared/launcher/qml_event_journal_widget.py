"""Widget QtQuick hébergeant la carte QML "Journal du jour" (écran "Bilan").

Charge `shared/launcher/qml/EventJournal.qml` dans un `QQuickWidget`, pour
remplacer l'ancienne carte Qt Widgets (`HomeWindow._build_overview_event_journal`)
sans toucher au reste de l'écran "Bilan", encore en widgets Qt.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QSizePolicy, QWidget

from shared.launcher.qml_icon_bridge import IconBridge
from shared.launcher.qml_translator_bridge import TranslatorBridge
from shared.ui_theme.theme import Theme, theme_manager
from shared.ui_theme.theme_bridge import ThemeBridge

QML_DIR = Path(__file__).parent / "qml"
EVENT_JOURNAL_QML = QML_DIR / "EventJournal.qml"


class EventJournalQmlWidget(QQuickWidget):
    """Héberge `EventJournal.qml`, avec le thème actif poussé en direct.

    Mêmes ponts (`ThemeBridge`/`IconBridge`/`TranslatorBridge`, parentés à
    `self`) et même stratégie de taille (largeur imposée par le
    `QVBoxLayout` hôte, hauteur reprise du QML via `implicitHeight`) que
    `qml_accueil_widget.AccueilQmlWidget` — le nombre d'événements du jour
    varie (0 à N), la hauteur ne peut donc pas être fixe comme pour la
    sidebar.
    """

    def __init__(
        self,
        event_journal_payload: dict[str, object],
        *,
        parent: QWidget | None = None,
    ) -> None:
        """Charge la carte QML avec les événements du jour fournis.

        Args:
            event_journal_payload: Données attendues par `EventJournal.qml`
                (`titleText`, `emptyLabel`, `events` — voir
                `qml_data_adapter.build_event_journal_payload`).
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
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setInitialProperties(event_journal_payload)
        self.setSource(QUrl.fromLocalFile(str(EVENT_JOURNAL_QML)))

        # `rootObject()` peut renvoyer `None` si le QML ne charge pas (voir
        # `AccueilQmlWidget`, même garde) même si ses stubs le déclarent non
        # optionnel.
        root: QQuickItem | None = self.rootObject()
        if root is not None:
            self._sync_height_to_content(root)
            root.implicitHeightChanged.connect(lambda: self._sync_height_to_content(root))

    def _apply_clear_color(self, theme: Theme) -> None:
        """Aligne le fond de la scène QtQuick sur celui du thème actif."""
        self.setClearColor(QColor(theme.bg_app))

    def _sync_height_to_content(self, root: QQuickItem) -> None:
        """Ajuste la hauteur minimale du widget sur celle du contenu QML.

        Même raison que pour `AccueilQmlWidget` : le nombre d'événements du
        jour fait varier la hauteur réelle de la carte.
        """
        height = root.implicitHeight()
        if height > 0:
            self.setMinimumHeight(int(height))
