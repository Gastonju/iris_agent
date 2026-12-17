import QtQuick

// Scène du module Autonomous Actions (écran "Les modules", étape 3 de la
// passation) : échange fictif puis carte de confirmation — illustre que
// rien ne part sans accord explicite (règle de confirmation, voir
// CLAUDE.md et la description longue du module).
Item {
    id: root
    objectName: "autonomousActionsScene"

    property bool animationsEnabled: true
    readonly property real endClock: 3.8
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

    Column {
        x: 44
        y: 18
        width: 526
        spacing: 9

        Rectangle {
            anchors.right: parent.right
            width: userLine1.implicitWidth + 30
            height: userLine1.implicitHeight + 18
            radius: 17
            color: Theme.trackBg
            opacity: Theme.easeOut(Theme.progress(root.clock, 0.2, 0.4))

            AppText {
                id: userLine1
                anchors.centerIn: parent
                text: Tr.translate("Réserve une table vendredi.")
                font.pixelSize: 14
            }
        }

        Rectangle {
            anchors.left: parent.left
            width: aiLine1.implicitWidth + 30
            height: aiLine1.implicitHeight + 18
            radius: 17
            color: Theme.tint
            opacity: Theme.easeOut(Theme.progress(root.clock, 1.0, 0.4))

            AppText {
                id: aiLine1
                anchors.centerIn: parent
                text: Tr.translate("À quelle heure, et pour combien ?")
                font.pixelSize: 14
                color: Theme.accent
            }
        }

        Rectangle {
            anchors.right: parent.right
            width: userLine2.implicitWidth + 30
            height: userLine2.implicitHeight + 18
            radius: 17
            color: Theme.trackBg
            opacity: Theme.easeOut(Theme.progress(root.clock, 1.9, 0.4))

            AppText {
                id: userLine2
                anchors.centerIn: parent
                text: Tr.translate("20 h, on est deux.")
                font.pixelSize: 14
            }
        }

        Rectangle {
            anchors.left: parent.left
            width: 340
            height: confirmColumn.implicitHeight + 24
            radius: 18
            color: Theme.card
            border.width: 2
            border.color: Theme.accent
            opacity: Theme.easeOut(Theme.progress(root.clock, 2.8, 0.4))

            Column {
                id: confirmColumn
                anchors.centerIn: parent
                width: parent.width - 32
                spacing: 10

                AppText {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: Tr.translate("Table pour 2, vendredi à 20 h")
                    font.pixelSize: 14
                    font.weight: Font.Bold
                }

                Row {
                    spacing: 10

                    Rectangle {
                        width: confirmLabel.implicitWidth + 36
                        height: 34
                        radius: 17
                        color: Theme.accent

                        AppText {
                            id: confirmLabel
                            anchors.centerIn: parent
                            text: Tr.translate("Confirmer")
                            font.pixelSize: 13
                            font.weight: Font.Bold
                            color: Theme.accentText
                        }
                    }

                    AppText {
                        anchors.verticalCenter: parent.verticalCenter
                        text: Tr.translate("Annuler")
                        font.pixelSize: 13
                        color: Theme.sub
                    }
                }
            }
        }

        AppText {
            text: Tr.translate("Rien ne part sans ta confirmation.")
            font.pixelSize: 13
            color: Theme.sub
            opacity: Theme.easeOut(Theme.progress(root.clock, 3.4, 0.3))
        }
    }
}
