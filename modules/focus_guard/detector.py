"""Détection de distraction : logique pure, sans interface ni Win32.

Deux étages : `categorize()` (niveau 1, mots-clés locaux, gratuit, à chaque
poll) catégorise une fenêtre ; `DistractionDetector` cumule le temps passé en
catégorie distrayante/inconnue, de façon résistante au zapping entre deux
applications distrayantes (seule une reprise productive prolongée efface
l'épisode). La confirmation par IA (niveau 2) des fenêtres `UNKNOWN` vit dans
`use_cases/classify_activity.py`, pas ici.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from modules.focus_guard import constants
from modules.focus_guard.entities.activity_summary import DailySummary
from modules.focus_guard.window_watcher import ActiveWindow
from shared.i18n import tr

# Chrome (et d'autres apps à badge, type Outlook/Slack) préfixe le titre de
# fenêtre par un compteur de notifications non lues ("(15631) Titre de la
# vidéo - YouTube") dès qu'un onglet épinglé Gmail en a — sans rapport avec
# l'activité observée, à retirer avant d'afficher le libellé.
_LEADING_BADGE_COUNT_RE = re.compile(r"^\(\d+\)\s*")
_TITLE_SEPARATOR_RE = re.compile(r"\s+[-–—]\s+")
# Edge : "YouTube et 3 autres pages - Personnel - Microsoft Edge".
_OTHER_TABS_RE = re.compile(r"\s+(?:et|and)\s+\d+\s+\D+$")
_EDGE_TITLE_SUFFIX = "edge"


class ActivityCategory(StrEnum):
    """Verdict niveau 1 (mots-clés) pour une fenêtre observée."""

    PRODUCTIVE = "productive"
    DISTRACTING = "distracting"
    UNKNOWN = "unknown"


def _site_without_content(title: str) -> str | None:
    """Nom du site vidéo si l'onglet montre son accueil ou un fil, sans contenu précis.

    "YouTube - Google Chrome" ou "Abonnements - YouTube - …", mais pas
    "Titre de la vidéo - YouTube - …", que l'IA juge d'après son titre.

    Args:
        title: Titre complet de la fenêtre.

    Returns:
        Le nom du site (`SITE_SCOPE_KEYWORDS`), ou `None`.
    """
    segments = _TITLE_SEPARATOR_RE.split(_LEADING_BADGE_COUNT_RE.sub("", title.strip()))
    if segments[0].lower() in constants.SITE_FEED_PAGES:
        segments = segments[1:]
    if not segments:
        return None
    site = _OTHER_TABS_RE.sub("", segments[0])
    # Après le nom du site, seulement le navigateur (et le profil, sous Edge) :
    # "YouTube - Recherche Google - Google Chrome" n'est pas YouTube.
    max_suffixes = 2 if segments[-1].lower().endswith(_EDGE_TITLE_SUFFIX) else 1
    if site not in constants.SITE_SCOPE_KEYWORDS.values() or len(segments) - 1 > max_suffixes:
        return None
    return site


def _match_keyword(window: ActiveWindow) -> tuple[ActivityCategory, str] | None:
    """Reconnaissance niveau 1 d'une fenêtre : `(catégorie, nom affiché)`, ou `None`.

    Une application de travail (`WORK_APPS`) l'est quel que soit son titre.
    Sinon, parmi les mots-clés présents, le plus à droite l'emporte : le nom du
    site termine le titre d'un onglet. En dernier recours, l'accueil d'un site
    vidéo est une distraction (voir `_site_without_content`).
    """
    process = window.process_name.lower()
    if process in constants.WORK_APPS:
        return ActivityCategory.PRODUCTIVE, constants.WORK_APPS[process]
    haystack = f"{process} {window.title}".lower()
    matches = [
        (haystack.rfind(keyword), category, display_name)
        for category, keywords in (
            (ActivityCategory.DISTRACTING, constants.DISTRACTING_KEYWORDS),
            (ActivityCategory.PRODUCTIVE, constants.PRODUCTIVE_KEYWORDS),
        )
        for keyword, display_name in keywords.items()
        if keyword in haystack
    ]
    if not matches:
        site = _site_without_content(window.title)
        return None if site is None else (ActivityCategory.DISTRACTING, site)
    _, category, display_name = max(matches, key=lambda match: match[0])
    return category, display_name


def categorize(window: ActiveWindow) -> ActivityCategory:
    """Catégorise une fenêtre par mots-clés (niveau 1, local, gratuit).

    Une fenêtre sans aucune correspondance tombe en `UNKNOWN` — candidate
    naturelle à l'arbitrage IA (niveau 2), sans liste "ambiguë" séparée (ex. une
    vidéo YouTube, jugée d'après son titre).

    Args:
        window: Fenêtre active observée.

    Returns:
        La catégorie niveau 1.
    """
    match = _match_keyword(window)
    return ActivityCategory.UNKNOWN if match is None else match[0]


def site_scope_label(window: ActiveWindow) -> str | None:
    """Nom du site pour une fenêtre dont `activity_label` est un titre de page variable.

    Une vidéo YouTube/Twitch/Vimeo tombe en `UNKNOWN` (voir `categorize()`)
    donc son libellé est le titre de la vidéo/page, différent à chaque
    fois — inutilisable comme scope "ignorer tout ce site" dans la popup
    d'alerte. `None` si la fenêtre n'appartient à aucun de ces sites : son
    libellé niveau 1 est déjà stable, pas besoin d'un second scope distinct.

    Args:
        window: Fenêtre active observée.

    Returns:
        Le nom d'affichage du site, ou `None`.
    """
    haystack = f"{window.process_name} {window.title}".lower()
    for keyword, display_name in constants.SITE_SCOPE_KEYWORDS.items():
        if keyword in haystack:
            return display_name
    return None


def is_ignorable_window(window: ActiveWindow) -> bool:
    """Indique si `window` est une vue utilitaire sans contenu observable.

    Voir `constants.IGNORED_WINDOW_TITLES` (ex. "Picture-in-picture" de
    Chrome/Edge) : `FocusGuard._poll` ignore entièrement le poll dans ce cas,
    plutôt que de catégoriser/classer une fenêtre qui ne reflète pas ce que
    l'utilisateur regarde réellement.

    Args:
        window: Fenêtre active observée.

    Returns:
        `True` si le titre (exact, insensible à la casse) correspond à une
        fenêtre utilitaire connue.
    """
    return window.title.strip().lower() in constants.IGNORED_WINDOW_TITLES


def is_lock_screen(window: ActiveWindow) -> bool:
    """Indique si `window` est l'écran de verrouillage : l'utilisateur est parti.

    Args:
        window: Fenêtre active observée.

    Returns:
        `True` pour l'écran de verrouillage de Windows.
    """
    return window.process_name.lower() == constants.LOCK_SCREEN_PROCESS_NAME


def _truncate_label(label: str) -> str:
    """Tronque un libellé à `ACTIVITY_LABEL_MAX_LENGTH`, avec une ellipse."""
    if len(label) <= constants.ACTIVITY_LABEL_MAX_LENGTH:
        return label
    return label[: constants.ACTIVITY_LABEL_MAX_LENGTH - 1].rstrip() + "…"


def activity_key(window: ActiveWindow) -> str:
    """Ce qui distingue une activité d'une autre : c'est sous ce nom qu'un verdict IA est gardé.

    Préfère le nom d'affichage du mot-clé matché (ex. "Instagram" plutôt que
    "chrome"), sinon le titre de fenêtre nettoyé, sinon le process brut. Jamais
    coupé : deux pages dont les titres commencent pareil partageraient sinon
    leur verdict.

    Args:
        window: Fenêtre active observée.

    Returns:
        Le nom complet de l'activité.
    """
    match = _match_keyword(window)
    if match is not None:
        return match[1]
    return _LEADING_BADGE_COUNT_RE.sub("", window.title.strip()) or window.process_name


def activity_label(window: ActiveWindow) -> str:
    """Construit un libellé lisible pour une fenêtre (alertes, bilan).

    Args:
        window: Fenêtre active observée.

    Returns:
        Son `activity_key`, jamais plus long que `ACTIVITY_LABEL_MAX_LENGTH`.
    """
    return _truncate_label(activity_key(window))


def work_key(window: ActiveWindow) -> str:
    """Ce que retient « C'est du travail » : la page dans un navigateur, sinon toute l'appli.

    Pas le site entier : une page d'analyse de l'action Netflix est du travail,
    pas Netflix. Le titre d'une appli, lui, change sans cesse (salon Discord...).

    Args:
        window: Fenêtre active observée.

    Returns:
        Le titre de la page sans ses compteurs (notifications, onglets d'Edge),
        ou le nom du process de l'appli.
    """
    process = window.process_name.lower()
    if process not in constants.BROWSER_PROCESS_NAMES:
        return process.removesuffix(".exe")
    title = _LEADING_BADGE_COUNT_RE.sub("", window.title.strip())
    if not title.lower().endswith(_EDGE_TITLE_SUFFIX):
        return title
    return " - ".join(
        _OTHER_TABS_RE.sub("", segment) for segment in _TITLE_SEPARATOR_RE.split(title)
    )


def is_within_work_hours(
    moment: datetime,
    start_h: int = constants.WORK_HOURS_START_H,
    end_h: int = constants.WORK_HOURS_END_H,
) -> bool:
    """Indique si `moment` tombe dans une plage horaire de bureau.

    Args:
        moment: Horodatage à vérifier.
        start_h: Heure de début, incluse (défaut : `constants.WORK_HOURS_START_H`).
        end_h: Heure de fin, exclue (défaut : `constants.WORK_HOURS_END_H`).

    Returns:
        `True` si `moment` tombe dans `[start_h, end_h)`.
    """
    return start_h <= moment.hour < end_h


# Traduits à l'affichage : la langue peut changer pendant qu'Iris tourne.
_ALERT_TITLES: tuple[str, ...] = ("Sur {x}", "Toujours sur {x}", "Dernier rappel")
_ALERT_PHRASES: tuple[str, ...] = (
    "On se remet au travail ?",
    "Ça continue. Ferme cet onglet et reprends.",
    "Stop, retourne au travail maintenant.",
)


@dataclass(frozen=True)
class DistractionAlert:
    """Alerte de distraction brute, sans texte déjà mis en forme (voir `build_alert_message`).

    Attributes:
        app_label: Libellé de l'application distrayante (`activity_label`).
        site_scope: Site navigateur si disponible (ex. "YouTube"), sinon
            `None` — affiché à la place de `app_label` quand présent.
        work_key: Page ou appli à retenir si c'est du travail (voir `work_key`).
        total_s: Secondes de distraction cumulées sur l'app/le site courant.
        level: Palier d'intensité du rappel, déjà capé au dernier palier (0-2).
    """

    app_label: str
    site_scope: str | None
    work_key: str
    total_s: int
    level: int


def format_duration(seconds: int) -> str:
    """Formate une durée en secondes/minutes/heures selon sa grandeur.

    Nécessaire pour rester lisible aussi bien en test rapide (secondes,
    voir `scripts/dev_focus_guard.py --fast`) qu'en usage réel (minutes à
    heures) — "0 min" serait trompeur pour une distraction de quelques
    secondes. Publique (pas de `_`) : réutilisée par `pomodoro.py` pour les
    messages de changement de phase (DRY, un seul formateur de durée).

    Args:
        seconds: Durée en secondes.

    Returns:
        Un libellé court ("45 s", "12 min" ou "1 h 30").
    """
    if seconds < 60:
        return f"{seconds} s"
    minutes, _ = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} min"
    hours, remaining_minutes = divmod(minutes, 60)
    return f"{hours} h {remaining_minutes:02d}"


def build_alert_message(label: str, site_scope: str | None, level: int) -> tuple[str, str]:
    """Construit le titre et la phrase d'une alerte, plus directs à chaque rappel.

    Args:
        label: Libellé de l'application distrayante (`activity_label`).
        site_scope: Site navigateur si disponible (ex. "YouTube"), sinon
            `None` — affiché à la place de `label` quand présent (plus
            précis que le titre d'onglet, qui change à chaque vidéo).
        level: Palier d'intensité du rappel (0 = le premier).

    Returns:
        Le couple (titre, phrase), dont le ton s'intensifie jusqu'au dernier palier.
    """
    index = min(level, len(_ALERT_TITLES) - 1)
    x = site_scope if site_scope is not None else label
    return tr(_ALERT_TITLES[index]).format(x=x), tr(_ALERT_PHRASES[index])


def build_put_away_message(name: str) -> tuple[str, str]:
    """Construit le titre et la phrase affichés quand Deep Work range deux fois la même page.

    Args:
        name: Site ou application rangé.

    Returns:
        Le couple (titre, phrase).
    """
    return (
        tr("Encore {name} ?").format(name=name),
        tr("Tu en as besoin pour travailler ? Iris s'en souviendra."),
    )


def build_end_of_day_summary_message(summary: DailySummary) -> tuple[str, str]:
    """Construit le titre et la phrase du popup récapitulatif de fin de journée.

    Args:
        summary: Bilan du jour (voir `FocusGuard.daily_summary`).

    Returns:
        Le couple (titre, phrase) : temps productif/distrayant et alertes du jour.
    """
    title = tr("Journée terminée")
    if summary.tracked_seconds == 0:
        return title, tr("Aucune activité suivie aujourd'hui.")
    phrase = tr(
        "{productive} de concentration, {distracting} de distraction "
        "({percent} % de concentration, {alerts} alerte(s))."
    )
    return title, phrase.format(
        productive=format_duration(summary.productive_seconds),
        distracting=format_duration(summary.distracting_seconds),
        percent=summary.concentration_pct,
        alerts=summary.alert_count,
    )


def build_break_reminder_message(streak_seconds: int) -> tuple[str, str]:
    """Construit le titre et la phrase du popup de rappel de pause.

    Args:
        streak_seconds: Durée de travail continu sans pause.

    Returns:
        Le couple (titre, phrase), mentionnant la durée écoulée.
    """
    phrase = tr("Ça fait {duration} sans coupure. Étire-toi ou décroche un instant.")
    return tr("Fais une pause"), phrase.format(duration=format_duration(streak_seconds))


@dataclass
class DistractionSession:
    """État cumulatif d'un épisode de distraction (résistant au zapping)."""

    activity_key: str = ""
    activity_label: str = ""
    requires_ai_confirmation: bool = False
    accumulated_s: float = 0.0
    current_app_accumulated_s: float = 0.0
    recorded_distracted_s: float = 0.0
    current_app_confirmed_distracting: bool = False
    alerts_sent: int = 0
    last_poll_at: datetime | None = None
    recovery_started_at: datetime | None = None
    last_alert_at: datetime | None = None
    on_distraction: bool = False
    silent_check_at: datetime | None = None
    silent_check_label: str = ""

    def total_distracted_s(self) -> int:
        """Temps cumulé de l'épisode entier (toutes apps distrayantes confondues)."""
        return int(self.accumulated_s)

    def current_app_distracted_s(self) -> int:
        """Temps cumulé sur l'application actuelle uniquement."""
        return int(self.current_app_accumulated_s)

    def reset(self) -> None:
        """Efface l'épisode (reprise productive prolongée confirmée)."""
        self.activity_key = ""
        self.activity_label = ""
        self.requires_ai_confirmation = False
        self.accumulated_s = 0.0
        self.current_app_accumulated_s = 0.0
        self.recorded_distracted_s = 0.0
        self.current_app_confirmed_distracting = False
        self.alerts_sent = 0
        self.recovery_started_at = None
        self.last_alert_at = None
        self.on_distraction = False
        self.silent_check_at = None
        self.silent_check_label = ""


class DistractionDetector:
    """Détecteur à état : transforme des observations niveau 1 en alertes."""

    def __init__(self) -> None:
        """Initialise un détecteur sans épisode de distraction en cours."""
        self._session = DistractionSession()

    @property
    def session(self) -> DistractionSession:
        """Épisode de distraction en cours (lecture seule depuis l'extérieur)."""
        return self._session

    @property
    def requires_ai_confirmation(self) -> bool:
        """Indique si l'épisode courant nécessite une confirmation IA (fenêtre `UNKNOWN`)."""
        return self._session.requires_ai_confirmation

    @property
    def is_distracted_now(self) -> bool:
        """Indique si la dernière fenêtre observée est une distraction avérée (mot-clé ou IA).

        Une fenêtre `UNKNOWN` pas encore tranchée compte comme du travail :
        beaucoup d'applis légitimes ne sont dans aucune liste de mots-clés.
        """
        session = self._session
        return session.on_distraction and (
            not session.requires_ai_confirmation or session.current_app_confirmed_distracting
        )

    def observe(
        self, window: ActiveWindow | None, category: ActivityCategory, now: datetime
    ) -> None:
        """Met à jour le cumul à partir de l'observation courante (un poll).

        Args:
            window: Fenêtre observée (pour le libellé), ou `None` si illisible.
            category: Catégorie niveau 1 de cette fenêtre.
            now: Horodatage de cette observation.
        """
        session = self._session
        elapsed = self._elapsed_since_last_poll(now)
        session.on_distraction = False
        if category not in (ActivityCategory.DISTRACTING, ActivityCategory.UNKNOWN):
            self._handle_recovery(now)
            return

        key = activity_key(window) if window is not None else ""
        if key != session.activity_key:
            # Fenêtre `UNKNOWN` jamais confirmée distraction (pas encore
            # classée, ou classification ratée/indisponible, voir
            # `ClassifyActivity.confirm_verdict`) qu'on abandonne pour une
            # autre fenêtre : son temps ne sera plus jamais résolu, il ne doit
            # pas rester "en banque" dans `accumulated_s` et gonfler la
            # prochaine distraction (même bug que `discount_confirmed_
            # productive_s`, mais côté "jamais confirmé" plutôt que "confirmé
            # légitime" — retour de Gaston, 2026-12-15 : alerte après moins de
            # 10 s sur une nouvelle fenêtre, gonflée par du temps Gmail/page
            # de connexion jamais tranché). Les fenêtres `DISTRACTING`
            # niveau 1 ne passent jamais ici (`requires_ai_confirmation`
            # toujours `False` pour elles) : le zapping entre deux vraies
            # distractions reste intact.
            if session.requires_ai_confirmation and not session.current_app_confirmed_distracting:
                leftover = session.current_app_accumulated_s - session.recorded_distracted_s
                session.accumulated_s = max(0.0, session.accumulated_s - leftover)
            session.current_app_accumulated_s = 0.0
            session.recorded_distracted_s = 0.0
            session.current_app_confirmed_distracting = False
        session.activity_key = key
        session.activity_label = activity_label(window) if window is not None else ""
        session.requires_ai_confirmation = category is ActivityCategory.UNKNOWN
        session.on_distraction = True
        session.accumulated_s += elapsed
        session.current_app_accumulated_s += elapsed
        session.recovery_started_at = None

    def _handle_recovery(self, now: datetime) -> None:
        """Gère le temps passé hors catégorie distrayante/inconnue."""
        session = self._session
        if session.accumulated_s == 0.0:
            return
        if session.recovery_started_at is None:
            session.recovery_started_at = now
            return
        recovered_s = (now - session.recovery_started_at).total_seconds()
        if recovered_s >= constants.DISTRACTION_RECOVERY_S:
            session.reset()

    def _elapsed_since_last_poll(self, now: datetime) -> float:
        session = self._session
        if session.last_poll_at is None:
            session.last_poll_at = now
            return 0.0
        elapsed = (now - session.last_poll_at).total_seconds()
        session.last_poll_at = now
        return max(0.0, elapsed)

    def should_alert(self, now: datetime, threshold_s: int) -> bool:
        """Indique si une alerte doit être déclenchée maintenant.

        Args:
            now: Horodatage courant.
            threshold_s: Seuil de distraction cumulée (dépend du contexte
                Pomodoro/libre, voir `FocusGuard.alert_threshold_s`).

        Returns:
            `True` si le seuil est atteint, le plafond par session non atteint,
            et le cooldown entre deux alertes est écoulé.
        """
        session = self._session
        # `accumulated_s <= 0` en plus de `< threshold_s` : avec un seuil nul
        # (celui de Deep Work à l'époque, ou un `--fast` très court),
        # `accumulated_s < 0` n'est jamais vrai, donc ce 1er garde-fou ne
        # bloquait jamais rien — même sans la moindre seconde de distraction
        # accumulée (juste après un `reset()`, ex. reprise productive
        # prolongée). `_poll()` retombait alors sur `confirmed = True` par
        # défaut (IA jamais consultée, `requires_ai_confirmation` à `False`)
        # et minimisait la fenêtre courante, légitime ou non (retour de
        # Gaston, 2026-12-15 : fenêtre "légitime" confirmée par l'IA quand
        # même minimisée juste après).
        if session.accumulated_s <= 0 or session.accumulated_s < threshold_s:
            return False
        if session.alerts_sent >= constants.MAX_ALERTS_PER_SESSION:
            return False
        if session.last_alert_at is not None and self._in_cooldown(session.last_alert_at, now):
            return False
        # Alerte passée sous silence : on patiente avant de revérifier cette
        # fenêtre, sans jamais retarder une distraction sur une autre.
        if (
            session.silent_check_at is not None
            and session.silent_check_label == session.activity_label
        ):
            return not self._in_cooldown(session.silent_check_at, now)
        return True

    def _in_cooldown(self, since: datetime, now: datetime) -> bool:
        return (now - since).total_seconds() < constants.ALERT_COOLDOWN_S

    def record_silent_check(self, now: datetime) -> None:
        """Enregistre une alerte passée sous silence (mise en pause par l'utilisateur).

        Ne consomme ni le plafond d'alertes ni le palier d'intensité.
        """
        session = self._session
        session.silent_check_at = now
        session.silent_check_label = session.activity_label

    def record_alert_sent(self, now: datetime) -> None:
        """Enregistre qu'une alerte vient d'être envoyée (cooldown, plafond)."""
        session = self._session
        session.alerts_sent += 1
        session.last_alert_at = now

    def unflushed_distracted_s(self) -> int:
        """Secondes de l'app courante qui attendent encore un verdict IA.

        `FocusGuard._apply_verdict` s'en sert pour retirer du chrono d'alerte le
        temps jugé légitime, puis appelle `mark_distracted_seconds_flushed`.

        Returns:
            Le nombre de secondes accumulées depuis le dernier verdict
            (0 si déjà tranché, ou si rien n'a encore été observé).
        """
        session = self._session
        return int(session.current_app_accumulated_s - session.recorded_distracted_s)

    def mark_distracted_seconds_flushed(self) -> None:
        """Marque le temps de distraction courant comme remonté au bilan.

        Évite de le recompter au prochain appel de `unflushed_distracted_s`
        (ex. 2e alerte sur la même app, après le cooldown, dans le même
        épisode).
        """
        session = self._session
        session.recorded_distracted_s = session.current_app_accumulated_s

    def discount_confirmed_productive_s(self, seconds: int) -> None:
        """Retire `seconds` du cumul total de l'épisode (`accumulated_s`).

        `observe()` compte provisoirement toute fenêtre `UNKNOWN` comme
        distraction potentielle, avant même la confirmation IA — pour ne
        pas retarder l'alerte en attendant Groq. Si l'IA tranche ensuite
        que c'était légitime, ce temps ne doit plus peser sur le seuil
        d'alerte de l'épisode en cours : sans ce retrait, il restait "en
        banque" et s'additionnait avec la distraction suivante (ex. 20 s
        de musique de concentration légitime + 20 s sur Instagram
        affichait "40 secondes" alors que l'utilisateur venait d'arriver
        sur Instagram — retour de Gaston, 2026-12-15). N'affecte jamais le
        bilan (déjà enregistré via `TrackActivityTime.record()` avant cet
        appel) — seulement le chrono qui déclenche l'alerte suivante.

        Args:
            seconds: Secondes confirmées productives à retirer du cumul.
        """
        session = self._session
        session.accumulated_s = max(0.0, session.accumulated_s - seconds)

    def mark_current_app_confirmed_distracting(self) -> None:
        """Marque l'app courante comme confirmée distraction par l'IA (niveau 2).

        Empêche `observe()` de retirer son temps non résolu si l'utilisateur
        change ensuite de fenêtre (voir le retrait "fenêtre abandonnée" dans
        `observe()`) : une distraction confirmée doit rester comptée dans
        l'épisode même après avoir zappé vers une autre app, comme une
        distraction niveau 1 (mot-clé) l'est déjà.
        """
        self._session.current_app_confirmed_distracting = True
