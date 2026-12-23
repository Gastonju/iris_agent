import QtQuick

// Scène du module Article Reader (écran "Les modules", étape 3 de la
// passation) : un article résumé en trois points clés, puis lu à voix
// haute (forme d'onde).
Item {
    id: root
    objectName: "articleReaderScene"

    property bool animationsEnabled: true
    readonly property real endClock: 2.6
    property real clock: animationsEnabled ? 0 : endClock

    readonly property var skeletonLines: [0.95, 0.8, 0.9, 0.6, 0.85, 0.7, 0.9, 0.5]
    readonly property var takeaways: [
        { title: Tr.translate("Thèse"), text: Tr.translate("Les taux vont rester hauts.") },
        {
            title: Tr.translate("Chiffre clé"),
            text: Tr.translate("Inflation à 3,1 % (exemple)."),
        },
        {
            title: Tr.translate("Conclusion"),
            text: Tr.translate("Pas de baisse attendue bientôt."),
        },
    ]
    readonly property var waveHeights: [6, 12, 18, 10, 22, 14, 8, 16, 11, 20]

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

    Rectangle {
        x: 36
        y: 30
        width: 200
        height: 240
        radius: 14
        color: Theme.card
        border.width: 1
        border.color: Theme.line

        Column {
            x: 18
            y: 18
            width: parent.width - 36
            spacing: 11

            Rectangle {
                width: parent.width * 0.8
                height: 12
                radius: 4
                color: Theme.mute
            }

            Repeater {
                model: root.skeletonLines
                delegate: Rectangle {
                    required property real modelData
                    width: parent.width * modelData
                    height: 7
                    radius: 4
                    color: Theme.mute200
                }
            }
        }
    }

    AppText {
        x: 248
        y: 126
        text: "→"
        font.pixelSize: 26
        color: Theme.accent
    }

    Column {
        x: 300
        y: 30
        width: 280
        spacing: 10

        Repeater {
            model: root.takeaways

            delegate: Rectangle {
                id: takeawayDelegate
                required property var modelData
                required property int index
                width: parent.width
                height: takeawayColumn.implicitHeight + 22
                radius: 14
                color: Theme.tint
                opacity: Theme.easeOut(
                    Theme.progress(root.clock, 0.5 + takeawayDelegate.index * 0.5, 0.4))

                Column {
                    id: takeawayColumn
                    x: 16
                    y: 11
                    width: parent.width - 32
                    spacing: 2

                    AppText {
                        text: takeawayDelegate.modelData.title
                        font.pixelSize: 13
                        font.weight: Font.Bold
                        color: Theme.accent
                    }

                    AppText {
                        width: parent.width
                        wrapMode: Text.WordWrap
                        text: takeawayDelegate.modelData.text
                        font.pixelSize: 14
                    }
                }
            }
        }

        Row {
            spacing: 4
            height: 34
            opacity: Theme.easeOut(Theme.progress(root.clock, 2.2, 0.4))

            Repeater {
                model: root.waveHeights

                delegate: Rectangle {
                    required property real modelData
                    anchors.bottom: parent.bottom
                    width: 4
                    radius: 2
                    color: Theme.accent
                    height: root.animationsEnabled ? 0 : modelData

                    NumberAnimation on height {
                        running: root.animationsEnabled && root.clock >= 2.2
                        from: 0
                        to: modelData
                        duration: 350
                        easing.type: Easing.OutCubic
                    }
                }
            }

            AppText {
                anchors.verticalCenter: parent.verticalCenter
                leftPadding: 8
                text: Tr.translate("Lecture à voix haute")
                font.pixelSize: 13
                color: Theme.sub
            }
        }
    }
}
