"""Popups de Focus Guard : alerte, page rangée deux fois, message d'information, fin de cycle.

Toutes sont des `Capsule` (même style, même emplacement) et n'apportent que
leurs textes, leurs couleurs et leurs boutons. Qui s'affiche et quand :
`popups.py`.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from modules.focus_guard import constants
from modules.focus_guard.capsule import PUPIL_DIAMETERS_PX, Capsule, CapsuleLook, with_opacity
from modules.focus_guard.detector import (
    DistractionAlert,
    build_alert_message,
    build_put_away_message,
    format_duration,
)
from shared.i18n import tr
from shared.ui_theme.theme import Theme, theme_manager

# Niveau 2 ("dernier rappel") : le fond plein `amber`/`amber_dark` n'a pas de
# nuance "éteinte"/"contour" dédiée dans `Theme` (ces champs n'ont jusqu'ici
# jamais servi de fond plein, seulement d'accent) — on atténue `theme.white`
# (déjà le bon contraste sur `amber_dark`, voir le bouton principal) plutôt
# que d'introduire une couleur fixe.
_LEVEL3_LASH_OFF_OPACITY = 0.20
_LEVEL3_OUTLINE_OPACITY = 0.55
_WORK_BUTTON_TEXT = "C'est du travail"


def _resolve_alert_look(level: int, theme: Theme) -> CapsuleLook:
    """Résout les couleurs/tailles de la capsule pour `level` (0, 1 ou 2, voir `DistractionAlert`).

    Toutes les couleurs viennent de `Theme` — aucune valeur fixe : la
    capsule doit changer avec le thème actif, niveau 2 ("dernier rappel")
    compris (retour de Gaston, 2026-12-17).
    """
    if level >= 2:
        return CapsuleLook(
            bg=theme.amber,
            border=theme.amber_lighter,
            text=theme.white,
            text_secondary=theme.white,
            lash_on=QColor(theme.white),
            lash_off=with_opacity(theme.white, _LEVEL3_LASH_OFF_OPACITY),
            pupil_diameter=PUPIL_DIAMETERS_PX[2],
            pupil_bg=theme.amber_dark,
            pupil_text=theme.white,
            button_bg=theme.amber_dark,
            button_text=theme.white,
            secondary_outline=with_opacity(theme.white, _LEVEL3_OUTLINE_OPACITY),
        )
    if level == 1:
        return CapsuleLook(
            bg=theme.bg_card,
            border=theme.amber,
            text=theme.slate_900,
            text_secondary=theme.slate_700,
            lash_on=QColor(theme.amber),
            lash_off=QColor(theme.amber_badge_bg),
            pupil_diameter=PUPIL_DIAMETERS_PX[1],
            pupil_bg=theme.amber_badge_bg,
            pupil_text=theme.amber_dark,
            button_bg=theme.teal,
            button_text=theme.white,
            secondary_outline=QColor(theme.slate_300),
        )
    return CapsuleLook(
        bg=theme.bg_card,
        border=theme.slate_300,
        text=theme.slate_900,
        text_secondary=theme.slate_600,
        lash_on=QColor(theme.amber),
        lash_off=QColor(theme.slate_200),
        pupil_diameter=PUPIL_DIAMETERS_PX[0],
        pupil_bg=theme.amber_badge_bg,
        pupil_text=theme.amber_dark,
        button_bg=theme.teal,
        button_text=theme.white,
        secondary_outline=QColor(theme.slate_300),
    )


def _resolve_info_look(theme: Theme) -> CapsuleLook:
    """Couleurs des capsules qui informent sans alerter : la couleur de marque, pas l'ambre."""
    return CapsuleLook(
        bg=theme.bg_card,
        border=theme.teal_surface_border_strong,
        text=theme.slate_900,
        text_secondary=theme.slate_600,
        lash_on=QColor(theme.teal),
        lash_off=QColor(theme.slate_200),
        pupil_diameter=PUPIL_DIAMETERS_PX[0],
        pupil_bg=theme.teal_tint_active,
        pupil_text=theme.teal,
        button_bg=theme.teal,
        button_text=theme.white,
        secondary_outline=QColor(theme.slate_300),
    )


