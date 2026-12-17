import QtQuick

// Scène du module Email Coach (écran "Les modules", étape 3 de la
// passation) : un mail qui annonce une pièce jointe absente, avec l'alerte
// qui propose de la joindre.
Item {
    id: root
    objectName: "emailCoachScene"

    property bool animationsEnabled: true
    readonly property real endClock: 2.1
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
        x: 44
        y: 24
        width: 526
        height: 252
        radius: 16
        color: Theme.card
        border.width: 1
        border.color: Theme.line

        Column {
            x: 22
            y: 18
            width: parent.width - 44
            spacing: 9

            AppText {
                width: parent.width
                text: Tr.translate("À : camille@exemple.fr")
                font.pixelSize: 13
                color: Theme.sub
            }
            Rectangle { width: parent.width; height: 1; color: Theme.line }

            AppText {
                width: parent.width
                text: Tr.translate("Objet : Rapport du mois")
                font.pixelSize: 13
                color: Theme.sub
            }
            Rectangle { width: parent.width; height: 1; color: Theme.line }

            Flow {
                width: parent.width
                topPadding: 7

                AppText {
                    text: Tr.translate("Salut Camille, voici le rapport en ")
                    font.pixelSize: 16
                }
                AppText {
                    text: Tr.translate("pièce jointe")
                    font.pixelSize: 16
                    font.weight: Font.Bold
                    color: Theme.amberText
                }
                AppText { text: "."; font.pixelSize: 16 }
            }
        }
    }

    Rectangle {
        anchors.left: parent.left
        anchors.leftMargin: 66
        anchors.right: parent.right
        anchors.rightMargin: 66
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 40
        height: attachmentRow.implicitHeight + 28
        radius: 18
        color: Theme.card
        border.width: 2
        border.color: Theme.amber
        opacity: Theme.easeOut(Theme.progress(root.clock, 1.7, 0.4))

        Row {
            id: attachmentRow
            anchors.verticalCenter: parent.verticalCenter
            x: 16
            width: parent.width - 32
            spacing: 14

            AppText {
                width: parent.width - attachButton.width - 14
                wrapMode: Text.WordWrap
                text: Tr.translate("Aucun fichier n'est joint à ce mail.")
                font.pixelSize: 14
                font.weight: Font.DemiBold
            }

            Rectangle {
                id: attachButton
                width: attachLabel.implicitWidth + 28
                height: 34
                radius: 17
                color: Theme.amber

                AppText {
                    id: attachLabel
                    anchors.centerIn: parent
                    text: Tr.translate("Joindre")
                    font.pixelSize: 13
                    font.weight: Font.Bold
                    color: Theme.accentText
                }
            }
        }
    }
}
