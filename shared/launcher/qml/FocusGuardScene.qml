import QtQuick

// Scène du module Focus Guard (écran "Les modules", étape 3 de la
// passation) : vidéo fictive en lecture, puis l'alerte de distraction qui
// tombe du haut — c'est le seul module déjà "Disponible" aujourd'hui.
Item {
    id: root
    objectName: "focusGuardScene"

    property bool animationsEnabled: true
    readonly property real endClock: 1.8
    property real clock: animationsEnabled ? 0 : endClock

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
        id: videoCard
        x: 44
        y: 96
        width: 526
        height: 180
        radius: 16
        color: Theme.card
        border.width: 1
        border.color: Theme.line
        clip: true

        Item {
            id: titleBar
            width: parent.width
            height: 34

            Row {
                anchors.left: parent.left
                anchors.leftMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6

                Repeater {
                    model: 3
                    delegate: Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 8
                        height: 8
                        radius: 4
                        color: Theme.mute
                    }
                }

                AppText {
                    anchors.verticalCenter: parent.verticalCenter
                    leftPadding: 8
                    text: Tr.translate("Compilation de chats, 40 min - YouTube")
                    font.pixelSize: 12
                    color: Theme.sub
                }
            }
        }

        Rectangle {
            anchors.top: titleBar.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            color: Theme.trackBg

            AppText {
                anchors.centerIn: parent
                text: "▶"
                font.pixelSize: 30
                color: Theme.mute
            }
        }

        Rectangle {
            anchors.left: parent.left
            anchors.bottom: parent.bottom
            height: 4
            color: Theme.red
            width: root.animationsEnabled ? 0 : videoCard.width * 0.62

            NumberAnimation on width {
                running: root.animationsEnabled
                from: 0
                to: videoCard.width * 0.62
                duration: 6000
            }
        }
    }

    Rectangle {
        x: 82
        y: 18
        width: 450
        height: 60
        radius: 30
        color: Theme.card
        border.width: 2
        border.color: Theme.amber
        opacity: Theme.easeOut(Theme.progress(root.clock, 1.2, 0.5))

        Row {
            anchors.verticalCenter: parent.verticalCenter
            x: 22
            width: parent.width - 32
            spacing: 14

            AppText {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - ignoreLabel.implicitWidth - resumeButton.width - 28
                text: Tr.translate("12 min sur YouTube. On reprend ?")
                font.pixelSize: 14
                font.weight: Font.DemiBold
            }

            AppText {
                id: ignoreLabel
                anchors.verticalCenter: parent.verticalCenter
                text: Tr.translate("Ignorer")
                font.pixelSize: 13
                color: Theme.sub
            }

            Rectangle {
                id: resumeButton
                anchors.verticalCenter: parent.verticalCenter
                width: resumeLabel.implicitWidth + 32
                height: 34
                radius: 17
                color: Theme.accent

                AppText {
                    id: resumeLabel
                    anchors.centerIn: parent
                    text: Tr.translate("Je reprends")
                    font.pixelSize: 13
                    font.weight: Font.Bold
                    color: Theme.accentText
                }
            }
        }
    }
}
