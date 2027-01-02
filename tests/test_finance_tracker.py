"""Le module Finance Tracker, du fichier de la banque à ce que l'écran montre."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from threading import Event

import pytest
from PySide6.QtWidgets import QApplication

from modules.finance_tracker import finance_tracker
from modules.finance_tracker.adapters.ledger_file import LedgerFile
from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.entities.report import SilentAccount
from modules.finance_tracker.finance_tracker import FinanceState, FinanceTracker
from modules.finance_tracker.use_cases.name_merchant import read_label
from shared.app_settings import SettingsStore
from shared.bookkeeping import PartChoice
from shared.launcher.finance_controls import FinanceControls
from shared.module_status import ModuleStatus
from shared.table_file import FileProblem, OpenedTable
from tests._finance import MAIN, SAVINGS, TODAY, ledger, operation
from tests._finance_desk import FIRST_FILE, SECOND_FILE, Desk, keep_new
from tests._holdings import FakeVault

pytestmark = pytest.mark.usefixtures("qt_app")

_D = Decimal
_DECEMBER, _NOVEMBER = date(2026, 12, 1), date(2026, 11, 1)


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    return Desk(tmp_path)


# ─── Allumer, éteindre ────────────────────────────────────────────────────────


def test_the_window_sees_the_module_as_agreed(desk: Desk) -> None:
    controls: FinanceControls = desk.open()
    assert controls.state == "empty"


def test_nothing_is_read_before_the_start(desk: Desk) -> None:
    desk.file.save(ledger())
    finance = desk.make()
    assert (finance.status, finance.accounts, desk.later.works) == (ModuleStatus.PAUSED, (), [])
    finance.start()
    assert (finance.status, finance.state) == (ModuleStatus.STARTING, FinanceState.READING)
    desk.later.go()
    assert (finance.status, finance.state) == (ModuleStatus.RUNNING, FinanceState.READY)
    assert finance.accounts == (MAIN, SAVINGS)


def test_someone_who_never_gave_anything_starts_empty(desk: Desk) -> None:
    finance = desk.open()
    assert (finance.state, finance.chosen_currency, finance.balance) == ("empty", "", None)
    assert (finance.months, finance.unsorted, finance.upcoming) == ((), (), ())
    assert finance.operations() == ()
    assert not (desk.folder / "finance").exists()


def test_turning_it_off_forgets_everything_in_memory(desk: Desk) -> None:
    finance = desk.open(ledger(operation(TODAY, "CARTE CAFE DU COIN", "-2")))
    desk.give(finance, FIRST_FILE)
    assert finance.unsorted == () and read_label.cache_info().currsize
    finance.set_enabled(False)
    assert (finance.status, finance.accounts, finance.statement) == (ModuleStatus.PAUSED, (), None)
    assert not read_label.cache_info().currsize
    assert not finance.set_budget("health", _D(5))
    assert not finance.erase_all()
    # Le choix tient au lancement suivant, et rien n'est lu.
    again = desk.open()
    assert (again.status, desk.later.works) == (ModuleStatus.PAUSED, [])
    again.set_enabled(True)
    desk.later.go()
    assert len(again.operations()) == 1


def test_an_answer_that_comes_after_turning_off_is_thrown_away(desk: Desk) -> None:
    desk.file.save(ledger())
    finance = desk.make()
    finance.start()
    finance.stop()
    desk.later.go()
    assert (finance.status, finance.accounts) == (ModuleStatus.PAUSED, ())
    finance.start()
    desk.later.go()
    assert finance.accounts == (MAIN, SAVINGS)


# ─── Le coffre fermé ──────────────────────────────────────────────────────────


def test_a_locked_vault_shows_nothing_and_refuses_everything(desk: Desk) -> None:
    desk.file.save(ledger(operation(TODAY, "CARTE CAFE DU COIN", "-2")))
    desk.vault.is_answering = False
    finance = desk.open()
    assert (finance.status, finance.state) == (ModuleStatus.UNAVAILABLE, FinanceState.LOCKED)
    assert (finance.accounts, finance.operations()) == ((), ())
    assert not finance.set_budget("health", _D(5))
    finance.read_file(desk.folder / "releve.csv")
    assert not finance.is_reading_file


def test_a_vault_that_answers_again_opens_by_itself(desk: Desk) -> None:
    desk.file.save(ledger())
    desk.vault.is_answering = False
    finance = desk.open()
    assert finance._retry.isActive()
    before = desk.changes
    finance._open()
    desk.later.go()
    # Toujours fermé : l'écran n'est pas redessiné pour rien.
    assert (finance.state, desk.changes) == (FinanceState.LOCKED, before)
    desk.vault.is_answering = True
    finance._open()
    desk.later.go()
    assert (finance.state, desk.changes) == (FinanceState.READY, before + 1)


def test_starting_over_keeps_the_old_file(desk: Desk) -> None:
    desk.file.save(ledger())
    desk.vault.secrets.clear()
    finance = desk.open()
    assert finance.start_over()
    assert finance.state is FinanceState.EMPTY
    assert [path.suffix for path in (desk.folder / "finance").iterdir()] == [".bin"]
    # Ce n'est possible que si le coffre est fermé : sinon, rien ne serait à recommencer.
    assert not finance.start_over()


def test_a_refused_change_changes_nothing(desk: Desk) -> None:
    finance = desk.open(ledger(operation(TODAY, "CARTE CAFE DU COIN", "-2", key="o")))
    desk.vault.is_answering = False
    before = (finance.accounts, finance.operations(), desk.changes)
    assert not finance.set_budget("health", _D(5))
    assert not finance.choose_category("o", "outings", for_all=True)
    assert not finance.rename_account("main", "Perso")
    assert not finance.remove_account("main")
    assert not finance.remove_operation("o")
    assert not finance.save_due("Impôt", TODAY, "once", None, "EUR")
    assert (finance.accounts, finance.operations(), desk.changes) == before


def test_erasing_everything_leaves_no_file_and_no_key(desk: Desk) -> None:
    finance = desk.open(ledger(operation(TODAY, "CARTE CAFE DU COIN", "-2")))
    aside = desk.folder / "finance" / "mes-comptes.20261201-080000.bin"
    aside.write_bytes(b"ancien")
    assert finance.unsorted == () and read_label.cache_info().currsize
    assert finance.erase_all()
    assert finance.state is FinanceState.EMPTY and not read_label.cache_info().currsize
    assert (list((desk.folder / "finance").iterdir()), desk.vault.secrets) == ([], {})
    # On peut recommencer aussitôt.
    assert finance.save_due("Impôt", date(2027, 9, 15), "yearly", _D("812"), "EUR")
    assert desk.file.load().dues[0].amount == _D("812")


# ─── Un relevé, du fichier à l'écran ──────────────────────────────────────────


def test_two_statements_follow_each_other(desk: Desk) -> None:
    finance = desk.open()
    desk.give(finance, FIRST_FILE)
    assert finance.statement is not None and finance.file_problem is None
    (part,) = finance.statement.parts
    assert (part.check, part.closing) == ("right", _D("2895.90"))
    # Rien n'est enregistré avant l'accord, et rien ne dit encore où le ranger.
    assert (finance.state, finance.usual_account(0)) == (FinanceState.EMPTY, "")
    assert finance.save_statement(keep_new(finance))
    assert (finance.statement, finance.last_saved, finance.state) == (None, 3, "ready")
    assert (finance.balance, finance.months) == (_D("2895.90"), (_NOVEMBER,))

    (account,) = finance.accounts
    desk.give(finance, SECOND_FILE)
    # Le premier s'annule encore, tant que le second n'est pas enregistré.
    assert finance.last_saved == 3
    assert finance.usual_account(0) == account.key
    assert finance.compare(0, account.key) == ("saved", "new", "new")
    assert finance.compare(0, "") == ("new", "new", "new")
    assert finance.save_statement(keep_new(finance, account.key))
    assert (finance.last_saved, finance.balance) == (2, _D("2290.70"))
    assert finance.months == (_NOVEMBER, _DECEMBER)
    assert [line.amount for line in finance.operations()] == [
        _D("-5.20"),
        _D("-600.00"),
        _D("1500.00"),
        _D("-4.10"),
        _D("-600.00"),
    ]
    # Tout est encore là au lancement suivant.
    again = desk.open()
    assert again.operations() == finance.operations()

    # Et le même fichier une fois de plus n'ajoute rien.
    desk.give(again, SECOND_FILE)
    assert again.compare(0, account.key) == ("saved", "saved", "saved")
    assert again.save_statement(keep_new(again, account.key))
    assert (again.last_saved, len(again.operations())) == (0, 5)


def test_the_last_statement_can_be_undone(desk: Desk) -> None:
    finance = desk.open()
    desk.give(finance, FIRST_FILE)
    finance.save_statement(keep_new(finance))
    (account,) = finance.accounts
    desk.give(finance, SECOND_FILE)
    finance.save_statement(keep_new(finance, account.key))
    finance.set_budget("housing", _D(700))
    last = next(line for line in finance.operations() if line.amount == _D("-5.20"))
    finance.remove_operation(last.key)
    assert finance.last_saved == 1
    assert finance.undo_statement()
    assert (finance.last_saved, finance.undo_statement()) == (0, False)
    assert (len(finance.operations()), finance.balance) == (3, _D("2895.90"))
    # Ce que la personne a fait depuis reste.
    (housing,) = [item for item in finance.report(_DECEMBER).totals if item.budget is not None]
    assert housing.budget == _D(700)


def test_undoing_also_forgets_what_was_left_out(desk: Desk) -> None:
    finance = desk.open()
    desk.give(finance, FIRST_FILE)
    finance.save_statement([PartChoice("", "Compte", "EUR", {2: _D("1500.00")})])
    assert (finance.last_saved, len(finance.ledger.refused)) == (1, 2)
    assert finance.undo_statement()
    assert (finance.ledger.refused, finance.state) == ((), FinanceState.EMPTY)


def test_the_last_statement_can_be_undone_until_an_account_changes(desk: Desk) -> None:
    """Une banque connectée enregistre deux fois par jour, souvent sans rien apporter."""
    finance = desk.open()
    desk.give(finance, FIRST_FILE)
    finance.save_statement(keep_new(finance))
    assert finance.change_ledger(lambda book: replace(book, hidden_dues=("salle",)))
    assert finance.last_saved == 3
    more = operation(TODAY, "CARTE", "-1", finance.accounts[0].key)

    def add_one(book: Ledger) -> Ledger:
        return replace(book, operations=(*book.operations, more))

    desk.vault.is_answering = False
    assert not finance.change_ledger(add_one)
    assert finance.last_saved == 3
    desk.vault.is_answering = True
    # L'écran, prévenu aussitôt, ne propose déjà plus d'annuler.
    seen: list[int] = []
    finance.changed.connect(lambda: seen.append(finance.last_saved))
    assert finance.change_ledger(add_one)
    assert seen == [0]
    assert not finance.undo_statement()


def test_a_refused_statement_stays_on_the_screen(desk: Desk) -> None:
    finance = desk.open()
    desk.give(finance, FIRST_FILE)
    choices = keep_new(finance)
    desk.vault.is_answering = False
    assert not finance.save_statement(choices)
    assert finance.statement is not None and finance.state is FinanceState.EMPTY
    desk.vault.is_answering = True
    assert not finance.save_statement([])
    assert finance.save_statement(choices)
    assert not finance.save_statement(choices)


def test_cancelling_throws_away_an_answer_that_comes_late(desk: Desk) -> None:
    finance = desk.open()
    path = desk.folder / "releve.csv"
    path.write_text(FIRST_FILE, encoding="utf-8")
    finance.read_file(path)
    assert finance.is_reading_file
    finance.forget_file()
    desk.later.go()
    assert (finance.is_reading_file, finance.statement, finance.file_problem) == (False, None, None)


def test_cancelling_stops_the_reading_of_a_pdf(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    finance = desk.open()
    given_up: list[bool] = []

    def open_table(_path: Path, _today: date, cancelled: Event) -> OpenedTable:
        for stop in (lambda: None, finance.forget_file):
            stop()
            given_up.append(cancelled.is_set())
        return OpenedTable([])

    monkeypatch.setattr("modules.finance_tracker.finance_tracker.open_table", open_table)
    finance.read_file(desk.folder / "releve.pdf")
    desk.later.go()
    assert given_up == [False, True]


def test_two_files_read_at_once_show_the_last(desk: Desk) -> None:
    finance = desk.open()
    for name, content in (("un.csv", FIRST_FILE), ("deux.csv", SECOND_FILE)):
        (desk.folder / name).write_text(content, encoding="utf-8")
        finance.read_file(desk.folder / name)
    desk.later.go()
    assert finance.statement is not None
    assert finance.statement.parts[0].closing == _D("2290.70")


@pytest.mark.parametrize(
    ("name", "content", "problem"),
    [
        ("photo.png", "x", FileProblem.UNSUPPORTED),
        ("vide.csv", "", FileProblem.NOTHING_FOUND),
        ("lettre.csv", "Bonjour,\nvoici ma lettre.\n", FileProblem.NOTHING_FOUND),
        ("faux.xlsx", "x", FileProblem.UNREADABLE),
    ],
)
def test_a_file_that_is_not_a_statement_says_why(
    desk: Desk, name: str, content: str, problem: FileProblem
) -> None:
    finance = desk.open()
    desk.give(finance, content, name)
    assert (finance.file_problem, finance.statement) == (problem, None)
    assert not finance.is_reading_file
    # Un bon fichier efface le problème.
    desk.give(finance, FIRST_FILE)
    assert finance.file_problem is None and finance.statement is not None


def test_a_surprise_never_writes_the_statement_in_the_log(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(rows: object, *_: object) -> None:
        raise ArithmeticError(f"impossible : {rows}")

    monkeypatch.setattr(finance_tracker, "read_statement", fail)
    finance = desk.open()
    with caplog.at_level(logging.DEBUG):
        desk.give(finance, FIRST_FILE)
    assert finance.file_problem is FileProblem.UNREADABLE
    assert "ArithmeticError" in caplog.text
    assert "BOULANGERIE" not in caplog.text and "600" not in caplog.text


def test_the_person_chooses_what_each_column_is(desk: Desk) -> None:
    finance = desk.open()
    desk.give(finance, "aa;bb;cc\n2026-12-03;Boulangerie;-4,10\n2026-12-05;Loyer;-600,00\n")
    assert finance.statement is not None
    finance.choose_columns(["day", "label", "amount"])
    assert finance.is_reading_file
    desk.later.go()
    assert not finance.is_reading_file
    (part,) = finance.statement.parts
    assert [line.amount for line in part.operations] == [_D("-4.10"), _D("-600.00")]
    assert [column.role for column in finance.statement.columns] == ["day", "label", "amount"]


def test_the_person_says_which_number_is_the_month(desk: Desk) -> None:
    finance = desk.open()
    # Avec une virgule avant les centimes, le jour viendrait d'abord : rien à demander.
    desk.give(finance, "Date;Libellé;Montant\n03/04/2026;Boulangerie;-4.10\n")
    assert finance.statement is not None and finance.statement.asks_day_order
    assert not finance.save_statement([PartChoice("", "Compte", "EUR", {0: _D("-4.10")})])
    finance.choose_day_order(True)
    desk.later.go()
    assert not finance.statement.is_waiting
    assert finance.statement.parts[0].operations[0].day == date(2026, 3, 4)
    # Changer ensuite une colonne ne fait pas oublier cette réponse.
    finance.choose_columns(["day", "label", "amount"])
    desk.later.go()
    assert finance.statement.parts[0].operations[0].day == date(2026, 3, 4)


def test_what_is_asked_during_a_new_reading_is_not_kept_for_it(desk: Desk) -> None:
    """L'écran compare à chaque changement : pendant la lecture, c'est encore l'ancienne."""
    bread = operation(date(2026, 3, 4), "BOULANGERIE", "-4.10")
    finance = desk.open(ledger(bread))
    desk.give(finance, "Date;Libellé;Montant\n03/04/2026;Boulangerie;-4.10\n")
    finance.choose_day_order(False)
    desk.later.go()
    finance.choose_day_order(True)
    assert finance.compare(0, "main") == ("new",)
    assert finance.usual_account(0) == ""
    desk.later.go()
    assert finance.compare(0, "main") == ("saved",)
    assert finance.usual_account(0) == "main"


