"""Écran du Finance Tracker : ses états, ses onglets, et ce qu'il demande au module.

La vérification d'un relevé est dans `test_finance_screen_statement.py`.
"""

from __future__ import annotations

import ast
import inspect
import re
import sys
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QWidget,
)

from modules.finance_tracker.entities import bank_statement, category
from modules.finance_tracker.entities.bank_link import BankProblem
from modules.finance_tracker.entities.ledger import Due, Repeat
from modules.finance_tracker.entities.operation import Account
from modules.finance_tracker.entities.report import SilentAccount, UpcomingDue
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.finance_texts import FINANCE_TEXTS
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import (
    finance_accounts,
    finance_budget,
    finance_connection,
    finance_draft,
    finance_dues,
    finance_import,
    finance_operations,
    finance_overview,
    finance_page,
    finance_screen,
    finance_words,
)
from shared.launcher.charts import Columns, Donut, Sparkline
from shared.launcher.finance_dues import DueForm
from shared.launcher.finance_page import PagedList, typed_amount
from shared.launcher.finance_screen import FinanceScreen, build_due_card, finance_tile
from shared.launcher.finance_words import TABS
from shared.launcher.holdings_form import REFUSED
from shared.launcher.todo_page import DateButton
from shared.launcher.widgets import Card, ToggleSwitch
from shared.module_status import ModuleStatus
from shared.table_file import SUFFIXES, FileProblem
from shared.ui_theme.theme import THEMES, theme_manager
from tests._finance import MAIN, SAVINGS, TODAY, ledger, operation
from tests._finance_desk import Desk
from tests._finance_screen import (
    DECEMBER,
    DOLLARS,
    NOVEMBER,
    OCTOBER,
    FakeConnection,
    FakeFinance,
    button_texts,
    connected,
    found,
    full_year,
    line,
    named,
    open_screen,
    part,
    settle,
    skip_without_letters,
    statement,
    two_months,
    type_in,
)
from tests._portfolio import pick, shown_button, shown_text, told_text

_PAGES = (
    finance_accounts,
    finance_budget,
    finance_connection,
    finance_dues,
    finance_import,
    finance_operations,
    finance_overview,
    finance_page,
    finance_screen,
)
_RENT = UpcomingDue("rent", "LOYER", date(2027, 1, 1), Decimal("690.00"), "EUR", True, 14)
_TAX = UpcomingDue("tax", "Impôt", date(2027, 1, 15), None, "EUR", False)
_TAX_DUE = Due("tax", "Impôt", date(2027, 1, 15), Repeat.YEARLY, "EUR")
_NOTHING_DUE = "Aucun paiement attendu dans les 60 jours."
_TOO_FEW = "Iris a besoin de trois mois de relevés pour repérer tes prélèvements."
_NOT_RECENT = "Il manque à Iris un relevé récent pour repérer tes prélèvements."


class Questions:
    """Confirmations demandées. La personne refuse, tant que `answer` ne change pas."""

    def __init__(self) -> None:
        self.titles: list[str] = []
        self.texts: list[str] = []
        self.answer = False

    def ask(
        self, _parent: QWidget, title: str, question: str, _action: str, *, is_final: bool = False
    ) -> bool:
        del is_final
        self.titles.append(title)
        self.texts.append(question)
        return self.answer


@pytest.fixture(autouse=True)
def _in_french(qt_app: QApplication) -> Iterator[None]:
    del qt_app
    yield
    translator.set_language(DEFAULT_LANGUAGE)


@pytest.fixture
def questions(monkeypatch: pytest.MonkeyPatch) -> Questions:
    asked = Questions()
    for page in _PAGES:
        if hasattr(page, "confirm"):
            monkeypatch.setattr(page, "confirm", asked.ask)
    return asked


def _tabs(screen: QWidget) -> list[str]:
    return [text for text in button_texts(screen) if text in TABS]


def _press(button: QPushButton) -> None:
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


# ─── Les états du module ──────────────────────────────────────────────────────


class TestStates:
    """Ce que l'écran montre quand il n'y a pas de comptes à montrer."""

    def test_a_paused_module_can_be_enabled(self) -> None:
        finance = two_months(status=ModuleStatus.PAUSED)
        screen = open_screen(finance)
        said = shown_text(screen)
        assert "Finance Tracker est en pause" in said and "Tes données sont toujours là." in said
        assert "1 018,00 €" not in said and not _tabs(screen)
        assert "Importer un relevé" not in button_texts(screen)
        _press(shown_button(screen, "Activer"))
        assert finance.asked == [("set_enabled", True)]
        assert "1 018,00 €" in shown_text(screen) and _tabs(screen) == list(TABS)

    def test_accounts_being_opened(self) -> None:
        finance = two_months(state="reading")
        screen = open_screen(finance)
        assert "Iris ouvre tes comptes…" in shown_text(screen) and not _tabs(screen)
        finance.state = "ready"
        finance.changed.emit()
        assert "1 018,00 €" in shown_text(screen)

    def test_a_closed_vault_erases_nothing_without_an_agreement(self, questions: Questions) -> None:
        finance = two_months(state="locked")
        screen = open_screen(finance)
        said = shown_text(screen)
        assert "Rien n'est effacé." in said and "1 018,00 €" not in said and not _tabs(screen)
        _press(shown_button(screen, "Repartir de zéro"))
        assert questions.titles == ["Repartir de zéro ?"] and finance.asked == []
        assert "importer tes relevés à nouveau" in questions.texts[0]
        questions.answer, finance.refuses = True, True
        _press(shown_button(screen, "Repartir de zéro"))
        assert REFUSED in shown_text(screen)
        finance.refuses = False
        _press(shown_button(screen, "Repartir de zéro"))
        assert finance.asked == [("start_over",), ("start_over",)]
        assert "Vois où part ton argent" in shown_text(screen)

    def test_the_welcome_says_how_to_get_a_statement(self) -> None:
        screen = open_screen(FakeFinance(accounts=(), state="empty"))
        said = shown_text(screen)
        for text in (
            "Vois où part ton argent",
            "cherche « Télécharger » ou « Exporter »",
            "Tout reste sur ton PC, dans un fichier que seul Iris peut lire.",
            "Iris ne te demande jamais l'accès à ta banque.",
        ):
            assert text in said, text
        # Un seul bouton pour importer : celui de l'accueil.
        assert button_texts(screen).count("Importer un relevé") == 1

    def test_a_due_can_be_added_before_any_statement(self) -> None:
        finance = FakeFinance(accounts=(), state="empty")
        screen = open_screen(finance, "Échéances")
        _press(shown_button(screen, "Ajouter une échéance"))
        type_in(named(screen, QLineEdit, "Nom"), "Impôt", is_done=False)
        _press(shown_button(screen, "Enregistrer"))
        # Sans compte, rien ne dit la devise : Iris la demande au lieu de la supposer.
        assert "Choisis la devise." in shown_text(screen) and finance.asked == []
        pick(screen, "Devise", "Euro")
        _press(shown_button(screen, "Enregistrer"))
        assert finance.asked == [("save_due", "Impôt", TODAY, "yearly", None, "EUR", "")]

    def test_the_other_tabs_lead_to_the_welcome_when_there_is_nothing(self) -> None:
        screen = open_screen(FakeFinance(accounts=(), state="empty"))
        for title in TABS:
            shown_button(screen, title).click()
            is_welcome = "Vois où part ton argent" in shown_text(screen)
            # « Comptes » s'ouvre aussi : sans compte, il reste parfois des données à effacer.
            assert is_welcome == (title not in ("Échéances", "Comptes")), title


# ─── L'en-tête et les onglets ─────────────────────────────────────────────────


class TestHeader:
    """Son nom, son état, et ses réglages."""

    def test_it_says_what_the_module_does_now(self) -> None:
        screen = open_screen(two_months())
        assert "Finance Tracker\nActif" in shown_text(screen)
        assert "Finance Tracker\nEn pause" in shown_text(
            open_screen(two_months(status=ModuleStatus.PAUSED))
        )

    def test_the_switch_pauses_the_module(self) -> None:
        finance = two_months()
        screen = open_screen(finance)
        QTest.mouseClick(named(screen, ToggleSwitch, "Module activé"), Qt.MouseButton.LeftButton)
        assert finance.asked == [("set_enabled", False)]
        assert "Finance Tracker est en pause" in shown_text(screen)

    def test_the_breadcrumb_goes_back(self) -> None:
        backs: list[str] = []
        screen = FinanceScreen(theme_manager.current, two_months(), lambda: backs.append("retour"))
        _press(shown_button(screen, "Modules"))
        assert backs == ["retour"]

    def test_the_chosen_file_goes_to_the_module(self, monkeypatch: pytest.MonkeyPatch) -> None:
        kinds: list[str] = []
        answers = iter(("", "C:/releves/decembre.csv"))

        def choose(_parent: QWidget, _title: str, _folder: str, kind: str) -> tuple[str, str]:
            kinds.append(kind)
            return next(answers), ""

        monkeypatch.setattr(QFileDialog, "getOpenFileName", choose)
        finance = two_months()
        screen = open_screen(finance)
        _press(shown_button(screen, "Importer un relevé"))
        assert finance.asked == []
        _press(shown_button(screen, "Importer un relevé"))
        assert finance.asked == [("read_file", Path("C:/releves/decembre.csv"))]
        assert all(f"*{suffix}" in kinds[0] for suffix in SUFFIXES)
        said = shown_text(screen)
        assert "Lecture du relevé…" in said and "Rien n'est encore enregistré." in said
        assert not _tabs(screen) and "Importer un relevé" not in button_texts(screen)

    def test_the_currency_is_only_offered_when_there_are_several(self) -> None:
        assert "Euro" not in button_texts(open_screen(two_months()))
        finance = two_months(accounts=(MAIN, DOLLARS))
        finance.lines.append(
            line(date(2026, 12, 20), "HOTEL", "-80.00", "travel", account="dollars")
        )
        screen = open_screen(finance)
        pick(screen, "Devise", "Dollar américain")
        assert finance.asked == [("choose_currency", "USD")]
        said = shown_text(screen)
        assert "Dépensé\n80,00 $" in said and "€" not in said
        assert "Dollar américain" in button_texts(screen)


