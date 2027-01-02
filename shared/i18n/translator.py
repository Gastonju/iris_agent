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

from datetime import date

from PySide6.QtCore import QDate, QLocale, QObject, Signal

from shared.i18n.company_texts import COMPANY_TEXTS
from shared.i18n.finance_texts import FINANCE_TEXTS

SUPPORTED_LANGUAGES: tuple[str, ...] = ("fr", "en")
DEFAULT_LANGUAGE = "fr"
LANGUAGE_DISPLAY_NAMES: dict[str, str] = {"fr": "Français", "en": "English"}

_EN_TRANSLATIONS: dict[str, str] = {
    # Barre supérieure
    "Bonjour": "Hello",
    "Plan Free": "Free plan",
    "Activer": "Enable",
    # Carte de concentration
    "Concentration aujourd'hui": "Focus today",
    "concentré": "focused",
    "distrait": "distracted",
    "concentré aujourd'hui": "focused today",
    "Pomodoro · session {session} sur {total}": "Pomodoro · session {session} of {total}",
    "cycle {cycle} sur {total}": "cycle {cycle} of {total}",
    "Pomodoro terminé": "Pomodoro finished",
    "Réponds en haut de l'écran : nouveau cycle ou arrêt ?": (
        "Answer at the top of the screen: new cycle or stop?"
    ),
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
    # Taglines des modules (shared/launcher/module_catalog.py)
    "Repère les distractions et te ramène au travail.": (
        "Detects distractions and brings you back to work."
    ),
    "Reformule et corrige tes textes à la volée.": "Rewrites and corrects your text on the fly.",
    "Résume, explique et te lit tes textes, PDF compris.": (
        "Summarizes, explains and reads your texts aloud, PDFs included."
    ),
    "Vérifie le ton et la pièce jointe avant l'envoi.": (
        "Checks the tone and the attachment before you send."
    ),
    "Un brief complet avant chaque réunion.": "A full briefing before every meeting.",
    "Un précepteur IA sur n'importe quel sujet.": "An AI tutor on any subject.",
    "Prend des notes intelligentes pendant tes appels.": "Takes smart notes during your calls.",
    "Montre où part ton argent et tient ton budget.": (
        "Shows where your money goes and tracks your budget."
    ),
    "Te trouve des sociétés à étudier, sources comprises.": (
        "Finds companies for you to look into, sources included."
    ),
    "Prépare tes réservations et tes messages, avec ta confirmation.": (
        "Prepares your bookings and messages, with your confirmation."
    ),
    # Présentation de première ouverture — coquille (Onboarding.qml)
    "Iris — bienvenue": "Iris — welcome",
    "Découvrir": "Discover",
    "Les modules": "The modules",
    "C'est prêt": "You're all set",
    "Voir les modules": "See the modules",
    "Continuer": "Continue",
    "Commencer": "Get started",
    "Passer la visite": "Skip the tour",
    "Précédent": "Back",
    # Présentation de première ouverture — écran "Découvrir"
    # (shared/launcher/qml/OnboardingDiscoverScreen.qml)
    "Bienvenue sur Iris": "Welcome to Iris",
    "Un assistant qui reste en arrière-plan sur ton ordinateur et t'aide au bon moment.": (
        "An assistant that stays in the background on your computer and helps at the right time."
    ),
    "Il veille sur ta concentration": "It looks after your focus",
    "Il compte ton temps et te prévient quand tu décroches.": (
        "It tracks your time and lets you know when you drift off."
    ),
    "Il t'aide là où tu travailles": "It helps right where you work",
    "Corriger un texte ou un mail, résumer un PDF, expliquer une image, réviser un cours.": (
        "Fix a text or an email, summarize a PDF, explain a picture, review a course."
    ),
    "Il garde tes échéances en vue": "It keeps your deadlines in sight",
    "Tes devoirs, tes examens et tes agendas Google et Outlook au même endroit.": (
        "Your homework, your exams and your Google and Outlook calendars in one place."
    ),
    "Il travaille sur ton PC": "It works on your PC",
    (
        "Aucune image de ton écran sans ton geste. L'IA ne sert que si tu l'acceptes, module par "
        "module."
    ): (
        "No picture of your screen unless you take one. The AI is used only if you agree, module "
        "by module."
    ),
    # Présentation de première ouverture — écran "Les modules"
    # (shared/launcher/qml/OnboardingModulesScreen.qml)
    "Plan": "Plan",
    "Disponible": "Available",
    "En préparation": "Coming soon",
    "Disponible dès aujourd'hui.": "Available today.",
    "Pas encore disponible : l'animation montre ce qu'il fera.": (
        "Not available yet: the animation shows what it will do."
    ),
    # Scènes par module, écran "Les modules" (shared/launcher/qml/*Scene.qml)
    "Exemple fictif": "Fictional example",
    "Budget de décembre": "December budget",
    "Courses": "Groceries",
    "Transport": "Transport",
    "Sorties": "Going out",
    "162 € sur 250 €": "€162 of €250",
    "38 € sur 90 €": "€38 of €90",
    "118 € sur 100 €": "€118 of €100",
    "Sorties : 18 € de plus que ton budget.": "Going out: €18 over your budget.",
    "Réserve une table vendredi.": "Book a table on Friday.",
    "À quelle heure, et pour combien ?": "What time, and for how many?",
    "20 h, on est deux.": "8pm, we're two.",
    "Table pour 2, vendredi à 20 h": "Table for 2, Friday at 8pm",
    "Confirmer": "Confirm",
    "Annuler": "Cancel",
    "Rien ne part sans ta confirmation.": "Nothing goes out without your confirmation.",
    "Point projet dans 15 min": "Project check-in in 15 min",
    "Avec qui": "With whom",
    "Camille, cheffe de projet": "Camille, project lead",
    "Dernier échange": "Last exchange",
    "Le planning de janvier, lundi": "January's schedule, Monday",
    "À demander": "To ask about",
    "La date de livraison": "The delivery date",
    "Compilation de chats, 40 min - YouTube": "Cat compilation, 40 min - YouTube",
    "12 min sur YouTube. On reprend ?": "12 min on YouTube. Back to work?",
    "Ignorer": "Dismiss",
    "Je reprends": "Back to work",
    "Compte rendu": "Report",
    "Les ": "The ",
    "résultat": "result",
    "résultats": "results",
    " sont très bons.": " are very good.",
    "Après « Les », le nom prend un s.": "Plural nouns take an s.",
    "Après « She », le verbe prend un s.": "After “She”, the verb takes an s.",
    "Corrigé": "Fixed",
    "À : Madame Durand": "To: Madame Durand",
    "Objet : Rapport de stage": "Subject: Internship report",
    "Exercice 2": "Exercise 2",
    "Dérive f(x) = x² + 3x.": "Differentiate f(x) = x² + 3x.",
    "Dérive chaque terme, l'un après l'autre.": "Differentiate each term, one after the other.",
    "Question": "Question",
    "À quoi sert une dérivée ?": "What's a derivative for?",
    "À mesurer à quelle vitesse une quantité change.": "To measure how fast a quantity changes.",
    "La dérivée de la position, c'est la vitesse.": "The derivative of position is speed.",
    "À revoir": "Review again",
    "Je savais": "I knew it",
    "Thèse": "Thesis",
    "Les taux vont rester hauts.": "Rates will stay high.",
    "Chiffre clé": "Key figure",
    "Inflation à 3,1 % (exemple).": "Inflation at 3.1% (example).",
    "L'image entourée": "The circled picture",
    "Les prix montent moins vite depuis juin.": "Prices have been rising more slowly since June.",
    "Une société à étudier": "A company to look into",
    "Et le risque de ton portefeuille, les tendances, l'actualité et l'économie.": (
        "And your portfolio's risk, the trends, the news and the economy."
    ),
    "Ses ventes": "Its sales",
    "+79 % en un an": "+79% in a year",
    "Son action": "Its share price",
    "−40 % depuis son plus haut": "−40% from its high",
    "Micro actif, avec ton accord": "Mic active, with your consent",
    "« Vous pouvez livrer avant la fin du mois ? »": (
        '"Can you deliver before the end of the month?"'
    ),
    "Idée de réponse": "Reply idea",
    "Oui, si le contenu est validé vendredi.": "Yes, if the content is approved on Friday.",
    # Descriptions longues des modules (présentation de première ouverture,
    # voir `onboarding_wizard.py` et `module_catalog.build_catalog`)
    (
        "Repère les distractions et te ramène au travail. Il a aussi un "
        "Pomodoro, un mode Deep Work qui réduit les fenêtres qui distraient, "
        "des rappels de pause et un bilan le soir."
    ): (
        "Detects distractions and brings you back to work. It also has a "
        "Pomodoro, a Deep Work mode that shrinks distracting windows, break "
        "reminders, and an evening summary."
    ),
    (
        "Souligne tes fautes pendant que tu écris, en français et en anglais : dans tes mails, "
        "tes messages, Word ou PowerPoint. Un clic les corrige, t'explique la règle ou "
        "reformule ton texte."
    ): (
        "Underlines your mistakes as you write, in French and in English: in your emails, your "
        "messages, Word or PowerPoint. One click fixes them, explains the rule or rewrites your "
        "text."
    ),
    (
        "Relit ton mail avant l'envoi : un ton trop familier pour un prof ou un employeur, un "
        "fichier annoncé mais oublié, même sans les mots « pièce jointe ». C'est toujours toi "
        "qui envoies."
    ): (
        "Reviews your email before sending: a tone too casual for a teacher or an employer (in "
        "French), a file you mentioned but forgot, even without the word “attached”. You're "
        "always the one who sends it."
    ),
    (
        "Bloqué sur un exercice ? Il te donne un indice, pas la réponse. À partir de ton cours "
        "(PDF, vidéo, enregistrement, photos), il fait un plan de révision, une carte mentale, un "
        "podcast et des quiz, t'explique chaque thème et prépare des fiches qui reviennent au bon "
        "moment. Tes erreurs décident de la suite."
    ): (
        "Stuck on an exercise? It gives you a hint, not the answer. From your course (PDF, video, "
        "recording, photos), it makes a study plan, a mind map, a podcast and quizzes, explains "
        "each topic and makes flashcards that come back at the right time. Your mistakes decide "
        "what comes next."
    ),
    (
        "Sélectionne un passage, ouvre un article ou un PDF, ou entoure une image n'importe où à "
        "l'écran : Iris le résume ou l'explique, schémas compris. Il te montre la phrase "
        "d'origine, répond à tes questions et lit à voix haute."
    ): (
        "Select a passage, open an article or a PDF, or circle a picture anywhere on your "
        "screen: Iris summarizes or explains it, diagrams included. It shows you the original "
        "sentence, answers your questions and reads aloud."
    ),
    (
        "Cherche des sociétés dont les ventes montent fort et dont l'action a beaucoup baissé sans "
        "raison visible, avec leurs sources, les arguments contre et le bilan des anciennes. "
        "Presque toutes celles qu'il montre sont américaines : ailleurs, le document officiel "
        "manque. Fait la fiche d'une société, à garder en PDF. Mesure ton "
        "portefeuille, entré à la main ou depuis le relevé de n'importe quel courtier : ce qu'il "
        "vaut, son risque, de quelles monnaies il dépend ; il reste chiffré sur ton PC. Montre "
        "aussi les tendances des matières premières, des secteurs, des pays, des obligations "
        "d'État et des devises, les événements dont parle la presse, les taux et la hausse des "
        "prix en chiffres officiels, et de jeunes sociétés à surveiller. Iris n'est pas un "
        "conseiller financier."
    ): (
        "Looks for companies whose sales are rising fast and whose share price has fallen a lot "
        "for no visible reason, with their sources, the case against them and how past ones "
        "turned out. Nearly all those it shows are American: elsewhere, the official document is "
        "missing. Builds a company sheet you can keep as a PDF. Measures "
        "your portfolio, typed in or read from any broker's statement: what it is worth, its "
        "risk, which currencies it depends on; it stays encrypted on your PC. Also shows the "
        "trends of raw materials, sectors, countries, government bonds and currencies, the events "
        "the press is talking about, interest rates and inflation in official figures, and young "
        "companies to watch. Iris is not a financial adviser."
    ),
    "Donne-lui le relevé de n'importe quelle banque, en CSV, Excel ou PDF. Il vérifie le solde au "
    "centime quand le relevé le donne, classe tes dépenses, tient ton budget, repère tes "
    "abonnements et te rappelle les échéances, comme les impôts. Quand tu importes un relevé, rien "
    "n'est envoyé : tout reste sur ton PC, dans un fichier que seul Iris peut lire.": (
        "Give it the statement of any bank, as CSV, Excel or PDF. It checks the balance to the "
        "cent when the statement gives it, sorts your spending, tracks your budget, spots your "
        "subscriptions and reminds you of due dates, like taxes. When you import a statement, "
        "nothing is sent: everything stays on your PC, in a file only Iris can read."
    ),
    (
        "Écris ou dis « réserve une table vendredi et préviens Thomas ». Iris demande ce qui "
        "manque, puis attend ta confirmation. Il ouvre alors la bonne page ou le message déjà "
        "écrit, et note la date dans ton agenda. C'est toujours toi qui envoies et qui paies."
    ): (
        "Type or say “book a table on Friday and tell Thomas”. Iris asks for whatever is "
        "missing, then waits for your confirmation. It then opens the right page or the message "
        "already written, and puts the date in your calendar. You are always the one who sends "
        "and pays."
    ),
    (
        "15 minutes avant une réunion : avec qui tu as rendez-vous, vos "
        "derniers échanges et quoi demander."
    ): ("15 minutes before a meeting: who you're meeting, your latest exchanges, and what to ask."),
    (
        "Pendant un appel : transcription et idées de réponse. Après : un "
        "résumé avec les choses à faire."
    ): ("During a call: transcript and reply ideas. Afterwards: a summary with the things to do."),
    # Barre latérale (navigation "Cockpit")
    "Accueil": "Home",
    "Bilan": "Overview",
    "Consentements": "Consents",
    "Réglages": "Settings",
    "Mode Deep Work": "Deep Work mode",
    "Coupe toutes les alertes et notifications.": "Turns off all alerts and notifications.",
    "Surveillance active · {hours}": "Active monitoring · {hours}",
    "Surveillance en pause": "Monitoring paused",
    "Temps compté · alertes dès {hour}": "Time tracked · alerts from {hour}",
    "Pomodoro inactif": "Pomodoro off",
    "Choisis le mode Pomodoro pour lancer un cycle": "Pick Pomodoro mode to start a cycle",
    "Reprise dans {minutes} min": "Back to work in {minutes} min",
    "1 distraction interceptée": "1 intercepted distraction",
    "1 distraction": "1 distraction",
    "Plan actuel": "Current plan",
    "Plus tard, avec Pro et Premium : {a}, {b} et {n} autres modules.": (
        "Later, with Pro and Premium: {a}, {b}, and {n} other modules."
    ),
    "Plus tard, avec Pro et Premium : {modules}.": "Later, with Pro and Premium: {modules}.",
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
    "Vider": "Clear",
    "Vider le cache": "Clear the cache",
    (
        "Pour tous les modules concernés. Iris redemandera à l'IA pour chaque "
        "application ou fenêtre déjà connue."
    ): (
        "For every module concerned. Iris will ask the AI again for each app or "
        "window it already knows."
    ),
    "Iris redemandera à l'IA pour chaque application ou fenêtre déjà connue. Continuer ?": (
        "Iris will ask the AI again for each app or window it already knows. Continue?"
    ),
    "Revoir": "Replay",
    "Revoir la présentation": "Replay the walkthrough",
    "Les pages de découverte affichées au tout premier lancement.": (
        "The discovery pages shown on the very first launch."
    ),
    "Réglages des modules": "Module settings",
    "Chaque module a ses propres réglages": "Each module has its own settings",
    "Horaires, alertes, Pomodoro... se règlent depuis la page du module.": (
        "Hours, alerts, Pomodoro... are set from the module's page."
    ),
    "Ouvrir Modules →": "Open Modules →",
    "Compte": "Account",
    "{plan} · {count} modules inclus. Pro et Premium n'existent pas encore.": (
        "{plan} · {count} modules included. Pro and Premium do not exist yet."
    ),
    # Écran "Modules"
    "{n} actif": "{n} active",
    "{n} actifs": "{n} active",
    "{n} bientôt disponible": "{n} coming soon",
    "{n} bientôt disponibles": "{n} coming soon",
    "{n} plus tard": "{n} later",
    "Tous · {n}": "All · {n}",
    "Actifs": "Active",
    "Bientôt": "Soon",
    "Verrouillés": "Locked",
    "Actif": "Active",
    "Désactivé": "Disabled",
    "En pause": "Paused",
    "Voir le bilan": "View overview",
    "Configurer": "Configure",
    "Libre": "Flexible",
    "Mode": "Mode",
    "Horaires": "Hours",
    "Seuil d'alerte": "Alert threshold",
    "Classification IA": "AI classification",
    "Activée": "Enabled",
    "Désactivée": "Disabled",
    "Comparer les plans": "Compare plans",
    "{n} modules · tout {previous}, plus": "{n} modules · everything in {previous}, plus",
    # Écran "Bilan"
    "Focus Guard · {datetime}": "Focus Guard · {datetime}",
    "Aujourd'hui": "Today",
    "Semaine": "Week",
    "Mois": "Month",
    "Exporter": "Export",
    "Temps concentré": "Focused time",
    "Hier : {duration}": "Yesterday: {duration}",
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
    "Distraction confirmée (IA)": "Distraction confirmed (AI)",
    "Jugée légitime (IA)": "Deemed legitimate (AI)",
    "Journal du jour": "Today's log",
    "Aucun événement aujourd'hui.": "No events today.",
    "Jour par jour": "Day by day",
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
    (
        "Quand une activité n'est pas reconnue par les règles locales, le titre de "
        "la fenêtre et le nom de l'application sont envoyés à l'IA (Groq) pour "
        "trancher si c'est une distraction. Jamais de capture d'écran. Le titre et "
        "la réponse restent enregistrés sur ton PC, pour ne pas redemander."
    ): (
        "When an activity isn't recognized by the local rules, the window title and "
        "app name are sent to the AI (Groq) to decide whether it's a distraction. "
        "Never a screenshot. The title and the answer stay stored on your PC, so it "
        "doesn't have to ask again."
    ),
    "Classification IA (cas ambigus)": "AI classification (edge cases)",
    "Accordés": "Granted",
    "Accordé le {date}": "Granted on {date}",
    "Dernière utilisation : {when}": "Last used: {when}",
    "aujourd'hui, 14:52": "today, 2:52 PM",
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
    "Micro pendant tes appels": "Microphone during your calls",
    "Transcrire tes appels en direct.": "Transcribe your calls live.",
    "Calendrier": "Calendar",
    "Préparer les réunions à venir.": "Prepare upcoming meetings.",
    "Tes données": "Your data",
    "Mémoire locale d'Iris": "Iris local memory",
    "Tes réglages, tes accords et ce que retiennent les modules, dans un seul dossier.": (
        "Your settings, your consents and what the modules remember, in a single folder."
    ),
    "Ouvrir le dossier": "Open folder",
    # Écran "Focus Guard" (détail / réglages du module)
    "Réglages du module. Les changements sont enregistrés automatiquement.": (
        "Module settings. Changes are saved automatically."
    ),
    "Module activé": "Module enabled",
    "Surveillance": "Monitoring",
    "Bilan et rappels": "Reports and reminders",
    "Horaires de bureau": "Office hours",
    "Iris compte ton temps à toute heure. Hors de cette plage, pas d'alerte, sauf en Pomodoro ou"
    " en Deep Work.": (
        "Iris tracks your time around the clock. Outside this window, no alerts except in Pomodoro"
        " or Deep Work."
    ),
    "Libre · {n} min": "Flexible · {n} min",
    "Pomodoro · {n} min": "Pomodoro · {n} min",
    "Mode par défaut": "Default mode",
    "Rythme utilisé au lancement d'Iris.": "Pace used when Iris starts.",
    "Forçage manuel": "Manual override",
    "Force la surveillance active ou inactive, même hors ou pendant les horaires de bureau.": (
        "Forces monitoring on or off, even outside or during office hours."
    ),
    "Forcer active": "Force on",
    "Forcer inactive": "Force off",
    "Mode actif": "Active mode",
    "Focus Guard surveille par défaut — active Pomodoro ou Deep Work depuis ce socle.": (
        "Focus Guard monitors by default — turn on Pomodoro or Deep Work from here."
    ),
    "Travail": "Work",
    "Pause courte": "Short break",
    "Pause longue": "Long break",
    "Durées Pomodoro": "Pomodoro durations",
    "Travail, pause courte et pause longue, en minutes.": (
        "Work, short break, and long break, in minutes."
    ),
    "Le temps de travail doit être entre {min} et {max} min.": (
        "Work time must be between {min} and {max} min."
    ),
    "Une pause ne peut pas dépasser le temps de travail.": (
        "A break cannot be longer than the work time."
    ),
    "Cycles Pomodoro": "Pomodoro cycles",
    "Après le dernier cycle, Iris te demande si tu repars.": (
        "After the last cycle, Iris asks whether you want to go again."
    ),
    "Sessions par cycle": "Sessions per cycle",
    "Cycles": "Cycles",
    "Fermeture automatique du popup": "Automatic popup close",
    "Délai avant fermeture si aucune action n'est prise.": (
        "Delay before closing if no action is taken."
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
    "Effacer l'historique de Focus Guard ?": "Clear the Focus Guard history?",
    (
        "Tes bilans du jour, de la semaine et du mois repartiront de zéro. Ta liste « Toujours "
        "du travail » ne change pas. C'est définitif."
    ): (
        "Your daily, weekly and monthly reports will start from zero. Your “Always work” list "
        "does not change. This cannot be undone."
    ),
    "Iris n'a pas pu effacer l'historique. Réessaie dans un instant.": (
        "Iris could not clear the history. Try again in a moment."
    ),
    "Toujours du travail": "Always work",
    "Pages et applis de travail": "Work pages and apps",
    (
        "Quand Iris se trompe, clique « C'est du travail » sur l'alerte : elle ne "
        "signalera plus cette page ou cette appli."
    ): (
        "When Iris gets it wrong, click “It's work” on the alert: it will stop "
        "flagging that page or app."
    ),
    "Retirer": "Remove",
    "Données du module": "Module data",
    "L'IA": "The AI",
    "Iris peut s'aider de l'IA": "Iris can get help from AI",
    (
        "L'IA (Groq) est un service sur Internet. Voici ce que chaque module lui envoie. "
        "Si tu réponds non, rien n'est envoyé."
    ): (
        "The AI (Groq) is a service on the Internet. Here is what each module sends to it. "
        "If you answer no, nothing is sent."
    ),
    (
        "Quand Iris hésite : le titre de la fenêtre et le nom de l'application, pour savoir "
        "si c'est une distraction. Jamais de capture d'écran."
    ): (
        "When Iris is unsure: the window title and the app name, to know whether it's a "
        "distraction. Never a screenshot."
    ),
    (
        "Quand tu cliques sur sa pastille : le texte que tu écris, pour trouver plus de fautes "
        "et le reformuler. Jamais pendant que tu tapes."
    ): (
        "When you click its badge: the text you are writing, to find more mistakes and rewrite "
        "it. Never while you type."
    ),
    (
        "Quand tu lui demandes de l'aide ou un quiz : l'exercice ou le cours avec ses schémas, "
        "tes erreurs d'avant et tes réponses, relues tant que le panneau est ouvert."
    ): (
        "When you ask it for help or a quiz: the exercise or the lesson with its diagrams, your "
        "past mistakes and your answers, checked as long as the panel is open."
    ),
    (
        "Quand tu demandes un résumé, une explication ou une réponse : le texte choisi, "
        "l'article ou le PDF entier avec ses images, ou l'image que tu entoures à l'écran."
    ): (
        "When you ask for a summary, an explanation or an answer: the text you selected, the "
        "whole article or PDF with its pictures, or the picture you circle on screen."
    ),
    (
        "Tes demandes et les fiches pas encore terminées, sans leurs numéros, leurs e-mails ni ta "
        "liste de contacts. Quand Iris téléphone : vos noms, « Quoi dire » et ce qu'elle entend."
    ): (
        "Your requests, and unfinished cards without their numbers or emails. Never your contact "
        "list. When Iris phones: both names, “What to say” and what it hears."
    ),
    # Autonomous Actions : textes des fiches (shared/action_texts.py)
    "ce que tu réserves": "what you are booking",
    "le jour": "the day",
    "l'heure": "the time",
    "le nombre de personnes": "the number of people",
    "le moyen d'envoi": "a way to send it",
    "le numéro de téléphone": "the phone number",
    "l'adresse e-mail": "the email address",
    "le texte du message": "the text of the message",
    "le film": "the film",
    "le titre": "the title",
    "Ce jour est passé.": "This day has passed.",
    "Cette heure est passée.": "This time has passed.",
    "Le nombre de personnes va de 1 à {n}.": "The number of people goes from 1 to {n}.",
    "Vérifie le numéro : il commence par l'indicatif du pays, comme +33.": (
        "Check the number: it starts with the country code, like +33."
    ),
    "Vérifie l'adresse e-mail.": "Check the email address.",
    "Table : {place}": "Table: {place}",
    "Table au restaurant": "Table at a restaurant",
    "Cinéma : {film}": "Cinema: {film}",
    "Cinéma": "Cinema",
    "Réservation": "Booking",
    "Message à {name}": "Message to {name}",
    "Appel à {name}": "Call to {name}",
    "Appel": "Call",
    "Message": "Message",
    "Évènement": "Event",
    "{day} à {time}": "{day} at {time}",
    "toute la journée": "all day",
    "1 personne": "1 person",
    "{n} personnes": "{n} people",
    "Il me manque {first} et {last}.": "I still need {first} and {last}.",
    "Il me manque {first}.": "I still need {first}.",
    "C'est prêt. Relis, puis confirme.": "It's ready. Check it, then confirm.",
    "C'est retiré.": "It's removed.",
    "C'est corrigé.": "It's corrected.",
    "Si tu avais déjà réservé, préviens le lieu toi-même.": (
        "If you had already booked, tell the place yourself."
    ),
    "séances": "showtimes",
    "une table": "a table",
    "des places pour « {film} »": "seats for “{film}”",
    "{thing} pour {people}": "{thing} for {people}",
    "Bonjour,": "Hello,",
    "Je voudrais réserver {wanted}, {when}.": "I would like to book {wanted}, {when}.",
    "Je voudrais faire une réservation : {wanted}, {when}.": (
        "I would like to make a booking: {wanted}, {when}."
    ),
    "Précision : {wish}.": "Please note: {wish}.",
    "La réservation est au nom de {name}.": "The booking is under the name {name}.",
    "Est-ce possible ?": "Is that possible?",
    "Merci d'avance.": "Thank you in advance.",
    "Réservation, {when}": "Booking, {when}",
    # Autonomous Actions : accord (shared/launcher/actions_screen.py)
    "Comprendre tes demandes avec l'IA": "Understanding your requests with AI",
    (
        "Quand tu envoies une demande, ses mots partent à l'IA (Groq), avec ce que disent les "
        "fiches pas encore terminées : noms, lieux, dates et messages. Jamais leurs numéros de "
        "téléphone ni leurs adresses e-mail, ni ta liste de contacts. Quand Iris téléphone à ta "
        "place, partent aussi ton nom, celui de la personne appelée, ce que dit « Quoi dire », "
        "même un numéro, et ce que cette personne dit pendant l'appel. Sans cet accord, tu "
        "remplis les fiches toi-même."
    ): (
        "When you send a request, its words go to the AI (Groq), with what the cards you have not "
        "finished yet say: names, places, dates and messages. Never their phone numbers or "
        "email addresses, nor your contact list. When Iris phones for you, your name, the name of "
        "the person called, what “What to say” says, even a number, and what that person says "
        "during the call go too. Without this permission, you fill in the cards yourself."
    ),
    # Autonomous Actions : demander (shared/launcher/actions_ask_page.py)
    "Historique": "History",
    "Iris a arrêté d'écouter. Relis ta demande, puis envoie-la.": (
        "Iris has stopped listening. Read your request again, then send it."
    ),
    "Que veux-tu organiser ?": "What would you like to organise?",
    "Iris prépare, tu confirmes : rien ne part sans toi.": (
        "Iris prepares, you confirm: nothing goes out without you."
    ),
    "Ta demande": "Your request",
    "Retiré : {titles}": "Removed: {titles}",
    "Remettre": "Put back",
    "Tout masquer": "Hide all",
    "Masquer ce qui est fini": "Hide what is finished",
    "Ta demande : « {request} »": "Your request: “{request}”",
    "Exemple : {text}": "Example: {text}",
    "Réserve une table vendredi à 20 h pour deux, et préviens Thomas": (
        "Book a table for two on Friday at 8 pm, and let Thomas know"
    ),
    "Trouve deux places de cinéma pour samedi soir": "Find two cinema seats for Saturday evening",
    "Plutôt à 21 h, et préviens aussi Julie": "Make it 9 pm, and let Julie know too",
    "Note le dentiste mardi à 9 h, et ajoute « rendre le devoir » pour lundi": (
        "Note the dentist on Tuesday at 9 am, and add “hand in the homework” for Monday"
    ),
    "Iris prépare tes fiches…": "Iris is preparing your cards…",
    (
        "Iris n'a pas trouvé d'action à préparer. Il sait préparer une réservation, un message ou "
        "un appel, et noter un évènement ou une tâche."
    ): (
        "Iris found nothing to prepare. It can prepare a booking, a message or a call, and note an "
        "event or a task."
    ),
    (
        "Iris n'a rien trouvé à préparer ni à changer. Une fiche se confirme avec son bouton, et "
        "une réservation va dans ton agenda quand tu cliques sur « C'est réservé »."
    ): (
        "Iris found nothing to prepare or change. A card is confirmed with its button, and a "
        "booking goes into your calendar when you click “It's booked”."
    ),
    "Ce qui est déjà noté se change dans « Calendrier » ou « À faire ».": (
        "What is already noted can be changed in “Calendar” or “To do”."
    ),
    "Iris n'a peut-être pas tout noté. Compare avec ta demande, et redemande ce qui manque.": (
        "Iris may have missed something. Compare with your request, and ask for what is missing."
    ),
    "Accepter": "Accept",
    "Autonomous Actions est en pause": "Autonomous Actions is paused",
    "Allume-le pour demander, réserver et écrire.": "Turn it on to ask, book and write.",
    "Ou remplis une fiche toi-même": "Or fill in a card yourself",
    "Nouvelle fiche : {name}": "New card: {name}",
    "Table": "Table",
    "Autre réservation": "Other booking",
    "Tout est prêt": "Everything is ready",
    "Parler": "Speak",
    "Télécharger": "Download",
    "Téléchargement de son oreille": "Downloading its ear",
    (
        "Pour parler à Iris, il faut télécharger son oreille, qui écrit ce que tu dis : {mb} Mo, "
        "une seule fois. Ta voix reste sur ce PC."
    ): (
        "To talk to Iris, you need to download its ear, which writes down what you say: {mb} MB, "
        "just once. Your voice stays on this PC."
    ),
    "Terminer et envoyer": "Finish and send",
    "J'écoute…": "Listening…",
    "J'écris ce que tu as dit…": "Writing down what you said…",
    "Aucun micro ne répond. Branche-en un, ou autorise-le dans les réglages de ton PC.": (
        "No microphone is responding. Plug one in, or allow it in your PC's settings."
    ),
    "Ça n'a pas marché. Réessaie, ou écris ta demande.": (
        "That did not work. Try again, or type your request."
    ),
    # Autonomous Actions : champs d'une fiche (shared/launcher/actions_form.py)
    "Facultatif": "Optional",
    "Facultatif : sinon, tu choisis dans WhatsApp": "Optional: otherwise, you choose in WhatsApp",
    "Facultatif : sinon, tu choisis dans ton appli": "Optional: otherwise, you choose in your app",
    "Souhait": "Special request",
    "Facultatif : en terrasse, une chaise haute…": "Optional: on the terrace, a high chair…",
    "Restaurant": "Restaurant",
    "Ville": "Town",
    "Film": "Film",
    "Ce que tu réserves": "What you are booking",
    "Jour": "Day",
    "Heure": "Time",
    "Durée": "Length",
    "Personnes": "People",
    "Pour le": "Due",
    "Sorte": "Kind",
    "Objet": "Subject",
    "À qui": "To",
    "Choisir le jour": "Choose the day",
    "Choisir l'heure": "Choose the time",
    "Comment réserver": "How to book",
    "Par quel moyen": "By what means",
    "En ligne": "Online",
    "Par téléphone": "By phone",
    "Par e-mail": "By email",
    "WhatsApp": "WhatsApp",
    "À copier": "To copy",
    "Numéro de téléphone": "Phone number",
    "Adresse e-mail": "Email address",
    "{m} min": "{m} min",
    "{h} h": "{h} h",
    "{h} h {m:02d}": "{h} h {m:02d}",
    "à remplir": "to fill in",
    "Dans tes contacts, clique sur la bonne personne :": (
        "In your contacts, click the right person:"
    ),
    "Il y en a {n} de plus : écris le nom entier.": "There are {n} more: type the full name.",
    "déjà passé": "already past",
    "déjà passée": "already past",
    "de 1 à {n}": "from 1 to {n}",
    "à vérifier, comme +33 6 12 34 56 78": "to check, like +33 6 12 34 56 78",
    "à vérifier, comme prenom@exemple.fr": "to check, like name@example.com",
    "{n} lettres au plus, la fin n'y est pas": "{n} letters at most, the end is missing",
    # Autonomous Actions : une fiche (shared/launcher/actions_step_card.py)
    "Confirmer et ouvrir Google Maps": "Confirm and open Google Maps",
    "Ouvre Google Maps dans ton navigateur. Tu réserves toi-même.": (
        "Opens Google Maps in your browser. You make the booking yourself."
    ),
    "Confirmer et ouvrir Google": "Confirm and open Google",
    "Ouvre une recherche Google dans ton navigateur. Tu réserves toi-même.": (
        "Opens a Google search in your browser. You make the booking yourself."
    ),
    "Confirmer et voir quoi dire": "Confirm and see what to say",
    "Montre le numéro et ce qu'il faut dire. C'est toi qui appelles.": (
        "Shows the number and what to say. You make the call."
    ),
    "Confirmer et ouvrir l'e-mail": "Confirm and open the email",
    "Prépare la demande dans ton appli de mail. Tu appuies sur Envoyer.": (
        "Prepares the request in your email app. You press Send."
    ),
    "Confirmer et ouvrir WhatsApp": "Confirm and open WhatsApp",
    "Ouvre wa.me, le site de WhatsApp, avec ton message déjà écrit. Tu appuies sur Envoyer.": (
        "Opens wa.me, the WhatsApp website, with your message already written. You press Send."
    ),
    (
        "Ouvre wa.me, le site de WhatsApp, avec ton message déjà écrit. Tu choisis à qui "
        "l'envoyer, puis tu appuies sur Envoyer."
    ): (
        "Opens wa.me, the WhatsApp website, with your message already written. You choose who "
        "gets it, then press Send."
    ),
    "Prépare le message dans ton appli de mail. Tu appuies sur Envoyer.": (
        "Prepares the message in your email app. You press Send."
    ),
    (
        "Prépare le message dans ton appli de mail. Tu choisis à qui l'envoyer, puis tu appuies "
        "sur Envoyer."
    ): "Prepares the message in your email app. You choose who gets it, then press Send.",
    "Confirmer et copier le texte": "Confirm and copy the text",
    "Copie le message. Tu le colles où tu veux.": (
        "Copies the message. You paste it wherever you like."
    ),
    "Confirmer et ajouter à l'agenda": "Confirm and add to the calendar",
    "Ajoute l'évènement à l'agenda d'Iris, et à ton compte en ligne s'il est relié.": (
        "Adds the event to the Iris calendar, and to your online account if one is linked."
    ),
    "Confirmer et noter la tâche": "Confirm and add the task",
    "Ajoute la tâche à « À faire ».": "Adds the task to “To do”.",
    "Ajoute la tâche à « À faire », et à ton agenda en ligne s'il est relié.": (
        "Adds the task to “To do”, and to your online calendar if one is linked."
    ),
    "Rien n'a été fait : la fiche venait de changer. Relis-la, puis confirme à nouveau.": (
        "Nothing was done: the card had just changed. Read it again, then confirm once more."
    ),
    (
        "Rien ne s'est ouvert : ce PC n'a pas trouvé d'appli pour ça. Choisis un autre moyen, ou "
        "réessaie."
    ): "Nothing opened: this PC found no app for it. Choose another way, or try again.",
    "Rien ne s'est ouvert : ce PC n'a pas trouvé d'appli pour ça. Essaie « Ouvrir à nouveau ».": (
        "Nothing opened: this PC found no app for it. Try “Open again”."
    ),
    (
        "Iris n'a pas pu l'enregistrer. Vérifie qu'il reste de la place sur ton disque, puis "
        "réessaie."
    ): "Iris could not save it. Check that there is room left on your disk, then try again.",
    "Iris l'ajoute à ton agenda…": "Iris is adding it to your calendar…",
    # Autonomous Actions : un appel où Iris parle (actions_step_card.py, ai_call.py)
    "Quoi dire": "What to say",
    "Facultatif : Iris le dit à ta place. Vide, c'est toi qui parles.": (
        "Optional: Iris says it for you. If empty, you do the talking."
    ),
    "Confirmer : Iris appelle": "Confirm: Iris calls",
    (
        "Iris appelle avec ton téléphone, dit ton nom et que c'est une IA, puis parle à ta place. "
        "Ce qu'elle entend est transformé en texte sur ton PC, puis envoyé à l'IA (Groq). L'appel "
        "n'est pas enregistré. Tu peux reprendre la main à tout moment."
    ): (
        "Iris calls with your phone, says your name and that it is an AI, then talks for you. "
        "What it hears is turned into text on your PC, then sent to the AI (Groq). The call is "
        "not recorded. You can take over at any time."
    ),
    "Iris s'occupe de l'appel. Suis-le sur la carte, dans le coin de ton écran.": (
        "Iris is handling the call. Follow it on the card, in the corner of your screen."
    ),
    "Iris est déjà au téléphone. Attends la fin de l'appel.": (
        "Iris is already on the phone. Wait for the call to end."
    ),
    "Iris doit dire pour qui elle appelle : écris ton nom dans l'onglet « Réglages ».": (
        "Iris has to say who the call is for: write your name in the “Settings” tab."
    ),
    (
        "Pour parler à ta place, Iris a besoin de ton accord pour l'IA : clique sur « Accepter », "
        "en haut de cette page."
    ): (
        "To talk for you, Iris needs your permission to use the AI: click “Accept” at the top of "
        "this page."
    ),
    (
        "Pour appeler à ta place, Iris se sert de ton téléphone : relie-le à « Mobile connecté », "
        "sur ce PC, Bluetooth allumé."
    ): (
        "To call for you, Iris uses your phone: connect it to Phone Link on this PC, with "
        "Bluetooth on."
    ),
    (
        "Déconnecte ton casque Bluetooth de ce PC : « Mobile connecté » ne sait pas appeler avec "
        "lui."
    ): ("Disconnect your Bluetooth headset from this PC: Phone Link cannot make calls with it."),
    (
        "Ton micro est coupé dans Windows (Paramètres, Système, Son) : réactive-le, sinon Iris "
        "n'entend rien de l'appel. Il ne sera pas transmis."
    ): (
        "Your microphone is muted in Windows (Settings, System, Sound): unmute it, otherwise Iris "
        "hears nothing of the call. It will not be sent."
    ),
    "Langue de l'appel": "Language of the call",
    (
        "Clique sur « Télécharger », en haut de cette page : Iris pourra comprendre ce qu'on lui "
        "répond."
    ): "Click “Download” at the top of this page, so that Iris can understand the answers.",
    "La voix d'Iris manque dans cette langue. Choisis l'autre, ou réinstalle Iris.": (
        "The voice of Iris is missing in this language. Choose the other one, or install Iris "
        "again."
    ),
    "Pour parler toi-même, efface « Quoi dire ».": "To talk yourself, clear “What to say”.",
    (
        "Iris n'a pas lancé l'appel. Si tu l'as lancé toi-même, à toi de parler. Sinon, vérifie "
        "que ton micro n'est pas coupé et que ton téléphone est relié à « Mobile connecté », puis "
        "réessaie."
    ): (
        "Iris did not start the call. If you started it yourself, you do the talking. Otherwise, "
        "check that your microphone is not muted and that your phone is connected to Phone Link, "
        "then try again."
    ),
    "Personne n'a répondu.": "Nobody answered.",
    (
        "Iris n'a rien entendu : personne n'a répondu, ou le son est resté sur ton téléphone. Si "
        "l'appel dure encore, continue toi-même : ton micro est de retour."
    ): (
        "Iris heard nothing: nobody answered, or the sound stayed on your phone. If the call is "
        "still on, go on yourself: your microphone is back."
    ),
    "L'appel s'est arrêté avant qu'Iris ait sa réponse.": (
        "The call stopped before Iris got an answer."
    ),
    "L'IA n'a pas répondu à temps. Iris s'est excusée et a dit que tu rappellerais.": (
        "The AI did not answer in time. Iris apologised and said that you would call back."
    ),
    (
        "Iris n'a pas réussi à se préparer. Personne n'a été appelé. Réessaie, ou redémarre Iris."
    ): "Iris could not get ready. Nobody was called. Try again, or restart Iris.",
    "Un appel est déjà en cours dans « Mobile connecté ». Termine-le, puis réessaie.": (
        "A call is already going on in Phone Link. End it, then try again."
    ),
    (
        "Iris n'arrive plus à entendre ou à parler. Si l'appel dure encore, continue toi-même, et "
        "vérifie que ton micro n'est pas coupé dans Windows : plus rien ne s'entendrait."
    ): (
        "Iris can no longer hear or talk. If the call is still going, carry on yourself, and check "
        "that your microphone is not muted in Windows: nothing would be heard."
    ),
    "Iris se prépare à appeler {topic}": "Iris is getting ready to call {topic}",
    (
        "Encore quelques secondes. Pendant l'appel, tu entendras la personne, mais elle "
        "n'entendra qu'Iris. Ne coupe pas le micro de ce PC : il n'est pas transmis, et Iris "
        "n'entendrait plus rien."
    ): (
        "A few more seconds. During the call you will hear the other person, but they will only "
        "hear Iris. Do not mute the microphone of this PC: it is not sent, and Iris would no "
        "longer hear anything."
    ),
    "Iris appelle {topic}": "Iris is calling {topic}",
    "Ça sonne. Dès que quelqu'un répond, Iris dit pour qui elle appelle, et que c'est une IA.": (
        "It is ringing. When someone answers, Iris says who the call is for, and that it is an AI."
    ),
    "Iris parle à {topic}": "Iris is talking to {topic}",
    "À toi de parler à {topic}": "Your turn to talk to {topic}",
    (
        "Ton micro est de retour, Iris se tait. Pour finir, raccroche dans « Mobile connecté » ou "
        "sur ton téléphone."
    ): (
        "Your microphone is back, Iris is silent. To finish, hang up in Phone Link or on your "
        "phone."
    ),
    "L'autre": "The other person",
    "{who} : {words}": "{who}: {words}",
    "L'appel à {topic} se termine": "The call to {topic} is ending",
    "Iris raccroche.": "Iris is hanging up.",
    "Appel à {topic} terminé": "Call to {topic} finished",
    "Appel à {topic}": "Call to {topic}",
    "Raccroche toi-même": "Hang up yourself",
    (
        "Iris n'a pas réussi à raccrocher, et l'autre t'entend de nouveau. Raccroche dans « Mobile "
        "connecté » ou sur ton téléphone."
    ): (
        "Iris could not hang up, and the other person can hear you again. Hang up in Phone Link or "
        "on your phone."
    ),
    "cette personne": "this person",
    "Reprendre la main": "Take over",
    "Raccrocher": "Hang up",
    "La page est ouverte dans ton navigateur.": "The page is open in your browser.",
    "Appelle ce numéro.": "Call this number.",
    "Appeler le {number}": "Call {number}",
    "Appeler à nouveau": "Call again",
    "Confirmer et appeler": "Confirm and call",
    (
        "Appelle avec ton téléphone, par l'appli d'appels de ton PC, comme « Mobile connecté » "
        "sous Windows. C'est toi qui parles."
    ): (
        "Calls with your phone, through the calling app of your PC, like Phone Link on Windows. "
        "You do the talking."
    ),
    (
        "Ton appli d'appels s'ouvre et l'appel part. Si rien ne vient, appuie sur « Appeler », ou "
        "compose le numéro sur ton téléphone."
    ): (
        "Your calling app opens and the call starts. If nothing comes, press “Call”, or dial the "
        "number on your phone."
    ),
    "Appeler en disant « Hi Iris »": "Call by saying “Hi Iris”",
    (
        "Dis « Hi Iris, appelle Martial » : si Martial est dans tes contacts, l'appel part sans un "
        "clic. Dis « stop » pour l'arrêter."
    ): (
        "Say “Hi Iris, call Martial”: if Martial is in your contacts, the call starts without a "
        "click. Say “stop” to stop it."
    ),
    (
        "Dis « Hi Iris, appelle Martial » : si Martial est dans tes contacts, ton appli d'appels "
        "s'ouvre avec son numéro, et tu valides."
    ): (
        "Say “Hi Iris, call Martial”: if Martial is in your contacts, your calling app opens with "
        "their number, and you confirm."
    ),
    (
        "Le micro reste ouvert tant que c'est allumé. Ce qu'Iris entend n'est ni enregistré ni "
        "envoyé. Prend environ 1 Go de mémoire."
    ): (
        "The microphone stays open while this is on. What Iris hears is neither recorded nor "
        "sent. Uses about 1 GB of memory."
    ),
    "Télécharge d'abord l'oreille d'Iris, dans l'onglet « Demander ».": (
        "First download Iris's ear, in the “Ask” tab."
    ),
    "Iris se prépare à t'écouter…": "Iris is getting ready to listen…",
    "Iris t'écoute.": "Iris is listening.",
    "Ça n'a pas marché. Éteins ce réglage, puis rallume-le.": (
        "It didn't work. Turn this setting off, then on again."
    ),
    "Je t'écoute": "I'm listening",
    "Dis par exemple : « Appelle Martial ».": "For example, say: “Call Martial”.",
    "Je n'ai pas compris": "I didn't understand",
    "Dis par exemple : « Hi Iris, appelle Martial ».": (
        "For example, say: “Hi Iris, call Martial”."
    ),
    "J'appelle {topic}": "Calling {topic}",
    "Dis « stop » ou clique sur « Annuler » pour arrêter.": "Say “stop” or click “Cancel” to stop.",
    "Appeler {topic} ?": "Call {topic}?",
    "Je ne suis pas certain du nom. Dis « oui », ou clique.": (
        "I'm not certain of the name. Say “yes”, or click."
    ),
    "Qui veux-tu appeler ?": "Who do you want to call?",
    "Dis son nom ou clique. Ce sont les plus proches dans tes contacts.": (
        "Say their name or click. These are the closest in your contacts."
    ),
    "{topic} contacts portent ce nom, en voici trois. Dis le nom entier, ou clique.": (
        "{topic} contacts have this name, here are three. Say the whole name, or click."
    ),
    "« {topic} » n'est pas dans tes contacts": "“{topic}” isn't in your contacts",
    "Ajoute son numéro, puis redemande-moi.": "Add their number, then ask me again.",
    "Connecte ton compte Google ou iCloud dans les réglages d'Iris, ou ajoute son numéro.": (
        "Connect your Google or iCloud account in Iris's settings, or add their number."
    ),
    "« {topic} » n'a pas de numéro": "“{topic}” has no number",
    "Ajoute-le à ce contact, puis redemande-moi.": "Add one to this contact, then ask me again.",
    "À toi de lancer l'appel": "Your turn to start the call",
    "Ton appli d'appels est ouverte. Appuie sur « Appeler », ou compose le numéro.": (
        "Your calling app is open. Press “Call”, or dial the number."
    ),
    "L'appel n'est pas parti": "The call didn't start",
    "Aucune appli de ce PC ne peut appeler. Relie d'abord ton téléphone à ton PC.": (
        "No app on this PC can make calls. First link your phone to your PC."
    ),
    "Ensuite, clique ici sur « C'est fait ».": "Then click “It's done” here.",
    (
        "Rien ne s'est ouvert : ce PC n'a pas trouvé d'appli pour appeler. Compose le numéro sur "
        "ton téléphone."
    ): "Nothing opened: this PC found no app to make calls. Dial the number on your phone.",
    "C'est fait": "It's done",
    "C'est fait.": "It's done.",
    "À dire": "What to say",
    "La demande est prête dans ton appli de mail. Appuie sur Envoyer.": (
        "The request is ready in your email app. Press Send."
    ),
    (
        "Quand c'est réservé, complète ou corrige la fiche, puis clique sur « C'est réservé » : "
        "Iris le note dans ton agenda."
    ): (
        "Once it is booked, complete or correct the card, then click “It's booked”: Iris puts it "
        "in your calendar."
    ),
    "Iris vient de changer cette fiche : relis-la.": (
        "Iris has just changed this card: read it again."
    ),
    "Le message est prêt dans WhatsApp. Appuie sur Envoyer.": (
        "The message is ready in WhatsApp. Press Send."
    ),
    "Le message est prêt dans ton appli de mail. Appuie sur Envoyer.": (
        "The message is ready in your email app. Press Send."
    ),
    "Ensuite, clique ici sur « C'est envoyé ».": "Then click “It's sent” here.",
    (
        "Ton texte est trop long pour y être mis d'avance : Iris le copie. Tu le colles, puis tu "
        "appuies sur Envoyer."
    ): (
        "Your text is too long to be filled in for you: Iris copies it. You paste it, then press "
        "Send."
    ),
    (
        "C'est ouvert, mais ton texte est trop long pour y être déjà : Iris l'a copié. Colle-le, "
        "puis appuie sur Envoyer."
    ): (
        "It is open, but your text is too long to be there already: Iris copied it. Paste it, "
        "then press Send."
    ),
    "C'est réservé": "It's booked",
    "C'est envoyé": "It's sent",
    "Ouvrir à nouveau": "Open again",
    "Copier à nouveau": "Copy again",
    "C'est dans ton agenda.": "It is in your calendar.",
    "C'est dans l'agenda d'Iris, mais pas dans ton compte en ligne, qui n'a pas répondu.": (
        "It is in the Iris calendar, but not in your online account, which did not respond."
    ),
    "C'est dans « À faire ».": "It is in “To do”.",
    "Le message est copié. Colle-le où tu veux.": (
        "The message is copied. Paste it wherever you like."
    ),
    "C'est envoyé.": "It has been sent.",
    # Autonomous Actions : historique et réglages
    "Ce qui est fait": "What's been done",
    "Tout effacer": "Erase everything",
    "Tes réservations, messages, évènements et tâches terminés seront ici.": (
        "Your finished bookings, messages, events and tasks will be here."
    ),
    "Effacer cette liste ? Ton agenda, tes tâches et tes messages ne changent pas.": (
        "Clear this list? Your calendar, your tasks and your messages do not change."
    ),
    "Fait le {day}": "Done on {day}",
    "{when} · noté le {day}": "{when} · noted on {day}",
    "Éteint, il ne prépare plus rien.": "When it is off, it prepares nothing.",
    "Lire ses réponses à voix haute": "Read its answers aloud",
    "Iris dit ce qui manque pour finir une fiche, et quand tout est prêt.": (
        "Iris says what is missing to finish a card, and when everything is ready."
    ),
    "Réservations et appels": "Bookings and calls",
    "Donné quand tu réserves, et quand Iris téléphone à ta place.": (
        "Given when you book, and when Iris phones for you."
    ),
    "Ton nom": "Your name",
    "Ton historique ne s'ouvre pas": "Your history can't be opened",
    "Le coffre à mots de passe de ce PC ne répond pas. L'onglet « Réglages » dit quoi faire.": (
        "This PC's password vault is not responding. The “Settings” tab says what to do."
    ),
    "Rien ne peut être retenu": "Nothing can be remembered",
    (
        "Le coffre à mots de passe de ce PC ne répond pas. Tes contacts, ton nom et ton historique "
        "ne sont ni lus ni enregistrés. Redémarre ton ordinateur : rien n'a été effacé."
    ): (
        "This PC's password vault is not responding. Your contacts, your name and your history are "
        "neither read nor saved. Restart your computer: nothing has been erased."
    ),
    "Repartir à zéro": "Start over",
    "Repartir à zéro ?": "Start over?",
    (
        "L'ancien fichier sera mis de côté, pas effacé. Mais sans sa clé, il restera sans doute "
        "illisible : il faudra entrer ton nom et tes contacts à nouveau, et l'historique repart de "
        "zéro."
    ): (
        "The old file will be set aside, not deleted. But without its key it will probably stay "
        "unreadable: you will have to enter your name and your contacts again, and the history "
        "starts from scratch."
    ),
    "Le coffre à mots de passe ne répond toujours pas. Redémarre ton ordinateur, puis réessaie.": (
        "The password vault is still not responding. Restart your computer, then try again."
    ),
    "Contacts": "Contacts",
    "Tes contacts ne s'ouvrent pas pour l'instant.": "Your contacts can't be opened right now.",
    "Chiffrés sur ce PC. Cette liste ne part jamais à l'IA.": (
        "Encrypted on this PC. This list never goes to the AI."
    ),
    # Autonomous Actions : comptes d'où viennent les contacts
    # (shared/launcher/actions_accounts_card.py)
    (
        "Iris lit tes contacts, sans rien changer dans ton compte. La liste est chiffrée sur ce PC "
        "et ne part jamais à l'IA."
    ): (
        "Iris reads your contacts and changes nothing in your account. The list is encrypted on "
        "this PC and never goes to the AI."
    ),
    "Pour Gmail ou un téléphone Android.": "For Gmail or an Android phone.",
    "Pour un iPhone.": "For an iPhone.",
    "Connecter Google": "Connect Google",
    "Connecter iCloud": "Connect iCloud",
    "Se reconnecter": "Sign in again",
    "Mettre à jour": "Update",
    "Iris lit tes contacts…": "Iris is reading your contacts…",
    "Connecté, contacts pas encore lus.": "Signed in, contacts not read yet.",
    "Contacts : {n} · lus le {day} à {time}": "Contacts: {n} · read on {day} at {time}",
    "Google n'a pas donné l'accès à tes contacts. Recommence, et accepte-le.": (
        "Google did not give access to your contacts. Try again, and accept it."
    ),
    (
        "Google ne laisse pas encore Iris lire tes contacts. Tu n'y es pour rien : réessaie dans "
        "quelques jours."
    ): (
        "Google does not let Iris read your contacts yet. It is not your fault: try again in a "
        "few days."
    ),
    "Pas de réponse pour l'instant. Vérifie ta connexion Internet, puis réessaie.": (
        "No answer right now. Check your Internet connection, then try again."
    ),
    "Vérifie ton adresse Apple, comme prenom@icloud.com.": (
        "Check your Apple address, like name@icloud.com."
    ),
    (
        "Ce n'est pas un mot de passe pour application : Apple en donne un de seize lettres, comme "
        "abcd-efgh-ijkl-mnop. N'écris jamais ici ton mot de passe habituel."
    ): (
        "This is not an app-specific password: Apple gives one made of sixteen letters, like "
        "abcd-efgh-ijkl-mnop. Never type your usual password here."
    ),
    "Iris n'a pas pu enregistrer ces contacts sur ce PC. Réessaie.": (
        "Iris could not save these contacts on this PC. Try again."
    ),
    "Iris n'a pas pu tout retirer de ce PC. Réessaie.": (
        "Iris could not remove everything from this PC. Try again."
    ),
    (
        "Apple refuse cette adresse ou ce mot de passe. Vérifie-les, ou crée un nouveau mot de "
        "passe pour application."
    ): (
        "Apple refuses this address or this password. Check them, or create a new app-specific "
        "password."
    ),
    "Apple demande un mot de passe à part, fait pour Iris. Il se crée en trois étapes :": (
        "Apple asks for a separate password, made for Iris. Creating it takes three steps:"
    ),
    "Ouvre account.apple.com et connecte-toi.": "Open account.apple.com and sign in.",
    (
        "Dans « Connexion et sécurité », choisis « Mots de passe pour applications », puis génère "
        "un mot de passe. Appelle-le Iris."
    ): (
        "In “Sign-In and Security”, choose “App-Specific Passwords”, then generate a password. "
        "Name it Iris."
    ),
    "Copie ici les seize lettres qu'Apple affiche.": "Copy here the sixteen letters Apple shows.",
    "Ouvrir account.apple.com": "Open account.apple.com",
    "prenom@icloud.com": "name@icloud.com",
    "Adresse de ton compte Apple": "Your Apple Account address",
    "Mot de passe pour application": "App-specific password",
    (
        "Déconnecter Google ? Iris oublie cet accès, et retire de ce PC les contacts qui en "
        "viennent. Dans ton compte, rien ne change."
    ): (
        "Sign out of Google? Iris forgets this access, and removes from this PC the contacts that "
        "came from it. Nothing changes in your account."
    ),
    (
        "Déconnecter iCloud ? Iris oublie cet accès, et retire de ce PC les contacts qui en "
        "viennent. Dans ton compte, rien ne change. Tu peux aussi supprimer le mot de passe créé "
        "pour Iris, sur account.apple.com."
    ): (
        "Sign out of iCloud? Iris forgets this access, and removes from this PC the contacts that "
        "came from it. Nothing changes in your account. You can also delete the password made for "
        "Iris, on account.apple.com."
    ),
    "Aucun contact. Ajoute les personnes à qui tu écris souvent.": (
        "No contacts yet. Add the people you often write to."
    ),
    "Chercher un contact": "Search contacts",
    "Contacts : {n}.": "Contacts: {n}.",
    "Trouvés : {n} sur {total}.": "Found: {n} of {total}.",
    "Personne ne correspond à ta recherche.": "Nobody matches your search.",
    "Les {shown} premiers sont affichés : cherche les autres par leur nom.": (
        "The first {shown} are shown: search for the others by name."
    ),
    "Ajouter un contact": "Add a contact",
    "Retirer un contact": "Remove a contact",
    "Retirer {name} de tes contacts ? Son numéro et son adresse seront effacés.": (
        "Remove {name} from your contacts? Their number and address will be erased."
    ),
    "Nom": "Name",
    "Écris son nom.": "Type their name.",
    "Ajoute un numéro ou une adresse e-mail.": "Add a number or an email address.",
    "Vérifie le numéro : il commence par l'indicatif du pays, comme +33 6 12 34 56 78.": (
        "Check the number: it starts with the country code, like +33 6 12 34 56 78."
    ),
    "prenom@exemple.fr": "name@example.com",
    "Vérifie l'adresse e-mail, comme prenom@exemple.fr.": (
        "Check the email address, like name@example.com."
    ),
    "Iris garde {n} contacts au plus. Retire d'abord une personne à qui tu n'écris plus.": (
        "Iris keeps {n} contacts at most. First remove someone you no longer write to."
    ),
    "Ce nom est déjà dans tes contacts. Modifie-le, ou choisis-en un autre.": (
        "This name is already in your contacts. Edit it, or choose another one."
    ),
    "Oui": "Yes",
    "Non": "No",
    "Évite les textes confidentiels. Tu peux changer d'avis à tout moment dans Consentements.": (
        "Avoid confidential texts. You can change your mind anytime in Consent settings."
    ),
    (
        "Réponds pour chaque module pour continuer. Tu pourras changer d'avis à tout moment "
        "dans Consentements."
    ): (
        "Answer for each module to continue. You can change your mind anytime in Consent settings."
    ),
    "L'IA (Groq) aide : {modules}.": "The AI (Groq) helps: {modules}.",
    "Tout reste sur ton PC, sans IA.": "Everything stays on your PC, no AI.",
    "Focus Guard compte ton temps à toute heure et t'alerte de {start} h à {end} h.": (
        "Focus Guard tracks your time around the clock and alerts you from {start}:00 to {end}:00."
    ),
    "Lancer Iris au démarrage de l'ordinateur": "Launch Iris when the computer starts",
    "Iris reste à côté de l'heure. Un clic l'ouvre, un clic droit permet de le quitter.": (
        "Iris stays next to the clock. One click opens it, a right-click lets you quit."
    ),
    # Focus Guard (modules/focus_guard)
    "{duration} sur {name}": "{duration} on {name}",
    "Sur {x}": "On {x}",
    "Toujours sur {x}": "Still on {x}",
    "Dernier rappel": "Last reminder",
    "On se remet au travail ?": "Back to work?",
    "Ça continue. Ferme cet onglet et reprends.": (
        "It's still going. Close this tab and get back to it."
    ),
    "Stop, retourne au travail maintenant.": "Stop. Get back to work now.",
    "Reprendre le travail": "Back to work",
    "Fermer la distraction": "Close the distraction",
    "C'est du travail": "It's work",
    "Ignorer {minutes} min": "Ignore {minutes} min",
    "Ignorer {name} {minutes} min": "Ignore {name} {minutes} min",
    "Encore {name} ?": "{name} again?",
    "Tu en as besoin pour travailler ? Iris s'en souviendra.": (
        "Do you need it for work? Iris will remember."
    ),
    "Journée terminée": "Day finished",
    "Aucune activité suivie aujourd'hui.": "Nothing tracked today.",
    (
        "{productive} de concentration, {distracting} de distraction "
        "({percent} % de concentration, {alerts} alerte(s))."
    ): (
        "{productive} of focus, {distracting} of distraction "
        "({percent}% focused, {alerts} alert(s))."
    ),
    "Fais une pause": "Take a break",
    "Ça fait {duration} sans coupure. Étire-toi ou décroche un instant.": (
        "{duration} without a pause. Stretch or step away for a moment."
    ),
    "{duration} pour souffler avant de reprendre.": (
        "{duration} to catch your breath before the next session."
    ),
    "{duration} de vraie coupure, bien mérité.": "{duration} of real rest, well deserved.",
    "Au travail": "Back to work",
    "Session {session} sur {total} : {duration} de concentration.": (
        "Session {session} of {total}: {duration} of focus."
    ),
    "Cycle terminé": "Cycle finished",
    "{cycles} cycles terminés": "{cycles} cycles finished",
    "Bravo ! On repart pour un nouveau cycle ?": "Well done! Start another cycle?",
    "Bravo ! On repart pour une nouvelle série ?": "Well done! Start another set?",
    "Nouveau cycle": "New cycle",
    # Barre de sélection de texte (shared/text_selection)
    "Résumer": "Summarize",
    "Expliquer": "Explain",
    "Je n'arrive pas à lire ce texte.": "I can't read this text.",
    # Aide à la lecture (modules/article_reader)
    "Aide à la lecture": "Reading helper",
    "Pose une question sur ce texte…": "Ask a question about this text…",
    "Envoyer": "Send",
    "Iris réfléchit…": "Iris is thinking…",
    "Pas trouvé dans le texte : Iris répond avec ses connaissances.": (
        "Not found in the text: Iris is answering from general knowledge."
    ),
    "Tu as retiré ton accord : Iris n'envoie plus rien à l'IA.": (
        "You withdrew your consent: Iris no longer sends anything to the AI."
    ),
    "Je peux résumer ce PDF, ou te l'expliquer.": "I can summarize this PDF, or explain it.",
    "Je peux résumer cet article, ou te l'expliquer.": (
        "I can summarize this article, or explain it."
    ),
    "Iris peut lire cet article": "Iris can read this article",
    "Masquer": "Hide",
    "Iris peut lire ce PDF": "Iris can read this PDF",
    "Iris lit le passage…": "Iris is reading the passage…",
    "Iris lit la partie {step} sur {steps}…": "Iris is reading part {step} of {steps}…",
    "Iris choisit l'essentiel…": "Iris is picking the key points…",
    "L'IA demande une pause de {seconds} s…": "The AI asks for a {seconds} s pause…",
    "Iris attend que le PDF ait fini de charger. Laisse-le affiché.": (
        "Iris is waiting for the PDF to finish loading. Keep it on screen."
    ),
    "Seuls le texte sélectionné et tes questions sont envoyés à l'IA.": (
        "Only the selected text and your questions are sent to the AI."
    ),
    "Le texte et les images du PDF, et tes questions, sont envoyés à l'IA.": (
        "The PDF's text and pictures, and your questions, are sent to the AI."
    ),
    "Iris lit le PDF et regarde ses schémas…": "Iris is reading the PDF and its diagrams…",
    "D'après un schéma de la page {page}. Vérifie-le : Iris peut mal lire un dessin.": (
        "From a diagram on page {page}. Check it: Iris can misread a drawing."
    ),
    "D'après une image. Vérifie-la : Iris peut mal lire un dessin.": (
        "From a picture. Check it: Iris can misread a drawing."
    ),
    "Iris n'a pas pu regarder les schémas : seul le texte est pris en compte.": (
        "Iris could not look at the diagrams: only the text is taken into account."
    ),
    "Iris a regardé {seen} des {count} schémas, les plus utiles d'abord. Pour un autre, pose une "
    "question dessus, avec le numéro de sa page dans un PDF.": (
        "Iris looked at {seen} of the {count} diagrams, the most useful first. For another one, "
        "ask a question about it, with its page number in a PDF."
    ),
    "Ce site ne donne pas ses images à Iris : seul le texte est pris en compte. Pour un schéma, "
    "clique sur la fleur, puis « Expliquer une image ».": (
        "This site does not give its pictures to Iris: only the text is taken into account. For a "
        "diagram, click the flower, then “Explain a picture”."
    ),
    "L'IA n'a plus de demandes pour aujourd'hui : le résultat est donc moins trié. Voici quelques "
    "points pris au fil du texte, et le titre ne parle que du début.": (
        "The AI has no requests left for today, so this result is less sorted. Here are a few "
        "points taken along the text, and the title only covers the beginning."
    ),
    "Expliquer une image": "Explain a picture",
    "Entoure l'image à expliquer. Échap ou clic droit pour annuler.": (
        "Circle the picture to explain. Esc or right-click to cancel."
    ),
    "Iris lit le PDF et regarde ses schémas. Laisse-le affiché.": (
        "Iris is reading the PDF and its diagrams. Leave it on screen."
    ),
    "Iris lit l'article et regarde ses schémas…": "Iris is reading the article and its diagrams…",
    "Iris regarde l'image…": "Iris is looking at the picture…",
    "C'est une image d'illustration : rien à apprendre dessus.": (
        "This picture is only an illustration: nothing to learn from it."
    ),
    "L'image entourée et tes questions sont envoyées à l'IA.": (
        "The circled picture and your questions are sent to the AI."
    ),
    "Le texte du PDF et tes questions sont envoyés à l'IA.": (
        "The PDF's text and your questions are sent to the AI."
    ),
    "Le texte et les images de l'article, et tes questions, sont envoyés à l'IA.": (
        "The article's text and pictures, and your questions, are sent to the AI."
    ),
    "Réessayer": "Try again",
    "Fait": "Fact",
    "Avis": "Opinion",
    "Idée": "Idea",
    "Mot": "Word",
    " (page {page})": " (page {page})",
    "Iris n'a pas retrouvé la phrase exacte. Vérifie ce point dans le document.": (
        "Iris couldn't find the exact sentence. Check this point in the document."
    ),
    "Clique sur un point pour voir la phrase d'origine.": (
        "Click a point to see the original sentence."
    ),
    "Résumés, explications et réponses par l'IA": "AI summaries, explanations and answers",
    "Quand tu cliques sur « Résumer » ou « Expliquer », le texte sélectionné, ou l'article ou le "
    "PDF affiché avec ses images, est envoyé à l'IA (Groq), puis tes questions. Une image que tu "
    "entoures à l'écran l'est aussi, et rien autour. Jamais sans clic. Évite les documents "
    "confidentiels.": (
        "When you click “Summarize” or “Explain”, the selected text, or the article or PDF on "
        "screen with its pictures, is sent to the AI (Groq), then your questions. So is a picture "
        "you circle on screen, and nothing around it. Never without a click. Avoid confidential "
        "documents."
    ),
    "Comment t'en servir": "How to use it",
    "Accord pour l'IA": "AI consent",
    "Un passage": "A passage",
    "Sélectionne du texte dans une page web, un mail, un document ou un PDF : une petite "
    "barre propose « Résumer » et « Expliquer ».": (
        "Select text in a web page, an email, a document or a PDF: a small bar offers "
        "“Summarize” and “Explain”."
    ),
    "Un article du web": "A web article",
    "Ouvre un article dans ton navigateur : la fleur d'Iris apparaît en bas à droite de sa "
    "fenêtre. Clique dessus, sans rien sélectionner. Iris regarde aussi les schémas de la "
    "page. Si l'article est réservé aux abonnés, Iris ne lit que ce que la page affiche.": (
        "Open an article in your browser: the Iris flower appears at the bottom right of its "
        "window. Click it, no need to select anything. Iris looks at the diagrams of the page too. "
        "If the article is for subscribers only, Iris reads only what the page shows."
    ),
    "Un PDF entier": "A whole PDF",
    "Ouvre un PDF : la même fleur apparaît en bas à droite de sa fenêtre. Clique dessus. "
    "Si c'est un cours, elle te propose aussi de le réviser. Iris regarde aussi ses schémas. "
    "Sur un site qui demande un mot de passe, enregistre d'abord le PDF sur ton ordinateur.": (
        "Open a PDF: the same flower appears at the bottom right of its window. Click it. "
        "If it's a lesson, it also offers to help you study it. Iris looks at its diagrams too. "
        "On a site that asks for a password, save the PDF on your computer first."
    ),
    "Une image, n'importe où": "A picture, anywhere",
    "Fais un clic droit sur l'icône d'Iris, près de l'heure, puis « Expliquer une "
    "image » : entoure un schéma avec la souris, dans Word, PowerPoint, une vidéo ou un "
    "site, et Iris te l'explique.": (
        "Right-click the Iris icon, near the clock, then “Explain a picture”: circle a "
        "diagram with the mouse, in Word, PowerPoint, a video or a website, and Iris explains it."
    ),
    "À voix haute": "Out loud",
    (
        "Clique sur le bouton de lecture sous un résumé : Iris te le lit. La voix est fabriquée "
        "sur ton ordinateur, sans Internet."
    ): (
        "Click the play button under a summary: Iris reads it to you. The voice is made on your "
        "computer, without the Internet."
    ),
    "Écouter": "Listen",
    "Pause": "Pause",
    "Préparation…": "Getting ready…",
    "Lecture audio impossible": "Can't play the audio",
    "Garder dans mes notes": "Keep in my notes",
    "✓ Gardé dans tes notes": "✓ Kept in your notes",
    "Note non gardée. Réessayer ?": "Note not kept. Try again?",
    "Gardé le {date}": "Kept on {date}",
    "Tes notes": "Your notes",
    "Rien pour l'instant": "Nothing yet",
    "Clique sur « Garder dans mes notes » sous un résumé pour le retrouver ici.": (
        "Click “Keep in my notes” under a summary to find it here."
    ),
    "Supprimer": "Delete",
    "Supprimer la note": "Delete the note",
    "Supprimer cette note ? Tu ne pourras pas la retrouver.": (
        "Delete this note? You won't be able to get it back."
    ),
    "Lecture arrêtée à la page {page} : la suite n'est pas prise en compte.": (
        "Reading stopped at page {page}: the rest is not covered."
    ),
    "Lecture arrêtée avant la fin : la suite n'est pas prise en compte.": (
        "Reading stopped before the end: the rest is not covered."
    ),
    "Le site ne montre que le début de cet article : la suite n'est pas prise en compte.": (
        "The site only shows the beginning of this article: the rest is not covered."
    ),
    # Writing Coach (modules/writing_coach)
    "1 faute": "1 mistake",
    "Pièce jointe absente": "Missing attachment",
    "Ignorer pour ce mail": "Dismiss for this email",
    "Ton message l'annonce, mais il n'y en a pas encore.": (
        "Your message mentions one, but there isn't any yet."
    ),
    "Pièce jointe oubliée": "Forgotten attachment",
    (
        "Si ton message annonce un fichier et qu'il n'y en a pas, un trombone apparaît sur "
        "la pastille. Iris regarde pour ça les noms des fichiers joints au message, sans "
        "les ouvrir ni rien envoyer."
    ): (
        "If your message mentions a file and there isn't one, a paperclip appears on the badge. "
        "To know this, Iris looks at the names of the files attached to the message, without "
        "opening them or sending anything."
    ),
    "Pièce jointe ajoutée. C'est bon.": "Attachment added. You're all set.",
    "Ton trop familier": "Tone too casual",
    "« {words} »": "“{words}”",
    "{words} : trop familier pour {recipient}.": "{words}: too casual for {recipient}.",
    "{words} : trop familier pour ce mail.": "{words}: too casual for this email.",
    "Ton familier avec {recipient}": "Casual tone with {recipient}",
    "Avant l'envoi": "Before sending",
    "« Salut » dans un mail à un prof ou à un employeur : Iris le surligne en jaune "
    "et propose une version polie. Il regarde pour ça le nom du destinataire, sans "
    "l'envoyer sur Internet.": (
        "“Salut” in an email to a teacher or an employer: Iris highlights it in yellow and "
        "suggests a polite version. To do so, it looks at the recipient's name, without sending "
        "it over the Internet. In French only for now."
    ),
    "C'est toi qui envoies": "You press Send",
    "Iris ne clique jamais sur « Envoyer » à ta place. Ses conseils s'affichent avec ceux "
    "de Writing Coach : les deux modules marchent ensemble.": (
        "Iris never clicks “Send” for you. Its advice appears with Writing Coach's: the two "
        "modules work together."
    ),
    "Reformulation polie par l'IA": "Polite rewriting by the AI",
    "Quand tu cliques sur la pastille d'Iris, le texte de ton mail est envoyé à l'IA (Groq) pour "
    "le reformuler. C'est le même accord que pour Writing Coach. Jamais sans clic.": (
        "When you click the Iris badge, the text of your email is sent to the AI (Groq) to be "
        "rewritten. It's the same permission as for Writing Coach. Never without a click."
    ),
    "Faute grave": "Serious mistake",
    "Faute moyenne": "Medium mistake",
    "Faute légère": "Minor mistake",
    "{count} fautes": "{count} mistakes",
    "Version proposée": "Suggested version",
    "Appliquer": "Apply",
    "Correction en cours…": "Correcting…",
    "Copier": "Copy",
    "Copié": "Copied",
    "Texte remplacé dans ton brouillon.": "Text replaced in your draft.",
    "Aucune faute dans ton texte.": "No mistakes in your text.",
    "Iris n'a pas pu tout corriger : le texte a changé ou l'application a "
    "refusé. Clique dans ton texte et réessaie, ou utilise « Copier ».": (
        "Iris couldn't correct everything: the text changed or the app refused. "
        "Click in your text and try again, or use “Copy”."
    ),
    "Relu sur ton ordinateur. Rien n'est envoyé sur Internet.": (
        "Checked on your computer. Nothing is sent over the Internet."
    ),
    "Ton texte est envoyé à l'IA pour la relecture.": "Your text is sent to the AI for review.",
    "L'IA cherche d'autres fautes…": "The AI is looking for more mistakes…",
    "Relu aussi par l'IA.": "Also checked by the AI.",
    "L'IA n'a pas pu relire ton texte.": "The AI couldn't check your text.",
    "Corrigée": "Corrected",
    "Reformulée": "Rewritten",
    "Version reformulée": "Rewritten version",
    "Reformuler avec l'IA": "Rewrite with AI",
    "L'IA reformule ton texte…": "The AI is rewriting your text…",
    "L'IA ne changerait rien à ton texte.": "The AI wouldn't change anything in your text.",
    "Relecture": "Proofreading",
    "Relecture et reformulation par l'IA": "AI proofreading and rewriting",
    "Quand tu cliques sur la pastille d'Iris, le texte que tu écris est envoyé à l'IA (Groq) "
    "pour trouver les fautes plus difficiles et le reformuler. Jamais sans clic, et jamais le "
    "mail cité en dessous.": (
        "When you click the Iris badge, the text you are writing is sent to the AI (Groq) to "
        "find harder mistakes and rewrite it. Never without a click, and never the email "
        "quoted below."
    ),
    "Pendant que tu écris": "While you write",
    "Après une courte pause, Iris souligne tes fautes dans tes mails, tes messages et "
    "tes documents. Cette relecture se fait sur ton ordinateur. Elle ne lit jamais les "
    "mots de passe.": (
        "After a short pause, Iris underlines your mistakes in your emails, messages and "
        "documents. This check runs on your computer. It never reads passwords."
    ),
    "Fautes ignorées": "Ignored mistakes",
    "Ce qu'Iris ne souligne plus": "What Iris no longer underlines",
    "Clique « Ignorer » à côté d'une faute pour l'ajouter ici.": (
        "Click “Dismiss” next to a mistake to add it here."
    ),
    "Démarrage…": "Starting…",
    "Indisponible": "Unavailable",
    "Le correcteur se prépare : environ 30 secondes.": (
        "The checker is getting ready: about 30 seconds."
    ),
    "La relecture n'a pas pu démarrer ou s'est arrêtée. Éteins puis rallume le module. Si "
    "ça ne suffit pas, réinstalle Iris.": (
        "Proofreading couldn't start or has stopped. Turn the module off and on again. If "
        "that's not enough, reinstall Iris."
    ),
    # IA (shared/ask_ai.py)
    "Iris n'a pas accès à l'IA : la clé Groq manque ou n'est plus valable.": (
        "Iris can't access the AI: the Groq key is missing or no longer valid."
    ),
    "Iris n'arrive pas à joindre l'IA. Vérifie ta connexion.": (
        "Iris can't reach the AI. Check your connection."
    ),
    "La limite d'utilisation de l'IA est atteinte. Réessaie plus tard.": (
        "The AI usage limit is reached. Try again later."
    ),
    "L'IA n'a pas donné de réponse utilisable. Réessaie.": (
        "The AI didn't give a usable answer. Try again."
    ),
    "Iris n'arrive pas à lire ce document.": "Iris can't read this document.",
    "L'article n'est plus affiché. Reviens sur sa page, puis réessaie.": (
        "The article is no longer on screen. Go back to its page, then try again."
    ),
    "Ce PDF est protégé par un mot de passe. Iris ne peut pas le lire.": (
        "This PDF is password-protected. Iris can't read it."
    ),
    "Ce PDF est fait d'images, et Iris n'arrive pas à y lire de texte.": (
        "This PDF is made of images, and Iris can't make out any text in it."
    ),
    # Page « À faire » (shared/launcher/todo_page.py)
    "À faire": "To do",
    "Tes tâches, tes devoirs et tes examens.": "Your tasks, homework and exams.",
    "Ex. : rendre le devoir de macro": "E.g. hand in the macro homework",
    "Tâche": "Task",
    "Devoir": "Homework",
    "Examen": "Exam",
    "Sans date": "No date",
    "Demain": "Tomorrow",
    "Autre date": "Another date",
    "Ajouter": "Add",
    "Enregistrer": "Save",
    "En retard": "Late",
    "Les 7 prochains jours": "Next 7 days",
    "Plus tard": "Later",
    "Terminé": "Done",
    "hier": "yesterday",
    "aujourd'hui": "today",
    "demain": "tomorrow",
    "dans {n} jours": "in {n} days",
    "il y a {n} jours": "{n} days ago",
    "Rien pour l'instant. Note ton prochain devoir ou ton prochain examen.": (
        "Nothing yet. Write down your next homework or your next exam."
    ),
    "Iris n'arrive pas à lire ta liste. Redémarre Iris pour réessayer.": (
        "Iris can't read your list. Restart Iris to try again."
    ),
    "Iris n'a pas pu enregistrer ta liste. Vérifie qu'il reste de la place sur ton disque.": (
        "Iris couldn't save your list. Check that there is some room left on your disk."
    ),
    "Modifier": "Edit",
    "Supprimer la tâche": "Delete the task",
    "Supprimer « {title} » ? Tu ne pourras pas la retrouver.": (
        "Delete “{title}”? You won't be able to get it back."
    ),
    "À faire bientôt": "Coming up",
    "Tout voir": "See all",
    "et {n} de plus": "and {n} more",
    # Page « Calendrier » (shared/launcher/calendar_page.py)
    "Tes devoirs, tes examens et tes agendas au même endroit.": (
        "Your homework, exams and calendars in one place."
    ),
    "Mes comptes": "My accounts",
    "Google Agenda": "Google Calendar",
    "Se connecter": "Sign in",
    "Se déconnecter": "Sign out",
    "À jour à {time}": "Up to date at {time}",
    "Iris montre tes agendas ici, et ajoute dans ton compte un agenda « Iris » avec tes devoirs,"
    " tes examens et tes tâches datées. Ton ordinateur parle directement à Google ou à Outlook,"
    " sans passer par nous.": (
        "Iris shows your calendars here, and adds an “Iris” calendar to your account with your"
        " homework, exams and dated tasks. Your computer talks directly to Google or Outlook,"
        " without going through us."
    ),
    "Iris ne change un de tes évènements que si tu cliques sur « Modifier » ou « Supprimer », et"
    " le change aussi dans ton compte. Pour une réunion que tu organises, tes invités voient le"
    " changement et reçoivent un mail : Iris te le dit avant. Un agenda que tu ne fais que suivre,"
    " comme les jours fériés, ne se change pas.": (
        "Iris only changes one of your events if you click “Edit” or “Delete”, and changes it in"
        " your account too. For a meeting you organise, your guests see the change and get an"
        " email: Iris tells you first. A calendar you only follow, such as public holidays, cannot"
        " be changed."
    ),
    "Envoi à {name}…": "Sending to {name}…",
    "Cet évènement n'existe plus dans ton compte.": "This event is no longer in your account.",
    "Le changement n'est pas passé : pas d'Internet, ou ton compte l'a refusé. Recommence"
    " dans un moment.": (
        "The change did not go through: no Internet, or your account refused it. Try again in a"
        " moment."
    ),
    "Supprimer l'évènement": "Delete the event",
    "Supprimer « {title} » ? Il disparaîtra aussi de {name}. S'il se répète, seule cette fois-ci"
    " est supprimée.": (
        "Delete “{title}”? It will disappear from {name} too. If it repeats, only this one is"
        " deleted."
    ),
    "Supprimer « {title} » ? Il disparaîtra seulement d'Iris. S'il se répète, seule cette fois-ci"
    " est supprimée.": (
        "Delete “{title}”? It will only disappear from Iris. If it repeats, only this one is"
        " deleted."
    ),
    "Le changement se fait aussi dans {name}. Si l'évènement se répète, seule cette fois-ci"
    " change.": "It changes in {name} too. If the event repeats, only this one changes.",
    "Tes invités verront le changement, et recevront un mail de {name}. Si la réunion se répète,"
    " seule cette fois-ci change.": (
        "Your guests will see the change, and get an email from {name}. If the meeting repeats,"
        " only this one changes."
    ),
    "Supprimer « {title} » ? La réunion sera annulée pour tous tes invités, et ils recevront un"
    " mail de {name}. Si elle se répète, seule cette fois-ci est annulée.": (
        "Delete “{title}”? The meeting will be cancelled for all your guests, and they will get an"
        " email from {name}. If it repeats, only this one is cancelled."
    ),
    "Supprimer et prévenir": "Delete and tell them",
    "Enregistrer et prévenir": "Save and tell them",
    "Le changement reste dans Iris : ton agenda d'origine ne change pas.": (
        "The change stays in Iris: your original calendar does not change."
    ),
    # Fenêtre « Modifier l'évènement » (shared/launcher/event_form.py)
    "Modifier l'évènement": "Edit the event",
    "Titre": "Title",
    "Lieu": "Place",
    "Début": "Start",
    "Fin": "End",
    "La fin est avant le début.": "The end is before the start.",
    "Avec plusieurs comptes du même service, tes devoirs vont seulement dans le premier : tu ne"
    " les verras pas en double sur ton téléphone.": (
        "With several accounts of the same service, your homework only goes to the first one: you"
        " won't see it twice on your phone."
    ),
    "Ajouter un compte": "Add an account",
    "Un autre compte, par exemple celui de ton école": "Another account, such as your school's",
    "Pas connecté": "Not signed in",
    "La connexion n'a pas été acceptée.": "The sign-in was not accepted.",
    "Il manque un accès : recommence, et coche toutes les cases.": (
        "One permission is missing: try again and tick every box."
    ),
    "La connexion a échoué. Vérifie ta connexion Internet, puis recommence.": (
        "The sign-in failed. Check your Internet connection, then try again."
    ),
    "Ce compte est déjà connecté. Choisis-en un autre.": (
        "This account is already signed in. Choose another one."
    ),
    "L'accès a expiré ou a été retiré. Reconnecte-toi.": (
        "The access has expired or was removed. Sign in again."
    ),
    "Termine la connexion dans ton navigateur.": "Finish in your browser.",
    "Connecté, mise à jour en cours": "Signed in, updating",
    "Pas à jour pour l'instant. Iris réessaie toute seule.": (
        "Not up to date right now. Iris will try again on its own."
    ),
    "Déconnecter {name} ? Ses évènements quittent Iris. L'agenda « Iris » reste dans ton"
    " compte : tu peux l'y supprimer.": (
        "Sign out of {name}? Its events leave Iris. The “Iris” calendar stays in your account:"
        " you can delete it there."
    ),
    # Page vue dans le navigateur à la fin de la connexion (shared/accounts/sign_in.py)
    "C'est fait. Tu peux fermer cette page et revenir dans Iris.": (
        "All done. You can close this page and go back to Iris."
    ),
    "Iris n'est pas connectée. Tu peux fermer cette page.": (
        "Iris is not signed in. You can close this page."
    ),
    "Mois précédent": "Previous month",
    "Mois suivant": "Next month",
    "Toute la journée": "All day",
    "jusqu'à {time}": "until {time}",
    "à partir de {time}": "from {time}",
    "Sans titre": "Untitled",
    "Ajouter une tâche": "Add a task",
    "Remplacer": "Replace",
    "Rien ce jour-là.": "Nothing on this day.",
    "Agendas sur ce PC": "Calendars on this PC",
    "Évènements : {n}": "Events: {n}",
    "Retirer l'agenda": "Remove the calendar",
    "Retirer « {name} » du calendrier ? Tu pourras le réimporter.": (
        "Remove “{name}” from the calendar? You can import it again."
    ),
    "Ajoutés par Iris": "Added by Iris",
    "Effacer les évènements": "Erase the events",
    "Effacer les évènements ajoutés par Iris ? Ils n'existent que sur ce PC.": (
        "Erase the events added by Iris? They only exist on this PC."
    ),
    "Importer un agenda": "Import a calendar",
    "Exporter mes dates": "Export my dates",
    "Lecture de ton agenda…": "Reading your calendar…",
    "Déjà importé : {names}. Remplacer par ce fichier ?": (
        "Already imported: {names}. Replace with this file?"
    ),
    "Évènements importés : {n}.": "Events imported: {n}.",
    "Aucune date à exporter : note d'abord un devoir.": (
        "No date to export: write down some homework first."
    ),
    "Iris n'a pas pu lire ce fichier. Choisis un agenda .ics, ou le .zip téléchargé depuis"
    " Google Agenda, de moins de 10 Mo.": (
        "Iris couldn't read this file. Choose an .ics calendar, or the .zip downloaded from"
        " Google Calendar, smaller than 10 MB."
    ),
    "Rien à ajouter. Iris garde les évènements d'il y a moins d'un an, et des deux ans à venir.": (
        "Nothing to add. Iris keeps the events of the past year and of the next two years."
    ),
    "Dates exportées : {n}. Dans Google Agenda, ouvre Paramètres, puis Importer et exporter,"
    " et choisis ce fichier.": (
        "Dates exported: {n}. In Google Calendar, open Settings, then Import & export, and choose"
        " this file."
    ),
    "Pour récupérer ton agenda Google : sur ordinateur, ouvre Google Agenda, puis Paramètres,"
    " Importer et exporter, Exporter. Importe ensuite ici le fichier téléchargé. Pour le mettre"
    " à jour plus tard, recommence : le nouveau remplace l'ancien.": (
        "To get your Google calendar: on a computer, open Google Calendar, then Settings,"
        " Import & export, Export. Then import the downloaded file here. To update it later, do it"
        " again: the new one replaces the old one."
    ),
    "Iris n'a pas pu enregistrer le calendrier. Vérifie qu'il reste de la place sur ton disque.": (
        "Iris couldn't save the calendar. Check that there is some room left on your disk."
    ),
    "Iris n'a pas pu écrire ce fichier. Choisis un autre dossier.": (
        "Iris couldn't write this file. Choose another folder."
    ),
    "Iris n'arrive pas à lire ton calendrier. Redémarre Iris pour réessayer.": (
        "Iris can't read your calendar. Restart Iris to try again."
    ),
    # Pastille commune (shared/page_corner)
    "Réviser": "Study",
    "Lire": "Read",
    "Iris peut t'aider à réviser ou à lire": "Iris can help you study or read",
    "Je peux t'aider à réviser cette page, ou à la lire.": (
        "I can help you study this page, or read it."
    ),
    # Tutor (modules/tutor)
    "Écouter la vidéo": "Listen to the video",
    "Iris écrit ce qui est dit pendant que tu regardes, puis en fait un cours.": (
        "Iris writes down what is said while you watch, then turns it into a course."
    ),
    "Iris ne peut pas encore écouter une vidéo en direct sur cet ordinateur. Choisis le fichier "
    "de la vidéo, ou colle sa transcription ici.": (
        "Iris can't listen to a video live on this computer yet. Choose the video file, or paste "
        "its transcript here."
    ),
    "Un de tes fichiers a été déplacé ou supprimé. Retire-le de la liste, puis ajoute-le de "
    "nouveau.": (
        "One of your files was moved or deleted. Remove it from the list, then add it again."
    ),
    "Il n'y a pas encore assez de texte pour un cours, au moins un paragraphe : sans lui, les "
    "fiches n'auraient pas de sens.": (
        "There isn't enough text for a course yet, at least a paragraph: without it, the "
        "flashcards would make no sense."
    ),
    "Ajoute d'abord ton cours : un fichier, une vidéo à écouter ou un texte.": (
        "Add your course first: a file, a video to listen to, or some text."
    ),
    "Installe d'abord l'oreille d'Iris, ou retire l'enregistrement de la liste.": (
        "Install Iris's ear first, or remove the recording from the list."
    ),
    "Un seul document ou plusieurs ensemble : Iris en fait un seul cours.": (
        "One document or several together: Iris makes a single course out of them."
    ),
    "Choisir des fichiers": "Choose files",
    "PDF, vidéo, audio, photos. Tu peux aussi les glisser ici.": (
        "PDF, video, audio, photos. You can also drop them here."
    ),
    "Écouter une vidéo": "Listen to a video",
    "Elle joue, Iris écrit ce qui est dit": "It plays, Iris writes what is said",
    "Cours": "Course",
    "Ou colle ici le texte de ton cours": "Or paste the text of your course here",
    "Créer mon cours": "Create my course",
    "C'est noté : ton cours se crée tout seul dès qu'Iris a fini d'écrire. Tu peux fermer cette "
    "fenêtre.": (
        "Got it: your course will be created as soon as Iris has finished writing. You can close "
        "this window."
    ),
    "Attendre, je veux encore ajouter": "Wait, I want to add more",
    "Iris écrit encore, mais tu peux déjà cliquer : le cours se créera à la fin.": (
        "Iris is still writing, but you can already click: the course will be created at the end."
    ),
    "Le cours reste sur ton ordinateur. L'IA ne reçoit que les pages étudiées et les photos, ou "
    "tout le texte si tu lui demandes de lire le cours en entier.": (
        "The course stays on your computer. The AI only gets the pages you study and the photos, "
        "or the whole text if you ask it to read the full course."
    ),
    "Iris a besoin de son oreille": "Iris needs its ear",
    "C'est elle qui écrit ce qui est dit, sur ton ordinateur et sans Internet : le son ne part "
    "nulle part. Elle s'installe une seule fois.": (
        "It writes down what is said, on your computer and without the Internet: the sound goes "
        "nowhere. It only installs once."
    ),
    "Installer ({size} Mo)": "Install ({size} MB)",
    "Installation de l'oreille d'Iris : {share} %": "Installing Iris's ear: {share}%",
    "Tu peux fermer cette fenêtre : elle continue.": "You can close this window: it carries on.",
    "L'installation s'est arrêtée": "The installation stopped",
    "Vérifie ta connexion. Iris reprendra là où elle s'était arrêtée.": (
        "Check your connection. Iris will pick up where it stopped."
    ),
    "Reprendre": "Resume",
    "L'oreille d'Iris est prête": "Iris's ear is ready",
    "Prépare ta vidéo, puis clique ici.": "Get your video ready, then click here.",
    "Commencer à écouter": "Start listening",
    "Un cours n'a qu'un PDF : ses pages servent de repère au reste. Retire celui qui est là pour "
    "en mettre un autre, ou fais-en un second cours.": (
        "A course has only one PDF: its pages are the reference for everything else. Remove the "
        "current one to use another, or make a second course."
    ),
    "Iris regarde {count} photos par cours, pas plus. Garde les plus utiles.": (
        "Iris looks at {count} photos per course, no more. Keep the most useful ones."
    ),
    "Iris ne sait pas lire ce genre de fichier. Choisis un PDF, un enregistrement, une vidéo ou "
    "une photo en JPEG ou en PNG.": (
        "Iris can't read this kind of file. Choose a PDF, a recording, a video, or a JPEG or PNG "
        "photo."
    ),
    "Photos de cours": "Course photos",
    "Iris n'arrive pas à ouvrir une de tes photos. Enregistre-la en JPEG ou en PNG, puis "
    "ajoute-la de nouveau.": (
        "Iris can't open one of your photos. Save it as a JPEG or PNG, then add it again."
    ),
    "Iris ne trouve rien à apprendre sur ces photos. Essaie une photo plus nette, ou ajoute un "
    "autre document.": (
        "Iris finds nothing to learn in these photos. Try a sharper photo, or add another document."
    ),
    "Attend son tour": "Waiting its turn",
    "Attend l'oreille d'Iris": "Waiting for Iris's ear",
    "Iris commence à écouter…": "Iris is starting to listen…",
    "Iris écrit · {share} % · moins d'une minute": (
        "Iris is writing · {share}% · less than a minute"
    ),
    "Iris écrit · {share} % · encore {minutes} min environ": (
        "Iris is writing · {share}% · about {minutes} min left"
    ),
    "Iris finit d'écrire…": "Iris is finishing writing…",
    "Écrit : {count} mots": "Written: {count} words",
    "Iris n'a entendu personne parler.": "Iris didn't hear anyone speak.",
    "Le son s'est arrêté avant la fin : le début est gardé.": (
        "The sound stopped before the end: the beginning is kept."
    ),
    "Iris n'arrive pas à lire le son de ce fichier.": "Iris can't read the sound of this file.",
    "Iris n'arrive pas à entendre cet ordinateur.": "Iris can't hear this computer.",
    "Terminer l'écoute": "Finish listening",
    "Voir le texte": "Show the text",
    "Cacher le texte": "Hide the text",
    "Retirer {title}": "Remove {title}",
    "Notes de cours": "Course notes",
    "Le son n'est pas gardé, seulement le texte. Rien n'est envoyé avant que tu crées ton cours.": (
        "The sound isn't kept, only the text. Nothing is sent before you create your course."
    ),
    "Lance ta vidéo": "Play your video",
    "Iris entend tout ce que joue ton ordinateur : coupe ta musique.": (
        "Iris hears everything your computer plays: turn off your music."
    ),
    "Le texte arrive ici, quelques secondes après ce qui est dit.": (
        "The text comes here, a few seconds after it is said."
    ),
    "Iris écoute": "Iris is listening",
    "Iris écoute · {time}": "Iris is listening · {time}",
    "Elle écrit au fur et à mesure. Clique sur « Terminer » à la fin.": (
        "It writes as it goes. Click “Finish” at the end."
    ),
    "Iris reprend dès que ta vidéo reprend.": "Iris carries on as soon as your video does.",
    "Terminer": "Finish",
    "Vidéo, {day}": "Video, {day}",
    "Réviser avec le Tutor": "Study with the Tutor",
    "Je peux en tirer des fiches et te l'expliquer, dans le Tutor.": (
        "I can turn it into flashcards and explain it to you, in the Tutor."
    ),
    "Iris n'arrive pas à lire ce document. Enregistre-le en PDF, ou colle son texte ici.": (
        "Iris can't read this document. Save it as a PDF, or paste its text here."
    ),
    "Iris t'accompagne sur cette page": "Iris is with you on this page",
    "Tu révises « {topic} » ?": "Studying “{topic}”?",
    "Je peux t'accompagner sur cette page, ou dans le Tutor.": (
        "I can help you on this page, or in the Tutor."
    ),
    "Ici, sur la page": "Here, on the page",
    "Ouvrir le Tutor": "Open the Tutor",
    "Pas maintenant": "Not now",
    "Tu bloques sur cette question ?": "Stuck on this question?",
    "Je peux te donner un indice.": "I can give you a hint.",
    "Un indice": "A hint",
    "Tu bloques sur un exercice ?": "Stuck on an exercise?",
    "Dis-moi lequel, je te donne un indice.": "Tell me which one, I'll give you a hint.",
    "Choisir l'exercice": "Choose an exercise",
    "Sur quel exercice veux-tu un indice ?": "Which exercise do you want a hint on?",
    "Un autre exercice": "Another exercise",
    "Question suivante": "Next question",
    "Un indice sur un exercice, ou des fiches sur toute la page.": (
        "A hint on an exercise, or flashcards on the whole page."
    ),
    "Besoin d'aide ?": "Need help?",
    "Je peux t'expliquer cette page et préparer des fiches.": (
        "I can explain this page and make flashcards."
    ),
    "Un indice sur « {topic} », ou des fiches sur toute la page.": (
        "A hint on “{topic}”, or flashcards on the whole page."
    ),
    "Fermer": "Close",
    "Ne plus m'accompagner": "Stop helping me",
    "L'IA est coupée pour Article Reader": "The AI is off for Article Reader",
    "Les résumés, les explications et les réponses viennent de l'IA. Rien n'est envoyé tant "
    "que tu ne l'as pas allumée dans les réglages d'Article Reader.": (
        "Summaries, explanations and answers come from the AI. Nothing is sent until you switch "
        "it on in the Article Reader settings."
    ),
    "L'IA est coupée pour le Tutor": "The AI is off for the Tutor",
    "Les indices, les fiches et les explications viennent de l'IA. Rien n'est envoyé tant "
    "que tu ne l'as pas allumée dans les réglages du Tutor.": (
        "Hints, flashcards and explanations come from the AI. Nothing is sent until you switch "
        "it on in the Tutor settings."
    ),
    "Ouvrir les réglages": "Open the settings",
    "Iris regarde l'exercice…": "Iris is looking at the exercise…",
    "Iris regarde ta réponse…": "Iris is checking your answer…",
    "Iris cherche une autre piste…": "Iris is looking for another lead…",
    "Indice {number}": "Hint {number}",
    "Encore un indice": "Another hint",
    "Ta réponse, puis Entrée": "Your answer, then Enter",
    "Tu y es : {answer}": "You got it: {answer}",
    "Tu y es !": "You got it!",
    "Ajouté à tes révisions": "Added to your reviews",
    "Ouvrir la fenêtre Tutor": "Open the Tutor window",
    "Actif parce que tu l'as autorisé dans tes consentements.": (
        "On because you allowed it in your consents."
    ),
    "Mes matières": "My subjects",
    "+ Ajouter un cours": "+ Add a course",
    "Supprimer cette matière": "Delete this subject",
    "Supprimer « {subject} » ?": "Delete “{subject}”?",
    "Ses fiches, ses cours et ta progression seront effacés d'Iris. Tes fichiers PDF, eux, "
    "ne bougent pas.": (
        "Its flashcards, its courses and your progress will be erased from Iris. Your PDF files "
        "stay where they are."
    ),
    "Garder": "Keep it",
    "Aucune séance cette semaine": "No session this week",
    "1 séance cette semaine": "1 session this week",
    "{count} séances cette semaine": "{count} sessions this week",
    "À consolider": "To strengthen",
    "Ton point faible du jour": "Your weak spot today",
    "Fiches": "Flashcards",
    "Explications": "Explanations",
    "Questions progressives": "Step-by-step questions",
    "Oral blanc": "Mock oral",
    "Ajoute ton cours": "Add your course",
    "Mon plan": "My plan",
    "Comprendre": "Understand",
    "S'entraîner": "Practise",
    "Carte mentale": "Mind map",
    "Guide d'étude": "Study guide",
    "Ton plan, la carte et les quiz se font à partir d'un cours. Ajoute le tien.": (
        "Your plan, the map and the quizzes are made from a course. Add yours."
    ),
    "Laisse Iris lire tout ton cours": "Let Iris read your whole course",
    "Iris en tire ton plan de révision, une carte mentale, un guide d'étude, des quiz et des "
    "fiches : seulement ce qu'il faut savoir, thème par thème. Le texte est envoyé à l'IA, partie "
    "après partie : compte environ {minutes} min. Tu peux réviser pendant ce temps, ou fermer "
    "cette fenêtre.": (
        "Iris turns it into your study plan, a mind map, a study guide, quizzes and flashcards: "
        "only what you need to know, topic by topic. The text is sent to the AI, part by part: "
        "allow about {minutes} min. You can review in the meantime, or close this window."
    ),
    "{count} idées à savoir": "{count} ideas to learn",
    "1 à revoir": "1 to review",
    "{count} à revoir": "{count} to review",
    "1 à découvrir": "1 to discover",
    "{count} à découvrir": "{count} to discover",
    "1 à consolider": "1 to strengthen",
    "{count} à consolider": "{count} to strengthen",
    "1 sue par cœur": "1 known by heart",
    "{count} sues par cœur": "{count} known by heart",
    "À faire maintenant": "Do this now",
    "Les thèmes de ton cours": "The topics of your course",
    "À revoir : {ideas}": "To review: {ideas}",
    "Revois ta fiche du jour": "Review today's card",
    "Revois tes {count} fiches du jour": "Review today's {count} cards",
    "Les revoir juste avant de les oublier les fixe pour longtemps.": (
        "Reviewing them just before you forget makes them stick."
    ),
    "Apprends un nouveau thème : {theme}": "Learn a new topic: {theme}",
    "Corrige tes erreurs : {theme}": "Fix your mistakes: {theme}",
    "Continue ce thème : {theme}": "Go on with this topic: {theme}",
    "Il te reste des idées à découvrir.": "There are still ideas to discover in it.",
    "Consolide ce thème : {theme}": "Strengthen this topic: {theme}",
    "Encore quelques questions, et tu le sauras par cœur.": (
        "A few more questions, and you will know it by heart."
    ),
    "Passe un oral blanc": "Take a mock oral",
    "Tu sais tout ce cours. Explique-le avec tes mots, comme le jour de l'examen.": (
        "You know this whole course. Explain it in your own words, as on exam day."
    ),
    "Voir la suite de mon plan": "See what's next in my plan",
    "Quiz": "Quiz",
    "Quatre réponses, une seule est juste. Ce que tu rates revient jusqu'à ce que tu le "
    "comprennes.": "Four answers, only one is right. What you miss comes back until you get it.",
    "Quiz sur tout le cours": "Quiz on the whole course",
    "Iris prépare tes questions…": "Iris is preparing your questions…",
    "Reprendre le quiz": "Back to the quiz",
    "Bravo, c'est juste": "Well done, that's right",
    "Pas tout à fait": "Not quite",
    "Compris du premier coup : {count} sur {total}": "Right first time: {count} of {total}",
    "Tu as tout compris": "You got everything right",
    "Voici ce qu'il te reste à retenir. Iris te le redemandera.": (
        "Here is what you still need to remember. Iris will ask you again."
    ),
    "Tes fiches t'aideront à t'en souvenir dans quelques jours.": (
        "Your flashcards will help you remember it in a few days."
    ),
    "Encore des questions": "More questions",
    "Iris prépare ta leçon…": "Iris is preparing your lesson…",
    "Tous les thèmes": "All topics",
    "Teste-moi sur ce thème": "Test me on this topic",
    "Podcast": "Podcast",
    "Écoute ton cours": "Listen to your course",
    "Iris et Léa discutent d'un thème avec des exemples de tous les jours, puis te posent "
    "quelques questions. Environ cinq minutes par épisode.": (
        "Iris and Léa talk a topic through with everyday examples, then ask you a few questions. "
        "About five minutes per episode."
    ),
    "Les voix du podcast ne sont pas installées sur cet ordinateur.": (
        "The podcast voices are not installed on this computer."
    ),
    "Iris écrit ton épisode…": "Iris is writing your episode…",
    "Tous les épisodes": "All episodes",
    "Épisode suivant": "Next episode",
    "À toi": "Your turn",
    "Réponds dans ta tête : la réponse vient après un silence.": (
        "Answer in your head: the answer comes after a silence."
    ),
    "Voix prêtes à {percent} %": "Voices {percent}% ready",
    "Enregistrer l'épisode": "Save the episode",
    "Épisode enregistré. Copie ce fichier sur ton téléphone pour l'emporter.": (
        "Episode saved. Copy this file to your phone to take it with you."
    ),
    "Impossible d'enregistrer ici. Choisis un autre dossier.": (
        "Iris can't save here. Choose another folder."
    ),
    "À savoir par cœur": "Learn by heart",
    "Pour t'en souvenir : {text}": "To remember it: {text}",
    "Dans ton cours": "In your course",
    "Explique avec tes mots : {title}": "Explain in your own words: {title}",
    "Lire mon cours": "Read my course",
    "Iris lit ton cours…": "Iris is reading your course…",
    "Les premières idées arrivent dans un instant. Encore {minutes} min environ. Tu peux réviser "
    "pendant ce temps, ou fermer cette fenêtre.": (
        "The first ideas are on their way. About {minutes} min left. You can review in the "
        "meantime, or close this window."
    ),
    "Rien à retenir dans ce cours": "Nothing to learn in this course",
    "Iris a lu ton cours sans y trouver d'idée à apprendre. Essaie avec un cours plus complet.": (
        "Iris read your course and found no idea to learn in it. Try a more complete course."
    ),
    "Arrêter": "Stop",
    "Lire la suite": "Read on",
    "Iris lit la suite de ton cours : {percent} %": (
        "Iris is reading the rest of your course: {percent}%"
    ),
    "Iris a lu {percent} % de ton cours.": "Iris has read {percent}% of your course.",
    "Cours : {title}": "Course: {title}",
    "Tout ouvrir": "Open all",
    "Tout fermer": "Close all",
    "Ton cours en un coup d'œil": "Your course at a glance",
    "Clique sur un thème pour voir ses idées, puis sur une idée pour la comprendre et savoir où "
    "elle est dans ton cours.": (
        "Click a theme to see its ideas, then an idea to understand it and find out where it is "
        "in your course."
    ),
    "Tu dois savoir": "You should be able to",
    "Ce que tu dois savoir faire": "What you should be able to do",
    "Teste-toi": "Test yourself",
    "Réponds de tête, puis vérifie.": "Answer from memory, then check.",
    "Définition": "Definition",
    "À retenir": "Key point",
    "Méthode": "Method",
    "Formule": "Formula",
    "Explication": "Reason",
    "Condition": "Condition",
    "Piège": "Trap",
    "Comment veux-tu t'entraîner ?": "How do you want to practise?",
    "Iris commence facile, puis monte d'un cran à chaque bonne réponse.": (
        "Iris starts easy, then goes up a notch after each right answer."
    ),
    "Iris joue l'examinateur : il te demande d'expliquer et rebondit sur tes réponses.": (
        "Iris plays the examiner: it asks you to explain and follows up on your answers."
    ),
    "Iris n'arrive pas à ouvrir ce PDF. Essaie un autre fichier, ou colle le texte du cours.": (
        "Iris can't open this PDF. Try another file, or paste the text of the course."
    ),
    "Ce PDF est protégé par un mot de passe. Colle plutôt le texte du cours.": (
        "This PDF is protected by a password. Paste the text of the course instead."
    ),
    "Ce PDF est fait d'images, et Iris n'arrive pas à y lire de texte. Colle plutôt le texte du "
    "cours.": (
        "This PDF is made of images, and Iris can't make out any text in it. Paste the text of the "
        "course instead."
    ),
    "Iris lit ton cours et prépare tes fiches…": (
        "Iris is reading your course and making your flashcards…"
    ),
    "Iris prépare la suite de tes fiches…": "Iris is making the next flashcards…",
    "L'IA est très demandée. Iris reprend toute seule dans {seconds} secondes…": (
        "The AI is very busy. Iris will resume by itself in {seconds} seconds…"
    ),
    "page {page}": "page {page}",
    "pages {first} à {last}": "pages {first} to {last}",
    "page {page} de ton cours": "page {page} of your course",
    "Continuer le cours": "Continue the course",
    "Continuer le cours : {pages}": "Continue the course: {pages}",
    "Ajouter un cours": "Add a course",
    "Je n'ai pas compris, explique-moi": "I didn't get it, explain it to me",
    "Qu'est-ce que je t'explique ?": "What should I explain?",
    "Ce que tu n'as pas compris, puis Entrée": "What you didn't understand, then Enter",
    "Explique-moi": "Explain it to me",
    "Explique-moi mon cours": "Explain my course",
    "Explique-moi la {pages}": "Explain {pages}",
    "Explique-moi les {pages}": "Explain {pages}",
    "Iris cherche comment te l'expliquer…": "Iris is working out how to explain it…",
    "Dans ton cours, {page}": "In your course, {page}",
    "Dans ton cours, {page} : {text}": "In your course, {page}: {text}",
    "Par exemple": "For example",
    "Ton cours n'en parle pas dans les pages que j'ai lues : cette réponse vient de "
    "l'IA, vérifie-la.": (
        "The pages I read in your course don't mention it: this answer comes from the AI, check it."
    ),
    "Iris prépare la question…": "Iris is preparing the question…",
    "Question {number} sur {total}": "Question {number} of {total}",
    "Voir la réponse": "Show the answer",
    "Réponse": "Answer",
    "Bien. Cette fiche reviendra dans {days} jours.": (
        "Good. This card will come back in {days} days."
    ),
    "Bien. Cette fiche reviendra demain.": "Good. This card will come back tomorrow.",
    "D'accord. Cette fiche reviendra demain.": "OK. This card will come back tomorrow.",
    "D'accord. Je te la redemande dans un instant.": "OK. I'll ask you again in a moment.",
    "Rien à revoir aujourd'hui": "Nothing to review today",
    "Tes fiches reviendront au bon moment pour que tu les retiennes.": (
        "Your cards will come back at the right time to help you remember them."
    ),
    "Revoir les fiches quand même": "Review the cards anyway",
    "Pas encore de fiche": "No flashcards yet",
    "Ajoute ton cours, ou demande de l'aide sur une page : tes fiches iront ici.": (
        "Add your course, or ask for help on a page: your cards will land here."
    ),
    "Écris ta réponse, puis Entrée": "Type your answer, then Enter",
    "Répondre": "Answer",
    "Recommencer": "Start again",
    # Tutor dans la fenêtre d'Iris (shared/launcher/tutor_screen.py)
    "1 fiche": "1 flashcard",
    "{count} fiches": "{count} flashcards",
    "à revoir aujourd'hui": "to review today",
    "{cards} à revoir aujourd'hui.": "{cards} to review today.",
    "Rien à revoir aujourd'hui.": "Nothing to review today.",
    "Accompagnement": "Help while you study",
    "Sur tes pages de cours": "On your course pages",
    "Iris n'arrive plus à suivre tes pages de cours. Éteins puis rallume le module. La "
    "fenêtre du Tutor marche toujours.": (
        "Iris can no longer follow your course pages. Turn the module off and on again. The Tutor "
        "window still works."
    ),
    "Quand tu ouvres un cours, un exercice, une vidéo de cours ou un site pour apprendre, Iris "
    "te propose son aide. Il lit la page sur ton ordinateur, sans rien enregistrer ni envoyer "
    "tant que tu n'as pas dit oui. Il ignore ta messagerie et les pages avec un mot de passe, et "
    "se tait pendant une épreuve chronométrée ou un quiz de ton école.": (
        "When you open a lesson, an exercise, a video lesson or a learning site, Iris offers to "
        "help. It reads the page on your computer, without saving or sending anything until you "
        "say yes. It ignores your email and pages with a password, and stays silent during a "
        "timed test or a quiz from your school."
    ),
    "Indices, fiches et explications par l'IA": "AI hints, flashcards and explanations",
    "Quand tu demandes un indice, des fiches, une explication, un podcast ou des questions, "
    "l'exercice ou les pages étudiées de ton cours, avec leurs schémas et tes photos, tes réponses "
    "et tes erreurs d'avant sont envoyés à l'IA (Groq). Pour ton plan de révision, la carte "
    "mentale et le guide d'étude, c'est tout le cours. Pendant un exercice où tu as demandé de "
    "l'aide, tes réponses suivantes sont relues de la même façon, jusqu'à ce que tu fermes le "
    "panneau.": (
        "When you ask for a hint, flashcards, an explanation, a podcast or questions, the "
        "exercise or the pages you study in your course, with their diagrams and your photos, "
        "your answers and your past mistakes are sent to the AI (Groq). For your study plan, the "
        "mind map and the study guide, it is the whole course. During an exercise where you asked "
        "for help, your next answers are checked the same way, until you close the panel."
    ),
    "Révisions": "Reviews",
    "Cours, fiches et points faibles": "Courses, flashcards and weak spots",
    "Ajoute un cours (PDF, vidéo, enregistrement, photos) dans la fenêtre du Tutor : Iris en tire "
    "un plan de révision, une carte mentale, un podcast, des quiz et des fiches, et te l'explique. "
    "Tes cours, tes fiches et tes points faibles restent sur ton ordinateur.": (
        "Add a course (PDF, video, recording, photos) in the Tutor window: Iris turns it into a "
        "study plan, a mind map, a podcast, quizzes and flashcards, and explains it to you. Your "
        "courses, flashcards and weak spots stay on your computer."
    ),
    # Page « Sociétés à étudier » (shared/launcher/ideas_page.py)
    "À savoir avant de lire : ce même tri, refait de 2012 à 2025": (
        "Before you read: this same search, run again from 2012 to 2025"
    ),
    "des sociétés trouvées par ce tri ont gagné de l'argent en un an": (
        "of the companies this search found made money in a year"
    ),
    "des sociétés prises au hasard en ont gagné": "of companies picked at random did",
    (
        "Une partie de cet écart vient des dates d'achat, et la chance peut expliquer le reste. "
        "Elle explique mal leur retard sur un fonds qui suit les 500 plus grandes sociétés "
        "américaines :"
    ): (
        "Part of that gap comes from the purchase dates, and luck could explain the rest. It "
        "hardly explains how far they fell behind a fund that tracks the 500 largest US companies:"
    ),
    "Ton filtre est actif : il peut en cacher d'autres.": (
        "Your filter is on: it may be hiding others."
    ),
    "ont fait mieux que ce fonds en un an": "did better than that fund in a year",
    "Voir la liste": "View the list",
    "−16 points": "−16 points",
    "en moyenne face à ce fonds (marge d'erreur : de 5 à 26)": (
        "on average against that fund (margin of error: 5 to 26)"
    ),
    "1 sur 5": "1 in 5",
    "a perdu la moitié de sa valeur": "lost half its value",
    "Ce sont des sociétés à étudier, pas de bonnes affaires.": (
        "These are companies to study, not bargains."
    ),
    "Est-ce que ça vend ?": "Is it selling?",
    "de ventes sur un an": "in sales over a year",
    "Sa prévision": "Its forecast",
    "Est-ce que ça rapporte ?": "Is it making money?",
    "Marge nette : {share}": "Net margin: {share}",
    "Marge nette : inconnue": "Net margin: unknown",
    "Argent libre : {amount} par an": "Free cash: {amount} a year",
    "Argent libre : {amount} par an, au {day}": "Free cash: {amount} a year, to {day}",
    "Argent libre : inconnu": "Free cash: unknown",
    "Combien ça coûte ?": "What does it cost?",
    "de croissance supposée pendant dix ans": "growth assumed for ten years",
    "Supposé par son prix": "Assumed by its price",
    "Réalisé {period}": "Achieved {period}",
    "Argent libre : {share} du prix": "Free cash: {share} of the price",
    "Argent libre face au prix : inconnu": "Free cash against the price: unknown",
    "Iris n'a pas de quoi faire ce calcul avec certitude.": (
        "Iris does not have what it takes to work this out with certainty."
    ),
    (
        "Son prix suppose que ce qu'elle gagne va baisser : l'année écoulée est peut-être "
        "exceptionnelle."
    ): "Its price assumes that what it earns will fall: the past year may be exceptional.",
    "Calculé sur ses bénéfices, faute d'argent libre connu.": (
        "Worked out from its earnings, as its free cash is unknown."
    ),
    "D'après ses comptes au {day}, les derniers d'une année entière.": (
        "From its accounts to {day}, the latest ones that cover a whole year."
    ),
    "Argent libre : {share} du prix. Prêter dix ans à l'État américain rapporte {rate}.": (
        "Free cash: {share} of the price. Lending to the US government for ten years pays {rate}."
    ),
    "Qu'a fait l'action ?": "What has the share done?",
    "Toutes les sociétés": "All companies",
    "Ses voisines": "Its neighbours",
    (
        "Des ventes sous {amount} ({growth}) au prochain trimestre, le bas de sa propre prévision."
    ): "Sales below {amount} ({growth}) next quarter, the bottom of its own forecast.",
    (
        "« Combien ça coûte » : pour que l'action rapporte 9 % par an à ce prix, l'argent libre de "
        "la société, ou à défaut ses bénéfices, devrait grandir d'autant chaque année, dix ans de "
        "suite. Sous zéro, elle rapporterait autant même si cet argent baissait. C'est un calcul, "
        "pas une prévision : sa fiche le détaille, et dit si l'année est inhabituelle. La marge "
        "opérationnelle est ce qui reste des ventes avant les intérêts et l'impôt ; l'argent "
        "libre, ce que laisse l'activité une fois ses équipements payés. « Toutes les sociétés » : "
        "l'action du milieu, parmi toutes celles qu'Iris a lues. « Ses voisines » : l'action du "
        "milieu, parmi les quinze qui bougeaient le plus comme la sienne avant sa chute. Ces "
        "quinze changent un peu selon la façon de les chercher, d'où deux chiffres. Des autres "
        "déclarations officielles d'une société américaine, Iris lit au mieux le titre : fin d'un "
        "contrat, restructuration, perte de valeur, changement d'auditeur. Un contrat remplacé par "
        "un autre dans la même déclaration n'est pas compté."
    ): (
        "“What does it cost”: for the share to return 9% a year at this price, the company's free "
        "cash, or failing that its earnings, would have to grow by that much every year, ten years "
        "in a row. Below zero, it would return as much even if that cash fell. It is a "
        "calculation, not a forecast: its sheet gives the details, and says if the year is "
        "unusual. The operating margin is what is left of sales before interest and tax; free cash "
        "is what the business leaves once its equipment is paid for. “All companies”: the share in "
        "the middle of all those Iris has read. “Its neighbours”: the share in the middle of the "
        "fifteen that moved most like it before its fall. These fifteen change a little with the "
        "way they are looked for, hence two figures. Of an American company's other official "
        "filings, Iris reads the title at best: end of a contract, restructuring, loss in value, "
        "change of auditor. A contract replaced by another one in the same filing is not counted."
    ),
    "{amount} au trimestre fini le {day}": "{amount} in the quarter ended {day}",
    "{amount} au semestre fini le {day}": "{amount} in the half-year ended {day}",
    "Trimestre d'avant": "Quarter before",
    "Dernier trimestre": "Latest quarter",
    "Semestre d'avant": "Half-year before",
    "Dernier semestre": "Latest half-year",
    "L'action sur un an : {change}": "Share price over a year: {change}",
    "de marge opérationnelle": "operating margin",
    "Gains exceptionnels compris.": "One-off gains included.",
    "De {high} à {price}, le {day}": "From {high} to {price}, on {day}",
    "Commandes à livrer : {growth} sur un an.": "Orders still to deliver: {growth} in a year.",
    "Sa direction dit avoir relevé ses prévisions.": "Its management says it raised its forecasts.",
    "Environ {amount} échangés par jour en Europe : moins il y en a, moins ce cours est sûr.": (
        "About {amount} traded a day in Europe: the less there is, the less reliable this price."
    ),
    "Ce qui a écarté les autres (parfois plusieurs raisons à la fois)": (
        "What ruled the others out (sometimes several reasons at once)"
    ),
    "Les limites de ce tri": "The limits of this search",
    "trouvées depuis le début": "found since the start",
    "ont gardé leur croissance, une fois leurs comptes suivants sortis": (
        "kept growing, once their next accounts came out"
    ),
    "ont fait mieux que le fonds Monde, une fois suivies un an": (
        "did better than the World fund, once followed for a year"
    ),
    "d'écart moyen avec ce fonds": "average gap with that fund",
    "Sociétés à étudier": "Companies to study",
    (
        "Leurs ventes montent fort, leur action a beaucoup baissé, et Iris n'a pas trouvé "
        "pourquoi. Dix au plus, par ordre alphabétique : ce n'est pas un classement."
    ): (
        "Their sales are rising fast, their share price has fallen a lot, and Iris did not find "
        "out why. Ten at most, in alphabetical order: this is not a ranking."
    ),
    (
        "Toutes vendent plus sans marge en nette baisse. Ce qui a chuté, c'est le prix que les "
        "acheteurs acceptent de payer."
    ): (
        "They all sell more, with no sharp drop in margin. What has fallen is the price buyers are "
        "willing to pay."
    ),
    (
        "Elle vend plus sans marge en nette baisse. Ce qui a chuté, c'est le prix que les "
        "acheteurs acceptent de payer."
    ): (
        "It sells more, with no sharp drop in margin. What has fallen is the price buyers are "
        "willing to pay."
    ),
    "{n} pari": "{n} bets",
    "{n} paris": "{n} bets",
    "{n} sociétés, mais l'équivalent de {bets} : elles montent et baissent ensemble.": (
        "{n} companies, but the equivalent of {bets}: they rise and fall together."
    ),
    "{n} sociétés, l'équivalent de {bets}.": "{n} companies, the equivalent of {bets}.",
    "Échanges": "Trading",
    "Filtrer": "Filter",
    "États-Unis": "United States",
    "France": "France",
    "Reste de l'Europe": "Rest of Europe",
    "Asie": "Asia",
    "Reste du monde": "Rest of the world",
    "Tes marchés": "Your markets",
    "Euro": "Euro",
    (
        "Iris cherche une fois dans chaque devise. Le dollar bouge aussi, donc une baisse n'y a "
        "pas la même taille : les deux listes, et leurs bilans, peuvent différer."
    ): (
        "Iris searches once in each currency. The dollar moves too, so a fall is not the same size "
        "in both: the two lists, and their track records, may differ."
    ),
    "Cours : Sparcero, convertis au taux de la Banque centrale européenne.": (
        "Prices: Sparcero, converted at the European Central Bank rate."
    ),
    "Aux États-Unis": "In the United States",
    "Dans le reste du monde": "In the rest of the world",
    (
        "Iris n'est pas un conseiller financier. Ces informations sont générales, identiques pour "
        "tous, et ne tiennent pas compte de ta situation. La décision t'appartient."
    ): (
        "Iris is not a financial adviser. This information is general, the same for everyone, and "
        "does not take your situation into account. The decision is yours."
    ),
    "Électronique": "Electronics",
    "Logiciels": "Software",
    "Santé": "Health",
    "Énergie": "Energy",
    "Industrie": "Industry",
    "Matériaux": "Materials",
    "Consommation": "Consumer",
    "Médias": "Media",
    "Autres": "Other",
    "beaucoup de nouvelles actions créées": "many new shares issued",
    "plus d'argent qui sort que d'argent qui rentre": "more cash going out than coming in",
    "une perte dans leur activité": "an operating loss",
    "des ventes qui ralentissent": "slowing sales",
    "une croissance achetée, en rachetant d'autres sociétés": (
        "growth bought by taking over other companies"
    ),
    "une marge qui baisse": "a shrinking margin",
    "moins de commandes à livrer": "fewer orders to deliver",
    "des prévisions abaissées, ou revues sans dire qu'elles montent": (
        "a forecast lowered, or revised without saying it went up"
    ),
    "une banque, un assureur ou une foncière": "a bank, an insurer or a property company",
    "des comptes qu'Iris ne lit pas avec certitude": "accounts Iris cannot read with certainty",
    "aucune annonce de résultats retrouvée": "no earnings announcement found",
    "une annonce plus récente que les comptes": "an announcement more recent than the accounts",
    "une faillite déclarée": "a declared bankruptcy",
    "un avis de radiation possible, ou de changement de bourse": (
        "a notice of possible delisting, or of a change of stock exchange"
    ),
    "des comptes passés auxquels elles disent de ne plus se fier": (
        "past accounts they say should no longer be relied on"
    ),
    "des comptes en retard": "late accounts",
    (
        "Depuis son plus haut, elle a déclaré officiellement : {events}. La raison de la chute est "
        "peut-être là."
    ): (
        "Since its peak, it has officially declared: {events}. The reason for the fall may be "
        "there."
    ),
    "{event} ({day})": "{event} ({day})",
    "la fin d'un contrat important": "the end of an important contract",
    "une dette à rembourser plus tôt que prévu, ou qui grossit": (
        "a debt to repay earlier than planned, or that grows"
    ),
    "une restructuration": "a restructuring",
    "une perte de valeur de ce qu'elle possède": "a loss in value of what it owns",
    "un changement d'auditeur": "a change of auditor",
    "Un départ, une arrivée ou une prime parmi ses dirigeants (déclaration du {day}).": (
        "A departure, an arrival or a bonus among its leaders (filing of {day})."
    ),
    "Ses autres déclarations : {filings}.": "Its other filings: {filings}.",
    (
        "Son prix suppose une croissance de {share} par an pendant dix ans. Ses ventes ont fait "
        "{actual} {period}."
    ): (
        "Its price assumes growth of {share} a year for ten years. Its sales have grown {actual} "
        "{period}."
    ),
    "par an sur trois ans": "per year over three years",
    "par an sur cinq ans": "per year over five years",
    "Sa direction prévoit un ralentissement : {forecast}, après {growth}.": (
        "Its management expects a slowdown: {forecast}, after {growth}."
    ),
    "{low} à {high}\u202f%": "{low} to {high}%",
    "Ses ventes dépendent du prix d'une matière première : elles peuvent retomber avec lui.": (
        "Its sales depend on the price of a raw material: they may fall back with it."
    ),
    (
        "Sa marge opérationnelle sur douze mois vaut {times} fois son niveau habituel : elle peut "
        "redescendre."
    ): (
        "Its operating margin over twelve months is {times} times its usual level: it may come "
        "back down."
    ),
    (
        "Elle paie une partie des salaires en actions, l'équivalent de {share} de l'argent que "
        "rapporte son activité : la part de chaque actionnaire peut diminuer."
    ): (
        "It pays part of its wages in shares, worth {share} of the cash its business brings in: "
        "each shareholder's stake may shrink."
    ),
    (
        "Son action vaut encore plus qu'il y a un an ({percent}) : sa chute n'a repris qu'une "
        "partie de sa hausse."
    ): (
        "Its share price is still higher than a year ago ({percent}): its fall has only taken "
        "back part of its rise."
    ),
    (
        "Ses ventes ne font peut-être que revenir à leur niveau d'il y a deux ans : {percent} "
        "depuis."
    ): (
        "Its sales may only be getting back to where they were two years ago: {percent} since then."
    ),
    (
        "Ce que ses clients lui doivent monte plus vite que ses ventes : {percent} sur un an. Une "
        "partie de ces ventes n'est pas encore payée."
    ): (
        "What its customers owe is rising faster than its sales: {percent} in a year. Some of "
        "those sales have not been paid yet."
    ),
    (
        "Ses stocks montent plus vite que ses ventes : {percent} sur un an. Elle a peut-être trop "
        "produit."
    ): (
        "Its stocks are rising faster than its sales: {percent} in a year. It may have produced "
        "too much."
    ),
    (
        "Toutes les sociétés du même métier baissent : la moitié ont perdu {fall} ou plus. La "
        "raison ne vient peut-être pas d'elle."
    ): (
        "Companies in the same business are all falling: half of them have lost {fall} or more. "
        "The reason may not be the company itself."
    ),
    "Sa dette est lourde : il faudrait {years} ans de résultats pour la rembourser.": (
        "Its debt is heavy: it would take {years} years of earnings to pay it back."
    ),
    (
        "Les chiffres reçus ne disent pas si elle a racheté d'autres sociétés : une partie de sa "
        "croissance peut avoir été achetée."
    ): (
        "The figures received do not say whether it took over other companies: part of its growth "
        "may have been bought."
    ),
    "Iris n'a lu aucune de ses annonces : la raison de la baisse y est peut-être écrite.": (
        "Iris has read none of its announcements: the reason for the fall may be written there."
    ),
    "Iris n'a pas trouvé la raison de la chute dans ses comptes, ni dans son annonce.": (
        "Iris has not found the reason for the fall in its accounts or in its announcement."
    ),
    (
        "Les actions qui bougeaient comme la sienne ont chuté aussi : la moitié ont perdu au moins "
        "{fall}."
    ): "The shares that used to move like it fell too: half of them have lost at least {fall}.",
    "La raison ne vient peut-être pas d'elle.": "The reason may not be the company itself.",
    (
        "Elle a chuté bien plus que ses voisines, et finit au moins {share} plus bas : il y a sans "
        "doute une raison qu'Iris n'a pas lue."
    ): (
        "It fell much more than its neighbours, and ends at least {share} lower: there is probably "
        "a reason Iris has not read."
    ),
    (
        "Iris n'a pas lu ses autres déclarations officielles, ni trouvé l'évolution de ses "
        "commandes sur un an."
    ): (
        "Iris has not read its other official filings, nor found how its orders have changed over "
        "a year."
    ),
    (
        "Iris n'a lu que le titre de ses autres déclarations officielles, et n'a pas trouvé "
        "l'évolution de ses commandes sur un an."
    ): (
        "Iris has only read the title of its other official filings, and has not found how its "
        "orders have changed over a year."
    ),
    "Iris n'a lu que le titre de ses autres déclarations officielles.": (
        "Iris has only read the title of its other official filings."
    ),
    "Iris n'a pas lu ses autres déclarations officielles.": (
        "Iris has not read its other official filings."
    ),
    "Il n'a pas pu la comparer aux actions qui bougent comme elle.": (
        "It could not compare it with the shares that move like it."
    ),
    (
        "Il y a un argument de plus contre cette société, que cette version d'Iris ne sait pas "
        "lire. Mets Iris à jour."
    ): (
        "There is one more argument against this company, which this version of Iris cannot read. "
        "Update Iris."
    ),
    "Elle a des dettes, et aucun résultat pour les rembourser.": (
        "It has debts, and no earnings to pay them back."
    ),
    "société à étudier": "company to study",
    "sociétés à étudier": "companies to study",
    "Une nouvelle société à étudier": "One new company to study",
    "{n} nouvelles sociétés à étudier": "{n} new companies to study",
    "Avec leurs sources et les arguments contre.": "With their sources and the case against.",
    "Voir": "View",
    "{n}\u202f%": "{n}%",
    "{n} Md {currency}": "{n}bn {currency}",
    "{n} M {currency}": "{n}m {currency}",
    "Portfolio est en pause": "Portfolio is paused",
    "Iris ne va plus chercher de sociétés à étudier.": (
        "Iris no longer looks for companies to study."
    ),
    "Iris va chercher les sociétés à étudier…": "Iris is fetching the companies to study…",
    "Rien à étudier pour l'instant": "Nothing to study yet",
    (
        "Iris n'a rien reçu pour l'instant. Il réessaiera tout seul dans quelques heures, si ton "
        "ordinateur est connecté à Internet."
    ): (
        "Iris has not received anything yet. It will try again by itself in a few hours, if your "
        "computer is connected to the Internet."
    ),
    "Rien à étudier cette semaine": "Nothing to study this week",
    "Aucune société dans tes choix en ce moment. C'est normal.": (
        "No company among your choices right now. That's normal."
    ),
    (
        "Des sociétés ont passé le tri, mais il leur manque un document officiel ou un argument "
        "précis contre elles : sans l'un des deux, tu ne pourrais pas juger."
    ): (
        "Some companies made it through the checks, but lack an official document or a specific "
        "argument against them: without either, you would have nothing to judge by."
    ),
    (
        "Sans raison visible mais pas montrées : {n}. Il leur manque un document officiel, ou un "
        "argument précis contre elles. Elles sont suivies dans le bilan, comme les autres."
    ): (
        "No visible reason, but not shown: {n}. They lack an official document, or a specific "
        "argument against them. They are followed in the record, like the others."
    ),
    "Aucune société n'a passé le tri. C'est normal : Iris préfère se taire.": (
        "No company made it through the checks. That's normal: Iris would rather stay quiet."
    ),
    "Des cours trop vieux": "Prices are too old",
    (
        "Les derniers cours reçus datent du {day}. Les sociétés à étudier reviendront avec des "
        "cours plus récents."
    ): (
        "The latest prices received date from {day}. The companies to study will be back with "
        "more recent prices."
    ),
    "Iris ne montre plus de sociétés à étudier": "Iris no longer shows companies to study",
    (
        "Décidé le {day} : suivies pendant un an, elles n'avaient pas fait mieux qu'un simple "
        "fonds qui achète le monde entier. Leur bilan complet reste affiché dans « Sociétés à "
        "étudier »."
    ): (
        "Decided on {day}: followed for a year, they had done no better than a simple fund that "
        'buys the whole world. Their full record stays in "Companies to study".'
    ),
    "Ventes": "Sales",
    "Les arguments contre": "The case against",
    "Ce qui montrerait que sa croissance ne tient pas": (
        "What would show that its growth is not holding"
    ),
    "Des ventes qui montent de moins de {growth} au prochain trimestre.": (
        "Sales rising by less than {growth} next quarter."
    ),
    "Des ventes qui montent de moins de {growth} au prochain semestre.": (
        "Sales rising by less than {growth} next half-year."
    ),
    "Comptes attendus vers le {expected}, au plus tard le {day} environ.": (
        "Accounts expected around {expected}, by about {day} at the latest."
    ),
    "Ces comptes-là doivent sortir avant le {day} environ.": (
        "Those accounts are due by about {day}."
    ),
    "{names} et {n} autres": "{names} and {n} others",
    (
        "Même pari que {names} : ces actions bougent en partie ensemble, ou manquent de passé "
        "commun pour le savoir."
    ): (
        "Same bet as {names}: these shares partly move together, or lack enough shared history "
        "to tell."
    ),
    "D'après {accounts} et {announcement}.": "Based on {accounts} and {announcement}.",
    "Chiffres relevés par Sparcero. Document officiel : {accounts}.": (
        "Figures taken by Sparcero. Official document: {accounts}."
    ),
    "À lire aussi, car Iris ne l'a pas lue : {announcement}.": (
        "Also worth reading, as Iris has not read it: {announcement}."
    ),
    "Cours : Sparcero.": "Prices: Sparcero.",
    "ses comptes du {day}": "its accounts of {day}",
    "son annonce du {day}": "its announcement of {day}",
    "Tes thèmes": "Your themes",
    "Choisis ce qui t'intéresse. Sans choix, Iris montre tout.": (
        "Pick what interests you. If you pick nothing, Iris shows everything."
    ),
    "Comment Iris a cherché": "How Iris searched",
    "Tri du {day}, avec les cours jusqu'au {prices}.": (
        "Checks run on {day}, with prices up to {prices}."
    ),
    "sociétés lues": "companies read",
    "dont les ventes montent fort": "with fast-rising sales",
    "dont l'action a en plus beaucoup baissé": "whose share price has also fallen a lot",
    "sans raison visible": "for no visible reason",
    "sociétés avec un cours": "companies with a price",
    "dont l'action a beaucoup baissé, avec des comptes récents": (
        "whose share price has fallen a lot, with recent accounts"
    ),
    "dont les ventes montent en plus fort": "whose sales are also rising fast",
    "Des données ont manqué ce jour-là : Iris n'y a rien cherché.": (
        "Some data was missing that day: Iris did not search there."
    ),
    (
        "Iris lit les sociétés cotées aux États-Unis qui publient leurs comptes chaque trimestre "
        "et dont l'action s'échange aussi en Europe, leurs annonces de résultats et le titre de "
        "leurs autres déclarations officielles."
    ): (
        "Iris reads companies listed in the United States that publish accounts every quarter and "
        "whose shares also trade in Europe, their results announcements and the title of their "
        "other official filings."
    ),
    (
        "Iris part des actions qui ont un cours en euros, et lit les comptes de celles qui ont "
        "beaucoup baissé, 300 au plus : les moins échangées sont laissées de côté. Ces chiffres "
        "sont relevés par Sparcero dans les rapports, chaque semestre. Iris n'y lit aucune annonce."
    ): (
        "Iris starts from shares that have a price in euros, and reads the accounts of those that "
        "have fallen a lot, 300 at most: the least traded are left out. Sparcero takes these "
        "figures from the reports, every half-year. Iris reads no announcements there."
    ),
    "Ce que les sociétés trouvées sont devenues": "What became of the companies found",
    "Voir les {n} sociétés": "View all {n} companies",
    (
        "Toutes les sociétés du tri sont suivies un an, pas seulement celles affichées. Le fonds "
        "Monde achète plus de mille grandes sociétés. L'action est comptée sans ses dividendes, "
        "alors que le fonds garde les siens : la comparaison est un peu sévère avec elle."
    ): (
        "Every company found is followed for a year, not just those shown. The World fund buys "
        "more than a thousand large companies. Share price changes leave out dividends, while the "
        "fund keeps its own: the comparison is a little harsh on the share."
    ),
    "Société": "Company",
    "Trouvée le": "Found on",
    "Comptes suivants": "Next accounts",
    "Action depuis": "Share since",
    "Fonds Monde depuis": "World fund since",
    "trop tôt": "too early",
    "« Trop tôt » : aucun cours n'est encore sorti depuis qu'Iris a trouvé cette société.": (
        '"Too early": no new price has come out since Iris found this company.'
    ),
    "pas encore sortis": "not out yet",
    "pas calculables": "cannot be computed",
    "{growth}, tenu": "{growth}, held",
    "{growth}, raté": "{growth}, missed",
    "{gain} au pire": "{gain} at worst",
    "{gain}, au {day}": "{gain}, as of {day}",
    (
        "« Au pire » : le cours a sauté sans qu'Iris sache pourquoi. Dans le doute, une chute est "
        "comptée, une hausse ne l'est pas."
    ): (
        '"At worst": the share price jumped and Iris does not know why. When in doubt, a fall '
        "counts and a rise does not."
    ),
    "Avec une date : Iris n'a plus reçu de cours de cette action depuis ce jour-là.": (
        "With a date: Iris has received no price for this share since that day."
    ),
    "Résultat incertain pour {n}, compté quand même.": "Uncertain result for {n}, still counted.",
    "Aucune société n'a encore été trouvée.": "No company has been found yet.",
    "C'est encore trop peu pour conclure : la chance peut tout expliquer.": (
        "That is still too few to conclude: luck may explain everything."
    ),
    # Onglet « Vue d'ensemble » (shared/launcher/overview_page.py)
    "Vue d'ensemble": "At a glance",
    "Cherche une action ou un ETF : son nom, ou son code ISIN": (
        "Find a share or an ETF: its name, or its ISIN code"
    ),
    "Chercher": "Search",
    "Iris ne va plus chercher ni sociétés, ni tendances.": (
        "Iris no longer looks for companies or trends."
    ),
    "Et {n} autres. Les sociétés sont par ordre alphabétique, sans classement.": (
        "And {n} more. Companies are in alphabetical order, not ranked."
    ),
    "Ce qui bouge depuis un mois": "This month's movers",
    "Cours jusqu'au {day}.": "Prices up to {day}.",
    # Onglet « Tendances » (shared/launcher/trends_page.py)
    "Un fonds qui achète le monde entier : c'est lui qu'il faut battre.": (
        "A fund that buys the whole world: this is the one to beat."
    ),
    "Agitation de la bourse": "Market turbulence",
    "sur trois mois, face à l'année": "over three months, against the year",
    "À savoir": "Good to know",
    "en un mois": "in a month",
    "en six mois": "in six months",
    "en un an": "in a year",
    "déjà {year} en un an, peut-être trop tard": "already {year} in a year, maybe too late",
    "{fall} depuis son plus haut de six mois, et la baisse peut continuer": (
        "{fall} since its six-month high, and the fall may go on"
    ),
    "moins bien que le fonds Monde sur un an": "worse than the World fund over a year",
    "bouge {times} fois plus que le fonds Monde": "moves {times} times as much as the World fund",
    "contrats à terme, pas la matière elle-même": "futures contracts, not the material itself",
    "ni dividende ni intérêt": "neither dividend nor interest",
    "à la mode : en moyenne, ces thèmes ont ensuite fait moins bien que la bourse": (
        "fashionable: on average, such themes then did worse than the stock market"
    ),
    "un seul secteur : une mauvaise nouvelle le touche en entier": (
        "a single sector: one piece of bad news hits all of it"
    ),
    "un seul pays : sa politique et sa monnaie pèsent sur tout": (
        "a single country: its politics and its currency weigh on everything"
    ),
    "une seule partie du monde": "only one part of the world",
    "baisse quand les taux montent": "falls when rates rise",
    "ne rapporte rien toute seule": "earns nothing by itself",
    "mets Iris à jour pour en savoir plus": "update Iris to learn more",
    "Tendances": "Trends",
    "Iris ne va plus chercher les tendances.": "Iris no longer fetches trends.",
    "Iris va chercher les tendances…": "Iris is fetching the trends…",
    "Pas encore de tendances": "No trends yet",
    (
        "Les derniers cours reçus datent du {day}. Les tendances reviendront avec des cours plus "
        "récents."
    ): "The last prices received date from {day}. Trends will come back with newer prices.",
    "Tout": "All",
    "Matières premières": "Raw materials",
    "Secteurs": "Sectors",
    "Pays": "Countries",
    "Obligations d'État": "Government bonds",
    "Devises": "Currencies",
    "face à l'euro": "against the euro",
    "face au dollar": "against the dollar",
    "Voir les {n} sujets": "See all {n} topics",
    "Aucun sujet de cette famille n'a pu être mesuré cette nuit.": (
        "No topic of this family could be measured last night."
    ),
    "En premier, ce qui a bougé plus que d'habitude ce mois-ci.": (
        "First, whatever moved more than usual this month."
    ),
    "À étudier, pas à suivre les yeux fermés.": "To study, not to follow blindly.",
    "1 mois": "1 month",
    "6 mois": "6 months",
    "1 an": "1 year",
    "Détail": "Details",
    "Ce qui bouge en même temps": "What moves at the same time",
    "Produits à étudier": "Products to study",
    "frais à vérifier": "fees to be checked",
    "{fee} de frais par an": "{fee} in fees a year",
    "étude du NBER, 2021": "NBER study, 2021",
    "Sur les thèmes à la mode : {study}.": "On fashionable themes: {study}.",
    "Dans le même sens : {topics}.": "In the same direction: {topics}.",
    "En sens inverse : {topics}.": "In the opposite direction: {topics}.",
    (
        "0 : aucun lien ; 1 : toujours ensemble. Mesuré sur un an, sans les mouvements de toute la "
        "bourse."
    ): (
        "0: no link; 1: always together. Measured over a year, leaving out the moves of the whole "
        "stock market."
    ),
    "Rien de net sur un an, une fois retirés les mouvements de la bourse.": (
        "Nothing clear over a year, once the moves of the stock market are left out."
    ),
    "D'après les taux de la Banque centrale européenne, jusqu'au {day}.": (
        "Based on European Central Bank rates, up to {day}."
    ),
    "Mesuré avec {name}, sans les dividendes versés, jusqu'au {day}.": (
        "Measured with {name}, leaving out dividends paid, up to {day}."
    ),
    "Déjà {year} en un an : une grande partie de la hausse est peut-être passée.": (
        "Already {year} in a year: much of the rise may be over."
    ),
    "{fall} depuis son plus haut des six derniers mois : la baisse peut continuer.": (
        "{fall} since its high of the last six months: the fall may go on."
    ),
    (
        "Sur un an, moins bien qu'un simple fonds qui achète le monde entier : {year} contre "
        "{world}."
    ): "Over a year, worse than a simple fund that buys the whole world: {year} against {world}.",
    "Son prix bouge {times} fois plus que le fonds Monde, à la hausse comme à la baisse.": (
        "Its price moves {times} times as much as the World fund, up as well as down."
    ),
    (
        "Ces produits suivent des contrats à terme, pas la matière elle-même : leur résultat peut "
        "s'éloigner beaucoup du prix dont parlent les journaux."
    ): (
        "These products track futures contracts, not the material itself: their result can drift "
        "far from the price quoted in the news."
    ),
    "Une matière première ne verse ni dividende ni intérêt : seul son prix compte.": (
        "A raw material pays neither dividend nor interest: only its price counts."
    ),
    (
        "C'est un thème à la mode. Aux États-Unis, les ETF lancés sur ces thèmes ont ensuite fait "
        "moins bien que la bourse, en moyenne."
    ): (
        "This is a fashionable theme. In the United States, ETFs launched on such themes then did "
        "worse than the stock market, on average."
    ),
    "C'est un seul secteur : une mauvaise nouvelle le touche en entier.": (
        "It is a single sector: one piece of bad news hits all of it."
    ),
    "C'est un seul pays : sa politique et sa monnaie pèsent sur tout.": (
        "It is a single country: its politics and its currency weigh on everything."
    ),
    "Ce sont plusieurs pays, mais une seule partie du monde.": (
        "It covers several countries, but only one part of the world."
    ),
    (
        "Une obligation baisse quand les taux d'intérêt montent, surtout celles qui durent "
        "longtemps."
    ): "A bond falls when interest rates rise, especially one that lasts a long time.",
    (
        "Une devise ne rapporte rien toute seule. Son cours compte surtout pour ce que tu as déjà "
        "dans cette monnaie."
    ): (
        "A currency earns nothing by itself. Its rate mostly matters for what you already hold in "
        "that money."
    ),
    (
        "Il y a une raison de plus de se méfier, que cette version d'Iris ne sait pas lire. Mets "
        "Iris à jour."
    ): (
        "There is one more reason to be wary, which this version of Iris cannot read. Update Iris."
    ),
    (
        "Les nouvelles données sont écrites pour une version plus récente d'Iris. Mets Iris à "
        "jour : celles affichées ici ne changeront plus."
    ): (
        "The new data is written for a more recent version of Iris. Update Iris: what is shown "
        "here will not change any more."
    ),
    "Pétrole": "Oil",
    "Gaz naturel américain": "US natural gas",
    "Gaz naturel européen": "European natural gas",
    "Or": "Gold",
    "Argent (métal)": "Silver",
    "Platine": "Platinum",
    "Cuivre": "Copper",
    "Produits agricoles": "Farm products",
    "Sociétés de l'énergie": "Energy companies",
    "Mines d'or": "Gold miners",
    "Terres rares": "Rare earths",
    "Uranium et nucléaire": "Uranium and nuclear",
    "Énergies propres": "Clean energy",
    "Réseaux électriques": "Power grids",
    "Batteries": "Batteries",
    "Puces électroniques": "Computer chips",
    "Intelligence artificielle": "Artificial intelligence",
    "Cybersécurité": "Cybersecurity",
    "Ordinateurs quantiques": "Quantum computers",
    "Secteur spatial": "Space industry",
    "Défense": "Defence",
    "Biotechnologies": "Biotechnology",
    "Banques européennes": "European banks",
    "Gestion de l'eau": "Water management",
    "Luxe": "Luxury",
    "Immobilier en bourse": "Listed real estate",
    "Europe": "Europe",
    "Allemagne": "Germany",
    "Royaume-Uni": "United Kingdom",
    "Canada": "Canada",
    "Japon": "Japan",
    "Chine": "China",
    "Inde": "India",
    "Corée du Sud": "South Korea",
    "Taïwan": "Taiwan",
    "Brésil": "Brazil",
    "Pays émergents": "Emerging countries",
    "Obligations de la zone euro": "Eurozone bonds",
    "Obligations américaines": "US bonds",
    "Dollar américain": "US dollar",
    "Livre sterling": "Pound sterling",
    "Ce qu'il y a dedans (estimation)": "What's inside (estimate)",
    "{n} sociétés. Les {top} plus grosses pèsent {share} du fonds.": (
        "{n} companies. The {top} largest make up {share} of the fund."
    ),
    "Les plus grosses sociétés": "The largest companies",
    "Monnaies": "Currencies",
    "Pays inconnu": "Unknown country",
    "Le reste": "The rest",
    "D'après {fund}, un fonds américain qui suit le même indice, {index} : {report}.": (
        "Based on {fund}, a US fund that tracks the same index, {index}: {report}."
    ),
    "D'après {fund}, un fonds américain qui suit un indice voisin de {index} : les plus gros "
    "noms sont les mêmes, les parts peuvent différer. Source : {report}.": (
        "Based on {fund}, a US fund that tracks an index close to {index}: the biggest names are "
        "the same, the shares may differ. Source: {report}."
    ),
    "son rapport du {day}": "its report of {day}",
    "Cet ETF reçoit sans doute le résultat de l'indice par contrat (« swap ») : il peut détenir "
    "d'autres actions, mais c'est bien l'indice qui fait bouger son cours.": (
        "This ETF probably receives the index's result through a contract (a “swap”): it may hold "
        "other shares, but the index is what moves its price."
    ),
    "Ce que tu possèdes vraiment (estimation)": "What you really own (estimate)",
    "Iris ouvre tes fonds et additionne chaque société.": (
        "Iris opens your funds and adds up each company."
    ),
    "Les {n} plus grosses pèsent {share} de ton argent.": (
        "The {n} largest make up {share} of your money."
    ),
    "{share} en direct": "{share} directly",
    "à travers un fonds": "through one fund",
    "à travers {n} fonds": "through {n} funds",
    " et ": " and ",
    "Tes fonds se ressemblent-ils ?": "Are your funds alike?",
    "{first} et {second} suivent le même indice.": "{first} and {second} track the same index.",
    "{first} et {second} : au moins {share} en commun.": (
        "{first} and {second}: at least {share} in common."
    ),
    "Quand deux fonds sont presque identiques, avoir les deux n'étale pas plus ton risque.": (
        "When two funds are almost identical, holding both doesn't spread your risk any further."
    ),
    "D'après des fonds américains qui suivent les mêmes indices que les tiens, ou des indices "
    "voisins. Le détail et la date sont dans la fiche de chaque fonds.": (
        "Based on US funds that track the same indexes as yours, or close ones. The details and "
        "the date are on each fund's page."
    ),
    "Contenu inconnu, donc non compté : {names}. Soit {share} de ton argent.": (
        "Contents unknown, so not counted: {names}. That is {share} of your money."
    ),
    "Autres monnaies": "Other currencies",
    "Couronne danoise": "Danish krone",
    "Couronne suédoise": "Swedish krona",
    "Dollar de Hong Kong": "Hong Kong dollar",
    "Dollar de Singapour": "Singapore dollar",
    "Dollar taïwanais": "Taiwan dollar",
    "Won sud-coréen": "South Korean won",
    "D'après le pays de chaque société. Pour un fonds, d'après son contenu si Iris connaît son "
    "indice, sinon d'après son nom.": (
        "Based on each company's country. For a fund, based on what it holds if Iris knows its "
        "index, otherwise on its name."
    ),
    "D'après le nom du fonds : Iris ne connaît pas son contenu.": (
        "Based on the fund's name: Iris doesn't know what it holds."
    ),
    "Sa liste exacte, sa taille et l'écart avec son indice : aucune source gratuite ne permet "
    "de les montrer ici. Ils sont sur le site de la société qui gère le fonds.": (
        "Its exact list, its size and the gap with its index: no free source allows showing them "
        "here. They are on the website of the company that runs the fund."
    ),
    "Ce qu'il contient : Iris ouvre seulement les fonds qui suivent un grand indice, sans "
    "filtre ni sélection. Sa liste, sa taille et l'écart avec son indice sont sur le site de la "
    "société qui gère le fonds.": (
        "What it holds: Iris only opens funds that track a major index, with no filter or "
        "selection. Its list, its size and the gap with its index are on the website of the "
        "company that runs the fund."
    ),
    "{first} et {second} : autour de {share} en commun.": (
        "{first} and {second}: around {share} in common."
    ),
    "Calculé par Iris avec les derniers comptes publiés, sur {share} du fonds.": (
        "Worked out by Iris from the latest published accounts, on {share} of the fund."
    ),
    "Ce que coûtent ses sociétés": "What its companies cost",
    "Ensemble, les sociétés du {index} valent {n} fois leurs bénéfices d'un an : c'est le "
    "nombre d'années de bénéfices actuels contenues dans leur prix.": (
        "Together, the companies in the {index} are worth {n} times one year of their profits: "
        "that is how many years of current profit their price contains."
    ),
    "Pour comparer : {others}.": "To compare: {others}.",
    "Un chiffre plus haut veut dire que les acheteurs attendent plus de croissance, pas que "
    "c'est trop cher. Un chiffre bas n'est pas forcément une bonne affaire.": (
        "A higher figure means buyers expect more growth, not that it is too expensive. A low "
        "figure is not necessarily a good deal."
    ),
    "{index} : Iris en connaît {n} autres.": "{index}: Iris knows {n} others.",
    "{index} : Iris en connaît un autre.": "{index}: Iris knows one other.",
    "Les ETF du même indice": "ETFs on the same index",
    "Écart par an": "Gap per year",
    "échangé sur {n} marchés": "traded on {n} venues",
    "annule les mouvements du dollar": "cancels out the dollar's moves",
    "Les plus échangés d'abord : ce n'est pas un classement. L'écart est mesuré sur un an de "
    "cours, par rapport au milieu de ceux qui gardent leurs dividendes. Il vient surtout des "
    "frais, et l'erreur possible est entre parenthèses. Pour ceux qui versent leurs dividendes, "
    "les cours seuls ne le disent pas.": (
        "The most widely traded come first: this is not a ranking. The gap is measured over one "
        "year of prices, against the middle of those that keep their dividends. It mostly comes "
        "from fees, and the possible error is in brackets. For those that pay out their "
        "dividends, prices alone cannot tell."
    ),
    "Attention : celui-ci annule les mouvements du dollar, et son nom ne le dit pas clairement. "
    "Iris l'a vu dans ses cours : il ne suit pas les autres.": (
        "Careful: this one cancels out the dollar's moves, and its name does not clearly say so. "
        "Iris saw it in its prices: it does not follow the others."
    ),
    "Iris n'a pas assez de cours pour comparer celui-ci aux autres.": (
        "Iris does not have enough prices to compare this one with the others."
    ),
    "Celui-ci verse ses dividendes : ses cours seuls ne disent pas s'il suit bien son indice.": (
        "This one pays out its dividends: its prices alone do not tell whether it follows its "
        "index well."
    ),
    "Celui-ci a fait comme les autres : l'écart mesuré sur un an est trop petit pour être sûr.": (
        "This one did the same as the others: the gap measured over a year is too small to be "
        "certain."
    ),
    "Celui-ci fait {gap} de plus par an que le milieu des autres, à {margin} près.": (
        "This one does {gap} more per year than the middle of the others, give or take {margin}."
    ),
    "Celui-ci fait {gap} de moins par an que le milieu des autres, à {margin} près.": (
        "This one does {gap} less per year than the middle of the others, give or take {margin}."
    ),
    "C'est trop pour des frais : il verse peut-être ses dividendes, ou annule les mouvements "
    "d'une monnaie. Vérifie dans son document d'informations clés.": (
        "That is too much for fees: it may pay out its dividends, or cancel out a currency's "
        "moves. Check its key information document."
    ),
    "Son nom ne le dit pas : Iris l'a vu dans ses cours.": (
        "Its name does not say so: Iris saw it in its prices."
    ),
    "C'est un indice voisin de celui de cet ETF, {index}.": (
        "It is close to the index of this ETF, {index}."
    ),
    "Ces produits gardent le métal dans un coffre : ils suivent son prix, moins leurs frais. Il "
    "n'y a pas de contrat à renouveler.": (
        "These products keep the metal in a vault: they follow its price, minus their fees. There "
        "is no contract to renew."
    ),
    "Un contrat à terme a une date de fin. Presque chaque mois, le produit vend celui qui finit "
    "et achète le suivant. Si le suivant coûte plus cher, il en achète un peu moins à chaque "
    "fois : il perd, même quand le prix ne bouge pas.": (
        "A futures contract has an end date. Almost every month, the product sells the one that "
        "ends and buys the next. If the next one costs more, it buys a little less each time: it "
        "loses money, even when the price does not move."
    ),
    "Acheter les sociétés qui en vendent, c'est autre chose : leur action dépend aussi de leurs "
    "coûts, de leurs dettes et de toute la bourse.": (
        "Buying the companies that sell it is another matter: their shares also depend on their "
        "costs, their debts and the whole stock market."
    ),
    "Voir le sujet « {topic} ».": "See the topic “{topic}”.",
    "Résultat du produit après un an": "The product's result after one year",
    "l'argent qui attend, placé à {rate} par an comme un prêt de trois mois à l'État": (
        "the money on hold, invested at {rate} per year like a three-month loan to the government"
    ),
    "Cas imaginés et calculés par Iris, pas une prévision.": (
        "Made-up cases worked out by Iris, not a forecast."
    ),
    "Compté : {parts}.": "Counted: {parts}.",
    "Iris n'a pas le vrai écart du jour : aucune source gratuite ne permet de redonner les prix "
    "à terme.": (
        "Iris does not have today's real gap: no free source allows futures prices to be passed on."
    ),
    "Prix stable": "Price unchanged",
    "Prix {change}": "Price {change}",
    "Le contrat suivant coûte autant": "The next contract costs the same",
    "Le contrat suivant coûte {share} de plus, chaque mois": (
        "The next contract costs {share} more, every month"
    ),
    "Le contrat suivant coûte {share} de moins, chaque mois": (
        "The next contract costs {share} less, every month"
    ),
    "Ce que tu achètes vraiment": "What you are really buying",
    "Iris marche sans aucun plug-in. Ceux que tu ajoutes restent éteints tant que tu ne les "
    "allumes pas, ne lancent aucun programme, et ne voient jamais tes montants ni tes quantités.": (
        "Iris works without any plug-in. The ones you add stay off until you turn them on, never "
        "run a program, and never see your amounts or quantities."
    ),
    "Quand tu lui poseras une question, Claude pourra lire les fiches d'Iris. Ce qu'il lit part "
    "chez Anthropic, avec ton compte Claude. Ton portefeuille n'en fait pas partie. Claude te "
    "demandera de confirmer l'installation.": (
        "When you ask Claude something, it will be able to read Iris's company sheets. What it "
        "reads goes to Anthropic, under your Claude account. Your portfolio is not included. "
        "Claude will ask you to confirm the installation."
    ),
    "La part de chaque titre, tes devises et ton risque partiront chez Anthropic quand tu "
    "poseras une question sur ton portefeuille. Tes montants et tes quantités restent sur ce PC.": (
        "The share of each holding, your currencies and your risk will go to Anthropic when you "
        "ask about your portfolio. Your amounts and quantities stay on this computer."
    ),
    "Lire la répartition de ton portefeuille": "Read how your portfolio is split",
    "Accès coupé : Claude ne peut plus rien lire dans Iris. Pour finir, retire l'extension « "
    "Iris » dans les réglages de Claude.": (
        "Access removed: Claude can no longer read anything in Iris. To finish, remove the “Iris” "
        "extension in Claude's settings."
    ),
    "Quand tu cliqueras sur « Appliquer » sous une fiche, le texte de cette méthode et la fiche "
    "publique de la société partiront à l'IA d'Iris (Groq). Ton portefeuille n'est jamais "
    "envoyé. Iris n'a pas vérifié cette méthode.": (
        "When you click “Apply” under a company sheet, the text of this method and the company's "
        "public sheet will go to Iris's AI (Groq). Your portfolio is never sent. Iris has not "
        "checked this method."
    ),
    "Iris n'a aucun lien avec ces sites et n'en a pas besoin. Leur prix et leurs conditions ne "
    "dépendent que d'eux.": (
        "Iris has no link with these sites and does not need them. Their prices and terms are "
        "theirs alone."
    ),
    "Allume seulement ce que tu veux pouvoir lui demander.": (
        "Turn on only what you want to be able to ask it."
    ),
    "Relier Iris à Claude": "Link Iris to Claude",
    "Claude Desktop peut lire les fiches d'Iris, avec la source de chaque chiffre, et t'en "
    "faire un rapport. Tu utilises ton propre compte Claude : Iris n'y a pas accès.": (
        "Claude Desktop can read Iris's company sheets, with the source of every figure, and "
        "write you a report. You use your own Claude account: Iris has no access to it."
    ),
    "Cette copie d'Iris ne peut pas être reliée à une autre app.": (
        "This copy of Iris cannot be linked to another app."
    ),
    "Relier": "Link",
    "Réglages copiés. Colle-les dans les réglages « MCP » de l'autre app : elle lira les mêmes "
    "choses que Claude, avec les mêmes accords.": (
        "Settings copied. Paste them into the “MCP” settings of the other app: it will read the "
        "same things as Claude, under the same permissions."
    ),
    "Méthodes d'analyse": "Analysis methods",
    "Son auteur ne dit pas sous quelle licence.": "Its author does not state a licence.",
    "Ajouter une méthode": "Add a method",
    "Méthodes (*.md *.txt)": "Methods (*.md *.txt)",
    "Tes sources de données": "Your data sources",
    "Si tu as un compte chez un fournisseur de données, Iris peut lui poser une question sur "
    "une société. Son site donne une adresse « MCP » et une clé. Ta clé reste dans le coffre de "
    "ton système, et n'est envoyée qu'à lui.": (
        "If you have an account with a data provider, Iris can ask it about a company. Its site "
        "gives you an “MCP” address and a key. Your key stays in your system's vault and is sent "
        "only to that provider."
    ),
    "Adresse, comme https://…/mcp": "Address, such as https://…/mcp",
    "Adresse de la source": "Source address",
    "Ta clé": "Your key",
    "Débrancher": "Disconnect",
    "Lire les fiches des sociétés": "Read company sheets",
    "Les comptes publiés, les cours et leurs sources. Rien sur toi.": (
        "Published accounts, prices and their sources. Nothing about you."
    ),
    "En pourcentages seulement : ni montant, ni quantité, ni prix payé.": (
        "In percentages only: no amount, quantity or price paid."
    ),
    "Relier à Claude": "Link to Claude",
    "Iris n'a pas pu écrire le fichier d'installation.": (
        "Iris could not write the installation file."
    ),
    "Autoriser « {name} »": "Allow “{name}”",
    "Connexion…": "Connecting…",
    "Brancher": "Connect",
    "Installer dans Claude": "Install in Claude",
    "Copier pour une autre app": "Copy for another app",
    "Claude s'ouvre et te demande de confirmer. Si rien ne s'ouvre, installe ce fichier depuis "
    "Claude Desktop : Réglages, Extensions, Paramètres avancés, Installer une extension.\n{path}": (
        "Claude opens and asks you to confirm. If nothing opens, install this file from Claude "
        "Desktop: Settings, Extensions, Advanced settings, Install Extension.\n{path}"
    ),
    "Autoriser": "Allow",
    "Celles publiées par Anthropic, sous licence libre": (
        "Those published by Anthropic, under a free licence"
    ),
    "Licence : {name}": "Licence: {name}",
    "Ce qui suit n'est pas écrit par Iris.": "What follows is not written by Iris.",
    "Le site ne reçoit que ta clé et ce qui est écrit dans la case.": (
        "The site receives only your key and what is written in the box."
    ),
    "Lire sa fiche avec une méthode": "Read its sheet with a method",
    "Demander à une de tes sources": "Ask one of your sources",
    "Demander": "Ask",
    "Tes plug-ins": "Your plug-ins",
    "Écrit par une IA d'après la fiche d'Iris, avec la méthode « {name} ». Chaque chiffre a été "
    "retrouvé dans la fiche, mais le raisonnement peut être faux : compare-le à ce qui est "
    "au-dessus.": (
        "Written by an AI from Iris's sheet, with the “{name}” method. Every figure was found in "
        "the sheet, but the reasoning may be wrong: compare it with what is above."
    ),
    "{tool} : « {sent} » envoyé à {source}.": "{tool}: “{sent}” sent to {source}.",
    "La méthode demande aussi, et la fiche ne dit pas : {list}.": (
        "The method also asks for, and the sheet does not say: {list}."
    ),
    "Phrases retirées par Iris : {n}. Elles donnaient un chiffre absent de la fiche, un conseil "
    "ou un lien.": (
        "Sentences removed by Iris: {n}. They gave a figure that is not in the sheet, a "
        "recommendation or a link."
    ),
    "Demander « {name} »": "Ask “{name}”",
    "Appliquer « {name} »": "Apply “{name}”",
    "L'IA lit la fiche…": "The AI is reading the sheet…",
    "Le site prépare sa réponse…": "The site is preparing its answer…",
    "Réponse de {source}, telle quelle. Iris ne l'a pas vérifiée et ne s'en sert dans aucun "
    "calcul.": (
        "Answer from {source}, as is. Iris has not checked it and uses it in no calculation."
    ),
    "Plug-ins": "Plug-ins",
    "Relier Claude, ajouter une méthode ou une source de données": (
        "Link Claude, add a method or a data source"
    ),
    "Santé et prix, en une phrase": "Health and price, in one sentence",
    "Inconnu : {names}.": "Unknown: {names}.",
    "son habitude": "its usual level",
    "ses semblables": "its peers",
    "Iris connaît le contenu de {share} de l'argent.": (
        "Iris knows what {share} of the money is invested in."
    ),
    "Iris ne transmet ni quantité, ni montant, ni prix payé.": (
        "Iris passes on no quantity, amount or price paid."
    ),
    "Répartition du portefeuille": "How the portfolio is split",
    "Régions": "Regions",
    "À travers tes fonds": "Through your funds",
    "Risque": "Risk",
    "Trop peu de recul pour le mesurer.": "Too little history to measure it.",
    "pas de cours": "no price",
    "Mesuré sur {n} semaines, pour {share} de l'argent.": (
        "Measured over {n} weeks, for {share} of the money."
    ),
    "Ampleur habituelle des mouvements sur un an : {share}.": (
        "Usual size of moves over a year: {share}."
    ),
    "Perte dépassée une semaine sur vingt : {share}.": "Loss exceeded one week in twenty: {share}.",
    "Quand un fonds Monde bouge de 1 %, il bouge de {n} %.": (
        "When a World fund moves by 1%, it moves by {n}%."
    ),
    "Nombre de paris vraiment différents : {n}.": "Number of truly different bets: {n}.",
    "Code ISIN du titre, donné par « search_securities ».": (
        "ISIN code of the security, given by “search_securities”."
    ),
    "Rien ne correspond exactement. Titres dont le nom ressemble :": (
        "No exact match. Securities with a similar name:"
    ),
    "Aucun titre trouvé.": "No security found.",
    "Chercher une action ou un ETF": "Search for a share or an ETF",
    "Trouve un titre par son nom ou son code ISIN, et dit si Iris a les comptes de la société.": (
        "Finds a security by its name or ISIN code, and says whether Iris has the company's "
        "accounts."
    ),
    "Lire la fiche d'une société": "Read a company's sheet",
    "Comptes publiés, indicateurs comparés au passé et aux semblables, points à vérifier, vie "
    "en bourse, ce qu'en font ses dirigeants et les grands fonds, limites et sources.": (
        "Published accounts, metrics compared with the past and with peers, points to check, life "
        "on the stock market, what its insiders and big funds are doing, limits and sources."
    ),
    "Voir d'où vient un chiffre": "See where a figure comes from",
    "Pour un indicateur de la fiche : sa formule, les montants publiés qui le composent, et le "
    "rapport officiel de chacun.": (
        "For a metric of the sheet: its formula, the published amounts it is made of, and the "
        "official report of each."
    ),
    "Lire la répartition du portefeuille": "Read how the portfolio is split",
    "Part de chaque titre, monnaies, régions et risque du portefeuille de la personne, en "
    "pourcentages. Demande un accord à part, donné dans Iris.": (
        "Share of each holding, currencies, regions and risk of the person's portfolio, in "
        "percentages. Needs a separate permission, given in Iris."
    ),
    "nom": "name",
    "nature": "kind",
    "comptes": "accounts",
    "oui": "yes",
    "non": "no",
    "La personne n'a rien entré dans son portefeuille.": (
        "The person has not entered anything in their portfolio."
    ),
    "Nom ou code ISIN.": "Name or ISIN code.",
    "Nom de l'indicateur, tel que la fiche l'écrit.": (
        "Name of the metric, as written in the sheet."
    ),
    "Iris n'arrive pas à ouvrir le portefeuille.": "Iris cannot open the portfolio.",
    "Indicateur inconnu. Ceux de cette fiche : {names}": (
        "Unknown metric. Those of this sheet: {names}"
    ),
    "Son code en bourse, comme « AAPL »": "Its ticker, such as “AAPL”",
    "Son code ISIN": "Its ISIN code",
    "Son nom": "Its name",
    "Cette adresse ne convient pas. Elle commence par « https:// », et la clé va dans son "
    "propre champ, jamais dans l'adresse.": (
        "This address will not do. It starts with “https://”, and the key goes in its own field, "
        "never in the address."
    ),
    "Ce site ne répond pas. Vérifie l'adresse et ta connexion.": (
        "This site does not answer. Check the address and your connection."
    ),
    "Ce site refuse ta clé, ou ton abonnement ne donne pas droit à cette demande.": (
        "This site refuses your key, or your plan does not cover this request."
    ),
    "La limite de ton compte chez cette source est atteinte. Réessaie plus tard.": (
        "Your account with this source has reached its limit. Try again later."
    ),
    "Iris n'arrive pas à lire la réponse de ce site.": "Iris cannot read this site's answer.",
    "Ce site n'a aucun outil qu'Iris puisse employer : il en faut un qui se contente de lire, "
    "et à qui il suffit de nommer une société.": (
        "This site has no tool Iris can use: it needs one that only reads, and only needs the "
        "name of a company."
    ),
    "Dix sources au plus. Débranches-en une d'abord.": "Ten sources at most. Disconnect one first.",
    "Iris n'a pas pu enregistrer cette source sur ce PC.": (
        "Iris could not save this source on this computer."
    ),
    "Ce fichier ne se lit pas. Choisis un fichier texte, souvent « SKILL.md ».": (
        "This file cannot be read. Choose a text file, often “SKILL.md”."
    ),
    "Ce fichier ne contient pas de consignes.": "This file contains no instructions.",
    "Cette méthode est trop longue pour l'IA d'Iris : 14 000 caractères au plus.": (
        "This method is too long for Iris's AI: 14,000 characters at most."
    ),
    "Tu as déjà cette méthode.": "You already have this method.",
    "Trente méthodes au plus. Retires-en une d'abord.": "Thirty methods at most. Remove one first.",
    "Iris n'a pas pu enregistrer cette méthode sur ce PC.": (
        "Iris could not save this method on this computer."
    ),
    "Iris donne des faits vérifiés sur des sociétés et des ETF : comptes publiés, cours, "
    "risque. Cherche d'abord le titre, puis lis sa fiche. Chaque chiffre cité doit venir d'Iris "
    "ou porter sa propre source. Si un chiffre manque, dis-le, ne l'invente pas. Iris n'est pas "
    "un conseiller financier : ne dis ni d'acheter, ni de vendre.": (
        "Iris gives verified facts about companies and ETFs: published accounts, prices, risk. "
        "Search for the security first, then read its sheet. Every figure quoted must come from "
        "Iris or carry its own source. If a figure is missing, say so, do not make it up. Iris is "
        "not a financial adviser: do not say to buy or to sell."
    ),
    "La personne n'a pas autorisé cet accès, ou l'a retiré. Elle peut le donner dans Iris : "
    "Portfolio, puis le bouton « Plug-ins ».": (
        "The person has not allowed this access, or has removed it. They can grant it in Iris: "
        "Portfolio, then the “Plug-ins” button."
    ),
    "Iris n'a pas les comptes de ce titre. Utilise « search_securities » pour trouver un titre "
    "dont « comptes » vaut oui.": (
        "Iris does not have the accounts of this security. Use “search_securities” to find one "
        "whose “accounts” says yes."
    ),
    "Les données ne sont pas encore sur ce PC, et Iris n'arrive pas à les télécharger.": (
        "The data is not on this PC yet, and Iris cannot download it."
    ),
    "Les comptes de cette société ne se lisent pas.": "This company's accounts cannot be read.",
    "Aucun exercice complet n'est publié : Iris n'a pas de fiche.": (
        "No full financial year has been published: Iris has no sheet."
    ),
    "Fiches de sociétés vérifiées par Iris, avec la source de chaque chiffre.": (
        "Company sheets verified by Iris, with the source of every figure."
    ),
    "Claude peut chercher une action ou un ETF, lire la fiche d'une société calculée sur ton "
    "PC, et voir d'où vient chaque chiffre. Tout est en lecture seule. La répartition de ton "
    "portefeuille n'est lisible, en pourcentages, que si tu l'acceptes dans Iris. Tu peux "
    "couper l'accès dans Iris à tout moment.": (
        "Claude can search for a share or an ETF, read a company's sheet computed on your "
        "computer, and see where each figure comes from. Everything is read-only. How your "
        "portfolio is split can be read, in percentages, only if you allow it in Iris. You can "
        "remove access in Iris at any time."
    ),
    "Ce paquet ne contient aucun programme. Claude lance celui d'Iris, déjà installé sur ce PC "
    ":\n{program}\n": (
        "This package contains no program. Claude runs the one from Iris, already installed on "
        "this computer:\n{program}\n"
    ),
    "Son rapport annuel, ouvert par toi": "Its annual report, opened by you",
    "Ouvrir ses comptes": "Open its accounts",
    "Exercices lus : {years}.": "Financial years read: {years}.",
    "Un rapport plus récent met la fiche à jour. Celui de l'année d'avant lui ajoute une année.": (
        "A newer report updates the sheet. The one from the year before adds a year to it."
    ),
    "Iris n'a pas les comptes de cette société : aucune source gratuite ne lui permet de les "
    "partager. Mais une société cotée en Europe doit publier son rapport annuel dans un fichier "
    "que les programmes savent lire.": (
        "Iris does not have this company's accounts: no free source lets it share them. But a "
        "company listed in Europe must publish its annual report in a file that programs can read."
    ),
    "Sur son site, cherche « ESEF » ou « XHTML » près du rapport annuel, télécharge le fichier "
    "(.zip, .xbri ou .xhtml), puis ouvre-le ici. Il reste sur ce PC.": (
        "On its website, look for “ESEF” or “XHTML” next to the annual report, download the file "
        "(.zip, .xbri or .xhtml), then open it here. It stays on this PC."
    ),
    "Ouvrir son rapport annuel": "Open its annual report",
    "Ouvrir un autre rapport": "Open another report",
    "C'est la bonne société : le garder": "It is the right company: keep it",
    "Rapports officiels (*.zip *.xbri *.xhtml *.html)": (
        "Official reports (*.zip *.xbri *.xhtml *.html)"
    ),
    "Iris lit le rapport…": "Iris is reading the report…",
    "Iris n'a pas trouvé de comptes dans ce fichier. Il lui faut le fichier officiel, souvent un "
    ".zip, pas le PDF ni un aperçu.": (
        "Iris found no accounts in this file. It needs the official file, often a .zip, not the "
        "PDF nor a preview."
    ),
    "Les chiffres de ce fichier se contredisent : Iris préfère ne pas s'en servir.": (
        "The figures in this file contradict each other: Iris prefers not to use them."
    ),
    "Le numéro officiel écrit dans ce fichier n'est pas celui de cette société. C'est peut-être "
    "le rapport d'une autre, ou celui d'une filiale. Il arrive aussi qu'une société se trompe "
    "de numéro : regarde le nom sur la première page.": (
        "The official number written in this file is not this company's. It may be the report of "
        "another company, or of a subsidiary. Companies also sometimes write the wrong number: "
        "check the name on the first page."
    ),
    "Iris n'a pas pu enregistrer ces comptes sur ce PC.": (
        "Iris could not save these accounts on this PC."
    ),
    "Exercice terminé le {end}, lu dans le rapport que tu as ouvert.": (
        "Financial year ended {end}, read in the report you opened."
    ),
    "Le numéro officiel écrit dedans est bien celui de cette société.": (
        "The official number written in it is indeed this company's."
    ),
    "Iris n'a pas pu vérifier que c'est bien celui de cette société.": (
        "Iris could not check that it is this company's."
    ),
    "un fichier ouvert sur ce PC.": "a file opened on this PC.",
    "Un rapport plus récent est déjà sorti : tant que tu ne l'as pas ouvert, Iris ne compare "
    "pas le cours à ces comptes.": (
        "A more recent report is already out: until you open it, Iris does not compare the price "
        "with these accounts."
    ),
    "comptes trop anciens": "accounts too old",
    "Iris n'a pas pu l'enregistrer : le coffre à mots de passe de ce PC ne répond pas.": (
        "Iris could not save it: this PC's password vault is not answering."
    ),
    "Pourquoi tu as {name}": "Why you hold {name}",
    "Une phrase suffit. Écrite maintenant, elle te dira plus tard si ta raison tenait, sans que "
    "ta mémoire l'arrange. Elle est chiffrée sur ce PC : aucune IA ne la lit.": (
        "One sentence is enough. Written now, it will tell you later whether your reason held, "
        "without your memory tidying it up. It is encrypted on this PC: no AI reads it."
    ),
    "Pourquoi je l'ai": "Why I hold it",
    "Exemple : ses ventes grandissent plus vite que celles de ses concurrents.": (
        "Example: its sales grow faster than its competitors'."
    ),
    "Ce qui me ferait changer d'avis": "What would change my mind",
    "Exemple : si ses ventes ralentissent deux trimestres de suite.": (
        "Example: if its sales slow down two quarters in a row."
    ),
    "Pourquoi tu les as": "Why you hold them",
    "Écris ta raison, et ce qui te ferait changer d'avis. Iris te montrera ce qui s'est passé "
    "depuis, sans dire si tu avais raison.": (
        "Write your reason, and what would change your mind. Iris will show you what has happened "
        "since, without saying whether you were right."
    ),
    "Écrire pourquoi": "Write why",
    "Ta raison de l'avoir": "Your reason for holding it",
    "Ce jour-là": "On that day",
    "Iris ne dit pas si ta raison tient encore : ces chiffres sont là pour t'aider.": (
        "Iris does not say whether your reason still holds: these figures are there to help you."
    ),
    "« {text} »": "“{text}”",
    "Ce qui te ferait changer d'avis : « {text} »": "What would change your mind: “{text}”",
    "Relue pour la dernière fois le {day}. Est-ce toujours vrai ?": (
        "Last reread on {day}. Is it still true?"
    ),
    "Écrit le {day}.": "Written on {day}.",
    "Trop tôt, ou pas de cours, pour dire ce que le titre a fait.": (
        "Too early, or no price, to say what it has done."
    ),
    "Depuis, son cours : {own}.": "Since then, its price: {own}.",
    "Toujours vrai": "Still true",
    "Retient que tu l'as relue aujourd'hui": "Records that you reread it today",
    "Iris ne connaît pas les comptes publiés à cette date.": (
        "Iris does not know the accounts published at that date."
    ),
    "Aucun nouveau compte n'est sorti depuis.": "No new accounts have come out since.",
    "Comptes connus ce jour-là : douze mois jusqu'au {then}. Aujourd'hui : {now}.": (
        "Accounts known on that day: twelve months to {then}. Today: {now}."
    ),
    "Effacer": "Erase",
    "Voir les {n} titres": "See all {n} securities",
    "Ce que font ses dirigeants": "What its insiders are doing",
    "Du {start} au {end}, d'après leurs déclarations :": (
        "From {start} to {end}, according to their filings:"
    ),
    "Un dirigeant ou administrateur a acheté des actions, pour {value}.": (
        "One officer or director bought shares, for {value}."
    ),
    "{n} dirigeants ou administrateurs ont acheté des actions, pour {value}.": (
        "{n} officers or directors bought shares, for {value}."
    ),
    "Aucun dirigeant ni administrateur n'a acheté d'actions.": (
        "No officer or director bought shares."
    ),
    "Un dirigeant ou administrateur en a vendu, pour {value}.": (
        "One officer or director sold some, for {value}."
    ),
    "{n} dirigeants ou administrateurs en ont vendu, pour {value}.": (
        "{n} officers or directors sold some, for {value}."
    ),
    "Aucun n'en a vendu.": "None of them sold any.",
    "Part prévue à l'avance par un calendrier : {share}.": (
        "Share planned in advance on a schedule: {share}."
    ),
    "Un dirigeant vend pour bien des raisons : payer un impôt, acheter une maison, ne pas "
    "tout garder au même endroit.": (
        "An insider sells for many reasons: paying a tax, buying a house, not keeping "
        "everything in one place."
    ),
    "Un achat en dit un peu plus qu'une vente, sans rien garantir. Iris ne compte ni les "
    "actions reçues comme salaire, ni les opérations de moins de 10 000 dollars. Un "
    "administrateur déclare aussi celles d'un fonds qu'il représente.": (
        "A purchase says a little more than a sale, without guaranteeing anything. Iris counts "
        "neither shares received as pay nor trades under 10,000 dollars. A director also "
        "reports those of a fund they represent."
    ),
    "Voir leurs déclarations": "See their filings",
    "Ce que font les grands fonds": "What big funds are doing",
    "Au {day}, {n} grands gérants de fonds déclaraient en détenir, pour {value} en tout. Les "
    "plus gros : {names}.": (
        "On {day}, {n} big fund managers reported holding some, worth {value} in all. The "
        "largest: {names}."
    ),
    "L'action a été divisée, a changé de forme ou est arrivée en bourse pendant ce trimestre : "
    "Iris ne compare pas avec le précédent.": (
        "The share was split, changed form or joined the stock market during that quarter: Iris "
        "makes no comparison with the previous one."
    ),
    "En trois mois, {more} en ont pris davantage et {fewer} ont réduit leur part. Nombre "
    "d'actions qu'ils détiennent ensemble : {change}.": (
        "In three months, {more} added to their holding and {fewer} cut theirs. Number of shares "
        "they hold together: {change}."
    ),
    "Un gérant donne sa liste jusqu'à 45 jours après la fin du trimestre : tout a pu changer "
    "depuis.": (
        "A manager files its list up to 45 days after the quarter ends: everything may have "
        "changed since."
    ),
    "Beaucoup suivent un indice et achètent sans juger la société. N'y sont ni les paris à "
    "la baisse, ni la plupart des fonds européens.": (
        "Many follow an index and buy without judging the company. Neither bets on a fall nor "
        "most European funds are included."
    ),
    "Voir les listes officielles": "See the official lists",
    "Voir le cours en direct": "See the live price",
    "Ouvre dans ton navigateur la page de la bourse Tradegate, à Berlin : en euros, en anglais. "
    "Elle verra quel titre tu regardes.": (
        "Opens the page of the Tradegate stock exchange, in Berlin, in your browser: in euros, in "
        "English. It will see which security you are looking at."
    ),
    "Ce calcul suppose des semaines qui ne dépendent pas l'une de l'autre. Avec une crise au "
    "milieu, la vraie fourchette est plus large.": (
        "This assumes weeks that do not depend on each other. With a crisis in the middle, the "
        "true range is wider."
    ),
    "Un texte qui dit comment lire une société. L'IA d'Iris l'applique à la fiche. Iris retire "
    "les phrases où il reconnaît un chiffre absent de la fiche, un conseil ou un lien, mais ce "
    "contrôle ne voit pas tout.": (
        "A text that says how to read a company. Iris's AI applies it to the sheet. Iris removes "
        "the sentences where it recognises a figure missing from the sheet, advice or a link, but "
        "this check does not catch everything."
    ),
    "trésorerie et placements réunis": "cash and investments together",
    "actions d'autres sociétés": "shares of other companies",
    "Trésorerie + placements à court terme, s'ils sont publiés ; sinon trésorerie et placements "
    "réunis.": (
        "Cash + short-term investments, when they are published; otherwise cash and investments "
        "together."
    ),
    "Elle détient aussi des actions d'autres sociétés, qui ne sont pas comptées ici : elle a "
    "peut-être plus d'argent disponible, donc moins de dette nette.": (
        "It also holds shares of other companies, which are not counted here: it may have more "
        "cash available, and so less net debt."
    ),
    "Le relevé montre une date ou un prix de vente : tu as peut-être déjà revendu ce titre.": (
        "The statement shows a sale date or price: you may already have sold this security."
    ),
    "Le relevé ne dit pas clairement si un ordre a été exécuté en entier : vérifie la quantité.": (
        "The statement does not clearly say whether an order was fully executed: check quantity."
    ),
    "Ce titre est dans plusieurs tableaux du relevé : vérifie qu'il n'est pas compté deux fois.": (
        "This security appears in several tables of the statement: check that it is not counted "
        "twice."
    ),
    "Iris n'arrive pas à ouvrir ce que tu avais écrit : un autre programme tient le fichier, ou "
    "sa clé manque. Si tu écris une nouvelle raison et qu'il ne s'ouvre toujours pas, il est "
    "mis de côté, pas effacé.": (
        "Iris cannot open what you had written: another program is holding the file, or its key "
        "is missing. If you write a new reason and it still does not open, it is set aside, not "
        "deleted."
    ),
    "Il est chiffré, et sa clé est rangée dans le coffre à mots de passe de ce PC. Ce coffre ne "
    "répond pas, la clé n'y est plus, ou un autre programme tient le fichier. Réessaie, puis "
    "redémarre ton ordinateur : rien n'a été effacé.": (
        "It is encrypted, and its key is kept in this PC's password vault. The vault does not "
        "answer, the key is no longer there, or another program is holding the file. Try again, "
        "then restart your computer: nothing has been deleted."
    ),
    "Ce que tu avais écrit sur ce titre sera effacé aussi. Pour changer un nombre ou une date, "
    "choisis plutôt « Corriger ».": (
        "What you had written about this security will be deleted too. To change a number or a "
        "date, choose “Edit” instead."
    ),
    "Toutes les quatre heures, Iris demande à GitHub ses fichiers communs, les mêmes pour tout "
    "le monde. GitHub voit l'adresse Internet de ton PC. Ton portefeuille et tes recherches ne "
    "partent jamais. Ouvrir la fiche d'une société américaine demande les comptes de tout son "
    "métier : GitHub peut voir ce métier, jamais la société. L'éteindre met le module en pause.": (
        "Every four hours, Iris asks GitHub for its shared files, the same for everyone. GitHub "
        "sees your PC's Internet address. Your portfolio and your searches never leave. Opening "
        "the sheet of an American company asks for the accounts of its whole line of business: "
        "GitHub can see that line of business, never the company. Switching this off pauses the "
        "module."
    ),
    "Hors des États-Unis, Iris trouve des sociétés, mais presque jamais le document officiel "
    "qu'il exige pour les montrer. Il les suit seulement dans le bilan.": (
        "Outside the United States, Iris finds companies, but almost never the official document "
        "it requires before showing them. It only follows them in the track record."
    ),
    "En un an, en {currency} : {own}, contre {world} pour un fonds Monde. L'action est comptée "
    "sans ses dividendes, alors que le fonds garde les siens : c'est un peu sévère avec elle.": (
        "Over a year, in {currency}: {own}, against {world} for a World fund. The share is "
        "counted without its dividends, while the fund keeps its own: this is a little harsh on "
        "the share."
    ),
    "Depuis, son cours : {own}, contre {world} pour un fonds Monde. Le fonds garde ses "
    "dividendes, ceux de ton titre ne sont pas comptés : c'est un peu sévère avec lui.": (
        "Since then, its price: {own}, against {world} for a World fund. The fund keeps its "
        "dividends, those of your security are not counted: this is a little harsh on it."
    ),
    "Pour comparer : {cost} placés les mêmes jours dans un fonds Monde vaudraient {world}. "
    "Placés dans tes titres, ils valent {value}, sans les dividendes que tu as reçus. Le fonds, "
    "lui, garde les siens.": (
        "For comparison: {cost} put in a World fund on the same days would be worth {world}. Put "
        "in your securities, it is worth {value}, without the dividends you received. The fund "
        "keeps its own."
    ),
    "En {currency}, sans les dividendes versés par ce titre. Le fonds Monde, lui, garde les "
    "siens.": (
        "In {currency}, without the dividends this security paid out. The World fund keeps its own."
    ),
    "Franc suisse": "Swiss franc",
    "Yen": "Yen",
    "Yuan": "Yuan",
    "Roupie indienne": "Indian rupee",
    "Dollar canadien": "Canadian dollar",
    "Dollar australien": "Australian dollar",
    "Couronne norvégienne": "Norwegian krone",
    "Real brésilien": "Brazilian real",
    "Rand sud-africain": "South African rand",
    # Page « Actions et ETF ».
    "Titres dans la liste": "Securities in the list",
    "échangés en Europe, au {day}": "traded in Europe, on {day}",
    "12 signes": "12 characters",
    (
        "Unique au monde. Deux ETF peuvent avoir presque le même nom : c'est leur code qui "
        "les distingue. Compare toujours celui d'Iris avec celui de ton courtier."
    ): (
        "Unique in the world. Two ETFs can have almost the same name: their code tells them"
        " apart. Always compare the one in Iris with your broker's."
    ),
    "Acc ou Dist": "Acc or Dist",
    (
        "« Acc » : il les garde et les réinvestit tout seul. « Dist » : il te les verse. "
        "Ajoute l'un des deux à ta recherche pour ne voir que ceux-là."
    ): (
        '"Acc": it keeps them and reinvests them by itself. "Dist": it pays them out to '
        "you. Add one of the two to your search to see only those."
    ),
    "Actions et ETF": "Shares and ETFs",
    "Retrouve une action ou un ETF avec une partie de son nom, ou avec son code ISIN.": (
        "Find a share or an ETF with part of its name, or with its ISIN code."
    ),
    "Par exemple : total, msci world, FR0000120271": (
        "For example: total, msci world, FR0000120271"
    ),
    "Active-le pour chercher une action ou un ETF.": ("Turn it on to look up a share or an ETF."),
    "Iris prépare la liste…": "Iris is preparing the list…",
    "La première fois, il la télécharge : cela prend quelques secondes.": (
        "The first time, it downloads it: this takes a few seconds."
    ),
    "La liste n'est pas arrivée": "The list has not arrived",
    "Vérifie que ton ordinateur est connecté à Internet, puis réessaie.": (
        "Check that your computer is connected to the Internet, then try again."
    ),
    "Il y a une erreur dans ce code": "There is a mistake in this code",
    (
        "Un code ISIN se vérifie par un calcul, et celui-ci ne tombe pas juste. Relis chaque "
        "signe, surtout les zéros et les lettres O."
    ): (
        "An ISIN code can be checked with a calculation, and this one does not add up. Read each "
        "character again, especially zeros and letter Os."
    ),
    "Ce titre n'est pas dans la liste": "This security is not on the list",
    (
        "Le code est correct, mais Iris ne connaît que les actions et les ETF échangés en Europe : "
        "ni les fonds des banques, ni les obligations, ni les cryptomonnaies."
    ): (
        "The code is correct, but Iris only knows shares and ETFs traded in Europe: no bank funds, "
        "no bonds, no cryptocurrencies."
    ),
    "Rien trouvé": "Nothing found",
    (
        "Essaie avec moins de mots, ou avec le nom de la société plutôt que celui de sa marque. "
        "Parmi les codes courts, comme CW8 ou AAPL, Iris ne connaît que les plus courants. Le plus "
        "sûr est le code ISIN, écrit sur le relevé de ton courtier."
    ): (
        "Try fewer words, or the name of the company rather than its brand. Among short codes, "
        "such as CW8 or AAPL, Iris only knows the most common ones. The safest way is the ISIN "
        "code, written on your broker's statement."
    ),
    "Le code ISIN": "The ISIN code",
    "Les dividendes d'un ETF": "An ETF's dividends",
    "Action d'une société": "Company share",
    "Certificat qui représente une action": "Certificate that stands for a share",
    "ETF": "ETF",
    "garde ses dividendes": "keeps its dividends",
    "verse ses dividendes": "pays out its dividends",
    "dividendes à vérifier": "dividends to be checked",
    "Copier le code de {name}": "Copy the code of {name}",
    "Liste du {day} : {n} titres échangés en Europe.": (
        "List of {day}: {n} securities traded in Europe."
    ),
    "Iris n'est pas un conseiller financier : l'ordre des résultats n'est pas un conseil.": (
        "Iris is not a financial adviser: the order of the results is not advice."
    ),
    "Rien ne s'écrit exactement comme ça. Tu cherchais peut-être :": (
        "Nothing is spelled exactly like that. You may have been looking for:"
    ),
    "Les {shown} premiers sur {total}. Ajoute un mot pour préciser.": (
        "The first {shown} of {total}. Add a word to narrow it down."
    ),
    "1 titre trouvé": "1 security found",
    "{n} titres trouvés": "{n} securities found",
    (
        "Plusieurs titres portent le même nom, sans être le même titre. Compare leur code avec "
        "celui de ton courtier."
    ): (
        "Several securities share the same name without being the same one. Compare their code "
        "with your broker's."
    ),
    (
        "« À vérifier » : la liste officielle ne dit pas clairement ce que l'ETF fait de ses "
        "dividendes."
    ): (
        "“To be checked”: the official list is not clear about what the ETF does with its "
        "dividends."
    ),
    (
        "« 2x », « Leveraged », « Inverse », « Short » ou « Bear » : ces ETF multiplient les "
        "hausses et les pertes, ou parient sur la baisse. Ils sont faits pour un jour, pas pour "
        "épargner."
    ): (
        "“2x”, “Leveraged”, “Inverse”, “Short” or “Bear”: these ETFs multiply gains and losses, or "
        "bet on a fall. They are made for a single day, not for saving."
    ),
    # Onglet « Actualité » (shared/launcher/news_page.py) et liens vers la presse
    "Sujets en hausse": "Rising topics",
    "Titres lus": "Headlines read",
    "Sites lus": "Sites read",
    "du monde entier": "from around the world",
    "sites cette semaine, {since}": "sites this week, {since}",
    "sur {n} suivis": "out of {n} followed",
    "jusqu'au {day}": "up to {day}",
    (
        "Iris sépare ce que la presse rapporte, ce qu'on peut en supposer, et ce que les "
        "prix ont vraiment fait."
    ): (
        "Iris keeps apart what the press reports, what can be assumed from it, and what "
        "prices really did."
    ),
    "Un sujet dont on parle n'est pas un sujet qui rapporte.": (
        "A topic people talk about is not a topic that pays."
    ),
    "Ses dividendes ne sont pas comptés. Le fonds Monde, lui, garde les siens.": (
        "Its dividends are not counted. The World fund keeps its own."
    ),
    "Plusieurs, mais protégé": "Several, but protected",
    "Robotique": "Robotics",
    (
        "Iris lit des titres de presse, mais ni les articles, ni les décisions de justice ou des "
        "autorités : la raison d'une baisse peut s'y trouver."
    ): (
        "Iris reads press headlines, but neither the articles nor the decisions of courts or "
        "regulators: the reason for a fall may be there."
    ),
    (
        "« 1 mois » va du {start} au {day}, dernier jour de cours connu. Iris ne sait pas pourquoi "
        "un prix bouge : l'onglet « Actualité » donne des pistes, pas des preuves. Un lien mesuré "
        "n'est pas une cause, et il peut se défaire. Les sujets sont les mêmes pour tous, et aucun "
        "n'est retiré quand il baisse."
    ): (
        '"1 month" runs from {start} to {day}, the last day with known prices. Iris does not know '
        'why a price moves: the "News" tab gives leads, not proof. A measured link is not a cause, '
        "and it can break. The topics are the same for everyone, and none is removed when it falls."
    ),
    "Actualité": "News",
    "Dans l'actualité": "In the news",
    "Dans la presse cette semaine": "In the press this week",
    "Chercher des articles sur {name}": "Search for articles about {name}",
    "Articles": "Articles",
    "Iris ne va plus chercher l'actualité.": "Iris no longer fetches the news.",
    "Iris va chercher l'actualité…": "Iris is fetching the news…",
    "Pas d'actualité récente": "No recent news",
    (
        "Iris n'a rien reçu ces derniers jours. Il réessaiera tout seul dans quelques heures, si "
        "ton ordinateur est connecté à Internet."
    ): (
        "Iris has received nothing these past few days. It will try again by itself in a few "
        "hours, if your computer is online."
    ),
    (
        "La source qui relève la presse est en panne. Ton ordinateur n'y est pour rien : "
        "l'actualité reviendra toute seule."
    ): (
        "The source that collects the press is down. Your computer has nothing to do with it: the "
        "news will come back by itself."
    ),
    (
        "Frais annoncés, sans le coût de l'échange avec la banque qui s'y ajoute chaque année : le "
        "total est écrit dans le document d'informations clés du produit."
    ): (
        "Announced fees, without the cost of the swap with the bank, added every year: the total "
        "is written in the product's key information document."
    ),
    "Événements en cours": "Events under way",
    "Les sujets dont on parle": "What people talk about",
    "Aucun des événements suivis ne revient dans la presse cette semaine.": (
        "None of the events followed comes up in the press this week."
    ),
    "Rien de net": "Nothing clear",
    "depuis un an au moins": "for at least a year",
    "depuis le {day}": "since {day}",
    "Ce que la presse rapporte": "What the press reports",
    "Ce qu'on peut en supposer": "What can be assumed from it",
    "Ce que les prix ont fait depuis": "What prices have done since",
    (
        "« Comme prévu » ou « À l'inverse » : le mouvement dépasse nettement ce que ce prix fait "
        "d'habitude, une fois retiré celui de toute la bourse. « Plutôt » : le hasard en fait "
        "autant une fois sur trois. Même « Comme prévu » ne prouve pas que l'événement en est la "
        "cause. Dans une autre devise, le résultat peut changer : le cours de la devise compte "
        "aussi."
    ): (
        '"As expected" or "Opposite": the move is clearly bigger than what this price usually '
        'does, once the whole market\'s move is removed. "Rather": chance alone does as much one '
        'time in three. Even "As expected" does not prove that the event is the cause. In another '
        "currency the result can change: the exchange rate counts too."
    ),
    "Plutôt comme prévu": "Rather as expected",
    "Plutôt à l'inverse": "Rather the opposite",
    "Ce qui rendrait ces suppositions fausses": "What would make these assumptions wrong",
    "Attendu": "Expected",
    "Prix": "Price",
    "Fonds Monde": "World fund",
    "hausse": "up",
    "baisse": "down",
    "pas mesurable": "not measurable",
    "Titres, sur un an": "Headlines, 1 year",
    "Prix, 1 an": "Price, 1 year",
    "{share} titres sur 1 000 ce mois-ci, contre {usual} d'habitude.": (
        "{share} headlines in 1,000 this month, against {usual} usually."
    ),
    "Aucun article à proposer cette semaine parmi les sites qu'Iris reconnaît.": (
        "No article to offer this week among the sites Iris recognises."
    ),
    "D'après {titles} titres en anglais, lus sur {sites} sites du monde entier jusqu'au "
    "{day}. Iris compte les titres et ne lit pas les articles : un titre peut se tromper. "
    "Ils sont rangés d'après leurs mots : environ un sur quinze est mal rangé. Un même titre "
    "repris par plusieurs sites n'est compté qu'une fois, sauf s'il est réécrit. La liste "
    "des événements et des suppositions est écrite d'avance, la même pour tous.": (
        "Based on {titles} headlines in English, read on {sites} sites around the world up to "
        "{day}. Iris counts headlines and does not read the articles: a headline can be wrong. "
        "They are sorted by their words: about one in fifteen is in the wrong place. The same "
        "headline carried by several sites is counted once, unless it is rewritten. The list "
        "of events and assumptions is written in advance, the same for everyone."
    ),
    "On commence à en parler": "Starting to be noticed",
    "On en parle de plus en plus": "More and more talked about",
    "Emballement": "Overheated",
    "Tout le monde en parle": "Everyone talks about it",
    "Comme d'habitude": "As usual",
    "On en parle moins": "Less talked about",
    "Encore peu de titres, mais deux fois plus que d'habitude. Cela peut retomber aussi vite.": (
        "Still few headlines, but twice as many as usual. It can fade just as fast."
    ),
    "Deux fois plus de titres que d'habitude. Cela ne dit pas si le sujet rapporte.": (
        "Twice as many headlines as usual. That does not say whether the topic pays."
    ),
    (
        "On n'en a jamais autant parlé cette année, et le prix a déjà beaucoup monté : le risque "
        "d'acheter trop cher est grand."
    ): (
        "Never so much talked about this year, and the price has already risen a lot: the risk of "
        "paying too much is high."
    ),
    (
        "Beaucoup de titres, comme d'habitude : ce que tout le monde sait est sans doute déjà dans "
        "le prix."
    ): ("Many headlines, as usual: what everyone knows is probably already in the price."),
    "Ni plus ni moins de titres que d'habitude.": "Neither more nor fewer headlines than usual.",
    "Deux fois moins de titres que d'habitude : l'attention est partie ailleurs.": (
        "Half as many headlines as usual: attention has moved elsewhere."
    ),
    "Comme prévu": "As expected",
    "À l'inverse": "Opposite",
    "Pas net": "Unclear",
    "Attaques sur la route du pétrole": "Attacks on the oil route",
    (
        "Une grande partie du pétrole et du gaz du monde passe par le détroit d'Ormuz. Si les "
        "bateaux y passent moins, il en arrive moins, et les pays qui l'achètent paient plus cher."
    ): (
        "A large part of the world's oil and gas goes through the Strait of Hormuz. If fewer ships "
        "get through, less arrives, and the countries that buy it pay more."
    ),
    "Les bateaux repassent normalement, ou d'autres pays produisent assez pour compenser.": (
        "Ships get through normally again, or other countries produce enough to make up for it."
    ),
    "Dépenses géantes dans l'intelligence artificielle": "Huge spending on artificial intelligence",
    (
        "Les géants d'Internet achètent des puces et construisent des centres de calcul, qui "
        "demandent beaucoup d'électricité et de cuivre."
    ): (
        "Internet giants buy chips and build data centres, which need a lot of electricity and "
        "copper."
    ),
    "Un de ces géants réduit ses achats, ou ces dépenses ne rapportent pas assez.": (
        "One of these giants cuts its purchases, or the spending does not bring in enough."
    ),
    "Baisse des taux d'intérêt": "Interest rate cuts",
    (
        "Emprunter coûte moins cher. Les obligations déjà émises valent plus, et les banques "
        "gagnent moins sur leurs prêts."
    ): ("Borrowing costs less. Existing bonds are worth more, and banks earn less on their loans."),
    "Les prix à la consommation repartent, et les banques centrales arrêtent de baisser.": (
        "Consumer prices pick up again, and central banks stop cutting."
    ),
    "Hausse des taux d'intérêt": "Interest rate hikes",
    (
        "Emprunter coûte plus cher. Les obligations déjà émises valent moins, et les secteurs qui "
        "empruntent beaucoup souffrent."
    ): (
        "Borrowing costs more. Existing bonds are worth less, and sectors that borrow a lot suffer."
    ),
    "Les prix à la consommation se calment, et les banques centrales arrêtent de monter.": (
        "Consumer prices calm down, and central banks stop raising."
    ),
    "Guerre commerciale": "Trade war",
    (
        "Les droits de douane rendent les ventes à l'étranger plus chères. Les pays et les "
        "secteurs qui exportent beaucoup sont les plus exposés."
    ): (
        "Tariffs make sales abroad more expensive. Countries and sectors that export a lot are the "
        "most exposed."
    ),
    "Un accord supprime ces droits de douane.": "A deal removes these tariffs.",
    "Limites sur la vente de puces": "Limits on chip sales",
    (
        "Des pays interdisent de vendre leurs meilleures puces à d'autres. Les fabricants perdent "
        "des clients, et la Chine peut répondre en limitant ses terres rares."
    ): (
        "Some countries ban sales of their best chips to others. Makers lose customers, and China "
        "can answer by limiting its rare earths."
    ),
    "Les interdictions sont levées, ou contournées.": "The bans are lifted, or bypassed.",
    "Réarmement": "Rearmament",
    (
        "Des pays augmentent leur budget militaire. Les fabricants reçoivent plus de commandes, et "
        "les États empruntent davantage."
    ): (
        "Some countries raise their military budget. Makers get more orders, and states borrow "
        "more."
    ),
    "Un accord de paix, ou des budgets votés plus petits que prévu.": (
        "A peace deal, or budgets voted smaller than planned."
    ),
    # Onglet « Économie » (shared/launcher/economy_page.py)
    (
        "Des chiffres officiels que tout le monde connaît déjà : ils servent à comprendre, pas à "
        "deviner la suite. Les évolutions et les écarts sont calculés par Iris."
    ): (
        "Official figures everyone already knows: they help you understand, not guess what comes "
        "next. Changes and gaps are calculated by Iris."
    ),
    "Taux à 10 ans · {zone}": "10-year rate · {zone}",
    (
        "Ce que rapporte l'argent prêté à un État pendant dix ans : le minimum à battre "
        "pour un placement risqué."
    ): (
        "What money lent to a government for ten years earns: the minimum a risky "
        "investment has to beat."
    ),
    "Ce que rapporte l'argent prêté · {zone}": "What lent money earns · {zone}",
    "Hausse des prix · {zone}": "Inflation · {zone}",
    "La hausse des prix sur un an": "Inflation over a year",
    "Derniers chiffres connus : {month}.": "Latest known figures: {month}.",
    "avant {rate}": "was {rate}",
    "objectif {rate}": "target {rate}",
    "Derniers chiffres connus : {month}, sauf {older}.": (
        "Latest known figures: {month}, except {older}."
    ),
    "{year} · prix {rate}": "{year} · prices {rate}",
    "{year} · prix {rate} en {other}": "{year} · prices {rate} in {other}",
    "Économie": "Economy",
    "Zone euro": "Euro area",
    "Belgique": "Belgium",
    "Espagne": "Spain",
    "Italie": "Italy",
    "Suisse": "Switzerland",
    "Norvège": "Norway",
    "Australie": "Australia",
    "Afrique du Sud": "South Africa",
    "Iris ne va plus chercher les chiffres de l'économie.": (
        "Iris no longer fetches economic figures."
    ),
    "Iris va chercher les chiffres de l'économie…": "Iris is fetching economic figures…",
    "Pas encore de chiffres": "No figures yet",
    "C'est le minimum à battre : un placement risqué qui rapporte moins ne paie pas son risque.": (
        "This is the minimum to beat: a risky investment that pays less does not pay for its risk."
    ),
    "3 mois": "3 months",
    "2 ans": "2 years",
    "10 ans": "10 years",
    "{change} en un an": "{change} in a year",
    "{n} point": "{n} points",
    "{n} points": "{n} points",
    "La banque centrale paie {rate} à l'argent que les banques lui laissent.": (
        "The central bank pays {rate} on the money banks leave with it."
    ),
    (
        "À dix ans, le taux a monté de {change} en un an. Les obligations déjà émises ont donc "
        "perdu de la valeur, surtout les plus longues."
    ): (
        "The ten-year rate rose by {change} in a year. Bonds already issued therefore lost value, "
        "above all the longest ones."
    ),
    (
        "À dix ans, le taux a baissé de {change} en un an. Les obligations déjà émises ont donc "
        "pris de la valeur, surtout les plus longues."
    ): (
        "The ten-year rate fell by {change} in a year. Bonds already issued therefore gained "
        "value, above all the longest ones."
    ),
    "À dix ans, le taux n'a presque pas bougé en un an.": (
        "The ten-year rate has hardly moved in a year."
    ),
    "Iris ne connaît pas le taux à dix ans d'il y a un an.": (
        "Iris does not know the ten-year rate of a year ago."
    ),
    (
        "Sur dix ans, une fois retirée la hausse des prix qu'attendent les marchés, il reste "
        "{rate} par an. Plus ce chiffre monte, plus l'or, qui ne verse rien, a de la concurrence."
    ): (
        "Over ten years, once the price rises that markets expect are taken out, {rate} a year is "
        "left. The higher this figure, the more competition for gold, which pays nothing."
    ),
    (
        "Prêter deux ans rapporte plus que prêter dix ans. C'est rare, et cela a souvent précédé "
        "un ralentissement, sans jamais dire quand."
    ): (
        "Lending for two years pays more than lending for ten. This is rare, and it often came "
        "before a slowdown, without ever saying when."
    ),
    (
        "Placé trois mois, l'argent rapporte {gap} de plus en dollars qu'en euros. Ce n'est pas un "
        "cadeau : si le dollar baisse, il peut tout reprendre."
    ): (
        "Placed for three months, money pays {gap} more in dollars than in euros. It is not a "
        "gift: if the dollar falls, it can take it all back."
    ),
    (
        "Placé trois mois, l'argent rapporte {gap} de plus en euros qu'en dollars. Ce n'est pas un "
        "cadeau : si l'euro baisse, il peut tout reprendre."
    ): (
        "Placed for three months, money pays {gap} more in euros than in dollars. It is not a "
        "gift: if the euro falls, it can take it all back."
    ),
    (
        "Les banques centrales visent {target} par an. Quand les prix montent plus vite, elles "
        "gardent souvent des taux élevés, et l'argent qui dort perd de sa valeur."
    ): (
        "Central banks aim for {target} a year. When prices rise faster, they often keep rates "
        "high, and idle money loses value."
    ),
    "Sur un an": "Over a year",
    "Un an plus tôt": "A year earlier",
    "Où sont les fonds qui parient": "Where hedge funds stand",
    (
        "Deux fois par semaine, les États-Unis publient ce que les fonds spéculatifs ont acheté et "
        "vendu à terme. Quand ils penchent beaucoup plus que d'habitude d'un côté, un changement "
        "d'avis peut faire bouger le prix très vite dans l'autre sens."
    ): (
        "Twice a week, the United States publishes what hedge funds have bought and sold on "
        "futures markets. When they lean much further than usual to one side, a change of mind can "
        "move the price very fast the other way."
    ),
    "Bien plus acheteurs que d'habitude": "Buying far more than usual",
    "Bien moins acheteurs que d'habitude": "Buying far less than usual",
    "Cours et chiffres de la bourse": "Stock market prices and figures",
    "Au {day}": "As of {day}",
    "Relevé du {day}": "Count of {day}",
    "Iris n'a rien reçu de plus récent.": "Iris has received nothing newer.",
    "{day}, rien de plus récent": "{day}, nothing newer",
    "Jamais aussi acheteurs depuis trois ans.": "Never bought this much in three years.",
    "Jamais aussi peu acheteurs depuis trois ans.": "Never bought this little in three years.",
    "« Un mois » va du {start} au {end}.": '"One month" runs from {start} to {end}.',
    "Plus acheteurs que {share} des semaines depuis trois ans.": (
        "Buying more than in {share} of the weeks of the past three years."
    ),
    "Moins acheteurs que {share} des semaines depuis trois ans.": (
        "Buying less than in {share} of the weeks of the past three years."
    ),
    "À gauche : moins acheteurs que d'habitude. À droite : plus.": (
        "Left: buying less than usual. Right: buying more."
    ),
    "Cette semaine, ils ne penchent nulle part beaucoup plus que d'habitude.": (
        "This week, they are not leaning much further than usual anywhere."
    ),
    "L'énergie en réserve aux États-Unis": "Energy in storage in the United States",
    "Comparée à la moyenne des cinq années d'avant, à la même date.": (
        "Compared with the average of the five previous years, at the same time of year."
    ),
    (
        "Quand il y a bien plus de gaz ou de pétrole en réserve que d'habitude, son prix a souvent "
        "tendance à baisser. Quand il y en a bien moins, à monter. C'est une habitude, pas une "
        "annonce. La réserve d'urgence est à part : l'État la remplit ou la vide quand il le "
        "décide, pour le cas où le pétrole viendrait à manquer."
    ): (
        "When far more gas or oil than usual is in storage, its price often tends to fall. When "
        "there is far less, it tends to rise. This is a habit, not a forecast. The emergency "
        "reserve is different: the government fills or empties it when it decides to, in case "
        "oil runs short."
    ),
    "Gaz naturel": "Natural gas",
    "Pétrole brut, hors réserve de l'État": "Crude oil, outside the government reserve",
    "Pétrole brut, réserve d'urgence de l'État": "Crude oil, government emergency reserve",
    "Les paris des fonds spéculatifs": "Hedge funds' bets",
    "La croissance des pays": "Growth by country",
    "Dernière année complète connue. Ce que tout le monde attend est déjà dans les prix.": (
        "Latest full year known. What everyone expects is already in prices."
    ),
    "Un pays qui grandit vite n'a pas forcément une bourse qui monte.": (
        "A country that grows fast does not always have a rising stock market."
    ),
    "Croissance": "Growth",
    (
        "Il manque les prix à terme et les taux des autres pays : aucune source gratuite trouvée "
        "ne permet de les montrer à tout le monde."
    ): (
        "Futures prices and other countries' rates are missing: no free source found allows "
        "showing them to everyone."
    ),
    # Portfolio : ton portefeuille
    "Valeur": "Value",
    "titres": "securities",
    "cours du {day}": "prices of {day}",
    "Cette semaine": "This week",
    "semaine": "week",
    "Trop peu de tes titres ont été échangés.": "Too few of your securities were traded.",
    "Aucun de tes titres n'a de cours récent.": "None of your securities has a recent price.",
    "Mouvement des cours depuis la fin de la semaine d'avant.": (
        "Price moves since the end of the week before."
    ),
    "Depuis tes achats": "Since your purchases",
    "Sans les dividendes ni les frais.": "Without dividends or fees.",
    "Tes dividendes n'y sont pas comptés, ceux du fonds si.": (
        "Your dividends are not counted, those of the fund are."
    ),
    "Face au fonds Monde": "Against the World fund",
    "Il faut la date de tes achats pour comparer.": (
        "The dates of your purchases are needed to compare."
    ),
    "Ta valeur, semaine après semaine": "Your value, week after week",
    "Ton gain, semaine après semaine": "Your gain, week after week",
    "Ce que valaient tes titres d'aujourd'hui, ces dernières semaines": (
        "What today's securities were worth, these past weeks"
    ),
    "L'écart, semaine après semaine": "The gap, week after week",
    "Ton argent, semaine après semaine": "Your money, week after week",
    "Chaque achat entre dans la courbe le jour où il a été fait. Elle commence quand tous "
    "les cours sont connus. Le fonds Monde reçoit le même argent, les mêmes jours.": (
        "Each purchase enters the curve on the day it was made. The curve starts once every "
        "price is known. The World fund gets the same money, on the same days."
    ),
    "Cette courbe finit à {shown}, sur {value} : un achat sans date, ou d'avant les premiers "
    "cours connus, n'y est pas.": (
        "This curve ends at {shown}, out of {value}: a purchase without a date, or older than "
        "the first known prices, is left out."
    ),
    "titre": "security",
    "moins de 1 %": "less than 1%",
    "Le même argent dans un fonds Monde": "The same money in a World fund",
    "Ce que tu as payé": "What you paid",
    "{day} : tes titres {own}, fonds Monde {world}, payé {paid}": (
        "{day}: your securities {own}, World fund {world}, paid {paid}"
    ),
    "Répartition": "Breakdown",
    "Par titre": "By security",
    "Par monnaie": "By currency",
    "Par endroit": "By place",
    "Les autres": "The others",
    "Ton risque": "Your risk",
    "Son cours, un an au plus": "Its price, over a year at most",
    "La petite courbe montre son cours, semaine après semaine, sur un an au plus.": (
        "The small curve shows its price, week after week, over a year at most."
    ),
    "En direct": "Directly",
    "Le tien : {own}": "Yours: {own}",
    "Fonds Monde : {world}": "World fund: {world}",
    "Une mauvaise semaine": "A bad week",
    "Une semaine sur vingt, il aurait perdu plus que cela, soit {share}.": (
        "One week in twenty, it would have lost more than this, or {share}."
    ),
    "Les pires semaines": "The worst weeks",
    "Perte moyenne de ces semaines-là. Un ordre de grandeur, pas une limite.": (
        "Average loss in those weeks. A rough size, not a limit."
    ),
    "Sa pire baisse": "Its worst fall",
    "Entre le {start} et le {end}.": "Between {start} and {end}.",
    "Rattrapée la semaine du {day}.": "Recovered in the week of {day}.",
    "Pas encore rattrapée.": "Not recovered yet.",
    "L'écart avec le fonds Monde peut n'être que du hasard.": (
        "The gap with the World fund may be nothing but chance."
    ),
    "L'écart avec le fonds Monde est net sur cette période.": (
        "The gap with the World fund is clear over this period."
    ),
    (
        "Des baisses déjà vues. « Au moins » : des fonds mélangent plusieurs monnaies, et "
        "leur part de celle-ci n'est pas connue."
    ): (
        'Falls that have happened before. "At least": some funds mix several currencies, '
        "and their share of this one is not known."
    ),
    "D'où vient ton risque": "Where your risk comes from",
    "Part de chaque titre dans les mouvements de l'ensemble, parmi ceux dont le risque a pu "
    "être mesuré. Un titre peut peser peu dans ton argent et beaucoup dans ton risque.": (
        "Each security's share of the moves of the whole, among those whose risk could be "
        "measured. A security can weigh little in your money and a lot in your risk."
    ),
    "Part du risque": "Share of the risk",
    "Part de l'argent": "Share of the money",
    "{risk} pour {weight}": "{risk} for {weight}",
    "Ton portefeuille": "Your portfolio",
    "Ampleur habituelle des mouvements sur un an": "Usual size of its moves over a year",
    "Avec cet achat, sans rien enregistrer :": "With this purchase, nothing saved:",
    (
        "Avec ton portefeuille d'aujourd'hui, sur les {n} dernières semaines. C'est une seule "
        "période : une autre, plus agitée, donnerait des pertes plus fortes."
    ): (
        "With today's portfolio, over the last {n} weeks. This is a single period: a rougher one "
        "would give bigger losses."
    ),
    (
        "Ces pertes reposent sur les {n} pires semaines seulement : ce sont des ordres de "
        "grandeur, pas des limites."
    ): ("These losses rest on the {n} worst weeks only: they are rough figures, not limits."),
    "Avec {n} semaines, sa vraie valeur se trouve entre {low} et {high}, 95 fois sur 100.": (
        "With {n} weeks, its true value lies between {low} and {high}, 95 times out of 100."
    ),
    "Bouge-t-il plus que la bourse ?": "Does it move more than the market?",
    (
        "C'est ce que contiennent tes titres qui compte, pas la devise dans laquelle tu les as "
        "achetés : un ETF américain acheté en euros dépend du dollar."
    ): (
        "What your securities hold is what matters, not the currency you bought them in: a US ETF "
        "bought in euros depends on the dollar."
    ),
    "Ce prix est peut-être le cours du jour, pas celui que tu as payé : vérifie-le.": (
        "This may be the day's price, not the one you paid: check it."
    ),
    (
        "Un nombre de cette ligne se lit de deux façons : « 1,234 » vaut 1 234 dans un pays, et un "
        "peu plus de 1 dans un autre. Vérifie la quantité et le prix."
    ): (
        "A number on this line can be read two ways: “1,234” is 1234 in one country, and a little "
        "over 1 in another. Check the quantity and the price."
    ),
    "La quantité fois le cours ne donne pas le montant écrit à côté : vérifie ces nombres.": (
        "The quantity times the price does not give the amount written beside it: check these "
        "numbers."
    ),
    "Le relevé ne dit pas si cette date commence par le jour ou par le mois : vérifie-la.": (
        "The statement does not say whether this date starts with the day or the month: check it."
    ),
    (
        "Le relevé montre aussi un transfert, une division ou des actions gratuites pour ce "
        "titre : vérifie la quantité et le prix payé."
    ): (
        "The statement also shows a transfer, a split or free shares for this security: check the "
        "quantity and the price paid."
    ),
    "Opérations annulées ou pas encore faites, laissées de côté : {n}.": (
        "Orders cancelled or not carried out yet, left out: {n}."
    ),
    "Ce relevé ne se lit pas": "This statement can't be read",
    (
        "Cette action a été divisée : une ancienne vaut {n} nouvelles. La quantité entrée n'en "
        "tient sans doute pas compte : vérifie-la sur ton relevé."
    ): (
        "This share was split: one old share is worth {n} new ones. The quantity entered probably "
        "doesn't reflect it: check your statement."
    ),
    "Choisir": "Choose",
    "Coche au moins une ligne.": "Tick at least one line.",
    "Corriger": "Edit",
    "Corriger un achat": "Edit a purchase",
    "Cours de clôture jusqu'au {day}, convertis par Iris au taux officiel du jour.": (
        "Closing prices up to {day}, converted by Iris at the official rate of the day."
    ),
    "D'autres titres correspondent : ajoute un mot, ou tape le code ISIN.": (
        "Other securities match: add a word, or type the ISIN code."
    ),
    "Date d'achat, si tu la connais": "Purchase date, if you know it",
    "Devise": "Currency",
    "Devise des cours, des sociétés, des tendances et du portefeuille": (
        "Currency of prices, companies, trends and the portfolio"
    ),
    "Devise payée": "Currency paid",
    "Diversification": "Diversification",
    "Dont {price} venus du titre, et {exchange} de sa monnaie ({name}).": (
        "Of which {price} came from the security, and {exchange} from its currency ({name})."
    ),
    "Enregistrer les lignes cochées": "Save the ticked lines",
    (
        "Entre tes actions et tes ETF, ou importe le relevé de ton courtier, quel qu'il soit : un "
        "fichier CSV, Excel ou PDF avec les codes ISIN."
    ): (
        "Enter your shares and ETFs, or import a statement from your broker, whichever it is: a "
        "CSV, Excel or PDF file with ISIN codes."
    ),
    "Entre tes actions et tes ETF, ou importe le relevé de ton courtier. Tout reste sur ton PC.": (
        "Enter your shares and ETFs, or import a statement from your broker. Everything stays on "
        "your PC."
    ),
    "Et si, demain…": "What if, tomorrow…",
    "Gain non compté ici, faute de date d'achat pour convertir le prix payé : {names}": (
        "Gain not counted here, as the price paid can't be converted without a purchase date: "
        "{names}"
    ),
    "Garder {name}": "Keep {name}",
    (
        "Il faut un an de cours pour au moins la moitié de ton argent. Un chiffre calculé sur "
        "moins de temps serait surtout du hasard."
    ): (
        "A year of prices is needed for at least half of your money. A figure computed on less "
        "would mostly be chance."
    ),
    "Importer un relevé": "Import a statement",
    "Inconnue": "Unknown",
    (
        "Iris connaît ce que rapporte un placement sans risque en euros et en dollars seulement. "
        "Choisis l'une de ces deux devises en haut de l'écran pour ce calcul."
    ): (
        "Iris knows what a risk-free investment earns in euros and US dollars only. Pick one of "
        "these two currencies at the top of the screen for this figure."
    ),
    (
        "Iris montre alors ce qu'ils valent, ce qu'ils ont gagné, s'ils sont vraiment différents "
        "les uns des autres, et ce que te coûterait une mauvaise période."
    ): (
        "Iris then shows what they are worth, what they have gained, whether they really differ "
        "from one another, and what a bad spell would cost you."
    ),
    "Iris n'a pas retrouvé tous les nombres : complète-les.": (
        "Iris didn't find every number: fill them in."
    ),
    "Iris n'arrive pas à ouvrir ton portefeuille": "Iris can't open your portfolio",
    "Iris oubliera cet achat de {name}. Rien ne change chez ton courtier.": (
        "Iris will forget this purchase of {name}. Nothing changes at your broker."
    ),
    "Je connais la date d'achat": "I know the purchase date",
    (
        "L'ancien fichier sera mis de côté, pas effacé. Mais sans sa clé, il restera sans doute "
        "illisible : il faudra entrer tes achats à nouveau."
    ): (
        "The old file will be set aside, not deleted. But without its key it will probably stay "
        "unreadable: you will have to enter your purchases again."
    ),
    (
        "Laissés de côté, car le relevé montre plus de ventes que d'achats : {codes}. Il lui "
        "manque sans doute les années d'avant."
    ): (
        "Left out, as the statement shows more sales than purchases: {codes}. It is probably "
        "missing the earlier years."
    ),
    (
        "Le prix se compte sans les frais. Sans date, Iris ne peut pas comparer ton achat à un "
        "fonds Monde, ni séparer l'effet du titre de celui de sa monnaie."
    ): (
        "The price excludes fees. Without a date, Iris can't compare your purchase with a World "
        "fund, nor separate the security's effect from its currency's."
    ),
    (
        "Le ratio de Sharpe compare ce qui a été gagné, au-delà d'un placement sans risque, à "
        "l'ampleur des mouvements. Plus il est haut, mieux c'est."
    ): (
        "The Sharpe ratio compares what was gained, beyond a risk-free investment, with the size "
        "of the moves. The higher the better."
    ),
    "Le relevé ne dit pas en quelle devise : vérifie-la.": (
        "The statement doesn't say in which currency: check it."
    ),
    "Le rendement valait-il le risque ?": "Was the return worth the risk?",
    "Lecture du relevé…": "Reading the statement…",
    "Iris cherche en euros et en dollars. Voici la liste en euros.": (
        "Iris searches in euros and US dollars. Here is the list in euros."
    ),
    "Mouvement quand un fonds Monde bouge de 10 %": "Move when a World fund moves by 10%",
    "Mouvements": "Moves",
    "Nom de l'action ou de l'ETF, ou son code ISIN": "Name of the share or ETF, or its ISIN code",
    "Paris vraiment différents": "Truly different bets",
    "Part du risque de la ligne la plus lourde": "Share of the risk carried by the heaviest line",
    "Pas assez de recul pour mesurer le risque": "Not enough history to measure the risk",
    "Pas de cours": "No price",
    "Prix payé par titre": "Price paid per share",
    "Quand un fonds Monde bouge de 10 %, il bouge d'environ {move}.": (
        "When a World fund moves by 10%, it moves by about {move}."
    ),
    "Quantité": "Quantity",
    "Quantité : {n}": "Quantity: {n}",
    "Recommencer un portefeuille vide": "Start an empty portfolio",
    "Recommencer un portefeuille vide ?": "Start an empty portfolio?",
    "Relevé": "Statement",
    "Retirer cet achat ?": "Remove this purchase?",
    "Achats": "Purchases",
    "Ajouter un achat": "Add a purchase",
    "Rien n'a changé": "Nothing has changed",
    (
        "Rien n'est encore enregistré. Compare chaque ligne avec ton relevé, corrige ce qui ne va "
        "pas, et ne coche que ce qui est juste."
    ): (
        "Nothing is saved yet. Compare each line with your statement, fix what is wrong, and tick "
        "only what is right."
    ),
    "Rien trouvé. Le plus sûr est le code ISIN, écrit sur le relevé du courtier.": (
        "Nothing found. The safest is the ISIN code, written on your broker's statement."
    ),
    (
        "Risque mesuré du {start} au {end}, en supposant que tu avais déjà ce portefeuille. Le "
        "passé ne dit pas ce qui va arriver."
    ): (
        "Risk measured from {start} to {end}, as if you already had this portfolio. The past "
        "doesn't tell what will happen."
    ),
    "Sa pire baisse aurait été de {share}, entre le {start} et le {end}.": (
        "Its worst fall would have been {share}, between {start} and {end}."
    ),
    "Sans cours récent, donc hors du total : {names}": (
        "No recent price, so not in the total: {names}"
    ),
    "Son cours a fait un saut que rien n'explique le {day}. Vérifie sa valeur chez ton courtier.": (
        "Its price made an unexplained jump on {day}. Check its value with your broker."
    ),
    "Suis ce que tu as, et vois d'où vient ton risque": (
        "Track what you own, and see where your risk comes from"
    ),
    "Tes achats sont chiffrés et ne quittent jamais ce PC. Ceci n'est pas un conseil.": (
        "Your purchases are encrypted and never leave this PC. This is not advice."
    ),
    (
        "Tes achats sont chiffrés et ne quittent jamais ce PC. Iris ne demande pas l'accès à ton "
        "compte, ne passe aucun ordre, et ne montre ton portefeuille à aucune IA."
    ): (
        "Your purchases are encrypted and never leave this PC. Iris never asks for access to your "
        "account, places no orders, and shows your portfolio to no AI."
    ),
    "Tes lignes sont-elles vraiment différentes ?": "Are your lines really different?",
    "Tes titres": "Your securities",
    "Titre absent de la liste d'Iris : il sera gardé, mais sans cours ni valeur.": (
        "Not in Iris's list: it will be kept, but without a price or a value."
    ),
    "Titres entièrement revendus, laissés de côté : {n}.": "Securities fully sold, left out: {n}.",
    (
        "Titres trop récents, trop peu échangés ou au cours douteux, laissés hors de la mesure du "
        "risque : {names}. Elle porte sur {share} de ton argent."
    ): (
        "Securities too recent, too rarely traded or with a doubtful price, left out of the risk "
        "figures: {names}. They cover {share} of your money."
    ),
    "Trop peu de cours connus pour mesurer cet effet.": (
        "Too few known prices to measure this effect."
    ),
    "Tu n'as que des fonds : aucune société ne pèse trop à elle seule.": (
        "You only hold funds: no single company weighs too much."
    ),
    "Une société pèse-t-elle trop ?": "Does one company weigh too much?",
    "Vert jusqu'à 1,1 fois ses mouvements, orange jusqu'à 1,5 fois.": (
        "Green up to 1.1 times its moves, amber up to 1.5 times."
    ),
    "Iris n'a pas les cours qu'il faut pour comparer.": (
        "Iris does not have the prices needed to compare."
    ),
    "Iris n'a reçu aucun cours depuis le {day} : ces chiffres ne sont plus à jour.": (
        "Iris has received no prices since {day}: these figures are out of date."
    ),
    "Sous chaque barre : son évolution en un an.": "Under each bar: how it moved in a year.",
    (
        "Vert jusqu'à 25 % du risque, orange jusqu'à 40 %. Un fonds ne compte pas : il contient "
        "déjà beaucoup de sociétés."
    ): (
        "Green up to 25% of the risk, amber up to 40%. A fund doesn't count: it already holds many "
        "companies."
    ),
    "Vert à partir de 3, orange à partir de 2. Avec surtout des fonds, jamais rouge : chacun "
    "contient déjà beaucoup de sociétés. Des fonds qui suivent de près la bourse mondiale "
    "sont verts : ils sont aussi variés qu'elle.": (
        "Green from 3, amber from 2. With mostly funds, never red: each one already holds many "
        "companies. Funds that closely follow the world market are green: they are as varied "
        "as it is."
    ),
    "{bets} sur {n}": "{bets} out of {n}",
    "Voir l'effet sur le risque": "See the effect on risk",
    "Vérifie ce qu'Iris a lu": "Check what Iris read",
    "au moins {loss}": "at least {loss}",
    "environ {loss}": "about {loss}",
    "le {day}": "on {day}",
    "protégé contre les mouvements des monnaies": "protected against currency moves",
    "{name} : {state}": "{name}: {state}",
    "{name} porte {risk} du risque, pour {weight} de l'argent.": (
        "{name} carries {risk} of the risk, for {weight} of the money."
    ),
    "Une seule ligne mesurée, donc un seul pari.": "Only one line measured, so a single bet.",
    "{n} lignes mesurées, qui bougent comme {bets} paris indépendants.": (
        "{n} lines measured, moving like {bets} independent bets."
    ),
    "{n} à {price}, {when}": "{n} at {price}, {when}",
    "{share} de l'argent": "{share} of the money",
    "{share} du risque": "{share} of the risk",
    "{what} : {before} aujourd'hui, {after} après.": "{what}: {before} today, {after} after.",
    "à une date inconnue": "on an unknown date",
    "Vérifie les nombres : une quantité au-dessus de zéro, un prix, et une date passée.": (
        "Check the numbers: a quantity above zero, a price, and a past date."
    ),
    (
        "Ton PC a refusé d'enregistrer : son coffre à mots de passe ou son disque ne répond pas. "
        "Rien n'a changé."
    ): (
        "Your PC refused to save: its password vault or its disk isn't answering. Nothing has "
        "changed."
    ),
    (
        "Iris n'est pas un conseiller financier. Cette page décrit ce que tu as entré, sans rien "
        "te recommander. La décision t'appartient."
    ): (
        "Iris is not a financial adviser. This page describes what you entered, without "
        "recommending anything. The decision is yours."
    ),
    "Iris ouvre ton portefeuille…": "Iris is opening your portfolio…",
    "Iris va chercher les cours…": "Iris is fetching the prices…",
    (
        "Tes achats sont enregistrés. La première fois, Iris télécharge les cours de tous les "
        "titres qu'il suit, jamais seulement des tiens : personne ne peut deviner ce que tu as."
    ): (
        "Your purchases are saved. The first time, Iris downloads the prices of every security it "
        "follows, never just yours: no one can guess what you own."
    ),
    "Les cours ne sont pas arrivés": "The prices haven't arrived",
    (
        "Tes achats sont bien enregistrés. Iris réessaiera tout seul dans quelques heures, si ton "
        "ordinateur est connecté à Internet."
    ): (
        "Your purchases are saved. Iris will try again by itself in a few hours, if your computer "
        "is online."
    ),
    "Bien": "Good",
    "À surveiller": "Keep an eye on it",
    "Attention": "Warning",
    "Europe, hors zone euro ou mélangée": "Europe, outside the euro area or mixed",
    "Asie et Pacifique": "Asia and Pacific",
    "Monde entier": "Whole world",
    "Inconnu": "Unknown",
    "Plusieurs monnaies, ou inconnue": "Several currencies, or unknown",
    "Bourses du monde : {fall}": "World stock markets: {fall}",
    "{about} : {fall}": "{about}: {fall}",
    (
        "Iris lit les fichiers CSV, Excel (.xlsx) et PDF. Dans Excel, « Enregistrer sous » "
        "transforme un ancien fichier .xls en .xlsx."
    ): (
        "Iris reads CSV, Excel (.xlsx) and PDF files. In Excel, “Save as” turns an old .xls file "
        "into .xlsx."
    ),
    "Ce fichier est trop gros pour être un relevé.": "This file is too big to be a statement.",
    (
        "Ce fichier est trop long pour être lu en entier, et une vente oubliée fausserait tout. "
        "Exporte une période plus courte, ou la liste de ce que tu détiens."
    ): (
        "This file is too long to be read in full, and a missed sale would make everything wrong. "
        "Export a shorter period, or the list of what you hold."
    ),
    "Ce fichier est protégé par un mot de passe. Enregistre-le sans, puis réessaie.": (
        "This file is password-protected. Save it without one, then try again."
    ),
    "Ce fichier est abîmé, ou son contenu n'est pas celui d'un relevé.": (
        "This file is damaged, or its content isn't a statement."
    ),
    (
        "Aucun code ISIN dans ce fichier. Sans lui, Iris ne peut pas savoir de quels titres il "
        "s'agit. Choisis un autre export chez ton courtier, ou ajoute tes achats à la main."
    ): (
        "No ISIN code in this file. Without it, Iris can't tell which securities these are. Pick "
        "another export at your broker, or add your purchases by hand."
    ),
    "face à la livre sterling": "against the pound",
    "face au franc suisse": "against the Swiss franc",
    "face au yen": "against the yen",
    "face au dollar canadien": "against the Canadian dollar",
    "face au dollar australien": "against the Australian dollar",
    "face au yuan": "against the yuan",
    # Portfolio : éteint
    "Active-le pour voir ton portefeuille. Tes achats sont toujours là.": (
        "Turn it on to see your portfolio. Your purchases are still there."
    ),
    # Portfolio : vue d'ensemble du portefeuille
    "ventes sur un an": "sales over a year",
    "depuis son plus haut, au {day}": "since its high, on {day}",
    "pour comparer": "for comparison",
    "Poids des sociétés": "Company weight",
    # Portfolio : liens souvent cités, vérifiés.
    "Liens vérifiés": "Checked links",
    "Ce qu'on lit partout, vérifié": "What you read everywhere, checked",
    (
        "1 : toujours ensemble ; 0 : aucun lien ; −1 : toujours à l'opposé. Mesuré sur un an, sans "
        "les mouvements de toute la bourse. Deux prix qui bougent ensemble ne disent pas lequel "
        "entraîne l'autre."
    ): (
        "1: always together; 0: no link; −1: always opposite. Measured over a year, without the "
        "moves of the whole market. Two prices that move together do not say which one drives the "
        "other."
    ),
    "Aucun des deux n'annonce ce que fera l'autre.": (
        "Neither one announces what the other will do."
    ),
    "Aucun lien n'a pu être mesuré cette nuit.": "No link could be measured last night.",
    "Ce qui peut l'expliquer autrement": "What else could explain it",
    (
        "Cette année, « {topic} » a bougé avant l'autre, y compris dans la moitié qui n'a pas "
        "servi à le découvrir. Rien ne dit que cela continuera."
    ): (
        "This year, “{topic}” moved before the other one, including in the half that was not used "
        "to find it. Nothing says it will last."
    ),
    "Depuis trois mois, la Bourse mondiale bouge comme d'habitude.": (
        "For three months, the world stock market has been moving as usual."
    ),
    (
        "Depuis trois mois, la Bourse mondiale est agitée : ses mouvements sont {times} fois plus "
        "grands que sur l'année."
    ): (
        "For three months, the world stock market has been restless: its moves are {times} times "
        "bigger than over the year."
    ),
    "Depuis trois mois, la Bourse mondiale est plus calme que d'habitude.": (
        "For three months, the world stock market has been calmer than usual."
    ),
    "Les mesures": "The measurements",
    "Mesuré en {other} : {elsewhere}.": "Measured in {other}: {elsewhere}.",
    "On lit souvent qu'il y a un lien avec « {topic} ». {verdict}": (
        "You often read that there is a link with “{topic}”. {verdict}"
    ),
    "Pourquoi on en parle": "Why people talk about it",
    (
        "Sur un an : {strength}, et la vraie force est sans doute entre {low} et {high}. Six "
        "derniers mois : {half_year}. Trois derniers mois : {quarter}. Sans les journées extrêmes "
        ": {by_rank}. {steps} périodes de trois jours."
    ): (
        "Over a year: {strength}, and the true strength is probably between {low} and {high}. Last "
        "six months: {half_year}. Last three months: {quarter}. Without extreme days: {by_rank}. "
        "{steps} periods of three days."
    ),
    "Le Canada vend beaucoup de pétrole.": "Canada sells a lot of oil.",
    "Les taux d'intérêt du Canada et des États-Unis pèsent aussi sur cette monnaie.": (
        "Canadian and American interest rates also weigh on this currency."
    ),
    "La Norvège vend beaucoup de pétrole et de gaz.": "Norway sells a lot of oil and gas.",
    "Cette petite monnaie suit aussi l'humeur des bourses.": (
        "This small currency also follows the mood of stock markets."
    ),
    "L'Australie vend des métaux, surtout du fer.": "Australia sells metals, mostly iron.",
    "Les achats de la Chine font bouger les deux.": "What China buys moves both.",
    "La Chine achète une grande partie du cuivre du monde.": (
        "China buys a large share of the world's copper."
    ),
    "Une mine qui s'arrête change le prix du cuivre sans rien changer à la Chine.": (
        "A mine that stops changes the price of copper without changing anything in China."
    ),
    (
        "L'or ne verse pas d'intérêts : il attire plus quand les taux baissent, donc quand les "
        "obligations montent."
    ): ("Gold pays no interest: it is more attractive when rates fall, so when bonds rise."),
    "La peur et les achats des banques centrales comptent aussi.": (
        "Fear and central bank purchases matter too."
    ),
    "Beaucoup de pays émergents doivent de l'argent en dollars : un dollar cher leur pèse.": (
        "Many emerging countries owe money in dollars: an expensive dollar weighs on them."
    ),
    "La Chine et les puces de Taïwan comptent beaucoup dans ces fonds.": (
        "China and Taiwanese chips count for a lot in these funds."
    ),
    (
        "L'immobilier s'achète à crédit : des taux plus bas l'aident, et font monter les "
        "obligations."
    ): ("Property is bought on credit: lower rates help it, and make bonds rise."),
    "Les loyers et les bureaux vides comptent aussi.": "Rents and empty offices matter too.",
    "Une banque gagne souvent plus quand les taux montent, donc quand les obligations baissent.": (
        "A bank often earns more when rates rise, so when bonds fall."
    ),
    "Quand l'économie va mal, ses clients remboursent moins bien.": (
        "When the economy does badly, its customers repay less well."
    ),
    "L'intelligence artificielle a besoin de puces.": "Artificial intelligence needs chips.",
    "Les deux fonds contiennent souvent les mêmes sociétés : c'est en partie le même prix.": (
        "The two funds often hold the same companies: it is partly the same price."
    ),
    "Les centres de calcul consomment beaucoup d'électricité.": (
        "Data centres use a lot of electricity."
    ),
    "Les réseaux se modernisent aussi pour d'autres raisons.": (
        "Grids are also being modernised for other reasons."
    ),
    "Le nucléaire est souvent cité pour alimenter les centres de calcul.": (
        "Nuclear power is often mentioned to supply data centres."
    ),
    "Les décisions des États sur le nucléaire comptent aussi.": (
        "What governments decide about nuclear power matters too."
    ),
    "Ces sociétés vendent du pétrole et du gaz.": "These companies sell oil and gas.",
    "Elles gagnent aussi de l'argent en les transportant et en les transformant.": (
        "They also make money by moving and processing them."
    ),
    "Il tient": "It holds",
    "Il se voit toute l'année : {strength}.": "It shows all year long: {strength}.",
    "Surtout la monnaie": "Mostly the currency",
    (
        "Il se voit en {currency} ({strength}), presque plus en {other} ({elsewhere}) : c'est "
        "surtout la monnaie qui bouge."
    ): (
        "It shows in {currency} ({strength}), hardly at all in {other} ({elsewhere}): it is mostly "
        "the currency that moves."
    ),
    "Il s'est défait": "It came undone",
    "{before} il y a plus de six mois, {half_year} depuis.": (
        "{before} more than six months ago, {half_year} since then."
    ),
    "Récent": "Recent",
    "{before} il y a plus de six mois, {half_year} depuis. Il peut repartir aussi vite.": (
        "{before} more than six months ago, {half_year} since then. It can vanish just as fast."
    ),
    "Faible": "Weak",
    "Trop faible pour compter dessus : {strength}.": "Too weak to rely on: {strength}.",
    "Pas visible": "Not visible",
    "L'année écoulée ne le montre pas : {strength}.": "The past year does not show it: {strength}.",
    "À l'envers": "Backwards",
    "L'année écoulée montre plutôt le contraire de ce qu'on lit : {strength}.": (
        "The past year shows rather the opposite of what you read: {strength}."
    ),
    # Portfolio : la fiche d'une société. Les textes du moteur sont dans `company_texts.py`.
    "en {currency}": "in {currency}",
    "En un an, en {currency}": "Over a year, in {currency}",
    "Cette action": "This share",
    (
        "L'action est comptée sans ses dividendes, alors que le fonds garde les siens : "
        "c'est un peu sévère avec elle."
    ): (
        "The share is counted without its dividends, while the fund keeps its own: this is "
        "a little harsh on the share."
    ),
    "habitude {value}": "usual {value}",
    "semblables {value}": "similar {value}",
    "pour gagner {share}": "to gain {share}",
    "Son cours, en {currency}": "Its price, in {currency}",
    "{change}, de {before} à {now} fois": "{change}, from {before} to {now} times",
    "Ses bénéfices": "Its profits",
    "Le prix payé pour un même bénéfice": "The price paid for the same profit",
    "Le prix payé pour les mêmes ventes": "The price paid for the same sales",
    "Voir sa fiche": "See its sheet",
    "Voir la fiche de {name}": "See the sheet for {name}",
    "← Retour": "← Back",
    "Iris prépare la fiche…": "Iris is preparing the sheet…",
    "Elle lit les comptes de la société et de toutes celles du même métier.": (
        "It is reading the accounts of the company and of all those in the same business."
    ),
    "Pas de fiche pour l'instant": "No sheet for now",
    (
        "Les comptes ne sont pas arrivés, ou aucun exercice complet n'est encore publié. Vérifie "
        "que ton ordinateur est connecté à Internet, puis réessaie."
    ): (
        "The accounts have not arrived, or no full financial year is published yet. Check that "
        "your computer is connected to the Internet, then try again."
    ),
    "Fiche illisible": "Unreadable sheet",
    "Elle est écrite pour une version plus récente d'Iris. Mets Iris à jour.": (
        "It is written for a newer version of Iris. Update Iris."
    ),
    "Enregistrer en PDF": "Save as PDF",
    "Enregistré": "Saved",
    "Impossible d'écrire ce fichier": "This file cannot be written",
    "Voir le rapport officiel": "See the official report",
    "Rapport officiel :": "Official report:",
    "Douze mois jusqu'au {end}, d'après ses derniers trimestres. Publiés le {day}.": (
        "Twelve months to {end}, from its latest quarters. Published on {day}."
    ),
    "Exercice terminé le {end}, comptes publiés le {day}.": (
        "Financial year ended {end}, accounts published on {day}."
    ),
    "Iris connaît aussi ses chiffres jusqu'au {day}, mais il lui manque une période d'avant pour "
    "en faire douze mois : cette fiche est donc en retard.": (
        "Iris also knows its figures up to {day}, but an earlier period is missing to make twelve "
        "months of them: this sheet is therefore behind."
    ),
    "Fiche calculée par Iris le {day}.": "Sheet calculated by Iris on {day}.",
    "normes comptables américaines": "US accounting standards",
    "normes comptables internationales": "international accounting standards",
    "comptes en {currency}": "accounts in {currency}",
    "Valeur en bourse": "Market value",
    "valeur approchée": "approximate value",
    "sur douze mois": "over twelve months",
    "aucun récent": "none recent",
    "Résultat opérationnel": "Operating profit",
    "Bénéfice": "Profit",
    "Argent encaissé par l'activité": "Cash brought in by the business",
    "Total de ce que la société possède": "Everything the company owns",
    "La société sous cinq angles": "The company from five angles",
    "1. Son activité": "1. Its business",
    "2. Sa santé financière": "2. Its financial health",
    "3. Son prix": "3. Its price",
    "4. Sa vie en bourse": "4. Its life on the stock market",
    "5. Ce qui peut changer": "5. What may change",
    "Points à vérifier dans ses comptes : {n}, détaillés plus bas.": (
        "Points to check in its accounts: {n}, detailed below."
    ),
    "Ce que son prix raconte": "What its price tells you",
    "Ce qu'il suppose": "What it assumes",
    "Ce qu'il faut": "What it takes",
    "Calcul d'Iris, à nombre d'actions égal, avec les comptes déjà sortis à chaque date.": (
        "Calculated by Iris, for a constant number of shares, with the accounts already out on "
        "each date."
    ),
    "Une vente ou une perte exceptionnelle peut fausser ces calculs.": (
        "A one-off sale or loss can distort these calculations."
    ),
    "{start}, son cours a {moved} de {change} (en {currency}). Dans le même temps, ses bénéfices "
    "ont fait {results}, et le prix payé pour un même bénéfice {multiple} : de {before} à "
    "{now} fois.": (
        "{start}, its price has {moved} by {change} (in {currency}). Over the same time, its "
        "profits did {results}, and the price paid for each unit of profit {multiple}: from "
        "{before} to {now} times."
    ),
    "{start}, son cours a {moved} de {change} (en {currency}). Dans le même temps, ses ventes ont "
    "fait {results}, et le prix payé pour les mêmes ventes {multiple} : de {before} à {now} "
    "fois. Elle n'a pas de bénéfice à comparer.": (
        "{start}, its price has {moved} by {change} (in {currency}). Over the same time, its "
        "sales did {results}, and the price paid for each unit of sales {multiple}: from {before} "
        "to {now} times. It has no profit to compare with."
    ),
    "Depuis son plus haut du {day}": "Since its high of {day}",
    "Depuis le {day}": "Since {day}",
    "baissé": "fallen",
    "monté": "risen",
    "Ses résultats publiés n'expliquent donc pas cette baisse : les acheteurs attendent moins de "
    "la suite, ou trouvaient l'action trop chère. Iris ne sait pas s'ils ont raison.": (
        "So its published results do not explain this fall: buyers expect less from the future, "
        "or found the share too expensive. Iris does not know whether they are right."
    ),
    "Cette baisse suit donc surtout celle de ses résultats.": (
        "So this fall mostly follows the fall in its results."
    ),
    "Cette hausse vient donc surtout d'un prix payé plus cher, pas de ses résultats : elle repose "
    "sur ce que les acheteurs attendent.": (
        "So this rise mostly comes from buyers paying more, not from its results: it rests on "
        "what they expect."
    ),
    "Cette hausse suit donc surtout celle de ses résultats.": (
        "So this rise mostly follows the rise in its results."
    ),
    "Ses résultats et ce que les acheteurs acceptent de payer y sont tous deux pour beaucoup.": (
        "Its results and what buyers are willing to pay both have a lot to do with it."
    ),
    "Depuis un an, elle s'est payée entre {low} et {high} fois ses bénéfices, et la moitié du "
    "temps plus de {middle}. Aujourd'hui : {now} fois.": (
        "Over the past year, it has sold for between {low} and {high} times its profits, and half "
        "the time for more than {middle}. Today: {now} times."
    ),
    "Depuis un an, elle s'est payée entre {low} et {high} fois ses ventes, et la moitié du temps "
    "plus de {middle}. Aujourd'hui : {now} fois.": (
        "Over the past year, it has sold for between {low} and {high} times its sales, and half "
        "the time for more than {middle}. Today: {now} times."
    ),
    "Un acheteur paie aujourd'hui pour l'argent que la société laissera demain. Voici de combien "
    "cet argent libre doit grandir chaque année pendant {years} ans, puis de {later} ensuite, "
    "pour que le prix d'aujourd'hui rapporte :": (
        "A buyer pays today for the cash the company will leave tomorrow. Here is how much this "
        "free cash must grow each year for {years} years, then by {later} afterwards, for today's "
        "price to earn:"
    ),
    "Ses comptes ne donnent pas son argent libre : Iris part de ses bénéfices. Voici de combien "
    "ils doivent grandir chaque année pendant {years} ans, puis de {later} ensuite, pour que le "
    "prix d'aujourd'hui rapporte :": (
        "Its accounts do not give its free cash, so Iris starts from its profits. Here is how "
        "much they must grow each year for {years} years, then by {later} afterwards, for today's "
        "price to earn:"
    ),
    "Une banque ou un assureur se compare à son capital. Voici ce que ce capital doit rapporter "
    "durablement, avec une croissance de {later} par an, pour que le prix d'aujourd'hui "
    "rapporte :": (
        "A bank or an insurer is compared with its equity. Here is what this equity must earn "
        "over the long run, growing by {later} a year, for today's price to earn:"
    ),
    "Données insuffisantes : il manque un cours récent, ou un bénéfice, pour lire ce que le prix "
    "suppose.": (
        "Not enough data: a recent price or a profit is missing to read what the price assumes."
    ),
    "La société dépense plus d'argent qu'elle n'en encaisse. Son prix repose entièrement sur des "
    "gains à venir, qu'Iris ne sait pas chiffrer.": (
        "The company spends more cash than it takes in. Its price rests entirely on future gains, "
        "which Iris cannot put a number on."
    ),
    "Dans l'immobilier, les achats d'immeubles faussent ce calcul : Iris ne le fait pas.": (
        "In real estate, buying buildings distorts this calculation, so Iris does not make it."
    ),
    "Son prix est trop loin de ce qu'elle gagne aujourd'hui pour que ce calcul ait un sens.": (
        "Its price is too far from what it earns today for this calculation to mean anything."
    ),
    "Nombre d'actions : {change} en un an. Chacune donne droit à une part plus petite.": (
        "Number of shares: {change} in a year. Each one is entitled to a smaller part."
    ),
    "Nombre d'actions : {change} en un an. Chacune donne droit à une part plus grande.": (
        "Number of shares: {change} in a year. Each one is entitled to a larger part."
    ),
    "Iris n'a pas de cours récent de cette action.": "Iris has no recent price for this share.",
    "Pire baisse : {share}, du {start} au {end}. Rattrapée depuis.": (
        "Worst fall: {share}, from {start} to {end}. Recovered since."
    ),
    "Pire baisse : {share}, du {start} au {end}. Pas encore rattrapée.": (
        "Worst fall: {share}, from {start} to {end}. Not recovered yet."
    ),
    "Ses mouvements valent {n} fois ceux d'un fonds Monde.": (
        "Its moves are {n} times those of a World fund."
    ),
    "Moins d'un an de cours : Iris ne mesure pas encore son risque.": (
        "Less than a year of prices: Iris does not measure its risk yet."
    ),
    "Prochains comptes : vers {month}, si elle garde son rythme habituel.": (
        "Next accounts: around {month}, if it keeps its usual pace."
    ),
    "Iris ne voit ni ses parts de marché, ni ses commandes, ni un procès, un rachat ou une "
    "nouvelle règle. Son rapport officiel et l'actualité en parlent.": (
        "Iris does not see its market share, its orders, a lawsuit, a takeover or a new rule. Its "
        "official report and the news talk about them."
    ),
    "Pour qui compte en {currency}, la monnaie a ajouté {part} : {total} en tout.": (
        "For someone counting in {currency}, the currency added {part}: {total} in all."
    ),
    "Pour qui compte en {currency}, la monnaie a ôté {part} : {total} en tout.": (
        "For someone counting in {currency}, the currency took away {part}: {total} in all."
    ),
    "{share} par an": "{share} a year",
    "Son capital rapporte aujourd'hui {actual}.": "Its equity earns {actual} today.",
    "Ses ventes ont fait {actual} par an depuis {years} ans.": (
        "Its sales did {actual} a year over {years} years."
    ),
    "Ses ventes ont fait {actual} depuis un an.": "Its sales did {actual} over a year.",
    "Attention : sa part d'argent libre vaut {n} fois son habitude cette année. Avec une année "
    "ordinaire, le résultat serait très différent.": (
        "Careful: its share of free cash is {n} times its usual level this year. With an ordinary "
        "year, the result would be very different."
    ),
    "Attention : ses bénéfices suivent le prix d'une matière première. Une seule année est un "
    "mauvais point de départ.": (
        "Careful: its profits follow the price of a commodity. A single year is a poor starting "
        "point."
    ),
    "Une partie du bénéfice doit être réinvestie : la croissance nécessaire est donc plus haute "
    "que ces chiffres.": (
        "Part of the profit has to be reinvested, so the growth needed is higher than these "
        "figures."
    ),
    "Si tu penses qu'elle fera durablement moins, ce calcul dit que son prix est trop haut pour "
    "ce gain. Ce n'est ni une prévision ni un prix juste : tout dépend de ces hypothèses.": (
        "If you think it will do less over the long run, this calculation says its price is too "
        "high for that gain. It is neither a forecast nor a fair price: everything depends on "
        "these assumptions."
    ),
    "Choisi d'après son métier.": "Chosen for its business.",
    "Son habitude": "Its usual level",
    "Ses semblables": "Similar companies",
    (
        "« Son habitude » est le milieu de ses exercices précédents, « Ses semblables » celui des "
        "sociétés du même métier."
    ): (
        "“Its usual level” is the middle of its previous years, “Similar companies” that of "
        "companies in the same business."
    ),
    "Un prix plus bas que les autres n'est pas forcément une bonne affaire.": (
        "A lower price than the others is not necessarily a good deal."
    ),
    "Ses semblables : {names}.": "Similar companies: {names}.",
    "Ses semblables : {names} et {n} autres.": "Similar companies: {names} and {n} others.",
    (
        "Aucune société comparable : même métier et mêmes dates, parmi celles dont Iris a les "
        "comptes."
    ): (
        "No comparable company: same business and same dates, among those whose accounts Iris has."
    ),
    "Ses comptes ne disent pas son métier : Iris ne la compare à aucune autre.": (
        "Its accounts do not say its business: Iris does not compare it with any other."
    ),
    "Ce qui s'améliore": "What is improving",
    "Ce qui se dégrade": "What is getting worse",
    "Ce qui a changé en un an": "What changed in one year",
    "Ce qui a changé au dernier trimestre": "What changed in the latest quarter",
    "En un an": "In one year",
    "Au dernier trimestre, comparé au même un an avant": (
        "In the latest quarter, compared with the same one a year earlier"
    ),
    "Rien de net parmi ce qu'Iris suit.": "Nothing clear among what Iris follows.",
    "{name} : de {before} à {now}": "{name}: from {before} to {now}",
    "{n} fois": "{n} times",
    "{n} pts": "{n} pts",
    "À vérifier dans les comptes": "To check in the accounts",
    "Vérifications faites : {n}. Points signalés : {found}.": (
        "Checks made: {n}. Points flagged: {found}."
    ),
    "Vérifications impossibles, faute de chiffres : {n}.": (
        "Checks not possible, for lack of figures: {n}."
    ),
    "Ses derniers exercices": "Its latest financial years",
    "Tous les chiffres": "All figures",
    "Rentabilité": "Profitability",
    "Trésorerie": "Cash",
    "Dette": "Debt",
    "Paiements de l'année": "This year's payments",
    "Prix en bourse": "Share price",
    "Absent des comptes publiés : {names}.": "Missing from the published accounts: {names}.",
    "Ce qui manque ou reste approché": "What is missing or approximate",
    "Limites et sources": "Limits and sources",
    "Dernier cours": "Latest price",
    # Portfolio, jeunes sociétés
    "Valaient moins": "Were worth less",
    "Entrées en bourse": "Stock market arrivals",
    "dont au moins {n} en perte": "at least {n} of them losing money",
    "Levées de fonds": "Funds raised",
    "aux États-Unis, en un an": "in the United States, in a year",
    "Aidées par l'Europe": "Helped by Europe",
    "choisies par un jury": "chosen by a jury",
    "Leurs domaines": "Their fields",
    "Elles ont levé des fonds": "They raised funds",
    "L'Europe les aide": "Europe helps them",
    "Pas en bourse : leurs actions ne s'achètent pas chez un courtier.": (
        "Not listed: their shares cannot be bought from a broker."
    ),
    "Aucune vente": "No sales",
    "Ventes en baisse": "Falling sales",
    "Perd de l'argent": "Losing money",
    "Argent pour {months} mois": "Cash for {months} months",
    "Argent pour moins de deux mois": "Cash for under two months",
    "Vaut {years} ans de ventes": "Worth {years} years of sales",
    "Premiers actionnaires souvent libres de vendre vers le {day}. La vraie date est dans le "
    "prospectus.": (
        "Early shareholders often free to sell around {day}. The real date is in the prospectus."
    ),
    (
        "Entrées en bourse aux États-Unis, dont les actions s'achètent aussi en Europe. La "
        "plus récente d'abord. Les premiers actionnaires ont souvent le droit de vendre 180"
        " jours après l'entrée en bourse : ce jour-là, le cours peut baisser. La vraie date"
        " est dans le prospectus. La fiche complète d'une société vient quand elle a publié"
        " un an de comptes."
    ): (
        "Arrivals on the US stock market whose shares can also be bought in Europe. Most "
        "recent first. Early shareholders are often allowed to sell 180 days after the "
        "listing: the price can fall that day. The actual date is in the prospectus. A "
        "company's full sheet comes once it has published a year of accounts."
    ),
    (
        "Des sociétés dont l'invention est risquée, choisies par un jury de l'Union "
        "européenne qui leur donne jusqu'à 2,5 millions d'euros. La plus récente d'abord."
    ): (
        "Companies with a risky invention, chosen by a European Union jury that gives them "
        "up to 2.5 million euros. Most recent first."
    ),
    (
        "Ce que des sociétés ont déclaré aux États-Unis avoir reçu en un an, la plus grosse"
        " somme d'abord. Leurs ventes et leur valeur ne sont pas publiques : Iris ne les "
        "devine pas. Depuis, certaines ont pu être rachetées ou fermer."
    ): (
        "What companies told the US authorities they received in one year, largest amount "
        "first. Their sales and value are not public: Iris does not guess them. Some may "
        "have been bought or closed since."
    ),
    "Jeunes sociétés": "Young companies",
    "Technologie": "Technology",
    "Énergie et environnement": "Energy and environment",
    "Agriculture et alimentation": "Farming and food",
    "Autre": "Other",
    "Ses ventes baissent.": "Its sales are falling.",
    "Elle perd de l'argent.": "It loses money.",
    "À ce rythme, son argent disponible tient {months} mois.": (
        "At this pace, its cash lasts {months} months."
    ),
    "À ce rythme, son argent disponible tient moins de deux mois.": (
        "At this pace, its cash lasts less than two months."
    ),
    (
        "Elle vaut {years} années de ventes. En moyenne, celles qui en valaient plus de 40 ont "
        "fait bien moins bien que la bourse dans les trois ans."
    ): (
        "It is worth {years} years of sales. On average, those worth more than 40 did much worse "
        "than the stock market over the next three years."
    ),
    "Iris va chercher les jeunes sociétés…": "Iris is getting the young companies…",
    "Pas encore de jeunes sociétés": "No young companies yet",
    "Iris ne va plus chercher les jeunes sociétés.": "Iris no longer looks for young companies.",
    "Une jeune société promet beaucoup et a peu prouvé": (
        "A young company promises a lot and has proved little"
    ),
    (
        "Sur 9 195 entrées en bourse américaines de 1975 à 2021, 60 % valaient moins trois ans "
        "après leur premier jour ({study})."
    ): (
        "Of 9,195 US stock-market arrivals from 1975 to 2021, 60% were worth less three years "
        "after their first day ({study})."
    ),
    "étude de Jay Ritter, université de Floride": "study by Jay Ritter, University of Florida",
    (
        "Une levée de fonds prouve que quelqu'un y a cru, pas que la société réussira. Aucune "
        "liste n'est rangée de la meilleure à la moins bonne."
    ): (
        "Raising money proves that someone believed in it, not that the company will succeed. No "
        "list runs from best to worst."
    ),
    "Tous les domaines": "All fields",
    "Domaine": "Field",
    "Aucune société de ce domaine dans cette liste.": "No company from this field in this list.",
    "Voir {n} sociétés de plus": "Show {n} more companies",
    "Voir la dernière": "Show the last one",
    "En bourse depuis moins de deux ans": "Listed for less than two years",
    "{field} · prospectus du {day}": "{field} · prospectus of {day}",
    "Prospectus officiel": "Official prospectus",
    "Comptes au {end}, sur {n} mois. Cours du {day}.": (
        "Accounts to {end}, over {n} months. Price of {day}."
    ),
    "Déclarations jusqu'au {day}.": "Filings up to {day}.",
    "Déclaration": "Filing",
    "Page du projet": "Project page",
    "créée en {year}": "founded in {year}",
    (
        "Il manque les entrées en bourse en Europe et en Asie, et les levées de fonds déclarées "
        "ailleurs qu'aux États-Unis : aucune source gratuite trouvée ne permet de les montrer à "
        "tout le monde. Les sociétés sans cours en Europe n'apparaissent pas non plus."
    ): (
        "Stock-market arrivals in Europe and Asia are missing, and so is money raised outside the "
        "United States: no free source was found that allows showing them to everyone. Companies "
        "without a price in Europe are not shown either."
    ),
    "inconnu": "unknown",
    "Résultat": "Profit or loss",
    "{change} depuis {month}": "{change} since {month}",
    "Elle n'a rien vendu sur cette période.": "It sold nothing over this period.",
    # Fiche d'un titre d'après ses cours.
    "Ses gains": "Its gains",
    "Une semaine sur vingt": "One week in twenty",
    "il a perdu plus que cela": "it lost more than this",
    "Ces semaines-là": "In those weeks",
    "perte moyenne": "average loss",
    "du {start} au {end}": "from {start} to {end}",
    "Endroit": "Place",
    "Monnaie": "Currency",
    "Plusieurs monnaies": "Several currencies",
    "C'est la monnaie que tu as choisie.": "This is the currency you chose.",
    (
        "Il dépend de cette monnaie même s'il s'achète en euros : si elle perd 10 % et que "
        "rien d'autre ne bouge, il perd 10 % aussi."
    ): (
        "It depends on this currency even if it is bought in euros: if it loses 10% and "
        "nothing else moves, the security loses 10% too."
    ),
    "Un mois": "One month",
    "Six mois": "Six months",
    "Un an": "One year",
    "Fiche": "Sheet",
    "Voir son cours": "See its price",
    "Voir ses comptes": "See its accounts",
    "{day} : {own}, fonds Monde {world}": "{day}: {own}, World fund {world}",
    "Son évolution": "Its performance",
    "Ce titre": "This one",
    "Un fonds Monde": "A World fund",
    "Son cours a fait un saut que rien n'explique le {day} : tout ce qui est avant a été retiré.": (
        "Its price jumped on {day} and nothing explains it: everything before has been removed."
    ),
    "De quoi il dépend": "What it depends on",
    "Son risque": "Its risk",
    "Pas assez de recul pour mesurer son risque": "Not enough history to measure its risk",
    (
        "Il faut un an de cours sans trou. Un chiffre calculé sur moins de temps serait surtout du "
        "hasard."
    ): (
        "It takes a year of prices without a gap. A figure worked out on less time would mostly be "
        "luck."
    ),
    "Mesuré sur {n} semaines. Le passé ne dit pas ce qui va arriver.": (
        "Measured over {n} weeks. The past does not say what will happen."
    ),
    "Ce qu'Iris ne sait pas, et où le trouver": "What Iris does not know, and where to find it",
    "Ses ventes, ses bénéfices et ses dettes : clique sur « Voir ses comptes ».": (
        "Its sales, its profits and its debts: click “See its accounts”."
    ),
    (
        "Ses ventes, ses bénéfices et ses dettes. Ils sont dans son rapport annuel, sur son site. "
        "Sans eux, un cours ne dit pas si l'action est chère."
    ): (
        "Its sales, its profits and its debts. They are in its annual report, on its website. "
        "Without them, a price does not say whether the share is expensive."
    ),
    "Ses frais : {fee} par an, déjà retirés de son cours.": (
        "Its fees: {fee} a year, already taken out of its price."
    ),
    (
        "Ses frais par an. Ils sont retirés de son cours chaque jour : entre deux ETF qui suivent "
        "la même chose, c'est la première différence à regarder."
    ): (
        "Its yearly fees. They are taken out of its price every day: between two ETFs that track "
        "the same thing, it is the first difference to look at."
    ),
    (
        "Dernier cours connu : {day}, converti par Iris au taux officiel. Évolutions d'un vendredi "
        "à l'autre. Ceci n'est pas un conseil."
    ): (
        "Latest known price: {day}, converted by Iris at the official rate. Changes from one "
        "Friday to another. This is not advice."
    ),
    "trop récent": "too recent",
    "fonds Monde : {change}": "World fund: {change}",
    "ceux du fonds Monde": "those of the World fund",
    "rattrapée depuis": "made up since",
    "pas encore rattrapée": "not made up yet",
    "Pire baisse": "Worst fall",
    (
        "Son nom ne dit pas clairement ce qu'il contient, ni de quelles monnaies il dépend. Iris "
        "préfère ne pas deviner."
    ): (
        "Its name does not clearly say what it holds, nor which currencies it depends on. Iris "
        "prefers not to guess."
    ),
    (
        "Cette société est enregistrée dans un pays qui n'est pas forcément celui de son activité. "
        "Iris préfère ne pas deviner de quelle monnaie elle dépend."
    ): (
        "This company is registered in a country that may not be where it does business. Iris "
        "prefers not to guess which currency it depends on."
    ),
    (
        "Il est protégé contre les mouvements des monnaies : il suit ce qu'il contient, presque "
        "comme si tout était en {currency}. Cette protection a un coût."
    ): (
        "It is protected against currency moves: it follows what it holds, almost as if everything "
        "were in {currency}. This protection has a cost."
    ),
    "une seule monnaie": "a single currency",
    (
        "Il dépend de plusieurs monnaies, même s'il s'achète en euros. Si elles baissent, il "
        "baisse aussi."
    ): (
        "It depends on several currencies, even if it is bought in euros. If they fall, it falls "
        "too."
    ),
    (
        "D'après son pays. Une grande société vend dans le monde entier : elle dépend donc aussi "
        "d'autres monnaies."
    ): (
        "Based on its country. A large company sells all over the world, so it also depends on "
        "other currencies."
    ),
    "C'est le fonds Monde auquel Iris compare tout le reste.": (
        "This is the World fund Iris compares everything else with."
    ),
    (
        "Il bouge presque toujours avec le fonds Monde ({share} de ses mouvements) : détenir les "
        "deux n'étale pas le risque."
    ): (
        "It almost always moves with the World fund ({share} of its moves): holding both does not "
        "spread the risk."
    ),
    (
        "{share} de ses mouvements suivent la bourse mondiale. Quand elle a bougé de 1 %, il a "
        "bougé de {beta} % en moyenne."
    ): (
        "{share} of its moves follow the world's stock markets. When they moved by 1%, it moved by "
        "{beta}% on average."
    ),
    (
        "Il ne suit presque pas la bourse mondiale : {share} de ses mouvements seulement. Il peut "
        "donc baisser quand elle monte, et l'inverse."
    ): (
        "It hardly follows the world's stock markets: only {share} of its moves. So it can fall "
        "when they rise, and the other way round."
    ),
    (
        "Rendement comparé au risque (ratio de Sharpe) : {own}, contre {world} pour le fonds "
        "Monde. Cet écart peut n'être que du hasard."
    ): (
        "Return compared with risk (Sharpe ratio): {own}, against {world} for the World fund. This "
        "gap may be nothing but luck."
    ),
    (
        "Rendement comparé au risque (ratio de Sharpe) : {own}, contre {world} pour le fonds "
        "Monde. L'écart est net sur cette période."
    ): (
        "Return compared with risk (Sharpe ratio): {own}, against {world} for the World fund. The "
        "gap is clear over this period."
    ),
    "Pas de cours récent": "No recent price",
    (
        "Iris n'en a pas reçu depuis deux semaines pour ce titre. Un prix plus vieux ne dirait "
        "plus rien."
    ): (
        "Iris has not received any for two weeks for this one. An older price would no longer mean "
        "anything."
    ),
    (
        "Ce fonds multiplie les mouvements de chaque jour, ou parie sur la baisse. Au bout de "
        "quelques semaines, il peut perdre même si la bourse est revenue à son point de départ. Il "
        "n'est pas fait pour être gardé."
    ): (
        "This fund multiplies each day's moves, or bets on a fall. After a few weeks, it can lose "
        "money even if the market is back where it started. It is not made to be kept."
    ),
    (
        "Ses frais et ce qu'il suit sont aussi dans son « document d'informations clés », trois "
        "pages que ton courtier doit te donner avant l'achat."
    ): (
        "Its fees and what it tracks are also in its “key information document”, three pages your "
        "broker must give you before you buy."
    ),
    # Ce que le tri des idées a donné sur le passé.
    (
        "À savoir avant de lire : Iris a refait ce tri sur le passé, mois par mois, de 2012 à "
        "2025. Sur les 104 sociétés américaines trouvées, 48 ont gagné de l'argent en un an, soit "
        "46 %. En prenant des sociétés au hasard, c'était 55 %, et 53 % aux mêmes dates. Sur les "
        "104, 35 seulement ont fait mieux qu'un fonds qui suit les 500 plus grandes. En moyenne, "
        "elles ont fait 16 points de moins que lui (marge d'erreur : de 5 à 26), et une sur cinq a "
        "perdu la moitié de sa valeur. Un demi-point de frais est retiré à chaque achat. Avec les "
        "dividendes, l'écart avec le fonds serait un peu plus grand. Ce sont des sociétés à "
        "étudier, pas de bonnes affaires."
    ): (
        "Before you read: Iris ran this search again on the past, month by month, from 2012 to "
        "2025. Of the 104 US companies it found, 48 made money in a year, or 46%. Picking "
        "companies at random, it was 55%, and 53% on the same dates. Of the 104, only 35 did "
        "better than a fund that tracks the 500 largest. On average they did 16 points worse than "
        "it (margin of error: 5 to 26), and one in five lost half its value. Half a point of costs "
        "is taken off each purchase. With dividends, the gap with the fund would be slightly "
        "wider. These are companies to study, not bargains."
    ),
    (
        "Refait sur le passé, ce tri a donné en moyenne de moins bons résultats qu'un fonds large. "
        "Ce sont des sociétés à étudier, pas de bonnes affaires."
    ): (
        "Run again on the past, this search did worse on average than a broad fund. These are "
        "companies to study, not bargains."
    ),
    (
        "Le tri refait sur le passé n'avait ni les annonces de résultats, ni les autres "
        "déclarations officielles, ni les sociétés des autres pays. Les dividendes ne sont comptés "
        "ni pour ces sociétés, ni pour le fonds."
    ): (
        "The search run on the past had neither these companies' results announcements, nor their "
        "other official filings, nor any company from other countries. Dividends are counted "
        "neither for them nor for the fund."
    ),
}

_CATALOGS: dict[str, dict[str, str]] = {"en": _EN_TRANSLATIONS | COMPANY_TEXTS | FINANCE_TEXTS}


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


def long_date(moment: date) -> str:
    """Date en toutes lettres dans la langue de l'interface : « 24 décembre 2026 »."""
    day = QDate(moment.year, moment.month, moment.day)
    # Le français écrit « 1er mars », mais « 2 mars ».
    is_first = moment.day == 1 and translator.language == DEFAULT_LANGUAGE
    pattern = "d'er' MMMM yyyy" if is_first else "d MMMM yyyy"
    return QLocale(translator.language).toString(day, pattern)


def month_and_year(moment: date) -> str:
    """Mois en toutes lettres dans la langue de l'interface : « novembre 2026 »."""
    day = QDate(moment.year, moment.month, moment.day)
    return QLocale(translator.language).toString(day, "MMMM yyyy")
