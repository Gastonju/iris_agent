"""Les deux services d'agenda, et les droits qu'Iris y demande."""

from __future__ import annotations

from shared.accounts.provider import OUTLOOK_KEY, Provider, google

_GOOGLE_SCOPE = "https://www.googleapis.com/auth/calendar."
# Chez Google, `events` permet de changer un évènement à la demande de l'utilisateur, et
# `app.created` de créer l'agenda d'Iris.
GOOGLE = google(
    "Google Agenda",
    f"{_GOOGLE_SCOPE}calendarlist.readonly",
    f"{_GOOGLE_SCOPE}events",
    f"{_GOOGLE_SCOPE}app.created",
)
OUTLOOK = Provider(
    key=OUTLOOK_KEY,
    name="Outlook",
    authorize_url="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
    token_url="https://login.microsoftonline.com/common/oauth2/v2.0/token",  # noqa: S106 - adresse
    revoke_url=None,
    scopes=("Calendars.ReadWrite", "offline_access"),
    return_host="localhost",
    extra={"prompt": "select_account"},
)
