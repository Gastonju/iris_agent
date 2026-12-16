pragma Singleton
import QtQuick

// Couleurs et courbes d'animation partagées par les composants de ce dossier.
// Les couleurs viennent de `ThemeBridge` (propriété de contexte posée côté
// Python, voir `shared/ui_theme/theme_bridge.py`) — source unique, jamais de
// valeur recopiée ici : `shared/ui_theme/theme.py` reste l'unique palette,
// pour les écrans Qt Widgets comme pour le QML.
QtObject {
    readonly property color bg: ThemeBridge.map.bgApp
    readonly property color card: ThemeBridge.map.bgCard
    readonly property color line: ThemeBridge.map.borderCard
    readonly property color ink: ThemeBridge.map.slate900
    readonly property color sub: ThemeBridge.map.slate600
    readonly property color mute: ThemeBridge.map.slate400
    readonly property color soft: ThemeBridge.map.slate50
    readonly property color accent: ThemeBridge.map.teal
    readonly property color accentText: ThemeBridge.map.white
    readonly property color tint: ThemeBridge.map.tealSurface
    readonly property color amberText: ThemeBridge.map.amberDark
    readonly property color amberBg: ThemeBridge.map.amberSurface
    readonly property color amber: ThemeBridge.map.amber
    readonly property color green: ThemeBridge.map.green
    readonly property color tealLight: ThemeBridge.map.tealLight
    readonly property color tealLighter: ThemeBridge.map.tealLighter
    readonly property color trackBg: ThemeBridge.map.trackBg
    // Pas de champ dédié côté `Theme` Python (juste une teinte d'ombre) :
    // dérivées des couleurs ci-dessus plutôt que d'ajouter deux couleurs
    // pour un seul usage visuel (YAGNI).
    readonly property color shadow: Qt.rgba(ink.r, ink.g, ink.b, 0.14)
    readonly property color glow: Qt.rgba(accent.r, accent.g, accent.b, 0.30)

    // Avancement (0 à 1) d'un élément qui démarre à `delay` s et dure `duration` s.
    function progress(clock, delay, duration) {
        return Math.max(0, Math.min(1, (clock - delay) / duration))
    }

    function easeOut(t) {
        return 1 - Math.pow(1 - t, 3)
    }

    // Léger dépassement en fin de course (effet ressort).
    function easeOutBack(t) {
        const strength = 1.4
        const u = t - 1
        return 1 + (strength + 1) * u * u * u + strength * u * u
    }
}
