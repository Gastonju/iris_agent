"""Les services où se connecter, et l'identité d'Iris auprès de chacun."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

# Identité d'Iris chez Google et Microsoft, donnée à son inscription. Jamais dans git, qui est
# public : une copie d'Iris se ferait passer pour elle. Le paquet l'embarque (`iris_agent.spec`).
# Elle n'ouvre le compte de personne : seul l'accord de l'utilisateur, dans son navigateur, le fait.
_IDENTITY_FILE = Path(__file__).resolve().parents[2] / "accounts" / "identity.json"
GOOGLE_KEY, OUTLOOK_KEY = "google", "outlook"


@dataclass(frozen=True)
class Provider:
    """Un service où se connecter, et ce qu'Iris y demande."""

    # Son nom dans le fichier de l'identité d'Iris.
    key: str
    name: str
    authorize_url: str
    token_url: str
    revoke_url: str | None
    # Accès demandés, le strict minimum.
    scopes: tuple[str, ...]
    # Nom de cet ordinateur dans l'adresse de retour : chaque service n'en accepte qu'un.
    return_host: str
    extra: dict[str, str]

    def has_every_scope(self, granted: str) -> bool:
        """`granted`, l'accès donné, contient tout ce qu'Iris demande."""
        # Microsoft met parfois une adresse devant, et ne cite pas « offline_access ».
        names = {scope.rpartition("/")[2] for scope in granted.split()}
        wanted = {scope.rpartition("/")[2] for scope in self.scopes} - {"offline_access"}
        return wanted <= names


@dataclass(frozen=True)
class Identity:
    """Iris auprès d'un service. Google donne aussi un code, qu'il ne considère pas secret."""

    client_id: str = field(repr=False)
    client_secret: str = field(default="", repr=False)


def google(name: str, *scopes: str) -> Provider:
    """Google, pour un seul usage : l'agenda et les contacts ont chacun leur autorisation.

    Args:
        name: Nom montré à l'utilisateur.
        scopes: Accès demandés.
    """
    return Provider(
        key=GOOGLE_KEY,
        name=name,
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",  # noqa: S106 - une adresse
        revoke_url="https://oauth2.googleapis.com/revoke",
        scopes=scopes,
        return_host="127.0.0.1",
        # Sans « consent », Google ne redonne pas d'accès durable à la deuxième connexion.
        extra={"access_type": "offline", "prompt": "consent select_account"},
    )


def read_identities() -> dict[str, Identity]:
    """Identités connues, par service. Vide si Iris n'est inscrite nulle part."""
    try:
        content = json.loads(_IDENTITY_FILE.read_text(encoding="utf-8"))
        return {
            key: Identity(
                str(content[key]["client_id"]), str(content[key].get("client_secret", ""))
            )
            for key in (GOOGLE_KEY, OUTLOOK_KEY)
            if key in content
        }
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        logger.warning("Identité d'Iris illisible : %s.", type(error).__name__)
        return {}
