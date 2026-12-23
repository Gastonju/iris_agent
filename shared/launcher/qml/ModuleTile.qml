import QtQuick
import QtQuick.Layouts

// Tuile de module du catalogue "Tes modules". Même logique que l'écran
// d'accueil réel (`HomeWindow._build_module_tile`) : "En cours" avec
// interrupteur, sinon "Bientôt disponible", un cadenas si le plan ne
// l'inclut pas, et "M'avertir" — mais rendu avec la carte à ombre douce et
// l'animation au survol de la maquette (`Card.qml`, `hoverLift`).
Card {
    id: root

    required property var info
    property string focusedTime
    property string focusedSuffix
    // État réel de Focus Guard (seul module actif) et demande de bascule.
    property bool running: true
    signal runningToggled(bool running)
    // Émis quand "Ouvrir" (module actif) est cliqué — jamais pour
    // "M'avertir", qui n'est encore câblé à rien côté réel non plus.
    signal openRequested()

    readonly property bool active: info.state === "active"
    readonly property bool locked: info.state === "locked"

    radius: 18
    padding: 17
    spacing: 4
    bordered: true
    hoverLift: true
    Layout.minimumHeight: 192

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Rectangle {
            implicitWidth: 48
            implicitHeight: 48
            radius: 13
            color: root.active ? Theme.tintActive : Theme.inactiveTint

            Icon {
                anchors.centerIn: parent
                name: root.info.icon
                size: 24
                color: root.active ? Theme.accent : Theme.inactiveAccent
            }
        }

        ColumnLayout {
            Layout.alignment: Qt.AlignVCenter
            spacing: 2

            RowLayout {
                spacing: 6

                Rectangle {
                    visible: root.active
                    implicitWidth: 7
                    implicitHeight: 7
                    radius: 3.5
                    color: root.running ? Theme.green : Theme.mute

                    SequentialAnimation on opacity {
                        loops: Animation.Infinite
                        running: root.active && root.running
                        NumberAnimation { to: 0.3; duration: 600 }
                        NumberAnimation { to: 1; duration: 600 }
                    }
                }

                AppText {
                    text: !root.active ? Tr.translate("Bientôt disponible")
                        : root.running ? Tr.translate("En cours") : Tr.translate("En pause")
                    font.pixelSize: 11
                    font.weight: Font.DemiBold
                    color: root.active && root.running ? Theme.greenDark : Theme.mute
                }
            }
        }

        Item {
            Layout.fillWidth: true
        }

        Icon {
            visible: root.locked
            name: "lock"
            size: 16
            color: Theme.inactiveIcon
        }

        ToggleSwitch {
            visible: !root.locked
            objectName: "moduleToggle"
            checked: root.active && root.running
            enabled: root.active
            onToggled: (checked) => root.runningToggled(checked)
            label: Tr.translate("Activer") + " " + root.info.name
        }
    }

    Item {
        Layout.preferredHeight: 4
    }

    AppText {
        text: root.info.name
        font.pixelSize: 15
        font.weight: Font.DemiBold
    }

    AppText {
        Layout.fillWidth: true
        text: root.info.tagline
        wrapMode: Text.WordWrap
        font.pixelSize: 12
        lineHeight: 1.25
        color: Theme.sub500
    }

    Item {
        Layout.fillHeight: true
    }

    RowLayout {
        visible: root.active
        spacing: 6

        AppText {
            text: root.focusedTime
            font.pixelSize: 13
            font.weight: Font.DemiBold
            color: Theme.accent
        }

        AppText {
            text: root.focusedSuffix
            font.pixelSize: 11
            color: Theme.mute
        }

        Item {
            Layout.fillWidth: true
        }
    }

    AppButton {
        Layout.fillWidth: true
        variant: root.active ? "primary" : "outline"
        text: root.active ? Tr.translate("Ouvrir") : Tr.translate("M'avertir")
        onClicked: if (root.active) root.openRequested()
    }
}
