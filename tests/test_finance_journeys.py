"""Parcours d'une personne dans le Finance Tracker : le vrai module, la vraie page, de vrais clics.

Rien n'est faux ici, sauf les relevés, qui sont inventés, et le coffre à mots de passe. Le reste de
l'écran s'essaie avec un faux module, plus vite, dans `test_finance_screen.py`.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit, QPushButton, QWidget

from modules.finance_tracker.entities.ledger import Ledger
from shared.launcher import (
    finance_accounts,
    finance_operations,
    finance_overview,
    finance_screen,
)
from shared.launcher.finance_words import PROBLEM_TEXTS
from shared.launcher.holdings_form import REFUSED
from shared.launcher.todo_page import DateButton
from shared.launcher.widgets import ToggleSwitch
from tests._finance import ledger, operation
from tests._finance_desk import FIRST_FILE, SECOND_FILE, Desk
from tests._finance_screen import (
    button_texts,
    click,
    named,
    open_screen,
    settle,
    skip_without_letters,
    type_in,
)
from tests._portfolio import pick, shown_button, shown_text

_WELCOME = "Vois où part ton argent"
_LOCKED = "Iris n'arrive pas à ouvrir tes comptes"
_BAKERY = "Catégorie de CARTE 11/11 BOULANGERIE DU PORT"
_NEXT_BAKERY = "Catégorie de CARTE 13/12 BOULANGERIE DU PORT"


class Person:
    """Une personne devant l'écran, avec ses relevés. Elle dit oui à chaque question."""

    def __init__(self, folder: Path) -> None:
        self.desk, self.file = Desk(folder), ""
        self.questions: list[str] = []

    def open(self, saved: Ledger | None = None) -> None:
        """Ouvre Iris. L'écran est montré en entier : tout s'y clique sans défiler."""
        self.finance = self.desk.open(saved)
        self.screen = open_screen(self.finance)
        self.screen.resize(900, 2400)
        self.screen.show()
        settle()

    @property
    def sees(self) -> str:
        """Tout ce qui est écrit à l'écran."""
        return shown_text(self.screen)

    def clicks(self, text: str) -> None:
        """Clique sur ce bouton, puis attend la fin de ce qui est lent."""
        click(shown_button(self.screen, text))
        self.desk.later.go()
        settle()

    def picks(self, name: str, choice: str) -> None:
        """Prend un choix dans le bouton déroulant qui porte ce nom."""
        pick(self.screen, name, choice)
        settle()

    def saves(self, content: str) -> None:
        """Importe un relevé et l'enregistre, en répondant à ce qu'Iris demande."""
        self.imports("releve.csv", content.encode())
        if "Choisir" in "".join(button_texts(self.screen)):
            self.picks("Devise", "Euro")
        save = next(text for text in button_texts(self.screen) if text.startswith("Enregistrer "))
        self.clicks(save)

    def imports(self, name: str, content: bytes) -> None:
        """Choisit ce fichier dans la fenêtre de Windows."""
        path = self.desk.folder / name
        path.write_bytes(content)
        self.file = str(path)
        self.clicks("Importer un relevé")

    def agrees(
        self, _parent: QWidget, _title: str, question: str, _action: str, *, is_final: bool = False
    ) -> bool:
        """Accepte ce qu'Iris demande."""
        del is_final
        self.questions.append(question)
        return True


@pytest.fixture
def person(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qt_app: QApplication
) -> Iterator[Person]:
    del qt_app
    someone = Person(tmp_path)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (someone.file, ""))
    for page in (finance_accounts, finance_operations, finance_overview, finance_screen):
        monkeypatch.setattr(page, "confirm", someone.agrees)
    someone.open()
    yield someone
    someone.screen.close()


def test_a_statement_is_checked_saved_then_taken_back(person: Person) -> None:
    assert _WELCOME in person.sees
    person.saves(FIRST_FILE)
    assert "3 opérations ajoutées" in person.sees
    # 600 de loyer et 4,10 de pain, pour 1 500 reçus.
    assert "Novembre 2026" in person.sees and "Dépensé\n604,10 €" in person.sees
    person.clicks("Retirer")
    assert "tout ce que ton dernier relevé a ajouté" in person.questions[0]
    assert _WELCOME in person.sees


