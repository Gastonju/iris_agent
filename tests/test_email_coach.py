"""Tests d'Email Coach : ce qu'il regarde, quand il se tait, et son lien avec Writing Coach."""

from __future__ import annotations

from pathlib import Path

import pytest

from modules.email_coach import email_coach as module
from modules.email_coach.email_coach import EmailCoach, mail_advice
from modules.email_coach.message import OpenMessage
from shared.app_settings import SettingsStore
from shared.mail_advice import MailAdvice
from shared.module_status import ModuleStatus

_CASUAL = "Salut, voici mon rapport"
_ANNOUNCED = "Voici le devis en pièce jointe"
_TEACHER = ("mme.laurent@ecole.example",)


class FakeMessageReader:
    """Fenêtre de mail dont le test choisit le contenu."""

    def __init__(self, message: OpenMessage | None) -> None:
        self.message = message
        self.asked: list[bool] = []

    def read(self, *, pictures_count: bool) -> OpenMessage | None:
        self.asked.append(pictures_count)
        return self.message


class FakeWritingCoach:
    """Module qui lit le texte."""

    def __init__(self) -> None:
        self.status = ModuleStatus.RUNNING
        self.ai_consent_granted = False

    def set_enabled(self, enabled: bool) -> None:
        self.status = ModuleStatus.STARTING if enabled else ModuleStatus.PAUSED

    def set_ai_consent(self, granted: bool) -> None:
        self.ai_consent_granted = granted


# ─── Conseils ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("message", "expected"),
    [(OpenMessage(False), False), (OpenMessage(True), True), (None, None)],
)
def test_iris_warns_only_when_sure(message: OpenMessage | None, expected: bool | None) -> None:
    advice = mail_advice(_ANNOUNCED, FakeMessageReader(message))
    assert advice == MailAdvice(has_attachment=expected)
    assert advice.lacks_attachment is (expected is False)


def test_the_window_is_not_searched_for_nothing() -> None:
    reader = FakeMessageReader(OpenMessage(False, _TEACHER))
    assert mail_advice("On se voit demain ?", reader) == MailAdvice()
    assert reader.asked == []


def test_a_pasted_picture_counts_only_if_the_message_talks_about_one() -> None:
    reader = FakeMessageReader(OpenMessage(False))
    mail_advice("Voici la capture d'écran ci-jointe", reader)
    mail_advice("Voici le devis ci-joint", reader)
    assert reader.asked == [True, False]


def test_the_tone_alone_says_nothing_about_attachments() -> None:
    advice = mail_advice(_CASUAL, FakeMessageReader(OpenMessage(False, _TEACHER)))
    assert advice.recipient == "Madame Laurent"
    assert advice.has_attachment is None


def test_both_warnings_come_together() -> None:
    """Le mail de la vidéo de Gaston."""
    text = "Salut,\nvoici mon rapport en pièce jointe.\nA+"
    advice = mail_advice(text, FakeMessageReader(OpenMessage(False, _TEACHER)))
    assert [words.words for words in advice.familiar] == ["Salut", "A+"]
    assert advice.lacks_attachment


# ─── Marche, arrêt ────────────────────────────────────────────────────────────


@pytest.fixture
def settings(tmp_path: Path) -> SettingsStore:
    return SettingsStore(tmp_path / "settings.json")


def test_it_works_from_the_first_launch_and_remembers_a_no(
    settings: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader = FakeMessageReader(OpenMessage(False, _TEACHER))
    monkeypatch.setattr(module, "create_message_reader", lambda: reader)
    coach = EmailCoach(settings)
    check = coach.create_check()
    assert check(_CASUAL).familiar
    # Sans redémarrer Writing Coach.
    coach.set_enabled(False)
    assert check(_CASUAL) == MailAdvice()
    assert EmailCoach(settings).create_check()(_CASUAL) == MailAdvice()


def test_it_says_nothing_where_mails_cannot_be_read(
    settings: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "create_message_reader", lambda: None)
    assert EmailCoach(settings).create_check()(_ANNOUNCED) == MailAdvice()


def test_it_depends_on_writing_coach(settings: SettingsStore) -> None:
    writing_coach = FakeWritingCoach()
    coach = EmailCoach(settings)
    assert coach.status is ModuleStatus.PAUSED
    coach.follow(writing_coach)
    assert coach.status is ModuleStatus.RUNNING

    writing_coach.set_enabled(False)
    assert coach.status is ModuleStatus.PAUSED
    # L'allumer doit marcher : sans Writing Coach, il ne verrait rien.
    coach.set_enabled(True)
    assert writing_coach.status is ModuleStatus.STARTING
    assert coach.status is ModuleStatus.STARTING

    coach.set_enabled(False)
    assert coach.status is ModuleStatus.PAUSED
    assert writing_coach.status is ModuleStatus.STARTING


def test_both_modules_share_the_same_ai_consent(settings: SettingsStore) -> None:
    writing_coach = FakeWritingCoach()
    coach = EmailCoach(settings)
    assert not coach.ai_consent_granted
    coach.follow(writing_coach)
    coach.set_ai_consent(True)
    assert writing_coach.ai_consent_granted
    assert coach.ai_consent_granted
