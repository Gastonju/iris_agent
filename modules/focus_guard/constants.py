"""Constantes de Focus Guard — aucune valeur magique ailleurs dans le module."""

from __future__ import annotations

from shared import ai_models
from shared.app_paths import app_data_dir

# ─── Stockage ───────────────────────────────────────────────────────────────
# Fichier distinct de `iris_memory.db` : ce n'est ni un consentement ni une
# préférence de module, c'est une donnée du module lui-même.
ACTIVITY_DB_PATH = app_data_dir() / "focus_guard_activity.db"
# Pages et applis marquées « C'est du travail » par l'utilisateur.
WORK_LIST_DB_PATH = app_data_dir() / "focus_guard_work_list.db"
# Fichier vide, présent tant que les notifications système sont coupées par Iris :
# après un arrêt brutal en Deep Work, elles sont ainsi réactivées au lancement suivant.
NOTIFICATIONS_CUT_MARKER_PATH = app_data_dir() / "notifications_cut"
# Nombre maximal d'événements lus pour le journal d'une journée (écran
# "Bilan") — au-delà, les plus anciens de la journée ne sont plus affichés,
# jamais perdus en base.
EVENT_LOG_DISPLAY_LIMIT = 50

# ─── Horaires de bureau ────────────────────────────────────────────────────
# Fenêtre pendant laquelle le mode Libre envoie des alertes par défaut (borne de
# début incluse, fin exclue). Le temps, lui, compte à toute heure (demande de
# Gaston, 2026-12-25), et Pomodoro/Deep Work alertent à toute heure (voir
# `FocusGuard._alerts_allowed`).
WORK_HOURS_START_H = 9
WORK_HOURS_END_H = 20

# ─── Boucle de surveillance ────────────────────────────────────────────────
POLL_INTERVAL_MS = 2_000
# Écart entre deux polls au-delà duquel l'intervalle n'a pas été observé
# (ordinateur en veille, process gelé) : il n'est ni compté ni cumulé.
MAX_POLL_GAP_S = 60

# ─── Seuils de distraction ─────────────────────────────────────────────────
# 5 min de distraction pèse plus pendant un cycle Pomodoro (25 min de travail
# engagé) qu'en usage libre (60 min).
DISTRACTION_THRESHOLD_POMODORO_S = 5 * 60
# Session plus courte que 25 min : le seuil descend à cette fraction de sa durée.
# Un seuil fixe de 5 min ne pouvait jamais être atteint dans une session de 5 min.
POMODORO_THRESHOLD_DIVISOR = 5
DISTRACTION_THRESHOLD_FREE_S = 60 * 60
# Deep Work : rangement après quelques secondes à l'écran, à chaque fois (mode le
# plus strict, sans cooldown ni plafond). Pas 0 : c'est la fenêtre entière du
# navigateur qui est réduite, il faut le temps de rejoindre un onglet de travail.
DISTRACTION_THRESHOLD_DEEP_WORK_S = 15
# En dessous, un bref retour sur une app productive/neutre ne remet pas le
# cumul à zéro (résistant au zapping) ; au-delà, l'épisode est effacé.
DISTRACTION_RECOVERY_S = 3 * 60
# Limites des popups d'alerte, jamais du rangement automatique de Deep Work.
ALERT_COOLDOWN_S = 5 * 60
MAX_ALERTS_PER_SESSION = 3
ACTIVITY_LABEL_MAX_LENGTH = 60
POPUP_AUTO_DISMISS_MS = 10_000
# Durée pendant laquelle une app/un site/une fenêtre mis en pause depuis la
# popup d'alerte ("Ignorer") n'en redéclenche aucune (voir
# `FocusGuard.snooze_alerts_for`).
ALERT_SNOOZE_MINUTES = 30

# ─── Scope "site" pour l'option "Ignorer" de la popup d'alerte ────────────
# Sites dont le libellé niveau 1 (`activity_label`) est le titre de la page
# — jamais un nom d'app fixe, voir `categorize()` — donc change à chaque
# vidéo/page. Sans ça, "ignorer cette fenêtre" ne mettrait en pause qu'une
# vidéo précise ; `site_scope_label()` (detector.py) permet à la popup de
# proposer en plus "ignorer tout {site}".
SITE_SCOPE_KEYWORDS: dict[str, str] = {
    "youtube": "YouTube",
    "twitch": "Twitch",
    "vimeo": "Vimeo",
}
# Pages de ces sites sans contenu précis (fil d'actualité, abonnements) : elles ne
# servent pas à travailler, et l'IA, faute de titre parlant, les jugeait légitimes.
SITE_FEED_PAGES: frozenset[str] = frozenset(
    {"abonnements", "subscriptions", "shorts", "tendances", "trending"}
)

