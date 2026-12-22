import QtQuick
import QtQuick.Layouts

// Carte "Journal du jour" (écran "Bilan", "Aujourd'hui" seulement) : un événement
// par alerte envoyée ou verdict IA rendu. Plate et bordée (pas Card.qml, qui ombre
// toujours) : le reste de l'écran "Bilan" est volontairement plat, voir
// shared/launcher/home_window.py (toutes ses Card(...) y passent shadow=False).
Rectangle {
    id: root
    objectName: "eventJournal"

    property string titleText: ""
    property string emptyLabel: ""
    property var events: []

    color: Theme.card
    border.color: Theme.line
    border.width: 1
    radius: 14

    implicitHeight: column.implicitHeight + 32

    ColumnLayout {
        id: column
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: 18
        anchors.rightMargin: 18
        anchors.topMargin: 16
        spacing: 10

        AppText {
            text: root.titleText
            font.pixelSize: 13
            font.bold: true
            color: Theme.sub
        }

        AppText {
            visible: root.events.length === 0
            text: root.emptyLabel
            font.pixelSize: 12
            color: Theme.mute
        }

        Repeater {
            model: root.events

            delegate: RowLayout {
                id: row
                required property var modelData
                Layout.fillWidth: true
                spacing: 10

                AppText {
                    text: row.modelData.time
                    font.pixelSize: 11
                    color: Theme.mute
                    Layout.preferredWidth: 40
                }

                Rectangle {
                    implicitWidth: pillRow.implicitWidth + 22
                    implicitHeight: pillRow.implicitHeight + 10
                    radius: 20
                    color: Theme.bg

                    RowLayout {
                        id: pillRow
                        anchors.centerIn: parent
                        spacing: 6

                        Rectangle {
                            width: 6
                            height: 6
                            radius: 3
                            color: row.modelData.dotColor
                        }

                        AppText {
                            text: row.modelData.kindLabel
                            font.pixelSize: 11
                            font.bold: true
                            color: Theme.sub
                        }
                    }
                }

                AppText {
                    id: appLabel
                    text: row.modelData.appLabel
                    font.pixelSize: 12
                    font.bold: true
                    color: Theme.ink700
                    elide: Text.ElideRight
                    // Un titre de fenêtre réel (titre d'onglet/vidéo) est de longueur
                    // non bornée — bornée ici pour qu'une seule ligne longue ne force
                    // jamais toute la fenêtre à s'élargir (retour de Gaston,
                    // 2026-12-15 : barre de défilement horizontale inutilisable au
                    // tactile).
                    Layout.maximumWidth: 340
                    Layout.fillWidth: true

                    HoverHandler {
                        id: appHover
                    }

                    Rectangle {
                        anchors.bottom: parent.top
                        anchors.left: parent.left
                        anchors.bottomMargin: 6
                        visible: appHover.hovered && appLabel.truncated
                        width: tip.implicitWidth + 16
                        height: 26
                        radius: 8
                        color: Theme.ink
                        z: 10

                        AppText {
                            id: tip
                            anchors.centerIn: parent
                            text: appLabel.text
                            font.pixelSize: 12
                            color: Theme.card
                        }
                    }
                }

                Item {
                    Layout.fillWidth: true
                }
            }
        }
    }
}
