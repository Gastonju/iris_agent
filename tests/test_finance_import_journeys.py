"""Vérifier un relevé avec le vrai module, dans la vraie fenêtre d'Iris.

Le faux module de `_finance_screen.py` ne relit rien et n'enregistre rien : ce que deviennent les
réponses de la personne après une nouvelle lecture, ou un détour par une autre page, ne se voit
qu'ici.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton

from modules.finance_tracker.finance_tracker import FinanceTracker
from shared.i18n import translator
from shared.launcher import finance_words
from shared.launcher.home_window import SCREEN_HOME, HomeWindow
from shared.launcher.module_catalog import FINANCE_TRACKER_KEY
from shared.launcher.widgets import ToggleSwitch
from shared.ui_theme.theme import theme_manager
from tests._finance import ledger, operation
from tests._finance_desk import Desk
from tests._finance_screen import named, type_in
from tests._portfolio import pick, shown_button, shown_text

# Ni jour après le 12, ni centimes : rien ne dit si « 03/04 » est le 3 avril ou le 4 mars.
ASKS_DAYS = """Date;Libellé;Montant
03/04/2026;CARTE GARAGE VULCAIN;-4
05/06/2026;CARTE BOULANGERIE DU PORT;-15
07/08/2026;PRLV LOYER RESIDENCE DES PINS;-90
"""
NO_SIGNS = """Date;Libellé;Montant
13/11/2026;GARAGE VULCAIN;80,50
14/11/2026;HOTEL DES TILLEULS;120,00
15/11/2026;LIBRAIRIE DU PORT;12,90
"""
ONE_GARAGE = """Date;Libellé;Montant;Devise
13/11/2026;GARAGE VULCAIN;-80,50;EUR
"""


@pytest.fixture
def desk(tmp_path: Path, qt_app: QApplication) -> Desk:
    del qt_app
    return Desk(tmp_path)


def _open(finance: FinanceTracker) -> HomeWindow:
    """La fenêtre d'Iris, sur la page du module."""
    window = HomeWindow(finance=finance)
    window.open_module_settings(FINANCE_TRACKER_KEY)
    return window


def _press(desk: Desk, window: HomeWindow, text: str) -> None:
    """Clique sur un bouton, puis laisse finir la lecture qu'il demande peut-être."""
    QTest.mouseClick(shown_button(window, text), Qt.MouseButton.LeftButton)
    desk.later.go()


def _tick(window: HomeWindow, label: str) -> None:
    """Active ou désactive une ligne."""
    switch = named(window, ToggleSwitch, f"Garder {label}")
    QTest.mouseClick(switch, Qt.MouseButton.LeftButton)


def _is_kept(window: HomeWindow, label: str) -> bool:
    return named(window, ToggleSwitch, f"Garder {label}").isChecked()


def _save_text(window: HomeWindow) -> str:
    """Ce que dit le bouton qui enregistre."""
    return next(
        button.text()
        for button in window.findChildren(QPushButton)
        if button.text().startswith("Enregistrer ") and button.isVisibleTo(window)
    )


# ─── Les réponses tiennent ────────────────────────────────────────────────────


