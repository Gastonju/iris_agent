"""Vérifier un relevé avec le vrai module, dans la vraie fenêtre d'Iris.

Le faux module de `_finance_screen.py` ne relit rien et n'enregistre rien : ce que deviennent les
réponses de la personne après une nouvelle lecture, ou un détour par une autre page, ne se voit
qu'ici.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QMenu, QPushButton

from modules.finance_tracker.bank_connection import BankAccess
from modules.finance_tracker.entities.bank_link import BankLink
from modules.finance_tracker.entities.bank_statement import (
    BankStatement,
    Layout,
    StatementPart,
)
from modules.finance_tracker.finance_tracker import FinanceTracker
from shared.i18n import translator
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher import finance_words
from shared.launcher.finance_import import ANSWERS_FIRST
from shared.launcher.finance_words import amount_text
from shared.launcher.holdings_form import REFUSED
from shared.launcher.home_window import SCREEN_HOME, HomeWindow
from shared.launcher.module_catalog import FINANCE_TRACKER_KEY
from shared.launcher.widgets import ToggleSwitch, scroll_area_of
from shared.ui_theme.theme import DEFAULT_THEME_NAME, theme_manager
from tests._finance import TODAY, found, ledger, operation
from tests._finance_desk import Desk
from tests._finance_screen import named, skip_without_letters, type_in
from tests._portfolio import pick, shown_button, shown_text

# Ni jour après le 12, ni centimes : rien ne dit si « 03/04 » est le 3 avril ou le 4 mars.
ASKS_DAYS = """Date;Libellé;Montant
03/04/2026;CARTE MARTIN VULCAIN;-4
05/06/2026;CARTE BOULANGERIE DU PORT;-15
07/08/2026;PRLV LOYER RESIDENCE DES PINS;-90
"""
NO_SIGNS = """Date;Libellé;Montant
13/11/2026;MARTIN VULCAIN;80,50
14/11/2026;DUPONT TILLEULS;120,00
15/11/2026;LEROY DU PORT;12,90
"""
ONE_GARAGE = """Date;Libellé;Montant;Devise
13/11/2026;MARTIN VULCAIN;-80,50;EUR
"""
# Deux comptes de la même banque, dont les fichiers ne disent pas la devise.
IN_EUROS = """Date;Libellé;Montant
13/11/2026;MARTIN VULCAIN;-80,50
"""
IN_DOLLARS = """Date;Libellé;Montant
21/11/2026;DINER CITY PARK;-12,00
"""
QUIET_SAVINGS = """Date;Libellé;Montant EUR
28/12/2026;Solde final;812,30
"""
# Une carte par ligne : Iris ne devine pas que ce sont celles de la personne.
MANY_CARDS = """Carte;Date;Libellé;Montant EUR
Carte bleue;13/11/2026;MARTIN VULCAIN;-80,50
Carte verte;14/11/2026;DUPONT TILLEULS;-120,00
Carte rouge;15/11/2026;LEROY DU PORT;-12,90
"""
# Les deux dernières n'ont pas encore de solde.
LATE_BALANCE = """Date;Libellé;Montant;Solde
05/12/2026;PRLV LOYER RESIDENCE DES PINS;-600,00;1400,00
12/12/2026;CARTE BOULANGERIE DU PORT;-4,10;1395,90
27/12/2026;CARTE CAFE DU PORT;-2,40;
28/12/2026;CARTE MARTIN VULCAIN;-80,00;
"""
# L'un des deux sort et l'autre entre : les soldes sont justes dans les deux cas.
CARD_WITH_BALANCES = """Date;Libellé;Montant EUR
01/12/2026;Solde initial;500,00
06/12/2026;MARTIN VULCAIN;80,50
07/12/2026;DUPONT TILLEULS;80,50
28/12/2026;Solde final;500,00
"""
# 500,00 - 80,50 - 120,00 = 299,50 : tout sort, même si rien ne l'écrit.
PROVEN_BY_BALANCES = """Date;Libellé;Montant EUR
01/12/2026;Solde initial;500,00
06/12/2026;MARTIN VULCAIN;80,50
07/12/2026;DUPONT TILLEULS;120,00
28/12/2026;Solde final;299,50
"""
# 2 000,00 - 1 650,00 = 350,00, mais « -1.650 » se lit aussi 1,65.
RENT_IN_THOUSANDS = """Date;Libellé;Montant EUR
01/12/2026;Solde initial;2000.00
05/12/2026;PRLV LOYER RESIDENCE DES PINS;-1.650
28/12/2026;Solde final;350.00
"""
# Rien ne dit si les frais sont déjà comptés dans le montant.
WITH_FEES = """Date;Libellé;Montant EUR;Frais
05/12/2026;PRLV LOYER RESIDENCE DES PINS;-600,00;0,00
12/12/2026;RETRAIT GARE CENTRALE;-50,00;1,50
"""
# Une carte sans signe. En octobre, 500,00 - 80,50 - 120,00 = 299,50 : novembre part de là.
CARD_IN_OCTOBER = """Date;Libellé;Montant EUR
06/10/2026;MARTIN VULCAIN;80,50
30/10/2026;DUPONT TILLEULS;120,00
31/10/2026;Solde final;299,50
"""
CARD_IN_NOVEMBER = """Date;Libellé;Montant EUR
04/11/2026;LEROY DU PORT;10,00
28/11/2026;MOREAU DU PORT;20,00
30/11/2026;Solde final;269,50
"""
# Les mêmes opérations, sans puis avec leurs soldes.
WITHOUT_BALANCE = """Date;Libellé;Montant EUR
05/12/2026;PRLV LOYER RESIDENCE DES PINS;-600,00
12/12/2026;CARTE BOULANGERIE DU PORT;-4,10
"""
WITH_BALANCE = """Date;Libellé;Montant EUR;Solde EUR
05/12/2026;PRLV LOYER RESIDENCE DES PINS;-600,00;1400,00
12/12/2026;CARTE BOULANGERIE DU PORT;-4,10;1395,90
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


