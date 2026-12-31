"""Ce qui peut empêcher de lire un compte en ligne. Un message n'en cite jamais le contenu."""

from __future__ import annotations


class AccountError(Exception):
    """Le compte en ligne n'a pas répondu comme prévu."""


class SignInRefusedError(AccountError):
    """L'utilisateur a refusé, a annulé, ou n'a pas répondu."""


class SignedOutError(AccountError):
    """L'accès a été retiré ou a expiré : l'utilisateur doit se reconnecter."""


class MissingAccessError(AccountError):
    """L'utilisateur n'a pas donné tous les accès dont Iris a besoin."""


class UnavailableError(AccountError):
    """Pas de réseau, service en panne ou limite atteinte : réessayer plus tard."""


class NotAllowedError(UnavailableError):
    """Le service n'ouvre pas cette lecture à Iris, quel que soit l'utilisateur."""


class NotFoundError(AccountError):
    """Ce qui est demandé n'existe plus."""
