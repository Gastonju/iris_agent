"""Les deux services d'agenda, et l'identité d'Iris auprès de chacun."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

# Identité d'Iris chez Google et Microsoft, donnée à son inscription. Jamais dans git, qui est
# public : une copie d'Iris se ferait passer pour elle. Le paquet l'embarque (`iris_agent.spec`).
# Elle n'ouvre l'agenda de personne : seul l'accord de l'utilisateur, dans son navigateur, le fait.
_IDENTITY_FILE = Path(__file__).resolve().parents[3] / "accounts" / "identity.json"


@dataclass(frozen=True)
class Provider:
    """Un service où se connecter."""

    key: str
    name: str
    authorize_url: str
    token_url: str
    revoke_url: str | None
    # Accès demandés, le strict minimum. Chez Google, `events` permet de changer un évènement à la
    # demande de l'utilisateur, et `app.created` de créer l'agenda d'Iris.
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


_GOOGLE_SCOPE = "https://www.googleapis.com/auth/calendar."
GOOGLE = Provider(
    key="google",
    name="Google Agenda",
    authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
    token_url="https://oauth2.googleapis.com/token",  # noqa: S106 - une adresse
    revoke_url="https://oauth2.googleapis.com/revoke",
    scopes=(
        f"{_GOOGLE_SCOPE}calendarlist.readonly",
        f"{_GOOGLE_SCOPE}events",
        f"{_GOOGLE_SCOPE}app.created",
    ),
    return_host="127.0.0.1",
    # Sans « consent », Google ne redonne pas d'accès durable à la deuxième connexion.
    extra={"access_type": "offline", "prompt": "consent select_account"},
)
OUTLOOK = Provider(
    key="outlook",
    name="Outlook",
    authorize_url="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
    token_url="https://login.microsoftonline.com/common/oauth2/v2.0/token",  # noqa: S106 - idem
    revoke_url=None,
    scopes=("Calendars.ReadWrite", "offline_access"),
    return_host="localhost",
    extra={"prompt": "select_account"},
)
PROVIDERS = (GOOGLE, OUTLOOK)


def read_identities() -> dict[str, Identity]:
    """Identités connues, par service. Vide si Iris n'est inscrite nulle part."""
    try:
        content = json.loads(_IDENTITY_FILE.read_text(encoding="utf-8"))
        return {
            provider.key: Identity(
                str(content[provider.key]["client_id"]),
                str(content[provider.key].get("client_secret", "")),
            )
            for provider in PROVIDERS
            if provider.key in content
        }
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        logger.warning("Identité d'Iris illisible : %s.", type(error).__name__)
        return {}