class TestAnswersLast:
    """Une réponse donnée ne se redemande pas tant que c'est le même relevé."""

    def test_an_answer_about_dates_keeps_the_lines_turned_off(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, ASKS_DAYS)
        _tick(window, "CARTE GARAGE VULCAIN")
        assert _save_text(window) == "Enregistrer 2 opérations"
        _press(desk, window, "Le 3 avril")
        assert "3 avril 2026" in shown_text(window)
        assert not _is_kept(window, "CARTE GARAGE VULCAIN")
        assert _save_text(window) == "Enregistrer 2 opérations"
        # L'autre réponse aussi : elle se change sans rien perdre.
        _press(desk, window, "Le 4 mars")
        assert "4 mars 2026" in shown_text(window)
        assert _save_text(window) == "Enregistrer 2 opérations"

    def test_reading_the_columns_again_keeps_the_side_of_each_line(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, NO_SIGNS)
        _press(desk, window, "Tout cet argent sort")
        _tick(window, "HOTEL DES TILLEULS")
        _press(desk, window, "Les colonnes ne vont pas ?")
        _press(desk, window, "Relire")
        assert not _is_kept(window, "HOTEL DES TILLEULS")
        pick(window, "Devise", "Euro")
        _press(desk, window, "Enregistrer 2 opérations")
        amounts = sorted(line.amount for line in finance.ledger.operations)
        assert amounts == [Decimal("-80.50"), Decimal("-12.90")]

    def test_other_columns_ask_everything_again(self, desk: Desk) -> None:
        """Le libellé n'est plus le même : une réponse irait à la mauvaise ligne."""
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, NO_SIGNS)
        _press(desk, window, "Tout cet argent sort")
        _press(desk, window, "Les colonnes ne vont pas ?")
        pick(window, "Rôle de la colonne : Libellé", "Ne sert pas")
        _press(desk, window, "Relire")
        assert "Sans libellé" in shown_text(window)
        assert _save_text(window) == "Enregistrer 0 opérations"

    @pytest.mark.parametrize("detour", ["page", "theme", "language"])
    def test_a_detour_loses_nothing(self, desk: Desk, detour: str) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, NO_SIGNS)
        type_in(named(window, QLineEdit, "Nom du nouveau compte"), "Carte bleue", is_done=False)
        pick(window, "Devise", "Euro")
        _press(desk, window, "Tout cet argent sort")
        _tick(window, "HOTEL DES TILLEULS")
        _press(desk, window, "Les colonnes ne vont pas ?")
        pick(window, "Rôle de la colonne : Montant", "Argent sorti (débit)")
        if detour == "page":
            window._navigate(SCREEN_HOME)
            window.open_module_settings(FINANCE_TRACKER_KEY)
        elif detour == "theme":
            theme_manager.set_theme("dark")
        else:
            translator.set_language("en")
            translator.set_language("fr")
        assert named(window, QLineEdit, "Nom du nouveau compte").text() == "Carte bleue"
        assert named(window, QPushButton, "Devise").text().startswith("Euro")
        column = named(window, QPushButton, "Rôle de la colonne : Montant")
        assert column.text().startswith("Argent sorti (débit)")
        assert not _is_kept(window, "HOTEL DES TILLEULS")
        _press(desk, window, "Enregistrer 2 opérations")
        assert [account.name for account in finance.accounts] == ["Carte bleue"]
        amounts = sorted(line.amount for line in finance.ledger.operations)
        assert amounts == [Decimal("-80.50"), Decimal("-12.90")]

    def test_another_file_starts_from_nothing(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, NO_SIGNS)
        type_in(named(window, QLineEdit, "Nom du nouveau compte"), "Carte bleue", is_done=False)
        _press(desk, window, "Tout cet argent sort")
        # Le même fichier, choisi à nouveau : c'est une autre vérification.
        desk.give(finance, NO_SIGNS)
        assert named(window, QLineEdit, "Nom du nouveau compte").text() == "Compte courant"
        assert _save_text(window) == "Enregistrer 0 opérations"

    def test_turning_the_module_off_forgets_the_answers(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, NO_SIGNS)
        _press(desk, window, "Tout cet argent sort")
        window._navigate(SCREEN_HOME)
        finance.set_enabled(False)
        assert window._statement_draft is not None
        assert window._statement_draft.statement is None and not window._statement_draft.parts


# ─── Où l'enregistrer ─────────────────────────────────────────────────────────


class TestAnotherAccount:
    """Chaque compte a déjà ses opérations : ce qui est nouveau dans l'un ne l'est pas ailleurs."""

    def test_a_line_turned_on_for_one_account_is_off_where_it_may_be_a_copy(
        self, desk: Desk
    ) -> None:
        saved = operation(date(2026, 11, 14), "REPARATION VOITURE", "-80.50")
        finance = desk.open(ledger(saved))
        window = _open(finance)
        desk.give(finance, ONE_GARAGE)
        pick(window, "Compte", "Livret (EUR)")
        _tick(window, "GARAGE VULCAIN")
        _tick(window, "GARAGE VULCAIN")
        assert _save_text(window) == "Enregistrer 1 opération"
        pick(window, "Compte", "Compte courant (EUR)")
        assert finance_words.KNOWN_TEXTS["maybe"] in shown_text(window)
        assert not _is_kept(window, "GARAGE VULCAIN")
        assert _save_text(window) == "Enregistrer 0 opérations"

    def test_a_line_turned_off_stays_off(self, desk: Desk) -> None:
        finance = desk.open(ledger())
        window = _open(finance)
        desk.give(finance, ONE_GARAGE)
        _tick(window, "GARAGE VULCAIN")
        for account in ("Livret (EUR)", "Compte courant (EUR)"):
            pick(window, "Compte", account)
            assert not _is_kept(window, "GARAGE VULCAIN")
