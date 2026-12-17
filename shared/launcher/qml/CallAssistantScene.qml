import QtQuick

// Scène du module Call Assistant (écran "Les modules", étape 3 de la
// passation) : micro actif (avec accord), transcription en direct puis une
// idée de réponse suggérée.
Item {
    id: root
    objectName: "callAssistantScene"

    property bool animationsEnabled: true
    readonly property real endClock: 2.3
    property real clock: animationsEnabled ? 0 : endClock

    readonly property var waveHeights: [
        8, 16, 24, 14, 30, 18, 10, 26, 16, 22, 12, 28,
        18, 8, 24, 14, 20, 10, 16, 26, 12, 18, 8, 22,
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

    Row {
        x: 44
        y: 22
        spacing: 8

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: 10
            height: 10
            radius: 5
            color: Theme.red
        }

        AppText {
            anchors.verticalCenter: parent.verticalCenter
            text: Tr.translate("Micro actif, avec ton accord")
            font.pixelSize: 13
            color: Theme.sub
        }
    }

    Row {
        x: 44
        y: 54
        width: 526
        height: 56
        spacing: 7

        Repeater {
            model: root.waveHeights

            delegate: Rectangle {
                required property real modelData
                anchors.bottom: parent.bottom
                width: 5
                radius: 3
                color: Theme.accent
                height: root.animationsEnabled ? 0 : modelData

                NumberAnimation on height {
                    running: root.animationsEnabled
                    from: 0
                    to: modelData
                    duration: 450
                    easing.type: Easing.OutCubic
                }
            }
        }
    }

    Rectangle {
        x: 44
        y: 128
        width: 406
        height: transcriptText.implicitHeight + 22
        radius: 17
        color: Theme.card
        border.width: 1
        border.color: Theme.line
        opacity: Theme.easeOut(Theme.progress(root.clock, 0.8, 0.4))

        AppText {
            id: transcriptText
            anchors.centerIn: parent
            width: parent.width - 32
            wrapMode: Text.WordWrap
            text: Tr.translate("« Vous pouvez livrer avant la fin du mois ? »")
            font.pixelSize: 14
        }
    }

    Rectangle {
        x: 120
        y: 190
        width: 450
        height: replyColumn.implicitHeight + 26
        radius: 18
        color: Theme.tint
        border.width: 2
        border.color: Theme.accent
        opacity: Theme.easeOut(Theme.progress(root.clock, 1.9, 0.4))

        Column {
            id: replyColumn
            x: 18
            y: 13
            width: parent.width - 36
            spacing: 3

            AppText {
                text: Tr.translate("Idée de réponse")
                font.pixelSize: 13
                font.weight: Font.Bold
                color: Theme.accent
            }

            AppText {
                width: parent.width
                wrapMode: Text.WordWrap
                text: Tr.translate("Oui, si le contenu est validé vendredi.")
                font.pixelSize: 14
            }
        }
    }
}