@pytest.mark.parametrize(
    ("answer", "next_month"),
    [("Celle-ci et les suivantes", "Santé"), ("Seulement celle-ci", "Courses")],
)
def test_the_last_choice_for_a_merchant_is_found_the_next_month(
    person: Person, answer: str, next_month: str
) -> None:
    """Iris range le pain dans « Courses ». La personne le corrige, puis change d'avis."""
    person.saves(FIRST_FILE)
    person.clicks("Opérations")
    person.picks(_BAKERY, "Sorties et restaurants")
    person.clicks("Celle-ci et les suivantes")
    person.picks(_BAKERY, "Santé")
    person.clicks(answer)
    assert _chosen(person, _BAKERY) == "Santé"
    person.saves(SECOND_FILE)
    person.clicks("Opérations")
    assert (_chosen(person, _BAKERY), _chosen(person, _NEXT_BAKERY)) == ("Santé", next_month)


def _chosen(person: Person, name: str) -> str:
    """Ce qui est écrit sur un bouton de choix."""
    return named(person.screen, QPushButton, name).text().removesuffix("  ▾")


def test_an_erased_transaction_does_not_come_back(person: Person) -> None:
    person.saves(FIRST_FILE)
    person.clicks("Opérations")
    click(named(person.screen, QPushButton, "Effacer CARTE 11/11 BOULANGERIE DU PORT"))
    assert "ne la reprendra pas d'un prochain relevé" in person.questions[0]
    assert "BOULANGERIE" not in person.sees
    person.imports("releve.csv", FIRST_FILE.encode())
    assert "2 opérations déjà enregistrées" in person.sees
    assert "Tu as déjà écarté cette opération." in person.sees
    assert "Rien de nouveau dans ce relevé." in person.sees


@pytest.mark.parametrize("budgets", [{}, {"Transport": "80"}])
@pytest.mark.parametrize("elsewhere", ["Importer un relevé", "Les classer →", "Comptes"])
def test_the_first_click_after_a_budget_is_never_lost(
    person: Person, monkeypatch: pytest.MonkeyPatch, elsewhere: str, budgets: dict[str, str]
) -> None:
    # Plus larges, les chiffres du haut passent sur deux lignes, et le bouton descend sous le doigt.
    skip_without_letters()
    person.open(ledger(operation(date(2026, 12, 5), "ZORGLUB SARL", "-31.60")))
    person.clicks("Budget")
    for name, amount in budgets.items():
        type_in(named(person.screen, QLineEdit, f"Budget : {name}"), amount)
    asked: list[str] = []

    def choose(*_: object) -> tuple[str, str]:
        asked.append("ouvert")
        return "", ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", choose)
    field = named(person.screen, QLineEdit, "Budget : Courses")
    click(field)
    type_in(field, "250", is_done=False)
    person.clicks(elsewhere)
    assert Decimal(250) in [budget.amount for budget in person.finance.ledger.budgets]
    if elsewhere == "Importer un relevé":
        assert len(asked) == 1
    else:
        opened = {"Les classer →": "Opérations"}.get(elsewhere, elsewhere)
        assert shown_button(person.screen, opened).isChecked()


def test_a_budget_too_long_to_be_true_is_not_blamed_on_the_pc(person: Person) -> None:
    person.saves(FIRST_FILE)
    person.clicks("Budget")
    type_in(named(person.screen, QLineEdit, "Budget : Courses"), "9" * 20)
    assert REFUSED not in person.sees
    assert len(person.finance.ledger.budgets) == 1


@pytest.mark.parametrize("last_key", [Qt.Key.Key_Return, Qt.Key.Key_Escape])
def test_a_due_date_is_added_with_the_keyboard_only(person: Person, last_key: Qt.Key) -> None:
    person.clicks("Échéances")
    person.clicks("Ajouter une échéance")
    type_in(named(person.screen, QLineEdit, "Nom"), "Cantine", is_done=False)
    person.picks("Devise", "Euro")
    day = named(person.screen, DateButton, "Date")
    QTest.keyClick(day, Qt.Key.Key_Space)
    # Le 29 décembre, plus une semaine et deux jours.
    for key in (Qt.Key.Key_Down, Qt.Key.Key_Right, Qt.Key.Key_Right, last_key):
        opened = QApplication.activePopupWidget()
        assert opened is not None
        QTest.keyClick(opened.windowHandle(), key)
        settle()
    assert QApplication.activePopupWidget() is None
    assert day.text() == "jeu. 7 janv. 2027"
    type_in(named(person.screen, QLineEdit, "Montant, si tu le connais"), "212,40")
    (due,) = person.finance.dues
    assert (due.name, due.day, due.amount) == ("Cantine", date(2027, 1, 7), Decimal("212.4"))
    assert "Cantine\n7 janvier 2027 · dans 9 jours\n212,40 €" in person.sees


