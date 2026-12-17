import QtQuick

// Scène du module Tutor (écran "Les modules", étape 3 de la passation) :
// une carte-question qui se retourne pour révéler sa réponse, puis les deux
// boutons de révision.
Item {
    id: root
    objectName: "tutorScene"

    property bool animationsEnabled: true
    readonly property real endClock: 3.1
    property real clock: animationsEnabled ? 0 : endClock

    readonly property real flipAngle: animationsEnabled
        ? Math.max(0, Math.min(180, (root.clock - 1.8) / 0.8 * 180))
        : 180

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

    Item {
        id: card
        width: 360
        height: 184
        anchors.horizontalCenter: parent.horizontalCenter
        y: 30
        transform: Rotation {
            origin.x: card.width / 2
            origin.y: card.height / 2
            axis { x: 0; y: 1; z: 0 }
            angle: root.flipAngle
        }

        Rectangle {
            anchors.fill: parent
            radius: 22
            color: Theme.card
            border.width: 1
            border.color: Theme.line
            visible: root.flipAngle < 90

            Column {
                anchors.centerIn: parent
                width: parent.width - 48
                spacing: 12

                AppText {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    text: Tr.translate("Question")
                    font.pixelSize: 13
                    color: Theme.sub
                }
                AppText {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: Tr.translate("À quoi sert une dérivée ?")
                    font.pixelSize: 22
                    font.weight: Font.Bold
                }
            }
        }

        Rectangle {
            anchors.fill: parent
            radius: 22
            color: Theme.tint
            visible: root.flipAngle >= 90
            // La face arrière est pré-tournée de 180° : combinée à la
            // rotation du parent (`card`), le texte redevient lisible une
            // fois le retournement terminé, au lieu d'apparaître en miroir.
            transform: Rotation {
                origin.x: card.width / 2
                origin.y: card.height / 2
                axis { x: 0; y: 1; z: 0 }
                angle: 180
            }

            Column {
                anchors.centerIn: parent
                width: parent.width - 48
                spacing: 12

                AppText {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: Tr.translate("À mesurer à quelle vitesse une quantité change.")
                    font.pixelSize: 18
                    font.weight: Font.Bold
                }
                AppText {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: Tr.translate("La dérivée de la position, c'est la vitesse.")
                    font.pixelSize: 14
                    color: Theme.accent
                }
            }
        }
    }

    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 236
        spacing: 12
        opacity: Theme.easeOut(Theme.progress(root.clock, 2.7, 0.4))

        Rectangle {
            width: toReviewLabel.implicitWidth + 40
            height: 42
            radius: 21
            color: Theme.card
            border.width: 1
            border.color: Theme.line

            AppText {
                id: toReviewLabel
                anchors.centerIn: parent
                text: Tr.translate("À revoir")
                font.pixelSize: 14
                font.weight: Font.DemiBold
            }
        }

        Rectangle {
            width: knewLabel.implicitWidth + 40
            height: 42
            radius: 21
            color: Theme.accent

            AppText {
                id: knewLabel
                anchors.centerIn: parent
                text: Tr.translate("Je savais")
                font.pixelSize: 14
                font.weight: Font.Bold
                color: Theme.accentText
            }
        }
    }
}
