"""Tests de la lecture d'un message (fichier joint, destinataire), dans des fenêtres simulées.

Aucune vraie fenêtre n'est lue. Les positions imitent Gmail, Outlook et Thunderbird.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

if sys.platform != "win32":
    pytest.skip("UI Automation n'existe que sous Windows.", allow_module_level=True)

from modules.email_coach import windows_message as module
from modules.email_coach.message import OpenMessage
from modules.email_coach.windows_message import WindowsMessageReader

_WINDOW_KIND, _GROUP, _TEXT, _LINK, _IMAGE = 50032, 50026, 50020, 50005, 50006
_BUTTON, _EDIT, _LIST_ITEM, _DOCUMENT = 50000, 50004, 50007, 50030
_WINDOW_HEIGHT = 1000


class FakeElement:
    """Élément d'une fenêtre : un nom, un type, une position, et ce qu'il contient."""

    def __init__(self, kind: int, name: str, top: int, height: int = 20, left: int = 0) -> None:
        self.kind, self.name = kind, name
        self.CachedBoundingRectangle = SimpleNamespace(
            left=left, top=top, right=left + 600, bottom=top + height
        )
        self.parent: FakeElement | None = None
        self.children: list[FakeElement] = []

    def add(self, *children: FakeElement) -> FakeElement:
        for child in children:
            child.parent = self
            self.children.append(child)
        return self

    def GetCachedPropertyValue(self, property_id: int) -> object:  # noqa: N802
        return {30000: (id(self),), 30003: self.kind, 30005: self.name}[property_id]

    def everything_inside(self) -> list[FakeElement]:
        inside = []
        for child in self.children:
            inside += [child, *child.everything_inside()]
        return inside

    def FindAllBuildCache(self, *_args: object) -> Any:  # noqa: N802
        found = self.everything_inside()
        return SimpleNamespace(Length=len(found), GetElement=found.__getitem__)

    def FindFirst(self, _scope: int, _condition: object) -> FakeElement | None:  # noqa: N802
        return next((e for e in self.everything_inside() if e.kind == _IMAGE), None)


class FakeAutomation:
    """UI Automation, avec le curseur dans `editor`."""

    def __init__(self, editor: FakeElement | None) -> None:
        self.editor = editor
        self.desktop = FakeElement(_WINDOW_KIND, "Bureau", 0)
        self.ControlViewWalker = self

    def CreateCacheRequest(self) -> Any:  # noqa: N802
        return SimpleNamespace(AddProperty=lambda _property_id: None)

    def CreatePropertyCondition(self, *args: object) -> object:  # noqa: N802
        return args

    CreatePropertyConditionEx = CreateOrCondition = CreatePropertyCondition

    def GetFocusedElementBuildCache(self, _request: object) -> FakeElement:  # noqa: N802
        if self.editor is None:
            raise OSError("application fermée")
        return self.editor

    def GetRootElementBuildCache(self, _request: object) -> FakeElement:  # noqa: N802
        return self.desktop

    def GetParentElementBuildCache(  # noqa: N802
        self, element: FakeElement, _request: object
    ) -> FakeElement:
        return element.parent or self.desktop


class Mail:
    """Message en cours d'écriture : l'objet, le texte, et de quoi l'envoyer."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.monkeypatch = monkeypatch
        self.editor = FakeElement(_EDIT, "Corps du message", 400, 200)
        self.window = FakeElement(_WINDOW_KIND, "Messagerie", 0, _WINDOW_HEIGHT)
        self.window.add(self.editor)

    def has_attachment(
        self, *elements: FakeElement, pictures_count: bool = False, crashed: bool = False
    ) -> bool | None:
        message = self.read(*elements, pictures_count=pictures_count, crashed=crashed)
        return None if message is None else message.has_attachment

    def header(self, *elements: FakeElement) -> tuple[str, ...]:
        message = self.read(*elements)
        assert message is not None
        return message.header

    def read(
        self, *elements: FakeElement, pictures_count: bool = False, crashed: bool = False
    ) -> OpenMessage | None:
        self.window.add(*elements)
        automation = FakeAutomation(None if crashed else self.editor)
        self.monkeypatch.setattr(module.ui_automation, "connect", lambda **_: (automation, None))
        return WindowsMessageReader().read(pictures_count=pictures_count)


@pytest.fixture
def mail(monkeypatch: pytest.MonkeyPatch) -> Mail:
    return Mail(monkeypatch)


def _send_below() -> FakeElement:
    return FakeElement(_BUTTON, "Envoyer (Ctrl-Entrée)", 680)


def _send_on_top() -> FakeElement:
    return FakeElement(_BUTTON, "Envoyer", 250)


def _subject() -> FakeElement:
    return FakeElement(_EDIT, "Objet", 300)


def test_a_message_without_file(mail: Mail) -> None:
    assert mail.has_attachment(_subject(), _send_below()) is False


def test_a_file_under_the_text_like_gmail(mail: Mail) -> None:
    file = FakeElement(_LINK, "Pièce jointe : rapport.pdf. Appuyez sur Entrée.", 630)
    assert mail.has_attachment(_subject(), _send_below(), file) is True


