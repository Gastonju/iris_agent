"""Constantes de Focus Guard — aucune valeur magique ailleurs dans le module."""

from __future__ import annotations

from shared.app_paths import app_data_dir

# ─── Stockage ───────────────────────────────────────────────────────────────
# Fichier distinct de `iris_memory.db` : ce n'est ni un consentement ni une
# préférence de module, c'est une donnée du module lui-même.
ACTIVITY_DB_PATH = app_data_dir() / "focus_guard_activity.db"
# Nombre maximal d'événements lus pour le journal d'une journée (écran
# "Bilan") — au-delà, les plus anciens de la journée ne sont plus affichés,
# jamais perdus en base.
EVENT_LOG_DISPLAY_LIMIT = 50

# ─── Horaires de bureau ────────────────────────────────────────────────────
# Fenêtre pendant laquelle la surveillance tourne par défaut (borne de début
# incluse, fin exclue). En dehors : seul un override manuel réactive Focus
# Guard (voir `FocusGuard.set_surveillance_override`) — le Pomodoro, lui,
# n'est jamais soumis à cette plage (voir `FocusGuard._poll`).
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
DISTRACTION_THRESHOLD_FREE_S = 60 * 60
# Deep Work : alerte quasi immédiate, aucun temps de grâce (mode le plus
# strict, l'utilisateur l'active justement pour ça).
DISTRACTION_THRESHOLD_DEEP_WORK_S = 0
# En dessous, un bref retour sur une app productive/neutre ne remet pas le
# cumul à zéro (résistant au zapping) ; au-delà, l'épisode est effacé.
DISTRACTION_RECOVERY_S = 3 * 60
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

# ─── Pomodoro ───────────────────────────────────────────────────────────────
POMODORO_WORK_MIN = 25
POMODORO_SHORT_BREAK_MIN = 5
POMODORO_LONG_BREAK_MIN = 15
POMODORO_CYCLES_BEFORE_LONG_BREAK = 4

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
AI_CLASSIFICATION_DELAY_S = 4
# `llama-3.3-70b-versatile` (modèle utilisé par un cycle précédent) a été
# retiré par Groq le 16/08/2026 — revérifié le 15/10/2026 sur
# console.groq.com/docs/deprecations. `openai/gpt-oss-120b` est le modèle de
# remplacement recommandé encore en production (l'autre suggestion,
# `qwen/qwen3.6-27b`, est elle-même dépréciée depuis le 14/09/2026).
GROQ_TEXT_MODEL = "openai/gpt-oss-120b"
GROQ_TIMEOUT_S = 10
GROQ_MAX_RETRIES = 0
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

