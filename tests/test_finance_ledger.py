"""Le fichier chiffré du Finance Tracker."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from modules.finance_tracker.adapters.ledger_file import LedgerFile
from modules.finance_tracker.entities.bank_link import BankLink, ShownLine
from modules.finance_tracker.entities.bank_statement import ColumnRole, FoundOperation, Layout
from modules.finance_tracker.entities.category import CHOICES, SPENDING, Category
from modules.finance_tracker.entities.ledger import Budget, Correction, Due, Ledger, Repeat
from shared.security import sealed_file
from shared.security.sealed_file import LockedFile
from shared.typed_json import plain, typed
from tests._finance import ledger, operation
from tests._holdings import FakeVault

_FULL = ledger(
    operation(date(2026, 12, 3), "CARTE BOULANGERIE DU PORT", "-4.10", key="o1"),
    operation(
        date(2026, 12, 4),
        "Remboursement é",
        "12.00",
        key="o2",
        choice=Category.HEALTH,
        reference="r",
        other_day=date(2026, 12, 3),
        is_from_bank=True,
    ),
    corrections=(Correction("boulangerie du port", Category.GROCERIES),),
    budgets=(Budget(Category.GROCERIES, "EUR", Decimal("250")),),
    dues=(Due("d1", "Impôt", date(2027, 9, 15), Repeat.YEARLY, "EUR", Decimal("812.5")),),
    hidden_dues=("salle de sport",),
    layouts=(Layout("abc", (ColumnRole.DAY, ColumnRole.AMOUNT), month_first=False),),
)


def test_everything_comes_back_to_the_cent(tmp_path: Path) -> None:
    vault = FakeVault()
    assert LedgerFile(tmp_path, vault).load() == Ledger()
    LedgerFile(tmp_path, vault).save(_FULL)
    read = LedgerFile(tmp_path, vault).load()
    assert read == _FULL
    assert str(read.operations[1].amount) == "12.00"


def test_nothing_can_be_read_in_the_file_nor_in_an_error(tmp_path: Path) -> None:
    vault = FakeVault()
    LedgerFile(tmp_path, vault).save(_FULL)
    (path,) = tmp_path.iterdir()
    content = path.read_bytes()
    for secret in ("BOULANGERIE", "4.10", "Compte courant", *vault.secrets.values()):
        assert secret.encode() not in content
    for secret in ("BOULANGERIE", "4.10", "Compte courant", "1250.40", "250", "812.5", "sport"):
        assert secret not in repr(_FULL)


def test_a_merchant_who_pays_and_sells_keeps_both_corrections(tmp_path: Path) -> None:
    both = (Correction("zorglub", Category.OUTINGS), Correction("zorglub", Category.INCOME))
    file = LedgerFile(tmp_path, FakeVault())
    file.save(replace(_FULL, corrections=both))
    assert file.load().corrections == both


def test_a_silent_vault_neither_writes_in_clear_nor_erases(tmp_path: Path) -> None:
    vault = FakeVault()
    vault.is_answering = False
    with pytest.raises(LockedFile):
        LedgerFile(tmp_path, vault).save(_FULL)
    assert not list(tmp_path.iterdir())
    vault.is_answering = True
    LedgerFile(tmp_path, vault).save(_FULL)
    before = next(tmp_path.iterdir()).read_bytes()
    vault.is_answering = False
    for act in (LedgerFile(tmp_path, vault).load, lambda: LedgerFile(tmp_path, vault).save(_FULL)):
        with pytest.raises(LockedFile):
            act()
    assert next(tmp_path.iterdir()).read_bytes() == before


def test_starting_over_keeps_the_old_file(tmp_path: Path) -> None:
    vault = FakeVault()
    file = LedgerFile(tmp_path, vault)
    file.save(_FULL)
    file.set_aside(datetime(2026, 12, 29, 9, 30))
    assert file.load() == Ledger()
    assert [path.name for path in tmp_path.iterdir()] == ["mes-comptes.20261229-093000.bin"]


def test_erasing_leaves_neither_the_key_nor_the_copies(tmp_path: Path) -> None:
    vault = FakeVault()
    file = LedgerFile(tmp_path, vault)
    file.save(_FULL)
    file.set_aside(datetime(2026, 12, 29, 9, 30))
    file.save(_FULL)
    (tmp_path / "autre.txt").write_text("à un autre module")
    file.erase()
    assert [path.name for path in tmp_path.iterdir()] == ["autre.txt"]
    assert not vault.secrets
    assert file.load() == Ledger()
    # Rien à effacer : rien ne se passe.
    file.erase()


def test_a_disk_that_refuses_to_erase_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = LedgerFile(tmp_path, FakeVault())
    file.save(_FULL)

    def refuse(*_: object, **__: object) -> None:
        raise PermissionError

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", refuse)
        with pytest.raises(LockedFile):
            file.erase()
    assert file.load() == _FULL


@pytest.mark.parametrize(
    "changes",
    [
        {"nouveau": 1},
        {"operations": [{**plain(_FULL.operations[0]), "account": "inconnu"}]},
        {"operations": [{**plain(_FULL.operations[0]), "amount": "douze"}]},
        {"operations": [{**plain(_FULL.operations[0]), "amount": "NaN"}]},
        {"operations": [{**plain(_FULL.operations[0]), "amount": 4.1}]},
        {"operations": [plain(_FULL.operations[0])] * 2},
        {"corrections": [{"merchant": "x", "category": "categorie_de_demain"}]},
        {"corrections": [{"merchant": "x", "category": each} for each in ("health", "other")]},
        {"budgets": [{"category": "groceries", "currency": "EUR", "amount": "0"}]},
        {"budgets": [plain(_FULL.budgets[0])] * 2},
        {"dues": [{**plain(_FULL.dues[0]), "amount": "-3"}]},
    ],
)
def test_a_file_that_would_lose_something_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, changes: dict[str, object]
) -> None:
    file = LedgerFile(tmp_path, FakeVault())
    with monkeypatch.context() as patch:
        # Écrit par un autre programme, ou par un Iris plus récent.
        patch.setattr(file, "_read", lambda content: content)
        patch.setattr(sealed_file, "plain", lambda value: {**plain(value), **changes})
        file.save(_FULL)
    with pytest.raises(LockedFile):
        file.load()


def test_the_first_ledgers_are_still_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Un livre d'avant : ce qui a été ajouté depuis n'y est pas écrit."""
    lines = tuple(replace(line, other_day=None, is_from_bank=False) for line in _FULL.operations)
    seen = ShownLine("main", FoundOperation(None, "SANS DATE", Decimal("-2.50")))
    bank = BankLink("session-1", "Banque Imaginaire", "FR", date(2027, 6, 27), shown=(seen,))
    first = replace(_FULL, operations=lines[:1], refused=lines[1:], links=(bank,))
    file, old = LedgerFile(tmp_path, FakeVault()), plain(first)
    for account in old["accounts"]:
        del account["bank_day"]
    for line in (*old["operations"], *old["refused"]):
        del line["other_day"], line["is_from_bank"]
    for line in old["links"][0]["shown"]:
        del line["line"]["other_day"]
    with monkeypatch.context() as patch:
        patch.setattr(file, "_read", lambda content: content)
        patch.setattr(sealed_file, "plain", lambda _value: old)
        file.save(first)
    assert file.load() == first


def test_what_could_not_be_read_again_never_replaces_the_file(tmp_path: Path) -> None:
    file = LedgerFile(tmp_path, FakeVault())
    file.save(_FULL)
    too_long = replace(_FULL.operations[0], label="x" * 201)
    with pytest.raises(LockedFile):
        file.save(replace(_FULL, operations=(too_long,)))
    assert file.load() == _FULL


def test_an_exact_number_is_never_rounded_by_the_file() -> None:
    amount = Decimal("1234567890123.45")
    assert typed(Decimal, json.loads(json.dumps(plain(amount)))) == amount
    for wrong in ("", "1,5", "Infinity", 3, None):
        with pytest.raises(ValueError):
            typed(Decimal, wrong)


def test_every_category_is_either_chosen_or_unknown() -> None:
    assert {*CHOICES, Category.TO_SORT} == set(Category)
    assert not {Category.INCOME, Category.INTERNAL} & set(SPENDING)
