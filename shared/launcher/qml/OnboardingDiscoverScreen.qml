import QtQuick

// Écran 1 ("Découvrir") : l'iris s'ouvre (60 traits, 16 ms d'écart), puis
// trois lignes arrivent — voir la passation, étape 3. Timing piloté par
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
    readonly property real endClock: 2.6
    property real clock: animationsEnabled ? 0 : endClock

    readonly property var lines: [
        {
            title: Tr.translate("Il regarde la fenêtre active"),
            text: Tr.translate(
                "Son titre et le nom de l'application. Pas d'image de ton écran."
            ),
        },
        {
            title: Tr.translate("Il reconnaît les distractions"),
            text: Tr.translate(
                "Avec des règles sur ton PC, et l'IA seulement si tu l'acceptes."
            ),
        },
        {
            title: Tr.translate("Il te prévient"),
            text: Tr.translate(
                "Une petite alerte en haut de l'écran, et tu choisis quoi faire."
            ),
        },
    ]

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

                Rectangle {
                    id: glanceDot
                    readonly property real restX: (parent.width - width) / 2
                    width: 56
                    height: 56
                    radius: 28
                    color: Theme.accent
                    anchors.verticalCenter: parent.verticalCenter
                    x: glanceDot.restX

                    // Clin d'œil décoratif une fois l'iris ouvert, en boucle
                    // finie (jamais infinie, voir `IrisRing.qml` : une
                    // animation sans fin redessinerait la fenêtre en continu
                    // pour rien).
                    SequentialAnimation {
                        running: root.clock >= 1.1 && root.animationsEnabled
                        loops: 2
                        NumberAnimation {
                            target: glanceDot
                            property: "x"
                            to: glanceDot.restX + 14
                            duration: 500
                            easing.type: Easing.InOutSine
                        }
                        NumberAnimation {
                            target: glanceDot
                            property: "x"
                            to: glanceDot.restX - 10
                            duration: 500
                            easing.type: Easing.InOutSine
                        }
                        NumberAnimation {
                            target: glanceDot
                            property: "x"
                            to: glanceDot.restX
                            duration: 400
                            easing.type: Easing.InOutSine
                        }
                    }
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
                "Un assistant qui reste en arrière-plan sur ton ordinateur. Quand tu " +
                "décroches, il te le dit et t'aide à reprendre."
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
