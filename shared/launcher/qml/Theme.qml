pragma Singleton
import QtQuick

// Couleurs et courbes d'animation partagées par les composants de ce dossier.
// Les couleurs viennent de `ThemeBridge` (propriété de contexte posée côté
// Python, voir `shared/ui_theme/theme_bridge.py`) — source unique, jamais de
// valeur recopiée ici : `shared/ui_theme/theme.py` reste l'unique palette,
// pour les écrans Qt Widgets comme pour le QML.
QtObject {
    // Lit une couleur de `ThemeBridge.map`, sans planter si `ThemeBridge` est
    // momentanément `null` — constaté par Gaston en usage réel (rendu accéléré,
    // thread de rendu séparé) alors qu'invisible en mode `offscreen`/stress-test
    // (voir `.claude/registry.md`, apprentissage sur `QWidget.grab()` déjà
    // trompeur pour une raison proche) : la fenêtre `AccueilQmlWidget` qui
    // héberge ce moteur QML peut être en cours de destruction (`HomeWindow._rebuild()`
    // recrée tout à chaque rafraîchissement) pile au moment où une de ces
    // liaisons est réévaluée. Sans garde, ça lève `TypeError` et casse tout
    // l'affichage du thème ; avec, la carte en cours de destruction affiche
    // une couleur neutre pendant une frame, sans conséquence puisqu'elle
    // disparaît de toute façon.
    function c(key) {
        return ThemeBridge ? ThemeBridge.map[key] : "transparent"
    }

    readonly property color bg: c("bgApp")
    readonly property color card: c("bgCard")
    readonly property color line: c("borderCard")
    readonly property color divider: c("divider")
    readonly property color ink: c("slate900")
    readonly property color ink700: c("slate700")
    readonly property color sub: c("slate600")
    readonly property color sub500: c("slate500")
    readonly property color mute: c("slate400")
    readonly property color mute200: c("slate200")
    readonly property color mute100: c("slate100")
    readonly property color soft: c("slate50")
    readonly property color accent: c("teal")
    readonly property color accentText: c("white")
    readonly property color tint: c("tealSurface")
    readonly property color tintActive: c("tealTintActive")
    readonly property color tealPale: c("tealPale")
    readonly property color tealSurfaceBorderStrong: c("tealSurfaceBorderStrong")
    readonly property color amberText: c("amberDark")
    readonly property color amberBg: c("amberSurface")
    readonly property color amber: c("amber")
    readonly property color green: c("green")
    readonly property color greenDark: c("greenDark")
    readonly property color red: c("red")
    readonly property color tealLight: c("tealLight")
    readonly property color tealLighter: c("tealLighter")
    readonly property color trackBg: c("trackBg")
    // Modules non codés (bientôt / verrouillé) : même traitement visuel
    // grisé, peu importe le plan — voir `_state_accent`/`_state_tint` côté
    // Python (`home_window.py`), dont ces couleurs sont la contrepartie QML.
    readonly property color inactiveAccent: c("inactiveAccent")
    readonly property color inactiveTint: c("inactiveTint")
    readonly property color inactiveIcon: c("inactiveIcon")
    // Badges de plan (Free/Pro/Premium) — contrepartie QML de
    // `_plan_badge_colors()` côté Python.
    readonly property color planFreeText: c("planFreeText")
    readonly property color planFreeBg: c("planFreeBg")
    readonly property color planProText: c("planProText")
    readonly property color planProBg: c("planProBg")
    readonly property color planPremiumText: c("planPremiumText")
    readonly property color planPremiumBg: c("planPremiumBg")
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
