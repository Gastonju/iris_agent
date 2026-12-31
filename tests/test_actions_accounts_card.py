"""Carte « Mes comptes » : ce qu'elle dit de chaque compte, et ce que fait chaque bouton."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import datetime
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, Signal
from PySide6.QtGui import QDesktopServices, QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QScrollArea, QWidget

from shared.contact_accounts import (
    ContactAccount,
    ContactAccountProblem,
    ContactAccountStatus,
    ContactSource,
)
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import actions_accounts_card as card_file
from shared.launcher.actions_accounts_card import ContactAccountsCard
from shared.ui_theme.theme import DEFAULT_THEME_NAME, THEMES, theme_manager
from tests._portfolio import shown_button, shown_text

GOOGLE, ICLOUD = ContactSource.GOOGLE, ContactSource.ICLOUD
Problem, Status = ContactAccountProblem, ContactAccountStatus
READ_AT = datetime(2026, 12, 31, 9, 5)
READY = ContactAccount(GOOGLE, Status.CONNECTED, 312, READ_AT)
IPHONE = replace(READY, source=ICLOUD)
ADDRESS_LABEL, LETTERS_LABEL = "Adresse de ton compte Apple", "Mot de passe pour application"
# La carte dans la plus petite fenêtre d'Iris.
_NARROWEST_PX = 560


class FakeAccounts(QObject):
    """Comptes en mémoire : chaque demande est notée, et le test décide de la suite."""

    changed = Signal()

    def __init__(self, *shown: ContactAccount) -> None:
        super().__init__()
        known = {one.source: one for one in shown}
        self.shown = {source: known.get(source, ContactAccount(source)) for source in ContactSource}
        self.calls: list[tuple[str, ...]] = []

    def put(self, source: ContactSource, **changes: Any) -> None:
        self.shown[source] = replace(self.shown[source], **changes)
        self.changed.emit()

    def accounts(self) -> tuple[ContactAccount, ...]:
        return tuple(self.shown.values())

    def connect_google(self) -> None:
        self.calls.append(("connect_google",))
        self.put(GOOGLE, status=Status.SIGNING_IN, problem=None)

    def connect_icloud(self, address: str, password: str) -> None:
        self.calls.append(("connect_icloud", address, password))
        self.put(ICLOUD, status=Status.READING, problem=None)

    def cancel(self, source: ContactSource) -> None:
        self.calls.append(("cancel", source.value))
        self.put(source, status=Status.ABSENT, problem=None)

    def refresh(self, source: ContactSource) -> None:
        self.calls.append(("refresh", source.value))
        self.put(source, status=Status.READING, problem=None)

    def disconnect_from(self, source: ContactSource) -> None:
        self.calls.append(("disconnect_from", source.value))
        self.shown[source] = ContactAccount(source)
        self.changed.emit()


Show = Callable[..., ContactAccountsCard]


@pytest.fixture
def show(qt_app: QApplication) -> Iterator[Show]:
    """Montre la carte dans une page qui défile, comme dans la fenêtre d'Iris."""
    del qt_app
    areas: list[QScrollArea] = []

    def _show(accounts: FakeAccounts, *, width: int = 900) -> ContactAccountsCard:
        card = ContactAccountsCard(theme_manager.current, accounts)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(card)
        area.resize(width, 600)
        area.show()
        areas.append(area)
        _settle()
        return card

    yield _show
    for area in areas:
        area.hide()
        area.deleteLater()
    _settle()
    translator.set_language(DEFAULT_LANGUAGE)
    theme_manager.set_theme(DEFAULT_THEME_NAME)


def _settle() -> None:
    for _ in range(4):
        QApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _click(root: QWidget, text: str) -> None:
    QTest.mouseClick(shown_button(root, text), Qt.MouseButton.LeftButton)
    _settle()


def _buttons(root: QWidget) -> list[str]:
    return [one.text() for one in root.findChildren(QPushButton) if one.isVisibleTo(root)]


def _field(root: QWidget, name: str) -> QLineEdit:
    return next(one for one in root.findChildren(QLineEdit) if one.accessibleName() == name)


def _fill(card: QWidget, address: str, password: str) -> None:
    QTest.keyClicks(_field(card, ADDRESS_LABEL), address)
    QTest.keyClicks(_field(card, LETTERS_LABEL), password)


# ─── Ce que dit chaque état ───


