import QtQuick

// Scène du module Finance Tracker (écran "Les modules", étape 3 de la
// passation) : budget de décembre fictif, un poste par ligne avec sa barre
// de progression, alerte en bas si un poste est dépassé. Données fictives,
// signalées comme telles ("Exemple fictif") — voir la passation, règle sur
// Portfolio et Finance Tracker.
Item {
    id: root
    objectName: "financeTrackerScene"

    property bool animationsEnabled: true
    readonly property real endClock: 2.2
    property real clock: animationsEnabled ? 0 : endClock

    readonly property var rows: [
        {
            label: Tr.translate("Courses"),
            amount: Tr.translate("162 € sur 250 €"),
            ratio: 0.65,
            over: false,
        },
        {
            label: Tr.translate("Transport"),
            amount: Tr.translate("38 € sur 90 €"),
            ratio: 0.42,
            over: false,
        },
        {
            label: Tr.translate("Sorties"),
            amount: Tr.translate("118 € sur 100 €"),
            ratio: 1.0,
            over: true,
        },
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

    AppText {
        x: 44
        y: 24
        text: Tr.translate("Budget de décembre")
        font.pixelSize: 16
        font.weight: Font.Bold
    }

    AppText {
        anchors.right: parent.right
        anchors.rightMargin: 44
        y: 27
        text: Tr.translate("Exemple fictif")
        font.pixelSize: 13
        color: Theme.sub
    }

    Column {
        x: 44
        y: 66
        width: 526
        spacing: 20

        Repeater {
            model: root.rows

            delegate: Column {
                id: rowDelegate
                required property var modelData
                required property int index
                width: 526
                spacing: 8
                opacity: Theme.easeOut(Theme.progress(root.clock, 0.1 + rowDelegate.index * 0.2, 0.4))

                Item {
                    width: parent.width
                    height: rowLabel.implicitHeight

                    AppText {
                        id: rowLabel
                        anchors.left: parent.left
                        text: rowDelegate.modelData.label
                        font.pixelSize: 14
                    }

                    AppText {
                        anchors.right: parent.right
                        text: rowDelegate.modelData.amount
                        font.pixelSize: 14
                        color: rowDelegate.modelData.over ? Theme.amberText : Theme.sub
                    }
                }

                Rectangle {
                    width: parent.width
                    height: 10
                    radius: 5
                    color: Theme.trackBg

                    Rectangle {
                        height: 10
                        radius: 5
                        color: rowDelegate.modelData.over ? Theme.amber : Theme.accent
                        width: parent.width * rowDelegate.modelData.ratio
                            * Theme.easeOut(Theme.progress(root.clock, 0.3 + rowDelegate.index * 0.2, 0.5))
                    }
                }
            }
        }
    }

    Rectangle {
        anchors.left: parent.left
        anchors.leftMargin: 44
        anchors.right: parent.right
        anchors.rightMargin: 44
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 22
        height: bannerText.implicitHeight + 26
        radius: 18
        color: Theme.card
        border.width: 1
        border.color: Theme.line
        opacity: Theme.easeOut(Theme.progress(root.clock, 1.6, 0.4))

        AppText {
            id: bannerText
            anchors.centerIn: parent
            text: Tr.translate("Sorties : tu as dépassé ton budget de 18 €.")
            font.pixelSize: 14
            font.weight: Font.DemiBold
        }
    }
}
