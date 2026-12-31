"""Catalogue statique des modules d'Iris, groupés par plan (Free/Pro/Premium).

Les données reflètent la grille des plans de `projet.md`. Elles servent à
afficher l'écran d'accueil (`shared/launcher/home_window.py`) ; une fois les
modules Pro/Premium implémentés, ce catalogue devra lire l'état réel des
modules plutôt que ces valeurs figées.
"""

from __future__ import annotations

import sys
from collections.abc import Container
from dataclasses import dataclass
from enum import StrEnum

from shared.ui_theme import colors

FOCUS_GUARD_KEY = "focus_guard"
WRITING_COACH_KEY = "writing_coach"
ARTICLE_READER_KEY = "article_reader"
TUTOR_KEY = "tutor"
EMAIL_COACH_KEY = "email_coach"
PORTFOLIO_KEY = "portfolio"
AUTONOMOUS_ACTIONS_KEY = "autonomous_actions"
FINANCE_TRACKER_KEY = "finance_tracker"


class ModuleState(StrEnum):
    """État d'affichage d'un module sur l'écran d'accueil."""

    ACTIVE = "active"
    SOON = "soon"
    LOCKED = "locked"


class Plan(StrEnum):
    """Plan d'abonnement d'Iris."""

    FREE = "Free"
    PRO = "Pro"
    PREMIUM = "Premium"


@dataclass(frozen=True)
class ModuleInfo:
    """Métadonnées d'affichage d'un module dans le catalogue.

    `tagline` est la phrase courte affichée sur l'écran d'accueil et les
    tuiles ; `long_description` est le texte plus complet utilisé par la
    présentation de première ouverture (voir `onboarding_wizard.py`) — les
    deux viennent d'ici pour que la présentation ne recopie jamais un texte
    qui pourrait diverger du catalogue réel.
    """

    key: str
    name: str
    tagline: str
    long_description: str
    icon: str
    state: ModuleState
    plan: Plan

    @property
    def is_active(self) -> bool:
        """Indique si le module est actuellement actif."""
        return self.state is ModuleState.ACTIVE

    @property
    def is_soon(self) -> bool:
        """Indique si le module est à venir (pas encore disponible)."""
        return self.state is ModuleState.SOON

    @property
    def is_locked(self) -> bool:
        """Indique si le module est verrouillé par le plan actuel."""
        return self.state is ModuleState.LOCKED


@dataclass(frozen=True)
class PlanSection:
    """Regroupement des modules d'un même plan, avec son badge.

    `subtitle` et les taglines de `modules` sont des textes sources en
    français : l'affichage passe par `shared.i18n.tr()` pour les traduire,
    jamais ce module (une donnée pure n'a pas à connaître la langue active).
    """

    plan: Plan
    badge_text_color: str
    badge_bg_color: str
    subtitle: str
    modules: tuple[ModuleInfo, ...]


def supported_modules() -> frozenset[str]:
    """Modules déjà faits qui marchent sur ce système (hors Focus Guard, présent partout).

    La plupart lisent le texte des autres applis, ce qui n'existe pour l'instant que sous Windows.
    """
    everywhere = frozenset({PORTFOLIO_KEY, AUTONOMOUS_ACTIONS_KEY, FINANCE_TRACKER_KEY})
    if sys.platform != "win32":
        return everywhere
    return everywhere | {WRITING_COACH_KEY, EMAIL_COACH_KEY, ARTICLE_READER_KEY, TUTOR_KEY}


