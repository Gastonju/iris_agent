"""Garde les comptes, les opérations et le budget sur ce PC, dans un seul fichier chiffré."""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Mapping
from pathlib import Path
from typing import Any

from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.ledger import Ledger
from shared.app_paths import app_data_dir
from shared.security.sealed_file import SealedFile
from shared.security.system_vault import Vault
from shared.typed_json import plain, require, require_different, typed

_KEY_NAME = "finance_ledger_key"
_MAGIC = b"IRIS-BUDGET-1\n"
# Par liste, ce que les premiers livres n'écrivaient pas encore, et ce que cela y vaut.
_ADDED_SINCE: Mapping[str, Mapping[str, object]] = {
    "accounts": {"bank_day": None},
    **dict.fromkeys(("operations", "refused"), {"other_day": None, "is_from_bank": False}),
}


def finance_dir() -> Path:
    """Dossier du module, sur ce PC."""
    return app_data_dir() / "finance"


class LedgerFile(SealedFile[Ledger]):
    """Le fichier du module."""

    def __init__(self, directory: Path | None = None, vault: Vault | None = None) -> None:
        """Ne lit rien encore.

        Args:
            directory: Dossier du fichier (`<données d'Iris>/finance` par défaut).
            vault: Où ranger la clé (le trousseau du système par défaut).
        """
        path = (directory or finance_dir()) / "mes-comptes.bin"
        super().__init__(path, vault, _KEY_NAME, _MAGIC, _ledger, Ledger())


def _ledger(content: Any) -> Ledger:
    content = _completed(content)
    ledger: Ledger = typed(Ledger, content)
    # Un champ ou un code écrit par un Iris plus récent serait perdu au prochain enregistrement.
    require(plain(ledger) == content, "contenu inattendu")
    accounts = {account.key for account in ledger.accounts}
    lines = (*ledger.operations, *ledger.refused)
    require(all(line.account in accounts for line in lines), "compte absent")
    _each_once((account.key for account in ledger.accounts), "comptes")
    _each_once((line.key for line in lines), "opérations")
    _each_once((due.key for due in ledger.dues), "échéances")
    learned = ((known.merchant, known.category is Category.INCOME) for known in ledger.corrections)
    _each_once(learned, "corrections")
    _each_once(((budget.category, budget.currency) for budget in ledger.budgets), "budgets")
    _each_once((layout.signature for layout in ledger.layouts), "dispositions")
    _each_once((link.session for link in ledger.links), "banques")
    require(all(budget.amount > 0 for budget in ledger.budgets), "budget")
    require(all(due.amount is None or due.amount > 0 for due in ledger.dues), "échéance")
    return ledger


def _completed(content: Any) -> Any:
    """Le même contenu, avec les champs qu'un Iris plus ancien n'écrivait pas."""
    if not isinstance(content, Mapping):
        return content
    lists = {
        name: [{**added, **each} if isinstance(each, Mapping) else each for each in content[name]]
        for name, added in _ADDED_SINCE.items()
        if isinstance(content.get(name), list)
    }
    return {**content, **lists}


def _each_once(found: Iterable[Hashable], what: str) -> None:
    require_different(found, f"{what} en double")
