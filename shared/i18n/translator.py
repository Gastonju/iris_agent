"""Traducteur FR/EN pour les textes d'interface, avec bascule à chaud.

Approche : un dictionnaire de traduction pur Python plutôt que le pipeline
Qt Linguist (`.ts`/`.qm`) — celui-ci demande les outils `pylupdate6` et
`lrelease`, absents de ce venv. Le résultat pour l'utilisateur est le même
(bascule instantanée, sans relancer l'app) ; seule la mécanique diffère.

Le français est la langue source : chaque texte du code est écrit en
français et sert de clé de traduction. `tr(text)` renvoie `text` tel quel
en français, ou la traduction si la langue courante est l'anglais et
qu'une entrée existe. Les noms de produit (Focus Guard, Writing Coach...)
et les noms propres (VS Code, Instagram...) ne sont jamais traduits.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

SUPPORTED_LANGUAGES: tuple[str, ...] = ("fr", "en")
DEFAULT_LANGUAGE = "fr"
LANGUAGE_DISPLAY_NAMES: dict[str, str] = {"fr": "Français", "en": "English"}

_EN_TRANSLATIONS: dict[str, str] = {
    # Barre supérieure
    "Bonjour, {name}": "Hello, {name}",
    "Plan Free": "Free plan",
    "Passer à Pro": "Upgrade to Pro",
    "Activer": "Enable",
    # Carte de concentration
    "Concentration aujourd'hui": "Focus today",
    "concentré": "focused",
    "distrait": "distracted",
    "concentré aujourd'hui": "focused today",
    "Pomodoro · cycle {cycle} sur {total}": "Pomodoro · cycle {cycle} of {total}",
    "Pause dans {minutes} min": "Break in {minutes} min",
    # Courbe horaire
    "Concentration par heure": "Focus by hour",
    # Applications / distractions
    "Applications productives": "Productive apps",
    "Distractions interceptées": "Intercepted distractions",
    "{n} distractions interceptées": "{n} intercepted distractions",
    # Catalogue de modules
    "Tes modules": "Your modules",
    "{total} modules · {included} inclus dans ton plan": (
        "{total} modules · {included} included in your plan"
    ),
    "Inclus dans ton plan": "Included in your plan",
    "Débloque avec Pro": "Unlock with Pro",
    "Débloque avec Premium": "Unlock with Premium",
    "En cours": "Running",
    "Bientôt disponible": "Coming soon",
    "Ouvrir": "Open",
    "M'avertir": "Notify me",
    # Taglines des modules (shared/launcher/module_catalog.py)
    "Repère les distractions et te ramène au travail.": (
        "Detects distractions and brings you back to work."
    ),
    "Reformule et corrige tes textes à la volée.": "Rewrites and corrects your text on the fly.",
    "Résume et te lit tes articles à voix haute.": "Summarizes and reads your articles aloud.",
    "Rédige, trie et répond à tes emails plus vite.": (
        "Drafts, sorts, and replies to your emails faster."
    ),
    "Un brief complet avant chaque réunion.": "A full briefing before every meeting.",
    "Un précepteur IA sur n'importe quel sujet.": "An AI tutor on any subject.",
    "Prend des notes intelligentes pendant tes appels.": "Takes smart notes during your calls.",
    "Suit tes dépenses et tient ton budget.": "Tracks your spending and keeps your budget.",
    "Surveille et analyse ton portefeuille.": "Monitors and analyzes your portfolio.",
    "Iris agit pour toi, en toute autonomie.": "Iris takes action for you, fully autonomously.",
    # Barre latérale (navigation "Cockpit")
    "Accueil": "Home",
    "Bilan": "Overview",
    "Consentements": "Consents",
    "Réglages": "Settings",
    "Mode Deep Work": "Deep Work mode",
    "Coupe toutes les alertes et notifications.": "Turns off all alerts and notifications.",
    "Surveillance active · {hours}": "Active monitoring · {hours}",
    "Plan actuel": "Current plan",
    "Débloque {a}, {b} et {n} autres modules.": "Unlock {a}, {b}, and {n} other modules.",
    # Écran "Réglages"
    "Réglages de l'application. Les changements sont enregistrés automatiquement.": (
        "App settings. Changes are saved automatically."
    ),
    "Général": "General",
    "Lancer Iris au démarrage de Windows": "Launch Iris at Windows startup",
    "Les modules cochés démarrent automatiquement.": "Checked modules start automatically.",
    "Réduire dans la barre des tâches à la fermeture": "Minimize to the system tray on close",
    "Iris continue de tourner en arrière-plan.": "Iris keeps running in the background.",
    "Apparence de toutes les fenêtres et popups.": "Appearance of all windows and popups.",
    "Langue de l'interface.": "Interface language.",
    "Réglages des modules": "Module settings",
    "Chaque module a ses propres réglages": "Each module has its own settings",
    "Horaires, alertes, Pomodoro... se règlent depuis la page du module.": (
        "Hours, alerts, Pomodoro... are set from the module's page."
    ),
    "Ouvrir Modules →": "Open Modules →",
    "Compte": "Account",
    "{plan} · {count} modules inclus": "{plan} · {count} modules included",
    # Écran "Modules"
    "{n} actif": "{n} active",
    "{n} actifs": "{n} active",
    "{n} bientôt disponible": "{n} coming soon",
    "{n} bientôt disponibles": "{n} coming soon",
    "{n} à débloquer": "{n} to unlock",
    "Tous · {n}": "All · {n}",
    "Actifs": "Active",
    "Bientôt": "Soon",
    "Verrouillés": "Locked",
    "Actif": "Active",
    "Voir le bilan": "View overview",
    "Configurer": "Configure",
    "Libre": "Flexible",
    "Horaires": "Hours",
    "Seuil d'alerte": "Alert threshold",
    "Classification IA": "AI classification",
    "Activée": "Enabled",
    "Débloquer": "Unlock",
    "Comparer les plans": "Compare plans",
    "{n} modules · tout {previous}, plus": "{n} modules · everything in {previous}, plus",
    "Passer à {plan}": "Upgrade to {plan}",
    # Écran "Bilan"
    "Focus Guard · {datetime}": "Focus Guard · {datetime}",
    "Aujourd'hui": "Today",
    "Semaine": "Week",
    "Mois": "Month",
    "Exporter": "Export",
    "Temps concentré": "Focused time",
    "+{minutes} min vs hier": "+{minutes} min vs yesterday",
    "Temps distrait": "Distracted time",
    "{n} distractions": "{n} distractions",
    "Concentration": "Focus",
    "Ta journée": "Your day",
    "pause": "break",
    "Par catégorie": "By category",
    "Développement": "Development",
    "Réseaux sociaux": "Social media",
    "Vidéo": "Video",
    "Alerte envoyée": "Alert sent",
    "Confirmé par IA": "Confirmed by AI",
    "Jugé légitime": "Deemed legitimate",
    "Résumé de fin de journée": "End-of-day summary",
    "Un popup récapitulatif s'affiche à {hour}, à la fin des horaires de bureau.": (
        "A recap popup appears at {hour}, at the end of office hours."
    ),
    # Fenêtre / réglages
    "Iris — agent personnel": "Iris — personal agent",
    "agent personnel": "personal agent",
    "Thème": "Theme",
    "Langue": "Language",
    "Clair": "Light",
    "Sombre": "Dark",
    "Océan": "Ocean",
    "Contraste élevé": "High contrast",
    # Écran "Consentements"
    "Tu décides de ce qu'Iris peut voir. Chaque accès est révocable à tout moment.": (
        "You decide what Iris can see. Every access can be revoked at any time."
    ),
    "Tes données restent sur ton PC": "Your data stays on your PC",
    (
        "Les captures d'écran vivent uniquement en mémoire et ne sont jamais écrites sur "
        "disque. Tes clés API sont gardées dans le trousseau Windows."
    ): (
        "Screenshots live in memory only and are never written to disk. Your API keys are "
        "kept in Windows Credential Manager."
    ),
    "Accordés": "Granted",
    "Accordé le {date}": "Granted on {date}",
    "Dernière utilisation : {when}": "Last used: {when}",
    "aujourd'hui, 14:52": "today, 2:52 PM",
    "{n} captures aujourd'hui": "{n} screenshots today",
    "Capture d'écran": "Screenshot",
    (
        "Une capture est prise seulement quand une distraction est suspectée, puis "
        "envoyée à l'IA (Groq) pour confirmer. Jamais conservée."
    ): (
        "A screenshot is taken only when a distraction is suspected, then sent to the "
        "AI (Groq) to confirm. Never kept."
    ),
    "Suivi de la fenêtre active": "Active window tracking",
    (
        "Lit le titre et le nom de l'application au premier plan. Analysé "
        "localement, rien ne quitte ton PC."
    ): (
        "Reads the title and name of the foreground application. Analyzed locally, "
        "nothing leaves your PC."
    ),
    "Révoquer": "Revoke",
    "Demandés par d'autres modules": "Requested by other modules",
    "Pas encore demandé": "Not requested yet",
    "Boîte mail": "Mailbox",
    "Lire et rédiger des brouillons d'emails.": "Read and draft emails.",
    "Microphone": "Microphone",
    "Transcrire tes appels en direct.": "Transcribe your calls live.",
    "Calendrier": "Calendar",
    "Préparer les réunions à venir.": "Prepare upcoming meetings.",
    "Comptes bancaires": "Bank accounts",
    "Importer tes transactions.": "Import your transactions.",
    "Tes données": "Your data",
    "Mémoire locale d'Iris": "Iris local memory",
    "Consentements, préférences et historique Focus Guard · {size}": (
        "Consents, preferences, and Focus Guard history · {size}"
    ),
    "Exporter mes données": "Export my data",
    "Tout effacer": "Erase everything",
    # Écran "Focus Guard" (détail / réglages du module)
    "Réglages du module. Les changements sont enregistrés automatiquement.": (
        "Module settings. Changes are saved automatically."
    ),
    "Module activé": "Module enabled",
    "Surveillance": "Monitoring",
    "Bilan et rappels": "Reports and reminders",
    "Horaires de bureau": "Office hours",
    "Capture et alertes actives uniquement pendant cette plage.": (
        "Screenshots and alerts are only active during this window."
    ),
    "Libre · {n} min": "Flexible · {n} min",
    "Pomodoro · {n} min": "Pomodoro · {n} min",
    "Mode par défaut": "Default mode",
    "Rythme utilisé au lancement d'Iris.": "Pace used when Iris starts.",
    "Travail": "Work",
    "Pause courte": "Short break",
    "Pause longue": "Long break",
    "Durées Pomodoro": "Pomodoro durations",
    "Travail, pause courte et pause longue, en minutes.": (
        "Work, short break, and long break, in minutes."
    ),
    "Fermeture automatique du popup": "Automatic popup close",
    "Délai avant fermeture si aucune action n'est prise.": (
        "Delay before closing if no action is taken."
    ),
    "Classification IA par capture d'écran": "AI classification by screenshot",
    "Confirme une distraction suspectée via l'IA (Groq) avant d'alerter.": (
        "Confirms a suspected distraction via AI (Groq) before alerting."
    ),
    "Rappel de pause": "Break reminder",
    "Alerte après une période prolongée sans pause.": (
        "Alert after an extended period without a break."
    ),
    "Historique Focus Guard": "Focus Guard history",
    "Sessions, distractions et classifications enregistrées localement.": (
        "Sessions, distractions, and classifications stored locally."
    ),
    "Effacer l'historique": "Clear history",
    "Données du module": "Module data",
}

_CATALOGS: dict[str, dict[str, str]] = {"en": _EN_TRANSLATIONS}


class Translator(QObject):
    """Langue d'interface courante, avec signal Qt pour la bascule à chaud."""

    language_changed = Signal(str)

    def __init__(self) -> None:
        """Initialise le traducteur sur la langue source (français)."""
        super().__init__()
        self._language = DEFAULT_LANGUAGE

    @property
    def language(self) -> str:
        """Code de la langue courante (`"fr"` ou `"en"`)."""
        return self._language

    def set_language(self, language: str) -> None:
        """Change la langue courante et notifie les abonnés.

        N'a aucun effet si `language` est inconnue ou déjà active.

        Args:
            language: Code de langue (`"fr"` ou `"en"`).
        """
        if language not in SUPPORTED_LANGUAGES or language == self._language:
            return
        self._language = language
        self.language_changed.emit(language)

    def translate(self, text: str) -> str:
        """Traduit `text` (clé = texte source écrit en français) vers la langue courante.

        Nommée `translate` et non `tr` : `QObject` définit déjà une méthode
        statique `tr()` (mécanisme Qt Linguist) — la masquer casserait sa
        signature et serait trompeur, cette traduction-ci n'a rien à voir.

        Args:
            text: Texte source, toujours écrit en français dans le code.

        Returns:
            Le texte traduit, ou `text` tel quel si la langue est le
            français ou si aucune traduction n'existe pour `text`.
        """
        if self._language == DEFAULT_LANGUAGE:
            return text
        return _CATALOGS.get(self._language, {}).get(text, text)


translator = Translator()
tr = translator.translate
