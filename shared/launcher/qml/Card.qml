import QtQuick
import QtQuick.Effects
import QtQuick.Layouts

// Carte à ombre douce. RectangularShadow est un simple shader, sans calque hors écran,
// donc bien plus léger qu'un flou appliqué à toute la carte.
Item {
    id: root

    default property alias content: column.data
    property alias spacing: column.spacing
    property real radius: 22
    property real padding: 22
    property bool bordered: false
    property bool hoverLift: false
    readonly property bool lifted: hoverLift && hover.hovered

    implicitWidth: column.implicitWidth + 2 * padding
    implicitHeight: column.implicitHeight + 2 * padding

    HoverHandler {
        id: hover
        enabled: root.hoverLift
    }

    Item {
        width: root.width
        height: root.height
        y: root.lifted ? -5 : 0

        Behavior on y {
            NumberAnimation { duration: 260; easing.type: Easing.OutCubic }
        }

        RectangularShadow {
            anchors.fill: surface
            radius: root.radius
            offset.y: root.lifted ? 18 : 10
            blur: root.lifted ? 40 : 28
            spread: -4
            color: root.lifted ? Theme.glow : Theme.shadow
        }

        Rectangle {
            id: surface
            anchors.fill: parent
            radius: root.radius
            color: Theme.card
            border.width: root.bordered ? 1 : 0
            border.color: Theme.line
        }

        ColumnLayout {
            id: column
            anchors.fill: parent
            anchors.margins: root.padding
            spacing: 14
        }
    }
}
