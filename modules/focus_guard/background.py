"""Exécution en arrière-plan d'un appel lent (IA), sans figer l'interface.

Le résultat est relu par `FocusGuard` à son poll suivant : aucun signal ni
accès à un widget depuis le thread secondaire.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import Future

from shared.ask_ai import AiError

logger = logging.getLogger(__name__)

BackgroundRunner = Callable[[Callable[[], bool | None]], "Future[bool | None]"]


def run_in_thread(task: Callable[[], bool | None]) -> Future[bool | None]:
    """Exécute `task` sur un thread démon.

    Démon plutôt que `ThreadPoolExecutor` : quitter Iris ne doit pas attendre la
    fin d'un appel réseau en cours.

    Args:
        task: Appel à exécuter.

    Returns:
        Le résultat à venir : la réponse de `task`, son `AiError`, ou `None` pour tout autre
        échec.
    """
    future: Future[bool | None] = Future()

    def _run() -> None:
        try:
            future.set_result(task())
        except AiError as error:
            future.set_exception(error)
        except Exception as error:
            # Le type seul : le message d'une erreur peut réciter le titre envoyé à l'IA.
            logger.warning("Classification en arrière-plan en échec : %s.", type(error).__name__)
            future.set_result(None)

    threading.Thread(target=_run, name="iris-ai", daemon=True).start()
    return future
