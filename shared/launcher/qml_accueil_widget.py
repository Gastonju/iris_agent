"""Widget QtQuick hébergeant le tableau de bord QML de l'écran "Accueil".

Charge `shared/launcher/qml/AccueilContent.qml` (anneau de concentration,
courbe horaire, répartition par application) dans un `QQuickWidget`, pour
l'insérer au milieu des autres widgets Qt de `HomeWindow` sans rien changer
à la barre de titre, la sidebar ni le catalogue de modules.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QSizePolicy, QWidget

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
        parent: QWidget | None = None,
    ) -> None:
        """Charge le tableau de bord QML avec les données du jour fournies.

        Args:
            home_payload: Données du bilan du jour, au format attendu par
                `AccueilContent.qml` (voir `qml_data_adapter.build_home_payload`).
            skip_intro: Si `True`, démarre sans rejouer l'animation d'entrée
                (voir `AccueilContent.qml::skipIntro`) — utilisé pour les
                reconstructions périodiques de l'écran (`HomeWindow._rebuild`),
                pour que l'animation ne rejoue pas toutes les 15 secondes.
            parent: Parent Qt optionnel.
        """
        super().__init__(parent)
        self._theme_bridge = ThemeBridge(parent=self)
        self.engine().rootContext().setContextProperty("ThemeBridge", self._theme_bridge)
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        # Fond transparent : par défaut, `QQuickWidget` remplit la scène en
        # blanc opaque derrière le QML, visible dans les marges et entre les
        # cartes (rectangle blanc qui casse les coins arrondis — très visible
        # en thème sombre). Les cartes de `AccueilContent.qml` n'ont pas de
        # fond propre ailleurs que `Card.qml` : rendre la scène transparente
        # laisse voir le fond déjà correct du widget Qt parent, qui suit le
        # thème actif sans dupliquer sa couleur ici.
        self.setClearColor(Qt.GlobalColor.transparent)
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
