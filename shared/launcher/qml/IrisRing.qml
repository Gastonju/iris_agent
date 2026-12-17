import QtQuick
import QtQuick.Effects

// L'iris : 84 traits, la part concentrée en dégradé teal, le reste en ambre.
Item {
    id: root

    property real percent: 0
    property real clock: 0
    readonly property int tickCount: 84
    readonly property int focusedTicks: Math.round(percent / 100 * tickCount)

    // Dégradé de #0F766E vers #2DD4BF.
    function gradient(t) {
        return Qt.rgba((15 + 30 * t) / 255, (118 + 94 * t) / 255, (110 + 81 * t) / 255, 1)
    }

    implicitWidth: 260
    implicitHeight: 260
    Accessible.role: Accessible.Graphic
    Accessible.name: percent + " pour cent du temps concentré"

    Repeater {
        model: root.tickCount

        delegate: Item {
            id: spoke
            required property int index
            readonly property real fullLength: 22 + (index * 7) % 13
            readonly property real k: Theme.easeOut(Theme.progress(root.clock, index * 0.011, 0.5))

            width: root.width
            height: root.height
            rotation: index * 360 / root.tickCount

            Rectangle {
                x: (spoke.width - width) / 2
                width: 3
                height: 3 + (spoke.fullLength - 3) * spoke.k
                radius: 1.5
                antialiasing: true
                opacity: spoke.k
                color: spoke.index < root.focusedTicks
                       ? root.gradient(spoke.index / Math.max(1, root.focusedTicks - 1))
                       : Theme.amber
            }
        }
    }

    Item {
        id: pupil
        anchors.centerIn: parent
        width: root.width - 92
        height: width

        // Respiration à l'ouverture seulement : une animation infinie redessinerait
        // la fenêtre en permanence et consommerait du processeur pour rien.
        SequentialAnimation on scale {
            loops: 3
            NumberAnimation { to: 1.03; duration: 1800; easing.type: Easing.InOutSine }
            NumberAnimation { to: 1.0; duration: 1800; easing.type: Easing.InOutSine }
        }

        RectangularShadow {
            anchors.fill: disc
            radius: disc.radius
            offset.y: 12
            blur: 34
            spread: -4
            color: Theme.glow
        }

        Rectangle {
            id: disc
            anchors.fill: parent
            radius: width / 2
            color: Theme.card
        }

        Column {
            anchors.centerIn: parent

            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 4

                AppText {
                    id: value
                    text: Math.round(root.percent * Theme.easeOut(Theme.progress(root.clock, 0, 1.1)))
                    font.pixelSize: 44
                    font.weight: Font.Bold
                }

                AppText {
                    anchors.baseline: value.baseline
                    text: "%"
                    font.pixelSize: 22
                    color: Theme.mute
                }
            }

            AppText {
                anchors.horizontalCenter: parent.horizontalCenter
                text: Tr.translate("concentré")
                color: Theme.mute
            }
        }
    }
}