def test_everything_can_be_erased_after_the_last_account(person: Person) -> None:
    person.saves(FIRST_FILE)
    person.clicks("Budget")
    type_in(named(person.screen, QLineEdit, "Budget : Courses"), "250")
    person.clicks("Comptes")
    person.clicks("Effacer")
    assert "Compte courant" not in person.sees and not person.finance.accounts
    # Il reste un budget dans le fichier : de quoi l'effacer doit rester sous la main.
    assert person.finance.ledger.budgets
    person.clicks("Vue d'ensemble")
    assert _WELCOME in person.sees
    person.clicks("Comptes")
    person.clicks("Tout effacer")
    assert _WELCOME in person.sees
    assert not list((person.desk.folder / "finance").iterdir()) and not person.desk.vault.secrets


def test_erasing_an_account_changes_its_transfers(person: Person) -> None:
    person.open(
        ledger(
            operation(date(2026, 12, 5), "VIR CAMILLE DUNAND", "-300.00"),
            operation(date(2026, 12, 5), "VIR CAMILLE DUNAND", "300.00", "savings"),
        )
    )
    assert "Dépensé\n0,00 €" in person.sees
    person.clicks("Comptes")
    click(named(person.screen, QPushButton, "Effacer : Livret"))
    assert "l'autre moitié du virement" in person.questions[0]
    person.clicks("Vue d'ensemble")
    assert "Dépensé\n300,00 €" in person.sees


def test_the_module_forgets_when_it_pauses_and_finds_everything_again(person: Person) -> None:
    person.saves(FIRST_FILE)
    before = person.sees
    click(named(person.screen, ToggleSwitch, "Module activé"))
    assert "Finance Tracker est en pause" in person.sees and "604,10" not in person.sees
    click(shown_button(person.screen, "Activer"))
    assert "Iris ouvre tes comptes…" in person.sees
    person.desk.later.go()
    settle()
    # Seul le relevé de tout à l'heure ne peut plus être retiré.
    assert person.sees == before.replace("3 opérations ajoutées\nTu peux encore les retirer.\n", "")


@pytest.mark.parametrize("cause", ["coffre muet", "fichier abîmé", "Iris plus récent"])
def test_accounts_that_do_not_open_are_kept_aside(person: Person, cause: str) -> None:
    person.saves(FIRST_FILE)
    path = person.desk.folder / "finance" / "mes-comptes.bin"
    if cause == "coffre muet":
        person.desk.vault.is_answering = False
    elif cause == "fichier abîmé":
        whole = path.read_bytes()
        # Un autre octet à coup sûr : le dernier est au hasard.
        path.write_bytes(whole[:-1] + bytes([whole[-1] ^ 1]))
    else:
        path.write_bytes(path.read_bytes().replace(b"BUDGET-1", b"BUDGET-2"))
    before = path.read_bytes()
    person.open()
    said = person.sees
    assert _LOCKED in said and "Rien n'est effacé." in said
    for reason in ("ton PC ne donne pas la clé", "abîmé", "un Iris plus récent"):
        assert reason in said, reason
    person.clicks("Repartir de zéro")
    assert "mis de côté, pas effacé" in person.questions[0]
    assert _WELCOME in person.sees
    (aside,) = (person.desk.folder / "finance").iterdir()
    assert aside.read_bytes() == before
    # « Tout effacer » enlève aussi cette copie.
    person.desk.vault.is_answering = True
    person.clicks("Comptes")
    person.clicks("Tout effacer")
    assert not aside.exists()


def test_an_old_excel_file_says_what_to_do(person: Person) -> None:
    # Le début de tout fichier d'Excel 97 à 2003.
    person.imports("releve.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(512))
    assert PROBLEM_TEXTS["unsupported"] in person.sees
    person.clicks("Fermer")
    assert _WELCOME in person.sees
