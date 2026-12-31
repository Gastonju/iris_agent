"""Comptes d'où viennent les contacts : connexion, lecture en arrière-plan, déconnexion."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from modules.autonomous_actions import contact_accounts
from modules.autonomous_actions.adapters import icloud_contacts
from modules.autonomous_actions.adapters.icloud_contacts import ICloudContacts
from modules.autonomous_actions.contact_accounts import ContactAccounts, create_contact_accounts
from shared.accounts import provider as provider_file
from shared.accounts.account_access import Grant
from shared.accounts.errors import (
    MissingAccessError,
    NotAllowedError,
    SignedOutError,
    SignInRefusedError,
    UnavailableError,
)
from shared.actions import Contact
from shared.app_settings import SettingsStore
from shared.contact_accounts import (
    ContactAccount,
    ContactAccountProblem,
    ContactAccountStatus,
    ContactSource,
)
from tests._fake_icloud import LOGIN, FakeICloud, read_vcards, vcard

GOOGLE, ICLOUD = ContactSource.GOOGLE, ContactSource.ICLOUD
Problem, Status = ContactAccountProblem, ContactAccountStatus
NOW = datetime(2026, 12, 31, 9)
ADA = Contact("Ada", "+33612345678", "ada@example.com")
BOB = Contact("Bob", "+33687654321")


class FakeKeeper:
    """Carnet en mémoire. `is_full` : plus rien ne s'y écrit."""

    def __init__(self) -> None:
        self.contacts: dict[str, tuple[Contact, ...]] = {}
        self.is_full = False

    def keep_account_contacts(self, source: str, contacts: Sequence[Contact]) -> bool:
        if not self.is_full:
            self.contacts[source] = tuple(contacts)
        return not self.is_full

    def forget_account_contacts(self, source: str) -> bool:
        if not self.is_full:
            self.contacts.pop(source, None)
        return not self.is_full


class FakeGoogle:
    """Compte Google qui répond ce que le test décide."""

    def __init__(self) -> None:
        self.kept: str | None = None
        self.given_back: list[str] = []
        self.sign_in_answer: Exception | None = None
        self.answer: tuple[Contact, ...] | Exception = (ADA,)
        self.is_cancelled: Callable[[], bool] = lambda: False

    @property
    def is_signed_in(self) -> bool:
        return self.kept is not None

    def sign_in(self, is_cancelled: Callable[[], bool]) -> Grant:
        self.is_cancelled = is_cancelled
        if self.sign_in_answer is not None:
            raise self.sign_in_answer
        return Grant("acces", "durable", "", 3600)

    def accept(self, grant: Grant) -> None:
        self.kept = grant.refresh_token

    def read(self) -> tuple[Contact, ...]:
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def forget(self) -> str | None:
        kept, self.kept = self.kept, None
        return kept

    def give_back(self, token: str) -> None:
        self.given_back.append(token)


@dataclass
class Scene:
    """Les deux comptes, sans aucun fil : `work` fait ce qui attend."""

    folder: Path
    keeper: FakeKeeper = field(default_factory=FakeKeeper)
    google: FakeGoogle = field(default_factory=FakeGoogle)
    apple: FakeICloud = field(default_factory=lambda: FakeICloud(vcard("Bob", "0687654321")))
    waiting: list[Callable[[], None]] = field(default_factory=list)
    now: datetime = NOW
    is_agenda_on_google: bool = False
    is_module_on: bool = True

    def __post_init__(self) -> None:
        self.restart()

    def restart(self) -> None:
        """Comme un nouveau lancement d'Iris."""
        self.accounts = ContactAccounts(
            self.keeper,
            self.google,  # type: ignore[arg-type]
            ICloudContacts(self.apple.client, read_vcards),
            SettingsStore(self.folder / "settings.json"),
            is_agenda_on_google=lambda: self.is_agenda_on_google,
            now=lambda: self.now,
            run=self.waiting.append,
        )

    def of(self, source: ContactSource) -> ContactAccount:
        return next(one for one in self.accounts.accounts() if one.source is source)

    def work(self) -> None:
        while self.waiting:
            self.waiting.pop(0)()

    def connect(self) -> None:
        """Connecte les deux comptes."""
        self.accounts.connect_google()
        self.accounts.connect_icloud(LOGIN.address, LOGIN.password)
        self.work()