# ─── Fenêtres utilitaires sans contenu observable ──────────────────────────
# Chrome/Edge (Chromium) ouvrent une fenêtre flottante "Picture-in-picture"
# quand on quitte un onglet qui joue une vidéo pour un autre (ex. deux
# onglets YouTube) — cette fenêtre devient alors la fenêtre Windows au
# premier plan (`GetForegroundWindow`), masquant l'onglet réellement
# regardé. Son titre ne porte aucune information de contenu : la classer
# créerait un angle mort permanent (jugée "légitime" par défaut, voir le
# prompt Groq, puis mise en cache — plus aucune alerte tant qu'elle reste
# au premier plan). `is_ignorable_window()` (detector.py) fait ignorer
# entièrement le poll plutôt que de la classer (retour de Gaston,
# 2026-12-15 : vidéo clairement distrayante jamais détectée après bascule
# entre deux onglets YouTube). Match exact (pas une sous-chaîne) : un titre
# de page légitime pourrait contenir ces mots sans être cette fenêtre.
IGNORED_WINDOW_TITLES: frozenset[str] = frozenset({"picture-in-picture", "picture in picture"})
# Écran de verrouillage de Windows : personne n'est devant l'ordinateur.
LOCK_SCREEN_PROCESS_NAME = "lockapp.exe"

# ─── Pomodoro ───────────────────────────────────────────────────────────────
POMODORO_WORK_MIN = 25
POMODORO_SHORT_BREAK_MIN = 5
POMODORO_LONG_BREAK_MIN = 15
# Un cycle = ce nombre de sessions de travail, puis une pause longue.
POMODORO_SESSIONS_PER_CYCLE = 4
# Cycles enchaînés avant de demander à l'utilisateur s'il continue.
POMODORO_CYCLES = 1
POMODORO_MAX_COUNT = 12

# ─── Rappel de pause ────────────────────────────────────────────────────────
# Rappel récurrent (pas un popup unique) tant qu'aucune pause n'est prise,
# voir `FocusGuard._maybe_trigger_break_reminder`. Entièrement désactivé en
# mode Pomodoro (sa propre pacing suffit, et une session volontairement
# longue ne doit pas être interrompue). `_S` (secondes), pas seulement
# `_MIN`, pour que `dev_fast_mode.py` puisse le raccourcir comme les autres
# délais de test rapide (`DISTRACTION_THRESHOLD_POMODORO_S`...).
BREAK_REMINDER_INTERVAL_MIN = 60
BREAK_REMINDER_INTERVAL_S = BREAK_REMINDER_INTERVAL_MIN * 60

# ─── Classification IA (niveau 2, Groq texte) ──────────────────────────────
# Temps passé sur une fenêtre inconnue avant de demander son verdict : assez
# court pour que le bilan suive en direct, assez long pour ignorer les fenêtres
# seulement traversées.
AI_CLASSIFICATION_DELAY_S = 10
# Une personne a 50 demandes par jour pour tous les modules (`relay/worker.mjs`). Le jour du
# relais finit à minuit UTC, celui-ci à minuit ici : au pire, deux fois ce nombre dans un même
# jour du relais, donc toujours 20 demandes au moins pour le reste d'Iris.
AI_MAX_DAILY_REQUESTS = 15
# Attente demandée par l'IA : jusque-là sa limite de la minute, au-delà celle du jour.
AI_SHORT_WAIT_S = 60
GROQ_TEXT_MODEL = ai_models.GROQ_TEXT_MODEL
GROQ_TIMEOUT_S = 10
# Les modèles GPT-OSS n'ont pas de `reasoning_effort="none"` (contrairement à
# Qwen) : même au minimum ("low"), ils consomment un nombre variable de
# tokens de raisonnement caché (observé entre 3 et 23 sur ce modèle) avant
# d'écrire la réponse visible, qui comptent dans `max_completion_tokens` même
# si `include_reasoning=False` les masque du texte retourné. Vérifié en
# conditions réelles (2026-10-16) : 5 (valeur initiale) coupe systématiquement
# la réponse avant OUI/NON (`finish_reason="length"`, contenu vide) ; 60
# passe de façon fiable sur plusieurs cas réels, marge confortable au-delà
# du raisonnement observé.
GROQ_MAX_RESPONSE_TOKENS = 60

# ─── Catégorisation niveau 1 (local, gratuit) ──────────────────────────────
# Une fenêtre sans correspondance tombe en `ActivityCategory.UNKNOWN` et devient
# candidate à l'arbitrage IA (niveau 2) — volontairement pas de 3e liste
# "ambiguë" : YouTube, Vimeo, Twitch, Discord, WhatsApp... servent aussi bien à
# travailler qu'à se distraire, l'IA tranche d'après le titre.

# Nom sous lequel Iris se voit, installée ou lancée par Python : celui de son programme.
IRIS_PROCESS_NAME = "iris-agent"
IRIS_NAME = "Iris"

