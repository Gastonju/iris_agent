import QtQuick

// Scène « À faire et calendrier » (écran "Les modules") : trois échéances
// arrivent dans la liste et se posent dans le mois, puis les agendas Google et
// Outlook les rejoignent.
Item {
    id: root
    objectName: "plannerScene"

    property bool animationsEnabled: true
    readonly property real endClock: 4.2
    property real clock: animationsEnabled ? 0 : endClock

    readonly property int today: 12
    readonly property int daysShown: 28
    readonly property var tasks: [
        {
            day: 13,
            title: Tr.translate("Devoir de macro"),
            when: Tr.translate("Devoir") + " · " + Tr.translate("demain"),
        },
        {
            day: 18,
            title: Tr.translate("Partiel de statistiques"),
            when: Tr.translate("Examen") + " · "
                + Tr.translateFormat("dans {n} jours", { "n": 6 }),
        },
        {
            day: 21,
            title: Tr.translate("Rendre les livres"),
            when: Tr.translate("Tâche") + " · "
                + Tr.translateFormat("dans {n} jours", { "n": 9 }),
        },
    ]
    readonly property var accounts: [
        { name: Tr.translate("Google Agenda"), days: [5, 14, 19, 26], color: Theme.amber },
        { name: "Outlook", days: [8, 14, 22], color: Theme.tealLight },
    ]

    function taskShown(index) {
        return Theme.easeOut(Theme.progress(root.clock, 0.4 + index * 0.6, 0.4))
    }

    function accountShown(index) {
        return Theme.easeOut(Theme.progress(root.clock, 2.4 + index * 0.8, 0.4))
    }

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
        y: 26
        width: 260
        height: 248
        radius: 16
        color: Theme.card
        border.width: 1
        border.color: Theme.line

        Column {
            x: 18
            y: 16
            width: parent.width - 36
            spacing: 12

            AppText {
                text: Tr.translate("À faire")
                font.pixelSize: 15
                font.weight: Font.Bold
            }

            Repeater {
                model: root.tasks

                delegate: Rectangle {
                    id: taskDelegate
                    required property var modelData
                    required property int index
                    readonly property real k: root.taskShown(taskDelegate.index)

                    width: parent.width
                    height: 52
                    radius: 12
                    color: Theme.soft
                    opacity: taskDelegate.k

                    Rectangle {
                        x: 12
                        anchors.verticalCenter: parent.verticalCenter
                        width: 16
                        height: 16
                        radius: 5
                        color: "transparent"
                        border.width: 1.5
                        border.color: Theme.accent
                    }

                    Column {
                        x: 40
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - 48
                        spacing: 1

                        AppText {
                            width: parent.width
                            elide: Text.ElideRight
                            text: taskDelegate.modelData.title
                            font.weight: Font.DemiBold
                        }
                        AppText {
                            text: taskDelegate.modelData.when
                            font.pixelSize: 12
                            color: Theme.sub
                        }
                    }
                }
            }
        }
    }

    Rectangle {
        x: 304
        y: 26
        width: 282
        height: 248
        radius: 16
        color: Theme.card
        border.width: 1
        border.color: Theme.line

        AppText {
            x: 18
            y: 16
            text: Tr.translate("Calendrier")
            font.pixelSize: 15
            font.weight: Font.Bold
        }

        Grid {
            x: 15
            y: 46
            columns: 7

            Repeater {
                model: root.daysShown

                delegate: Item {
                    id: dayCell
                    required property int index
                    readonly property int day: dayCell.index + 1
                    readonly property int task: root.tasks.findIndex(
                        task => task.day === dayCell.day)
                    readonly property real k: dayCell.task < 0 ? 0 : root.taskShown(dayCell.task)

                    width: 36
                    height: 38

                    Rectangle {
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: 26
                        height: 26
                        radius: 9
                        color: Theme.accent
                        opacity: dayCell.k
                    }

                    Rectangle {
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: 26
                        height: 26
                        radius: 9
                        color: "transparent"
                        border.width: 1.5
                        border.color: Theme.accent
                        visible: dayCell.day === root.today
                    }

                    AppText {
                        anchors.horizontalCenter: parent.horizontalCenter
                        height: 26
                        verticalAlignment: Text.AlignVCenter
                        text: dayCell.day
                        font.pixelSize: 12
                        color: dayCell.k > 0.5 ? Theme.accentText : Theme.sub
                    }

                    Row {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 28
                        spacing: 3

                        Repeater {
                            model: root.accounts

                            delegate: Rectangle {
                                required property var modelData
                                required property int index
                                width: 5
                                height: 5
                                radius: 2.5
                                color: modelData.color
                                visible: modelData.days.includes(dayCell.day)
                                opacity: root.accountShown(index)
                            }
                        }
                    }
                }
            }
        }

        Row {
            x: 18
            y: 212
            spacing: 16

            Repeater {
                model: root.accounts

                delegate: Row {
                    id: accountDelegate
                    required property var modelData
                    required property int index
                    spacing: 6
                    opacity: root.accountShown(accountDelegate.index)

                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 8
                        height: 8
                        radius: 4
                        color: accountDelegate.modelData.color
                    }
                    AppText {
                        text: accountDelegate.modelData.name
                        font.pixelSize: 12
                        color: Theme.sub
                    }
                }
            }
        }
    }
}