@pytest.fixture
def scene(qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Scene:
    # Le pays du PC qui lance les tests ne doit rien changer.
    monkeypatch.setattr(contact_accounts.QLocale, "territoryToCode", lambda _: "FR")
    return Scene(tmp_path)


# ─── Se connecter ───


def test_nothing_is_read_before_signing_in(scene: Scene) -> None:
    assert scene.accounts.accounts() == (ContactAccount(GOOGLE), ContactAccount(ICLOUD))
    scene.accounts.refresh(GOOGLE)
    scene.accounts.refresh(ICLOUD)
    assert scene.waiting == []


def test_connecting_google(scene: Scene) -> None:
    seen: list[ContactAccountStatus] = []
    scene.accounts.changed.connect(lambda: seen.append(scene.of(GOOGLE).status))
    scene.accounts.connect_google()
    assert scene.of(GOOGLE).status is Status.SIGNING_IN
    scene.work()
    assert seen == [Status.SIGNING_IN, Status.READING, Status.CONNECTED]
    assert scene.of(GOOGLE) == ContactAccount(GOOGLE, Status.CONNECTED, 1, NOW)
    assert scene.keeper.contacts == {"google": (ADA,)}


def test_connecting_icloud(scene: Scene) -> None:
    scene.accounts.connect_icloud(f" {LOGIN.address}\n", "abcdefghijklmnop")
    assert scene.of(ICLOUD).status is Status.READING
    scene.work()
    assert scene.of(ICLOUD) == ContactAccount(ICLOUD, Status.CONNECTED, 1, NOW)
    # Le numéro est écrit comme l'attend un lien.
    assert scene.keeper.contacts == {"icloud": (BOB,)}
    assert scene.apple.logins == {f"{LOGIN.address}:{LOGIN.password}"}


@pytest.mark.parametrize(
    ("address", "password", "problem"),
    [
        ("ada", LOGIN.password, Problem.WRONG_ADDRESS),
        ("", LOGIN.password, Problem.WRONG_ADDRESS),
        (f"{'a' * 200}@example.com", LOGIN.password, Problem.WRONG_ADDRESS),
        (LOGIN.address, "MonVraiMotDePasse1", Problem.WRONG_FORM),
        (LOGIN.address, "", Problem.WRONG_FORM),
    ],
)
def test_the_real_password_is_never_sent(
    scene: Scene, address: str, password: str, problem: ContactAccountProblem
) -> None:
    scene.accounts.connect_icloud(address, password)
    assert scene.of(ICLOUD) == ContactAccount(ICLOUD, problem=problem)
    assert scene.waiting == [] and scene.apple.asked == []


def test_a_refused_apple_login_is_not_kept(scene: Scene) -> None:
    scene.apple.answers[1] = httpx.Response(401)
    scene.accounts.connect_icloud(LOGIN.address, LOGIN.password)
    scene.work()
    assert scene.of(ICLOUD) == ContactAccount(ICLOUD, problem=Problem.SIGNED_OUT)
    scene.restart()
    assert scene.of(ICLOUD) == ContactAccount(ICLOUD)


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (SignInRefusedError(), Problem.REFUSED),
        (MissingAccessError(), Problem.MISSING_ACCESS),
        (UnavailableError(), Problem.UNREACHABLE),
        (OSError(), Problem.UNREACHABLE),
    ],
)
def test_a_connection_that_fails_says_why(
    scene: Scene, error: Exception, problem: ContactAccountProblem
) -> None:
    scene.google.sign_in_answer = error
    scene.accounts.connect_google()
    scene.work()
    assert scene.of(GOOGLE) == ContactAccount(GOOGLE, problem=problem)
    assert not scene.google.is_signed_in