# Applications de bureau de travail, reconnues au nom exact du processus (aucun
# faux positif par sous-chaîne). Jamais distrayantes, même si leur titre cite un
# site distrayant (classeur "Netflix - valorisation", message Slack...).
# Les noms Linux (sans suffixe `.exe`) cohabitent avec les noms Windows, même
# convention que `BROWSER_PROCESS_NAMES` ci-dessous.
WORK_APPS: dict[str, str] = {
    # Un seul nom pour toutes ses fenêtres : leurs titres changent avec l'écran et la langue.
    IRIS_PROCESS_NAME: IRIS_NAME,
    # Développement.
    "code.exe": "VS Code",
    "code": "VS Code",
    "cursor.exe": "Cursor",
    "devenv.exe": "Visual Studio",
    "pycharm64.exe": "PyCharm",
    "pycharm": "PyCharm",
    "idea64.exe": "IntelliJ IDEA",
    "rstudio.exe": "RStudio",
    "notepad++.exe": "Notepad++",
    "windowsterminal.exe": "Terminal",
    "powershell.exe": "Terminal",
    "pwsh.exe": "Terminal",
    "cmd.exe": "Terminal",
    # Bureautique et lecture.
    "excel.exe": "Excel",
    "winword.exe": "Word",
    "powerpnt.exe": "PowerPoint",
    "msaccess.exe": "Access",
    "mspub.exe": "Publisher",
    "onenote.exe": "OneNote",
    "outlook.exe": "Outlook",
    "olk.exe": "Outlook",
    "soffice.bin": "LibreOffice",
    "notepad.exe": "Bloc-notes",
    "notion.exe": "Notion",
    "obsidian.exe": "Obsidian",
    "acrobat.exe": "Adobe Acrobat",
    "acrord32.exe": "Adobe Acrobat",
    "sumatrapdf.exe": "SumatraPDF",
    "explorer.exe": "Explorateur de fichiers",
    # "dolphin" volontairement absent : nom de process partagé avec
    # l'émulateur GameCube/Wii du même nom sur Linux.
    "nautilus": "Explorateur de fichiers",
    "thunar": "Explorateur de fichiers",
    "nemo": "Explorateur de fichiers",
    "pcmanfm": "Explorateur de fichiers",
    "konsole": "Terminal",
    "xterm": "Terminal",
    # Données et finance.
    "pbidesktop.exe": "Power BI",
    "tableau.exe": "Tableau",
    "matlab.exe": "MATLAB",
    "tws.exe": "Trader Workstation",
    # Communication et assistants.
    "teams.exe": "Teams",
    "ms-teams.exe": "Teams",
    "slack.exe": "Slack",
    "zoom.exe": "Zoom",
    "zoom": "Zoom",
    "claude.exe": "Claude",
}

# Sites et outils, recherchés comme sous-chaîne (insensible à la casse) dans le
# processus ou le titre ; valeur = nom affiché dans les alertes et le bilan.
# Reconnus à leur nom, pas à leur adresse : un onglet s'intitule "… · GitHub",
# "Netflix" ou "Instagram - Google Chrome", sans domaine (constaté sur les logs
# de Gaston, 2026-12-15 puis 2026-12-22). Si plusieurs mots-clés apparaissent,
# le plus à droite l'emporte : le nom du site termine le titre ("Netflix (NFLX) -
# Yahoo Finance" est une recherche, pas une soirée série).
PRODUCTIVE_KEYWORDS: dict[str, str] = {
    "visual studio code": "VS Code",
    "vscode": "VS Code",
    "pycharm": "PyCharm",
    "jupyter": "Jupyter",
    "gnome-terminal": "Terminal",
    "calculator": "Calculatrice",
    "acrobat": "Adobe Acrobat",
    "foxit reader": "Foxit Reader",
    "sumatrapdf": "SumatraPDF",
    # Développement et études.
    "github": "GitHub",
    "gitlab": "GitLab",
    "stack overflow": "Stack Overflow",
    "stackoverflow.com": "Stack Overflow",
    "— python 3": "Documentation Python",
    "docs.python.org": "Documentation Python",
    "leetcode": "LeetCode",
    "kaggle": "Kaggle",
    "overleaf": "Overleaf",
    "coursera": "Coursera",
    "openclassrooms": "OpenClassrooms",
    "khan academy": "Khan Academy",
    "moodle": "Moodle",
    # Finance.
    "tradingview": "TradingView",
    "yahoo finance": "Yahoo Finance",
    "investing.com": "Investing.com",
    "bloomberg": "Bloomberg",
    "boursorama": "Boursorama",
    "quantconnect": "QuantConnect",
    "interactive brokers": "Interactive Brokers",
    # Assistants.
    "chatgpt": "ChatGPT",
    " - claude": "Claude",
    "google gemini": "Gemini",
    "perplexity": "Perplexity",
    "deepl": "DeepL",
    # Bureautique en ligne.
    "google docs": "Google Docs",
    "google sheets": "Google Sheets",
    "google slides": "Google Slides",
    "google drive": "Google Drive",
    "google agenda": "Google Agenda",
    "google calendar": "Google Agenda",
    "google meet": "Google Meet",
    "microsoft word": "Word",
    "microsoft excel": "Excel",
    "microsoft powerpoint": "PowerPoint",
    "- outlook": "Outlook",
    "onenote": "OneNote",
    "onedrive": "OneDrive",
    "sharepoint": "SharePoint",
    "| notion": "Notion",
    "- canva": "Canva",
    "figma": "Figma",
    "trello": "Trello",
    # Communication professionnelle : noms précis, jamais "teams" ou "slack"
    # seuls, qui matcheraient aussi un titre hors contexte.
    "microsoft teams": "Teams",
    "- slack": "Slack",
    "zoom.us": "Zoom",
    # Gaston : consultation de mail et réseau professionnel jugés productifs
    # pour lui, pas candidats à l'arbitrage IA (qui classait "Fil d'actualité
    # LinkedIn" en distraction — trop strict pour son usage réel).
    "gmail": "Gmail",
    "linkedin": "LinkedIn",
}