def _press_amount(desk: Desk, window: HomeWindow, amount: str) -> None:
    """Choisit l'un des montants d'une ligne qui se lit de deux façons."""
    _press(desk, window, amount_text(Decimal(amount), "EUR"))


def _tick(window: HomeWindow, label: str) -> None:
    """Active ou désactive une ligne."""
    switch = named(window, ToggleSwitch, f"Garder {label}")
    QTest.mouseClick(switch, Qt.MouseButton.LeftButton)


def _is_kept(window: HomeWindow, label: str) -> bool:
    return named(window, ToggleSwitch, f"Garder {label}").isChecked()


def _choose_next_account(window: HomeWindow, account: str) -> None:
    """Choisit un compte d'Iris, pour le premier du relevé qui n'en a pas encore."""
    button = next(
        button
        for button in window.findChildren(QPushButton)
        if button.accessibleName() == "Compte"
        and button.text().startswith("Choisir")
        and button.isVisibleTo(window)
    )
    (menu,) = button.findChildren(QMenu)
    next(action for action in menu.actions() if action.text() == account).trigger()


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
        _tick(window, "CARTE MARTIN VULCAIN")
        assert _save_text(window) == "Enregistrer 2 opérations"
        _press(desk, window, "Le 3 avril")
        assert "3 avril 2026" in shown_text(window)
        assert not _is_kept(window, "CARTE MARTIN VULCAIN")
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
        _tick(window, "DUPONT TILLEULS")
        _press(desk, window, "Iris a mal lu ?")
        _press(desk, window, "Lire avec ces colonnes")
        assert not _is_kept(window, "DUPONT TILLEULS")
        pick(window, "Devise", "Euro")
        _press(desk, window, "Enregistrer 2 opérations")
        amounts = sorted(line.amount for line in finance.ledger.operations)
        assert amounts == [Decimal("-80.50"), Decimal("-12.90")]

    def test_reading_the_columns_again_keeps_the_amount_of_each_line(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, RENT_IN_THOUSANDS)
        _press_amount(desk, window, "-1650")
        _press(desk, window, "Iris a mal lu ?")
        _press(desk, window, "Lire avec ces colonnes")
        assert shown_button(window, amount_text(Decimal(-1650), "EUR")).isChecked()
        _press(desk, window, "Enregistrer 1 opération")
        assert [line.amount for line in finance.ledger.operations] == [Decimal(-1650)]

    def test_reading_the_columns_again_keeps_a_line_turned_on(self, desk: Desk) -> None:
        """Elle ressemble à une opération enregistrée, mais la personne dit que c'est une autre."""
        saved = operation(date(2026, 11, 14), "REPARATION VOITURE", "-80.50")
        finance = desk.open(ledger(saved))
        window = _open(finance)
        desk.give(finance, ONE_GARAGE)
        pick(window, "Compte", "Compte courant (EUR)")
        _tick(window, "MARTIN VULCAIN")
        _press(desk, window, "Iris a mal lu ?")
        _press(desk, window, "Lire avec ces colonnes")
        assert _is_kept(window, "MARTIN VULCAIN")
        _press(desk, window, "Enregistrer 1 opération")
        assert len(finance.ledger.operations) == 2

    def test_a_line_turned_off_is_not_asked_again(self, desk: Desk) -> None:
        """Les colonnes ne disent plus son sens, mais la personne n'en veut pas."""
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, NO_SIGNS)
        _press(desk, window, "Iris a mal lu ?")
        pick(window, "Rôle de la colonne : Montant", "Argent sorti (débit)")
        _press(desk, window, "Lire avec ces colonnes")
        _tick(window, "DUPONT TILLEULS")
        _press(desk, window, "Iris a mal lu ?")
        pick(window, "Rôle de la colonne : Montant", "Montant")
        _press(desk, window, "Lire avec ces colonnes")
        assert "2 lignes à vérifier" in shown_text(window)
        _press(desk, window, "Tout cet argent sort")
        assert _save_text(window) == "Enregistrer 2 opérations"

    def test_columns_checked_by_the_person_settle_the_sides(self, desk: Desk) -> None:
        """La colonne dit maintenant que l'argent sort : la réponse d'avant ne compte plus."""
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, NO_SIGNS)
        _press(desk, window, "Tout cet argent entre")
        _press(desk, window, "Iris a mal lu ?")
        pick(window, "Rôle de la colonne : Montant", "Argent sorti (débit)")
        _press(desk, window, "Lire avec ces colonnes")
        pick(window, "Devise", "Euro")
        _press(desk, window, "Enregistrer 3 opérations")
        assert all(line.amount < 0 for line in finance.ledger.operations)

    def test_columns_checked_by_the_person_settle_the_fees(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, WITH_FEES)
        _press_amount(desk, window, "-50")
        _press(desk, window, "Iris a mal lu ?")
        _press(desk, window, "Lire avec ces colonnes")
        assert "à vérifier" not in shown_text(window)
        _press(desk, window, "Enregistrer 2 opérations")
        amounts = [line.amount for line in finance.ledger.operations]
        assert amounts == [Decimal("-600.00"), Decimal("-51.50")]

    def test_another_reading_is_compared_with_what_is_saved(self, desk: Desk) -> None:
        """Lues le 3 avril puis le 4 mars : ce ne sont plus les mêmes opérations."""
        saved = [
            operation(day, label, amount)
            for day, label, amount in (
                (date(2026, 3, 4), "CARTE MARTIN VULCAIN", "-4"),
                (date(2026, 5, 6), "CARTE BOULANGERIE DU PORT", "-15"),
                (date(2026, 7, 8), "PRLV LOYER RESIDENCE DES PINS", "-90"),
            )
        ]
        finance = desk.open(ledger(*saved))
        window = _open(finance)
        desk.give(finance, ASKS_DAYS)
        pick(window, "Compte", "Compte courant (EUR)")
        _press(desk, window, "Le 3 avril")
        assert "3 lignes bien lues" in shown_text(window)
        _press(desk, window, "Le 4 mars")
        assert "Tu as déjà tout ce relevé : rien à ajouter." in shown_text(window)

    def test_a_new_reading_may_find_other_accounts(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, MANY_CARDS)
        assert "3 lignes bien lues" in shown_text(window)
        _press(desk, window, "Iris a mal lu ?")
        pick(window, "Rôle de la colonne : Carte", "Nom ou numéro du compte")
        _press(desk, window, "Lire avec ces colonnes")
        for card in ("Carte bleue", "Carte verte", "Carte rouge"):
            assert f"{card} · 1 ligne bien lue" in shown_text(window)

    def test_other_columns_ask_everything_again(self, desk: Desk) -> None:
        """Le libellé n'est plus le même : une réponse irait à la mauvaise ligne."""
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, NO_SIGNS)
        _press(desk, window, "Tout cet argent sort")
        _press(desk, window, "Iris a mal lu ?")
        pick(window, "Rôle de la colonne : Libellé", "Ne sert pas")
        _press(desk, window, "Lire avec ces colonnes")
        assert "Sans libellé" in shown_text(window)
        assert _save_text(window) == "Enregistrer 0 opérations"

    @pytest.mark.parametrize("detour", ["page", "theme", "language"])
    def test_a_detour_loses_nothing(
        self, desk: Desk, detour: str, request: pytest.FixtureRequest
    ) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, NO_SIGNS)
        type_in(named(window, QLineEdit, "Nom du nouveau compte"), "Carte bleue", is_done=False)
        pick(window, "Devise", "Euro")
        _press(desk, window, "Tout cet argent sort")
        _tick(window, "DUPONT TILLEULS")
        _press(desk, window, "Iris a mal lu ?")
        pick(window, "Rôle de la colonne : Montant", "Argent sorti (débit)")
        if detour == "page":
            window._navigate(SCREEN_HOME)
            window.open_module_settings(FINANCE_TRACKER_KEY)
        elif detour == "theme":
            # Remis en clair à la fin de l'essai : les suivants partagent ce thème.
            request.addfinalizer(lambda: theme_manager.set_theme(DEFAULT_THEME_NAME))
            theme_manager.set_theme("dark")
        else:
            translator.set_language("en")
            translator.set_language("fr")
        assert named(window, QLineEdit, "Nom du nouveau compte").text() == "Carte bleue"
        assert named(window, QPushButton, "Devise").text().startswith("Euro")
        column = named(window, QPushButton, "Rôle de la colonne : Montant")
        assert column.text().startswith("Argent sorti (débit)")
        assert not _is_kept(window, "DUPONT TILLEULS")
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


