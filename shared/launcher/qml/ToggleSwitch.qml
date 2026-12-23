import QtQuick

// Interrupteur animé : `toggled` n'est émis que sur une action de l'utilisateur.
Rectangle {
    id: root

    property bool checked: false
    property string label
    signal toggled(bool checked)

    function flip() {
        checked = !checked
        toggled(checked)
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
