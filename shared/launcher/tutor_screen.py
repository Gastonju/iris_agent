"""Tutor dans la fenêtre d'Iris : tuile de l'Accueil et page de réglages."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from PySide6.QtWidgets import QWidget

from shared.i18n import tr
from shared.launcher.module_screen import (
    STATUS_LABELS,
    AiModuleControls,
    build_ai_consent_row,
    build_module_screen,
    build_open_button,
    module_tile,
)
from shared.launcher.qml_data_adapter import TileStatus
from shared.launcher.widgets import build_settings_row, build_settings_section
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

TUTOR_AI_TITLE = "Indices, fiches et explications par l'IA"
TUTOR_AI_DESCRIPTION = (
    "Quand tu demandes un indice, des fiches, une explication, un podcast ou des questions, "
    "l'exercice ou les pages étudiées de ton cours, avec leurs schémas et tes photos, tes réponses "
    "et tes erreurs d'avant sont envoyés à l'IA (Groq). Pour ton plan de révision, la carte "
    "mentale et le guide d'étude, c'est tout le cours. "
    "Pendant un exercice où tu as demandé de l'aide, tes réponses suivantes sont relues de la même "
    "façon, jusqu'à ce que tu fermes le panneau."
)


class TutorControls(AiModuleControls, Protocol):
    """Ce que la fenêtre d'Iris peut lire et demander au Tutor."""

    @property
    def due_cards(self) -> int:
        """Nombre de fiches à revoir aujourd'hui."""
        ...

    def open_window(self) -> None:
        """Ouvre la fenêtre du Tutor."""
        ...


def tutor_tile(tutor: TutorControls) -> TileStatus:
    """Ce qu'affiche la tuile de l'Accueil."""
    tile, due = module_tile(tutor.status), tutor.due_cards
    if not due:
        return tile
    return replace(tile, metric=_cards_label(due), metric_label=tr("à revoir aujourd'hui"))


def build_tutor_screen(
    theme: Theme,
    tutor: TutorControls,
    *,
    on_back: Callable[[], None],
    on_changed: Callable[[], None],
) -> QWidget:
    """Construit la page de réglages du module.

    Args:
        theme: Thème actif.
        tutor: Le module.
        on_back: Appelé au clic sur « Modules », dans le fil d'Ariane.
        on_changed: Appelé après chaque changement, pour redessiner l'écran.
    """
    on_the_page = [
        build_settings_row(
            theme,
            tr("Sur tes pages de cours"),
            tr(
                "Quand tu ouvres un cours, un exercice, une vidéo de cours ou un site pour "
                "apprendre, Iris te propose son aide. Il lit la page sur ton ordinateur, sans "
                "rien enregistrer ni envoyer tant que tu n'as pas dit oui. Il ignore ta "
                "messagerie et les pages avec un mot de passe, et se tait pendant une épreuve "
                "chronométrée ou un quiz de ton école."
            ),
            QWidget(),
        ),
        build_ai_consent_row(
            theme,
            tutor,
            title=TUTOR_AI_TITLE,
            description=TUTOR_AI_DESCRIPTION,
            on_changed=on_changed,
        ),
    ]
    if tutor.status is ModuleStatus.UNAVAILABLE:
        stopped = tr(
            "Iris n'arrive plus à suivre tes pages de cours. Éteins puis rallume le module. La "
            "fenêtre du Tutor marche toujours."
        )
        label = tr(STATUS_LABELS[tutor.status])
        on_the_page.insert(0, build_settings_row(theme, label, stopped, QWidget()))
    due = tutor.due_cards
    today = (
        tr("{cards} à revoir aujourd'hui.").format(cards=_cards_label(due))
        if due
        else tr("Rien à revoir aujourd'hui.")
    )
    stored = tr(
        "Ajoute un cours (PDF, vidéo, enregistrement, photos) dans la fenêtre du Tutor : Iris en "
        "tire un plan de révision, une carte mentale, un podcast, des quiz et des fiches, et te "
        "l'explique. Tes cours, tes fiches et tes points faibles restent sur ton ordinateur."
    )
    revision = build_settings_row(
        theme,
        tr("Cours, fiches et points faibles"),
        f"{today} {stored}",
        build_open_button(theme, tutor.open_window),
    )
    return build_module_screen(
        theme,
        tutor,
        name="Tutor",
        icon_key="tutor",
        sections=[
            build_settings_section(theme, tr("Accompagnement"), on_the_page),
            build_settings_section(theme, tr("Révisions"), [revision]),
        ],
        on_back=on_back,
        on_changed=on_changed,
    )


def _cards_label(count: int) -> str:
    return tr("1 fiche") if count == 1 else tr("{count} fiches").format(count=count)
