import QtQuick

// Écran 3 ("Un réglage", passation étape 3) : consentement explicite avant
// tout envoi du titre de fenêtre à l'IA (Groq) pour la classification
// d'activité (`ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION`, voir
// `shared/iris_memory`). Rien n'est présélectionné : `choice` démarre à ""
// et n'est jamais relu depuis le stockage réel. Le choix est écrit dès le
// clic (pas besoin d'attendre "Continuer") via
// `ConsentBridge.setCloudClassificationConsent`.
Item {
    id: root
    objectName: "onboardingConsentScreen"

    property bool animationsEnabled: true
    readonly property real endClock: 1.2
    property real clock: animationsEnabled ? 0 : endClock
    property string choice: ""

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

    function pick(id) {
        root.choice = id
        ConsentBridge.setCloudClassificationConsent(id === "yes")
    }

    AppText {
        id: title
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: 56
        anchors.rightMargin: 56
        anchors.top: parent.top
        anchors.topMargin: 22
        text: Tr.translate("Demander à l'IA quand Iris hésite ?")
        font.pixelSize: 26
        font.weight: Font.Bold
        wrapMode: Text.WordWrap
        opacity: Theme.easeOut(Theme.progress(root.clock, 0, 0.3))
    }

    AppText {
        id: body
        anchors.left: title.left
        anchors.right: title.right
        anchors.top: title.bottom
        anchors.topMargin: 12
        text: Tr.translate(
            "Si les règles locales ne reconnaissent pas une activité, le titre de " +
            "la fenêtre et le nom de l'application sont envoyés à l'IA (Groq) pour " +
            "dire si c'est une distraction. Jamais de capture d'écran. Le titre et " +
            "la réponse restent enregistrés sur ton PC pour ne pas redemander."
        )
        font.pixelSize: 14
        color: Theme.sub
        wrapMode: Text.WordWrap
        opacity: Theme.easeOut(Theme.progress(root.clock, 0.1, 0.3))
    }

    Rectangle {
        id: diagram
        anchors.left: title.left
        anchors.right: title.right
        anchors.top: body.bottom
        anchors.topMargin: 20
        height: 126
        radius: 20
        color: Theme.bg
        border.width: 1
        border.color: Theme.line
        opacity: Theme.easeOut(Theme.progress(root.clock, 0.2, 0.3))

        Rectangle {
            id: pcCard
            anchors.left: parent.left
            anchors.leftMargin: 20
            anchors.top: parent.top
            anchors.topMargin: 22
            width: 130
            height: 48
            radius: 16
            color: Theme.card
            border.width: 1
            border.color: Theme.line

            AppText {
                anchors.centerIn: parent
                text: Tr.translate("Ton PC")
                font.pixelSize: 14
                font.weight: Font.Bold
            }
        }

        Rectangle {
            id: aiCard
            anchors.right: parent.right
            anchors.rightMargin: 20
            anchors.top: parent.top
            anchors.topMargin: 22
            width: 130
            height: 48
            radius: 16
            color: Theme.card
            border.width: 1
            border.color: Theme.line
            opacity: root.choice === "no" ? 0.35 : 1

            Behavior on opacity {
                NumberAnimation { duration: 200 }
            }

            AppText {
                anchors.centerIn: parent
                text: Tr.translate("IA (Groq)")
                font.pixelSize: 14
                font.weight: Font.Bold
            }
        }

        Rectangle {
            id: connector
            anchors.left: pcCard.right
            anchors.leftMargin: 20
            anchors.right: aiCard.left
            anchors.rightMargin: 20
            anchors.verticalCenter: pcCard.verticalCenter
            height: 2
            color: root.choice === "yes" ? Theme.accent : Theme.trackBg

            Behavior on color {
                ColorAnimation { duration: 200 }
            }
        }

        Rectangle {
            id: messageBubble
            width: 220
            height: 30
            radius: 15
            anchors.verticalCenter: pcCard.verticalCenter
            x: root.choice === "yes" ? aiCard.x - width - 10 : pcCard.x + pcCard.width + 10
            color: root.choice === "yes" ? Theme.tint : Theme.trackBg

            Behavior on x {
                NumberAnimation { duration: 250; easing.type: Easing.OutCubic }
            }

            Behavior on color {
                ColorAnimation { duration: 200 }
            }

            AppText {
                anchors.centerIn: parent
                text: Tr.translate("Comprendre les dérivées - YouTube")
                font.pixelSize: 12
                font.weight: Font.DemiBold
                color: root.choice === "yes" ? Theme.accent : Theme.sub
                elide: Text.ElideRight
                width: parent.width - 16
                horizontalAlignment: Text.AlignHCenter
            }
        }

        AppText {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 12
            text: root.choice === "yes"
                ? Tr.translate("Réponse de l'IA : ce n'est pas une distraction.")
                : root.choice === "no"
                    ? Tr.translate("Rien ne quitte ton PC.")
                    : Tr.translate("Exemple de ce qui serait envoyé.")
            font.pixelSize: 12
            color: Theme.sub
        }
    }

    Row {
        id: choices
        anchors.left: title.left
        anchors.right: title.right
        anchors.top: diagram.bottom
        anchors.topMargin: 18
        height: 84
        spacing: 14
        opacity: Theme.easeOut(Theme.progress(root.clock, 0.3, 0.3))

        Rectangle {
            id: yesCard
            width: (choices.width - choices.spacing) / 2
            height: parent.height
            radius: 22
            color: root.choice === "yes" ? Theme.tint : Theme.card
            border.width: 2
            border.color: root.choice === "yes" ? Theme.accent : Theme.line

            Column {
                anchors.left: parent.left
                anchors.leftMargin: 22
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4

                AppText {
                    text: Tr.translate("Oui, avec l'IA")
                    font.pixelSize: 17
                    font.weight: Font.Bold
                }

                AppText {
                    text: Tr.translate("Iris tranche les cas ambigus.")
                    font.pixelSize: 14
                    color: Theme.sub
                }
            }

            TapHandler {
                onTapped: root.pick("yes")
            }
        }

        Rectangle {
            id: noCard
            width: (choices.width - choices.spacing) / 2
            height: parent.height
            radius: 22
            color: root.choice === "no" ? Theme.tint : Theme.card
            border.width: 2
            border.color: root.choice === "no" ? Theme.accent : Theme.line

            Column {
                anchors.left: parent.left
                anchors.leftMargin: 22
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4

                AppText {
                    text: Tr.translate("Non, tout reste ici")
                    font.pixelSize: 17
                    font.weight: Font.Bold
                }

                AppText {
                    text: Tr.translate("Seules les règles locales décident.")
                    font.pixelSize: 14
                    color: Theme.sub
                }
            }

            TapHandler {
                onTapped: root.pick("no")
            }
        }
    }

    AppText {
        anchors.left: title.left
        anchors.top: choices.bottom
        anchors.topMargin: 14
        text: Tr.translate("Tu peux changer d'avis à tout moment dans Consentements.")
        font.pixelSize: 13
        color: Theme.sub
        opacity: Theme.easeOut(Theme.progress(root.clock, 0.4, 0.3))
    }
}
