"""Carnet d'Autonomous Actions : contacts, nom des réservations, actions terminées, chiffrés."""

from __future__ import annotations

import base64
import json
import re
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from modules.autonomous_actions.adapters import sealed_notebook
from modules.autonomous_actions.adapters.sealed_notebook import MAX_HISTORY, SealedNotebook
from shared.actions import MAX_CONTACTS, MAX_SHORT_CHARS, Contact, PastAction
from shared.security.sealed_text import seal
from tests._holdings import FakeVault

DONE_AT = datetime(2026, 12, 29, 18, 5, 12)
THOMAS = Contact("Thomas", "+33612345678", "thomas@example.com")
TABLE = PastAction(DONE_AT, "Table : Chez Ada", datetime(2027, 1, 1, 20))


@pytest.fixture
def file(tmp_path: Path) -> Path:
    """Un carnet qui n'existe pas encore, dans un dossier qui n'existe pas non plus."""
    return tmp_path / "actions" / "carnet.txt"


def _save(file: Path, content: object) -> None:
    """Écrit un carnet bien chiffré, au contenu quelconque."""
    sealed = seal(json.dumps(content), sealed_notebook._KEY_NAME)
    assert sealed is not None
    file.parent.mkdir(exist_ok=True)
    file.write_text(sealed, encoding="ascii")


def _is_empty(notebook: SealedNotebook) -> bool:
    return (notebook.booking_name, notebook.contacts, notebook.history) == ("", (), ())


def _writes(notebook: SealedNotebook) -> list[bool]:
    """Essaie chaque façon d'écrire."""
    return [
        notebook.set_booking_name("Martin"),
        notebook.keep_contact(THOMAS),
        notebook.forget_contact("Thomas"),
        notebook.keep_account_contacts("google", [THOMAS]),
        notebook.forget_account_contacts("google"),
        notebook.add_to_history(TABLE),
        notebook.clear_history(),
    ]


def test_the_key_keeps_its_name(file: Path, sealing_vault: FakeVault) -> None:
    """Rebaptisée, elle ne serait plus trouvée, et les carnets existants ne s'ouvriraient plus."""
    SealedNotebook(file).keep_contact(THOMAS)
    assert set(sealing_vault.secrets) == {"autonomous_actions_notebook_key"}


def test_a_new_notebook_is_empty_and_not_broken(file: Path, sealing_vault: FakeVault) -> None:
    """Lire ne crée ni fichier ni clé."""
    notebook = SealedNotebook(file)
    assert _is_empty(notebook) and not notebook.is_broken
    assert not file.parent.exists() and sealing_vault.secrets == {}


def test_everything_comes_back_after_a_restart(file: Path) -> None:
    """Dates, journée entière et accents compris."""
    notebook = SealedNotebook(file)
    all_day = PastAction(DONE_AT, "Fête de Zoé", datetime(2027, 1, 2), is_all_day=True)
    message = PastAction(DONE_AT, "Message à Thomas")
    assert notebook.set_booking_name(" Gaëlle  Martin ")
    assert notebook.keep_contact(THOMAS)
    assert all(notebook.add_to_history(past) for past in (TABLE, all_day, message))
    for known in (notebook, SealedNotebook(file)):
        assert known.booking_name == "Gaëlle Martin"
        assert known.contacts == (THOMAS,)
        assert known.history == (message, all_day, TABLE)
        assert not known.is_broken


def test_nothing_can_be_read_in_the_file(file: Path) -> None:
    """Un seul fichier, et aucun reste d'écriture à côté."""
    notebook = SealedNotebook(file)
    notebook.set_booking_name("Martin")
    notebook.keep_contact(THOMAS)
    notebook.add_to_history(TABLE)
    assert list(file.parent.iterdir()) == [file]
    content = file.read_bytes()
    # « Ada » seul tombe par hasard dans un texte chiffré, une fois sur 700.
    for private in (b"Martin", b"Thomas", b"612345678", b"Chez Ada", b"contacts"):
        assert private not in content + base64.b64decode(content)


