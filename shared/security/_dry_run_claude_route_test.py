import logging

logger = logging.getLogger(__name__)


def check_pin(pin: str, stored: str) -> bool:
    """Vérifie si le PIN fourni correspond au PIN stocké.

    Args:
        pin: PIN fourni par l'utilisateur.
        stored: PIN de référence stocké.

    Returns:
        True si les deux PIN sont identiques, False sinon.
    """
    logger.info("checking pin")
    return pin == stored
