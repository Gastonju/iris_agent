import QtQuick

// Texte par défaut. PlainText est volontaire : un nom d'application ou un titre de
// fenêtre lu à l'écran ne doit jamais être interprété comme du HTML.
Text {
    color: Theme.ink
    font.pixelSize: 14
    font.features: ({ "tnum": 1 })
    textFormat: Text.PlainText
}