# ─── Contacts ─────────────────────────────────────────────────────────────────


def test_a_contact_of_the_same_name_is_replaced(file: Path) -> None:
    """Sans regarder les majuscules, ni pour garder ni pour oublier."""
    notebook = SealedNotebook(file)
    notebook.keep_contact(THOMAS)
    assert notebook.keep_contact(Contact("THOMAS", email="autre@example.com"))
    assert notebook.contacts == (Contact("THOMAS", email="autre@example.com"),)
    assert notebook.forget_contact("inconnu")
    assert len(notebook.contacts) == 1
    assert notebook.forget_contact(" thomas ")
    assert notebook.contacts == () and SealedNotebook(file).contacts == ()


def test_a_full_notebook_can_still_rename(file: Path) -> None:
    """D'un seul coup : en deux, le nouveau nom serait refusé, puis l'ancien effacé."""
    _save(file, {"contacts": [{"name": f"n{number:03}"} for number in range(MAX_CONTACTS)]})
    notebook = SealedNotebook(file)
    assert notebook.keep_contact(Contact("Zoé", THOMAS.phone), " N000 ")
    names = [one.name for one in SealedNotebook(file).contacts]
    assert len(names) == MAX_CONTACTS and "n000" not in names and names[-1] == "Zoé"
    assert not notebook.keep_contact(THOMAS, "inconnu")
    assert [one.name for one in notebook.contacts] == names


def test_contacts_are_sorted_without_accents_nor_capitals(file: Path) -> None:
    """« Élodie » entre « Denis » et « farid »."""
    notebook = SealedNotebook(file)
    for name in ("farid", "Élodie", "Zoé", "Denis", "élise"):
        notebook.keep_contact(Contact(name))
    names = ["Denis", "élise", "Élodie", "farid", "Zoé"]
    assert [one.name for one in notebook.contacts] == names
    assert [one.name for one in SealedNotebook(file).contacts] == names


def test_a_full_notebook_forgets_nobody(file: Path) -> None:
    """Le contact de trop est refusé, un ancien se corrige encore."""
    _save(file, {"contacts": [{"name": f"n{number:03}"} for number in range(MAX_CONTACTS + 5)]})
    notebook = SealedNotebook(file)
    assert len(notebook.contacts) == MAX_CONTACTS
    assert not notebook.keep_contact(THOMAS)
    assert len(notebook.contacts) == MAX_CONTACTS and not notebook.is_broken
    assert notebook.keep_contact(Contact("N000", THOMAS.phone))
    assert notebook.contacts[0] == Contact("N000", THOMAS.phone)


def test_a_strange_contact_is_cleaned_or_refused(file: Path) -> None:
    """Un numéro trop long n'est pas coupé : ce serait celui d'un autre."""
    notebook = SealedNotebook(file)
    assert not notebook.keep_contact(Contact(" \n\x00"))
    assert not file.exists()
    assert notebook.keep_contact(Contact(" Zoé\n\x00Petit ", "0" * 500, "a@example.com"))
    assert notebook.contacts == (Contact("Zoé Petit", "", "a@example.com"),)
    assert SealedNotebook(file).contacts == notebook.contacts


# ─── Contacts d'un compte ─────────────────────────────────────────────────────

ZOE = Contact("Zoé", "+33611111111")
OTHER_ZOE = Contact("Zoé", "+33622222222", "zoe@example.com")


def _from(source: str, *contacts: Contact) -> tuple[Contact, ...]:
    return tuple(replace(contact, source=source) for contact in contacts)


