import QtQuick

// Scène du module Portfolio (écran "Les modules", étape 3 de la
// passation) : cours fictif qui monte puis chute, avec l'alerte de baisse.
// Données fictives, signalées comme telles ("Exemple fictif") — voir la
// passation, règle sur Portfolio et Finance Tracker.
Item {
    id: root
    objectName: "portfolioScene"

    property bool animationsEnabled: true
    readonly property real endClock: 2.5
    property real clock: animationsEnabled ? 0 : endClock

    readonly property var points: [
        [0, 110], [50, 96], [90, 102], [140, 78], [190, 84], [240, 58],
        [290, 64], [340, 40], [390, 46], [420, 38], [450, 92], [485, 116],
        [520, 108], [540, 120],
    ]

    Component.onCompleted: {
        if (animationsEnabled) {
            introAnimation.start()
        }
    }

    NumberAnimation {
        id: introAnimation
        target: root
        property: "clock"
        from: 0
        to: root.endClock
        duration: root.endClock * 1000
    }

    AppText {
        x: 36
        y: 24
        text: "ACME"
        font.pixelSize: 16
        font.weight: Font.Bold
    }

    AppText {
        anchors.right: parent.right
        anchors.rightMargin: 36
        y: 27
        text: Tr.translate("Exemple fictif")
        font.pixelSize: 13
        color: Theme.sub
    }

    Item {
        id: chart
        x: 36
        y: 58
        width: 542
        height: 150
        opacity: Theme.easeOut(Theme.progress(root.clock, 0.3, 0.9))

        Repeater {
            model: [20, 75, 130]
            delegate: Rectangle {
                required property real modelData
                y: modelData
                width: parent.width
                height: 1
                color: Theme.line
            }
        }

        Repeater {
            model: root.points.length - 1

            delegate: Rectangle {
                id: segment
                required property int index

                readonly property real x1: root.points[segment.index][0]
                readonly property real y1: root.points[segment.index][1]
                readonly property real x2: root.points[segment.index + 1][0]
                readonly property real y2: root.points[segment.index + 1][1]
                readonly property real dx: segment.x2 - segment.x1
                readonly property real dy: segment.y2 - segment.y1

                x: segment.x1
                y: segment.y1 - height / 2
                width: Math.sqrt(segment.dx * segment.dx + segment.dy * segment.dy)
                height: 3
                radius: 1.5
                color: Theme.accent
                transform: Rotation {
                    origin.x: 0
                    origin.y: segment.height / 2
                    angle: Math.atan2(segment.dy, segment.dx) * 180 / Math.PI
                }
            }
        }

        Rectangle {
            x: root.points[11][0] - 7
            y: root.points[11][1] - 7
            width: 14
            height: 14
            radius: 7
            color: Theme.amber
            opacity: Theme.easeOut(Theme.progress(root.clock, 1.8, 0.4))
        }
    }

    Rectangle {
        anchors.left: parent.left
        anchors.leftMargin: 232
        anchors.right: parent.right
        anchors.rightMargin: 36
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 22
        height: alertColumn.implicitHeight + 26
        radius: 18
        color: Theme.card
        border.width: 2
        border.color: Theme.amber
        opacity: Theme.easeOut(Theme.progress(root.clock, 2.1, 0.4))

        Column {
            id: alertColumn
            anchors.centerIn: parent
            width: parent.width - 36
            spacing: 3

            AppText {
                text: Tr.translate("ACME perd 4,2 % aujourd'hui")
                font.pixelSize: 15
                font.weight: Font.Bold
            }

            AppText {
                width: parent.width
                wrapMode: Text.WordWrap
                text: Tr.translate("Résultats publiés ce matin, sous les attentes.")
                font.pixelSize: 13
                color: Theme.sub
            }
        }
    }
}
