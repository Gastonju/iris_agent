import QtQuick

// Écran 3 (« L'IA ») : une seule demande d'accord pour tous les modules
// (demande de Gaston, 2026-12-24), avec un Oui/Non explicite par module et ce
// que chacun envoie. Les lignes viennent de `shared/launcher/ai_uses.py`. Le
// choix est écrit dès le clic ; `Onboarding.qml` ne laisse pas aller plus loin
// tant qu'une réponse manque : la liste défile, et montre la prochaine question.
Item {
    id: root
    objectName: "onboardingConsentScreen"

    property bool animationsEnabled: true
    readonly property real endClock: 1.2
    property real clock: animationsEnabled ? 0 : endClock

    Component.onCompleted: {
        if (animationsEnabled) {
            introAnimation.start()
        }
    }

    // Une question hors de l'écran laisserait « Continuer » éteint sans dire pourquoi.
    function showNextQuestion() {
        for (let i = 0; i < lines.count; i++) {
            const line = lines.itemAt(i)
            if (line && line.answer === "") {
                view.show(line)
                return
            }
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

    AppText {
        id: title
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: 56
        anchors.rightMargin: 56
        anchors.top: parent.top
        anchors.topMargin: 14
        text: Tr.translate("Iris peut s'aider de l'IA")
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
        anchors.topMargin: 6
        text: Tr.translate(
            "L'IA (Groq) est un service sur Internet. Voici ce que chaque module lui envoie. " +
            "Si tu réponds non, rien n'est envoyé."
        )
        font.pixelSize: 14
        color: Theme.sub
        wrapMode: Text.WordWrap
        opacity: Theme.easeOut(Theme.progress(root.clock, 0.1, 0.3))
    }

    AppText {
        id: hint
        anchors.left: title.left
        anchors.right: title.right
        anchors.top: body.bottom
        anchors.topMargin: 6
        text: ConsentBridge.allAnswered
            ? Tr.translate("Évite les textes confidentiels. Tu peux changer d'avis à tout " +
                           "moment dans Consentements.")
            : Tr.translate("Réponds pour chaque module pour continuer. Tu pourras changer " +
                           "d'avis à tout moment dans Consentements.")
        font.pixelSize: 13
        font.weight: Font.DemiBold
        color: Theme.sub
        wrapMode: Text.WordWrap
        opacity: Theme.easeOut(Theme.progress(root.clock, 0.1, 0.3))
    }

    Flickable {
        id: view
        objectName: "aiUses"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: hint.bottom
        anchors.topMargin: 12
        anchors.bottom: parent.bottom
        contentHeight: uses.height
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        // À l'ouverture aussi, une fois les lignes à leur hauteur.
        onHeightChanged: Qt.callLater(root.showNextQuestion)
        onContentHeightChanged: Qt.callLater(root.showNextQuestion)

        function show(line) {
            const lowest = Math.max(0, contentHeight - height)
            const wanted = Math.max(contentY, line.y + line.height - height)
            glide.to = Math.min(wanted, line.y, lowest)
            glide.restart()
        }

        NumberAnimation {
            id: glide
            target: view
            property: "contentY"
            duration: root.animationsEnabled ? 250 : 0
            easing.type: Easing.OutCubic
        }

        Column {
            id: uses
            x: title.x
            width: title.width
            spacing: 8

            Repeater {
                id: lines
                model: ConsentBridge.aiUses()

                delegate: Rectangle {
                    id: row
                    required property int index
                    required property var modelData
                    // "yes", "no", ou "" tant que la question est sans réponse.
                    property string answer: row.modelData.answer
                    objectName: "aiUse_" + row.modelData.feature

                    function pick(granted) {
                        row.answer = granted ? "yes" : "no"
                        ConsentBridge.answer(row.modelData.feature, granted)
                        root.showNextQuestion()
                    }

                    width: uses.width
                    height: Math.max(64, texts.implicitHeight + 16)
                    radius: 18
                    color: Theme.bg
                    border.width: 1
                    border.color: Theme.line
                    opacity: Theme.easeOut(Theme.progress(root.clock, 0.2 + row.index * 0.1, 0.3))

                    Rectangle {
                        id: badge
                        anchors.left: parent.left
                        anchors.leftMargin: 18
                        anchors.verticalCenter: parent.verticalCenter
                        width: 44
                        height: 44
                        radius: 13
                        color: Theme.tint

                        Icon {
                            anchors.centerIn: parent
                            name: row.modelData.icon
                            size: 22
                            color: Theme.accent
                        }
                    }

                    Column {
                        id: texts
                        anchors.left: badge.right
                        anchors.leftMargin: 16
                        anchors.right: choices.left
                        anchors.rightMargin: 20
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2

                        AppText {
                            text: row.modelData.name
                            font.pixelSize: 15
                            font.weight: Font.Bold
                        }

                        AppText {
                            width: parent.width
                            text: row.modelData.sends
                            font.pixelSize: 13
                            color: Theme.sub
                            wrapMode: Text.WordWrap
                        }
                    }

                    Row {
                        id: choices
                        anchors.right: parent.right
                        anchors.rightMargin: 18
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 8

                        Repeater {
                            model: [{ "label": Tr.translate("Oui"), "granted": true },
                                    { "label": Tr.translate("Non"), "granted": false }]

                            delegate: AppButton {
                                id: choice
                                required property var modelData
                                readonly property bool chosen:
                                    row.answer === (choice.modelData.granted ? "yes" : "no")

                                objectName: choice.modelData.granted ? "yes" : "no"
                                width: 72
                                implicitHeight: 38
                                text: choice.modelData.label
                                variant: choice.chosen ? "primary" : "outline"
                                Accessible.name: row.modelData.name + " : " + choice.text
                                onClicked: row.pick(choice.modelData.granted)
                                // Atteint avec la touche Tab : sa question doit se voir.
                                onActiveFocusChanged: if (choice.activeFocus) view.show(row)
                            }
                        }
                    }
                }
            }
        }
    }

    // Dit que la liste continue plus bas.
    Rectangle {
        anchors.right: parent.right
        anchors.rightMargin: 30
        y: view.y + view.visibleArea.yPosition * view.height
        width: 6
        height: view.visibleArea.heightRatio * view.height
        radius: 3
        color: Theme.mute200
        visible: view.visibleArea.heightRatio < 1
    }
}