# ─── Mots-clés de catégorisation (niveau 1, local, gratuit) ────────────────
# Clé = sous-chaîne recherchée (insensible à la casse) dans le process ou le
# titre de fenêtre ; valeur = nom affiché dans les alertes/le bilan.
# Un titre/process sans correspondance tombe en `ActivityCategory.UNKNOWN` et
# devient candidat à l'arbitrage IA (niveau 2) — volontairement pas de 3e
# liste "ambiguë" séparée : YouTube/Vimeo/Twitch n'ayant par construction
# aucune correspondance ici, ils y tombent déjà (YAGNI).
# Processus Windows (suffixe `.exe`) et Linux (nom nu, `psutil` ne rapporte
# jamais le suffixe sur cet OS) cohabitent dans les mêmes dict — même
# convention que `BROWSER_PROCESS_NAMES` ci-dessous, pas de liste par OS.
# Pas de couverture pour les applis sans équivalent Linux réel (suite
# Microsoft Office, Xbox Console Companion...) : ajouter un mot-clé mort
# serait un YAGNI inversé.
PRODUCTIVE_KEYWORDS: dict[str, str] = {
    "visual studio code": "VS Code",
    "vscode": "VS Code",
    "pycharm": "PyCharm",
    "cmd.exe": "Terminal",
    "powershell": "Terminal",
    "windowsterminal": "Terminal",
    "gnome-terminal": "Terminal",
    "konsole": "Terminal",
    "xterm": "Terminal",
    "github.com": "GitHub",
    "stackoverflow.com": "Stack Overflow",
    "docs.python.org": "Documentation Python",
    "jupyter": "Jupyter",
    "explorer.exe": "Explorateur de fichiers",
    # "dolphin" volontairement absent : nom de process partagé avec
    # l'émulateur GameCube/Wii du même nom sur Linux — l'ajouter créerait un
    # faux-positif "productif" pour une appli en réalité distrayante.
    "nautilus": "Explorateur de fichiers",
    "thunar": "Explorateur de fichiers",
    "nemo": "Explorateur de fichiers",
    "pcmanfm": "Explorateur de fichiers",
    "calculator": "Calculatrice",
    "acrobat": "Adobe Acrobat",
    "foxit reader": "Foxit Reader",
    "sumatrapdf": "SumatraPDF",
    "overleaf": "Overleaf",
    "leetcode.com": "LeetCode",
    "notion.so": "Notion",
    # Suite Microsoft Office (desktop).
    "excel": "Excel",
    "winword": "Word",
    "powerpnt": "PowerPoint",
    "msaccess": "Access",
    "mspub": "Publisher",
    "outlook": "Outlook",
    "onenote": "OneNote",
    "onedrive": "OneDrive",
    "sharepoint.com": "SharePoint",
    # Google Workspace (web, mots-clés = domaine car toujours présent dans le
    # titre d'onglet, même convention que gmail.com ci-dessous).
    "docs.google.com": "Google Docs",
    "sheets.google.com": "Google Sheets",
    "slides.google.com": "Google Slides",
    "drive.google.com": "Google Drive",
    "calendar.google.com": "Google Calendar",
    "meet.google.com": "Google Meet",
    # Outils de communication professionnelle (visio/chat d'équipe) : clés
    # précises (process ou domaine), pas de sous-chaîne nue ("teams",
    # "slack") qui matcherait aussi un titre hors contexte pro.
    "teams.exe": "Teams",
    "teams.microsoft.com": "Teams",
    "app.slack.com": "Slack",
    "zoom.exe": "Zoom",
    "zoom.us": "Zoom",
    "zoom": "Zoom",  # client Linux officiel : nom de process sans suffixe
    # Gaston : consultation de mail et réseau professionnel jugés productifs
    # pour lui, pas candidats à l'arbitrage IA (qui classait "Fil d'actualité
    # LinkedIn" en distraction — trop strict pour son usage réel).
    "gmail.com": "Gmail",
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

# Sites reconnus à leur nom, pas à leur adresse : le titre réel de l'onglet est
# "Instagram - Google Chrome" ou "Netflix", sans domaine (constaté sur les logs
# de Gaston, 2026-12-15 puis 2026-12-22). L'ordre compte : le premier mot-clé
# trouvé donne le nom affiché.
DISTRACTING_KEYWORDS: dict[str, str] = {
    "instagram": "Instagram",
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "twitter.com": "X",
    " / x - ": "X",
    "reddit": "Reddit",
    "9gag": "9GAG",
    # Streaming vidéo.
    "netflix": "Netflix",
    "prime video": "Prime Video",
    "primevideo": "Prime Video",
    "disney+": "Disney+",
    "crunchyroll": "Crunchyroll",
    "hbo max": "HBO Max",
    "movix": "Movix",
    "cinehub": "Cinehub",
    "en streaming": "Streaming",
    "vostfr": "Streaming",
    # Jeux.
    "steam.exe": "Steam",
    "steam": "Steam",  # client Linux officiel : nom de process sans suffixe
    "epicgameslauncher": "Epic Games",
    "leagueclient": "League of Legends",
    "valorant": "Valorant",
    "fortniteclient": "Fortnite",
    "xboxapp.exe": "Xbox",
    "xbox console companion": "Xbox",
}

# Applications dont le contenu est toujours du travail, même si le nom d'un
# site distrayant apparaît dans le titre (nom de fichier, de dossier...).
WORK_APP_PROCESSES: frozenset[str] = frozenset(
    {"code.exe", "code", "pycharm64.exe", "pycharm", "excel.exe", "winword.exe", "powerpnt.exe"}
)