def test_the_person_says_if_positive_amounts_are_purchases(desk: Desk) -> None:
    card = "Date;Libellé;Montant\n03/12/2026;Librairie;45,90\n10/12/2026;Merci;-300,00\n"
    finance = desk.open()
    finance.choose_if_card(True)
    assert not finance.is_reading_file

    desk.give(finance, card)
    assert finance.statement is not None and finance.statement.is_waiting
    assert not finance.save_statement(keep_new(finance))
    finance.choose_if_card(True)
    desk.later.go()
    # Changer ensuite une colonne ne fait pas oublier cette réponse.
    finance.choose_columns(["day", "label", "amount"])
    desk.later.go()
    assert not finance.statement.is_waiting
    assert finance.save_statement(keep_new(finance))
    assert {line.amount for line in finance.operations()} == {_D("-45.90"), _D("300.00")}
    # Annulé, ce relevé pose à nouveau sa question.
    assert finance.undo_statement()
    desk.give(finance, card)
    assert finance.statement.is_waiting


def test_an_answer_about_one_column_does_not_turn_another_around(desk: Desk) -> None:
    finance = desk.open()
    desk.give(
        finance,
        "Date;Libellé;Montant;Autre\n03/12/2026;Librairie;45,90;-600,00\n"
        "10/12/2026;Versement;-300,00;1500,00\n11/12/2026;Café;4,10;-2,50\n",
    )
    assert finance.statement is not None and finance.statement.is_waiting
    finance.choose_if_card(True)
    desk.later.go()
    assert finance.statement.parts[0].operations[0].amount == _D("-45.90")
    # La bonne colonne était l'autre : son loyer reste une dépense, et sa paie une rentrée.
    finance.choose_columns(["day", "label", "ignored", "amount"])
    desk.later.go()
    (part,) = finance.statement.parts
    assert [line.amount for line in part.operations] == [_D("-600.00"), _D("1500.00"), _D("-2.50")]
    assert finance.statement.is_card is None


