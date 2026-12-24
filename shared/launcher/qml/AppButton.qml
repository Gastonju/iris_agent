import QtQuick

// Bouton : survol, appui, clavier (Tab, Entrée, Espace).
Rectangle {
    id: root

    property alias text: label.text
    property string variant: "outline" // "primary", "outline", "dark" ou "ghost"
    signal clicked

    implicitWidth: label.implicitWidth + 32
    implicitHeight: 44
    radius: 12
    color: variant === "primary" ? Theme.accent
         : variant === "dark" ? Theme.ink
         : variant === "ghost" ? "transparent"
         : Theme.card
    border.width: variant === "outline" ? 1 : 0
    border.color: Theme.line
    activeFocusOnTab: true
    scale: tap.pressed ? 0.97 : 1
    opacity: enabled ? 1 : 0.4

    Behavior on scale {
        NumberAnimation { duration: 120 }
    }

    transform: Translate {
        y: hover.hovered ? -1 : 0
    }

    Accessible.role: Accessible.Button
    Accessible.name: root.text
    Accessible.onPressAction: root.clicked()
    Keys.onReturnPressed: root.clicked()
    Keys.onSpacePressed: root.clicked()

    Rectangle {
        anchors.fill: parent
        anchors.margins: -3
        radius: root.radius + 3
        color: "transparent"
        border.width: 2
        border.color: Theme.accent
        visible: root.activeFocus
    }

    AppText {
        id: label
        anchors.centerIn: parent
        font.weight: Font.DemiBold
        color: root.variant === "primary" ? Theme.accentText
             : root.variant === "dark" ? Theme.card
             : root.variant === "ghost" ? Theme.sub
             : Theme.ink
    }

    HoverHandler {
        id: hover
        cursorShape: Qt.PointingHandCursor
    }

    TapHandler {
        id: tap
        onTapped: root.clicked()
    }
}
