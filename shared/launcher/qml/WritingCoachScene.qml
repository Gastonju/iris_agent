import QtQuick

// Scène du module Writing Coach (écran "Les modules", étape 3 de la
// passation) : dans Word, une faute en français et une en anglais, soulignées
// et comptées par la pastille, puis corrigées d'un clic sur "Appliquer".
Item {
    id: root
    objectName: "writingCoachScene"

    property bool animationsEnabled: true
    readonly property real endClock: 3.2
    property real clock: animationsEnabled ? 0 : endClock

    readonly property real underlined: Theme.easeOut(Theme.progress(root.clock, 0.5, 0.4))
    readonly property bool corrected: root.clock >= 2.8

    readonly property var sentences: [
        {
            before: Tr.translate("Les "),
            wrong: Tr.translate("résultat"),
            right: Tr.translate("résultats"),
            after: Tr.translate(" sont très bons."),
        },
        // En anglais dans les deux langues d'Iris : le module corrige les deux.
        { before: "She ", wrong: "work", right: "works", after: " in Paris." },
    ]
    readonly property var rules: [
        Tr.translate("Après « Les », le nom prend un s."),
        Tr.translate("Après « She », le verbe prend un s."),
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
        x: 44
        y: 22
        width: 526
        height: 256
        radius: 16
        color: Theme.card
        border.width: 1
        border.color: Theme.line

        Row {
            x: 14
            height: 36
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
                text: Tr.translate("Compte rendu") + " - Word"
                font.pixelSize: 12
                color: Theme.sub
            }
        }

        Rectangle { y: 36; width: parent.width; height: 1; color: Theme.line }

        Column {
            x: 26
            y: 52
            spacing: 10

            Repeater {
                model: root.sentences

                delegate: Row {
                    id: sentence
                    required property var modelData

                    AppText { text: sentence.modelData.before; font.pixelSize: 19 }
                    AppText {
                        text: root.corrected ? sentence.modelData.right : sentence.modelData.wrong
                        font.pixelSize: 19
                        font.weight: root.corrected ? Font.Bold : Font.Normal
                        color: root.corrected ? Theme.accent : Theme.ink

                        Rectangle {
                            anchors.bottom: parent.bottom
                            width: parent.width * root.underlined
                            height: 2
                            color: Theme.red
                            visible: !root.corrected
                        }
                    }
                    AppText { text: sentence.modelData.after; font.pixelSize: 19 }
                }
            }
        }

        Rectangle {
            x: 22
            y: 142
            width: 418
            height: 92
            radius: 14
            color: Theme.soft
            opacity: Theme.easeOut(Theme.progress(root.clock, 1.2, 0.4))

            Column {
                anchors.left: parent.left
                anchors.leftMargin: 16
                anchors.right: applyButton.left
                anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8

                Repeater {
                    model: root.rules
                    delegate: AppText {
                        required property string modelData
                        width: parent.width
                        wrapMode: Text.WordWrap
                        text: modelData
                    }
                }
            }

            Rectangle {
                id: applyButton
                anchors.right: parent.right
                anchors.rightMargin: 16
                anchors.verticalCenter: parent.verticalCenter
                width: applyLabel.implicitWidth + 28
                height: 34
                radius: 17
                color: Theme.accent

                AppText {
                    id: applyLabel
                    anchors.centerIn: parent
                    text: root.corrected ? Tr.translate("Corrigé") : Tr.translate("Appliquer")
                    font.pixelSize: 13
                    font.weight: Font.Bold
                    color: Theme.accentText
                }
            }
        }

        IrisBadge {
            x: 464
            y: 194
            count: root.corrected ? 0 : root.sentences.length
            opacity: root.underlined
        }
    }
}
