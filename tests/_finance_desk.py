"""Le module Finance Tracker, prêt à essayer : son fichier, son coffre, et des relevés inventés."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from modules.finance_tracker.adapters.ledger_file import LedgerFile
from modules.finance_tracker.bank_connection import BankAccess
from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.finance_tracker import FinanceTracker
from modules.finance_tracker.use_cases.guess_shops import ShopGuide
from shared.app_settings import SettingsStore
from shared.bookkeeping import PartChoice
from tests._finance import TODAY
from tests._holdings import FakeVault

FIRST_FILE = """Date;Libellé;Montant;Solde
05/11/2026;PRLV LOYER RESIDENCE DES PINS;-600,00;1400,00
12/11/2026;CARTE 11/11 BOULANGERIE DU PORT;-4,10;1395,90
28/11/2026;VIR SALAIRE NOVEMBRE;1500,00;2895,90
"""
SECOND_FILE = """Date;Libellé;Montant;Solde
28/11/2026;VIR SALAIRE NOVEMBRE;1500,00;2895,90
05/12/2026;PRLV LOYER RESIDENCE DES PINS;-600,00;2295,90
14/12/2026;CARTE 13/12 BOULANGERIE DU PORT;-5,20;2290,70
"""


class Later:
    """Garde un travail lent, pour le faire quand le test le veut."""

    def __init__(self) -> None:
        self.works: list[Callable[[], None]] = []

    def __call__(self, work: Callable[[], None]) -> None:
        self.works.append(work)

    def go(self) -> None:
        """Fait ce qui attend, et ce que cela demande ensuite."""
        while self.works:
            self.works.pop(0)()


class Desk:
    """Un module, son fichier, son coffre et le nombre de fois où l'écran a été prévenu."""

    def __init__(self, folder: Path, access: BankAccess | None = None) -> None:
        self.folder, self.vault, self.later = folder, FakeVault(), Later()
        self.settings = SettingsStore(folder / "settings.json")
        self.file = LedgerFile(folder / "finance", self.vault)
        self.access = access or BankAccess(load_key=lambda: None)
        self.guide: ShopGuide | None = None
        self.changes = 0

    def make(self) -> FinanceTracker:
        """Le module, pas encore allumé."""
        return FinanceTracker(
            self.settings,
            self.file,
            self.later,
            lambda: TODAY,
            self.access,
            load_guide=lambda: self.guide,
        )

    def open(self, saved: Ledger | None = None) -> FinanceTracker:
        """Le module, allumé, avec ce livre si l'on en donne un."""
        if saved is not None:
            self.file.save(saved)
        finance = self.make()
        finance.changed.connect(self._count)
        finance.start()
        self.later.go()
        return finance

    def _count(self) -> None:
        self.changes += 1

    def give(self, finance: FinanceTracker, content: str, name: str = "releve.csv") -> None:
        """Donne un relevé à lire."""
        path = self.folder / name
        path.write_text(content, encoding="utf-8")
        finance.read_file(path)
        self.later.go()


def keep_new(
    finance: FinanceTracker, account: str = "", name: str = "Compte courant"
) -> list[PartChoice]:
    """Garde ce que l'écran garderait de lui-même : les lignes nouvelles et sûres."""
    assert finance.statement is not None
    choices = []
    for index, part in enumerate(finance.statement.parts):
        known = finance.compare(index, account)
        kept = {
            rank: line.amount
            for rank, line in enumerate(part.operations)
            if line.amount is not None and not line.doubts and known[rank] == "new"
        }
        choices.append(PartChoice(account, name, "EUR", kept))
    return choices
