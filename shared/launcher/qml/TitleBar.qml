import QtQuick

// Barre de titre personnalisée (logo, nom, boutons système), portage QML de
// l'ancien `shared/launcher/widgets.py::TitleBar`. La fenêtre hôte
// (`HomeWindow`) n'a pas de chrome natif (`FramelessWindowHint`) : le
// glissé-déplacer et le double-clic (agrandir/restaurer) doivent démarrer
// côté Python (`QWindow.startSystemMove()`), QML n'ayant pas accès à cette
// fenêtre top-level — même principe que `Onboarding.qml`/`WindowBridge`
// (voir `qml_title_bar_widget.py`).
Item {
    id: root
    objectName: "titleBar"

    property string titleText: ""
    property string subtitleText: ""
    // Poussé depuis Python après coup (`TitleBarQmlWidget.sync_maximize_icon`) :
    // l'état agrandi peut changer sans passer par le bouton (Aero Snap,
    // barre des tâches, `showMaximized()` au tout premier lancement).
    property bool maximized: false

    readonly property int buttonWidth: 44
    readonly property int buttonHeight: 30

    implicitHeight: 42

    Rectangle {
        anchors.fill: parent
        color: Theme.card
    }

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 1
        color: Theme.line
    }

    // Zone de glissé-déplacer : posée avant (donc derrière) les deux `Row`
    // ci-dessous, qui restent cliquables par-dessus (ordre de z QtQuick : un
    // enfant déclaré après reçoit l'évènement en premier — voir `Onboarding.qml`).
    MouseArea {
        anchors.fill: parent
        onPressed: WindowBridge.requestMove()
        onDoubleClicked: WindowBridge.requestMaximizeToggle()
    }

    Row {
        anchors.left: parent.left
        anchors.leftMargin: 14
        anchors.verticalCenter: parent.verticalCenter
        spacing: 9

        // Logo Iris : couleurs de marque fixes (`IconBridge.flowerDataUri`),
        // jamais `Theme` — il ne doit pas changer avec le thème (retour de
        // Gaston, 2026-12-16).
        Image {
            width: 22
            height: 22
            anchors.verticalCenter: parent.verticalCenter
            sourceSize.width: 22
            sourceSize.height: 22
            fillMode: Image.PreserveAspectFit
            smooth: true
            source: IconBridge.flowerDataUri()
        }

        AppText {
            text: root.titleText
            color: Theme.ink
            font.pixelSize: 12
            font.weight: Font.Bold
            anchors.verticalCenter: parent.verticalCenter
        }

        AppText {
            text: root.subtitleText
            color: Theme.mute
            font.pixelSize: 11
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    Row {
        anchors.right: parent.right
        anchors.rightMargin: 4
        anchors.verticalCenter: parent.verticalCenter
        spacing: 9

        Rectangle {
            width: root.buttonWidth
            height: root.buttonHeight
            color: minimizeHover.hovered ? Theme.mute100 : "transparent"

            Icon {
                anchors.centerIn: parent
                name: "window_minimize"
                color: Theme.sub500
                size: 11
            }

            HoverHandler { id: minimizeHover }
            TapHandler { onTapped: WindowBridge.requestMinimize() }
        }

        Rectangle {
            width: root.buttonWidth
            height: root.buttonHeight
            color: maximizeHover.hovered ? Theme.mute100 : "transparent"

            Icon {
                anchors.centerIn: parent
                name: root.maximized ? "window_restore" : "window_maximize"
                color: Theme.sub500
                size: 11
            }

            HoverHandler { id: maximizeHover }
            TapHandler { onTapped: WindowBridge.requestMaximizeToggle() }
        }

        Rectangle {
            width: root.buttonWidth
            height: root.buttonHeight
            // Rouge fixe (convention Windows du bouton fermer), pas une
            // couleur du thème — même constante que l'ancien widget
            // (`CLOSE_BUTTON_HOVER_BG`).
            color: closeHover.hovered ? "#E81123" : "transparent"

            Icon {
                anchors.centerIn: parent
                name: "window_close"
                color: Theme.sub500
                size: 11
            }

            HoverHandler { id: closeHover }
            TapHandler { onTapped: WindowBridge.requestClose() }
        }
    }
}