# ─── Ce que l'écran montre ────────────────────────────────────────────────────

_BREAD = operation(date(2026, 12, 3), "CARTE 02/12 BOULANGERIE DU PORT", "-4.10", key="bread")
_CAKE = operation(date(2026, 12, 9), "CARTE 08/12 BOULANGERIE DU PORT", "-15.90", key="cake")
_CAFE = operation(date(2026, 12, 9), "CARTE 08/12 CAFÉ DU COIN", "-2.50", key="cafe")
_PAY = operation(date(2026, 11, 28), "VIR SALAIRE NOVEMBRE", "1500", key="pay")
_ASIDE = operation(date(2026, 12, 2), "INTERETS", "1.20", "savings", key="aside")
_SHOWN = (_PAY, _BREAD, _CAKE, _CAFE, _ASIDE)


def _keys(finance: FinanceTracker, **asked: object) -> list[str]:
    return [line.key for line in finance.operations(**asked)]  # type: ignore[arg-type]


def test_operations_are_filtered_and_sorted(desk: Desk) -> None:
    finance = desk.open(ledger(*_SHOWN))
    assert _keys(finance) == ["cafe", "cake", "bread", "aside", "pay"]
    assert _keys(finance, month=_NOVEMBER) == ["pay"]
    assert _keys(finance, account="savings") == ["aside"]
    assert _keys(finance, text="cafe  du") == ["cafe"]
    assert _keys(finance, text="Boulangerie", month=_NOVEMBER) == []
    finance.choose_category("cafe", "outings", for_all=False)
    assert _keys(finance, category="outings") == ["cafe"]
    (line,) = finance.operations(category="outings")
    assert (line.account, line.currency, line.is_chosen) == ("Compte courant", "EUR", True)


