import QtQuick
import QtQuick.Shapes

// Coquille de la présentation de première ouverture (étape 3 de la
// passation) : barre du haut (marque + étapes + "Passer la visite" +
// fermer), zone de contenu (une sous-étape par écran, ajoutée plus tard) et
// barre du bas (Précédent + bouton principal). Remplace entièrement
// l'ancienne version QtWidgets (voir `onboarding_wizard.py`).
Item {
    id: root

    readonly property int stepCount: 4
    readonly property int aiStep: 2
    readonly property var stepLabels: [
        Tr.translate("Découvrir"),
        Tr.translate("Les modules"),
        Tr.translate("L'IA"),
        Tr.translate("C'est prêt"),
    ]
    property int currentStep: 0
    // Posé depuis Python (`OnboardingWizard`, voir `animation_preference.
    // animations_enabled()`) : si le système a désactivé les animations,
    // chaque écran apparaît directement dans son état final.
    property bool animationsEnabled: true
    // Poussé depuis Python, voir `onboarding_wizard._build_modules_payload()`.
    property var modulesData: ({ "groups": [], "modules": [] })
    // Poussés depuis Python (constantes `modules.focus_guard.constants`,
    // jamais importées ici — voir `OnboardingWizard.__init__`) : statiques
    // pour toute la durée de vie de la fenêtre, contrairement à l'état du
    // consentement ou de l'autostart, relus à chaque visite de l'écran 4
    // (voir `OnboardingReadyScreen.qml`).
    property int officeHoursStartH: 9
    property int officeHoursEndH: 20
    readonly property bool isFirstStep: currentStep === 0
    readonly property bool isLastStep: currentStep === stepCount - 1
    readonly property string primaryLabel: isFirstStep
        ? Tr.translate("Voir les modules")
        : isLastStep
            ? Tr.translate("Commencer")
            : Tr.translate("Continuer")

    // Émis par le bouton fermer et par l'action principale sur le dernier
    // écran : `OnboardingWizard` (Python) s'en sert pour marquer la
    // présentation comme vue et fermer la fenêtre, quelle que soit la façon
    // dont on en est sorti (voir la passation, règle "Garder le marqueur").
    signal finished()

    // Sans réponse pour chaque module, la visite s'arrête à l'écran « L'IA ».
    function goToStep(index) {
        const last = ConsentBridge.allAnswered ? stepCount - 1 : aiStep
        currentStep = Math.max(0, Math.min(last, index))
    }

    function goPrevious() {
        goToStep(currentStep - 1)
    }

    function primaryAction() {
        if (isLastStep) {
            finished()
        } else {
            goToStep(currentStep + 1)
        }
    }

    implicitWidth: 920
    implicitHeight: 640

    Rectangle {
        anchors.fill: parent
        radius: 30
        color: Theme.card
    }

    // Zone de glissé-déplacer : posée avant (donc derrière) les boutons de
    // la barre du haut, qui restent cliquables par-dessus (ordre de
    // z QtQuick : un enfant déclaré après reçoit l'évènement en premier).
    MouseArea {
        anchors.fill: topBar
        onPressed: WindowBridge.requestMove()
    }

    Item {
        id: topBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 66

        Row {
            anchors.left: parent.left
            anchors.leftMargin: 26
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10

            // Logo Iris (3 pétales + cœur ambre, voir
            // `shared.ui_theme.flower_geometry` — même tracé, recopié ici
            // car QML ne peut pas importer de module Python). Couleurs de
            // marque fixes, jamais `Theme.accent` : le logo est une
            // identité visuelle, pas un élément d'interface — il ne doit
            // pas changer avec le thème (retour de Gaston, 2026-12-16).
            Item {
                id: logoBadge
                width: 22
                height: 22
                anchors.verticalCenter: parent.verticalCenter

                readonly property var petalColors: ["#2DD4BF", "#14B8A6", "#0F766E"]
                readonly property string petalPath: "M50 57 C28 47 24 17 50 5 C76 17 72 47 50 57 Z"

                Item {
                    width: 100
                    height: 100
                    scale: logoBadge.width / width
                    transformOrigin: Item.TopLeft

                    Repeater {
                        model: 3

                        Shape {
                            width: 100
                            height: 100
                            transform: Rotation {
                                origin.x: 50
                                origin.y: 57
                                angle: index * 120
                            }

                            ShapePath {
                                fillColor: logoBadge.petalColors[index]
                                strokeColor: "transparent"

                                PathSvg { path: logoBadge.petalPath }
                            }
                        }
                    }

                    Rectangle {
                        x: 50 - 13
                        y: 57 - 13
                        width: 26
                        height: 26
                        radius: 13
                        color: "#F59E0B"
                    }
                }
            }

            AppText {
                text: "Iris"
                font.pixelSize: 16
                font.weight: Font.Bold
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6

            Repeater {
                model: root.stepLabels

                delegate: Column {
                    id: stepDelegate
                    required property int index
                    required property string modelData
                    readonly property bool active: stepDelegate.index === root.currentStep
                    readonly property bool reached: stepDelegate.index <= root.currentStep

                    width: label.implicitWidth + 24
                    height: 40
                    spacing: 6

                    AppText {
                        id: label
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: stepDelegate.modelData
                        font.pixelSize: 13
                        font.weight: Font.DemiBold
                        color: stepDelegate.active ? Theme.ink : Theme.sub
                    }

                    Rectangle {
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: label.implicitWidth
                        height: 3
                        radius: 1.5
                        color: stepDelegate.reached ? Theme.accent : Theme.trackBg

                        Behavior on color {
                            ColorAnimation { duration: 200 }
                        }
                    }

                    TapHandler {
                        onTapped: root.goToStep(stepDelegate.index)
                    }
                }
            }
        }

        // Choix FR/EN, toujours visible (demande de Gaston, 2026-12-17 : une
        // vraie option de langue dès le premier écran — 2 pills fixes, pas
        // de liste générique pour deux langues, voir SUPPORTED_LANGUAGES).
        Row {
            id: languagePicker
            anchors.right: skipButton.left
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            spacing: 4

            Repeater {
                model: ["fr", "en"]

                delegate: Rectangle {
                    id: languagePill
                    required property string modelData
                    readonly property bool active: languagePill.modelData === Tr.currentLanguage()

                    width: 30
                    height: 26
                    radius: 13
                    color: languagePill.active ? Theme.accent : "transparent"
                    border.width: languagePill.active ? 0 : 1
                    border.color: Theme.line

                    AppText {
                        anchors.centerIn: parent
                        text: languagePill.modelData.toUpperCase()
                        font.pixelSize: 11
                        font.weight: Font.DemiBold
                        color: languagePill.active ? Theme.accentText : Theme.sub
                    }

                    TapHandler {
                        enabled: !languagePill.active
                        onTapped: WindowBridge.requestLanguage(languagePill.modelData)
                    }
                }
            }
        }

        AppButton {
            id: skipButton
            anchors.right: closeButton.left
            anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            variant: "ghost"
            text: Tr.translate("Passer la visite")
            visible: root.currentStep < root.aiStep
            onClicked: root.goToStep(root.aiStep)
        }

        Rectangle {
            id: closeButton
            anchors.right: parent.right
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            width: 40
            height: 40
            radius: 20
            color: closeHover.hovered ? Theme.soft : "transparent"

            Icon {
                anchors.centerIn: parent
                name: "window_close"
                color: Theme.sub
                size: 14
            }

            HoverHandler {
                id: closeHover
            }

            TapHandler {
                onTapped: root.finished()
            }
        }
    }

    // Zone de contenu : un écran par étape, ajouté sous-étape par
    // sous-étape (voir la passation). Une seule scène chargée à la fois
    // (`Loader`), remplacée entièrement au changement d'étape.
    Item {
        id: contentArea
        anchors.top: topBar.bottom
        anchors.bottom: bottomBar.top
        anchors.left: parent.left
        anchors.right: parent.right
        clip: true

        Loader {
            anchors.fill: parent
            sourceComponent: {
                if (root.currentStep === 0) return discoverScreen
                if (root.currentStep === 1) return modulesScreen
                if (root.currentStep === root.aiStep) return consentScreen
                return readyScreen
            }
        }
    }

    Component {
        id: discoverScreen

        OnboardingDiscoverScreen {
            modulesData: root.modulesData
            animationsEnabled: root.animationsEnabled
        }
    }

    Component {
        id: modulesScreen

        OnboardingModulesScreen {
            modulesData: root.modulesData
            animationsEnabled: root.animationsEnabled
        }
    }

    Component {
        id: consentScreen

        OnboardingConsentScreen {
            animationsEnabled: root.animationsEnabled
        }
    }

    Component {
        id: readyScreen

        OnboardingReadyScreen {
            animationsEnabled: root.animationsEnabled
            officeHoursStartH: root.officeHoursStartH
            officeHoursEndH: root.officeHoursEndH
        }
    }

    Item {
        id: bottomBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 70

        AppButton {
            anchors.left: parent.left
            anchors.leftMargin: 24
            anchors.verticalCenter: parent.verticalCenter
            variant: "ghost"
            text: Tr.translate("Précédent")
            visible: !root.isFirstStep
            onClicked: root.goPrevious()
        }

        AppButton {
            id: primaryButton
            anchors.right: parent.right
            anchors.rightMargin: 24
            anchors.verticalCenter: parent.verticalCenter
            objectName: "primaryButton"
            variant: "primary"
            text: root.primaryLabel
            enabled: root.currentStep !== root.aiStep || ConsentBridge.allAnswered
            onClicked: root.primaryAction()
        }

    }
}
