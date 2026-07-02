"""Point d'entrée d'iris_agent.

Instancie les modules autorisés par le plan de l'utilisateur (Free / Pro / Premium)
et les consentements enregistrés (`shared/iris_memory`), puis démarre les process
Windows nécessaires (service léger hotword/screen, UI PyQt6, worker de calcul lourd).

Statut : squelette — projet remis à zéro, aucun module n'est encore implémenté.
"""

import logging

logger = logging.getLogger(__name__)


def main() -> None:
    """Démarre iris_agent.

    TODO :
        - Charger le plan actif via shared.billing.CheckModuleAccess
        - Charger les consentements via shared.iris_memory
        - N'instancier que les modules autorisés (voir grille Free/Pro/Premium)
        - Démarrer l'UI PyQt6 sur son propre process
    """
    logger.info("iris_agent — démarrage (squelette, aucun module actif)")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