class TestDestination:
    """Le compte et sa devise, puis ce qui empêche de les enregistrer."""

    def test_two_accounts_of_a_bank_that_never_writes_its_currency(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, IN_EUROS)
        pick(window, "Devise", "Euro")
        _press(desk, window, "Enregistrer 1 opération")
        desk.give(finance, IN_DOLLARS)
        pick(window, "Compte", "Nouveau compte")
        type_in(named(window, QLineEdit, "Nom du nouveau compte"), "Dollars", is_done=False)
        assert named(window, QPushButton, "Devise").text().startswith("Euro")
        pick(window, "Devise", "Dollar américain")
        _press(desk, window, "Enregistrer 1 opération")
        accounts = [(account.name, account.currency) for account in finance.accounts]
        assert accounts == [("Compte courant", "EUR"), ("Dollars", "USD")]

    def test_a_savings_account_where_nothing_moved(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, QUIET_SAVINGS)
        _press(desk, window, "Enregistrer le solde")
        (account,) = finance.accounts
        assert (account.balance, account.balance_day) == (Decimal("812.30"), date(2026, 12, 28))

    def test_a_balance_that_does_not_count_the_last_days(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, LATE_BALANCE)
        assert "Solde au 12 décembre 2026 : 1 395,90" in shown_text(window)
        assert "Solde final" not in shown_text(window)

    def test_two_accounts_of_the_bank_cannot_share_one_of_iris(self, desk: Desk) -> None:
        link = BankLink("session-1", "Banque Imaginaire", "FR", date(2027, 6, 27))
        consents = ConsentManager(SqliteConsentRepository(desk.folder / "accords.db"))
        consents.set_consent(ConsentFeature.BANK_CONNECTION, granted=True)
        desk.access = BankAccess(load_key=lambda: None, consents=consents)
        finance = desk.open(ledger(links=(link,)))
        window = _open(finance)
        coffee = found(TODAY, "CAFE DU PORT", "-2.40")
        parts = [
            StatementPart(name, "EUR", (coffee,), bank_ids=(name,)) for name in ("Bleu", "Vert")
        ]
        finance.review(BankStatement(Layout("", ()), (), tuple(parts), session="session-1"))
        for _part in parts:
            _choose_next_account(window, "Livret (EUR)")
        assert "Deux comptes de ta banque iraient dans « Livret »" in shown_text(window)
        assert not shown_button(window, "Enregistrer 2 opérations").isEnabled()
        pick(window, "Compte", "Compte courant (EUR)")
        _press(desk, window, "Enregistrer 2 opérations")
        assert REFUSED not in shown_text(window) and len(finance.ledger.operations) == 2

    def test_a_file_with_too_many_accounts_saves_only_what_it_shows(self, desk: Desk) -> None:
        """La personne a pris le compte des autres pour le sien."""
        rows = [f"Compte {at};13/11/2026;ACHAT {at};-1,50" for at in range(14)]
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, "\n".join(["Tiers;Date;Libellé;Montant EUR", *rows]))
        _press(desk, window, "Iris a mal lu ?")
        pick(window, "Rôle de la colonne : Tiers", "Nom ou numéro du compte")
        _press(desk, window, "Lire avec ces colonnes")
        said = shown_text(window)
        assert "Ce fichier a 14 comptes : Iris ne montre que les 12 premiers." in said
        _press(desk, window, "Enregistrer 12 opérations")
        assert [account.name for account in finance.accounts] == [
            f"Compte {at}" for at in range(12)
        ]
        assert len(finance.ledger.operations) == 12 and not finance.ledger.refused

    def test_giving_up_a_reading_forgets_the_file(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        path = desk.folder / "releve.csv"
        path.write_text(ONE_GARAGE, encoding="utf-8")
        finance.read_file(path)
        assert "Lecture du relevé…" in shown_text(window)
        # Le clic, puis la réponse du fichier : elle arrive trop tard.
        _press(desk, window, "Annuler")
        assert finance.statement is None and "MARTIN VULCAIN" not in shown_text(window)
        assert "Vois où part ton argent" in shown_text(window)


# ─── Les lignes ───────────────────────────────────────────────────────────────


class TestLines:
    """Répondre pour chaque ligne, puis enregistrer sans chercher le bouton."""

    @pytest.mark.parametrize("size", [(1180, 900), (980, 680)], ids=["ordinaire", "petite"])
    def test_saving_needs_no_scrolling(self, desk: Desk, size: tuple[int, int]) -> None:
        """Soixante achats sans signe : le bouton était presque huit écrans plus bas."""
        skip_without_letters()
        days = [date(2026, 10, 1) + timedelta(days=rank) for rank in range(60)]
        rows = [f"{day:%d/%m/%Y};MARTIN VULCAIN;80,50;EUR" for day in days]
        finance = desk.open(ledger())
        window = _open(finance)
        window.resize(*size)
        window.show()
        desk.give(finance, "\n".join(["Date;Libellé;Montant;Devise", *rows]))
        pick(window, "Compte", "Livret (EUR)")
        _press(desk, window, "Tout cet argent sort")
        QApplication.processEvents()
        save = shown_button(window, "Enregistrer 60 opérations")
        page = scroll_area_of(save)
        assert page is not None and page.verticalScrollBar().value() == 0
        bottom = save.mapTo(page.viewport(), QPoint(0, save.height())).y()
        assert bottom <= page.viewport().height()

    def test_an_amount_corrected_by_the_bank_does_not_replace_the_old_one(self, desk: Desk) -> None:
        saved = operation(date(2026, 11, 13), "MARTIN VULCAIN", "-75.00")
        finance = desk.open(ledger(saved))
        window = _open(finance)
        desk.give(finance, ONE_GARAGE)
        pick(window, "Compte", "Compte courant (EUR)")
        said = shown_text(window)
        assert "Si tu actives celle-ci, elle s'ajoute, et l'ancienne reste." in said
        assert "efface ensuite l'ancienne dans « Opérations »." in said
        assert _save_text(window) == "Enregistrer 0 opérations"
        _tick(window, "MARTIN VULCAIN")
        _press(desk, window, "Enregistrer 1 opération")
        amounts = [line.amount for line in finance.ledger.operations]
        assert amounts == [Decimal("-75.00"), Decimal("-80.50")]


class TestBalance:
    """Ce que les soldes du relevé prouvent, et ce qu'ils apprennent à Iris."""

    def test_the_sides_given_by_the_person_make_it_right(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, CARD_WITH_BALANCES)
        assert "Le compte est bon ?\nImpossible à dire" in shown_text(window)
        _press(desk, window, "Tout cet argent sort")
        _press(desk, window, "L'argent entre")
        assert "Le compte est bon ?\nOui\nSolde final : 500,00 €" in shown_text(window)

    def test_the_balances_give_the_sides_without_any_question(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, PROVEN_BY_BALANCES)
        said = shown_text(window)
        assert "Le compte est bon ?\nOui\nSolde final : 299,50 €" in said
        assert "à vérifier" not in said and "Tout cet argent sort" not in said
        _press(desk, window, "Enregistrer 2 opérations")
        amounts = [operation.amount for operation in finance.ledger.operations]
        assert sorted(amounts) == [Decimal("-120.00"), Decimal("-80.50")]

    def test_the_amount_given_by_the_person_makes_it_right(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, RENT_IN_THOUSANDS)
        assert "Le compte est bon ?\nImpossible à dire" in shown_text(window)
        _press_amount(desk, window, "-1.65")
        assert "Il manque\n1 648,35 €" in shown_text(window)
        _press_amount(desk, window, "-1650")
        assert "Le compte est bon ?\nOui\nSolde final : 350,00 €" in shown_text(window)
        _press(desk, window, "Enregistrer 1 opération")
        # Le même relevé, donné à nouveau : il ne la compte pas deux fois.
        desk.give(finance, RENT_IN_THOUSANDS)
        said = shown_text(window)
        assert "Tu as déjà tout ce relevé : rien à ajouter." in said
        assert ANSWERS_FIRST not in said
        assert [line.amount for line in finance.ledger.operations] == [Decimal(-1650)]

    @pytest.mark.parametrize("amount", ["-51.50", "-50"])
    def test_fees_perhaps_already_counted_are_asked_once(self, desk: Desk, amount: str) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, WITH_FEES)
        assert finance_words.DOUBT_TEXTS["fees"] in shown_text(window)
        _press_amount(desk, window, amount)
        _press(desk, window, "Enregistrer 2 opérations")
        desk.give(finance, WITH_FEES)
        assert "Tu as déjà tout ce relevé : rien à ajouter." in shown_text(window)
        amounts = [line.amount for line in finance.ledger.operations]
        assert amounts == [Decimal("-600.00"), Decimal(amount)]

    def test_the_next_statement_starts_where_the_answers_lead(self, desk: Desk) -> None:
        """Le solde de départ se déduit des opérations, donc du sens que la personne leur donne."""
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, CARD_IN_OCTOBER)
        _press(desk, window, "Tout cet argent sort")
        _press(desk, window, "Enregistrer 2 opérations")
        desk.give(finance, CARD_IN_NOVEMBER)
        pick(window, "Compte", "Compte courant (EUR)")
        _press(desk, window, "Tout cet argent sort")
        _press(desk, window, "Enregistrer 2 opérations")
        # Il part de 299,50 €, là où octobre finit : aucun relevé ne manque.
        assert not finance.report(date(2026, 11, 1)).missing

    def test_the_same_statement_twice_has_nothing_to_add(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, WITH_BALANCE)
        _press(desk, window, "Enregistrer 2 opérations")
        desk.give(finance, WITH_BALANCE)
        assert "Tu as déjà tout ce relevé : rien à ajouter." in shown_text(window)
        _press(desk, window, "Fermer")
        assert finance.statement is None and "Vérifie ce qu'Iris a lu" not in shown_text(window)

    def test_a_statement_without_signs_asks_nothing_twice(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, CARD_WITH_BALANCES)
        _press(desk, window, "Tout cet argent sort")
        _press(desk, window, "L'argent entre")
        _press(desk, window, "Enregistrer 2 opérations")
        desk.give(finance, CARD_WITH_BALANCES)
        said = shown_text(window)
        assert "Tu as déjà tout ce relevé : rien à ajouter." in said
        assert "à vérifier" not in said and ANSWERS_FIRST not in said

    def test_a_balance_missing_until_then_can_be_added_alone(self, desk: Desk) -> None:
        finance = desk.open()
        window = _open(finance)
        desk.give(finance, WITHOUT_BALANCE)
        _press(desk, window, "Enregistrer 2 opérations")
        assert finance.accounts[0].balance is None
        desk.give(finance, WITH_BALANCE)
        _press(desk, window, "Enregistrer le solde")
        (account,) = finance.accounts
        assert (account.balance, account.balance_day) == (Decimal("1395.90"), date(2026, 12, 12))
        assert len(finance.ledger.operations) == 2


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
        _tick(window, "MARTIN VULCAIN")
        _tick(window, "MARTIN VULCAIN")
        assert _save_text(window) == "Enregistrer 1 opération"
        pick(window, "Compte", "Compte courant (EUR)")
        assert finance_words.KNOWN_TEXTS["maybe"] in shown_text(window)
        assert not _is_kept(window, "MARTIN VULCAIN")
        assert _save_text(window) == "Enregistrer 0 opérations"

    def test_a_line_turned_off_stays_off(self, desk: Desk) -> None:
        """Même après un détour par le compte où elle est peut-être déjà."""
        saved = operation(date(2026, 11, 14), "REPARATION VOITURE", "-80.50")
        finance = desk.open(ledger(saved))
        window = _open(finance)
        desk.give(finance, ONE_GARAGE)
        _tick(window, "MARTIN VULCAIN")
        for account in ("Livret (EUR)", "Compte courant (EUR)", "Livret (EUR)"):
            pick(window, "Compte", account)
            assert not _is_kept(window, "MARTIN VULCAIN")
            assert "à vérifier" not in shown_text(window)

    @pytest.mark.parametrize("is_account_first", [True, False], ids=["compte", "sens"])
    def test_one_answer_for_all_never_adds_a_possible_copy(
        self, desk: Desk, is_account_first: bool
    ) -> None:
        saved = operation(date(2026, 11, 14), "REPARATION VOITURE", "-80.50")
        finance = desk.open(ledger(saved))
        window = _open(finance)
        desk.give(finance, NO_SIGNS)
        if is_account_first:
            pick(window, "Compte", "Compte courant (EUR)")
            _press(desk, window, "Tout cet argent sort")
        else:
            _press(desk, window, "Tout cet argent sort")
            pick(window, "Compte", "Compte courant (EUR)")
        assert not _is_kept(window, "MARTIN VULCAIN")
        assert _save_text(window) == "Enregistrer 2 opérations"

    def test_the_account_can_be_chosen_after_the_answers(self, desk: Desk) -> None:
        finance = desk.open(ledger())
        window = _open(finance)
        desk.give(finance, NO_SIGNS)
        _press(desk, window, "Tout cet argent sort")
        for account in ("Livret (EUR)", "Compte courant (EUR)"):
            pick(window, "Compte", account)
            assert _save_text(window) == "Enregistrer 3 opérations"
