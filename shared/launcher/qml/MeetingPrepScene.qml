import QtQuick

// Scène du module Meeting Prep (écran "Les modules", étape 3 de la
// passation) : rappel de réunion fictif, puis trois fiches de contexte
// (avec qui, dernier échange, à demander).
Item {
    id: root
    objectName: "meetingPrepScene"

    property bool animationsEnabled: true
    readonly property real endClock: 2.4
    property real clock: animationsEnabled ? 0 : endClock

    readonly property var cards: [
        { title: Tr.translate("Avec qui"), text: Tr.translate("Camille, cheffe de projet") },
        { title: Tr.translate("Dernier échange"), text: Tr.translate("Le planning de janvier, lundi") },
        { title: Tr.translate("À demander"), text: Tr.translate("La date de livraison") },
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
        anchors.horizontalCenter: parent.horizontalCenter
        y: 18
        width: reminderRow.implicitWidth + 40
        height: 48
        radius: 24
        color: Theme.card
        border.width: 1
        border.color: Theme.line
        opacity: Theme.easeOut(Theme.progress(root.clock, 0.2, 0.4))

        Row {
            id: reminderRow
            anchors.centerIn: parent
            spacing: 10

            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 10
                height: 10
                radius: 5
                color: Theme.amber
            }

            AppText {
                anchors.verticalCenter: parent.verticalCenter
                text: Tr.translate("Point projet dans 15 min")
                font.pixelSize: 14
                font.weight: Font.Bold
            }
        }
    }

    Column {
        x: 76
        y: 82
        width: 462
        spacing: 9

        Repeater {
            model: root.cards

            delegate: Rectangle {
                id: cardDelegate
                required property var modelData
                required property int index
                width: parent.width
                height: cardColumn.implicitHeight + 20
                radius: 15
                color: Theme.tint
                opacity: Theme.easeOut(Theme.progress(root.clock, 0.9 + cardDelegate.index * 0.5, 0.4))

                Column {
                    id: cardColumn
                    x: 18
                    y: 10
                    width: parent.width - 36
                    spacing: 2

                    AppText {
                        text: cardDelegate.modelData.title
                        font.pixelSize: 13
                        font.weight: Font.Bold
                        color: Theme.accent
                    }

                    AppText {
                        width: parent.width
                        wrapMode: Text.WordWrap
                        text: cardDelegate.modelData.text
                        font.pixelSize: 14
                    }
                }
            }
        }
    }
}