def build_catalog(supported: Container[str]) -> tuple[PlanSection, ...]:
    """Construit le catalogue de modules groupé par plan.

    Args:
        supported: Clés des modules de `supported_modules` qui marchent ici (les autres :
            « Bientôt »).

    Returns:
        Les sections Free, Pro puis Premium, dans cet ordre.
    """

    def _state(key: str) -> ModuleState:
        return ModuleState.ACTIVE if key in supported else ModuleState.SOON

    free_modules = (
        ModuleInfo(
            key=FOCUS_GUARD_KEY,
            name="Focus Guard",
            tagline="Repère les distractions et te ramène au travail.",
            long_description=(
                "Repère les distractions et te ramène au travail. Il a aussi un "
                "Pomodoro, un mode Deep Work qui réduit les fenêtres qui "
                "distraient, des rappels de pause et un bilan le soir."
            ),
            icon="focus",
            state=ModuleState.ACTIVE,
            plan=Plan.FREE,
        ),
        ModuleInfo(
            key=WRITING_COACH_KEY,
            name="Writing Coach",
            tagline="Reformule et corrige tes textes à la volée.",
            long_description=(
                "Souligne tes fautes pendant que tu écris, en français et en anglais : "
                "dans tes mails, tes messages, Word ou PowerPoint. Un clic les corrige, "
                "t'explique la règle ou reformule ton texte."
            ),
            icon="writing",
            state=_state(WRITING_COACH_KEY),
            plan=Plan.FREE,
        ),
        ModuleInfo(
            # Gratuit tant qu'Euronext et Sparcero n'ont pas donné leur accord écrit : personne ne
            # doit payer pour voir leurs cours, même indirectement (voir `DATA_LICENSES.md`).
            key=PORTFOLIO_KEY,
            name="Portfolio",
            tagline="Te trouve des sociétés à étudier, sources comprises.",
            long_description=(
                "Cherche des sociétés dont les ventes montent fort et dont l'action a beaucoup "
                "baissé sans raison visible, avec leurs sources, les arguments contre et le bilan "
                "des anciennes. Presque toutes celles qu'il montre sont américaines : ailleurs, le "
                "document officiel manque. Fait la fiche d'une société, à garder en PDF. Mesure "
                "ton portefeuille, entré à la main ou depuis le relevé de n'importe quel courtier "
                ": ce qu'il vaut, son risque, de quelles monnaies il dépend ; il reste chiffré sur "
                "ton PC. Montre aussi les tendances des matières premières, des secteurs, des "
                "pays, des obligations d'État et des devises, les événements dont parle la presse, "
                "les taux et la hausse des prix en chiffres officiels, et de jeunes sociétés à "
                "surveiller. Iris n'est pas un conseiller financier."
            ),
            icon="portfolio",
            state=_state(PORTFOLIO_KEY),
            plan=Plan.FREE,
        ),
    )
    pro_modules = (
        ModuleInfo(
            # TODO: verrouiller avec le plan Pro dès que l'abonnement existe (`shared/billing`).
            key=EMAIL_COACH_KEY,
            name="Email Coach",
            tagline="Vérifie le ton et la pièce jointe avant l'envoi.",
            long_description=(
                "Relit ton mail avant l'envoi : un ton trop familier pour un "
                "prof ou un employeur, un fichier annoncé mais oublié, même sans "
                "les mots « pièce jointe ». C'est toujours toi qui envoies."
            ),
            icon="email",
            state=_state(EMAIL_COACH_KEY),
            plan=Plan.PRO,
        ),
        ModuleInfo(
            # TODO: verrouiller avec le plan Pro dès que l'abonnement existe (`shared/billing`).
            key=TUTOR_KEY,
            name="Tutor",
            tagline="Un précepteur IA sur n'importe quel sujet.",
            long_description=(
                "Bloqué sur un exercice ? Il te donne un indice, pas la réponse. À partir "
                "de ton cours (PDF, vidéo, enregistrement, photos), il fait un plan de révision, "
                "une carte mentale, un podcast et des quiz, t'explique chaque thème et prépare des "
                "fiches qui reviennent au bon moment. Tes erreurs décident de la suite."
            ),
            icon="tutor",
            state=_state(TUTOR_KEY),
            plan=Plan.PRO,
        ),
        ModuleInfo(
            # TODO: verrouiller avec le plan Pro dès que l'abonnement existe (`shared/billing`).
            key=ARTICLE_READER_KEY,
            name="Article Reader",
            tagline="Résume, explique et te lit tes textes, PDF compris.",
            long_description=(
                "Sélectionne un passage, ouvre un article ou un PDF, ou entoure une image "
                "n'importe où à l'écran : Iris le résume ou l'explique, schémas compris. Il "
                "te montre la phrase d'origine, répond à tes questions et lit à voix haute."
            ),
            icon="article",
            state=_state(ARTICLE_READER_KEY),
            plan=Plan.PRO,
        ),
    )
    premium_modules = (
        ModuleInfo(
            # TODO: verrouiller avec le plan Premium dès que l'abonnement existe
            # (`shared/billing`).
            key=FINANCE_TRACKER_KEY,
            name="Finance Tracker",
            tagline="Montre où part ton argent et tient ton budget.",
            long_description=(
                "Donne-lui le relevé de n'importe quelle banque, en CSV, Excel ou PDF. Il vérifie "
                "le solde au centime quand le relevé le donne, classe tes dépenses, tient ton "
                "budget, repère tes abonnements et te rappelle les échéances, comme les impôts. "
                "Quand tu importes un relevé, rien n'est envoyé : tout reste sur ton PC, dans un "
                "fichier que seul Iris peut lire."
            ),
            icon="finance",
            state=_state(FINANCE_TRACKER_KEY),
            plan=Plan.PREMIUM,
        ),
        ModuleInfo(
            # TODO: verrouiller avec le plan Premium dès que l'abonnement existe (`shared/billing`).
            key=AUTONOMOUS_ACTIONS_KEY,
            name="Autonomous Actions",
            tagline="Prépare tes réservations et tes messages, avec ta confirmation.",
            long_description=(
                "Écris ou dis « réserve une table vendredi et préviens Thomas ». Iris demande ce "
                "qui manque, puis attend ta confirmation. Il ouvre alors la bonne page ou le "
                "message déjà écrit, et note la date dans ton agenda. C'est toujours toi qui "
                "envoies et qui paies."
            ),
            icon="autonomous",
            state=(
                ModuleState.ACTIVE if AUTONOMOUS_ACTIONS_KEY in supported else ModuleState.LOCKED
            ),
            plan=Plan.PREMIUM,
        ),
        ModuleInfo(
            key="meeting_prep",
            name="Meeting Prep",
            tagline="Un brief complet avant chaque réunion.",
            long_description=(
                "15 minutes avant une réunion : avec qui tu as rendez-vous, "
                "vos derniers échanges et quoi demander."
            ),
            icon="meeting",
            state=ModuleState.LOCKED,
            plan=Plan.PREMIUM,
        ),
        ModuleInfo(
            key="call_assistant",
            name="Call Assistant",
            tagline="Prend des notes intelligentes pendant tes appels.",
            long_description=(
                "Pendant un appel : transcription et idées de réponse. Après : "
                "un résumé avec les choses à faire."
            ),
            icon="call",
            state=ModuleState.LOCKED,
            plan=Plan.PREMIUM,
        ),
    )
    return (
        PlanSection(
            plan=Plan.FREE,
            badge_text_color=colors.PLAN_FREE_TEXT,
            badge_bg_color=colors.PLAN_FREE_BG,
            subtitle="Inclus dans ton plan",
            modules=free_modules,
        ),
        PlanSection(
            plan=Plan.PRO,
            badge_text_color=colors.PLAN_PRO_TEXT,
            badge_bg_color=colors.PLAN_PRO_BG,
            subtitle="Débloque avec Pro",
            modules=pro_modules,
        ),
        PlanSection(
            plan=Plan.PREMIUM,
            badge_text_color=colors.PLAN_PREMIUM_TEXT,
            badge_bg_color=colors.PLAN_PREMIUM_BG,
            subtitle="Débloque avec Premium",
            modules=premium_modules,
        ),
    )
