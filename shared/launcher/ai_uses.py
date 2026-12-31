"""Ce que chaque module envoie à l'IA : la présentation demande l'accord, module par module.

Un nouveau module qui utilise l'IA ajoute sa ligne à `AI_USES`. Ceux qui ont déjà vu la
présentation revoient alors l'écran « L'IA », une seule fois.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from shared.iris_memory.entities.consent import ConsentFeature
from shared.launcher.module_catalog import (
    ARTICLE_READER_KEY,
    AUTONOMOUS_ACTIONS_KEY,
    FOCUS_GUARD_KEY,
    TUTOR_KEY,
    WRITING_COACH_KEY,
    ModuleInfo,
)


@dataclass(frozen=True)
class AiUse:
    """Usage de l'IA par un module, tel qu'il est expliqué à l'utilisateur."""

    feature: ConsentFeature
    module_key: str
    # Quand et quoi, en français (à traduire à l'affichage).
    sends: str


AI_USES: tuple[AiUse, ...] = (
    AiUse(
        ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION,
        FOCUS_GUARD_KEY,
        "Quand Iris hésite : le titre de la fenêtre et le nom de l'application, pour savoir "
        "si c'est une distraction. Jamais de capture d'écran.",
    ),
    AiUse(
        ConsentFeature.CLOUD_WRITING,
        WRITING_COACH_KEY,
        "Quand tu cliques sur sa pastille : le texte que tu écris, pour trouver plus de fautes "
        "et le reformuler. Jamais pendant que tu tapes.",
    ),
    AiUse(
        ConsentFeature.CLOUD_TUTORING,
        TUTOR_KEY,
        "Quand tu lui demandes de l'aide ou un quiz : l'exercice ou le cours avec ses schémas, "
        "tes erreurs d'avant et tes réponses, relues tant que le panneau est ouvert.",
    ),
    AiUse(
        ConsentFeature.CLOUD_READING,
        ARTICLE_READER_KEY,
        "Quand tu demandes un résumé, une explication ou une réponse : le texte choisi, "
        "l'article ou le PDF entier avec ses images, ou l'image que tu entoures à l'écran.",
    ),
    AiUse(
        ConsentFeature.CLOUD_ACTIONS,
        AUTONOMOUS_ACTIONS_KEY,
        "Quand tu envoies une demande : ses mots, et ce que disent les fiches pas encore "
        "terminées. Jamais leurs numéros de téléphone, leurs e-mails, ni ta liste de contacts. "
        "Quand Iris téléphone à ta place : ton nom, ce qu'il faut dire et ce qui se dit.",
    ),
)


def ai_uses_of(modules: Iterable[ModuleInfo]) -> list[tuple[ModuleInfo, AiUse]]:
    """Donne les modules disponibles qui utilisent l'IA, avec ce qu'ils lui envoient."""
    use_by_module = {use.module_key: use for use in AI_USES}
    return [
        (module, use_by_module[module.key])
        for module in modules
        if module.is_active and module.key in use_by_module
    ]
