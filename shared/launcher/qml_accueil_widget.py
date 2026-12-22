"""Widget QtQuick hébergeant le tableau de bord QML de l'écran "Accueil".

Charge `shared/launcher/qml/AccueilContent.qml` (anneau de concentration,
courbe horaire, répartition par application) dans un `QQuickWidget`, pour
l'insérer au milieu des autres widgets Qt de `HomeWindow` sans rien changer
à la barre de titre, la sidebar ni le catalogue de modules.
"""

from __future__ import annotations

from collections.abc import Callable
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
ACCUEIL_CONTENT_QML = QML_DIR / "AccueilContent.qml"


class AccueilQmlWidget(QQuickWidget):
    """Héberge `AccueilContent.qml`, avec le thème actif poussé en direct.

    Garde une référence Python sur `ThemeBridge` : sans elle, le ramasse-miettes
    Python la détruirait alors que le moteur QML (côté C++) la référence encore.
    `ThemeBridge` est aussi créé avec `self` comme parent Qt, pour que sa
    destruction C++ suive exactement celle du widget (et donc du moteur QML
    qui la référence) — sans ce lien, `HomeWindow._rebuild()` (qui recrée ce
    widget à chaque rafraîchissement) pouvait laisser le ramasse-miettes
    Python détruire l'ancien `ThemeBridge` avant son moteur QML, provoquant
    des `TypeError: Cannot read property 'map' of null` dans `Theme.qml`.
    """

    def __init__(
        self,
        home_payload: dict[str, object],
        *,
        skip_intro: bool = False,
        on_open_module: Callable[[], None] | None = None,
        on_focus_guard_toggled: Callable[[bool], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        """Charge le tableau de bord QML avec les données du jour fournies.

        Args:
            home_payload: Données du bilan du jour, au format attendu par
                `AccueilContent.qml` (voir `qml_data_adapter.build_home_payload`,
                qui inclut la clé `catalog` — voir `build_catalog_payload`).
            skip_intro: Si `True`, démarre sans rejouer l'animation d'entrée
                (voir `AccueilContent.qml::skipIntro`) — utilisé pour les
                reconstructions périodiques de l'écran (`HomeWindow._rebuild`),
                pour que l'animation ne rejoue pas toutes les 15 secondes.
            on_open_module: Appelé quand une tuile de module active est
                ouverte (signal `moduleOpenRequested` d'`AccueilContent.qml`).
            on_focus_guard_toggled: Appelé avec le nouvel état quand
                l'interrupteur de la tuile Focus Guard est actionné.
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
        # Par défaut, `QQuickWidget` remplit la scène en blanc opaque
        # derrière le QML, visible dans les marges et entre les cartes
        # (rectangle blanc qui casse les coins arrondis — très visible en
        # thème sombre). Un fond *transparent* (`Qt.GlobalColor.transparent`)
        # semble corriger ça en capture logicielle (`QWidget.grab()`), mais
        # pas à l'écran réel : le rendu accéléré (RHI/Direct3D sous Windows)
        # ne compose pas correctement l'alpha avec le widget Qt parent et
        # affiche du noir à la place (constaté par Gaston, pas seulement en
        # thème sombre). On égalise donc la couleur d'effacement sur celle
        # du fond réel, mise à jour en direct au changement de thème — pas
        # de transparence, juste la même couleur des deux côtés.
        self._apply_clear_color(theme_manager.current)
        theme_manager.theme_changed.connect(self._apply_clear_color)
        # Largeur : toujours celle que `QVBoxLayout`/`QScrollArea` donnent
        # (`Ignored` plutôt que la largeur naturelle du contenu QML, sans
        # quoi la carte horaire — large par nature, 11 barres — pousserait
        # la fenêtre à s'élargir au-delà de l'écran). Hauteur : voir
        # `_sync_height_to_content`, posée explicitement plus bas.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setInitialProperties({"home": home_payload, "skipIntro": skip_intro})
        self.setSource(QUrl.fromLocalFile(str(ACCUEIL_CONTENT_QML)))

        # `rootObject()` peut renvoyer `None` si le QML ne charge pas (ex.
        # fichier manquant) même si ses stubs le déclarent non optionnel —
        # vérifié ici pour de vrai, pas seulement pour satisfaire mypy.
        root: QQuickItem | None = self.rootObject()
        if root is not None:
            self._sync_height_to_content(root)
            root.implicitHeightChanged.connect(lambda: self._sync_height_to_content(root))
            if on_open_module is not None:
                # Signal défini dans `AccueilContent.qml`, pas dans les stubs
                # statiques de `QQuickItem` : accès dynamique, via `getattr`,
                # pour que `mypy --strict` ne le rejette pas comme inexistant.
                getattr(root, "moduleOpenRequested").connect(on_open_module)
            if on_focus_guard_toggled is not None:
                getattr(root, "focusGuardToggled").connect(on_focus_guard_toggled)

    def _apply_clear_color(self, theme: Theme) -> None:
        """Aligne le fond de la scène QtQuick sur celui du thème actif."""
        self.setClearColor(QColor(theme.bg_app))

    def _sync_height_to_content(self, root: QQuickItem) -> None:
        """Ajuste la hauteur minimale du widget sur celle du contenu QML.

        `SizeRootObjectToView` impose sa taille de l'extérieur vers le QML
        (largeur disponible) ; cette méthode fait le chemin inverse pour la
        hauteur, pour que `QVBoxLayout`/`QScrollArea` côté widgets sachent
        quelle place réserver au contenu QML.
        """
        height = root.implicitHeight()
        if height > 0:
            self.setMinimumHeight(int(height))
