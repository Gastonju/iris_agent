import QtQuick
import QtQuick.Layouts

// Contenu QML de l'écran "Accueil" : anneau de concentration, courbe horaire
// et répartition par application. Embarqué dans `HomeWindow` via un
// `QQuickWidget` (voir `shared/launcher/qml_accueil_widget.py`) — la barre
// de titre, la sidebar et le catalogue de modules restent en widgets Qt
// pour cette étape (changement à portée réduite, voir `.claude/registry.md`).
Item {
    id: root

    // Même forme que `qml_data_adapter.build_home_payload()` : summary,
    // hours, productiveApps, distractions, distractionCount.
    required property var home
    // `true` quand l'animation d'entrée a déjà joué une fois dans cette
    // fenêtre (évite de la relancer à chaque rafraîchissement silencieux
    // des données, toutes les 15 s — voir `HomeWindow._refresh_live_data`).
    property bool skipIntro: false
    property real clock: skipIntro ? 2 : 0

    implicitHeight: layout.implicitHeight

    function replay() {
        root.clock = 0
        intro.restart()
    }

    Component.onCompleted: {
        if (!skipIntro) {
            intro.start()
        }
    }

    NumberAnimation {
        id: intro
        target: root
        property: "clock"
        from: 0
        to: 2
        duration: 2000
    }

    ColumnLayout {
        id: layout
        width: root.width
        spacing: 16

        RowLayout {
            Layout.fillWidth: true

            Item {
                Layout.fillWidth: true
            }

            AppButton {
                text: "Rejouer l'animation"
                onClicked: root.replay()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 20

            FocusCard {
                Layout.preferredWidth: 312
                Layout.minimumWidth: 312
                Layout.maximumWidth: 312
                Layout.fillHeight: true
                hoverLift: true
                summary: root.home.summary
                clock: root.clock
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 20

                HourlyCard {
                    Layout.fillWidth: true
                    hoverLift: true
                    hours: root.home.hours
                    clock: root.clock
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 20

                    AppsCard {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredWidth: 1
                        hoverLift: true
                        title: "Applications productives"
                        rows: root.home.productiveApps
                        clock: root.clock
                    }

                    AppsCard {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredWidth: 1
                        hoverLift: true
                        title: root.home.distractionCount + " distractions interceptées"
                        rows: root.home.distractions
                        clock: root.clock
                    }
                }
            }
        }
    }
}