@pytest.mark.parametrize("text", ["ПЯТЕРОЧКА", "пятерочка", "ΦΟΎΡΝΟΣ", "φουρνος", "€"])
def test_a_search_works_in_every_alphabet(desk: Desk, text: str) -> None:
    labels = ("ПЯТЕРОЧКА 123", "ΦΟΥΡΝΟΣ ΓΩΝΙΑ", "CAFE")
    lines = (operation(TODAY, label, "-1", key=label) for label in labels)
    found = _keys(desk.open(ledger(*lines)), text=text)
    assert found == [label for label in labels if label[0] == text[0].upper()]


def test_a_merchant_learned_once_is_known_for_ever(desk: Desk) -> None:
    finance = desk.open(ledger(*_SHOWN))
    assert finance.count_alike("bread", "outings") == 2
    assert finance.choose_category("bread", "outings", for_all=True)
    lines = finance.operations(text="boulangerie")
    assert {(line.category, line.is_chosen) for line in lines} == {(Category.OUTINGS, True)}
    # Le relevé suivant en profite.
    desk.give(finance, FIRST_FILE)
    finance.save_statement(keep_new(finance, name="Autre"))
    assert len(finance.operations(category="outings", text="boulangerie")) == 3


def test_a_merchant_who_pays_and_sells_is_learned_twice(desk: Desk) -> None:
    lines = [
        operation(TODAY, "ZORGLUB SARL", amount, key=amount) for amount in ("900", "-45", "-15")
    ]
    finance = desk.open(ledger(*lines))
    assert finance.choose_category("-45", "outings", for_all=True)
    assert [finance.count_alike(key, "income") for key in ("900", "-45")] == [1, 0]
    assert finance.choose_category("900", "income", for_all=True)
    assert {(line.key, line.category, line.is_chosen) for line in finance.operations()} == {
        ("900", Category.INCOME, True),
        ("-45", Category.OUTINGS, True),
        ("-15", Category.OUTINGS, True),
    }
    assert desk.open().ledger == finance.ledger


