"""Implémentation macOS du port `SystemNotificationController` — no-op volontaire.

Pas encore d'implémentation réelle (Focus/Centre de notifications via
`shortcuts`/osascript ou l'API privée `NCNotificationCenter`) tant qu'il n'y a
pas de Mac disponible pour la tester (décision actée, voir `projet.md` :
abstraire maintenant pour les 3 OS, implémenter réellement macOS seulement
quand c'est testable).
"""

from __future__ import annotations


class MacNotificationsGateway:
    """Ne coupe/restaure rien : no-op le temps qu'un Mac soit disponible pour tester."""

    def suppress_all(self) -> None:
        """No-op : aucune notification macOS n'est coupée."""
        return

    def restore(self) -> None:
        """No-op : rien à restaurer."""
        return