def test_giving_up_a_connection(scene: Scene) -> None:
    scene.accounts.connect_google()
    step = scene.waiting.pop()
    scene.accounts.cancel(GOOGLE)
    step()
    assert scene.google.is_cancelled()
    assert scene.of(GOOGLE) == ContactAccount(GOOGLE) and not scene.google.is_signed_in
    scene.accounts.connect_icloud(LOGIN.address, LOGIN.password)
    scene.accounts.cancel(ICLOUD)
    scene.work()
    assert scene.of(ICLOUD) == ContactAccount(ICLOUD)
    assert scene.apple.asked == [] and scene.keeper.contacts == {}


def test_accepting_then_giving_up_leaves_nothing_at_google(scene: Scene) -> None:
    """La page de Google a déjà répondu « oui » quand la personne clique sur « Annuler »."""
    for is_agenda, given_back in ((True, []), (False, ["durable"])):
        scene.is_agenda_on_google = is_agenda
        scene.accounts.connect_google()
        late: list[Callable[[], None]] = []
        scene.accounts._next.disconnect()
        scene.accounts._next.connect(late.append)
        scene.work()
        scene.accounts.cancel(GOOGLE)
        late.pop()()
        scene.work()
        assert scene.google.given_back == given_back and not scene.google.is_signed_in
        assert scene.of(GOOGLE) == ContactAccount(GOOGLE)


def test_useless_contacts_are_left_out(scene: Scene) -> None:
    odd = Contact("Zoé", "poste 12")
    mail = Contact("Léa", "#31#0612345678", "lea@example.com")
    scene.google.answer = (Contact("Sans rien"), Contact("", "+33612345678"), odd, mail, ADA)
    scene.accounts.connect_google()
    scene.work()
    # Celui qu'Iris peut appeler d'abord. Un numéro qui n'en est pas un ne s'affiche pas.
    assert scene.keeper.contacts["google"] == (ADA, replace(mail, phone=""))
    assert scene.of(GOOGLE).count == 2