def test_a_file_between_the_subject_and_the_text_like_outlook(mail: Mail) -> None:
    file = FakeElement(_LIST_ITEM, "rapport.docx 25 Ko", 350)
    assert mail.has_attachment(_send_on_top(), _subject(), file) is True


def test_a_file_under_the_text_like_thunderbird(mail: Mail) -> None:
    count = FakeElement(_TEXT, "1\xa0pièce jointe", 640)
    assert mail.has_attachment(_send_on_top(), _subject(), count) is True


def test_the_file_of_the_mail_being_answered_is_not_ours(mail: Mail) -> None:
    file = FakeElement(_LINK, "facture.pdf", 120)
    assert mail.has_attachment(_send_below(), file) is False


def test_a_file_in_another_column_is_not_ours(mail: Mail) -> None:
    file = FakeElement(_LINK, "facture.pdf", 500, left=900)
    assert mail.has_attachment(_send_below(), file) is False


@pytest.mark.parametrize(
    "name",
    ["Aucune pièce jointe", "0 pièce jointe", "Joindre des fichiers", "www.exemple.com", "Fin."],
)
def test_other_words_are_not_a_file(mail: Mail, name: str) -> None:
    assert mail.has_attachment(_send_below(), FakeElement(_TEXT, name, 640)) is False


def test_a_file_name_written_in_the_text_is_not_a_file(mail: Mail) -> None:
    mail.editor.add(FakeElement(_TEXT, "Je t'envoie rapport.pdf demain", 420))
    mail.editor.add(FakeElement(_LINK, "https://exemple.com/rapport.pdf", 440))
    assert mail.has_attachment(_send_below()) is False


def test_a_drive_file_put_in_the_text_is_a_file(mail: Mail) -> None:
    mail.editor.add(FakeElement(_LINK, "rapport.pdf", 420))
    assert mail.has_attachment(_send_below()) is True


def test_a_picture_in_the_text_counts_only_on_request(mail: Mail) -> None:
    mail.editor.add(FakeElement(_IMAGE, "", 420))
    assert mail.has_attachment(_send_below()) is False
    assert mail.has_attachment(pictures_count=True) is True


@pytest.mark.parametrize(
    "name", ["mme.laurent@ecole.example", "Sophie Laurent <s@ecole.example>", "M. Dupont"]
)
def test_the_recipient_is_above_the_text(mail: Mail, name: str) -> None:
    words = [FakeElement(_TEXT, text, 260) for text in ("Brouillon enregistré.", "Paul", name)]
    assert mail.header(_send_below(), _subject(), *words) == (name,)


@pytest.mark.parametrize(
    "recipient",
    [
        FakeElement(_TEXT, "a@b.example", 20),  # tout en haut, avec le compte de l'utilisateur
        FakeElement(_TEXT, "a@b.example", 640),  # sous le texte, dans la signature
        FakeElement(_TEXT, "a@b.example", 260, left=900),  # dans une autre colonne
        FakeElement(_TEXT, "Mme Laurent " + "raconte sa journée " * 10, 260),
    ],
)
def test_other_names_are_not_the_recipient(mail: Mail, recipient: FakeElement) -> None:
    assert mail.header(_send_below(), recipient) == ()


def test_the_mail_list_behind_a_small_window_is_not_the_recipient(mail: Mail) -> None:
    """Gmail écrit dans une petite fenêtre, par-dessus la boîte de réception."""
    composer = FakeElement(_WINDOW_KIND, "Nouveau message", 200, 500)
    mail.window.children.remove(mail.editor)
    composer.add(mail.editor, _send_below(), FakeElement(_TEXT, "paul@b.example", 260))
    behind = FakeElement(_TEXT, "Mme Laurent", 260)
    assert mail.header(composer, behind) == ("paul@b.example",)


def test_the_buttons_of_the_browser_do_not_make_a_message(mail: Mail) -> None:
    """« Envoyer cette page à un appareil », en haut du navigateur."""
    page = FakeElement(_DOCUMENT, "Mon blog", 100, 900)
    mail.window.children.remove(mail.editor)
    page.add(mail.editor)
    assert mail.read(page, FakeElement(_BUTTON, "Envoyer cette page", 380)) is None


def test_a_text_in_its_own_page_belongs_to_the_mail_around_it(mail: Mail) -> None:
    """Certaines messageries mettent le texte dans une page à lui."""
    inner = FakeElement(_DOCUMENT, "", 400, 200)
    outer = FakeElement(_DOCUMENT, "Messagerie", 100, 900)
    mail.window.children.remove(mail.editor)
    inner.add(mail.editor)
    assert mail.has_attachment(outer.add(inner, _send_below())) is False


def test_a_document_is_not_a_message(mail: Mail) -> None:
    assert mail.has_attachment(FakeElement(_TEXT, "rapport.docx", 20)) is None


def test_a_send_button_far_away_belongs_to_something_else(mail: Mail) -> None:
    mail.editor.CachedBoundingRectangle.bottom = 420
    assert mail.has_attachment(FakeElement(_BUTTON, "Envoyer", 950)) is None


def test_a_closing_application_is_not_a_missing_file(mail: Mail) -> None:
    assert mail.has_attachment(crashed=True) is None
