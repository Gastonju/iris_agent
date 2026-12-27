"""Port (interface) de persistance des verdicts IA (niveau 2) déjà rendus.

`FocusGuard` dépend de ce `Protocol`, jamais d'un moteur de stockage concret
(Dependency Inversion) -- voir `adapters/sqlite_activity_repository.py` pour
l'implémentation réelle, qui partage le même fichier/table que le reste de
l'activité Focus Guard.
"""

from __future__ import annotations

from typing import Protocol


class VerdictCacheRepository(Protocol):
    """Mémorise, par activité (`detector.activity_key`), le dernier verdict IA rendu.

    Jamais d'expiration : une fois une fenêtre (vidéo, page, app) tranchée,
    son verdict reste connu tant que ce nom complet ne change pas, y
    compris d'une session ou d'un jour à l'autre -- retour de Gaston,
    2026-12-15 : "si on a déjà été dans une app, fenêtre... pas besoin de
    refaire un appel API". Changer de vidéo/page change ce nom, donc
    redemande naturellement un verdict frais (même raison qu'avant : le
    contenu diffère d'une fenêtre à l'autre, pas de cache "par site").
    """

    def get_cached_verdict(self, label: str) -> bool | None:
        """Dernier verdict connu pour `label`, ou `None` si jamais classé."""
        ...

    def cache_verdict(self, label: str, verdict: bool) -> None:
        """Mémorise durablement un verdict IA frais pour `label`."""
        ...

    def clear_all_verdicts(self) -> None:
        """Vide le cache entièrement (réglage "Vider le cache", écran Réglages).

        Jamais appelé automatiquement : action explicite de l'utilisateur
        (confirmation demandée côté UI, voir `HomeWindow`), pas d'expiration
        implicite -- cohérent avec l'absence de TTL documentée ci-dessus.
        """
        ...