def test_the_count_is_what_the_notebook_keeps(
    scene: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(contact_accounts, "MAX_CONTACTS", 2)
    scene.google.answer = (Contact("Léa", email="lea@example.com"), ADA, BOB)
    scene.accounts.connect_google()
    scene.work()
    assert scene.keeper.contacts["google"] == (ADA, BOB) and scene.of(GOOGLE).count == 2


# ─── Une panne garde les contacts d'avant ───


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (UnavailableError(), Problem.UNREACHABLE),
        (NotAllowedError(), Problem.NOT_ALLOWED),
        (SignedOutError(), Problem.SIGNED_OUT),
        (RuntimeError("ada@example.com"), Problem.UNREACHABLE),
    ],
)
def test_a_failed_reading_keeps_the_contacts(
    scene: Scene, error: Exception, problem: ContactAccountProblem, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    scene.connect()
    scene.google.answer = error
    scene.accounts.refresh(GOOGLE)
    scene.work()
    assert scene.of(GOOGLE) == ContactAccount(GOOGLE, Status.CONNECTED, 1, NOW, problem)
    assert scene.keeper.contacts["google"] == (ADA,)
    assert "example" not in caplog.text and type(error).__name__ in caplog.text


def test_a_reading_cut_in_the_middle_keeps_the_contacts(scene: Scene) -> None:
    scene.connect()
    scene.apple.answers[len(scene.apple.asked) + 5] = httpx.Response(207, text="<multistatus")
    scene.accounts.refresh(ICLOUD)
    scene.work()
    assert scene.of(ICLOUD).problem is Problem.UNREACHABLE
    assert scene.keeper.contacts["icloud"] == (BOB,)


def test_an_access_apple_refuses_is_said_until_it_works_again(scene: Scene) -> None:
    scene.connect()
    scene.apple.answers = {number: httpx.Response(401) for number in range(1, 50)}
    scene.accounts.refresh(ICLOUD)
    scene.work()
    refused = ContactAccount(ICLOUD, Status.CONNECTED, 1, NOW, Problem.SIGNED_OUT)
    assert scene.of(ICLOUD) == refused
    # « Se reconnecter », puis « Annuler ».
    scene.accounts.connect_icloud(LOGIN.address, LOGIN.password)
    scene.accounts.cancel(ICLOUD)
    assert scene.of(ICLOUD) == refused
    # Renvoyer sans fin un mot de passe refusé ferait bloquer le compte.
    scene.waiting.clear()
    scene.now = NOW + timedelta(days=1)
    scene.accounts.start(lambda: True)
    scene.accounts._refresh_old()
    assert scene.of(ICLOUD) == refused and scene.of(GOOGLE).status is Status.READING
    scene.apple.answers = {}
    scene.accounts.connect_icloud(LOGIN.address, LOGIN.password)
    scene.work()
    scene.accounts.cancel(ICLOUD)
    assert scene.of(ICLOUD) == ContactAccount(ICLOUD, Status.CONNECTED, 1, scene.now)


def test_a_new_login_that_apple_refuses_says_nothing_of_the_old_one(scene: Scene) -> None:
    scene.connect()
    scene.apple.answers[len(scene.apple.asked) + 1] = httpx.Response(401)
    scene.accounts.connect_icloud(LOGIN.address, LOGIN.password)
    scene.work()
    assert scene.of(ICLOUD).problem is Problem.SIGNED_OUT
    scene.accounts.cancel(ICLOUD)
    assert scene.of(ICLOUD) == ContactAccount(ICLOUD, Status.CONNECTED, 1, NOW)


def test_an_access_lost_at_google(scene: Scene) -> None:
    scene.connect()
    scene.google.kept, scene.google.answer = None, SignedOutError()
    scene.accounts._read(scene.accounts._links[GOOGLE], scene.google.read)
    scene.work()
    lost = ContactAccount(GOOGLE, Status.EXPIRED, 1, NOW, Problem.SIGNED_OUT)
    assert scene.of(GOOGLE) == lost
    # Au lancement suivant aussi, les contacts gardés peuvent encore être retirés.
    scene.restart()
    assert scene.of(GOOGLE) == lost and "google" in scene.keeper.contacts
    scene.accounts.disconnect_from(GOOGLE)
    assert scene.of(GOOGLE) == ContactAccount(GOOGLE) and "google" not in scene.keeper.contacts


def test_a_notebook_that_does_not_open(scene: Scene) -> None:
    scene.keeper.is_full = True
    scene.connect()
    for source in ContactSource:
        assert scene.of(source) == ContactAccount(
            source, Status.CONNECTED, problem=Problem.NOT_KEPT
        )
    scene.keeper.is_full = False
    scene.accounts.refresh(GOOGLE)
    scene.work()
    assert scene.of(GOOGLE) == ContactAccount(GOOGLE, Status.CONNECTED, 1, NOW)


# ─── Une fois par jour ───


def _read_at_start(scene: Scene) -> list[ContactSource]:
    scene.restart()
    scene.accounts.start(lambda: scene.is_module_on)
    assert scene.accounts._timer.isActive() and scene.waiting == []
    return _read_alone(scene)


def _read_alone(scene: Scene) -> list[ContactSource]:
    """Ce qu'Iris relit d'elle-même quand son minuteur sonne."""
    scene.accounts._timer.timeout.emit()
    asked = [one.source for one in scene.accounts.accounts() if one.status is Status.READING]
    scene.work()
    return asked


def test_accounts_are_read_again_once_a_day(scene: Scene) -> None:
    assert _read_at_start(scene) == []
    scene.connect()
    scene.now = NOW.replace(hour=23)
    assert _read_at_start(scene) == []
    scene.now = NOW + timedelta(days=1, hours=-1)
    assert _read_at_start(scene) == [GOOGLE, ICLOUD]
    assert _read_at_start(scene) == []


def test_accounts_are_read_again_while_iris_stays_open(scene: Scene) -> None:
    """Martial change de numéro dans son téléphone, et Iris n'est jamais fermée."""
    scene.connect()
    scene.accounts.start(lambda: scene.is_module_on)
    assert _read_alone(scene) == []
    assert scene.accounts._timer.isActive() and not scene.accounts._timer.isSingleShot()
    assert scene.accounts._timer.interval() == 30 * 60 * 1000
    scene.now, scene.google.answer = NOW + timedelta(days=5), UnavailableError()
    assert _read_alone(scene) == [GOOGLE, ICLOUD]
    # Le Wi-Fi n'était pas prêt.
    scene.google.answer = (replace(ADA, phone="+33699999999"),)
    assert _read_alone(scene) == [GOOGLE]
    assert scene.keeper.contacts["google"][0].phone == "+33699999999"
    assert _read_alone(scene) == []


def test_nothing_is_read_while_the_module_is_off(scene: Scene) -> None:
    scene.connect()
    scene.now, scene.is_module_on = NOW + timedelta(days=1), False
    assert _read_at_start(scene) == [] and _read_alone(scene) == []
    scene.is_module_on = True
    assert _read_alone(scene) == [GOOGLE, ICLOUD]


def test_a_reading_missed_today_is_tried_again_at_the_next_start(scene: Scene) -> None:
    scene.connect()
    scene.now, scene.google.answer = NOW + timedelta(days=1), UnavailableError()
    assert _read_at_start(scene) == [GOOGLE, ICLOUD]
    assert _read_at_start(scene) == [GOOGLE]


def test_only_one_reading_at_a_time(scene: Scene) -> None:
    scene.connect()
    scene.accounts.refresh(GOOGLE)
    scene.accounts.refresh(GOOGLE)
    assert len(scene.waiting) == 1


@pytest.mark.parametrize(
    "saved",
    [
        *(3, [], {"google": 3}, {"google": {}}, {"google": {"count": -1, "read_at": "hier"}}),
        {"google": {"count": True, "read_at": 5}},
    ],
)
def test_damaged_settings_are_ignored(scene: Scene, saved: object) -> None:
    scene.google.kept = "durable"
    SettingsStore(scene.folder / "settings.json").set("contact_accounts", saved)
    scene.restart()
    assert scene.of(GOOGLE) == ContactAccount(GOOGLE, Status.CONNECTED)


def test_the_settings_say_nothing_of_the_contacts(scene: Scene) -> None:
    scene.connect()
    written = (scene.folder / "settings.json").read_text(encoding="utf-8")
    for private in ("Ada", "Bob", "612345678", "example", "abcd", "durable"):
        assert private not in written


# ─── Se déconnecter ───


def test_disconnecting_removes_the_access_and_the_contacts(scene: Scene) -> None:
    scene.connect()
    scene.accounts.disconnect_from(GOOGLE)
    assert scene.of(GOOGLE) == ContactAccount(GOOGLE) and not scene.google.is_signed_in
    assert scene.keeper.contacts == {"icloud": (BOB,)}
    scene.work()
    assert scene.google.given_back == ["durable"]
    scene.accounts.disconnect_from(ICLOUD)
    assert scene.keeper.contacts == {} and scene.waiting == []
    scene.restart()
    assert scene.accounts.accounts() == (ContactAccount(GOOGLE), ContactAccount(ICLOUD))


def test_the_agenda_stays_connected(scene: Scene) -> None:
    """Google retire tous les accès d'Iris à la fois : rendre l'un couperait aussi l'agenda."""
    scene.connect()
    scene.is_agenda_on_google = True
    scene.accounts.disconnect_from(GOOGLE)
    scene.work()
    assert not scene.google.is_signed_in and scene.google.given_back == []


@pytest.mark.parametrize("source", ContactSource)
def test_an_answer_that_comes_after_disconnecting_is_dropped(
    scene: Scene, source: ContactSource
) -> None:
    scene.connect()
    scene.accounts.refresh(source)
    late = scene.waiting.pop()
    scene.accounts.disconnect_from(source)
    asked = len(scene.apple.asked)
    late()
    assert scene.of(source) == ContactAccount(source) and source not in scene.keeper.contacts
    # Le mot de passe n'est plus envoyé non plus.
    assert len(scene.apple.asked) == asked


def test_an_icloud_login_accepted_too_late_is_not_kept(scene: Scene) -> None:
    scene.accounts.connect_icloud(LOGIN.address, LOGIN.password)
    link = scene.accounts._links[ICLOUD]
    # Déconnecté entre la dernière réponse d'Apple et le retour dans Iris.
    late = scene.waiting.pop()
    kept: list[object] = []
    scene.accounts._next.disconnect()
    scene.accounts._next.connect(kept.append)
    late()
    scene.accounts.disconnect_from(ICLOUD)
    (step,) = kept
    step()  # type: ignore[operator]
    assert link.shown == ContactAccount(ICLOUD) and scene.keeper.contacts == {}
    scene.restart()
    assert scene.of(ICLOUD) == ContactAccount(ICLOUD)


def test_contacts_that_could_not_be_removed(scene: Scene) -> None:
    scene.connect()
    scene.keeper.is_full = True
    scene.accounts.disconnect_from(ICLOUD)
    assert scene.of(ICLOUD) == ContactAccount(ICLOUD, Status.EXPIRED, 1, NOW, Problem.NOT_REMOVED)
    scene.keeper.is_full = False
    scene.accounts.disconnect_from(ICLOUD)
    assert scene.of(ICLOUD) == ContactAccount(ICLOUD) and "icloud" not in scene.keeper.contacts


def test_an_access_that_stays_in_the_vault_is_not_said_gone(
    scene: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene.connect()
    with monkeypatch.context() as broken:
        broken.setattr(icloud_contacts, "delete_long_secret", lambda _: False)
        scene.accounts.disconnect_from(ICLOUD)
    assert scene.of(ICLOUD).problem is Problem.NOT_REMOVED
    assert "icloud" not in scene.keeper.contacts
    scene.accounts.disconnect_from(ICLOUD)
    assert scene.of(ICLOUD) == ContactAccount(ICLOUD)


def test_an_access_the_vault_refused_to_delete_is_not_used_alone(scene: Scene) -> None:
    scene.connect()
    scene.accounts.disconnect_from(GOOGLE)
    scene.work()
    scene.google.kept = "durable"
    scene.now = NOW + timedelta(days=1)
    assert _read_at_start(scene) == [ICLOUD]


def test_stopping_drops_what_was_waiting(scene: Scene) -> None:
    scene.connect()
    scene.google.answer = (ADA, BOB)
    scene.accounts.refresh(GOOGLE)
    scene.accounts.start(lambda: True)
    scene.accounts.stop()
    scene.work()
    assert scene.keeper.contacts["google"] == (ADA,)
    assert not scene.accounts._timer.isActive() and scene.google.is_signed_in


# ─── Assemblage ───


def test_google_is_offered_only_if_iris_is_registered(
    scene: Scene, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = SettingsStore(tmp_path / "autre.json")

    def _sources() -> list[ContactSource]:
        made = create_contact_accounts(scene.keeper, read_vcards, settings, lambda: False)
        made.connect_google()
        return [account.source for account in made.accounts()]

    assert _sources() == [ICLOUD]
    file = tmp_path / "identity.json"
    file.write_text('{"google": {"client_id": "iris"}}', encoding="utf-8")
    monkeypatch.setattr(provider_file, "_IDENTITY_FILE", file)
    asked: list[object] = []
    monkeypatch.setattr(contact_accounts, "GoogleContacts", lambda *given: FakeGoogle())
    monkeypatch.setattr(contact_accounts, "_in_thread", asked.append)
    assert _sources() == [GOOGLE, ICLOUD] and len(asked) == 1


def test_a_real_thread_answers_on_the_window_thread(scene: Scene) -> None:
    accounts = ContactAccounts(
        scene.keeper,
        scene.google,  # type: ignore[arg-type]
        ICloudContacts(scene.apple.client, read_vcards),
        SettingsStore(scene.folder / "fil.json"),
        now=lambda: NOW,
    )
    loop, threads = QEventLoop(), []
    accounts.changed.connect(lambda: threads.append(accounts.thread().isCurrentThread()))
    accounts.changed.connect(
        lambda: loop.quit() if accounts.accounts()[1].status is Status.CONNECTED else None
    )
    QTimer.singleShot(5_000, loop.quit)
    accounts.connect_icloud(LOGIN.address, LOGIN.password)
    loop.exec()
    assert accounts.accounts()[1].count == 1 and all(threads)
