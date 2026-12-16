import QtQuick

// Interrupteur animé (affichage uniquement, voir `ModuleTile.qml` : même
// comportement que le `ToggleSwitch` Qt Widgets de la grille catalogue
// aujourd'hui — visuellement cliquable, mais rien n'y est encore branché
// côté activation réelle d'un module).
Rectangle {
    id: root

    property bool checked: false
    property string label

    function flip() {
        checked = !checked
    }

    implicitWidth: 44
    implicitHeight: 24
    radius: 12
    color: checked ? Theme.accent : Theme.mute200
    activeFocusOnTab: true
    border.width: activeFocus ? 2 : 0
    border.color: Theme.ink

    Accessible.role: Accessible.CheckBox
    Accessible.name: root.label
    Accessible.checked: root.checked
    Accessible.onPressAction: root.flip()
    Keys.onSpacePressed: root.flip()

    Behavior on color {
        ColorAnimation { duration: 220 }
    }

    Rectangle {
        width: 18
        height: 18
        radius: 9
        y: 3
        x: root.checked ? root.width - width - 3 : 3
        color: Theme.accentText

        Behavior on x {
            NumberAnimation { duration: 260; easing.type: Easing.OutBack }
        }
    }

    HoverHandler {
        cursorShape: Qt.PointingHandCursor
    }

    TapHandler {
        onTapped: root.flip()
    }
}