def test_the_first_day(show: Show) -> None:
    card = show(FakeAccounts())
    text = shown_text(card)
    assert "chiffrée sur ce PC et ne part jamais à l'IA" in text
    assert "téléphone Android" in text and "iPhone" in text
    assert _buttons(card) == ["Connecter Google", "Connecter iCloud"]


def test_a_connected_account_says_how_many_and_when(show: Show) -> None:
    card = show(FakeAccounts(READY))
    assert "Contacts : 312 · lus le 31 décembre 2026 à 09:05" in shown_text(card)
    assert _buttons(card) == ["Mettre à jour", "Se déconnecter", "Connecter iCloud"]


@pytest.mark.parametrize(
    ("account", "text", "buttons"),
    [
        (ContactAccount(GOOGLE, Status.SIGNING_IN), "dans ton navigateur", ["Annuler"]),
        (replace(READY, status=Status.READING), "Iris lit tes contacts…", ["Annuler"]),
        (
            ContactAccount(GOOGLE, Status.CONNECTED, problem=Problem.NOT_ALLOWED),
            "Google ne laisse pas encore Iris",
            ["Mettre à jour", "Se déconnecter"],
        ),
        (
            replace(READY, status=Status.EXPIRED, problem=Problem.SIGNED_OUT),
            "Reconnecte-toi",
            ["Se reconnecter", "Se déconnecter"],
        ),
        (
            replace(READY, problem=Problem.SIGNED_OUT),
            "Contacts : 312",
            ["Se reconnecter", "Se déconnecter"],
        ),
        (
            ContactAccount(GOOGLE, problem=Problem.REFUSED),
            "n'a pas été acceptée",
            ["Connecter Google"],
        ),
    ],
)
def test_each_state(show: Show, account: ContactAccount, text: str, buttons: list[str]) -> None:
    card = show(FakeAccounts(account))
    assert text in shown_text(card)
    assert _buttons(card) == [*buttons, "Connecter iCloud"]


@pytest.mark.parametrize("problem", ContactAccountProblem)
@pytest.mark.parametrize("source", ContactSource)
def test_each_problem_is_explained(
    show: Show, source: ContactSource, problem: ContactAccountProblem
) -> None:
    before, after = (
        shown_text(show(FakeAccounts(replace(READY, source=source, problem=one))))
        for one in (None, problem)
    )
    assert len(after.splitlines()) == len(before.splitlines()) + 1


def test_google_is_absent_if_iris_is_not_registered(show: Show) -> None:
    accounts = FakeAccounts()
    del accounts.shown[GOOGLE]
    assert _buttons(show(accounts)) == ["Connecter iCloud"]


# ─── Ce que fait chaque bouton ───


def test_google_is_connected_updated_and_cancelled(show: Show) -> None:
    accounts = FakeAccounts()
    card = show(accounts)
    _click(card, "Connecter Google")
    _click(card, "Annuler")
    accounts.put(GOOGLE, status=Status.CONNECTED, count=2, read_at=READ_AT)
    _settle()
    _click(card, "Mettre à jour")
    assert [name for name, *_ in accounts.calls] == ["connect_google", "cancel", "refresh"]


