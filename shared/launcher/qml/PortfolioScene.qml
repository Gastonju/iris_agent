import QtQuick

// Scène du module Portfolio (écran "Les modules", étape 3 de la
// passation) : la même répartition vue en argent, puis en risque. Deux
// actions qui bougent ensemble y prennent soudain beaucoup plus de place.
// Données fictives, signalées comme telles ("Exemple fictif") — voir la
// passation, règle sur Portfolio et Finance Tracker.
Item {
    id: root
    objectName: "portfolioScene"

    property bool animationsEnabled: true
    readonly property real endClock: 3.7
    property real clock: animationsEnabled ? 0 : endClock

    // Une part par ligne, en % ; les `pairSize` premières bougent ensemble.
    readonly property var moneyShares: [10, 10, 30, 20, 15, 15]
    readonly property var riskShares: [30, 27, 17, 11, 8, 7]
    readonly property int pairSize: 2
    readonly property var shareColors: [
        Theme.amber, Theme.amber, Theme.accent, Theme.tealLight, Theme.tealLighter, Theme.tealPale,
    ]

    // 0 : la barre du risque copie celle de l'argent ; 1 : elle montre le vrai risque.
    readonly property real reveal: Theme.easeOut(Theme.progress(root.clock, 1.8, 1.2))
    readonly property var shownRiskShares: root.moneyShares.map(
        (money, i) => money + (root.riskShares[i] - money) * root.reveal)

    function pairLabel(shares) {
        const share = shares.slice(0, root.pairSize).reduce((sum, part) => sum + part, 0)
        return Tr.translate("Deux actions : %1 %").arg(Math.round(share))
    }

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

    AppText {
        x: 36
        y: 22
        text: Tr.translate("D'où vient ton risque ?")
        font.pixelSize: 16
        font.weight: Font.Bold
    }

    AppText {
        anchors.right: parent.right
        anchors.rightMargin: 36
        y: 25
        text: Tr.translate("Exemple fictif")
        font.pixelSize: 13
        color: Theme.sub
    }

    component ShareBar: Item {
        id: bar
        required property string label
        required property string pairLabel
        required property var shares
        required property var colors
        // Largeur visible, de 0 à 1 : la barre se déroule de gauche à droite.
        property real unrolled: 1
        readonly property real gap: 3

        x: 36
        width: 542
        height: 58

        AppText {
            text: bar.label
            font.pixelSize: 14
            font.weight: Font.DemiBold
        }

        AppText {
            anchors.right: parent.right
            text: bar.pairLabel
            font.pixelSize: 14
            font.weight: Font.DemiBold
            color: Theme.amberText
        }

        Item {
            y: 26
            width: bar.width * bar.unrolled
            height: 32
            clip: true

            Row {
                spacing: bar.gap

                Repeater {
                    model: bar.colors.length

                    delegate: Rectangle {
                        required property int index
                        width: (bar.width - bar.gap * (bar.colors.length - 1))
                            * bar.shares[index] / 100
                        height: 32
                        radius: 7
                        color: bar.colors[index]
                    }
                }
            }
        }
    }

    ShareBar {
        y: 58
        label: Tr.translate("Ton argent")
        pairLabel: root.pairLabel(root.moneyShares)
        shares: root.moneyShares
        colors: root.shareColors
        opacity: Theme.easeOut(Theme.progress(root.clock, 0.1, 0.4))
        unrolled: Theme.easeOut(Theme.progress(root.clock, 0.2, 0.9))
    }

    ShareBar {
        y: 134
        label: Tr.translate("Ton risque")
        pairLabel: root.pairLabel(root.shownRiskShares)
        shares: root.shownRiskShares
        colors: root.shareColors
        opacity: Theme.easeOut(Theme.progress(root.clock, 1.2, 0.4))
    }

    Rectangle {
        anchors.left: parent.left
        anchors.leftMargin: 36
        anchors.right: parent.right
        anchors.rightMargin: 36
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 20
        height: verdict.implicitHeight + 24
        radius: 18
        color: Theme.card
        border.width: 2
        border.color: Theme.amber
        opacity: Theme.easeOut(Theme.progress(root.clock, 3.2, 0.5))

        Column {
            id: verdict
            anchors.centerIn: parent
            width: parent.width - 36
            spacing: 3

            AppText {
                text: Tr.translate("6 lignes, mais 2 vrais paris")
                font.pixelSize: 15
                font.weight: Font.Bold
            }

            AppText {
                width: parent.width
                wrapMode: Text.WordWrap
                text: Tr.translate("Deux actions qui bougent ensemble portent plus de la moitié du risque.")
                font.pixelSize: 13
                color: Theme.sub
            }
        }
    }
}