class DistractionNotification(Capsule):
    """Alerte de distraction, dont les couleurs s'intensifient avec le niveau.

    Deux actions sur la fenêtre distrayante (`window_actions`) : "Fermer la
    distraction" la ferme (onglet ou fenêtre selon l'appli), "Reprendre le
    travail" la minimise seulement — plus doux, rien n'est perdu si
    l'utilisateur veut y revenir plus tard. Dans les deux cas, la détection en
    cours n'est pas réinitialisée ici — la surveillance continue normalement,
    une nouvelle alerte peut arriver via le cooldown si l'utilisateur reste
    distrait malgré tout.

    Une 2e rangée propose de mettre l'alerte en pause (`snooze_requested`,
    voir `FocusGuard.snooze_alerts_for`) : un bouton "Ignorer" générique
    (scope = `activity_label`, l'alerte exacte affichée) et, seulement si
    `site_scope` est fourni et distinct du libellé (ex. YouTube, où le
    libellé change à chaque vidéo), un 2e bouton "Ignorer tout {site}".
    "C'est du travail" corrige Iris pour de bon (`FocusGuard.mark_as_work`).
    """

    close_requested = Signal()
    minimize_requested = Signal()
    snooze_requested = Signal(str)
    work_requested = Signal()

    def __init__(
        self,
        alert: DistractionAlert,
        *,
        theme: Theme | None = None,
        auto_dismiss_ms: int = constants.POPUP_AUTO_DISMISS_MS,
        parent: QWidget | None = None,
    ) -> None:
        """Construit l'alerte.

        Args:
            alert: Alerte brute à afficher (`FocusGuard.alert_triggered`).
            theme: Thème à appliquer (thème courant par défaut).
            auto_dismiss_ms: Délai avant fermeture automatique.
            parent: Widget parent, le cas échéant.
        """
        active_theme = theme or theme_manager.current
        shown_name = alert.site_scope if alert.site_scope is not None else alert.app_label
        title, phrase = build_alert_message(shown_name, None, alert.level)
        super().__init__(
            title=title,
            phrase=phrase,
            preview=tr("{duration} sur {name}").format(
                duration=format_duration(alert.total_s), name=shown_name
            ),
            look=_resolve_alert_look(alert.level, active_theme),
            theme=active_theme,
            auto_dismiss_ms=auto_dismiss_ms,
            parent=parent,
        )
        self._add_buttons(
            (tr("Reprendre le travail"), self.minimize_requested.emit),
            (tr("Fermer la distraction"), self.close_requested.emit),
        )
        minutes = constants.ALERT_SNOOZE_MINUTES
        snoozes = [
            (
                tr("Ignorer {minutes} min").format(minutes=minutes),
                lambda: self.snooze_requested.emit(alert.app_label),
            )
        ]
        if alert.site_scope is not None and alert.site_scope != alert.app_label:
            snoozes.append(
                (
                    tr("Ignorer {name} {minutes} min").format(
                        name=alert.site_scope, minutes=minutes
                    ),
                    lambda: self.snooze_requested.emit(alert.site_scope),
                )
            )
        self._add_small_buttons((tr(_WORK_BUTTON_TEXT), self.work_requested.emit), *snoozes)


class PutAwayNotification(Capsule):
    """Deep Work vient de ranger deux fois la même page : permet de corriger Iris."""

    work_requested = Signal()

    def __init__(
        self,
        alert: DistractionAlert,
        *,
        theme: Theme | None = None,
        auto_dismiss_ms: int = constants.POPUP_AUTO_DISMISS_MS,
        parent: QWidget | None = None,
    ) -> None:
        """Construit le message.

        Args:
            alert: Distraction rangée (`FocusGuard.put_away_again`).
            theme: Thème à appliquer (thème courant par défaut).
            auto_dismiss_ms: Délai avant fermeture automatique.
            parent: Widget parent, le cas échéant.
        """
        active_theme = theme or theme_manager.current
        title, phrase = build_put_away_message(alert.site_scope or alert.app_label)
        super().__init__(
            title=title,
            phrase=phrase,
            preview=title,
            look=_resolve_info_look(active_theme),
            theme=active_theme,
            auto_dismiss_ms=auto_dismiss_ms,
            parent=parent,
        )
        self._add_buttons((tr(_WORK_BUTTON_TEXT), self.work_requested.emit), ("OK", _no_action))


class InfoNotification(Capsule):
    """Message sans action : changement de phase Pomodoro, rappel de pause, bilan du jour."""

    def __init__(
        self,
        title: str,
        phrase: str,
        *,
        theme: Theme | None = None,
        auto_dismiss_ms: int = constants.POPUP_AUTO_DISMISS_MS,
        parent: QWidget | None = None,
    ) -> None:
        """Construit le message.

        Args:
            title: Titre, repris dans la pastille d'aperçu.
            phrase: Phrase affichée sous le titre.
            theme: Thème à appliquer (thème courant par défaut).
            auto_dismiss_ms: Délai avant fermeture automatique.
            parent: Widget parent, le cas échéant.
        """
        active_theme = theme or theme_manager.current
        super().__init__(
            title=title,
            phrase=phrase,
            preview=title,
            look=_resolve_info_look(active_theme),
            theme=active_theme,
            auto_dismiss_ms=auto_dismiss_ms,
            parent=parent,
        )
        self._add_buttons(("OK", _no_action))


class CyclesFinishedNotification(Capsule):
    """Question posée à la fin des cycles Pomodoro : reste affichée jusqu'à la réponse."""

    new_cycle_requested = Signal()
    stop_requested = Signal()

    def __init__(
        self,
        title: str,
        question: str,
        sessions_done: int,
        *,
        theme: Theme | None = None,
        parent: QWidget | None = None,
    ) -> None:
        """Construit la question.

        Args:
            title: Titre, repris dans la pastille d'aperçu.
            question: Question affichée sous le titre.
            sessions_done: Sessions de travail accomplies, affichées dans l'iris.
            theme: Thème à appliquer (thème courant par défaut).
            parent: Widget parent, le cas échéant.
        """
        active_theme = theme or theme_manager.current
        super().__init__(
            title=title,
            phrase=question,
            preview=title,
            look=_resolve_info_look(active_theme),
            theme=active_theme,
            auto_dismiss_ms=None,
            parent=parent,
        )
        self._iris.set_text(str(sessions_done), "session" if sessions_done == 1 else "sessions")
        self._add_buttons(
            (tr("Nouveau cycle"), self.new_cycle_requested.emit),
            (tr("Arrêter"), self.stop_requested.emit),
        )


def _no_action() -> None:
    """Bouton "OK" : ferme seulement la capsule."""