def test_an_account_is_replaced_in_one_go(file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Une seule écriture. Ni ceux de la personne ni ceux de l'autre compte ne bougent."""
    notebook = SealedNotebook(file)
    notebook.set_booking_name("Martin")
    notebook.keep_contact(THOMAS)
    assert notebook.keep_account_contacts("icloud", [Contact("Ada", "+33633333333")])
    assert notebook.keep_account_contacts("google", [ZOE, Contact("Léa", "+33644444444")])
    written: list[str] = []
    write = Path.write_text

    def count(path: Path, *args: Any, **options: Any) -> int:
        written.append(path.name)
        return write(path, *args, **options)

    monkeypatch.setattr(Path, "write_text", count)
    # Léa n'est plus dans le compte.
    assert notebook.keep_account_contacts("google", [OTHER_ZOE])
    assert written == ["carnet.tmp"]
    ada, zoe = *_from("icloud", Contact("Ada", "+33633333333")), *_from("google", OTHER_ZOE)
    for known in (notebook, SealedNotebook(file)):
        assert known.contacts == (ada, THOMAS, zoe) and known.booking_name == "Martin"
    assert notebook.forget_account_contacts("google")
    assert SealedNotebook(file).contacts == (ada, THOMAS)


def test_two_people_of_the_same_name_stay_two(file: Path) -> None:
    """Dans un compte, le nom n'est la clé de rien."""
    notebook = SealedNotebook(file)
    without_number = Contact("Zoé", email="z@example.com")
    assert notebook.keep_account_contacts("google", [ZOE, OTHER_ZOE, without_number])
    assert SealedNotebook(file).contacts == _from("google", ZOE, OTHER_ZOE, without_number)


def test_the_same_person_in_two_accounts_is_shown_once(file: Path) -> None:
    """Le même nom et le même numéro : sinon son prénom désignerait deux personnes."""
    notebook = SealedNotebook(file)
    completed = replace(ZOE, name="ZOÉ", email="zoe@example.com")
    notebook.keep_account_contacts("google", [ZOE, ZOE])
    notebook.keep_account_contacts("icloud", [completed])
    (zoe,) = notebook.contacts
    assert (zoe.phone, zoe.email) == (ZOE.phone, completed.email)
    # Un compte s'en va, l'autre la garde.
    notebook.forget_account_contacts("icloud")
    assert notebook.contacts == _from("google", ZOE)


def test_what_the_person_wrote_wins(file: Path) -> None:
    """Dans les deux sens, et ceux du compte reviennent si elle retire le sien."""
    notebook = SealedNotebook(file)
    mine = Contact("ZOÉ", "+33699999999")
    notebook.keep_account_contacts("google", [ZOE, OTHER_ZOE])
    assert notebook.keep_contact(mine) and notebook.contacts == (mine,)
    assert notebook.keep_account_contacts("google", [OTHER_ZOE])
    assert SealedNotebook(file).contacts == (mine,)
    # Renommer le sien ne touche pas à ceux du compte.
    assert notebook.keep_contact(replace(mine, name="Ada"), "ZOÉ")
    assert notebook.contacts == (replace(mine, name="Ada"), *_from("google", OTHER_ZOE))
    # « Retirer » ne retire que les siens.
    assert notebook.forget_contact("Ada") and notebook.forget_contact("Zoé")
    assert SealedNotebook(file).contacts == _from("google", OTHER_ZOE)


def test_a_contact_written_without_a_number_does_not_hide_the_one_that_has_it(file: Path) -> None:
    """Sinon, « appelle Zoé » ne trouverait personne alors que son compte connaît son numéro."""
    notebook = SealedNotebook(file)
    mine = Contact("ZOÉ", email="zoe@example.com")
    without_number = Contact("Zoé", email="vieux@example.com")
    assert notebook.keep_contact(mine)
    notebook.keep_account_contacts("google", [ZOE, without_number])
    assert notebook.contacts == (mine, *_from("google", ZOE))


def test_a_contact_kept_by_hand_is_hers(file: Path) -> None:
    """Même copié d'un compte : sinon la lecture suivante l'effacerait."""
    notebook = SealedNotebook(file)
    assert notebook.keep_contact(replace(ZOE, source="google"))
    assert notebook.contacts == (ZOE,)
    assert notebook.forget_account_contacts("google") and notebook.contacts == (ZOE,)


@pytest.mark.parametrize("source", ["", " ", "\u200b"])
def test_an_account_without_a_name_changes_nothing(file: Path, source: str) -> None:
    """Sans lui, un contact est à la personne : elle les perdrait tous."""
    notebook = SealedNotebook(file)
    notebook.keep_contact(THOMAS)
    assert not notebook.keep_account_contacts(source, [ZOE])
    assert not notebook.forget_account_contacts(source)
    assert notebook.contacts == (THOMAS,) and SealedNotebook(file).contacts == (THOMAS,)


def test_what_an_account_gives_is_cleaned(file: Path) -> None:
    notebook = SealedNotebook(file)
    strange = [Contact(" \n"), Contact(" Zoé\u200b ", "0" * 500, "z@example.com", "autre")]
    assert notebook.keep_account_contacts("google", strange)
    assert notebook.contacts == _from("google", Contact("Zoé", "", "z@example.com"))


def test_a_full_account_forgets_nobody_else(file: Path) -> None:
    """Chaque compte a sa limite : la personne peut encore écrire un contact."""
    notebook = SealedNotebook(file)
    notebook.keep_contact(THOMAS)
    many = [Contact(f"n{number:05}", ZOE.phone) for number in range(MAX_CONTACTS + 3)]
    assert notebook.keep_account_contacts("google", many)
    assert notebook.keep_account_contacts("icloud", [Contact("Ada", ZOE.phone)])
    assert notebook.keep_contact(ZOE)
    for known in (notebook, SealedNotebook(file)):
        names = [one.name for one in known.contacts]
        assert len(names) == MAX_CONTACTS + 3
        assert {"Ada", "Thomas", "Zoé", "n00000"} <= set(names)
        assert f"n{MAX_CONTACTS:05}" not in names


def test_a_notebook_from_before_the_accounts_still_opens(file: Path) -> None:
    """Sans « source », la personne a écrit ses contacts elle-même."""
    _save(file, {"contacts": [{"name": "Thomas", "phone": THOMAS.phone, "email": THOMAS.email}]})
    notebook = SealedNotebook(file)
    assert notebook.contacts == (THOMAS,) and notebook.contacts[0].source == ""
    assert notebook.keep_account_contacts("google", [ZOE])
    assert SealedNotebook(file).contacts == (THOMAS, *_from("google", ZOE))


# ─── Actions terminées ────────────────────────────────────────────────────────


def test_the_oldest_actions_are_forgotten(file: Path) -> None:
    """La plus récente d'abord."""
    notebook = SealedNotebook(file)
    for number in range(MAX_HISTORY + 3):
        assert notebook.add_to_history(PastAction(DONE_AT + timedelta(days=number), f"n{number}"))
    for known in (notebook, SealedNotebook(file)):
        assert len(known.history) == MAX_HISTORY
        assert (known.history[0].title, known.history[-1].title) == (f"n{MAX_HISTORY + 2}", "n3")
    assert not notebook.add_to_history(PastAction(DONE_AT, " "))
    assert notebook.clear_history()
    assert notebook.history == () and SealedNotebook(file).history == ()


def test_clearing_the_past_keeps_the_rest(file: Path) -> None:
    """Contacts et nom des réservations n'ont rien à voir avec l'historique."""
    notebook = SealedNotebook(file)
    notebook.set_booking_name("Martin")
    notebook.keep_contact(THOMAS)
    notebook.add_to_history(TABLE)
    notebook.clear_history()
    assert SealedNotebook(file).contacts == (THOMAS,)
    assert SealedNotebook(file).booking_name == "Martin"


# ─── Pannes ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "damaged", [b"", b"abc", b"\xff\xfe\x00", "é".encode(), b"A" * 400, b'{"contacts": []}']
)
def test_a_damaged_file_is_never_replaced(file: Path, damaged: bytes) -> None:
    """Il reste tel quel, pour être peut-être réparé."""
    SealedNotebook(file).keep_contact(THOMAS)
    file.write_bytes(damaged)
    notebook = SealedNotebook(file)
    assert notebook.is_broken and _is_empty(notebook)
    assert _writes(notebook) == [False] * 7
    assert notebook.is_broken and _is_empty(notebook)
    assert file.read_bytes() == damaged and list(file.parent.iterdir()) == [file]