def test_each_currency_has_its_own_figures(desk: Desk) -> None:
    dollars = MAIN.__class__("usd", "Voyage", "USD", _D(80), TODAY)
    trip = operation(date(2026, 12, 4), "HOTEL", "-70", "usd", key="trip")
    book = ledger(*_SHOWN, trip, accounts=(dollars, MAIN, SAVINGS))
    finance = desk.open(book)
    assert (finance.currencies, finance.chosen_currency) == (("EUR", "USD"), "EUR")
    # Le livret n'a pas de solde connu : il n'est pas compté.
    assert finance.balance == MAIN.balance
    finance.choose_currency("USD")
    assert (finance.chosen_currency, finance.balance) == ("USD", _D(80))
    assert _keys(finance) == ["trip"]
    assert finance.set_budget("travel", _D(50))
    (travel,) = finance.report(_DECEMBER).totals
    assert (travel.spent, travel.excess) == (_D(70), _D(20))
    assert finance.report(_DECEMBER, "EUR").currency == "EUR"
    assert finance.report(_DECEMBER, "USD") is finance.report(_DECEMBER)
    # Le choix tient au lancement suivant, et une devise disparue n'est plus montrée.
    again = desk.open()
    assert again.chosen_currency == "USD"
    again.choose_currency("GBP")
    assert again.chosen_currency == "USD"
    again.remove_account("usd")
    assert again.chosen_currency == "EUR"


