import QtQuick

// Icône au trait, rendue via `IconBridge` (voir `shared/launcher/qml_icon_bridge.py`)
// — jamais de tracés SVG recopiés ici : `shared/ui_theme/icons.py::ICONS`
// reste l'unique source de vérité, pour les widgets Qt comme pour le QML.
Image {
    id: root

    property string name
    property color color: Theme.ink
    property real size: 20

    width: size
    height: size
    sourceSize.width: size
    sourceSize.height: size
    fillMode: Image.PreserveAspectFit
    smooth: true
    source: IconBridge.dataUri(name, color)
}
