import QtQuick

// Scène du module Email Coach (écran "Les modules", étape 3 de la
// passation) : un « Salut » à une prof remplacé par « Bonjour », puis un
// fichier annoncé sans être joint, même si le mail ne dit pas « pièce jointe ».
Item {
    id: root
    objectName: "emailCoachScene"

    property bool animationsEnabled: true
    readonly property real endClock: 3.8
    property real clock: animationsEnabled ? 0 : endClock

    readonly property bool polite: root.clock >= 2.4
    readonly property real toneShown: Theme.easeOut(Theme.progress(root.clock, 0.8, 0.4))
    readonly property real attachmentShown: Theme.easeOut(Theme.progress(root.clock, 3.2, 0.4))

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
        y: 22
        width: 526
        height: 256
        radius: 16
        color: Theme.card
        border.width: 1
        border.color: Theme.line

        Column {
            x: 22
            y: 16
            width: parent.width - 44
            spacing: 9

            AppText {
                text: Tr.translate("À : Madame Durand")
                font.pixelSize: 13
                color: Theme.sub
            }
            Rectangle { width: parent.width; height: 1; color: Theme.line }

            AppText {
                text: Tr.translate("Objet : Rapport de stage")
                font.pixelSize: 13
                color: Theme.sub
            }
            Rectangle { width: parent.width; height: 1; color: Theme.line }

            // Le mail reste en français dans les deux langues d'Iris : le ton n'est
            // vérifié qu'en français pour l'instant.
            Row {
                topPadding: 8

                AppText {
                    text: root.polite ? "Bonjour" : "Salut"
                    font.pixelSize: 17
                    font.weight: Font.Bold
                    color: root.polite ? Theme.accent : Theme.amberText

                    Rectangle {
                        z: -1
                        anchors.fill: parent
                        color: Theme.amberBg
                        visible: !root.polite
                    }
                }
                AppText { text: " madame, voici mon rapport de stage."; font.pixelSize: 17 }
            }
        }

        Rectangle {
            x: 22
            y: 158
            width: 418
            height: 76
            radius: 14
            color: Theme.soft
            opacity: Math.max(root.toneShown, root.attachmentShown)

            Item {
                anchors.fill: parent
                anchors.margins: 16
                visible: root.attachmentShown === 0

                AppText {
                    anchors.left: parent.left
                    anchors.right: applyButton.left
                    anchors.rightMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                    wrapMode: Text.WordWrap
                    text: Tr.translateFormat(
                        "{words} : trop familier pour {recipient}.",
                        {
                            "words": Tr.translateFormat("« {words} »", { "words": "Salut" }),
                            "recipient": "Madame Durand",
                        })
                }

                Rectangle {
                    id: applyButton
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    width: applyLabel.implicitWidth + 28
                    height: 34
                    radius: 17
                    color: Theme.accent

                    AppText {
                        id: applyLabel
                        anchors.centerIn: parent
                        text: root.polite ? Tr.translate("Corrigé") : Tr.translate("Appliquer")
                        font.pixelSize: 13
                        font.weight: Font.Bold
                        color: Theme.accentText
                    }
                }
            }

            Column {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.margins: 16
                anchors.verticalCenter: parent.verticalCenter
                spacing: 3
                opacity: root.attachmentShown

                AppText {
                    text: Tr.translate("Pièce jointe absente")
                    font.weight: Font.Bold
                    color: Theme.amberText
                }
                AppText {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: Tr.translate("Ton message l'annonce, mais il n'y en a pas encore.")
                }
            }
        }

        IrisBadge {
            x: 464
            y: 194
            lacksAttachment: root.attachmentShown > 0
            opacity: root.toneShown
        }
    }
}