def test_a_tax_can_be_entered_without_any_account(desk: Desk) -> None:
    finance = desk.open()
    assert finance.save_due("Impôt", date(2027, 1, 15), "yearly", _D("812.50"), "EUR")
    assert (finance.state, finance.chosen_currency) == (FinanceState.READY, "EUR")
    (due,) = finance.dues
    (soon,) = finance.upcoming
    assert (soon.name, soon.day, soon.amount, soon.is_guessed) == (
        "Impôt",
        date(2027, 1, 15),
        _D("812.50"),
        False,
    )
    assert finance.save_due("Taxe", date(2027, 1, 20), "once", None, "EUR", due.key)
    assert [(known.key, known.name) for known in finance.dues] == [(due.key, "Taxe")]
    assert not finance.save_due("Taxe", date(2027, 1, 20), "parfois", None, "EUR")
    assert finance.remove_due(due.key)
    assert finance.state is FinanceState.EMPTY


def test_a_direct_debit_can_be_silenced(desk: Desk) -> None:
    gym = [
        operation(date(2026, month, 5), "PRLV SEPA SALLE DE SPORT", "-29.90", key=str(month))
        for month in (9, 10, 11, 12)
    ]
    finance = desk.open(ledger(*gym))
    seen = [(due.day, due.amount, due.seen) for due in finance.upcoming if due.is_guessed]
    assert seen[0] == (date(2027, 1, 5), _D("29.90"), 4)
    assert finance.hide_due(finance.upcoming[0].key)
    assert finance.upcoming == ()
    (hidden,) = finance.hidden_dues
    # L'écran y lit le nom du marchand, et le jour.
    assert hidden == "salle de sport|5|main"
    assert finance.show_due(hidden)
    assert (len(finance.upcoming), finance.hidden_dues) == (1, ())