class TestTabs:
    """Une page à la fois."""

    def test_each_tab_shows_its_page(self) -> None:
        finance = two_months(upcoming=[_RENT], dues=[_TAX_DUE])
        screen = open_screen(finance)
        proofs = {
            "Vue d'ensemble": "Où part ton argent",
            "Opérations": "9 opérations · Argent entré",
            "Budget": "Budget de chaque mois",
            "Échéances": "Les prochains paiements",
            "Comptes": "Tes comptes",
        }
        assert tuple(proofs) == TABS
        for title in (*TABS, TABS[0]):
            _press(shown_button(screen, title))
            assert shown_button(screen, title).isChecked()
            said = shown_text(screen)
            assert [name for name, proof in proofs.items() if proof in said] == [title]

    def test_a_page_opens_from_the_top(self) -> None:
        screen = open_screen(full_year())
        area = _scrolled(screen)
        bar = area.verticalScrollBar()
        bar.setValue(bar.maximum())
        assert bar.value() > 0
        shown_button(screen, "Opérations").click()
        settle()
        assert bar.value() == 0
        area.close()

    @pytest.mark.parametrize("tab", TABS)
    def test_an_update_never_moves_the_page(self, tab: str) -> None:
        finance = full_year()
        area = _scrolled(open_screen(finance, tab))
        bar = area.verticalScrollBar()
        bar.setValue(bar.maximum() // 2)
        before = bar.value()
        assert before > 0
        finance.changed.emit()
        settle()
        assert bar.value() == before
        area.close()

    @pytest.mark.parametrize("name", ["Catégorie de {}", "Effacer {}"])
    def test_a_click_in_a_long_list_never_moves_the_page(
        self, name: str, questions: Questions
    ) -> None:
        """Le bouton cliqué disparaît avec sa ligne : Qt ne doit pas sauter à un autre."""
        questions.answer, finance = True, full_year()
        screen = open_screen(finance, "Opérations")
        area = _scrolled(screen)
        button = named(screen, QPushButton, name.format("REMBOURSEMENT MUTUELLE"))
        area.ensureWidgetVisible(button)
        before = area.verticalScrollBar().value()
        assert before > 0
        button.setFocus()
        if name.startswith("Effacer"):
            _press(button)
        else:
            pick(screen, button.accessibleName(), "Divers")
            settle()
            assert area.verticalScrollBar().value() == before
            _press(shown_button(screen, "Seulement celle-ci"))
        settle()
        assert len(finance.asked) == 1 and area.verticalScrollBar().value() == before
        area.close()


def _scrolled(screen: FinanceScreen) -> QScrollArea:
    """L'écran dans une fenêtre trop petite pour lui."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.resize(740, 300)
    area.setWidget(screen)
    area.show()
    settle()
    return area


# ─── Vue d'ensemble ───────────────────────────────────────────────────────────


class TestMonth:
    """Un mois en trois chiffres."""

    def test_a_complete_month_is_compared_with_the_one_before(self) -> None:
        screen = open_screen(two_months())
        said = shown_text(screen)
        for text in (
            "Décembre 2026",
            "Dépensé\n1 018,00 €\n168 € de plus qu'en novembre 2026",
            "Reçu\n2 000,00 €\ncomme en novembre 2026",
            "Reste du mois\n982,00 €\n168 € de moins qu'en novembre 2026",
        ):
            assert text in said, text
        assert "Chiffres jusqu'au" not in said
        # Des montants : deux fois plus haut veut dire deux fois plus.
        curves = [curve for curve in _drawings(screen, Sparkline) if isinstance(curve, Sparkline)]
        assert [curve._from_zero for curve in curves] == [True] * 3

    @pytest.mark.parametrize("month", [DECEMBER, NOVEMBER])
    @pytest.mark.parametrize("gap", ["since", "until", "missing"])
    def test_an_incomplete_month_is_never_compared(self, month: date, gap: str) -> None:
        finance = two_months()
        getattr(finance, gap)[month] = ("Livret",) if gap == "missing" else month.replace(day=18)
        said = shown_text(open_screen(finance))
        assert "Dépensé\n1 018,00 €\nReçu\n2 000,00 €\nReste du mois\n982,00 €" in said

    @pytest.mark.parametrize(
        ("since", "until", "text"),
        [
            (None, 28, "Chiffres jusqu'au 28 décembre 2026"),
            (18, None, "Chiffres à partir du 18 décembre 2026"),
            (18, 28, "Chiffres du 18 décembre 2026 au 28 décembre 2026"),
            (None, None, ""),
        ],
    )
    def test_the_days_known_are_said(self, since: int | None, until: int | None, text: str) -> None:
        finance = two_months()
        for days, day in ((finance.since, since), (finance.until, until)):
            if day:
                days[DECEMBER] = DECEMBER.replace(day=day)
        said = shown_text(open_screen(finance))
        assert text in said and said.count("Chiffres ") == bool(text)

    def test_an_incomplete_month_is_drawn_apart(self) -> None:
        assert "pointillés" not in shown_text(open_screen(two_months()))
        finance = two_months()
        finance.since[NOVEMBER] = date(2026, 11, 9)
        screen = open_screen(finance)
        (year,) = _drawings(screen, Columns)
        assert isinstance(year, Columns)
        assert [column.is_partial for column in year._columns] == [True, False]
        curves = [curve for curve in _drawings(screen, Sparkline) if isinstance(curve, Sparkline)]
        assert [list(curve._partial) for curve in curves] == [[0]] * 3
        # Une légende sous les courbes, et une sous les barres.
        assert shown_text(screen).count("En pointillés : mois incomplet.") == 2

    def test_a_transfer_between_two_currencies_is_not_promised(self) -> None:
        told = told_text(open_screen(two_months()))
        promise = "entre tes propres comptes ne compte pas."
        doubt = " S'il change de devise, vérifie-le : Iris n'en est pas toujours sûr."
        assert 0 < told.count(promise) == told.count(promise + doubt)

    def test_a_missing_statement_is_said(self) -> None:
        finance = two_months()
        finance.missing[DECEMBER] = ("Livret",)
        said = shown_text(open_screen(finance))
        assert "Il manque sans doute un relevé de ce mois pour : Livret." in said
        assert "Ces chiffres sont donc incomplets." in said and "de plus qu'en" not in said

    def test_a_month_without_statement_is_unknown_and_not_zero(self) -> None:
        finance = two_months()
        finance.lines = [shown for shown in finance.lines if shown.day >= DECEMBER]
        finance.lines.append(line(date(2026, 10, 5), "LOYER", "-650.00", "housing"))
        finance.missing[NOVEMBER] = ("Compte courant",)
        screen = open_screen(finance)
        # Une courbe avec un faux zéro au milieu tromperait : elle n'est pas dessinée.
        assert not _drawings(screen, Sparkline)
        (year,) = _drawings(screen, Columns)
        assert _plain(year.accessibleName()) == (
            "Octobre 2026 : Dépensé 650,00 € · Reçu 0,00 € · Reste du mois −650,00 €, "
            "Novembre 2026 : –, "
            "Décembre 2026 : Dépensé 1 018,00 € · Reçu 2 000,00 € · Reste du mois 982,00 €"
        )
        assert "Un tiret : il manque un relevé." in shown_text(screen)
        _press(named(screen, QPushButton, "Mois précédent"))
        said = shown_text(screen)
        assert "Novembre 2026" in said and "Dépensé\n–\nReçu\n–\nReste du mois\n–" in said
        assert "Aucune dépense connue pour ce mois." in said

    def test_an_old_statement_asks_for_the_next_one(self) -> None:
        silent = replace(MAIN, balance=None, balance_day=None)
        finance = FakeFinance([line(OCTOBER, "LOYER", "-650.00")], accounts=(silent,))
        asked = "Tes chiffres s'arrêtent en octobre 2026. Importe le relevé suivant"
        assert asked in shown_text(open_screen(finance))
        # Le solde d'un livret où rien ne se passe dit qu'il est connu jusque-là.
        finance.accounts = [replace(silent, balance_day=NOVEMBER)]
        assert "s'arrêtent" not in shown_text(open_screen(finance))
        finance.accounts = [silent]
        finance.lines.append(line(NOVEMBER, "LOYER", "-650.00"))
        assert "s'arrêtent" not in shown_text(open_screen(finance))

    def test_the_arrows_change_the_month(self) -> None:
        screen = open_screen(two_months())
        assert not named(screen, QPushButton, "Mois suivant").isEnabled()
        _press(named(screen, QPushButton, "Mois précédent"))
        assert "Novembre 2026" in shown_text(screen)
        assert "Dépensé\n850,00 €\nReçu\n2 000,00 €\nReste du mois\n1 150,00 €" in shown_text(
            screen
        )
        assert not named(screen, QPushButton, "Mois précédent").isEnabled()
        _press(named(screen, QPushButton, "Mois suivant"))
        assert "Décembre 2026" in shown_text(screen)

    @pytest.mark.parametrize("theme", sorted(THEMES))
    def test_an_arrow_that_leads_nowhere_looks_inactive(self, theme: str) -> None:
        screen = FinanceScreen(THEMES[theme], two_months(), lambda: None)
        before, after = (
            named(screen, QPushButton, name) for name in ("Mois précédent", "Mois suivant")
        )
        assert before.isEnabled() and not after.isEnabled()
        assert before.styleSheet() != after.styleSheet()

    def test_a_chosen_month_stays_and_the_last_one_is_followed(self) -> None:
        finance = two_months()
        december = [shown for shown in finance.lines if shown.day >= DECEMBER]
        finance.lines = [shown for shown in finance.lines if shown.day < DECEMBER]
        finance.lines.append(line(date(2026, 10, 5), "LOYER", "-650.00", "housing"))
        screen = open_screen(finance)
        assert "Novembre 2026" in shown_text(screen)
        finance.lines += december
        finance.changed.emit()
        assert "Décembre 2026" in shown_text(screen)
        _press(named(screen, QPushButton, "Mois précédent"))
        finance.changed.emit()
        assert "Novembre 2026" in shown_text(screen)

    def test_every_month_is_drawn_and_a_click_opens_it(self) -> None:
        screen = open_screen(two_months())
        said = shown_text(screen)
        assert "Mois par mois, en €\nAu-dessus de chaque mois, ce qu'il en reste." in said
        # Juste sous les chiffres du mois, avant ce qui demande un geste.
        assert said.index("Reste du mois") < said.index("Mois par mois") < said.index("Où part")
        (year,) = _drawings(screen, Columns)
        assert isinstance(year, Columns)
        drawn = [(column.value, column.beside, column.text) for column in year._columns]
        spent = theme_manager.current.chart[0]
        assert [(got, paid, _plain(left)) for got, paid, left in drawn] == [
            (2000, (850, spent), "+1 150"),
            (2000, (1018, spent), "+982"),
        ]
        assert year._chosen == 1
        QTest.mouseClick(year, Qt.MouseButton.LeftButton, pos=QPoint(5, 60))
        assert "Novembre 2026\n\nDépensé\n850,00 €" in shown_text(screen)
        (year,) = _drawings(screen, Columns)
        assert isinstance(year, Columns) and year._chosen == 0

    def test_one_category_is_followed_month_by_month(self) -> None:
        finance = two_months()
        finance.lines.append(line(date(2026, 11, 20), "PHARMACIE", "-12.00", "health"))
        screen = open_screen(finance)
        pick(screen, "À suivre mois par mois", "Courses")
        (year,) = _drawings(screen, Columns)
        assert isinstance(year, Columns) and year._level is not None
        assert _plain(year.accessibleName()) == (
            "Novembre 2026 : 200,00 € sur 200,00 €, Décembre 2026 : 218,00 € sur 200,00 €"
        )
        theme = theme_manager.current
        # Le budget de 200 € est atteint en novembre, dépassé en décembre.
        assert (year._level.value, year._level.name) == (200, "Budget 200")
        assert [column.color for column in year._columns] == [theme.chart[0], theme.red]
        assert "En rouge : budget dépassé." in shown_text(screen)
        # Le choix tient quand on change de mois.
        _press(named(screen, QPushButton, "Mois précédent"))
        assert named(screen, QPushButton, "À suivre mois par mois").text().startswith("Courses")
        # Un mois sans dépense vaut zéro. Une catégorie suivie le reste, même vidée.
        pick(screen, "À suivre mois par mois", "Santé")
        (year,) = _drawings(screen, Columns)
        assert _plain(year.accessibleName()) == "Novembre 2026 : 12,00 €, Décembre 2026 : 0,00 €"
        finance.lines.pop()
        finance.changed.emit()
        choice = named(screen, QPushButton, "À suivre mois par mois")
        assert choice.text().startswith("Santé")
        (year,) = _drawings(screen, Columns)
        assert _plain(year.accessibleName()) == "Novembre 2026 : 0,00 €, Décembre 2026 : 0,00 €"

    def test_a_category_paid_back_in_full_can_be_followed(self) -> None:
        finance = two_months()
        finance.lines += [
            line(date(2026, 11, 20), "MANTEAU", "-120.00", "shopping"),
            line(date(2026, 12, 20), "MANTEAU", "120.00", "shopping"),
        ]
        screen = open_screen(finance)
        pick(screen, "À suivre mois par mois", "Shopping")
        (year,) = _drawings(screen, Columns)
        assert isinstance(year, Columns)
        assert [column.value for column in year._columns] == [120, -120]

    def test_a_category_is_not_zero_while_a_statement_is_missing(self) -> None:
        finance = two_months()
        # Le livret a son relevé d'octobre, pas le compte courant.
        finance.lines.append(line(date(2026, 10, 31), "INTERETS", "1.20", "income"))
        finance.missing = {date(2026, 10, 1): ("Compte courant",)}
        finance.since = {date(2026, 10, 1): date(2026, 10, 31)}
        screen = open_screen(finance)
        (year,) = _drawings(screen, Columns)
        assert _plain(year.accessibleName()).startswith("Octobre 2026 (mois incomplet) : Dépensé")
        pick(screen, "À suivre mois par mois", "Courses")
        (year,) = _drawings(screen, Columns)
        assert _plain(year.accessibleName()).startswith("Octobre 2026 : –, Novembre 2026 : 200")
        assert "Un tiret : il manque un relevé." in shown_text(screen)

    def test_back_on_the_last_month_a_newer_one_is_shown(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Budget")
        _press(named(screen, QPushButton, "Mois précédent"))
        _press(named(screen, QPushButton, "Mois suivant"))
        finance.lines.append(line(date(2027, 1, 2), "LOYER", "-650.00", "housing"))
        finance.changed.emit()
        assert "Janvier 2027" in shown_text(screen)

    def test_the_last_arrow_never_hands_the_keyboard_to_a_budget(self) -> None:
        screen = open_screen(two_months(), "Budget")
        screen.show()
        screen.activateWindow()
        settle()
        before = named(screen, QPushButton, "Mois précédent")
        after = named(screen, QPushButton, "Mois suivant")
        before.setFocus()
        for pressed, other in ((before, after), (after, before)):
            assert pressed.hasFocus()
            QTest.keyClick(pressed, Qt.Key.Key_Space)
            assert not pressed.isEnabled() and other.hasFocus()
        screen.close()

    def test_a_small_amount_keeps_its_cents(self) -> None:
        finance = two_months()
        finance.lines += [
            line(date(2026, 11, 20), "FRAIS DE TENUE", "-2.50", "bank_fees"),
            line(date(2026, 12, 20), "FRAIS DE TENUE", "-10.00", "bank_fees"),
        ]
        screen = open_screen(finance)
        pick(screen, "À suivre mois par mois", "Frais bancaires")
        (year,) = _drawings(screen, Columns)
        assert isinstance(year, Columns)
        assert [column.text for column in year._columns] == ["2,50", "10"]

    def test_the_budget_opens_on_the_same_month_and_back(self) -> None:
        screen = open_screen(two_months())
        pick(screen, "À suivre mois par mois", "Logement")
        _press(named(screen, QPushButton, "Mois précédent"))
        _press(shown_button(screen, "Budget"))
        assert "Novembre 2026" in shown_text(screen)
        _press(named(screen, QPushButton, "Mois suivant"))
        _press(shown_button(screen, "Vue d'ensemble"))
        assert "Décembre 2026" in shown_text(screen)
        choice = named(screen, QPushButton, "À suivre mois par mois")
        assert choice.text().startswith("Logement")

    def test_twelve_months_at_most_and_the_oldest_ones_too(self) -> None:
        finance = full_year()
        screen = open_screen(finance)
        for _month in finance.months[:-1]:
            (year,) = _drawings(screen, Columns)
            assert isinstance(year, Columns) and year._chosen is not None
            title = year._columns[year._chosen].detail.split(" : ")[0]
            assert title.removesuffix(" (mois incomplet)") in shown_text(screen)
            # Jamais moins que douze tant qu'il y en a autant.
            assert len(year._columns) == 12
            _press(named(screen, QPushButton, "Mois précédent"))
        assert "Novembre 2025" in shown_text(screen)
        (year,) = _drawings(screen, Columns)
        assert year.accessibleName().startswith("Novembre 2025")

    def test_an_account_without_any_operation(self) -> None:
        said = shown_text(open_screen(FakeFinance(upcoming=[_RENT])))
        assert "Aucune opération pour l'instant" in said and "Dépensé" not in said
        # Une échéance se voit, même sans relevé.
        assert "LOYER\ndans 3 jours · 690,00 €" in said


def _drawings(screen: QWidget, kind: type[QWidget]) -> list[QWidget]:
    return [drawn for drawn in screen.findChildren(kind) if drawn.isVisibleTo(screen)]


def _plain(text: str) -> str:
    return text.replace("\xa0", " ").replace("\u202f", " ")


def _light(color: str) -> float:
    """Clarté d'une couleur, de 0 à 1, telle que l'œil la perçoit."""
    shades = [int(color[at : at + 2], 16) / 255 for at in (1, 3, 5)]
    red, green, blue = (shade**2.2 for shade in shades)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


class TestSpending:
    """Où part l'argent, et ce qui demande un geste."""

    def test_the_ring_never_draws_a_refund(self) -> None:
        finance = two_months()
        finance.lines.append(line(date(2026, 12, 14), "MUTUELLE", "61.20", "health"))
        screen = open_screen(finance)
        (ring,) = _drawings(screen, Donut)
        drawn = _plain(ring.accessibleName())
        assert drawn == "Logement 650,00 €, Courses 218,00 €, À classer 150,00 €"
        assert "Plus remboursé que payé, donc absent du dessin : Santé (61,20 €)." in shown_text(
            screen
        )

    def test_the_smallest_categories_are_drawn_together(self) -> None:
        names = [code for code in finance_words.SPENDING if code != "groceries"][:9]
        lines = [
            line(date(2026, 12, 5), f"ACHAT {code}", f"-{100 - 10 * rank}.00", code)
            for rank, code in enumerate(names)
        ]
        (ring,) = _drawings(open_screen(FakeFinance(lines)), Donut)
        drawn = _plain(ring.accessibleName()).split(", ")
        shown = len(theme_manager.current.chart)
        assert len(drawn) == shown + 1
        rest = sum(100 - 10 * rank for rank in range(shown, len(names)))
        assert drawn[-1] == f"Les autres {rest},00 €"

    @pytest.mark.parametrize("theme", sorted(THEMES))
    def test_what_is_to_sort_is_never_taken_for_the_others(self, theme: str) -> None:
        parts = finance_overview._parts(THEMES[theme], full_year().report(DECEMBER))
        assert [part.name for part in parts[-2:]] == ["Les autres", "À classer"]
        pale, dark = sorted((_light(part.color) for part in parts[-2:]), reverse=True)
        assert (pale + 0.05) / (dark + 0.05) > 2

    def test_a_budget_exceeded_is_said_in_words_and_in_red(self) -> None:
        screen = open_screen(two_months())
        said = shown_text(screen)
        assert "1 budget dépassé\nCourses\n218,00 € sur 200,00 €\ndépassé de 18,00 €" in said
        (excess,) = (
            label for label in screen.findChildren(QLabel) if label.text().startswith("dépassé de")
        )
        assert theme_manager.current.red in excess.styleSheet()
        _press(shown_button(screen, "Voir le budget →"))
        assert shown_button(screen, "Budget").isChecked()

    def test_the_three_next_payments(self) -> None:
        later = [
            UpcomingDue(
                f"due{days}", f"ABONNEMENT {days}", TODAY + timedelta(days), None, "EUR", True
            )
            for days in (0, 1, 9, 12)
        ]
        screen = open_screen(two_months(upcoming=later))
        said = shown_text(screen)
        assert "ABONNEMENT 0\naujourd'hui · montant variable" in said
        assert "ABONNEMENT 1\ndemain" in said and "ABONNEMENT 9\ndans 9 jours" in said
        assert "ABONNEMENT 12" not in said
        _press(named(screen, QPushButton, "Tout voir : Échéances"))
        assert shown_button(screen, "Échéances").isChecked()

    def test_a_merchant_is_sorted_on_the_spot(self) -> None:
        finance = two_months()
        screen = open_screen(finance)
        said = shown_text(screen)
        # Le mois est écrit en haut de la page, mais cette liste les compte tous.
        assert "À classer\nTous mois confondus. Ton choix vaut pour" in said
        assert "QUINCAILLERIE BONVIS\n2 opérations\n−150,00 €" in said
        pick(screen, "Catégorie de QUINCAILLERIE BONVIS", "Logement")
        key = "2026-12-20-QUINCAILLERIE BONVIS--60.00"
        assert finance.asked == [("choose_category", key, "housing", True)]
        said = shown_text(screen)
        assert "QUINCAILLERIE" not in said and "À classer" not in said and "800,00 €" in said

    def test_a_refused_choice_is_said_and_not_shown(self) -> None:
        finance = two_months()
        finance.refuses = True
        screen = open_screen(finance)
        pick(screen, "Catégorie de QUINCAILLERIE BONVIS", "Logement")
        assert REFUSED in shown_text(screen)
        button = named(screen, QPushButton, "Catégorie de QUINCAILLERIE BONVIS")
        assert button.text().startswith("Choisir")
        finance.refuses = False
        pick(screen, "Catégorie de QUINCAILLERIE BONVIS", "Logement")
        assert REFUSED not in shown_text(screen)

    def test_five_merchants_then_the_others_on_demand(self) -> None:
        finance = two_months()
        finance.lines += [
            line(date(2026, 12, 9), f"MARCHAND {rank}", f"-{rank}.00") for rank in range(1, 7)
        ]
        screen = open_screen(finance)
        said = shown_text(screen)
        assert "MARCHAND 3" in said and "MARCHAND 2" not in said
        _press(shown_button(screen, "Voir plus (2)"))
        assert "MARCHAND 1" in shown_text(screen)
        _press(named(screen, QPushButton, "Tout voir : Opérations"))
        assert "8 opérations · Argent entré moins argent sorti : −171,00 €" in shown_text(screen)
        assert named(screen, QPushButton, "Catégorie").text().startswith("À classer")

    def test_what_iris_guessed_is_accepted_in_one_click(self) -> None:
        finance = two_months()
        finance.lines += [
            line(date(2026, 12, 9), "ZORGLUBAR", "-21.00", "outings", is_guessed=True),
            line(date(2026, 12, 3), "ZORGLUBAR", "-9.00", "outings", is_guessed=True),
            line(date(2026, 12, 4), "MIRLITON", "-12.00", "shopping", is_guessed=True),
        ]
        screen = open_screen(finance)
        said = shown_text(screen)
        assert "2 commerces classés par Iris" in said and "se trompe environ une fois sur" in said
        assert "ZORGLUBAR\n2 opérations\n−30,00 €" in said
        guess = named(screen, QPushButton, "Catégorie de ZORGLUBAR")
        assert guess.text().startswith("Sorties et restaurants")
        # Une erreur se corrige sur place, puis tout le reste s'accepte d'un clic.
        pick(screen, "Catégorie de MIRLITON", "Études")
        assert "1 commerce classé par Iris" in shown_text(screen)
        _press(shown_button(screen, "Tout accepter"))
        assert [asked[0] for asked in finance.asked] == ["choose_category", "accept_guesses"]
        said = shown_text(screen)
        assert "classé par Iris" not in said and "À classer\nTous mois confondus" in said

    def test_what_iris_proposes_waits_for_one_click(self) -> None:
        finance = two_months()
        finance.lines += [
            line(date(2026, 12, 9), "ZORGLUBAR", "-21.00", idea="outings"),
            line(date(2026, 12, 4), "DURAND PAUL", "-80.00", idea="transfers"),
            line(date(2026, 12, 4), "MIRLITON", "-12.00", "shopping", is_guessed=True),
        ]
        screen = open_screen(finance)
        said = shown_text(screen)
        assert "2 propositions d'Iris" in said and "ces montants restent dans « À classer »" in said
        # Ce dont Iris est sûr, ce qu'il propose, puis ce dont il ne sait rien.
        last = said.index("Tous mois confondus. Ton choix")
        assert said.index("classé par Iris") < said.index("propositions") < last
        assert "ZORGLUBAR" not in said[last:]
        idea = named(screen, QPushButton, "Catégorie de DURAND PAUL")
        assert idea.text().startswith("Virements")
        pick(screen, "Catégorie de ZORGLUBAR", "Études")
        assert "1 proposition d'Iris" in shown_text(screen)
        _press(named(screen, QPushButton, "Tout accepter : 1 proposition d'Iris"))
        assert [asked[0] for asked in finance.asked] == ["choose_category", "accept_proposals"]
        said = shown_text(screen)
        assert "proposition" not in said and "1 commerce classé par Iris" in said

    def test_a_double_click_accepts_only_one_card(self) -> None:
        finance = two_months()
        finance.lines += [
            line(date(2026, 12, 9), "ZORGLUBAR", "-21.00", "outings", is_guessed=True),
            line(date(2026, 12, 4), "DURAND PAUL", "-80.00", idea="transfers"),
        ]
        screen = open_screen(finance)
        _press(named(screen, QPushButton, "Tout accepter : 1 commerce classé par Iris"))
        # La carte des propositions vient de prendre sa place, sous la souris.
        proposed = "Tout accepter : 1 proposition d'Iris"
        _press(named(screen, QPushButton, proposed))
        assert finance.asked == [("accept_guesses",)]
        # Attendre le bouton, pas une durée : une machine chargée la dépasse sans le rallumer.
        for _ in range(100):
            if named(screen, QPushButton, proposed).isEnabled():
                break
            QTest.qWait(50)
        _press(named(screen, QPushButton, proposed))
        assert finance.asked == [("accept_guesses",), ("accept_proposals",)]

    def test_guesses_are_shown_a_few_at_a_time(self) -> None:
        finance = FakeFinance(
            [
                line(date(2026, 12, 9), f"MARCHAND {rank}", f"-{rank}.00", "other", is_guessed=True)
                for rank in range(1, 9)
            ]
        )
        screen = open_screen(finance)
        assert "MARCHAND 4" in shown_text(screen) and "MARCHAND 3" not in shown_text(screen)
        _press(shown_button(screen, "Voir plus (3)"))
        assert "MARCHAND 1" in shown_text(screen) and "Voir plus" not in shown_text(screen)

    def test_the_last_statement_can_be_undone(self, questions: Questions) -> None:
        finance = two_months()
        assert "Retirer" not in button_texts(open_screen(finance))
        finance.last_saved = 3
        screen = open_screen(finance)
        said = shown_text(screen)
        assert "3 opérations ajoutées\nTu peux encore les retirer." in said
        _press(named(screen, QPushButton, "Retirer : 3 opérations ajoutées"))
        assert questions.titles == ["Retirer ces opérations ?"] and finance.asked == []
        questions.answer = True
        _press(shown_button(screen, "Retirer"))
        assert finance.asked == [("undo_statement",)]
        assert "opérations ajoutées" not in shown_text(screen)


# ─── Opérations ───────────────────────────────────────────────────────────────


def _many(count: int) -> FakeFinance:
    """Autant d'opérations d'un euro, chacune son jour."""
    first = date(2026, 12, 28)
    return FakeFinance(
        [line(first - timedelta(days=rank), f"ACHAT {rank}", "-1.00") for rank in range(count)]
    )


def _labels(screen: QWidget) -> list[str]:
    """Libellé de chaque opération affichée, de haut en bas."""
    start = "Effacer "
    return [
        button.accessibleName().removeprefix(start)
        for row in _rows(screen)
        for button in row.findChildren(QPushButton)
        if button.accessibleName().startswith(start)
    ]


def _rows(screen: QWidget) -> list[QWidget]:
    """Lignes affichées, de haut en bas : une ligne refaite est créée après les autres."""
    (listed,) = _drawings(screen, PagedList)
    column = listed.layout()
    assert column is not None
    items = [column.itemAt(rank) for rank in range(column.count())]
    rows = [item.widget() for item in items if item is not None]
    return [row for row in rows if row is not None and row.isVisibleTo(screen)]


class TestOperations:
    """Chercher, classer, effacer."""

    def test_the_latest_first_under_its_day(self) -> None:
        said = shown_text(open_screen(two_months(), "Opérations"))
        # 2 000 − 650 − 200 + 2 000 − 650 − 118 − 100 − 90 − 60.
        total = "9 opérations · Argent entré moins argent sorti : +2 132,00 €"
        assert f"{total}\n20 décembre 2026\nQUINCAILLERIE BONVIS" in said
        # Deux opérations le même jour : la date n'est écrite qu'une fois.
        assert said.count("15 décembre 2026") == 1
        assert "SALAIRE DECEMBRE\nCompte courant\n+2 000,00 €" in said

    def test_each_filter_changes_what_is_listed(self) -> None:
        finance = two_months()
        finance.lines.append(
            line(date(2026, 12, 6), "INTERETS", "4.10", "income", account="savings")
        )
        screen = open_screen(finance, "Opérations")
        pick(screen, "Mois", "Novembre 2026")
        assert "3 opérations · Argent entré moins argent sorti : +1 150,00 €" in shown_text(screen)
        pick(screen, "Catégorie", "Courses")
        assert "1 opération · Argent entré moins argent sorti : −200,00 €" in shown_text(screen)
        pick(screen, "Mois", "Tous les mois")
        assert "3 opérations · Argent entré moins argent sorti : −418,00 €" in shown_text(screen)
        pick(screen, "Catégorie", "Toutes les catégories")
        pick(screen, "Compte", "Livret")
        assert _labels(screen) == ["INTERETS"]
        # Le filtre reste quand le module change, et il est toujours écrit sur son bouton.
        finance.changed.emit()
        assert _labels(screen) == ["INTERETS"]
        assert named(screen, QPushButton, "Compte").text().startswith("Livret")

    def test_one_account_is_neither_named_nor_filtered(self) -> None:
        screen = open_screen(two_months(accounts=(MAIN,)), "Opérations")
        assert "Compte courant" not in shown_text(screen)
        assert "Tous les comptes" not in button_texts(screen)

    def test_a_search_waits_for_the_end_of_the_word(self) -> None:
        screen = open_screen(two_months(), "Opérations")
        field = named(screen, QLineEdit, "Chercher une opération")
        type_in(field, "quincâ", is_done=False)
        assert len(_labels(screen)) == 9
        _end_of_typing(field)
        assert _labels(screen) == ["QUINCAILLERIE BONVIS"] * 2
        type_in(field, "zzz", is_done=False)
        _end_of_typing(field)
        assert _labels(screen) == [] and "Aucune opération ne correspond." in shown_text(screen)

    def test_what_is_typed_survives_a_change(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Opérations")
        field = named(screen, QLineEdit, "Chercher une opération")
        type_in(field, "loy", is_done=False)
        finance.changed.emit()
        assert named(screen, QLineEdit, "Chercher une opération") is field
        assert field.text() == "loy"

    def test_a_long_list_comes_by_packets(self) -> None:
        screen = open_screen(_many(50), "Opérations")
        assert "50 opérations" in shown_text(screen) and len(_labels(screen)) == 20
        _press(shown_button(screen, "Voir plus (30)"))
        assert len(_labels(screen)) == 40
        _press(shown_button(screen, "Voir plus (10)"))
        assert _labels(screen) == [f"ACHAT {rank}" for rank in range(50)]
        assert not any("Voir plus" in text for text in button_texts(screen))
        # Un autre filtre montre à nouveau le premier paquet.
        pick(screen, "Catégorie", "À classer")
        assert len(_labels(screen)) == 20

    def test_only_the_lines_that_change_are_made_again(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Opérations")
        names = ["Catégorie de SALAIRE DECEMBRE", "Catégorie de SALAIRE NOVEMBRE"]
        december, november = (named(screen, QPushButton, name) for name in names)
        before = _labels(screen)
        finance.choose_category("2026-12-01-SALAIRE DECEMBRE-2000.00", "other", for_all=False)
        assert named(screen, QPushButton, names[0]) is not december
        assert named(screen, QPushButton, names[1]) is november
        # Refaite, la ligne reste à sa place. La première du jour effacée, la suivante a la date.
        assert _labels(screen) == before
        finance.remove_operation("2026-12-15-SUPERMARCHE DU COIN--100.00")
        before.remove("SUPERMARCHE DU COIN")
        assert _labels(screen) == before
        said = "\n".join(shown_text(row) for row in _rows(screen))
        assert "15 décembre 2026\nQUINCAILLERIE BONVIS" in said

    def test_a_merchant_seen_twice_asks_how_far_the_choice_goes(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Opérations")
        name, key = "Catégorie de SALAIRE DECEMBRE", "2026-12-01-SALAIRE DECEMBRE-2000.00"
        every = "Les 2 opérations de ce marchand, et les suivantes"
        pick(screen, name, "Divers")
        assert "Ranger dans « Divers » :" in shown_text(screen) and finance.asked == []
        _press(shown_button(screen, "Annuler"))
        assert "Ranger dans" not in shown_text(screen)
        assert named(screen, QPushButton, name).text().startswith("Revenus")
        pick(screen, name, "Divers")
        _press(shown_button(screen, "Seulement celle-ci"))
        pick(screen, name, "Shopping")
        _press(shown_button(screen, every))
        assert finance.asked == [
            ("choose_category", key, "other", False),
            ("choose_category", key, "shopping", True),
        ]
        assert "Ranger dans" not in shown_text(screen)

    def test_income_only_concerns_the_money_received(self) -> None:
        finance = FakeFinance(
            [
                line(date(2026, 12, 20), "VIR ZORGLUB", "900.00", "other", merchant="ZORGLUB"),
                line(date(2026, 11, 20), "VIR ZORGLUB", "150.00", "other", merchant="ZORGLUB"),
                line(date(2026, 12, 9), "CARTE ZORGLUB", "-45.00", "other", merchant="ZORGLUB"),
                line(date(2026, 11, 9), "CARTE ZORGLUB", "-15.00", "other", merchant="ZORGLUB"),
            ]
        )
        screen = open_screen(finance, "Opérations")
        pick(screen, "Catégorie de VIR ZORGLUB", "Revenus")
        _press(shown_button(screen, "Les 2 entrées d'argent de ce marchand, et les suivantes"))
        assert [shown.category for shown in finance.lines] == ["income", "income", "other", "other"]
        # Un trop-perçu rendu : cette ligne seulement, sans rien demander.
        pick(screen, "Catégorie de CARTE ZORGLUB", "Revenus")
        sent_back = "2026-12-09-CARTE ZORGLUB--45.00"
        assert finance.asked[-1] == ("choose_category", sent_back, "income", False)

    def test_an_operation_alone_to_sort_is_sorted_at_once(self) -> None:
        finance = FakeFinance([line(date(2026, 12, 2), "PISCINE", "-4.00")])
        screen = open_screen(finance, "Opérations")
        pick(screen, "Catégorie de PISCINE", "Santé")
        # Le choix vaut aussi pour les suivantes, comme dans la vue d'ensemble.
        key = "2026-12-02-PISCINE--4.00"
        assert finance.asked == [("choose_category", key, "health", True)]

    def test_a_guessed_category_says_so_and_is_corrected_at_once(self) -> None:
        finance = FakeFinance(
            [line(date(2026, 12, 2), "MIRLITON", "-4.00", "other", is_guessed=True)]
        )
        screen = open_screen(finance, "Opérations")
        assert "Compte courant · Catégorie devinée par Iris\n−4,00 €" in shown_text(screen)
        pick(screen, "Catégorie de MIRLITON", "Santé")
        assert finance.asked == [("choose_category", "2026-12-02-MIRLITON--4.00", "health", True)]
        assert "devinée par Iris" not in shown_text(screen)

    @pytest.mark.parametrize(
        ("answer", "for_all"), [("Celle-ci et les suivantes", True), ("Seulement celle-ci", False)]
    )
    def test_correcting_an_operation_alone_asks_how_far_it_goes(
        self, answer: str, for_all: bool
    ) -> None:
        """Iris l'avait déjà classée : sans question, il oublierait la correction en silence."""
        finance = FakeFinance([line(date(2026, 12, 1), "BOUQUINISTE", "-6.00", "other")])
        screen = open_screen(finance, "Opérations")
        pick(screen, "Catégorie de BOUQUINISTE", "Études")
        assert "Ranger dans « Études » :" in shown_text(screen) and finance.asked == []
        _press(shown_button(screen, answer))
        key = "2026-12-01-BOUQUINISTE--6.00"
        assert finance.asked == [("choose_category", key, "education", for_all)]

    def test_a_label_that_names_nobody_promises_nothing(self) -> None:
        cheque = line(date(2026, 12, 1), "CHEQUE 0012", "-6.00", "other", merchant="")
        finance = FakeFinance([cheque])
        screen = open_screen(finance, "Opérations")
        pick(screen, "Catégorie de CHEQUE 0012", "Santé")
        assert finance.asked == [("choose_category", cheque.key, "health", False)]
        assert named(screen, QPushButton, "Catégorie de CHEQUE 0012").text().startswith("Santé")

    def test_a_refused_choice_is_said_and_not_shown(self) -> None:
        finance = FakeFinance([line(date(2026, 12, 2), "PISCINE", "-4.00")])
        finance.refuses = True
        screen = open_screen(finance, "Opérations")
        pick(screen, "Catégorie de PISCINE", "Santé")
        assert REFUSED in shown_text(screen)
        assert named(screen, QPushButton, "Catégorie de PISCINE").text().startswith("Choisir")

    def test_erasing_asks_first(self, questions: Questions) -> None:
        finance = two_months()
        screen = open_screen(finance, "Opérations")
        _press(named(screen, QPushButton, "Effacer QUINCAILLERIE BONVIS"))
        assert questions.titles == ["Effacer cette opération ?"] and finance.asked == []
        assert _plain(questions.texts[0]).startswith("QUINCAILLERIE BONVIS, −60,00 €.")
        # Elle n'est pas vraiment effacée : sans elle, le prochain relevé la redonnerait.
        assert "Pour la reconnaître, il la garde sur ce PC" in questions.texts[0]
        questions.answer = True
        _press(named(screen, QPushButton, "Effacer QUINCAILLERIE BONVIS"))
        assert finance.asked == [("remove_operation", "2026-12-20-QUINCAILLERIE BONVIS--60.00")]
        total = "8 opérations · Argent entré moins argent sorti : +2 192,00 €"
        assert f"{total}\n15 décembre 2026" in shown_text(screen)

    def test_an_operation_without_a_label_is_still_named(self, questions: Questions) -> None:
        nameless = [line(date(2026, 12, day), "", f"-{day}.00") for day in (2, 3)]
        finance = FakeFinance(nameless)
        # La carte « À classer », puis la liste et la question avant d'effacer.
        assert "Sans libellé\n" in shown_text(open_screen(finance))
        screen = open_screen(finance, "Opérations")
        assert _labels(screen) == ["Sans libellé", "Sans libellé"]
        assert "Sans libellé\nCompte courant\n−3,00 €" in shown_text(screen)
        _press(named(screen, QPushButton, "Effacer Sans libellé"))
        assert _plain(questions.texts[0]).startswith("Sans libellé, −3,00 €.")

    def test_an_ampersand_in_an_account_name_is_shown(self) -> None:
        finance = two_months(accounts=(replace(MAIN, name="Toi & moi"), SAVINGS))
        screen = open_screen(finance, "Opérations")
        # Dans un bouton, Qt cache un « & » seul, et fait un raccourci de la lettre suivante.
        pick(screen, "Compte", "Toi && moi")
        assert named(screen, QPushButton, "Compte").text().startswith("Toi && moi")

    def test_a_filter_on_what_no_longer_exists_is_dropped(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Opérations")
        pick(screen, "Mois", "Novembre 2026")
        finance.lines = [shown for shown in finance.lines if shown.day >= DECEMBER]
        finance.changed.emit()
        assert "6 opérations" in shown_text(screen)
        assert named(screen, QPushButton, "Mois").text().startswith("Tous les mois")

    def test_without_any_operation(self) -> None:
        finance = FakeFinance()
        screen = open_screen(finance, "Opérations")
        assert "Aucune opération pour l'instant" in shown_text(screen)
        assert not [f for f in screen.findChildren(QLineEdit) if f.isVisibleTo(screen)]
        finance.lines = [line(date(2026, 12, 2), "PISCINE", "-4.00")]
        finance.changed.emit()
        assert _labels(screen) == ["PISCINE"]


def _end_of_typing(field: QLineEdit) -> None:
    """La pause après laquelle Iris cherche, sans l'attendre."""
    page = field.parentWidget()
    assert page is not None
    timer = page.findChild(QTimer)
    assert timer is not None and timer.isActive()
    timer.stop()
    timer.timeout.emit()


# ─── Budget ───────────────────────────────────────────────────────────────────


class TestBudget:
    """Une limite par catégorie."""

    def test_each_spending_category_has_its_line(self) -> None:
        screen = open_screen(two_months(budgets={"groceries": "200", "housing": "700"}), "Budget")
        said = shown_text(screen)
        for text in (
            # Le chiffre qui sert, d'abord.
            "Reste du budget\n32,00 €\nDépensé sur ces budgets\n868,00 €",
            "Total des budgets\n900,00 €",
            "Courses\ndépassé de 18,00 €\n218,00 €\n€",
            "Logement\nreste 50,00 €\n650,00 €\n€",
        ):
            assert text in said, text
        fields = [field for field in screen.findChildren(QLineEdit) if field.isVisibleTo(screen)]
        assert [field.accessibleName() for field in fields] == [
            f"Budget : {finance_words.category_name(code)}" for code in finance_words.SPENDING
        ]
        assert [field.text() for field in fields if field.text()] == ["200", "700"]

    @pytest.mark.parametrize("theme", sorted(THEMES))
    def test_a_total_exceeded_is_red_and_not_a_negative_rest(self, theme: str) -> None:
        screen = FinanceScreen(THEMES[theme], two_months(), lambda: None)
        shown_button(screen, "Budget").click()
        said = shown_text(screen)
        assert "Dépassement\n18,00 €\nDépensé sur ces budgets\n218,00 €" in said
        assert "Reste du budget" not in said
        full = [
            card for card in screen.findChildren(Card) if THEMES[theme].red in card.styleSheet()
        ]
        assert [shown_text(card) for card in full] == ["Dépassement\n18,00 €"]

    def test_without_any_budget_the_month_is_one_big_figure(self) -> None:
        finance = two_months(budgets={}, accounts=(MAIN, DOLLARS))
        screen = open_screen(finance, "Budget")
        said = shown_text(screen)
        assert "Dépensé\n1 018,00 €\nToutes catégories confondues." in said
        assert "Total des budgets" not in said and "Transport\n0,00 €\n€" in said
        # Chaque case dit sa devise, même encore vide.
        finance.lines.append(line(DECEMBER, "HOTEL", "-80.00", "travel", account="dollars"))
        finance.choose_currency("USD")
        assert "Transport\n0,00 $\n$" in shown_text(screen)

    @pytest.mark.parametrize(
        ("typed", "amount"),
        [("250", "250"), ("49,90", "49.9"), ("1 250.5", "1250.5"), ("", None), ("  ", None)],
    )
    def test_a_budget_is_kept_exactly(self, typed: str, amount: str | None) -> None:
        finance = two_months()
        screen = open_screen(finance, "Budget")
        type_in(named(screen, QLineEdit, "Budget : Courses"), typed)
        kept = None if amount is None else Decimal(amount)
        assert finance.asked == [("set_budget", "groceries", kept)]

    @pytest.mark.parametrize("typed", ["abc", "-5", "0", "1,234", "12,345", "1e3", "deux"])
    def test_an_impossible_amount_is_refused_and_erases_nothing(self, typed: str) -> None:
        finance = two_months()
        screen = open_screen(finance, "Budget")
        field = named(screen, QLineEdit, "Budget : Courses")
        type_in(field, typed)
        why = f"{finance_words.refused_amount_text(typed)} Ton budget n'a pas changé."
        assert finance.asked == [] and why in shown_text(screen)
        # Ce qui est tapé reste, même quand le module change : la personne n'a qu'à corriger.
        finance.changed.emit()
        assert field.text() == typed and "dépassé de 18,00 €" in shown_text(screen)
        type_in(field, "250")
        assert finance.asked == [("set_budget", "groceries", Decimal(250))]
        assert "n'a pas changé" not in shown_text(screen)

    def test_what_is_typed_survives_a_change(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Budget")
        field = named(screen, QLineEdit, "Budget : Transport")
        type_in(field, "80", is_done=False)
        finance.budgets["groceries"] = Decimal(300)
        finance.changed.emit()
        assert named(screen, QLineEdit, "Budget : Transport") is field and field.text() == "80"
        assert named(screen, QLineEdit, "Budget : Courses").text() == "300"
        QTest.keyClick(field, Qt.Key.Key_Return)
        assert finance.asked == [("set_budget", "transport", Decimal(80))]

    def test_leaving_the_page_keeps_what_was_typed(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Budget")
        area = _scrolled(screen)
        field = named(screen, QLineEdit, "Budget : Transport")
        field.setFocus()
        type_in(field, "80", is_done=False)
        shown_button(screen, "Comptes").click()
        assert finance.asked == [("set_budget", "transport", Decimal(80))]
        assert shown_button(screen, "Comptes").isChecked() and "Tes comptes" in shown_text(screen)
        area.close()

    def test_a_refusal_puts_the_old_budget_back(self) -> None:
        finance = two_months()
        finance.refuses = True
        screen = open_screen(finance, "Budget")
        field = named(screen, QLineEdit, "Budget : Courses")
        type_in(field, "250")
        assert REFUSED in shown_text(screen) and field.text() == "200"

    def test_nothing_is_asked_when_nothing_was_typed(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Budget")
        QTest.keyClick(named(screen, QLineEdit, "Budget : Courses"), Qt.Key.Key_Return)
        assert finance.asked == []

    def test_operations_to_sort_are_out_of_every_budget(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Budget")
        # Celles du mois montré : le clic, lui, les montre toutes.
        assert "À classer\n2 opérations de ce mois ne comptent dans aucun budget" in shown_text(
            screen
        )
        finance.lines.pop()
        finance.changed.emit()
        assert "1 opération de ce mois ne compte dans aucun budget" in shown_text(screen)
        _press(shown_button(screen, "Les classer →"))
        assert _labels(screen) == ["QUINCAILLERIE BONVIS"]
        finance.lines.pop()
        assert "Les classer →" not in button_texts(open_screen(finance, "Budget"))

    def test_sorting_starts_with_what_iris_proposes(self) -> None:
        finance = two_months()
        finance.lines.append(line(date(2026, 12, 4), "DURAND PAUL", "-80.00", idea="transfers"))
        screen = open_screen(finance, "Budget")
        _press(shown_button(screen, "Les classer →"))
        assert "1 proposition d'Iris" in shown_text(screen)
        assert "Iris propose : Virements à quelqu'un" in shown_text(
            open_screen(finance, "Opérations")
        )

    def test_an_incomplete_month_is_said(self) -> None:
        finance = two_months()
        finance.until[DECEMBER], finance.missing[DECEMBER] = date(2026, 12, 28), ("Livret",)
        said = shown_text(open_screen(finance, "Budget"))
        assert "Décembre 2026\nChiffres jusqu'au 28 décembre 2026" in said
        assert "Il manque sans doute un relevé de ce mois pour : Livret." in said
        finance.since[DECEMBER] = date(2026, 12, 18)
        said = shown_text(open_screen(finance, "Budget"))
        assert "Décembre 2026\nChiffres du 18 décembre 2026 au 28 décembre 2026" in said

    def test_a_month_without_statement_is_unknown_and_not_all_left(self) -> None:
        finance = two_months()
        finance.missing = {date(2026, 10, 1): ("Compte courant",)}
        finance.lines.append(line(date(2026, 9, 3), "LOYER", "-650.00", "housing"))
        screen = open_screen(finance, "Budget")
        for _month in range(2):
            _press(named(screen, QPushButton, "Mois précédent"))
        said = shown_text(screen)
        assert "Octobre 2026" in said
        assert "Reste du budget\n–\nDépensé sur ces budgets\n–" in said
        assert "Total des budgets\n200,00 €" in said
        assert "0,00 €" not in said.replace("200,00 €", "") and "reste" not in said

    def test_past_months_are_one_click_away(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Budget")
        assert "Décembre 2026" in shown_text(screen)
        # Le budget encore dans son champ s'enregistre, et le clic n'est pas perdu.
        field = named(screen, QLineEdit, "Budget : Logement")
        field.setFocus()
        QTest.keyClicks(field, "700")
        field.editingFinished.emit()
        _press(named(screen, QPushButton, "Mois précédent"))
        said = shown_text(screen)
        assert "Novembre 2026" in said and "Décembre 2026" not in said
        assert "Courses\nreste 0,00 €\n200,00 €" in said
        assert "Logement\nreste 50,00 €\n650,00 €" in said
        # Un changement du module laisse la page sur ce mois.
        finance.changed.emit()
        assert "Novembre 2026" in shown_text(screen)
        assert not named(screen, QPushButton, "Mois précédent").isEnabled()

    def test_a_refunded_category_leaves_its_whole_budget(self) -> None:
        finance = two_months(budgets={"health": "50"})
        finance.lines.append(line(date(2026, 12, 14), "MUTUELLE", "61.20", "health"))
        assert "Santé\nreste 111,20 €\n−61,20 €" in shown_text(open_screen(finance, "Budget"))

    def test_without_any_operation(self) -> None:
        said = shown_text(open_screen(FakeFinance(), "Budget"))
        assert "Aucune opération pour l'instant" in said and "Budget de chaque mois" not in said


@pytest.mark.parametrize(
    ("amount", "currency", "text"),
    [
        ("-1234.5", "EUR", "−1 234,50 €"),
        ("0", "EUR", "0,00 €"),
        # Trois décimales : ambiguës dans un relevé, ou ordinaires en dinars tunisiens.
        ("1.234", "EUR", "1,234 €"),
        ("12.345", "TND", "12,345 TND"),
        ("80", "", "80,00"),
    ],
)
def test_no_decimal_is_hidden(amount: str, currency: str, text: str) -> None:
    assert _plain(finance_words.amount_text(Decimal(amount), currency)) == text


def test_a_unit_is_written_like_beside_an_amount() -> None:
    for language in ("fr", "en"):
        translator.set_language(language)
        assert [finance_words.currency_unit(code) for code in ("EUR", "CHF")] == ["€", "CHF"]


@pytest.mark.parametrize(
    ("text", "amount"),
    [("12", "12"), ("0,1", "0.1"), ("999 999 999,99", "999999999.99"), ("12,3456", None)],
)
def test_a_typed_amount_is_exact(text: str, amount: str | None) -> None:
    assert typed_amount(text) == (None if amount is None else Decimal(amount))


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", finance_words.NO_AMOUNT),
        ("beaucoup", finance_words.NO_AMOUNT),
        ("0,000", finance_words.NO_AMOUNT),
        ("1,234", finance_words.TOO_FINE),
        ("1 234.567", finance_words.TOO_FINE),
    ],
)
def test_a_refused_amount_says_the_real_reason(text: str, reason: str) -> None:
    assert typed_amount(text) is None
    assert finance_words.refused_amount_text(text) == reason


# ─── Échéances ────────────────────────────────────────────────────────────────


def _form(screen: QWidget) -> DueForm:
    (form,) = [form for form in screen.findChildren(DueForm) if form.isVisibleTo(screen)]
    return form


class TestDues:
    """Ce qui est à payer bientôt, et ce que l'on y ajoute."""

    def test_when_how_much_and_how_iris_knows(self) -> None:
        power = UpcomingDue("power", "EDF", date(2027, 1, 20), None, "EUR", True, 5)
        screen = open_screen(two_months(upcoming=[_RENT, _TAX, power]), "Échéances")
        said = shown_text(screen)
        for text in (
            "À payer d'ici un mois\n690,00 €\n1 paiement, plus 2 dont le montant n'est pas connu",
            "LOYER\n1er janvier 2027 · dans 3 jours · payé 14 fois de suite\n690,00 €",
            # La personne a laissé la case vide, ou le montant change à chaque fois.
            "Impôt\n15 janvier 2027 · dans 17 jours\nmontant non précisé",
            "EDF\n20 janvier 2027 · dans 22 jours · payé 5 fois de suite\nmontant variable",
        ):
            assert text in said, text
        # Seul un prélèvement qu'Iris a repéré peut ne plus être annoncé.
        assert button_texts(screen).count("Ne plus me prévenir") == 2

    def test_one_total_for_each_currency(self) -> None:
        trip = UpcomingDue("trip", "Séjour", date(2027, 1, 9), Decimal("80.00"), "USD", False)
        said = shown_text(open_screen(two_months(upcoming=[_RENT, trip]), "Échéances"))
        assert "690,00 €\n1 paiement" in said and "80,00 $\n1 paiement" in said

    def test_an_unknown_total_is_not_zero(self) -> None:
        said = shown_text(open_screen(two_months(upcoming=[_TAX]), "Échéances"))
        assert "À payer d'ici un mois\n–\n1 paiement dont le montant n'est pas connu" in said

    def test_the_total_covers_one_month_where_each_payment_comes_once(self) -> None:
        cheap = replace(_RENT, amount=Decimal(10))
        last, too_late = (replace(cheap, key=str(n), day=date(2027, 1, n)) for n in (28, 29))
        finance = two_months(upcoming=[cheap, last, too_late])
        assert finance.today == date(2026, 12, 29)
        said = shown_text(open_screen(finance, "Échéances"))
        assert "À payer d'ici un mois\n20,00 €\n2 paiements" in said
        assert "29 janvier 2027" in said
        said = shown_text(open_screen(two_months(upcoming=[too_late]), "Échéances"))
        assert "d'ici un mois" not in said and "29 janvier 2027" in said

    @pytest.mark.parametrize(
        ("today", "last"),
        [
            (date(2027, 1, 28), date(2027, 2, 27)),
            # Le mois suivant est plus court : un paiement du 28 n'y tombe qu'une fois aussi.
            (date(2027, 1, 29), date(2027, 2, 28)),
            (date(2027, 1, 31), date(2027, 2, 28)),
            (date(2027, 4, 30), date(2027, 5, 29)),
        ],
    )
    def test_a_month_stops_before_the_same_day(self, today: date, last: date) -> None:
        due, too_late = (replace(_RENT, day=last + timedelta(days=days)) for days in (0, 1))
        finance = two_months(upcoming=[due, too_late])
        finance.today = today
        said = shown_text(open_screen(finance, "Échéances"))
        assert "À payer d'ici un mois\n690,00 €\n1 paiement" in said

    @pytest.mark.parametrize("tab", ["Vue d'ensemble", "Échéances"])
    def test_an_account_without_news_is_named(self, tab: str) -> None:
        told = (
            "Il manque les prélèvements de Livret : Iris ne connaît ce compte que jusqu'au "
            "26 octobre 2026."
        )
        finance = full_year(upcoming=[_RENT])
        assert told not in shown_text(open_screen(finance, tab))
        finance.silent_accounts = [SilentAccount("Livret", date(2026, 10, 26))]
        assert f"{told}\nLOYER" in shown_text(open_screen(finance, tab))
        finance.upcoming = []
        said = shown_text(open_screen(finance, tab))
        assert told in said and _NOTHING_DUE not in said

    def test_a_late_payment_is_still_expected(self) -> None:
        """Prévu un samedi, il passe le lundi : d'ici là, il reste à payer."""
        finance = two_months(upcoming=[replace(_RENT, day=date(2026, 12, 26))])
        said = shown_text(open_screen(finance, "Échéances"))
        assert "À payer d'ici un mois\n690,00 €\n1 paiement" in said
        assert "LOYER\n26 décembre 2026 · attendu depuis 3 jours" in said
        assert "LOYER\nattendu depuis 3 jours · 690,00 €" in shown_text(open_screen(finance))

    @pytest.mark.parametrize("tab", ["Vue d'ensemble", "Échéances"])
    @pytest.mark.parametrize(
        ("months", "gap", "text"),
        [
            ((), "", _TOO_FEW),
            ((NOVEMBER, DECEMBER), "", _TOO_FEW),
            ((OCTOBER, NOVEMBER, DECEMBER), "since", _TOO_FEW),
            ((OCTOBER, NOVEMBER, DECEMBER), "missing", _NOT_RECENT),
            ((date(2026, 8, 1), date(2026, 9, 1), OCTOBER), "", _NOT_RECENT),
            ((OCTOBER, NOVEMBER, DECEMBER), "", _NOTHING_DUE),
            ((date(2026, 9, 1), OCTOBER, NOVEMBER), "", _NOTHING_DUE),
        ],
    )
    def test_nothing_announced_is_not_always_nothing_to_pay(
        self, tab: str, months: tuple[date, ...], gap: str, text: str
    ) -> None:
        silent = replace(MAIN, balance=None, balance_day=None)
        lines = [line(month, "BOULANGERIE", "-4.00") for month in months]
        finance = FakeFinance(lines, accounts=(silent,))
        if gap:
            known = {"since": OCTOBER.replace(day=18), "missing": (silent.name,)}
            getattr(finance, gap)[OCTOBER] = known[gap]
        said = shown_text(open_screen(finance, tab))
        assert [each for each in (_TOO_FEW, _NOT_RECENT, _NOTHING_DUE) if each in said] == [text]

    def test_a_guessed_payment_can_be_silenced(self, questions: Questions) -> None:
        finance = full_year(upcoming=[_RENT])
        screen = open_screen(finance, "Échéances")
        button = named(screen, QPushButton, "Ne plus me prévenir : LOYER")
        _press(button)
        assert questions.titles == ["Ne plus te prévenir ?"] and finance.asked == []
        assert "« LOYER »" in questions.texts[0] and "continue quand même" in questions.texts[0]
        questions.answer = True
        _press(button)
        assert finance.asked == [("hide_due", "rent")]
        assert _NOTHING_DUE in shown_text(screen)

    def test_a_silenced_payment_can_come_back(self) -> None:
        finance = two_months()
        assert "ne te prévient plus" not in shown_text(open_screen(finance, "Échéances"))
        # Deux contrats chez le même assureur, et un marchand caché en entier.
        finance.hidden_dues = ["maif|1|main", "maif|12|main", "loyer"]
        screen = open_screen(finance, "Échéances")
        assert (
            "Prélèvements dont Iris ne te prévient plus\nMAIF\nvers le 1er du mois\nMAIF\n"
            "vers le 12 du mois\nLOYER"
        ) in shown_text(screen)
        _press(named(screen, QPushButton, "Me prévenir à nouveau : maif vers le 12 du mois"))
        assert finance.asked == [("show_due", "maif|12|main")]
        assert "MAIF\nvers le 1er du mois\nLOYER" in shown_text(screen)
        assert named(screen, QPushButton, "Me prévenir à nouveau : loyer").isEnabled()

    def test_adding_one(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Échéances")
        _press(shown_button(screen, "Ajouter une échéance"))
        assert named(screen, QLineEdit, "Nom").placeholderText() == "Impôt sur le revenu"
        type_in(named(screen, QLineEdit, "Nom"), "  Cantine ", is_done=False)
        named(screen, DateButton, "Date").date = date(2027, 2, 1)
        pick(screen, "Se répète", "Tous les 3 mois")
        type_in(named(screen, QLineEdit, "Montant, si tu le connais"), "212,40", is_done=False)
        _press(shown_button(screen, "Enregistrer"))
        assert finance.asked == [
            ("save_due", "Cantine", date(2027, 2, 1), "quarterly", Decimal("212.4"), "EUR", "")
        ]
        said = shown_text(screen)
        assert "Cantine\n1er février 2027 · Tous les 3 mois\n212,40 €" in said
        assert "Enregistrer" not in button_texts(screen)

    @pytest.mark.parametrize(
        ("name", "amount", "repeat", "day", "said"),
        [
            ("", "", "Chaque mois", TODAY, finance_dues.NO_NAME),
            ("   ", "", "Chaque mois", TODAY, finance_dues.NO_NAME),
            # Un caractère invisible, copié d'une page Internet.
            ("\u200b", "", "Chaque mois", TODAY, finance_dues.NO_NAME),
            ("Impôt", "beaucoup", "Chaque mois", TODAY, finance_words.NO_AMOUNT),
            ("Impôt", "-20", "Chaque mois", TODAY, finance_words.NO_AMOUNT),
            ("Impôt", "1,234", "Chaque mois", TODAY, finance_words.TOO_FINE),
            ("Impôt", "", "Une seule fois", date(2026, 12, 28), finance_dues.PAST_DAY),
        ],
    )
    def test_what_is_wrong_is_said_and_nothing_is_lost(
        self, name: str, amount: str, repeat: str, day: date, said: str
    ) -> None:
        finance = two_months()
        screen = open_screen(finance, "Échéances")
        _press(shown_button(screen, "Ajouter une échéance"))
        type_in(named(screen, QLineEdit, "Nom"), name, is_done=False)
        type_in(named(screen, QLineEdit, "Montant, si tu le connais"), amount, is_done=False)
        pick(screen, "Se répète", repeat)
        named(screen, DateButton, "Date").date = day
        _press(shown_button(screen, "Enregistrer"))
        assert said in shown_text(screen) and finance.asked == []
        assert named(screen, QLineEdit, "Nom").text() == name
        assert named(screen, QLineEdit, "Montant, si tu le connais").text() == amount

    @pytest.mark.parametrize("field", ["Nom", "Montant, si tu le connais"])
    def test_the_enter_key_saves(self, field: str) -> None:
        finance = two_months()
        screen = open_screen(finance, "Échéances")
        _press(shown_button(screen, "Ajouter une échéance"))
        type_in(named(screen, QLineEdit, "Nom"), "Impôt", is_done=False)
        QTest.keyClick(named(screen, QLineEdit, field), Qt.Key.Key_Return)
        assert finance.asked == [("save_due", "Impôt", TODAY, "yearly", None, "EUR", "")]
        assert "Enregistrer" not in button_texts(screen)

    def test_nothing_empties_a_form_being_filled(self) -> None:
        finance = two_months(dues=[_TAX_DUE])
        screen = open_screen(finance, "Échéances")
        others = {"Ajouter une échéance", "Modifier", "Retirer"}
        for opening in ("Ajouter une échéance", "Modifier"):
            assert others <= set(button_texts(screen))
            _press(shown_button(screen, opening))
            assert others.isdisjoint(button_texts(screen))
            finance.changed.emit()
            assert others.isdisjoint(button_texts(screen))
            _press(shown_button(screen, "Annuler"))
        assert others <= set(button_texts(screen))

    def test_a_past_day_is_fine_when_it_comes_back(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Échéances")
        _press(shown_button(screen, "Ajouter une échéance"))
        type_in(named(screen, QLineEdit, "Nom"), "Assurance", is_done=False)
        named(screen, DateButton, "Date").date = date(2026, 3, 1)
        _press(shown_button(screen, "Enregistrer"))
        assert finance.asked == [
            ("save_due", "Assurance", date(2026, 3, 1), "yearly", None, "EUR", "")
        ]

    def test_what_is_typed_survives_a_change(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Échéances")
        _press(shown_button(screen, "Ajouter une échéance"))
        type_in(named(screen, QLineEdit, "Nom"), "Impôt", is_done=False)
        finance.upcoming = [_RENT]
        finance.changed.emit()
        assert "LOYER" in shown_text(screen)
        assert named(_form(screen), QLineEdit, "Nom").text() == "Impôt"

    def test_changing_one_starts_from_what_is_known(self) -> None:
        due = replace(_TAX_DUE, amount=Decimal("310.50"), currency="USD", repeat=Repeat.MONTHLY)
        finance = two_months(dues=[due])
        screen = open_screen(finance, "Échéances")
        assert "Impôt\n15 janvier 2027 · Chaque mois\n310,50 $" in shown_text(screen)
        _press(named(screen, QPushButton, "Modifier : Impôt"))
        assert named(screen, QLineEdit, "Nom").text() == "Impôt"
        assert named(screen, QLineEdit, "Montant, si tu le connais").text() == "310,5"
        type_in(named(screen, QLineEdit, "Montant, si tu le connais"), "", is_done=False)
        _press(shown_button(screen, "Enregistrer"))
        assert finance.asked == [
            ("save_due", "Impôt", date(2027, 1, 15), "monthly", None, "USD", "tax")
        ]

    def test_a_refusal_keeps_the_form_open(self) -> None:
        finance = two_months(dues=[_TAX_DUE])
        finance.refuses = True
        screen = open_screen(finance, "Échéances")
        _press(named(screen, QPushButton, "Modifier : Impôt"))
        type_in(named(screen, QLineEdit, "Nom"), "Impôt sur le revenu", is_done=False)
        _press(shown_button(screen, "Enregistrer"))
        assert REFUSED in shown_text(_form(screen))
        assert named(screen, QLineEdit, "Nom").text() == "Impôt sur le revenu"
        _press(shown_button(screen, "Annuler"))
        assert "Enregistrer" not in button_texts(screen)

    def test_removing_one_asks_first(self, questions: Questions) -> None:
        finance = two_months(dues=[_TAX_DUE])
        screen = open_screen(finance, "Échéances")
        button = named(screen, QPushButton, "Retirer : Impôt")
        _press(button)
        assert questions.titles == ["Retirer cette échéance ?"] and finance.asked == []
        questions.answer = True
        _press(button)
        assert finance.asked == [("remove_due", "tax")]
        assert "Tes échéances" not in shown_text(screen)


def test_the_due_dates_of_the_real_module(tmp_path: Path, questions: Questions) -> None:
    """Du relevé à l'écran, sans faux module : repéré, entré aussi à la main, caché, rappelé."""
    questions.answer = True
    rent = [
        operation(date(2026, month, 5), "PRLV SEPA RESIDENCE DES PINS", "-600", key=str(month))
        for month in (9, 10, 11, 12)
    ]
    desk = Desk(tmp_path)
    assert _TOO_FEW in shown_text(open_screen(desk.open(ledger(*rent[2:])), "Échéances"))
    screen = open_screen(desk.open(ledger(*rent)), "Échéances")
    seen = "RESIDENCE DES PINS\n5 janvier 2027 · dans 7 jours · payé 4 fois de suite\n600,00 €"
    assert f"À payer d'ici un mois\n600,00 €\n1 paiement\nLes prochains paiements\n{seen}" in (
        shown_text(screen)
    )

    _press(shown_button(screen, "Ajouter une échéance"))
    type_in(named(screen, QLineEdit, "Nom"), "Loyer", is_done=False)
    named(screen, DateButton, "Date").date = date(2027, 1, 3)
    type_in(named(screen, QLineEdit, "Montant, si tu le connais"), "600")
    said = shown_text(screen)
    assert "À payer d'ici un mois\n600,00 €\n1 paiement\n" in said
    assert "Loyer\n3 janvier 2027 · dans 5 jours\n600,00 €" in said and seen not in said

    _press(named(screen, QPushButton, "Retirer : Loyer"))
    _press(named(screen, QPushButton, "Ne plus me prévenir : RESIDENCE DES PINS"))
    said = shown_text(screen)
    assert _NOTHING_DUE in said and "RESIDENCE DES PINS\nvers le 5 du mois" in said
    name = "Me prévenir à nouveau : residence des pins vers le 5 du mois"
    _press(named(screen, QPushButton, name))
    assert seen in shown_text(screen)


# ─── Comptes ──────────────────────────────────────────────────────────────────


class TestAccounts:
    """Leurs soldes, leurs noms, et de quoi tout effacer."""

    def test_an_unknown_balance_is_named_and_left_out_of_the_total(self) -> None:
        said = shown_text(open_screen(two_months(), "Comptes"))
        for text in (
            "Solde total\n1 250,40 €\nSans Livret : son solde est inconnu.",
            "Compte courant\nEuro · solde du 28 décembre 2026\n1 250,40 €",
            "Livret\nEuro\nsolde inconnu",
        ):
            assert text in said, text

    def test_several_unknown_balances_are_named_together(self) -> None:
        cash = replace(SAVINGS, key="cash", name="Espèces")
        said = shown_text(open_screen(two_months(accounts=(MAIN, SAVINGS, cash)), "Comptes"))
        assert "1 250,40 €\nSans Livret, Espèces : leurs soldes sont inconnus." in said

    def test_no_known_balance_at_all(self) -> None:
        finance = two_months(accounts=(replace(MAIN, balance=None, balance_day=None), SAVINGS))
        said = shown_text(open_screen(finance, "Comptes"))
        assert "Solde total\n–\nSolde inconnu : Compte courant, Livret" in said

    def test_the_total_says_that_it_leaves_other_currencies_out(self) -> None:
        for accounts, every in (((MAIN,), True), ((MAIN, DOLLARS), False)):
            told = told_text(open_screen(two_months(accounts=accounts), "Comptes"))
            assert "Solde total\n1 250,40 €\nau 28 décembre 2026" in told
            assert ("solde connu de chaque compte." in told) is every
            assert ("de tes comptes dans cette devise." in told) is not every

    def test_without_any_account(self) -> None:
        """Des échéances entrées à la main, et aucun relevé encore."""
        screen = open_screen(FakeFinance(accounts=(), dues=[_TAX_DUE]), "Comptes")
        said = shown_text(screen)
        assert "Aucune opération pour l'instant" in said and "Solde" not in said
        assert "Tout effacer" in button_texts(screen)

    def test_what_is_kept_is_true_even_with_a_connected_bank(self) -> None:
        """Ses réponses passent par un service : « rien ne quitte jamais ce PC » serait faux."""
        finance = two_months()
        FakeConnection(finance, connected())
        said = shown_text(open_screen(finance, "Comptes"))
        assert "Tes données\nCe qu'Iris garde reste sur ce PC, dans un fichier que lui seul" in said

    def test_the_total_says_its_day_or_that_there_are_several(self) -> None:
        saved = replace(SAVINGS, balance=Decimal("3000.00"), balance_day=date(2026, 12, 28))
        said = shown_text(open_screen(two_months(accounts=(MAIN, saved)), "Comptes"))
        assert "Solde total\n4 250,40 €\nau 28 décembre 2026" in said
        older = replace(saved, balance_day=date(2026, 11, 30))
        said = shown_text(open_screen(two_months(accounts=(MAIN, older)), "Comptes"))
        assert "4 250,40 €\nCes soldes ne sont pas tous du même jour." in said

    def test_another_currency_is_listed_but_never_added(self) -> None:
        said = shown_text(open_screen(two_months(accounts=(MAIN, DOLLARS)), "Comptes"))
        assert "Solde total\n1 250,40 €" in said and "80,00 $" in said

    def test_renaming(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Comptes")
        _press(named(screen, QPushButton, "Renommer : Livret"))
        field = named(screen, QLineEdit, "Nom du compte")
        assert field.text() == "Livret"
        for empty in ("  ", "\u200b"):
            type_in(field, empty, is_done=False)
            _press(shown_button(screen, "Enregistrer"))
            assert finance_draft.NO_NAME in shown_text(screen) and finance.asked == []
        type_in(field, " Épargne ", is_done=False)
        finance.changed.emit()
        _press(shown_button(screen, "Enregistrer"))
        assert finance.asked == [("rename_account", "savings", "Épargne")]
        assert "Épargne\nEuro" in shown_text(screen) and "Enregistrer" not in button_texts(screen)

    def test_the_form_of_an_erased_account_closes(self, questions: Questions) -> None:
        questions.answer, screen = True, open_screen(two_months(), "Comptes")
        _press(named(screen, QPushButton, "Renommer : Livret"))
        type_in(named(screen, QLineEdit, "Nom du compte"), "Épargne", is_done=False)
        _press(named(screen, QPushButton, "Effacer : Compte courant"))
        assert named(screen, QLineEdit, "Nom du compte").text() == "Épargne"
        # Il n'y a plus rien à renommer : enregistrer accuserait le PC à tort.
        _press(named(screen, QPushButton, "Effacer : Livret"))
        assert "Enregistrer" not in button_texts(screen)

    def test_erasing_an_account_asks_first(self, questions: Questions) -> None:
        finance = two_months()
        screen = open_screen(finance, "Comptes")
        button = named(screen, QPushButton, "Effacer : Livret")
        _press(button)
        assert questions.titles == ["Effacer ce compte ?"] and finance.asked == []
        assert "« Livret » et toutes ses opérations" in questions.texts[0]
        questions.answer = True
        _press(button)
        assert finance.asked == [("remove_account", "savings")]
        assert "Livret" not in shown_text(screen)

    @pytest.mark.parametrize("is_alone", [True, False])
    @pytest.mark.parametrize("is_linked", [True, False])
    def test_erasing_an_account_says_what_it_changes(
        self, is_alone: bool, is_linked: bool, questions: Questions
    ) -> None:
        account = replace(MAIN, bank_id="iban" if is_linked else "")
        finance = two_months(accounts=(account,) if is_alone else (account, SAVINGS))
        FakeConnection(finance, connected())
        _press(named(open_screen(finance, "Comptes"), QPushButton, "Effacer : Compte courant"))
        assert ("l'autre moitié du virement" in questions.texts[0]) is not is_alone
        assert ("si tu connectes à nouveau" in questions.texts[0]) is is_linked
        # Sans banque connectée, Iris n'y lit déjà plus rien.
        finance.connection = None
        _press(named(open_screen(finance, "Comptes"), QPushButton, "Effacer : Compte courant"))
        assert "si tu connectes à nouveau" not in questions.texts[1]

    def test_erasing_everything_asks_first(self, questions: Questions) -> None:
        finance = two_months()
        screen = open_screen(finance, "Comptes")
        _press(shown_button(screen, "Tout effacer"))
        assert questions.titles == ["Tout effacer ?"] and finance.asked == []
        assert "Tu ne pourras pas revenir en arrière." in questions.texts[0]
        questions.answer, finance.refuses = True, True
        _press(shown_button(screen, "Tout effacer"))
        assert REFUSED in shown_text(screen) and "Livret" in shown_text(screen)
        finance.refuses = False
        _press(shown_button(screen, "Tout effacer"))
        assert finance.asked == [("erase_all",), ("erase_all",)]
        assert "Vois où part ton argent" in shown_text(screen)


# ─── Un relevé qui ne donne rien ──────────────────────────────────────────────


@pytest.mark.parametrize("problem", FileProblem)
def test_a_file_that_gives_nothing_says_why(
    problem: FileProblem, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: ("C:/autre.csv", ""))
    finance = two_months()
    screen = open_screen(finance)
    finance.show_problem(problem)
    assert finance_words.PROBLEM_TEXTS[problem] in shown_text(screen)
    _press(shown_button(screen, "Fermer"))
    assert finance.asked == [("forget_file",)] and "1 018,00 €" in shown_text(screen)
    finance.show_problem(problem)
    _press(shown_button(screen, "Choisir un autre fichier"))
    assert finance.asked[-1] == ("read_file", Path("C:/autre.csv"))
    assert "Lecture du relevé…" in shown_text(screen)


# ─── Accueil d'Iris ───────────────────────────────────────────────────────────


class TestHome:
    """Ce que l'Accueil en dit : jamais un montant."""

    def test_the_tile_counts_what_needs_a_look(self) -> None:
        finance = two_months()
        tile = finance_tile(finance)
        assert (tile.metric, tile.metric_label) == ("1", "budget dépassé")
        finance.budgets = {"groceries": Decimal(100), "housing": Decimal(100)}
        assert finance_tile(finance).metric_label == "budgets dépassés"
        finance.budgets = {"groceries": Decimal(500)}
        tile = finance_tile(finance)
        assert (tile.metric, tile.metric_label) == ("2", "opérations à classer")
        finance.lines.pop()
        assert finance_tile(finance).metric_label == "opération à classer"
        finance.lines.pop()
        assert finance_tile(finance).metric == ""

    def test_the_tile_looks_at_every_currency(self) -> None:
        """La tuile ne dit pas quelle devise est montrée : un budget dépassé ne se cache pas."""
        finance = two_months(accounts=(MAIN, DOLLARS))
        finance.chosen_currency = DOLLARS.currency
        assert finance_tile(finance).metric_label == "budget dépassé"
        finance.budgets = {}
        tile = finance_tile(finance)
        assert (tile.metric, tile.metric_label) == ("2", "opérations à classer")

    def test_a_past_month_says_nothing_about_this_one(self) -> None:
        finance = two_months()
        finance.lines = [shown for shown in finance.lines if shown.day < DECEMBER]
        finance.budgets = {"groceries": Decimal(1)}
        assert finance_tile(finance).metric == ""

    @pytest.mark.parametrize("state", ["reading", "locked", "empty"])
    def test_the_tile_stays_empty_without_accounts(self, state: str) -> None:
        assert finance_tile(two_months(state=state)).metric == ""

    def test_a_paused_module_says_nothing(self) -> None:
        finance = two_months(status=ModuleStatus.PAUSED, upcoming=[_RENT])
        tile = finance_tile(finance)
        assert not tile.on and tile.metric == ""
        assert build_due_card(theme_manager.current, finance, print) is None

    def test_a_payment_within_three_days_is_announced_without_its_amount(self) -> None:
        opened: list[str] = []
        finance = two_months(upcoming=[_RENT, _TAX])
        card = build_due_card(theme_manager.current, finance, lambda: opened.append("ouvert"))
        assert card is not None
        assert shown_text(card) == "1 paiement à venir\nLOYER · dans 3 jours"
        assert "690" not in told_text(card)
        _press(shown_button(card, "Voir"))
        assert opened == ["ouvert"]

    def test_a_late_payment_is_still_announced(self) -> None:
        late = replace(_RENT, day=TODAY - timedelta(days=1))
        card = build_due_card(theme_manager.current, two_months(upcoming=[late]), print)
        assert card is not None
        assert shown_text(card) == "1 paiement à venir\nLOYER · attendu depuis hier"

    def test_several_payments_then_how_many_are_left(self) -> None:
        soon = [
            UpcomingDue(
                f"due{days}", f"PAIEMENT {days}", TODAY + timedelta(days), None, "EUR", True
            )
            for days in (0, 1, 2, 3, 3, 4)
        ]
        card = build_due_card(theme_manager.current, two_months(upcoming=soon), print)
        assert card is not None
        assert shown_text(card) == (
            "5 paiements à venir\nPAIEMENT 0 · aujourd'hui\nPAIEMENT 1 · demain\n"
            "PAIEMENT 2 · dans 2 jours\net 2 de plus"
        )

    def test_nothing_soon_means_no_card(self) -> None:
        for upcoming in ([], [_TAX]):
            finance = two_months(upcoming=upcoming)
            assert build_due_card(theme_manager.current, finance, print) is None


# ─── Les mots ─────────────────────────────────────────────────────────────────


def test_every_code_of_the_module_has_its_words() -> None:
    words = finance_words
    assert words.CATEGORY_LABELS.keys() == set(category.Category)
    assert words.SPENDING == category.SPENDING and words.CHOICES == category.CHOICES
    assert words.ROLE_LABELS.keys() == set(bank_statement.ColumnRole)
    assert words.DOUBT_TEXTS.keys() == set(bank_statement.LineDoubt)
    assert words.CHECK_TEXTS.keys() == set(bank_statement.BalanceCheck)
    assert {words.NEW, words.SAVED, *words.KNOWN_TEXTS} == set(bank_statement.Known)
    assert words.REPEAT_LABELS.keys() == set(Repeat)
    assert words.PROBLEM_TEXTS.keys() == set(FileProblem)
    assert words.BANK_PROBLEM_TEXTS.keys() == set(BankProblem)


def _written_in(source: ModuleType) -> Iterator[str]:
    """Textes donnés à `tr` ou à `counted` dans un fichier, et phrases de ses constantes."""
    for node in ast.walk(ast.parse(inspect.getsource(source))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("tr", "counted"):
            for inner in (inner for argument in node.args for inner in ast.walk(argument)):
                if isinstance(inner, ast.Constant) and isinstance(inner.value, str):
                    yield inner.value
    for name, value in vars(source).items():
        if name.isupper() and isinstance(value, str) and " " in value:
            yield value


def _screen_texts() -> set[str]:
    """Tout ce que l'écran peut écrire."""
    words = finance_words
    texts = {text for source in (*_PAGES, finance_draft, words) for text in _written_in(source)}
    # Le nom du module est le même dans toutes les langues.
    texts -= {words.NAME}
    for known in (
        words.CATEGORY_LABELS,
        words.ROLE_LABELS,
        words.PROBLEM_TEXTS,
        words.BANK_PROBLEM_TEXTS,
        words.DOUBT_TEXTS,
        words.KNOWN_TEXTS,
        words.CHECK_TEXTS,
        words.REPEAT_LABELS,
        words._RARER_CURRENCIES,
    ):
        texts.update(known.values())
    texts |= {text for title, info, _value in finance_overview._FIGURES for text in (title, info)}
    return texts | set(TABS)


def test_every_text_is_translated() -> None:
    texts = _screen_texts()
    assert len(texts) > 200
    assert texts - set(FINANCE_TEXTS) - set(_EN_TRANSLATIONS) == set()
    assert set(FINANCE_TEXTS) - texts == set(), "traductions qui ne servent plus"


def test_no_translation_changes_a_text_of_another_screen() -> None:
    """Ce catalogue passe par-dessus les autres : le même texte y a le même anglais."""
    shared = FINANCE_TEXTS.keys() & _EN_TRANSLATIONS.keys()
    assert {text for text in shared if FINANCE_TEXTS[text] != _EN_TRANSLATIONS[text]} == set()


class _Catalogue(dict[str, str]):
    """Traductions qui retiennent ce qu'on leur demande et qu'elles n'ont pas."""

    def __init__(self, known: dict[str, str]) -> None:
        super().__init__(known)
        self.missing: set[str] = set()

    def get(self, text: str, default: str = "") -> str:  # type: ignore[override]
        if text not in self:
            self.missing.add(text)
        return super().get(text, default)


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_the_whole_screen_in_english(theme: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # La langue d'abord : un écran qu'un autre essai a laissé ouvert se retraduit à ce moment-là.
    translator.set_language("en")
    source = sys.modules[translator.__module__]
    catalogue = _Catalogue(source._CATALOGS["en"])
    monkeypatch.setattr(source, "_CATALOGS", {"en": catalogue})
    finance = full_year()
    finance.last_saved, finance.missing[DECEMBER] = 3, ("Livret",)
    finance.silent_accounts = [SilentAccount("Livret", date(2026, 10, 26))]
    screen = FinanceScreen(THEMES[theme], finance, lambda: None)
    proofs = {
        "At a glance": "3 transactions added",
        "Transactions": "transactions · Money in minus money out: ",
        "Budget": "Monthly budget",
        "Due dates": "1 January 2027 · in 3 days · paid 14 times in a row\n€690.00",
        "Accounts": "Euro · balance on 28 December 2026\n€1,250.40",
    }
    for tab, proof in proofs.items():
        shown_button(screen, tab).click()
        assert proof in shown_text(screen), tab
        for text in {"Add a due date", "Rename"}.intersection(button_texts(screen)):
            shown_button(screen, text).click()
    finance.show_statement(
        statement(
            part(
                found(date(2026, 12, 3), "BOULANGERIE", "-3.20"),
                found(None, "", None, bank_statement.LineDoubt.NO_DAY),
                found(date(2026, 12, 4), "X", "9", bank_statement.LineDoubt.NO_SIGN),
                currency=None,
            ),
            asks_day_order=True,
        )
    )
    shown_button(screen, "Did Iris misread it?").click()
    assert "Is 03/04 the 3rd of April or the 4th of March?" in shown_text(screen)
    # Le fil d'Ariane, commun à tous les modules : le même mot en anglais.
    assert catalogue.missing == {"Modules"}


def test_deleting_an_old_page_leaves_nothing_behind() -> None:
    """Chaque mise à jour remplace un morceau de page : l'ancien doit vraiment disparaître."""
    finance = two_months()
    screen = open_screen(finance)
    settle()
    before = len(screen.findChildren(QWidget))
    for _turn in range(5):
        finance.changed.emit()
        settle()
    assert len(screen.findChildren(QWidget)) == before


def test_a_very_long_label_never_widens_the_page() -> None:
    skip_without_letters()
    account = Account("main", "C" * 60, "EUR")
    finance = FakeFinance([line(date(2026, 12, 2), "X" * 140, "-4.00")], accounts=(account,))
    finance.silent_accounts = [SilentAccount(account.name, DECEMBER)]
    for tab in TABS:
        screen = open_screen(finance, tab)
        screen.ensurePolished()
        assert screen.minimumSizeHint().width() <= 740, tab


def test_a_very_long_name_is_never_cut_in_a_question(questions: Questions) -> None:
    """La fenêtre d'une question a une largeur fixe : la fin d'un mot trop long n'y tient pas."""
    name = "X" * 60
    finance = two_months(
        accounts=(replace(MAIN, name=name),),
        upcoming=[replace(_RENT, name=name)],
        dues=[replace(_TAX_DUE, name=name)],
    )
    finance.lines = [line(DECEMBER, name, "-4.00")]
    for tab, button in (
        ("Opérations", "Effacer "),
        ("Comptes", "Effacer : "),
        ("Échéances", "Ne plus me prévenir : "),
        ("Échéances", "Retirer : "),
    ):
        _press(named(open_screen(finance, tab), QPushButton, button + name))
        words = re.split(r"[\s\u200b]+", questions.texts[-1])
        assert max(len(word) for word in words) < 30, button
