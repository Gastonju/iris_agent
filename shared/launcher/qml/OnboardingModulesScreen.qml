import QtQuick

// Écran 2 ("Les modules") : liste des modules par plan à gauche, scène
// du module sélectionné à droite, avec nom/état/plan/explication en
// dessous. Passage automatique toutes les 8 s, sans pause au survol ni au
// focus clavier (retour de Gaston, 2026-12-17 : le compte à rebours
// continue, où que soit la souris — voir la passation, étape 3).
Item {
    id: root
    objectName: "onboardingModulesScreen"

    // Poussé depuis Python, voir `onboarding_wizard._build_modules_payload()` —
    // `module_catalog.build_catalog()` reste la seule source de vérité.
    required property var modulesData
    property bool animationsEnabled: true
    property int selectedIndex: 0

    // Une scène par module prêt (voir la passation : "chaque module du
    // catalogue a sa scène") ; `placeholderScene` reste le repli pour les
    // modules dont la scène n'est pas encore construite.
    readonly property var scenesByKey: ({
        "focus_guard": focusGuardScene,
        "writing_coach": writingCoachScene,
        "planner": plannerScene,
        "email_coach": emailCoachScene,
        "tutor": tutorScene,
        "article_reader": articleReaderScene,
        "portfolio": portfolioScene,
        "finance_tracker": financeTrackerScene,
        "autonomous_actions": autonomousActionsScene,
        "meeting_prep": meetingPrepScene,
        "call_assistant": callAssistantScene,
    })

    readonly property var flatModules: modulesData.modules ? modulesData.modules : []
    readonly property var current: root.flatModules.length > root.selectedIndex
        ? root.flatModules[root.selectedIndex] : null

    function advanceSelection() {
        if (root.flatModules.length === 0) {
            return
        }
        root.selectedIndex = (root.selectedIndex + 1) % root.flatModules.length
    }

    function selectModule(index) {
        root.selectedIndex = index
    }

    // Un clic donne ses 8 s entières au module choisi, sinon le précédent
    // compte à rebours coupait son animation.
    onSelectedIndexChanged: advanceTimer.restart()

    Timer {
        id: advanceTimer
        objectName: "advanceTimer"
        interval: 8000
        running: true
        repeat: true
        onTriggered: root.advanceSelection()
    }

    // Liste des modules, groupée par plan (Free, Pro, Premium).
    Column {
        id: moduleList
        x: 20
        y: 4
        width: 236

        Repeater {
            model: root.modulesData.groups ? root.modulesData.groups : []

            delegate: Column {
                id: groupDelegate
                required property var modelData
                width: moduleList.width

                AppText {
                    text: groupDelegate.modelData.planLabel
                    font.pixelSize: 13
                    font.weight: Font.Bold
                    color: Theme.sub
                    bottomPadding: 4
                }

                Repeater {
                    model: groupDelegate.modelData.modules

                    delegate: Rectangle {
                        id: pill
                        required property var modelData
                        readonly property bool active: root.selectedIndex === pill.modelData.index

                        width: moduleList.width
                        height: 36
                        radius: 13
                        // Changement instantané, jamais animé : un fondu ici
                        // désynchronisait la boîte (200 ms) du texte (gras/
                        // couleur, instantanés) — pendant la transition, la
                        // tuile précédente gardait sa boîte grisée avec déjà
                        // son texte en gris normal, donnant l'impression que
                        // deux modules étaient sélectionnés à la fois.
                        color: pill.active ? Theme.soft : "transparent"

                        AppText {
                            anchors.left: parent.left
                            anchors.leftMargin: 12
                            anchors.right: selectionDot.left
                            anchors.rightMargin: 8
                            anchors.verticalCenter: parent.verticalCenter
                            elide: Text.ElideRight
                            text: pill.modelData.name
                            font.pixelSize: 14
                            font.weight: pill.active ? Font.DemiBold : Font.Normal
                            color: pill.active ? Theme.ink : Theme.sub
                        }

                        // Marque le module sélectionné (retour de Gaston,
                        // 2026-12-17 : le point plein doit suivre le clic, pas
                        // la disponibilité — "Disponible"/"En préparation"
                        // reste visible via le badge du panneau de droite).
                        Rectangle {
                            id: selectionDot
                            anchors.right: parent.right
                            anchors.rightMargin: 12
                            anchors.verticalCenter: parent.verticalCenter
                            width: 8
                            height: 8
                            radius: 4
                            color: pill.active ? Theme.accent : "transparent"
                            border.width: 1.5
                            border.color: pill.active ? Theme.accent : Theme.mute
                        }

                        // Barre d'avancement du passage automatique (8 s),
                        // visible seulement sur la tuile sélectionnée. Pas de
                        // `anchors.right` : il entrerait en conflit avec la
                        // largeur animée ci-dessous (ancrage des deux bords =
                        // largeur figée au maximum, l'animation ne se
                        // verrait jamais).
                        Rectangle {
                            visible: pill.active
                            anchors.left: parent.left
                            anchors.leftMargin: 12
                            anchors.bottom: parent.bottom
                            anchors.bottomMargin: 3
                            height: 2
                            radius: 1
                            color: Theme.accent

                            NumberAnimation on width {
                                running: pill.active
                                from: 0
                                to: pill.width - 24
                                duration: 8000
                            }
                        }

                        TapHandler {
                            onTapped: root.selectModule(pill.modelData.index)
                        }
                    }
                }

                Item {
                    width: 1
                    height: 10
                }
            }
        }
    }

    // Scène du module courant : une seule scène chargée à la fois
    // (`Loader`), remplacée entièrement au changement de sélection.
    Rectangle {
        id: sceneBox
        x: 280
        y: 10
        width: 614
        height: 300
        radius: 24
        color: Theme.bg
        border.width: 1
        border.color: Theme.line
        clip: true

        Loader {
            anchors.fill: parent
            sourceComponent: root.current && root.scenesByKey[root.current.key]
                ? root.scenesByKey[root.current.key]
                : placeholderScene
        }
    }

    Component {
        id: placeholderScene

        Icon {
            anchors.centerIn: parent
            name: root.current ? root.current.icon : "focus"
            size: 48
            color: Theme.mute
        }
    }

    Component {
        id: focusGuardScene
        FocusGuardScene { animationsEnabled: root.animationsEnabled }
    }

    Component {
        id: writingCoachScene
        WritingCoachScene { animationsEnabled: root.animationsEnabled }
    }

    Component {
        id: plannerScene
        PlannerScene { animationsEnabled: root.animationsEnabled }
    }

    Component {
        id: emailCoachScene
        EmailCoachScene { animationsEnabled: root.animationsEnabled }
    }

    Component {
        id: tutorScene
        TutorScene { animationsEnabled: root.animationsEnabled }
    }

    Component {
        id: articleReaderScene
        ArticleReaderScene { animationsEnabled: root.animationsEnabled }
    }

    Component {
        id: portfolioScene
        PortfolioScene { animationsEnabled: root.animationsEnabled }
    }

    Component {
        id: callAssistantScene
        CallAssistantScene { animationsEnabled: root.animationsEnabled }
    }

    Component {
        id: financeTrackerScene
        FinanceTrackerScene { animationsEnabled: root.animationsEnabled }
    }

    Component {
        id: autonomousActionsScene
        AutonomousActionsScene { animationsEnabled: root.animationsEnabled }
    }

    Component {
        id: meetingPrepScene
        MeetingPrepScene { animationsEnabled: root.animationsEnabled }
    }

    Column {
        x: 284
        y: 328
        width: 606
        spacing: 8

        Item {
            width: parent.width
            height: Math.max(nameText.implicitHeight, statePillBg.implicitHeight)

            Row {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                spacing: 12

                AppText {
                    id: nameText
                    text: root.current ? root.current.name : ""
                    font.pixelSize: 22
                    font.weight: Font.Bold
                }

                Rectangle {
                    id: statePillBg
                    anchors.verticalCenter: parent.verticalCenter
                    implicitWidth: statePillText.implicitWidth + 20
                    implicitHeight: 24
                    radius: 12
                    color: root.current && root.current.ready ? Theme.accent : "transparent"
                    border.width: 1
                    border.color: root.current && root.current.ready ? Theme.accent : Theme.mute

                    AppText {
                        id: statePillText
                        anchors.centerIn: parent
                        text: root.current ? root.current.stateLabel : ""
                        font.pixelSize: 12
                        font.weight: Font.Bold
                        color: root.current && root.current.ready ? Theme.accentText : Theme.sub
                    }
                }
            }

            AppText {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: root.current ? root.current.planLabel : ""
                font.pixelSize: 13
                color: Theme.sub
            }
        }

        AppText {
            width: parent.width
            wrapMode: Text.WordWrap
            text: root.current ? root.current.description : ""
            color: Theme.sub
            font.pixelSize: 14
        }

        AppText {
            width: parent.width
            wrapMode: Text.WordWrap
            text: root.current ? root.current.note : ""
            color: Theme.mute
            font.pixelSize: 12
        }
    }
}