def test_an_account_without_news_is_named(desk: Desk) -> None:
    rent = [
        operation(date(2026, month, 5), "VIR LOYER", "-650", key=str(month)) for month in (7, 8, 9)
    ]
    last = date(2026, 10, 12)
    known = replace(MAIN, balance_day=last)
    finance = desk.open(ledger(*rent, accounts=(known, SAVINGS)))
    assert finance.upcoming == ()
    assert finance.silent_accounts == (SilentAccount(MAIN.name, last),)


def test_what_is_to_sort_is_counted_in_every_currency(desk: Desk) -> None:
    dollars = MAIN.__class__("usd", "Voyage", "USD", _D(80), TODAY)
    lines = [
        operation(TODAY, "ZORGLUB SARL", "-9"),
        operation(TODAY, "CARREFOUR CITY", "-9"),
        operation(TODAY, "ZORGLUB SARL", "-9", "usd"),
        operation(TODAY, "BIBELOT INC", "9", "usd"),
    ]
    finance = desk.open(ledger(*lines, accounts=(MAIN, dollars)))
    assert sum(merchant.count for merchant in finance.unsorted) == 1
    assert finance.unsorted_count == 3


def test_the_same_figures_are_not_computed_twice(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    finance = desk.open(ledger(*_SHOWN))
    first = finance.report(_DECEMBER)
    assert finance.report(_DECEMBER) is first
    finance.set_budget("health", _D(5))
    assert finance.report(_DECEMBER) is not first


def test_the_real_thread_answers_on_the_window_thread(qt_app: QApplication, tmp_path: Path) -> None:
    file = LedgerFile(tmp_path / "finance", FakeVault())
    file.save(ledger())
    finance = FinanceTracker(SettingsStore(tmp_path / "s.json"), file)
    finance.start()
    for _ in range(500):
        qt_app.processEvents()
        if finance.state is FinanceState.READY:
            break
        qt_app.thread().msleep(10)
    assert finance.accounts == (MAIN, SAVINGS)