# ─── Fermeture depuis la popup d'alerte ────────────────────────────────────
# Processus reconnus comme navigateur : reçoivent Ctrl+W (ferme l'onglet
# courant) au lieu d'une fermeture de fenêtre complète (fermerait tous les
# autres onglets ouverts dedans — voir `window_actions.py`). Noms Windows
# (suffixe `.exe`, `psutil.Process.name()`) ET Linux (`psutil` rapporte le
# nom sans suffixe sur cet OS) côte à côte dans le même ensemble : la
# comparaison dans `window_actions.py` est partagée entre les deux
# implémentations, pas dupliquée par OS.
BROWSER_PROCESS_NAMES: frozenset[str] = frozenset(
    {
        "chrome.exe",
        "msedge.exe",
        "firefox.exe",
        "opera.exe",
        "brave.exe",
        "vivaldi.exe",
        "chrome",
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "firefox",
        "firefox-esr",
        "microsoft-edge",
        "microsoft-edge-stable",
        "opera-browser",
        "brave-browser",
        "vivaldi-bin",
    }
)

DISTRACTING_KEYWORDS: dict[str, str] = {
    # Réseaux sociaux.
    "instagram": "Instagram",
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "twitter.com": "X",
    " / x - ": "X",
    "• threads": "Threads",
    "snapchat": "Snapchat",
    "bereal": "BeReal",
    "pinterest": "Pinterest",
    "tumblr": "Tumblr",
    "reddit": "Reddit",
    "9gag": "9GAG",
    "imgur": "Imgur",
    # Streaming vidéo.
    "netflix": "Netflix",
    "prime video": "Prime Video",
    "primevideo": "Prime Video",
    "disney+": "Disney+",
    "crunchyroll": "Crunchyroll",
    "hbo max": "HBO Max",
    "paramount+": "Paramount+",
    "apple tv+": "Apple TV+",
    "tf1+": "TF1+",
    "6play": "6play",
    "movix": "Movix",
    "cinehub": "Cinehub",
    "anime-sama": "Anime-Sama",
    "voiranime": "VoirAnime",
    "french stream": "French Stream",
    "french-stream": "French Stream",
    "wiflix": "Wiflix",
    "coflix": "Coflix",
    "papadustream": "Papadustream",
    "en streaming": "Streaming",
    "vostfr": "Streaming",
    # Jeux et lanceurs.
    "steam.exe": "Steam",
    "steam": "Steam",  # client Linux officiel : nom de process sans suffixe
    "epicgameslauncher": "Epic Games",
    "battle.net": "Battle.net",
    "riotclient": "Riot Games",
    "eadesktop": "EA",
    "ubisoftconnect": "Ubisoft Connect",
    "goggalaxy": "GOG Galaxy",
    "leagueclient": "League of Legends",
    "valorant": "Valorant",
    "fortniteclient": "Fortnite",
    "minecraft": "Minecraft",
    "roblox": "Roblox",
    "rocketleague": "Rocket League",
    "cs2.exe": "Counter-Strike 2",
    "dota2.exe": "Dota 2",
    "overwatch.exe": "Overwatch",
    "r5apex": "Apex Legends",
    "gta5.exe": "GTA V",
    "xboxapp.exe": "Xbox",
    "xbox console companion": "Xbox",
    "chess.com": "Chess.com",
    "lichess": "Lichess",
    "crazygames": "CrazyGames",
    # Achats.
    "vinted": "Vinted",
    "leboncoin": "Leboncoin",
    "aliexpress": "AliExpress",
}
