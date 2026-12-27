import QtQuick

// Scène du module Portfolio (écran "Les modules", étape 3 de la
// passation) : une société dont les ventes montent et dont l'action baisse,
// les tendances que le module suit aussi, puis ce qui contredit l'idée,
// montré aussi gros que l'idée elle-même.
// Données fictives, signalées comme telles ("Exemple fictif") — voir la
// passation, règle sur Portfolio et Finance Tracker.
Item {
    id: root
    objectName: "portfolioScene"

    property bool animationsEnabled: true
    readonly property real endClock: 4.1
    property real clock: animationsEnabled ? 0 : endClock

    // Un trimestre par barre, du plus ancien au plus récent ; 1 : la plus haute.
    readonly property var sales: [0.56, 0.62, 0.7, 0.83, 1]
    readonly property var prices: [0.86, 1, 0.9, 0.72, 0.6]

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
        text: Tr.translate("Une société à étudier")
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

    component Trend: Item {
        id: trend
        required property string label
        required property string change
        required property color changeColor
        required property color barColor
        required property var values
        // Seconde où la première barre commence à monter.
        required property real start
        readonly property real gap: 8

        width: 254
        height: 120

        AppText {
            text: trend.label
            font.pixelSize: 14
            font.weight: Font.DemiBold
        }

        AppText {
            anchors.right: parent.right
            text: trend.change
            font.pixelSize: 14
            font.weight: Font.Bold
            color: trend.changeColor
            opacity: Theme.easeOut(Theme.progress(root.clock, trend.start + 0.9, 0.4))
        }

        Repeater {
            model: trend.values.length

            delegate: Rectangle {
                required property int index
                width: (trend.width - trend.gap * (trend.values.length - 1)) / trend.values.length
                height: 88 * trend.values[index]
                    * Theme.easeOut(Theme.progress(root.clock, trend.start + index * 0.15, 0.5))
                x: index * (width + trend.gap)
                y: trend.height - height
                radius: Math.min(6, height / 2)
                color: trend.barColor
            }
        }
    }

    Trend {
        x: 36
        y: 56
        label: Tr.translate("Ses ventes")
        change: Tr.translate("+79 % en un an")
        changeColor: Theme.greenDark
        barColor: Theme.accent
        values: root.sales
        start: 0.2
    }

    Trend {
        anchors.right: parent.right
        anchors.rightMargin: 36
        y: 56
        label: Tr.translate("Son action")
        change: Tr.translate("−40 % depuis son plus haut")
        changeColor: Theme.amberText
        barColor: Theme.amber
        values: root.prices
        start: 1.2
    }

    AppText {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 184
        text: Tr.translate("Et les tendances : matières premières, secteurs, pays, obligations, devises.")
        font.pixelSize: 13
        font.weight: Font.DemiBold
        color: Theme.sub
        opacity: Theme.easeOut(Theme.progress(root.clock, 2.4, 0.5))
    }

    Rectangle {
        anchors.left: parent.left
        anchors.leftMargin: 36
        anchors.right: parent.right
        anchors.rightMargin: 36
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 20
        height: against.implicitHeight + 24
        radius: 18
        color: Theme.card
        border.width: 2
        border.color: Theme.amber
        opacity: Theme.easeOut(Theme.progress(root.clock, 3.4, 0.5))

        Column {
            id: against
            anchors.centerIn: parent
            width: parent.width - 36
            spacing: 3

            AppText {
                text: Tr.translate("Ce qui contredit cette idée")
                font.pixelSize: 15
                font.weight: Font.Bold
            }

            AppText {
                width: parent.width
                wrapMode: Text.WordWrap
                text: Tr.translate("Iris n'a pas trouvé pourquoi l'action a baissé ; quelqu'un d'autre le sait peut-être.")
                font.pixelSize: 13
                color: Theme.sub
            }
        }
    }
}
