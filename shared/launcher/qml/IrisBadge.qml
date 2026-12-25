import QtQuick

// La pastille d'Iris dans le coin du texte, comme dans l'app (voir
// `modules/writing_coach/badge.py`) : la fleur, avec le nombre de fautes ou
// un trombone si un fichier annoncé manque.
Rectangle {
    id: root

    property int count: 0
    property bool lacksAttachment: false

    width: 40
    height: 40
    radius: 20
    color: Theme.card
    border.width: 1
    border.color: Theme.line

    Image {
        anchors.centerIn: parent
        width: 24
        height: 24
        sourceSize.width: 48
        sourceSize.height: 48
        source: IconBridge.flowerDataUri()
    }

    Rectangle {
        x: 25
        y: -5
        width: 20
        height: 20
        radius: 10
        color: root.lacksAttachment ? Theme.amber : Theme.red
        visible: root.count > 0 || root.lacksAttachment

        AppText {
            anchors.centerIn: parent
            visible: !root.lacksAttachment
            text: root.count
            font.pixelSize: 11
            font.weight: Font.Bold
            color: Theme.accentText
        }

        Icon {
            anchors.centerIn: parent
            visible: root.lacksAttachment
            name: "paperclip"
            size: 12
            color: Theme.accentText
        }
    }
}
