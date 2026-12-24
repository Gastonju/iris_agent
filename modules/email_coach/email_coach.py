"""Email Coach : prévient d'une pièce jointe oubliée et d'un ton trop familier.

Il regarde le mail pendant que Writing Coach le relit, et c'est Writing Coach qui affiche
ses conseils : `main.py` relie les deux. Tout se passe sur l'ordinateur. Il n'envoie
jamais un mail à la place de l'utilisateur.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Protocol

from modules.email_coach.attachment import announces_attachment, mentions_picture
from modules.email_coach.message import MessageReader, create_message_reader
from modules.email_coach.tone import familiar_words, tone_advice
from shared.app_settings import SettingsStore
from shared.mail_advice import CheckMail, MailAdvice
from shared.module_status import ModuleStatus

_ENABLED_SETTING = "email_coach_enabled"


class TextReader(Protocol):
    """Module qui lit le texte de l'utilisateur, sans lequel Email Coach ne voit rien."""

    @property
    def status(self) -> ModuleStatus:
        """Ce que fait ce module en ce moment."""
        ...

    def set_enabled(self, enabled: bool) -> None:
        """Allume ou éteint ce module."""
        ...

    @property
    def ai_consent_granted(self) -> bool:
        """L'utilisateur accepte l'envoi de son texte à l'IA."""
        ...

    def set_ai_consent(self, granted: bool) -> None:
        """Accorde ou retire cet accord."""
        ...


class EmailCoach:
    """Allumage, réglages, et conseils sur le mail en cours d'écriture."""

    def __init__(self, settings: SettingsStore) -> None:
        """Lit le réglage de l'utilisateur.

        Args:
            settings: Réglages conservés d'un lancement à l'autre.
        """
        self._settings = settings
        self._enabled = settings.get(_ENABLED_SETTING) is not False
        self._reader: TextReader | None = None

    def follow(self, reader: TextReader) -> None:
        """Dépend désormais de `reader` pour lire le texte."""
        self._reader = reader

    @property
    def status(self) -> ModuleStatus:
        """Ce que fait le module : rien si `reader` est éteint, puisqu'il ne voit plus rien."""
        if not self._enabled or self._reader is None:
            return ModuleStatus.PAUSED
        return self._reader.status

    def set_enabled(self, enabled: bool) -> None:
        """Allume ou éteint le module. L'allumer allume aussi celui qui lit le texte."""
        self._enabled = enabled
        self._settings.set(_ENABLED_SETTING, enabled)
        if enabled and self._reader is not None and self._reader.status is ModuleStatus.PAUSED:
            self._reader.set_enabled(True)

    @property
    def ai_consent_granted(self) -> bool:
        """Le même accord que pour `reader` : c'est la même reformulation."""
        return self._reader is not None and self._reader.ai_consent_granted

    def set_ai_consent(self, granted: bool) -> None:
        """Accorde ou retire cet accord."""
        if self._reader is not None:
            self._reader.set_ai_consent(granted)

    def create_check(self) -> CheckMail:
        """Prépare la vérification d'un mail. À appeler depuis le fil qui s'en servira.

        Returns:
            Une fonction qui donne les conseils sur un texte. Elle n'en donne aucun quand le
            module est éteint, ou là où il n'existe pas encore.
        """
        message_reader = create_message_reader()

        def check(text: str) -> MailAdvice:
            if message_reader is None or not self._enabled:
                return MailAdvice()
            return mail_advice(text, message_reader)

        return check


def mail_advice(text: str, reader: MessageReader) -> MailAdvice:
    """Relit `text`, écrit par l'utilisateur dans le message que `reader` a sous les yeux."""
    announced = announces_attachment(text)
    # Lire la fenêtre de l'application coûte cher : seulement s'il y a peut-être à dire.
    if not announced and not familiar_words(text):
        return MailAdvice()
    message = reader.read(pictures_count=mentions_picture(text))
    if message is None:
        return MailAdvice()
    advice = tone_advice(text, message.header)
    return replace(advice, has_attachment=message.has_attachment) if announced else advice
