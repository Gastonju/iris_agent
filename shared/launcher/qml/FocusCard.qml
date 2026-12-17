import QtQuick
import QtQuick.Layouts

// Carte "Concentration aujourd'hui" : iris, temps cumulés et Pomodoro.
Card {
    id: root

    required property var summary
    property real clock: 0

    component StatBox: Rectangle {
        id: box
        property string value
        property string caption
        property color valueColor

        Layout.fillWidth: true
        Layout.preferredWidth: 1
        implicitHeight: 66
        radius: 14

        Column {
            anchors.centerIn: parent

            AppText {
                anchors.horizontalCenter: parent.horizontalCenter
                text: box.value
                font.pixelSize: 20
                font.weight: Font.Bold
                color: box.valueColor
            }

            AppText {
                anchors.horizontalCenter: parent.horizontalCenter
                text: box.caption
                font.pixelSize: 13
                color: Theme.sub
            }
        }
    }

    spacing: 18

    AppText {
        text: Tr.translate("Concentration aujourd'hui")
        font.pixelSize: 16
        font.weight: Font.DemiBold
    }

    IrisRing {
        Layout.alignment: Qt.AlignHCenter
        percent: root.summary.focusPercent
        clock: root.clock
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 10

        StatBox {
            value: root.summary.focusedTime
            caption: Tr.translate("concentré")
            valueColor: Theme.accent
            color: Theme.tint
        }

        StatBox {
            value: root.summary.distractedTime
            caption: Tr.translate("distrait")
            valueColor: Theme.amberText
            color: Theme.amberBg
        }
    }

    Rectangle {
        Layout.fillWidth: true
        implicitHeight: 60
        radius: 14
        color: Theme.soft

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 14
            anchors.rightMargin: 14
            spacing: 12

            ColumnLayout {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                spacing: 1

                AppText {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    text: Tr.translateFormat(
                        "Pomodoro · cycle {cycle} sur {total}",
                        {"cycle": root.summary.pomodoroCycle, "total": root.summary.pomodoroTotal}
                    )
                    font.weight: Font.DemiBold
                }

                AppText {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    text: Tr.translateFormat(
                        "Pause dans {minutes} min", {"minutes": root.summary.minutesToBreak}
                    )
                    font.pixelSize: 13
                    color: Theme.sub
                }
            }
        }
    }

    Item {
        Layout.fillHeight: true
    }
}