def test_a_file_the_system_holds_is_never_replaced(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un antivirus ou une sauvegarde le retient : le croire absent effacerait tous les contacts."""
    SealedNotebook(file).keep_contact(THOMAS)
    saved = file.read_bytes()

    def refuse(*_: object, **__: object) -> str:
        raise PermissionError(13, "Access is denied")

    with monkeypatch.context() as held:
        held.setattr(Path, "read_text", refuse)
        notebook = SealedNotebook(file)
    assert notebook.is_broken and _writes(notebook) == [False] * 7
    assert file.read_bytes() == saved
    # Il est de nouveau libre : rien n'est mis de côté.
    assert not notebook.start_over() and notebook.contacts == (THOMAS,)


def test_a_mute_vault_loses_nothing(file: Path, sealing_vault: FakeVault) -> None:
    """Au démarrage : rien n'est lu, rien n'est écrit, la clé n'est pas remplacée."""
    SealedNotebook(file).keep_contact(THOMAS)
    saved, secrets = file.read_bytes(), dict(sealing_vault.secrets)
    sealing_vault.is_answering = False
    notebook = SealedNotebook(file)
    assert notebook.is_broken and _is_empty(notebook)
    sealing_vault.is_answering = True
    # Il répond de nouveau, mais ce carnet-ci n'a rien lu : il effacerait tout.
    assert _writes(notebook) == [False] * 7
    assert (file.read_bytes(), sealing_vault.secrets) == (saved, secrets)
    assert SealedNotebook(file).contacts == (THOMAS,)


def test_a_lost_key_is_not_replaced(file: Path, sealing_vault: FakeVault) -> None:
    """Une nouvelle clé rendrait l'ancien fichier illisible pour toujours."""
    SealedNotebook(file).keep_contact(THOMAS)
    saved = file.read_bytes()
    sealing_vault.secrets.clear()
    notebook = SealedNotebook(file)
    assert notebook.is_broken and _writes(notebook) == [False] * 7
    assert file.read_bytes() == saved and sealing_vault.secrets == {}


def test_nothing_is_written_when_the_vault_goes_mute(file: Path, sealing_vault: FakeVault) -> None:
    """Dès la première écriture, puis en cours de route."""
    sealing_vault.is_answering = False
    notebook = SealedNotebook(file)
    assert not notebook.is_broken
    assert _writes(notebook) == [False] * 7
    assert notebook.is_broken and _is_empty(notebook) and not file.exists()
    sealing_vault.is_answering = True
    assert notebook.keep_contact(THOMAS) and not notebook.is_broken
    sealing_vault.is_answering = False
    assert not notebook.set_booking_name("Martin")
    assert notebook.is_broken and notebook.booking_name == ""
    sealing_vault.is_answering = True
    assert SealedNotebook(file).contacts == (THOMAS,)


@pytest.mark.parametrize("step", ["write_text", "replace"])
def test_a_full_disk_leaves_the_old_notebook(
    file: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """Entier sur le disque, et l'écran continue de montrer ce qui est vraiment gardé."""
    notebook = SealedNotebook(file)
    notebook.keep_contact(THOMAS)

    def refuse(path: Path, *_: object, **__: object) -> None:
        if step == "write_text":
            path.write_bytes(b"la moitie")
        raise OSError(28, "No space left", str(path))

    with monkeypatch.context() as disk:
        disk.setattr(Path, step, refuse)
        assert _writes(notebook) == [False] * 7
    assert notebook.contacts == (THOMAS,) and not notebook.is_broken
    assert SealedNotebook(file).contacts == (THOMAS,)


# ─── Repartir de zéro ─────────────────────────────────────────────────────────


def _set_aside(file: Path) -> Path:
    """L'ancien carnet, seul à côté du nouveau, avec la date et l'heure dans son nom."""
    (aside,) = [path for path in file.parent.iterdir() if path != file]
    assert re.fullmatch(r"carnet\.\d{8}-\d{6}\.txt", aside.name)
    return aside


@pytest.mark.parametrize("damaged", [b"", b"abc", b"\xff\xfe\x00", b"A" * 400])
def test_a_damaged_notebook_is_set_aside_not_deleted(
    file: Path, sealing_vault: FakeVault, damaged: bytes
) -> None:
    """Le nouveau est vide et sert aussitôt. La clé, elle, sert encore."""
    SealedNotebook(file).keep_contact(THOMAS)
    secrets = dict(sealing_vault.secrets)
    file.write_bytes(damaged)
    notebook = SealedNotebook(file)
    assert notebook.start_over()
    assert not notebook.is_broken and _is_empty(notebook)
    assert not file.exists() and _set_aside(file).read_bytes() == damaged
    assert _writes(notebook) == [True] * 7
    assert notebook.keep_contact(THOMAS)
    again = SealedNotebook(file)
    assert again.contacts == (THOMAS,) and not again.is_broken
    assert sealing_vault.secrets == secrets
    assert _set_aside(file).read_bytes() == damaged


def test_a_lost_key_can_be_replaced_once_the_old_notebook_is_aside(
    file: Path, sealing_vault: FakeVault
) -> None:
    """L'ancien carnet reste entier : sa clé peut revenir."""
    SealedNotebook(file).keep_contact(THOMAS)
    saved, secrets = file.read_bytes(), dict(sealing_vault.secrets)
    sealing_vault.secrets.clear()
    notebook = SealedNotebook(file)
    assert notebook.start_over() and notebook.set_booking_name("Martin")
    assert SealedNotebook(file).booking_name == "Martin"
    aside = _set_aside(file)
    assert aside.read_bytes() == saved
    sealing_vault.secrets.update(secrets)
    assert SealedNotebook(aside).contacts == (THOMAS,)


def test_another_kind_of_content_can_be_set_aside(file: Path) -> None:
    """Il s'ouvre avec la bonne clé, mais ce n'est pas un carnet."""
    _save(file, ["abc"])
    notebook = SealedNotebook(file)
    assert notebook.start_over() and not notebook.is_broken
    assert _set_aside(file).stat().st_size > 0


def test_a_notebook_that_opens_is_never_set_aside(file: Path, sealing_vault: FakeVault) -> None:
    """Ni celui qui n'existe pas encore : rien n'est créé, pas même une clé."""
    assert not SealedNotebook(file).start_over()
    assert not file.parent.exists() and sealing_vault.secrets == {}
    notebook = SealedNotebook(file)
    notebook.keep_contact(THOMAS)
    saved = file.read_bytes()
    assert not notebook.start_over()
    assert notebook.contacts == (THOMAS,) and not notebook.is_broken
    assert file.read_bytes() == saved and list(file.parent.iterdir()) == [file]


def test_a_mute_vault_sets_nothing_aside(file: Path, sealing_vault: FakeVault) -> None:
    """Sans clé, le nouveau carnet ne garderait rien. Et l'ancien est peut-être bon."""
    SealedNotebook(file).keep_contact(THOMAS)
    saved, secrets = file.read_bytes(), dict(sealing_vault.secrets)
    sealing_vault.is_answering = False
    notebook = SealedNotebook(file)
    assert not notebook.start_over()
    assert notebook.is_broken and _is_empty(notebook)
    assert file.read_bytes() == saved and list(file.parent.iterdir()) == [file]
    # Il répond de nouveau : le carnet s'ouvre, il n'y a plus rien à recommencer.
    sealing_vault.is_answering = True
    assert not notebook.start_over()
    assert not notebook.is_broken and notebook.contacts == (THOMAS,)
    assert file.read_bytes() == saved and list(file.parent.iterdir()) == [file]
    assert sealing_vault.secrets == secrets
    assert notebook.set_booking_name("Martin")
    assert SealedNotebook(file).contacts == (THOMAS,)


def test_a_vault_that_went_mute_after_the_start_sets_nothing_aside(
    file: Path, sealing_vault: FakeVault
) -> None:
    """Le carnet était lu : ce qu'il contient reste affiché, avant et après la panne."""
    notebook = SealedNotebook(file)
    notebook.keep_contact(THOMAS)
    saved = file.read_bytes()
    sealing_vault.is_answering = False
    assert not notebook.set_booking_name("Martin") and notebook.is_broken
    assert not notebook.start_over() and notebook.is_broken
    sealing_vault.is_answering = True
    assert not notebook.start_over() and not notebook.is_broken
    assert notebook.contacts == (THOMAS,)
    assert file.read_bytes() == saved and list(file.parent.iterdir()) == [file]


def test_a_disk_that_refuses_sets_nothing_aside(
    file: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Le carnet reste en panne, et on peut réessayer."""
    SealedNotebook(file).keep_contact(THOMAS)
    file.write_bytes(b"abc")
    notebook = SealedNotebook(file)

    def refuse(*_: object) -> None:
        raise PermissionError(13, "Access is denied", str(file))

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", refuse)
        assert not notebook.start_over()
    assert notebook.is_broken and _writes(notebook) == [False] * 7
    assert file.read_bytes() == b"abc" and list(file.parent.iterdir()) == [file]
    assert "PermissionError" in caplog.text and str(file.parent) not in caplog.text
    assert notebook.start_over() and not notebook.is_broken


# ─── Contenu lu comme une donnée quelconque ───────────────────────────────────


@pytest.mark.parametrize("content", [None, [], "abc", 3])
def test_another_kind_of_content_is_a_damaged_file(file: Path, content: object) -> None:
    """Bien chiffré, mais ce n'est pas un carnet."""
    _save(file, content)
    notebook = SealedNotebook(file)
    assert notebook.is_broken and _writes(notebook) == [False] * 7


def test_only_what_is_readable_is_kept(file: Path) -> None:
    """Un élément abîmé ne fait pas perdre les autres."""
    done_at = DONE_AT.isoformat()
    _save(
        file,
        {
            "booking_name": ["Martin"],
            "contacts": [
                None,
                {},
                {"name": 3},
                {"name": "Zoé", "phone": 612345678, "email": None},
                {"name": "a" * 500, "phone": "1" * (MAX_SHORT_CHARS + 1)},
            ],
            "history": [
                "abc",
                {"done_at": "hier", "title": "x"},
                {"done_at": done_at, "title": ""},
                {"done_at": 3, "title": "x"},
                {"done_at": done_at, "title": "Lire", "starts": "2027-02-30", "is_all_day": 1},
                *({"done_at": done_at, "title": "x"} for _ in range(MAX_HISTORY)),
            ],
        },
    )
    notebook = SealedNotebook(file)
    assert not notebook.is_broken and notebook.booking_name == ""
    assert notebook.contacts == (Contact("a" * MAX_SHORT_CHARS), Contact("Zoé"))
    assert notebook.history[0] == PastAction(DONE_AT, "Lire")
    assert len(notebook.history) == MAX_HISTORY


def test_lists_of_another_kind_are_empty(file: Path) -> None:
    """Un carnet vide, pas un plantage."""
    _save(file, {"contacts": {"name": "x"}, "history": "abc"})
    assert _is_empty(SealedNotebook(file)) and not SealedNotebook(file).is_broken


def test_private_words_stay_out_of_the_log(
    file: Path, sealing_vault: FakeVault, caplog: pytest.LogCaptureFixture
) -> None:
    """Le journal dit la panne, jamais ce que contient le carnet."""
    caplog.set_level("DEBUG")
    notebook = SealedNotebook(file)
    _writes(notebook)
    notebook.keep_contact(THOMAS)
    notebook.keep_account_contacts("google", [THOMAS] * (MAX_CONTACTS + 1))
    file.write_bytes(b"\xff")
    assert SealedNotebook(file).start_over()
    sealing_vault.is_answering = False
    _writes(notebook)
    assert "Carnet des actions illisible" in caplog.text
    assert "mis de côté" in caplog.text
    assert "trousseau indisponible" in caplog.text
    assert "Contacts d'un compte laissés : 1." in caplog.text
    for private in ("Martin", "Thomas", "612345678", "example", "Ada", str(file.parent)):
        assert private not in caplog.text + repr(notebook._content)