@pytest.mark.parametrize("source", ContactSource)
def test_disconnecting_asks_first(
    show: Show, source: ContactSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    answers = iter([False, True])

    def _confirm(_parent: QWidget, _title: str, question: str, _action: str) -> bool:
        asked.append(question)
        return next(answers)

    monkeypatch.setattr(card_file, "confirm", _confirm)
    accounts = FakeAccounts(replace(READY, source=source))
    card = show(accounts)
    _click(card, "Se déconnecter")
    assert accounts.calls == []
    _click(card, "Se déconnecter")
    assert accounts.calls == [("disconnect_from", source.value)]
    assert "retire de ce PC les contacts" in asked[0]


def test_connecting_icloud(show: Show, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    accounts = FakeAccounts()
    card = show(accounts)
    _click(card, "Connecter iCloud")
    assert accounts.calls == [] and "Mots de passe pour applications" in shown_text(card)
    _click(card, "Ouvrir account.apple.com")
    assert opened == ["https://account.apple.com/"]
    password = _field(card, LETTERS_LABEL)
    assert password.echoMode() is QLineEdit.EchoMode.Password
    _fill(card, "ada@example.com", "abcd-efgh-ijkl-mnop")
    QTest.keyClick(password, Qt.Key.Key_Return)
    _settle()
    assert accounts.calls == [("connect_icloud", "ada@example.com", "abcd-efgh-ijkl-mnop")]
    # Un deuxième envoi, pendant le premier, ne part pas.
    QTest.keyClick(password, Qt.Key.Key_Return)
    assert len(accounts.calls) == 1 and not shown_button(card, "Se connecter").isEnabled()
    accounts.put(ICLOUD, status=Status.CONNECTED, count=3, read_at=READ_AT)
    _settle()
    # Accepté : le mot de passe ne reste pas dans la fenêtre.
    assert card.findChildren(QLineEdit) == [] and "Contacts : 3" in shown_text(card)


def test_a_wrong_password_is_explained_next_to_it(show: Show) -> None:
    accounts = FakeAccounts()
    card = show(accounts)
    _click(card, "Connecter iCloud")
    _fill(card, "ada@example.com", "faux")
    _click(card, "Se connecter")
    accounts.put(ICLOUD, status=Status.ABSENT, problem=Problem.WRONG_FORM)
    _settle()
    assert shown_text(card).count("seize lettres, comme") == 1
    # Il reste à corriger, sans tout retaper.
    assert _field(card, ADDRESS_LABEL).text() == "ada@example.com"
    assert shown_button(card, "Se connecter").isEnabled()


def test_giving_up_icloud_forgets_what_was_typed(show: Show) -> None:
    accounts = FakeAccounts(ContactAccount(ICLOUD, problem=Problem.WRONG_ADDRESS))
    card = show(accounts)
    _click(card, "Connecter iCloud")
    _fill(card, "ada", "abcd")
    _click(card, "Annuler")
    assert accounts.calls == [("cancel", "icloud")] and card.findChildren(QLineEdit) == []
    assert "Vérifie ton adresse" not in shown_text(card)
    assert "Connecter iCloud" in _buttons(card)


def test_signing_in_again_to_icloud_opens_the_form(show: Show) -> None:
    accounts = FakeAccounts(replace(IPHONE, problem=Problem.SIGNED_OUT))
    card = show(accounts)
    _click(card, "Se reconnecter")
    assert accounts.calls == [] and _field(card, LETTERS_LABEL).isVisibleTo(card)
    assert shown_text(card).count("Apple refuse cette adresse") == 1


def test_a_change_elsewhere_keeps_what_is_being_typed(show: Show) -> None:
    accounts = FakeAccounts()
    card = show(accounts)
    _click(card, "Connecter iCloud")
    _fill(card, "ada@example.com", "abcd")
    accounts.put(GOOGLE, status=Status.CONNECTED, count=3, read_at=READ_AT)
    _settle()
    assert _field(card, LETTERS_LABEL).text() == "abcd"


# ─── Langue et mise en page ───


def test_every_text_exists_in_english() -> None:
    texts: set[str] = set(card_file.APPLE_STEPS)
    for name, value in vars(card_file).items():
        if name.isupper() and isinstance(value, dict):
            texts |= {text for text in value.values() if isinstance(text, str)}
    texts |= {card_file.ABOUT, card_file.NOT_READ, card_file.APPLE_REFUSED, card_file.APPLE_INTRO}
    for node in ast.walk(ast.parse(inspect.getsource(card_file))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
            (argument,) = node.args
            if isinstance(argument, ast.Constant):
                texts.add(argument.value)
    names = set(card_file.SOURCE_NAMES.values())
    assert len(texts) > 30
    assert texts - names - set(_EN_TRANSLATIONS) == set()


@pytest.mark.parametrize("language", ["fr", "en"])
def test_nothing_is_cut_in_the_smallest_window(show: Show, language: str) -> None:
    if "Segoe UI" not in QFontDatabase.families():
        pytest.skip("largeurs vérifiables seulement avec la vraie police de l'app")
    translator.set_language(language)
    refused = replace(IPHONE, problem=Problem.SIGNED_OUT)
    card = show(FakeAccounts(READY, refused), width=_NARROWEST_PX)
    _click(card, "Se reconnecter" if language == "fr" else "Sign in again")
    assert card.width() <= _NARROWEST_PX
    for part in [*card.findChildren(QPushButton), *card.findChildren(QLabel)]:
        if part.isVisibleTo(card):
            assert part.width() >= part.minimumSizeHint().width(), part.text()
            assert part.height() >= part.heightForWidth(part.width()), part.text()


@pytest.mark.parametrize("name", list(THEMES))
def test_the_card_exists_in_every_theme(show: Show, name: str) -> None:
    theme_manager.set_theme(name)
    assert not show(FakeAccounts(READY, IPHONE)).grab().isNull()
