import QtQuick

// Scène du module Writing Coach (écran "Les modules", étape 3 de la
// passation) : une faute corrigée dans un compte rendu, avec la règle
// expliquée et un bouton qui passe de "Corriger" à "Corrigé".
Item {
    id: root
    objectName: "writingCoachScene"

    property bool animationsEnabled: true
    readonly property real endClock: 1.6
    property bool corrected: !animationsEnabled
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
        onFinished: root.corrected = true
    }

    Rectangle {
        x: 56
        y: 34
        width: 502
        height: 232
        radius: 16
        color: Theme.card
        border.width: 1
        border.color: Theme.line

        Column {
            x: 30
            y: 24
            width: parent.width - 60
            spacing: 14

            AppText {
                text: Tr.translate("Compte rendu")
                font.pixelSize: 14
                font.weight: Font.Bold
                color: Theme.sub
            }

            Flow {
                width: parent.width

                AppText { text: Tr.translate("Les "); font.pixelSize: 20 }
                AppText {
                    text: Tr.translate("résultats")
                    font.pixelSize: 20
                    font.weight: Font.Bold
                    color: Theme.accent
                }
                AppText { text: Tr.translate(" sont très bons."); font.pixelSize: 20 }
            }

            Rectangle {
                width: parent.width
                height: ruleRow.implicitHeight + 28
                radius: 14
                color: Theme.soft

                Row {
                    id: ruleRow
                    anchors.verticalCenter: parent.verticalCenter
                    x: 16
                    width: parent.width - 32
                    spacing: 14

                    AppText {
                        width: parent.width - fixButton.width - 14
                        wrapMode: Text.WordWrap
                        text: Tr.translate("Après « Les », le nom prend un s.")
                        font.pixelSize: 14
                    }

                    Rectangle {
                        id: fixButton
                        width: fixLabel.implicitWidth + 28
                        height: 34
                        radius: 18
                        color: Theme.accent

                        AppText {
                            id: fixLabel
                            anchors.centerIn: parent
                            text: root.corrected ? Tr.translate("Corrigé") : Tr.translate("Corriger")
                            font.pixelSize: 13
                            font.weight: Font.Bold
                            color: Theme.accentText
                        }
                    }
                }
            }
        }
    }
}
