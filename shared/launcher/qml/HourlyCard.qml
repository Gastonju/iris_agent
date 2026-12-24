import QtQuick
import QtQuick.Layouts

// Histogramme "Concentration par heure" avec info-bulle au survol.
// `hours[].value` est une fraction 0..1 (même contrat que
// `DailySummaryView.hourly_bars` côté Python, jamais une couleur figée par
// barre : seule la "nature" (tone) voyage, résolue ici via `Theme`).
Card {
    id: root

    required property var hours
    property real clock: 0

    function toneColor(tone) {
        const tones = {
            "low": Theme.tealLighter,
            "mid": Theme.tealLight,
            "high": Theme.accent,
            "distracted": Theme.amber,
            "empty": Theme.trackBg
        }
        return tones[tone] ?? Theme.soft
    }

    component Legend: Row {
        id: legend
        property color swatch
        property string caption
        spacing: 6

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: 10
            height: 10
            radius: 3
            color: legend.swatch
        }

        AppText {
            text: legend.caption
            font.pixelSize: 13
            color: Theme.mute
        }
    }

    spacing: 16

    RowLayout {
        Layout.fillWidth: true
        spacing: 14

        AppText {
            Layout.fillWidth: true
            text: Tr.translate("Concentration par heure")
            font.pixelSize: 16
            font.weight: Font.DemiBold
        }

        Legend { swatch: Theme.tealLight; caption: Tr.translate("concentré") }
        Legend { swatch: Theme.amber; caption: Tr.translate("distrait") }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Repeater {
            model: root.hours

            delegate: Item {
                id: slot
                required property var modelData
                required property int index
                readonly property real k: Theme.progress(root.clock, 0.15 + index * 0.06, 0.75)
                // Le graphique est centré sur l'heure en cours.
                readonly property bool isNow: index === Math.floor(root.hours.length / 2)

                Layout.fillWidth: true
                Layout.preferredWidth: 1
                implicitHeight: 190
                // Au survol, la bulle déborde souvent à droite de sa barre —
                // sans ça, la barre suivante (dessinée après dans le
                // Repeater) la recouvrirait partiellement.
                z: barHover.hovered ? 1 : 0

                Rectangle {
                    id: bar
                    anchors.bottom: hourLabel.top
                    anchors.bottomMargin: 8
                    width: parent.width
                    height: slot.modelData.value * 150 * Theme.easeOutBack(slot.k)
                    radius: 8
                    color: root.toneColor(slot.modelData.tone)
                    opacity: barHover.hovered ? 0.82 : 1
                }

                AppText {
                    id: hourLabel
                    anchors.bottom: parent.bottom
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: slot.modelData.label
                    font.pixelSize: 12
                    font.weight: slot.isNow ? Font.Bold : Font.Normal
                    color: slot.isNow ? Theme.accent : Theme.mute
                }

                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: bar.top
                    anchors.bottomMargin: barHover.hovered ? 6 : 2
                    width: tip.implicitWidth + 16
                    height: 26
                    radius: 8
                    color: Theme.ink
                    opacity: barHover.hovered ? 1 : 0
                    visible: opacity > 0

                    Behavior on opacity {
                        NumberAnimation { duration: 140 }
                    }

                    AppText {
                        id: tip
                        anchors.centerIn: parent
                        text: slot.modelData.tip
                        font.pixelSize: 12
                        color: Theme.card
                    }
                }

                HoverHandler {
                    id: barHover
                }
            }
        }
    }
}
