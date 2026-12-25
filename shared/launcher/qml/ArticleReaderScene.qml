import QtQuick

// Scène du module Article Reader (écran "Les modules", étape 3 de la
// passation) : un article résumé en points clés, son graphique entouré puis
// expliqué, enfin le bouton pour l'écouter et la zone où poser ses questions.
Item {
    id: root
    objectName: "articleReaderScene"

    property bool animationsEnabled: true
    readonly property real endClock: 4.0
    property real clock: animationsEnabled ? 0 : endClock

    readonly property var skeletonLines: [0.95, 0.8, 0.9, 0.6, 0.85]
    readonly property var bars: [58, 50, 44, 34, 28]
    // L'utilisateur tire un cadre autour du graphique.
    readonly property real framed: Theme.easeOut(Theme.progress(root.clock, 1.7, 0.8))
    readonly property var takeaways: [
        {
            title: Tr.translate("Thèse"),
            text: Tr.translate("Les taux vont rester hauts."),
            delay: 0.5,
        },
        {
            title: Tr.translate("Chiffre clé"),
            text: Tr.translate("Inflation à 3,1 % (exemple)."),
            delay: 1.0,
        },
        {
            title: Tr.translate("L'image entourée"),
            text: Tr.translate("Les prix montent moins vite depuis juin."),
            delay: 2.7,
        },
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

        Row {
            x: 30
            y: 148
            height: 64
            spacing: 12

            Repeater {
                model: root.bars
                delegate: Rectangle {
                    required property real modelData
                    anchors.bottom: parent.bottom
                    width: 18
                    height: modelData
                    radius: 4
                    color: Theme.tealLight
                }
            }
        }

        Rectangle {
            x: 18
            y: 136
            width: (parent.width - 36) * root.framed
            height: 88 * root.framed
            radius: 10
            color: "transparent"
            border.width: 2
            border.color: Theme.accent
            visible: root.framed > 0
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
                width: parent.width
                height: takeawayColumn.implicitHeight + 22
                radius: 14
                color: Theme.tint
                opacity: Theme.easeOut(
                    Theme.progress(root.clock, takeawayDelegate.modelData.delay, 0.4))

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
            width: parent.width
            spacing: 8
            opacity: Theme.easeOut(Theme.progress(root.clock, 3.5, 0.4))

            Rectangle {
                id: playButton
                width: 34
                height: 34
                radius: 17
                color: Theme.accent

                Icon {
                    // Un triangle paraît décalé à gauche quand il est centré.
                    x: (parent.width - width) / 2 + 1
                    anchors.verticalCenter: parent.verticalCenter
                    name: "play"
                    size: 16
                    color: Theme.card
                }
            }

            Rectangle {
                width: parent.width - playButton.width - parent.spacing
                height: 34
                radius: 17
                color: "transparent"
                border.color: Theme.accent

                AppText {
                    anchors.verticalCenter: parent.verticalCenter
                    leftPadding: 16
                    text: Tr.translate("Pose une question sur ce texte…")
                    font.pixelSize: 13
                    color: Theme.sub
                }
            }
        }
    }
}
