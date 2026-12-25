import QtQuick

// Scène du module Tutor (écran "Les modules", étape 3 de la passation) :
// un indice sur un exercice, la réponse trouvée par l'étudiant, puis une fiche
// qui se retourne et les deux boutons de révision.
Item {
    id: root
    objectName: "tutorScene"

    property bool animationsEnabled: true
    readonly property real endClock: 5.0
    property real clock: animationsEnabled ? 0 : endClock

    readonly property real flipAngle: animationsEnabled
        ? Math.max(0, Math.min(180, (root.clock - 3.6) / 0.8 * 180))
        : 180
    readonly property string answer: "2x + 3"
    readonly property bool found: root.clock >= 2.8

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
        x: 28
        y: 28
        width: 270
        height: 244
        radius: 16
        color: Theme.card
        border.width: 1
        border.color: Theme.line

        Column {
            x: 18
            y: 16
            width: parent.width - 36
            spacing: 6

            AppText {
                text: Tr.translate("Exercice 2")
                font.pixelSize: 13
                font.weight: Font.Bold
                color: Theme.sub
            }
            AppText {
                width: parent.width
                wrapMode: Text.WordWrap
                text: Tr.translate("Dérive f(x) = x² + 3x.")
                font.pixelSize: 17
            }
        }

        Rectangle {
            x: 18
            y: 82
            width: parent.width - 36
            height: hintColumn.implicitHeight + 22
            radius: 14
            color: Theme.tint
            opacity: Theme.easeOut(Theme.progress(root.clock, 0.6, 0.4))

            Column {
                id: hintColumn
                x: 14
                y: 11
                width: parent.width - 28
                spacing: 2

                AppText {
                    text: Tr.translateFormat("Indice {number}", { "number": 1 })
                    font.pixelSize: 13
                    font.weight: Font.Bold
                    color: Theme.accent
                }
                AppText {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: Tr.translate("Dérive chaque terme, l'un après l'autre.")
                }
            }
        }

        Rectangle {
            x: 18
            y: 190
            width: parent.width - 36
            height: 36
            radius: 18
            color: "transparent"
            border.width: 1
            border.color: root.found ? Theme.accent : Theme.line
            opacity: Theme.easeOut(Theme.progress(root.clock, 1.2, 0.4))

            AppText {
                x: 16
                anchors.verticalCenter: parent.verticalCenter
                text: root.answer.slice(
                    0, Math.round(root.answer.length * Theme.progress(root.clock, 1.7, 0.8)))
            }
            AppText {
                anchors.right: parent.right
                anchors.rightMargin: 16
                anchors.verticalCenter: parent.verticalCenter
                visible: root.found
                text: Tr.translate("Tu y es !")
                font.pixelSize: 13
                font.weight: Font.Bold
                color: Theme.accent
            }
        }
    }

    Item {
        id: card
        x: 316
        y: 28
        width: 270
        height: 186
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
                width: parent.width - 36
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
                    font.pixelSize: 19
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
                width: parent.width - 36
                spacing: 12

                AppText {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: Tr.translate("À mesurer à quelle vitesse une quantité change.")
                    font.pixelSize: 17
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
        anchors.horizontalCenter: card.horizontalCenter
        y: 230
        spacing: 12
        opacity: Theme.easeOut(Theme.progress(root.clock, 4.5, 0.4))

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
