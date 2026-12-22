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
    // hours, productiveApps, distractions, distractionCount, catalog.
    required property var home
    // Remonté depuis une tuile active du catalogue (voir `ModuleTile.qml`) —
    // `HomeWindow` s'en sert pour naviguer vers l'écran "Bilan", comme le
    // faisait le bouton "Ouvrir" en widgets Qt.
    signal moduleOpenRequested()
    signal focusGuardToggled(bool running)
    // `true` quand l'animation d'entrée a déjà joué une fois dans cette
    // fenêtre (évite de la relancer à chaque rafraîchissement silencieux
    // des données, toutes les 15 s — voir `HomeWindow._refresh_live_data`).
    property bool skipIntro: false
    property real clock: skipIntro ? 2 : 0

    implicitHeight: layout.implicitHeight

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
            spacing: 20

            FocusCard {
                Layout.preferredWidth: 312
                Layout.minimumWidth: 312
                Layout.maximumWidth: 312
                Layout.fillHeight: true
                summary: root.home.summary
                clock: root.clock
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 20

                HourlyCard {
                    Layout.fillWidth: true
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
                        title: Tr.translate("Applications productives")
                        rows: root.home.productiveApps
                        clock: root.clock
                    }

                    AppsCard {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredWidth: 1
                        title: root.home.distractionCount === 1
                            ? Tr.translate("1 distraction interceptée")
                            : Tr.translateFormat("{n} distractions interceptées", {"n": root.home.distractionCount})
                        rows: root.home.distractions
                        clock: root.clock
                    }
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.topMargin: 28
            spacing: 2

            AppText {
                text: Tr.translate("Tes modules")
                font.pixelSize: 15
                font.weight: Font.DemiBold
            }

            AppText {
                text: root.home.catalog.totalLabel
                font.pixelSize: 12
                color: Theme.mute
            }
        }

        Repeater {
            model: root.home.catalog.sections

            delegate: CatalogueSection {
                required property var modelData

                Layout.fillWidth: true
                section: modelData
                focusedTime: root.home.catalog.focusedTimeLabel
                focusedSuffix: root.home.catalog.focusedSuffix
                onModuleOpenRequested: root.moduleOpenRequested()
                running: root.home.catalog.running
                onRunningToggled: (value) => root.focusGuardToggled(value)
            }
        }

        // Marge de respiration : `root.implicitHeight` fixe exactement la
        // hauteur du `QQuickWidget` qui héberge cette scène (voir
        // `qml_accueil_widget.py::_sync_height_to_content`), donc sans elle
        // l'ombre portée (`RectangularShadow`, `Card.qml`) des tuiles de la
        // dernière rangée du catalogue n'a nulle part où déborder et se
        // retrouve rognée net par le bord inférieur de la fenêtre QtQuick.
        Item {
            Layout.preferredHeight: 32
        }
    }
}
