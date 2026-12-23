import QtQuick
import QtQuick.Layouts

// Une section du catalogue "Tes modules" (Free, Pro ou Premium) : badge de
// plan, sous-titre, séparateur, compteur, puis la grille de tuiles.
// Contrepartie QML de `HomeWindow._build_section_header`/`_build_module_tile`
// (`home_window.py`) — mêmes données, mêmes couleurs par thème, rendu plus
// proche de la maquette (ombres douces, animation au survol).
ColumnLayout {
    id: root

    required property var section
    required property string focusedTime
    required property string focusedSuffix
    // Remonté jusqu'à `AccueilContent.qml` quand une tuile active est ouverte.
    signal moduleOpenRequested()
    required property bool running
    signal runningToggled(bool running)

    readonly property color badgeTextColor: {
        if (section.plan === "free") return Theme.planFreeText
        if (section.plan === "pro") return Theme.planProText
        return Theme.planPremiumText
    }
    readonly property color badgeBgColor: {
        if (section.plan === "free") return Theme.planFreeBg
        if (section.plan === "pro") return Theme.planProBg
        return Theme.planPremiumBg
    }

    Layout.fillWidth: true
    Layout.topMargin: 16
    spacing: 10

    RowLayout {
        Layout.fillWidth: true
        spacing: 10

        Rectangle {
            implicitHeight: 20
            implicitWidth: badgeLabel.implicitWidth + 16
            radius: 10
            color: root.badgeBgColor

            AppText {
                id: badgeLabel
                anchors.centerIn: parent
                text: root.section.plan.toUpperCase()
                font.pixelSize: 11
                font.weight: Font.Bold
                color: root.badgeTextColor
            }
        }

        AppText {
            text: root.section.subtitle
            font.pixelSize: 13
            color: Theme.sub500
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 1
            color: Theme.divider
        }

        AppText {
            text: root.section.countLabel
            font.pixelSize: 11
            color: Theme.mute
        }
    }

    GridLayout {
        id: grid
        Layout.fillWidth: true
        readonly property real cellWidth:
            (root.width - columnSpacing * (columns - 1)) / columns

        columns: Math.max(2, Math.floor((root.width + 16) / 236))
        columnSpacing: 14
        rowSpacing: 14

        Repeater {
            model: root.section.modules

            delegate: ModuleTile {
                required property var modelData

                Layout.preferredWidth: grid.cellWidth
                Layout.minimumWidth: grid.cellWidth
                Layout.maximumWidth: grid.cellWidth
                Layout.fillHeight: true
                info: modelData
                focusedTime: root.focusedTime
                focusedSuffix: root.focusedSuffix
                onOpenRequested: root.moduleOpenRequested()
                running: root.running
                onRunningToggled: (value) => root.runningToggled(value)
            }
        }
    }
}
