import QtQuick

// Barre latérale de navigation (direction de design "Cockpit"), portage QML
// de l'ancien `shared/launcher/widgets.py::Sidebar`. Posée une fois par
// ouverture/reconstruction de la fenêtre (voir `qml_sidebar_widget.py`) :
// `HomeWindow._navigate` reconstruit toute la fenêtre à chaque clic de nav,
// donc `navItems` arrive déjà avec le bon état `active` — pas besoin de
// liaison réactive à l'écran actif ici.
Item {
    id: root
    objectName: "sidebar"

    // Entrées `{ iconKey, label, screenKey, active }` (voir
    // `HomeWindow._build_sidebar`). `screenKey` vide = entrée non cliquable
    // (écran pas encore construit), comme dans l'ancien widget.
    property var navItems: []
    property string surveillanceLabel: ""
    property bool surveillanceActive: true
    property string planBadgeLabel: ""
    property string planName: ""
    property string planDescription: ""
    property string upgradeLabel: ""

    readonly property int navItemHeight: 36

    signal navRequested(string screenKey)

    implicitWidth: 232

    Rectangle {
        anchors.fill: parent
        color: Theme.card
    }

    // Bordure droite seule (pas de `border.*` sur le fond : il couvrirait
    // les 4 côtés).
    Rectangle {
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        width: 1
        color: Theme.line
    }

    Column {
        id: navColumn
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 18
        spacing: 2

        Repeater {
            model: root.navItems

            delegate: Rectangle {
                id: navItem
                required property var modelData
                readonly property bool active: navItem.modelData.active

                width: navColumn.width
                height: root.navItemHeight
                radius: 9
                color: navItem.active
                    ? Theme.tintActive
                    : (mouseArea.containsMouse ? Theme.mute100 : "transparent")

                Row {
                    anchors.fill: parent
                    anchors.leftMargin: 15
                    anchors.rightMargin: 11
                    spacing: 11

                    Icon {
                        name: navItem.modelData.iconKey
                        color: navItem.active ? Theme.accent : Theme.sub500
                        size: 17
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    AppText {
                        text: navItem.modelData.label
                        color: navItem.active ? Theme.accent : Theme.sub500
                        font.pixelSize: 13
                        font.weight: navItem.active ? Font.Bold : Font.Normal
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }

                MouseArea {
                    id: mouseArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    enabled: navItem.modelData.screenKey !== ""
                    onClicked: root.navRequested(navItem.modelData.screenKey)
                }
            }
        }

        Item {
            width: 1
            height: 16
        }

        Row {
            spacing: 8
            leftPadding: 4

            Rectangle {
                width: 7
                height: 7
                radius: 3
                color: root.surveillanceActive ? Theme.green : Theme.mute
                anchors.verticalCenter: parent.verticalCenter
            }

            AppText {
                text: root.surveillanceLabel
                color: Theme.sub500
                font.pixelSize: 11
            }
        }
    }

    Rectangle {
        id: planCard
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 18
        height: planColumn.implicitHeight + 28
        radius: 12
        color: Theme.accent

        Column {
            id: planColumn
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 14
            spacing: 2

            AppText {
                text: root.planBadgeLabel.toUpperCase()
                color: Theme.tealPale
                font.pixelSize: 10
                font.weight: Font.Bold
            }

            AppText {
                text: root.planName
                color: Theme.accentText
                font.pixelSize: 16
                font.weight: Font.Bold
            }

            AppText {
                width: parent.width
                text: root.planDescription
                color: Theme.tealSurfaceBorderStrong
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }

            Item {
                width: 1
                height: 5
            }

            Rectangle {
                width: parent.width
                height: 32
                radius: 8
                color: Theme.accentText

                AppText {
                    anchors.centerIn: parent
                    text: root.upgradeLabel
                    color: Theme.accent
                    font.pixelSize: 12
                    font.weight: Font.Bold
                }
            }
        }
    }
}
