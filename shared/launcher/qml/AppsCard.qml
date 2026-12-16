import QtQuick
import QtQuick.Layouts

// Répartition par application, avec barres qui se remplissent.
Card {
    id: root

    property string title
    property var rows: []
    property real clock: 0

    padding: 20

    AppText {
        text: root.title
        font.pixelSize: 16
        font.weight: Font.DemiBold
    }

    Repeater {
        model: root.rows

        delegate: ColumnLayout {
            id: line
            required property var modelData

            Layout.fillWidth: true
            spacing: 6

            RowLayout {
                Layout.fillWidth: true

                AppText {
                    Layout.fillWidth: true
                    text: line.modelData.name
                    elide: Text.ElideRight
                }

                AppText {
                    text: line.modelData.time
                    color: Theme.mute
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 6
                radius: 3
                color: Theme.soft

                Rectangle {
                    height: 6
                    radius: 3
                    color: line.modelData.color
                    width: parent.width * line.modelData.share
                           * Theme.easeOut(Theme.progress(root.clock, 0.35, 0.9))
                }
            }
        }
    }

    Item {
        Layout.fillHeight: true
    }
}
