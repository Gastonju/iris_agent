import QtQuick
import QtQuick.Shapes

// Écran 1 ("Découvrir") : l'iris s'ouvre (60 traits, 16 ms d'écart), puis
// les lignes arrivent — voir la passation, étape 3. Timing piloté par
// `clock` (même mécanique que `IrisRing.qml`/`AccueilContent.qml`, via
// `Theme.progress`/`Theme.easeOut`), pour rester cohérent avec le reste de
// la fenêtre principale.
Item {
    id: root
    objectName: "onboardingDiscoverScreen"

    // Poussé depuis `Onboarding.qml` (lui-même initialisé depuis Python,
    // voir `animation_preference.animations_enabled()`) : si le système a
    // désactivé les animations, l'écran apparaît directement dans son état
    // final, sans défilement (passation, section "Technique").
    property bool animationsEnabled: true
    readonly property real endClock: 3.1
    property real clock: animationsEnabled ? 0 : endClock

    // Poussé depuis Python, voir `onboarding_wizard._build_modules_payload()`.
    required property var modulesData

    // Ces modules n'existent que sous Windows : ne pas les promettre ailleurs.
    readonly property bool helpsOnThePage: modulesData.modules.some(
        module => module.ready && !["focus_guard", "planner"].includes(module.key))

    readonly property var lines: [
        {
            shown: true,
            title: Tr.translate("Il veille sur ta concentration"),
            text: Tr.translate("Il compte ton temps et te prévient quand tu décroches."),
        },
        {
            shown: root.helpsOnThePage,
            title: Tr.translate("Il t'aide là où tu travailles"),
            text: Tr.translate(
                "Corriger un texte ou un mail, résumer un PDF, expliquer une image, réviser un cours."
            ),
        },
        {
            shown: true,
            title: Tr.translate("Il garde tes échéances en vue"),
            text: Tr.translate(
                "Tes devoirs, tes examens et tes agendas Google et Outlook au même endroit."
            ),
        },
        {
            shown: true,
            title: Tr.translate("Il travaille sur ton PC"),
            text: Tr.translate(
                "Aucune image de ton écran sans ton geste. L'IA ne sert que si tu l'acceptes, module par module."
            ),
        },
    ].filter(line => line.shown)

    Component.onCompleted: {
        if (animationsEnabled) {
            introAnimation.start()
        }
    }

    NumberAnimation {
        id: introAnimation
        target: root
        property: "clock"
        from: 0
        to: root.endClock
        duration: root.endClock * 1000
    }

    // L'iris : 60 traits qui s'allument à 16 ms d'écart, puis le disque
    // central qui "s'ouvre" (révélation verticale). La maquette utilise un
    // `clip-path` CSS pour le même effet ; en QML, une hauteur masquée qui
    // grandit donne un résultat perçu équivalent pour un code bien plus
    // simple (KISS).
    Item {
        id: iris
        x: 72
        y: 118
        width: 240
        height: 240

        readonly property int tickCount: 60

        Repeater {
            model: iris.tickCount

            delegate: Item {
                id: tick
                required property int index
                readonly property real k: Theme.easeOut(
                    Theme.progress(root.clock, 0.3 + tick.index * 0.016, 0.35))

                width: iris.width
                height: iris.height
                rotation: tick.index * 360 / iris.tickCount

                Rectangle {
                    x: (tick.width - width) / 2
                    width: 4
                    height: 22
                    radius: 2
                    antialiasing: true
                    color: Theme.accent
                    opacity: 0.14 + 0.86 * tick.k
                }
            }
        }

        Item {
            id: discMask
            anchors.centerIn: parent
            width: 144
            readonly property real openK: Math.max(
                0, Math.min(1, Theme.easeOutBack(Theme.progress(root.clock, 0.2, 0.9))))
            height: Math.max(8, 144 * discMask.openK)
            clip: true

            Rectangle {
                anchors.centerIn: parent
                width: 144
                height: 144
                radius: 72
                color: Theme.tint
            }
        }

        // Logo Iris animé : le cœur apparaît, puis les 3 pétales s'ouvrent
        // en éventail avec un léger rebond, puis la fleur respire doucement
        // quelques fois (voir `Claude outputs/Iris fleur animation.html`,
        // fonction `eclore()` — mêmes étapes, rejouées avec les aides
        // `Theme.progress`/`Theme.easeOutBack` déjà utilisées sur cet écran).
        // Couleurs de marque fixes, jamais `Theme.accent` : le logo est une
        // identité visuelle, pas un élément d'interface — il ne doit pas
        // changer avec le thème (retour de Gaston, 2026-12-16).
        Item {
            id: flower
            anchors.centerIn: parent
            width: 100
            height: 100

            property real breathBase: 1
            scale: flower.breathBase

            Repeater {
                model: [
                    { angle: 0, color: "#2DD4BF" },
                    { angle: 120, color: "#14B8A6" },
                    { angle: 240, color: "#0F766E" },
                ]

                delegate: Shape {
                    id: petalShape
                    required property var modelData
                    required property int index
                    width: 100
                    height: 100
                    readonly property real openK: Theme.easeOutBack(
                        Theme.progress(root.clock, 0.4 + petalShape.index * 0.08, 0.5))
                    transform: [
                        Scale {
                            origin.x: 50
                            origin.y: 57
                            xScale: petalShape.openK
                            yScale: petalShape.openK
                        },
                        Rotation {
                            origin.x: 50
                            origin.y: 57
                            angle: petalShape.modelData.angle
                        }
                    ]

                    ShapePath {
                        fillColor: petalShape.modelData.color
                        strokeColor: "transparent"

                        PathSvg { path: "M50 57 C28 47 24 17 50 5 C76 17 72 47 50 57 Z" }
                    }
                }
            }

            Repeater {
                model: [0, 120, 240]

                delegate: Shape {
                    id: throatShape
                    required property int modelData
                    required property int index
                    width: 100
                    height: 100
                    readonly property real openK: Theme.easeOutBack(
                        Theme.progress(root.clock, 0.85 + throatShape.index * 0.08, 0.35))
                    transform: [
                        Scale {
                            origin.x: 50
                            origin.y: 57
                            xScale: throatShape.openK
                            yScale: throatShape.openK
                        },
                        Rotation {
                            origin.x: 50
                            origin.y: 57
                            angle: throatShape.modelData
                        }
                    ]

                    ShapePath {
                        fillColor: "#F59E0B"
                        strokeColor: "transparent"

                        PathSvg { path: "M50 57 C43 49 43 39 50 29 C57 39 57 49 50 57 Z" }
                    }
                }
            }

            Rectangle {
                x: 50 - 6
                y: 57 - 6
                width: 12
                height: 12
                radius: 6
                color: "#F59E0B"
                scale: Theme.easeOutBack(Theme.progress(root.clock, 0.25, 0.35))
            }

            // Respiration finale, en boucle finie (comme l'ancien clin d'œil
            // qu'elle remplace : jamais infinie, une animation sans fin
            // redessinerait la fenêtre en continu pour rien).
            SequentialAnimation {
                running: root.clock >= 1.5 && root.animationsEnabled
                loops: 3
                NumberAnimation {
                    target: flower
                    property: "breathBase"
                    to: 1.035
                    duration: 900
                    easing.type: Easing.InOutSine
                }
                NumberAnimation {
                    target: flower
                    property: "breathBase"
                    to: 1
                    duration: 900
                    easing.type: Easing.InOutSine
                }
            }
        }
    }

    Column {
        x: 392
        y: 50
        width: root.width - 56 - 392
        spacing: 14

        AppText {
            width: parent.width
            text: Tr.translate("Bienvenue sur Iris")
            font.pixelSize: 32
            font.weight: Font.Bold
            opacity: Theme.easeOut(Theme.progress(root.clock, 0.5, 0.5))
        }

        AppText {
            width: parent.width
            wrapMode: Text.WordWrap
            color: Theme.sub
            font.pixelSize: 14
            text: Tr.translate(
                "Un assistant qui reste en arrière-plan sur ton ordinateur et t'aide au bon moment."
            )
            opacity: Theme.easeOut(Theme.progress(root.clock, 0.7, 0.5))
        }

        Column {
            width: parent.width
            spacing: 18
            topPadding: 10

            Repeater {
                model: root.lines

                delegate: Row {
                    id: lineDelegate
                    required property int index
                    required property var modelData
                    readonly property real k: Theme.easeOut(
                        Theme.progress(root.clock, 1.1 + lineDelegate.index * 0.5, 0.5))

                    width: parent.width
                    spacing: 14
                    opacity: lineDelegate.k
                    x: (1 - lineDelegate.k) * 24

                    Rectangle {
                        width: 28
                        height: 28
                        radius: 14
                        color: Theme.tint

                        AppText {
                            anchors.centerIn: parent
                            text: String(lineDelegate.index + 1)
                            color: Theme.accent
                            font.pixelSize: 13
                            font.weight: Font.Bold
                        }
                    }

                    Column {
                        width: parent.width - 42
                        spacing: 3

                        AppText {
                            width: parent.width
                            wrapMode: Text.WordWrap
                            text: lineDelegate.modelData.title
                            font.pixelSize: 15
                            font.weight: Font.Bold
                        }

                        AppText {
                            width: parent.width
                            wrapMode: Text.WordWrap
                            text: lineDelegate.modelData.text
                            color: Theme.sub
                            font.pixelSize: 13
                        }
                    }
                }
            }
        }
    }
}
