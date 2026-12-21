import QtQuick

// Écran 4 ("C'est prêt", dernier écran de la passation étape 3) :
// récapitulatif avant de rejoindre l'écran d'accueil — horaires de
// surveillance (lus dans `modules.focus_guard.constants`, jamais écrits en
// dur ici), état de l'IA selon le choix fait à l'écran "Un réglage", et
// l'interrupteur de lancement au démarrage (même réglage que le menu de
// l'icône système, voir `shared/app_autostart.py`).
Item {
    id: root
    objectName: "onboardingReadyScreen"

    property bool animationsEnabled: true
    property int officeHoursStartH: 9
    property int officeHoursEndH: 20
    readonly property real endClock: 1.4
    property real clock: animationsEnabled ? 0 : endClock

    // Lus une seule fois, à la construction de cet écran (recréé par le
    // `Loader` à chaque visite de l'étape 4) : voir `ReadyBridge`, pont vers
    // le même `ConsentManager`/`shared.app_autostart` que le reste de l'app.
    property bool autostartEnabled: ReadyBridge.isAutostartEnabled()
    readonly property string aiConsentStatus: ReadyBridge.cloudConsentStatus()
    readonly property string aiLine: root.aiConsentStatus === "granted"
        ? Tr.translate("L'IA t'aide sur les cas ambigus.")
        : root.aiConsentStatus === "declined"
            ? Tr.translate("Tout reste sur ton PC, sans IA.")
            : Tr.translate("IA désactivée tant que tu n'as pas choisi.")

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

    // Mêmes 60 traits que l'écran "Découvrir", avec une coche plutôt qu'un
    // œil — réutilise l'idiome déjà établi plutôt qu'une nouvelle icône.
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
                    Theme.progress(root.clock, tick.index * 0.012, 0.3))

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

        Rectangle {
            anchors.centerIn: parent
            width: 144
            height: 144
            radius: 72
            color: Theme.tint

            AppText {
                anchors.centerIn: parent
                text: "✓"
                font.pixelSize: 56
                font.weight: Font.Bold
                color: Theme.accent
                opacity: Theme.easeOut(Theme.progress(root.clock, 0.5, 0.4))
            }
        }
    }

    Column {
        x: 392
        y: 84
        width: root.width - 56 - 392
        spacing: 14

        AppText {
            width: parent.width
            text: Tr.translate("C'est prêt")
            font.pixelSize: 36
            font.weight: Font.Bold
            opacity: Theme.easeOut(Theme.progress(root.clock, 0.3, 0.4))
        }

        Rectangle {
            width: parent.width
            height: hoursText.implicitHeight + 28
            radius: 18
            color: Theme.soft
            opacity: Theme.easeOut(Theme.progress(root.clock, 0.5, 0.4))

            AppText {
                id: hoursText
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.margins: 18
                wrapMode: Text.WordWrap
                text: Tr.translateFormat(
                    "Focus Guard surveille de {start} h à {end} h par défaut.",
                    {"start": root.officeHoursStartH, "end": root.officeHoursEndH}
                )
                font.pixelSize: 15
            }
        }

        Rectangle {
            width: parent.width
            height: aiText.implicitHeight + 28
            radius: 18
            color: Theme.soft
            opacity: Theme.easeOut(Theme.progress(root.clock, 0.7, 0.4))

            AppText {
                id: aiText
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.margins: 18
                wrapMode: Text.WordWrap
                text: root.aiLine
                font.pixelSize: 15
            }
        }

        Rectangle {
            width: parent.width
            height: 56
            radius: 18
            color: Theme.soft
            opacity: Theme.easeOut(Theme.progress(root.clock, 0.9, 0.4))

            Row {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.margins: 18
                spacing: 14

                AppText {
                    width: parent.width - toggle.width - parent.spacing
                    text: Tr.translate("Lancer Iris au démarrage de l'ordinateur")
                    font.pixelSize: 15
                    wrapMode: Text.WordWrap
                }

                ToggleSwitch {
                    id: toggle
                    objectName: "autostartToggle"
                    checked: root.autostartEnabled
                    label: Tr.translate("Lancer Iris au démarrage de l'ordinateur")
                    onCheckedChanged: {
                        root.autostartEnabled = toggle.checked
                        ReadyBridge.setAutostartEnabled(toggle.checked)
                    }
                }
            }
        }

        AppText {
            width: parent.width
            wrapMode: Text.WordWrap
            color: Theme.sub
            font.pixelSize: 13
            text: Tr.translate(
                "Iris reste à côté de l'heure. Un clic l'ouvre, un clic droit permet de le quitter."
            )
            opacity: Theme.easeOut(Theme.progress(root.clock, 1.1, 0.3))
        }
    }
}
