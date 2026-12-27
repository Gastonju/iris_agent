"""Implémentation Groq (texte) du port `ActivityClassifier`.

Texte, pas vision : le titre de fenêtre porte déjà le signal utile (nom de
la vidéo/page -> cours vs gaming), bien plus économe en tokens qu'un appel
vision, et évite capture d'écran + le consentement dédié que ça exigerait
(KISS/YAGNI). `GROQ_TEXT_MODEL` doit rester un modèle de production actif —
revérifier sur console.groq.com/docs/deprecations avant tout changement, les
modèles Groq sont régulièrement décommissionnés (voir `constants.py`).
"""

from __future__ import annotations

import logging
import re

import groq

from modules.focus_guard import constants
from shared.ask_ai import AiError, AiProblem

logger = logging.getLogger(__name__)

# `\b` plutôt qu'un préfixe exact : un modèle qui enrobe sa réponse
# ("**OUI**", "Réponse : NON") reste exploitable sans repli évitable sur
# `default_if_unavailable` — un repli déclenché par un simple problème de
# formatage arme quand même le cooldown d'alerte côté appelant (voir
# `registry.md` → Apprentissages, 2026-12-13), donc chaque repli évité ici
# compte.
_VERDICT_RE = re.compile(r"\bOUI\b|\bNON\b")

_ONE_DAY_S = 24 * 3600

_SYSTEM_PROMPT = (
    "Tu juges si une activité sur ordinateur est une distraction ou un travail "
    "légitime, à partir du contexte fourni (process, titre de fenêtre). Un "
    "contenu éducatif ou informatif — documentaire, cours, tutoriel, "
    "conférence, actualité tech/finance, vulgarisation scientifique — est "
    "LÉGITIME même regardé sur YouTube ou un service de streaming : le "
    "support (navigateur, app) ne détermine rien, seul le contenu compte. "
    "De la musique d'ambiance/instrumentale pensée pour travailler ou se "
    'concentrer (ex. titre contenant "focus", "concentration", "study", '
    '"lofi", "deep work") est aussi LÉGITIME, même si "musique" est '
    "généralement une distraction. Un titre générique qui ne décrit aucun "
    "contenu de loisir précis — page de connexion/inscription, formulaire, "
    "chargement, erreur, paramètres — est aussi LÉGITIME par défaut : rien "
    "n'indique que c'est une distraction, et se connecter à un service fait "
    "partie du travail. Seul le contenu de pur divertissement (jeu, vlog, "
    "musique de loisir/playlist perso, réseau social, humour, série/film de "
    "loisir, sport) est une distraction. Dans le doute entre les deux, "
    "réponds NON (légitime). Réponds strictement par un seul mot : OUI si "
    "c'est une distraction, NON si c'est légitime. Aucun autre mot."
)


class GroqActivityClassifier:
    """Arbitre une activité ambiguë via un appel Groq texte (niveau 2)."""

    def __init__(self, client: groq.Groq) -> None:
        """Garde le client Groq.

        Args:
            client: Accès à l'IA (voir `shared/ai_client.py`).
        """
        self._client = client

    def is_distracting(self, context: str) -> bool | None:
        """Tranche si l'activité décrite par `context` est distrayante.

        Args:
            context: Contexte textuel (process, titre, tâche en cours).

        Returns:
            `True`/`False` si tranché, `None` si l'IA a mis trop longtemps, a échoué ou a
            répondu hors du format attendu (l'appelant décide du repli).

        Raises:
            AiError: L'IA n'a rien reçu ou rien voulu faire : pas de réseau, ou limite atteinte.
        """
        try:
            completion = self._client.chat.completions.create(
                model=constants.GROQ_TEXT_MODEL,
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": context},
                ],
                max_completion_tokens=constants.GROQ_MAX_RESPONSE_TOKENS,
                reasoning_effort="low",
                include_reasoning=False,
            )
        except Exception as error:
            # Le type seul : le message d'erreur de Groq peut réciter le titre envoyé.
            logger.warning(
                "Appel Groq (classification niveau 2) en échec : %s.", type(error).__name__
            )
            if isinstance(error, groq.RateLimitError):
                raise AiError(AiProblem.LIMIT_REACHED, _retry_after_s(error)) from None
            # Sans réponse à temps, l'IA a pu travailler : la demande compte.
            if isinstance(error, groq.APIConnectionError) and not isinstance(
                error, groq.APITimeoutError
            ):
                raise AiError(AiProblem.OFFLINE) from None
            return None
        return _parse_verdict(completion.choices[0].message.content if completion.choices else None)


def _retry_after_s(error: groq.RateLimitError) -> float | None:
    """Attente demandée par l'IA, `None` si elle est absente ou n'a pas de sens."""
    try:
        wait_s = float(error.response.headers["retry-after"])
    except (KeyError, ValueError):
        return None
    return wait_s if 0 <= wait_s <= _ONE_DAY_S else None


def _parse_verdict(content: str | None) -> bool | None:
    """Cherche OUI/NON dans la réponse (n'importe où, pas seulement en préfixe).

    Args:
        content: Contenu brut renvoyé par Groq.

    Returns:
        `True`/`False` si OUI ou NON est trouvé comme mot entier, `None` si
        ni l'un ni l'autre n'apparaît (l'appelant décide alors du repli).
    """
    if content is None:
        return None
    normalized = content.strip().upper()
    match = _VERDICT_RE.search(normalized)
    if match is None:
        # Jamais le contenu lui-même dans le log : il peut réciter le titre de
        # fenêtre envoyé en contexte, potentiellement personnel.
        logger.warning(
            "Réponse Groq hors format attendu (ni OUI ni NON trouvé, %d caractères) — repli.",
            len(normalized),
        )
        return None
    return match.group() == "OUI"
