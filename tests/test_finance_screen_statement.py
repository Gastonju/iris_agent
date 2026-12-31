"""Écran du Finance Tracker : un relevé se vérifie en entier avant d'être enregistré."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

from modules.finance_tracker.entities.bank_statement import (
    BalanceCheck,
    BankStatement,
    Column,
    ColumnRole,
    FoundOperation,
    LineDoubt,
)
from shared.bookkeeping import PartChoice
from shared.i18n.finance_texts import FINANCE_TEXTS
from shared.launcher import finance_draft, finance_import, finance_words
from shared.launcher.finance_draft import MOST_ACCOUNTS
from shared.launcher.finance_page import ROWS_SHOWN
from shared.launcher.finance_screen import FinanceScreen
from shared.launcher.finance_words import DOUBT_TEXTS, TABS, amount_text
from shared.launcher.holdings_form import REFUSED
from shared.launcher.widgets import ToggleSwitch
from shared.ui_theme.theme import theme_manager
from tests._finance import MAIN, SAVINGS
from tests._finance_screen import (
    COLUMNS,
    DOLLARS,
    FakeFinance,
    button_texts,
    found,
    named,
    open_screen,
    part,
    statement,
    two_months,
    type_in,
)
from tests._portfolio import pick, shown_button, shown_text, told_text

BAKERY = found(date(2026, 12, 3), "BOULANGERIE", "-3.20")
CINEMA = found(date(2026, 12, 4), "CINEMA", "-9.00")
REFUND = found(date(2026, 12, 5), "REMBOURSEMENT", "42.10")
# « -1.650 », au milieu de montants écrits avec un point avant leurs centimes.
RENT = replace(
    found(date(2026, 12, 6), "LOYER", "-1.650", LineDoubt.TWO_READINGS), other=Decimal("-1650")
)
THREE = part(BAKERY, CINEMA, REFUND)
KEPT = {0: Decimal("-3.20"), 1: Decimal("-9.00"), 2: Decimal("42.10")}
READ_AGAIN = "Lire avec ces colonnes"


@pytest.fixture(autouse=True)
def _application(qt_app: QApplication) -> None:
    del qt_app


def _review(read: BankStatement, finance: FakeFinance | None = None) -> FinanceScreen:
    """L'écran, avec ce relevé à vérifier. Sans module donné, il va dans le compte courant."""
    if finance is None:
        finance = two_months()
        finance.usual[0] = "main"
    screen = open_screen(finance)
    finance.show_statement(read)
    return screen


def _asked(screen: FinanceScreen) -> list[tuple[object, ...]]:
    finance = screen._finance
    assert isinstance(finance, FakeFinance)
    return finance.asked


def _press(screen: FinanceScreen, text: str) -> None:
    QTest.mouseClick(shown_button(screen, text), Qt.MouseButton.LeftButton)


def _press_amount(screen: FinanceScreen, amount: str) -> None:
    """Choisit l'un des montants d'une ligne qui se lit de deux façons."""
    _press(screen, amount_text(Decimal(amount), "EUR"))


def _tick(screen: FinanceScreen, label: str) -> None:
    """Active ou désactive une ligne."""
    switch = named(screen, ToggleSwitch, f"Garder {label}")
    QTest.mouseClick(switch, Qt.MouseButton.LeftButton)


def _switches(screen: FinanceScreen) -> list[str]:
    """Le nom de chaque ligne qui peut être activée ou désactivée."""
    return [
        switch.accessibleName().removeprefix("Garder ")
        for switch in screen.findChildren(ToggleSwitch)
        if switch.isVisibleTo(screen) and switch.accessibleName().startswith("Garder ")
    ]


def _save_button(screen: FinanceScreen) -> QPushButton:
    return next(
        button
        for button in screen.findChildren(QPushButton)
        if button.text().startswith("Enregistrer ") and button.isVisibleTo(screen)
    )


def _saved(screen: FinanceScreen) -> tuple[PartChoice, ...]:
    """Enregistre, et rend ce que l'écran a demandé au module."""
    QTest.mouseClick(_save_button(screen), Qt.MouseButton.LeftButton)
    name, choices = _asked(screen)[-1]
    assert name == "save_statement" and isinstance(choices, tuple)
    return choices


# ─── Où l'enregistrer ─────────────────────────────────────────────────────────


class TestDestination:
    """Le compte où va le relevé : proposé s'il est prouvé, demandé sinon."""

    def test_the_first_statement_makes_the_first_account(self) -> None:
        screen = _review(statement(THREE), FakeFinance(accounts=(), state="empty"))
        said = shown_text(screen)
        assert "Vérifie ce qu'Iris a lu" in said and "Rien n'est encore enregistré." in said
        assert not set(button_texts(screen)) & {*TABS, "Importer un relevé"}
        assert named(screen, QLineEdit, "Nom du nouveau compte").text() == "Compte courant"
        assert _saved(screen) == (PartChoice("", "Compte courant", "EUR", KEPT),)
        said = shown_text(screen)
        assert "3 opérations ajoutées" in said and "Vérifie ce qu'Iris a lu" not in said
        assert "Retirer" in button_texts(screen)

    def test_the_usual_account_is_proposed(self) -> None:
        screen = _review(statement(THREE))
        assert named(screen, QPushButton, "Compte").text().startswith("Compte courant (EUR)")
        assert _saved(screen) == (PartChoice("main", "Compte courant", "EUR", KEPT),)

    @pytest.mark.parametrize("usual", ["", "effacé"])
    def test_nothing_is_chosen_without_proof(self, usual: str) -> None:
        finance = two_months()
        finance.usual[0] = usual
        screen = _review(statement(THREE), finance)
        assert named(screen, QPushButton, "Compte").text().startswith("Choisir")
        assert finance_draft.NO_ACCOUNT in shown_text(screen)
        assert not _save_button(screen).isEnabled()
        QTest.mouseClick(_save_button(screen), Qt.MouseButton.LeftButton)
        assert finance.asked == []
        pick(screen, "Compte", "Livret (EUR)")
        assert finance_draft.NO_ACCOUNT not in shown_text(screen)
        assert _saved(screen) == (PartChoice("savings", "Livret", "EUR", KEPT),)

    def test_only_accounts_in_the_same_currency_are_offered(self) -> None:
        finance = two_months(accounts=(MAIN, DOLLARS))
        read = statement(part(BAKERY, currency="USD"))
        screen = _review(read, finance)
        with pytest.raises(StopIteration):
            pick(screen, "Compte", "Compte courant (EUR)")
        pick(screen, "Compte", "Compte en dollars (USD)")
        assert "BOULANGERIE\n3 décembre 2026\n−3,20 $" in shown_text(screen)
        assert _saved(screen)[0].account == "dollars"

    def test_an_ampersand_in_an_account_name_is_shown(self) -> None:
        finance = two_months(accounts=(replace(MAIN, name="Toi & moi"),))
        finance.usual[0] = "main"
        screen = _review(statement(THREE), finance)
        # Seul, il serait caché : Qt en fait un raccourci clavier.
        assert named(screen, QPushButton, "Compte").text().startswith("Toi && moi (EUR)")
        assert _saved(screen) == (PartChoice("main", "Toi & moi", "EUR", KEPT),)

    def test_a_new_account_next_to_the_others(self) -> None:
        screen = _review(statement(part(BAKERY, name="Joint")), two_months())
        pick(screen, "Compte", "Nouveau compte")
        field = named(screen, QLineEdit, "Nom du nouveau compte")
        assert field.text() == "Joint"
        # Le second est un caractère invisible, copié d'une page Internet.
        for empty in ("   ", "\u200b"):
            type_in(field, empty, is_done=False)
            assert finance_draft.NO_NAME in shown_text(screen)
            assert not _save_button(screen).isEnabled()
        type_in(field, " Compte\u200b joint ", is_done=False)
        # Le champ n'est pas refait à chaque lettre : la personne y tape encore.
        assert named(screen, QLineEdit, "Nom du nouveau compte") is field
        assert _saved(screen) == (PartChoice("", "Compte joint", "EUR", {0: Decimal("-3.20")}),)

    def test_an_unknown_currency_is_asked_and_never_supposed(self) -> None:
        finance = FakeFinance(accounts=(), state="empty")
        screen = _review(statement(part(BAKERY, currency=None)), finance)
        said = shown_text(screen)
        assert finance_draft.NO_CURRENCY in said and "€" not in said
        assert not _save_button(screen).isEnabled()
        pick(screen, "Devise", "Franc suisse")
        assert _saved(screen) == (PartChoice("", "Compte courant", "CHF", {0: Decimal("-3.20")}),)

    @pytest.mark.parametrize(
        ("kept", "shown"), [("EUR", "Euro"), ("THB", "THB")], ids=["courante", "rare"]
    )
    def test_the_currency_of_the_last_time_is_proposed_and_can_change(
        self, kept: str, shown: str
    ) -> None:
        """Deux banques ont parfois les mêmes intitulés : elle n'est pas écrite dans celui-ci."""
        finance = FakeFinance(accounts=(), state="empty")
        read = statement(part(BAKERY, currency=None))
        screen = _review(replace(read, layout=replace(read.layout, currency=kept)), finance)
        assert named(screen, QPushButton, "Devise").text().startswith(shown)
        assert _save_button(screen).isEnabled()
        pick(screen, "Devise", "Dollar américain")
        assert "−3,20 $" in shown_text(screen)
        assert _saved(screen) == (PartChoice("", "Compte courant", "USD", {0: Decimal("-3.20")}),)

    def test_the_currency_of_the_last_time_does_not_show_before_the_account_is_chosen(self) -> None:
        finance = two_months(accounts=(MAIN, DOLLARS))
        read = statement(part(BAKERY, currency=None))
        screen = _review(replace(read, layout=replace(read.layout, currency="EUR")), finance)
        assert "−3,20" in shown_text(screen) and "€" not in shown_text(screen)
        pick(screen, "Compte", "Compte en dollars (USD)")
        assert "−3,20 $" in shown_text(screen)

    def test_an_account_already_known_gives_its_currency(self) -> None:
        screen = _review(statement(part(BAKERY, currency=None)))
        assert "−3,20 €" in shown_text(screen)
        assert _saved(screen)[0].currency == "EUR"

    def test_each_account_of_the_statement_has_its_answer(self) -> None:
        finance = two_months(accounts=(MAIN, DOLLARS))
        finance.usual[1] = "dollars"
        read = statement(part(BAKERY, name="Courant"), part(REFUND, name="Dollars", currency="USD"))
        screen = _review(read, finance)
        said = shown_text(screen)
        assert "Compte écrit dans le relevé : Courant" in said
        assert "Courant · 1 ligne bien lue" in said and "Dollars · 1 ligne bien lue" in said
        assert not _save_button(screen).isEnabled()
        pick(screen, "Compte", "Compte courant (EUR)")
        assert _saved(screen) == (
            PartChoice("main", "Compte courant", "EUR", {0: Decimal("-3.20")}),
            PartChoice("dollars", "Compte en dollars", "USD", {0: Decimal("42.10")}),
        )

    def test_two_currencies_without_a_name_make_two_accounts(self) -> None:
        read = statement(part(BAKERY), part(REFUND, currency="USD"))
        choices = _saved(_review(read, FakeFinance(accounts=(), state="empty")))
        assert [choice.name for choice in choices] == ["Compte courant EUR", "Compte courant USD"]

    @pytest.mark.parametrize(
        ("count", "text"),
        [
            (13, "1 compte ne sera donc pas enregistré."),
            (40, "28 comptes ne seront donc pas enregistrés."),
        ],
    )
    def test_a_file_with_too_many_accounts_shows_the_first_ones(
        self, count: int, text: str
    ) -> None:
        """C'est sans doute une colonne mal choisie, et tout montrer figerait la fenêtre."""
        parts = [part(replace(BAKERY, label=f"ACHAT {at}"), name=f"C{at}") for at in range(count)]
        screen = _review(statement(*parts), FakeFinance(accounts=(), state="empty"))
        said = shown_text(screen)
        title = f"Ce fichier a {count} comptes : Iris ne montre que les {MOST_ACCOUNTS} premiers."
        assert said.index(title) < said.index(text) < said.index("Où enregistrer ces opérations ?")
        assert "ACHAT 11" in said and "ACHAT 12" not in said
        choices = _saved(screen)
        # Le module attend une réponse pour chacun, même s'il n'est pas montré.
        assert [choice.name for choice in choices[:12]] == [f"C{at}" for at in range(12)]
        assert choices[12:] == (PartChoice("", "", "", {}),) * (count - 12)

    def test_every_account_is_shown_when_there_are_few(self) -> None:
        parts = [part(BAKERY, name=f"C{at}") for at in range(MOST_ACCOUNTS)]
        said = shown_text(_review(statement(*parts)))
        assert said.count("Où enregistrer ces opérations ?") == MOST_ACCOUNTS
        assert "Iris ne montre que" not in said

    def test_every_account_of_a_connected_bank_is_shown(self) -> None:
        """Le module ne propose plus jamais celui d'une banque qui est resté sans réponse."""
        parts = [part(BAKERY, name=f"C{at}", bank_ids=(f"id-{at}",)) for at in range(20)]
        said = shown_text(_review(statement(*parts)))
        assert said.count("Où enregistrer ces opérations ?") == 20
        assert "Iris ne montre que" not in said


# ─── Les totaux ───────────────────────────────────────────────────────────────


class TestTotals:
    """De quoi comparer avec le relevé de la banque, sans rien laisser de côté en silence."""

    def test_what_the_statement_holds(self) -> None:
        said = shown_text(_review(statement(THREE)))
        for text in (
            "Opérations\n3\ndu 3 décembre 2026 au 5 décembre 2026",
            "Argent entré\n+42,10 €",
            "Argent sorti\n−12,20 €",
        ):
            assert text in said, text

    def test_a_single_day_is_not_written_twice(self) -> None:
        said = shown_text(_review(statement(part(BAKERY, replace(CINEMA, day=BAKERY.day)))))
        assert "Opérations\n2\nle 3 décembre 2026" in said

    def test_a_right_balance(self) -> None:
        read = part(BAKERY, check=BalanceCheck.RIGHT, closing=Decimal("1250.40"))
        screen = _review(statement(read))
        assert "Le compte est bon ?\nOui\nSolde final : 1 250,40 €" in shown_text(screen)
        assert finance_words.CHECK_TEXTS["right"] in told_text(screen)

    def test_a_wrong_balance_says_by_how_much(self) -> None:
        read = part(
            BAKERY, check=BalanceCheck.WRONG, gap=Decimal("-12.30"), closing=Decimal("90.00")
        )
        screen = _review(statement(read))
        said = shown_text(screen)
        assert "Il manque\n12,30 €\nSolde final : 90,00 €" in said
        assert finance_words.CHECK_TEXTS["wrong"] in said
        (gap,) = (label for label in screen.findChildren(QLabel) if "12,30" in label.text())
        assert theme_manager.current.amber_dark in gap.styleSheet()

    def test_a_balance_nobody_can_check_is_not_called_right(self) -> None:
        said = shown_text(_review(statement(THREE)))
        assert "Le compte est bon ?\nImpossible à dire" in said and "Oui" not in said
        assert finance_words.CHECK_TEXTS["impossible"] in said

    def test_the_balance_is_checked_again_with_the_sides_given_by_the_person(self) -> None:
        """500,00 - 80,50 - 120,00 = 299,50. Le module a compté ces achats comme reçus."""
        lines = [
            found(date(2026, 12, 6), "GARAGE", "80.50", LineDoubt.NO_SIGN),
            found(date(2026, 12, 7), "HOTEL", "120.00", LineDoubt.NO_SIGN),
        ]
        read = part(
            *lines,
            check=BalanceCheck.WRONG,
            gap=Decimal("401.00"),
            opening=Decimal("500.00"),
            closing=Decimal("299.50"),
        )
        screen = _review(statement(read))
        _press(screen, "L'argent sort")
        said = shown_text(screen)
        assert "Le compte est bon ?\nImpossible à dire" in said and "Il manque" not in said
        assert finance_import.ANSWERS_FIRST in said
        assert finance_words.CHECK_TEXTS["impossible"] not in said
        _press(screen, "Tout cet argent sort")
        said = shown_text(screen)
        assert "Le compte est bon ?\nOui\nSolde final : 299,50 €" in said
        assert finance_import.ANSWERS_FIRST not in said
        _press(screen, "L'argent entre")
        assert "Il manque\n161,00 €" in shown_text(screen)

    def test_the_balance_is_checked_again_with_the_amount_given_by_the_person(self) -> None:
        """2 000,00 - 1 650,00 = 350,00. Le module a compté 1,65."""
        read = part(
            RENT,
            check=BalanceCheck.WRONG,
            gap=Decimal("1648.35"),
            opening=Decimal("2000.00"),
            closing=Decimal("350.00"),
        )
        screen = _review(statement(read))
        said = shown_text(screen)
        assert "Le compte est bon ?\nImpossible à dire" in said and "Il manque" not in said
        assert finance_import.ANSWERS_FIRST in said
        _press_amount(screen, "-1.65")
        said = shown_text(screen)
        assert "Il manque\n1 648,35 €" in said and finance_import.ANSWERS_FIRST not in said
        _press_amount(screen, "-1650")
        assert "Le compte est bon ?\nOui\nSolde final : 350,00 €" in shown_text(screen)

    def test_a_right_balance_stays_right_until_the_person_chooses_the_other_amount(self) -> None:
        read = part(
            BAKERY,
            RENT,
            check=BalanceCheck.RIGHT,
            opening=Decimal("2000.00"),
            closing=Decimal("1995.15"),
        )
        screen = _review(statement(read))
        assert "Le compte est bon ?\nOui" in shown_text(screen)
        _press_amount(screen, "-1650")
        assert "Il manque\n1 648,35 €" in shown_text(screen)
        _press_amount(screen, "-1.65")
        assert "Le compte est bon ?\nOui" in shown_text(screen)

    @pytest.mark.parametrize(
        ("check", "gap", "before"),
        [
            (BalanceCheck.WRONG, Decimal("1648.35"), "Il manque\n1 648,35 €"),
            (BalanceCheck.RIGHT, None, "Le compte est bon ?\nOui"),
        ],
        ids=["faux", "juste"],
    )
    def test_another_amount_leaves_a_balance_written_on_each_line_unknown(
        self, check: BalanceCheck, gap: Decimal | None, before: str
    ) -> None:
        """Sans solde de départ écrit à part, ce contrôle ne peut pas être refait."""
        read = part(BAKERY, RENT, check=check, gap=gap, closing=Decimal("350.00"))
        screen = _review(statement(read))
        assert before in shown_text(screen)
        _press_amount(screen, "-1.65")
        assert before in shown_text(screen)
        _press_amount(screen, "-1650")
        said = shown_text(screen)
        assert "Le compte est bon ?\nImpossible à dire" in said
        for text in (finance_import.ANSWERS_FIRST, finance_words.CHECK_TEXTS["impossible"]):
            assert text not in said, text

    @pytest.mark.parametrize(
        ("changes", "answer"),
        [
            ({"opening": None}, "Il manque\n401,00 €"),
            ({"opening": Decimal("500.00"), "uncounted": Decimal("9.00")}, "Impossible à dire"),
        ],
        ids=["solde de chaque ligne", "pas tout compté"],
    )
    def test_a_balance_that_cannot_be_checked_again_stays_as_it_was_read(
        self, changes: dict[str, object], answer: str
    ) -> None:
        card = found(date(2026, 12, 6), "GARAGE", "80.50", LineDoubt.NO_SIGN)
        read = part(
            BAKERY,
            card,
            check=BalanceCheck.WRONG,
            gap=Decimal("401.00"),
            closing=Decimal("299.50"),
            **changes,
        )
        screen = _review(statement(read))
        _press(screen, "L'argent sort")
        said = shown_text(screen)
        assert answer in said and finance_import.ANSWERS_FIRST not in said

    @pytest.mark.parametrize(
        ("changes", "text"),
        [
            ({"closing_day": date(2026, 12, 5)}, "Solde final : 90,00 €"),
            ({"closing_day": date(2026, 12, 28)}, "Solde final : 90,00 €"),
            ({}, "Solde final : 90,00 €"),
            ({"closing_day": date(2026, 12, 4)}, "Solde au 4 décembre 2026 : 90,00 €"),
            (
                {"closing_day": date(2026, 12, 5), "uncounted": Decimal("-9.00")},
                "Solde au 5 décembre 2026 : 90,00 €",
            ),
        ],
        ids=["dernier jour", "plus tard", "jour inconnu", "plus ancien", "pas tout compté"],
    )
    def test_a_balance_says_its_day_unless_it_is_the_last(
        self, changes: dict[str, object], text: str
    ) -> None:
        read = part(BAKERY, CINEMA, REFUND, closing=Decimal("90.00"), **changes)
        assert text in shown_text(_review(statement(read))).splitlines()

    @pytest.mark.parametrize(
        ("day", "title"),
        [(date(2026, 12, 5), "Solde"), (date(2026, 12, 4), "Solde au 4 décembre 2026")],
        ids=["dernier jour", "plus ancien"],
    )
    def test_the_balance_given_by_a_bank_says_its_day_too(self, day: date, title: str) -> None:
        given = part(REFUND, bank_ids=("a1",), closing=Decimal("90.00"), closing_day=day)
        assert f"{title}\n90,00 €" in shown_text(_review(statement(given)))

    def test_a_balance_that_misses_lines_and_has_no_day_is_not_called_final(self) -> None:
        read = part(BAKERY, closing=Decimal("90.00"), uncounted=Decimal("-3.20"))
        assert "90,00 €" not in shown_text(_review(statement(read)))

    def test_what_is_left_out_is_counted(self) -> None:
        finance = two_months()
        finance.usual[0] = "main"
        finance.known[0, "main"] = ("saved", "new", "new")
        screen = _review(statement(part(BAKERY, CINEMA, REFUND, skipped=2)), finance)
        said = shown_text(screen)
        assert "1 opération déjà enregistrée, laissée de côté." in said
        assert "2 opérations en attente ou annulées, laissées de côté." in said
        assert "BOULANGERIE" not in said
        assert _saved(screen)[0].kept == {1: Decimal("-9.00"), 2: Decimal("42.10")}

    def test_another_account_is_compared_again(self) -> None:
        finance = two_months()
        finance.known[0, "main"] = ("saved", "saved", "saved")
        screen = _review(statement(THREE), finance)
        pick(screen, "Compte", "Compte courant (EUR)")
        assert finance_import.ALREADY_SAVED in shown_text(screen)
        pick(screen, "Compte", "Livret (EUR)")
        assert finance_import.ALREADY_SAVED not in shown_text(screen)
        assert _saved(screen)[0].kept == KEPT


# ─── Les lignes ───────────────────────────────────────────────────────────────


class TestLines:
    """Celles à vérifier d'abord, avec leur raison. Rien de douteux n'est gardé d'avance."""

    def test_the_lines_read_well_are_kept_unless_the_person_says_no(self) -> None:
        screen = _review(statement(THREE))
        said = shown_text(screen)
        assert "3 lignes bien lues" in said
        assert "Elles seront enregistrées. Désactive celles dont tu ne veux pas." in said
        _tick(screen, "CINEMA")
        assert _save_button(screen).text() == "Enregistrer 2 opérations"
        _tick(screen, "REMBOURSEMENT")
        _tick(screen, "REMBOURSEMENT")
        assert _saved(screen)[0].kept == {0: Decimal("-3.20"), 2: Decimal("42.10")}

    def test_nothing_kept_means_nothing_to_save(self) -> None:
        screen = _review(statement(part(BAKERY)))
        said = shown_text(screen)
        assert "Elle sera enregistrée. Désactive-la si tu n'en veux pas." in said
        _tick(screen, "BOULANGERIE")
        assert finance_import.NOTHING_KEPT in shown_text(screen)
        assert not _save_button(screen).isEnabled()

    @pytest.mark.parametrize("doubt", [LineDoubt.TOO_WIDE, LineDoubt.LATER, LineDoubt.BALANCE])
    def test_a_doubtful_line_waits_for_the_person(self, doubt: LineDoubt) -> None:
        doubtful = found(date(2026, 12, 6), "GARAGE", "-1234.00", doubt)
        screen = _review(statement(part(BAKERY, doubtful)))
        said = shown_text(screen)
        assert said.index("1 ligne à vérifier") < said.index("1 ligne bien lue")
        assert f"GARAGE\n6 décembre 2026\n−1 234,00 €\n{DOUBT_TEXTS[doubt]}" in said
        assert "Compare avec ton relevé, et active-la si elle est juste." in said
        assert "1 ligne à vérifier est sans réponse : elle ne sera pas enregistrée." in said
        assert _save_button(screen).text() == "Enregistrer 1 opération"
        _tick(screen, "GARAGE")
        said = shown_text(screen)
        # La raison reste : la personne peut encore changer d'avis.
        assert "1 ligne vérifiée" in said and DOUBT_TEXTS[doubt] in said
        assert "à vérifier" not in said and "sans réponse" not in said
        assert _saved(screen)[0].kept == {0: Decimal("-3.20"), 1: Decimal("-1234.00")}

    def test_only_the_lines_without_an_answer_are_left_to_check(self) -> None:
        lines = [
            found(date(2026, 12, 6), name, "80.50", LineDoubt.NO_SIGN)
            for name in ("GARAGE", "HOTEL", "LIBRAIRIE")
        ]
        later = found(date(2027, 1, 2), "PLUS TARD", "-5.00", LineDoubt.LATER)
        screen = _review(statement(part(*lines, later)))
        said = shown_text(screen)
        assert "4 lignes à vérifier" in said.splitlines()
        assert "4 lignes à vérifier sont sans réponse : elles ne seront pas enregistrées." in said
        _press(screen, "L'argent sort")
        said = shown_text(screen)
        assert "3 lignes à vérifier" in said.splitlines() and "3 lignes à vérifier sont" in said
        assert said.count(DOUBT_TEXTS["no_sign"]) == 2
        _press(screen, "Tout cet argent sort")
        said = shown_text(screen)
        assert "1 ligne à vérifier" in said.splitlines() and "1 ligne à vérifier est" in said
        assert DOUBT_TEXTS["no_sign"] not in said
        # Activée puis désactivée : c'est aussi une réponse.
        _tick(screen, "PLUS TARD")
        _tick(screen, "PLUS TARD")
        said = shown_text(screen)
        assert "4 lignes vérifiées" in said and "à vérifier" not in said
        assert "sans réponse" not in said
        # Les réponses se voient encore, et peuvent changer.
        assert button_texts(screen).count("L'argent sort") == len(lines)
        assert _save_button(screen).text() == "Enregistrer 3 opérations"

    def test_one_click_keeps_every_line_that_only_waits_for_that(self) -> None:
        """Un solde, un jour à venir ou une copie se regardent un par un."""
        day = date(2026, 12, 6)
        lines = [
            found(day, "GARAGE", "-80.50", LineDoubt.STATUS),
            found(day, "HOTEL", "-120.00", LineDoubt.TOO_WIDE),
            found(day, "LIBRAIRIE", "12.00", LineDoubt.NO_SIGN),
            found(day, "SOLDE", "1250.40", LineDoubt.BALANCE),
            found(date(2027, 1, 2), "PLUS TARD", "-5.00", LineDoubt.LATER),
        ]
        screen = _review(statement(part(BAKERY, *lines)))
        # Avant celui qui les laisserait de côté.
        texts = button_texts(screen)
        assert texts.index("Garder ces 2 lignes") < texts.index("Enregistrer 1 opération")
        assert "2 d'entre elles n'attendent que ton oui." in shown_text(screen)
        _press(screen, "Garder ces 2 lignes")
        said = shown_text(screen)
        assert "3 lignes à vérifier" in said.splitlines() and "Garder ces" not in said
        # Ce qui attend encore une réponse vient en premier.
        assert said.index("PLUS TARD") < said.index("GARAGE") < said.index("HOTEL")
        assert _save_button(screen).text() == "Enregistrer 3 opérations"
        _tick(screen, "HOTEL")
        assert _saved(screen)[0].kept == {0: Decimal("-3.20"), 1: Decimal("-80.50")}

    def test_a_side_read_in_the_words_only_waits_for_a_yes(self) -> None:
        """Le sens compris se voit, et la personne peut dire l'inverse."""
        day = date(2026, 12, 6)
        lines = [
            found(day, "SALAIRE", "1850.00", LineDoubt.ONLY_WORDS),
            found(day, "RETRAIT", "-60.00", LineDoubt.ONLY_WORDS),
        ]
        screen = _review(statement(part(BAKERY, *lines)))
        said = shown_text(screen)
        assert said.count(DOUBT_TEXTS["only_words"]) == 2 and "Tout cet argent" not in said
        _press(screen, "Garder ces 2 lignes")
        assert _saved(screen)[0].kept[2] == Decimal("-60.00")

    def test_lines_left_out_the_last_time_come_back_together(self) -> None:
        day, finance = date(2026, 12, 6), two_months()
        lines = [found(day, name, "-80.50", LineDoubt.STATUS) for name in ("GARAGE", "HOTEL")]
        finance.usual[0] = "main"
        finance.known[0, "main"] = ("new", "refused", "refused")
        screen = _review(statement(part(BAKERY, *lines)), finance)
        _press(screen, "Reprendre ces 2 lignes")
        assert "Reprendre ces" not in shown_text(screen)
        assert len(_saved(screen)[0].kept) == 3

    def test_a_statement_read_without_any_question_says_so(self) -> None:
        right = part(BAKERY, check="right", opening=Decimal("10.00"), closing=Decimal("6.80"))
        assert "Tout est lu, et le compte est bon." in shown_text(_review(statement(right)))
        line = found(date(2026, 12, 6), "GARAGE", "-80.50", LineDoubt.STATUS)
        doubtful = part(BAKERY, line, check="right")
        assert "Vérifie ce qu'Iris a lu" in shown_text(_review(statement(doubtful)))

    def test_a_single_line_has_no_button_for_all(self) -> None:
        line = found(date(2026, 12, 6), "GARAGE", "-80.50", LineDoubt.STATUS)
        said = shown_text(_review(statement(part(BAKERY, line))))
        assert "1 ligne à vérifier" in said and "Garder ces" not in said

    @pytest.mark.parametrize(
        ("doubts", "advice"),
        [
            ([LineDoubt.LATER], "Compare avec ton relevé, et active-la si elle est juste."),
            (
                [LineDoubt.LATER, LineDoubt.STATUS],
                "Compare avec ton relevé, et active celles qui sont justes.",
            ),
            ([LineDoubt.NO_SIGN], "Dis si cet argent entre ou sort."),
            ([LineDoubt.TWO_READINGS], "Choisis le bon montant."),
            (
                [LineDoubt.NO_SIGN, LineDoubt.TWO_READINGS, LineDoubt.LATER, LineDoubt.STATUS],
                "Choisis le bon montant. Dis si cet argent entre ou sort. Compare avec ton relevé, "
                "et active celles qui sont justes.",
            ),
        ],
        ids=["une à activer", "à activer", "sans sens", "deux montants", "tout"],
    )
    def test_the_advice_says_what_can_really_be_done(
        self, doubts: list[LineDoubt], advice: str
    ) -> None:
        lines = [
            replace(RENT, label=f"L{at}")
            if doubt is LineDoubt.TWO_READINGS
            else found(date(2026, 12, 6), f"L{at}", "8.50", doubt)
            for at, doubt in enumerate(doubts)
        ]
        assert advice in shown_text(_review(statement(part(*lines)))).splitlines()

    def test_each_account_has_its_own_lines_to_check(self) -> None:
        later = found(date(2027, 1, 2), "PLUS TARD", "-5.00", LineDoubt.LATER)
        read = statement(
            part(BAKERY, later, name="Courant"), part(REFUND, later, currency="USD", name="")
        )
        said = shown_text(_review(read)).splitlines()
        for title in ("Courant · 1 ligne à vérifier", "USD · 1 ligne à vérifier"):
            assert title in said
        assert "Courant · 1 ligne bien lue" in said and "USD · 1 ligne bien lue" in said

    def test_a_balance_does_not_swell_the_totals(self) -> None:
        balance = found(date(2026, 12, 31), "SOLDE", "1250.40", LineDoubt.BALANCE)
        screen = _review(statement(part(BAKERY, balance)))
        said = shown_text(screen)
        assert "Opérations\n1\n" in said and "Argent entré\n0,00 €" in said
        assert "1 ligne n'est pas comptée ici : c'est peut-être un solde." in said
        assert DOUBT_TEXTS["balance"] in said
        assert _save_button(screen).text() == "Enregistrer 1 opération"
        # C'était bien une opération : elle compte comme les autres.
        _tick(screen, "SOLDE")
        said = shown_text(screen)
        assert "Opérations\n2\n" in said and "Argent entré\n+1 250,40 €" in said
        assert "comptée ici" not in said

    def test_a_balance_saved_as_an_operation_counts_like_the_others(self) -> None:
        """La personne l'avait activée la fois d'avant."""
        finance = two_months()
        finance.usual[0] = "main"
        finance.known[0, "main"] = ("new", "saved", "new")
        lines = [found(date(2026, 12, 31), "SOLDE", "50.00", LineDoubt.BALANCE)] * 2
        said = shown_text(_review(statement(part(BAKERY, *lines)), finance))
        assert "Opérations\n2\n" in said and "Argent entré\n+50,00 €" in said
        assert "1 ligne n'est pas comptée ici" in said

    def test_a_line_perhaps_already_saved_waits_too(self) -> None:
        finance = two_months()
        finance.usual[0] = "main"
        finance.known[0, "main"] = ("new", "maybe", "new")
        screen = _review(statement(THREE), finance)
        said = shown_text(screen)
        assert finance_words.KNOWN_TEXTS["maybe"] in said
        # Elle peut être juste et déjà enregistrée : l'activer pour cela la compterait deux fois.
        assert "si elle est juste" not in said
        assert "1 ligne à vérifier est sans réponse" in said
        assert _saved(screen)[0].kept == {0: Decimal("-3.20"), 2: Decimal("42.10")}

    def test_a_new_word_about_saved_lines_is_enough(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Le module peut apprendre une autre réponse : son texte suffit à l'écran."""
        monkeypatch.setitem(finance_words.KNOWN_TEXTS, "moved", "Cette opération a changé.")
        finance = two_months()
        finance.usual[0] = "main"
        finance.known[0, "main"] = ("new", "moved", "new")
        screen = _review(statement(THREE), finance)
        said = shown_text(screen)
        assert "CINEMA\n4 décembre 2026\n−9,00 €\nCette opération a changé." in said
        assert "1 ligne à vérifier est sans réponse" in said
        assert not named(screen, ToggleSwitch, "Garder CINEMA").isChecked()

    def test_no_text_speaks_of_a_box_to_tick(self) -> None:
        """Chaque ligne a un interrupteur."""
        for text, english in FINANCE_TEXTS.items():
            assert "coch" not in text.lower(), text
            assert not re.search(r"\btick(ed)?\b", english.lower()), english

    def test_a_line_left_out_before_is_not_to_check_again(self) -> None:
        finance = two_months()
        finance.usual[0] = "main"
        finance.known[0, "main"] = ("new", "refused", "saved")
        screen = _review(statement(THREE), finance)
        said = shown_text(screen)
        assert "à vérifier" not in said and "sans réponse" not in said
        assert said.index("1 ligne bien lue") < said.index("1 ligne déjà écartée")
        assert finance_words.KNOWN_TEXTS["refused"] in said
        assert _save_button(screen).text() == "Enregistrer 1 opération"
        # Mais elle peut être gardée cette fois.
        _tick(screen, "CINEMA")
        assert _saved(screen)[0].kept == {0: Decimal("-3.20"), 1: Decimal("-9.00")}

    def test_a_reason_is_orange_only_while_it_waits_for_an_answer(self) -> None:
        finance = two_months()
        finance.usual[0] = "main"
        finance.known[0, "main"] = ("new", "refused")
        later = found(date(2027, 1, 2), "PLUS TARD", "-5.00", LineDoubt.LATER)
        screen = _review(statement(part(later, CINEMA)), finance)

        def is_orange(words: str) -> bool:
            (label,) = (
                label
                for label in screen.findChildren(QLabel)
                if words in label.text() and label.isVisibleTo(screen)
            )
            return theme_manager.current.amber_dark in label.styleSheet()

        # Écartée la fois d'avant, la seconde a déjà sa réponse.
        assert is_orange("pas encore arrivée") and not is_orange("déjà écarté cette opération")
        _tick(screen, "PLUS TARD")
        assert not is_orange("pas encore arrivée")

    def test_an_unreadable_line_is_shown_but_cannot_be_kept(self) -> None:
        no_day = found(None, "PEAGE", "-7.00", LineDoubt.NO_DAY)
        no_amount = found(date(2026, 12, 7), "", None, LineDoubt.NO_AMOUNT)
        screen = _review(statement(part(BAKERY, no_day, no_amount)))
        said = shown_text(screen)
        assert "2 lignes illisibles" in said.splitlines() and "à vérifier" not in said
        assert "2 lignes illisibles ne seront pas enregistrées." in said
        assert f"PEAGE\ndate illisible\n−7,00 €\n{DOUBT_TEXTS['no_day']}" in said
        assert (
            f"Sans libellé\n7 décembre 2026\nmontant illisible\n{DOUBT_TEXTS['no_amount']}" in said
        )
        assert _switches(screen) == ["BOULANGERIE"]
        # Son montant compte pourtant dans le total : c'est ce que dit le relevé.
        assert "Argent sorti\n−10,20 €" in said
        assert "1 montant illisible n'est pas compté dans ces totaux." in said
        assert _saved(screen)[0].kept == {0: Decimal("-3.20")}

    def test_an_amount_without_a_sign_is_asked(self) -> None:
        card = found(date(2026, 12, 6), "GARAGE", "80.50", LineDoubt.NO_SIGN)
        screen = _review(statement(part(BAKERY, card)))
        said = shown_text(screen)
        assert "1 ligne n'est pas comptée ici" in said
        assert "Argent entré\n0,00 €" in said and "Argent sorti\n−3,20 €" in said
        # Sans signe : « 80,50 € » et non « +80,50 € ».
        assert "GARAGE\n6 décembre 2026\n80,50 €" in said
        # Une seule ligne n'a pas besoin d'une réponse pour toutes, ni d'un interrupteur sans effet.
        assert "Tout cet argent sort" not in button_texts(screen)
        assert _switches(screen) == ["BOULANGERIE"]
        _press(screen, "L'argent sort")
        said = shown_text(screen)
        assert "Argent sorti\n−83,70 €" in said and "pas comptée ici" not in said
        assert shown_button(screen, "L'argent sort").isChecked()
        assert _save_button(screen).text() == "Enregistrer 2 opérations"
        _press(screen, "L'argent entre")
        assert "Argent entré\n+80,50 €" in shown_text(screen)
        assert _saved(screen)[0].kept == {0: Decimal("-3.20"), 1: Decimal("80.50")}

    @pytest.mark.parametrize(("text", "amount"), [("sort", "-25.00"), ("entre", "25.00")])
    def test_the_person_decides_when_the_statement_contradicts_itself(
        self, text: str, amount: str
    ) -> None:
        """« -25,00 » et « Crédit » sur la même ligne : son moins ne compte plus."""
        odd = found(date(2026, 12, 6), "AVOIR", "-25.00", LineDoubt.NO_SIGN)
        screen = _review(statement(part(odd)))
        assert "AVOIR\n6 décembre 2026\n25,00 €" in shown_text(screen)
        _press(screen, f"L'argent {text}")
        assert _saved(screen)[0].kept == {0: Decimal(amount)}

    def test_an_amount_read_in_two_ways_is_chosen_by_the_person(self) -> None:
        screen = _review(statement(part(BAKERY, RENT)))
        said = shown_text(screen)
        # Aucun des deux n'est écrit comme si c'était le bon.
        assert f"LOYER\n6 décembre 2026\n{DOUBT_TEXTS['two_readings']}" in said
        assert "1 ligne n'est pas comptée ici : elle a deux montants possibles." in said
        assert "Argent sorti\n−3,20 €" in said
        assert _save_button(screen).text() == "Enregistrer 1 opération"
        _press_amount(screen, "-1650")
        said = shown_text(screen)
        assert "LOYER\n6 décembre 2026\n−1 650,00 €" in said
        assert "Argent sorti\n−1 653,20 €" in said and "comptée ici" not in said
        assert "1 ligne vérifiée" in said and "sans réponse" not in said
        assert shown_button(screen, amount_text(Decimal(-1650), "EUR")).isChecked()
        # Elle change d'avis, puis n'en veut plus, puis la reprend.
        _press_amount(screen, "-1.65")
        assert "Argent sorti\n−4,85 €" in shown_text(screen)
        _tick(screen, "LOYER")
        assert _save_button(screen).text() == "Enregistrer 1 opération"
        _tick(screen, "LOYER")
        assert _saved(screen)[0].kept == {0: Decimal("-3.20"), 1: Decimal("-1.650")}

    def test_an_amount_read_in_two_ways_may_not_say_its_side_either(self) -> None:
        doubts = (LineDoubt.TWO_READINGS, LineDoubt.NO_SIGN)
        rent = replace(RENT, amount=Decimal("1.650"), other=Decimal("1650"), doubts=doubts)
        screen = _review(statement(part(BAKERY, rent)))
        # Une seule ligne ne se compte pas deux fois.
        assert shown_text(screen).count("comptée ici") == 1
        _press_amount(screen, "1650")
        said = shown_text(screen)
        assert "LOYER\n6 décembre 2026\n1 650,00 €" in said
        assert "1 ligne à vérifier est sans réponse" in said
        assert "Dis si cet argent entre ou sort." in said.splitlines()
        _press(screen, "L'argent sort")
        assert "LOYER\n6 décembre 2026\n−1 650,00 €" in shown_text(screen)
        # Les deux montants suivent ce sens.
        assert shown_button(screen, amount_text(Decimal("-1.65"), "EUR")).isEnabled()
        assert _saved(screen)[0].kept == {0: Decimal("-3.20"), 1: Decimal("-1650")}

    @pytest.mark.parametrize(("text", "sign"), [("sort", -1), ("entre", 1)])
    def test_every_amount_without_a_sign_at_once(self, text: str, sign: int) -> None:
        lines = [
            found(date(2026, 12, 6), "GARAGE", "80.50", LineDoubt.NO_SIGN),
            found(date(2026, 12, 7), "HOTEL", "120.00", LineDoubt.NO_SIGN),
            found(date(2027, 1, 2), "PLUS TARD", "-5.00", LineDoubt.LATER),
        ]
        screen = _review(statement(part(*lines)))
        assert not _save_button(screen).isEnabled()
        assert not shown_button(screen, f"Tout cet argent {text}").isChecked()
        _press(screen, f"Tout cet argent {text}")
        assert shown_button(screen, f"Tout cet argent {text}").isChecked()
        kept = {0: sign * Decimal("80.50"), 1: sign * Decimal("120.00")}
        assert _saved(screen)[0].kept == kept

    def test_one_answer_for_all_leaves_off_the_lines_turned_off(self) -> None:
        lines = [
            found(date(2026, 12, 6), name, "80.50", LineDoubt.NO_SIGN)
            for name in ("GARAGE", "HOTEL")
        ]
        screen = _review(statement(part(*lines)))
        _press(screen, "Tout cet argent entre")
        _tick(screen, "HOTEL")
        # La personne s'était trompée de sens, pas de ligne.
        _press(screen, "Tout cet argent sort")
        assert not named(screen, ToggleSwitch, "Garder HOTEL").isChecked()
        assert _saved(screen)[0].kept == {0: Decimal("-80.50")}

    def test_one_answer_for_all_keeps_only_the_lines_it_settles(self) -> None:
        """Peut-être une copie, ou un solde : le sens de leur argent n'y répond pas."""
        finance = two_months()
        finance.usual[0] = "main"
        finance.known[0, "main"] = ("new", "maybe", "new")
        lines = [
            found(date(2026, 12, 6), "GARAGE", "80.50", LineDoubt.NO_SIGN),
            found(date(2026, 12, 7), "HOTEL", "120.00", LineDoubt.NO_SIGN),
            found(date(2026, 12, 8), "SOLDE", "950.00", LineDoubt.NO_SIGN, LineDoubt.BALANCE),
        ]
        screen = _review(statement(part(*lines)), finance)
        _press(screen, "Tout cet argent sort")
        said = shown_text(screen)
        assert DOUBT_TEXTS["no_sign"] not in said
        advice = "Compare avec ton relevé, et active celles qui sont justes."
        assert {"2 lignes à vérifier", advice} <= set(said.splitlines())
        assert _saved(screen)[0].kept == {0: Decimal("-80.50")}

    @pytest.mark.parametrize("amount", ["-0.10", "1234567.89", "-19.90", "0.30"])
    def test_amounts_are_kept_exactly_as_read(self, amount: str) -> None:
        screen = _review(statement(part(found(date(2026, 12, 3), "X", amount))))
        (kept,) = _saved(screen)[0].kept.values()
        assert isinstance(kept, Decimal) and str(kept) == amount

    def test_three_thousand_lines_are_not_all_built(self) -> None:
        first = date(2020, 1, 1)
        lines = [found(first + timedelta(days=rank), f"L{rank}", "-1.10") for rank in range(3000)]
        doubtful = [
            found(first + timedelta(days=rank), f"D{rank}", "2.20", LineDoubt.NO_SIGN)
            for rank in range(3000)
        ]
        screen = _review(statement(part(*lines, *doubtful)))
        switches = [s for s in screen.findChildren(ToggleSwitch) if s.accessibleName()[7:8] == "L"]
        assert len(switches) == ROWS_SHOWN
        assert button_texts(screen).count("L'argent sort") == ROWS_SHOWN
        _tick(screen, "L3")
        said = shown_text(screen)
        assert "3 000 lignes à vérifier sont sans réponse" in said
        kept = _saved(screen)[0].kept
        assert set(kept) == set(range(3000)) - {3}

    @pytest.mark.parametrize(("count", "shown"), [(5, 10), (12, 5)])
    def test_several_accounts_share_the_first_lines(self, count: int, shown: int) -> None:
        """Douze listes de cinquante lignes figeraient la fenêtre : au moins cinq pour chacun."""
        first = date(2026, 1, 1)
        lines = [found(first + timedelta(days=rank), f"L{rank}", "-1.10") for rank in range(50)]
        parts = [part(*lines, name=f"C{at}") for at in range(count)]
        screen = _review(statement(*parts))
        assert button_texts(screen).count(f"Voir plus ({50 - shown})") == count
        switches = [s for s in screen.findChildren(ToggleSwitch) if s.accessibleName()[7:8] == "L"]
        assert len(switches) == count * shown

    def test_the_next_lines_come_on_demand(self) -> None:
        first = date(2026, 1, 1)
        lines = [found(first + timedelta(days=rank), f"L{rank}", "-1.10") for rank in range(80)]
        screen = _review(statement(part(*lines)))
        assert "L49" in shown_text(screen) and "L50" not in shown_text(screen)
        _tick(screen, "L4")
        _press(screen, "Voir plus (30)")
        assert "L79" in shown_text(screen)
        # La réponse déjà donnée est toujours là.
        assert not named(screen, ToggleSwitch, "Garder L4").isChecked()


# ─── Comprendre le relevé ─────────────────────────────────────────────────────


class TestReading:
    """Ce qu'Iris ne sait pas, elle le demande."""

    @pytest.mark.parametrize(
        ("answer", "month_first"), [("Le 3 avril", False), ("Le 4 mars", True)]
    )
    def test_the_order_of_day_and_month_comes_first(self, answer: str, month_first: bool) -> None:
        columns = (Column("Date", ("03/04/2026", "05/04/2026"), ColumnRole.DAY), *COLUMNS[1:])
        screen = _review(statement(THREE, columns=columns, asks_day_order=True))
        said = shown_text(screen)
        assert "03/04, c'est le 3 avril ou le 4 mars ?" in said
        assert "Voici des dates qui y sont écrites : 03/04/2026, 05/04/2026" in said
        assert finance_import.DAY_ORDER_FIRST in said and not _save_button(screen).isEnabled()
        _press(screen, answer)
        assert _asked(screen) == [("choose_day_order", month_first)]

    def test_an_answer_given_before_about_dates_still_shows(self) -> None:
        asked = statement(THREE, asks_day_order=True)
        screen = _review(replace(asked, layout=replace(asked.layout, month_first=True)))
        said = shown_text(screen)
        assert "Sur ce relevé, 03/04, c'est :" in said and "ou le 4 mars ?" not in said
        assert shown_button(screen, "Le 4 mars").isChecked()
        assert not shown_button(screen, "Le 3 avril").isChecked()
        assert _save_button(screen).isEnabled()
        _press(screen, "Le 3 avril")
        assert _asked(screen) == [("choose_day_order", False)]

    @pytest.mark.parametrize(
        ("answer", "is_card"), [("De l'argent reçu", False), ("Des achats", True)]
    )
    def test_positive_amounts_are_explained_before_saving(self, answer: str, is_card: bool) -> None:
        screen = _review(statement(THREE, asks_if_card=True))
        said = shown_text(screen)
        assert "Les montants positifs de ce relevé : de l'argent reçu, ou des achats ?" in said
        # Un montant positif aide à répondre : il vient d'abord.
        assert said.index("REMBOURSEMENT (42,10 €)") < said.index("BOULANGERIE (")
        assert finance_import.CARD_FIRST in said and not _save_button(screen).isEnabled()
        _press(screen, answer)
        assert _asked(screen) == [("choose_if_card", is_card)]

    def test_an_answer_given_before_about_purchases_still_shows(self) -> None:
        screen = _review(statement(THREE, asks_if_card=True, is_card=False))
        said = shown_text(screen)
        assert "Montants positifs de ce relevé" in said and "ou des achats ?" not in said
        assert shown_button(screen, "De l'argent reçu").isChecked()
        assert _save_button(screen).isEnabled()
        _press(screen, "Des achats")
        assert _asked(screen) == [("choose_if_card", True)]

    def test_the_person_can_say_purchases_without_being_asked(self) -> None:
        screen = _review(statement(THREE, may_be_card=True))
        assert "Des achats" not in button_texts(screen)
        _press(screen, "Iris a mal lu ?")
        assert shown_button(screen, "De l'argent reçu").isChecked()
        _press(screen, "Des achats")
        assert _asked(screen) == [("choose_if_card", True)]

    def test_nothing_is_offered_when_the_signs_are_proven(self) -> None:
        screen = _review(statement(THREE))
        _press(screen, "Iris a mal lu ?")
        assert "Des achats" not in button_texts(screen)

    @pytest.mark.parametrize(
        ("pages", "title"),
        [
            ((2,), "La page 2 de ce fichier est une image"),
            ((2, 5), "Les pages 2, 5 de ce fichier sont des images"),
        ],
        ids=["une", "deux"],
    )
    def test_pages_iris_could_not_read_come_first(self, pages: tuple[int, ...], title: str) -> None:
        said = shown_text(_review(statement(THREE, unread_pages=pages)))
        assert said.index(title) < said.index("Où enregistrer ces opérations ?")
        assert "prends plutôt un fichier tableau (Excel ou CSV)" in said

    def test_columns_nobody_understood_are_chosen_by_the_person(self) -> None:
        columns = (
            Column("", ("03/12/2026",), ColumnRole.IGNORED),
            Column("Info", ("BOULANGERIE",), ColumnRole.IGNORED),
            Column("Info 2", ("PARIS",), ColumnRole.IGNORED),
            Column("Valeur", ("-3,20",), ColumnRole.IGNORED),
        )
        screen = _review(statement(columns=columns))
        said = shown_text(screen)
        assert "Iris n'est pas sûr des colonnes : vérifie-les" in said
        assert "Vérifie ce qu'Iris a lu" not in said
        assert "À quoi sert chaque colonne ?" in said and "Colonne 1\n03/12/2026" in said
        assert not any(text.startswith("Enregistrer") for text in button_texts(screen))
        _press(screen, READ_AGAIN)
        assert finance_import.NO_ROLE in shown_text(screen) and _asked(screen) == []
        pick(screen, "Rôle de la colonne : Colonne 1", "Date")
        pick(screen, "Rôle de la colonne : Valeur", "Date")
        _press(screen, READ_AGAIN)
        assert finance_import.NO_ROLE in shown_text(screen)
        pick(screen, "Rôle de la colonne : Valeur", "Argent sorti (débit)")
        pick(screen, "Rôle de la colonne : Info", "Date")
        _press(screen, READ_AGAIN)
        assert "Deux colonnes ont le même rôle : « Date »." in shown_text(screen)
        # La suite de la description peut être dans plusieurs colonnes.
        for name in ("Info", "Info 2"):
            pick(screen, f"Rôle de la colonne : {name}", "Suite de la description")
        _press(screen, READ_AGAIN)
        assert "même rôle" not in shown_text(screen)
        assert _asked(screen) == [("choose_columns", ("day", "detail", "detail", "debit"))]

    def test_a_file_with_many_columns_shows_the_useful_ones(self) -> None:
        """Celles qui servent, puis les premières remplies, dans l'ordre du fichier."""
        columns = (
            *(Column(f"Vide {at}", (), ColumnRole.IGNORED) for at in range(10)),
            *(Column(f"Info {at}", ("x",), ColumnRole.IGNORED) for at in range(30)),
            *COLUMNS,
        )
        screen = _review(statement(THREE, columns=columns))
        _press(screen, "Iris a mal lu ?")
        shown = [
            button.accessibleName().removeprefix("Rôle de la colonne : ")
            for button in screen.findChildren(QPushButton)
            if button.isVisibleTo(screen) and button.accessibleName().startswith("Rôle")
        ]
        assert shown == [*(f"Info {at}" for at in range(21)), "Date", "Libellé", "Montant"]
        said = shown_text(screen)
        assert "19 autres colonnes ne sont pas montrées ici : Iris ne s'en sert pas." in said
        _press(screen, READ_AGAIN)
        ((_name, roles),) = _asked(screen)
        assert roles == ("ignored",) * 40 + ("day", "label", "amount")

    def test_one_column_too_many_is_said_too(self) -> None:
        more = tuple(Column(f"Info {at}", ("x",), ColumnRole.IGNORED) for at in range(22))
        screen = _review(statement(columns=(*COLUMNS, *more)))
        said = shown_text(screen)
        assert "1 autre colonne n'est pas montrée ici : Iris ne s'en sert pas." in said
        few = _review(statement(columns=(*COLUMNS, *more[1:])))
        assert "montrée ici" not in shown_text(few)

    def test_columns_can_be_corrected_without_losing_the_answers(self) -> None:
        finance = two_months()
        screen = _review(statement(THREE), finance)
        pick(screen, "Compte", "Livret (EUR)")
        _press(screen, "Iris a mal lu ?")
        assert "À quoi sert chaque colonne ?" in shown_text(screen)
        assert named(screen, QPushButton, "Compte").text().startswith("Livret")
        pick(screen, "Rôle de la colonne : Montant", "Argent sorti (débit)")
        _press(screen, READ_AGAIN)
        assert finance.asked == [("choose_columns", ("day", "label", "debit"))]
        # Le module relit : le compte choisi l'est encore, et les lignes sont les nouvelles.
        finance.show_statement(statement(part(CINEMA, REFUND)))
        assert named(screen, QPushButton, "Compte").text().startswith("Livret")
        assert _saved(screen) == (
            PartChoice("savings", "Livret", "EUR", {0: Decimal("-9.00"), 1: Decimal("42.10")}),
        )

    def test_an_account_proved_by_a_new_reading_is_proposed(self) -> None:
        """Une fois les dates comprises, le module reconnaît parfois le compte."""
        finance = two_months()
        screen = _review(statement(THREE, asks_day_order=True), finance)
        assert named(screen, QPushButton, "Compte").text().startswith("Choisir")
        finance.usual[0] = "main"
        finance.show_statement(statement(THREE))
        assert named(screen, QPushButton, "Compte").text().startswith("Compte courant")
        # Mais jamais à la place de ce que la personne a choisi elle-même.
        pick(screen, "Compte", "Livret (EUR)")
        finance.show_statement(statement(part(BAKERY, CINEMA)))
        assert named(screen, QPushButton, "Compte").text().startswith("Livret")

    def test_the_answers_of_another_statement_are_not_taken_back(self) -> None:
        finance = two_months()
        screen = _review(statement(part(BAKERY, name="A")), finance)
        pick(screen, "Compte", "Livret (EUR)")
        finance.show_statement(statement(part(BAKERY, name="B")))
        assert named(screen, QPushButton, "Compte").text().startswith("Choisir")

    def test_a_file_without_any_table(self) -> None:
        screen = _review(statement(columns=()))
        assert finance_words.PROBLEM_TEXTS["nothing_found"] in shown_text(screen)


# ─── Enregistrer, annuler ─────────────────────────────────────────────────────


class TestSaving:
    """Rien ne se perd avant que ce soit enregistré."""

    def test_a_refusal_is_said_and_keeps_every_answer(self) -> None:
        finance = two_months()
        screen = _review(statement(THREE), finance)
        pick(screen, "Compte", "Livret (EUR)")
        _tick(screen, "CINEMA")
        finance.refuses = True
        QTest.mouseClick(_save_button(screen), Qt.MouseButton.LeftButton)
        assert REFUSED in shown_text(screen) and "3 lignes bien lues" in shown_text(screen)
        finance.refuses = False
        assert _saved(screen) == (PartChoice("savings", "Livret", "EUR", {0: KEPT[0], 2: KEPT[2]}),)

    def test_the_answers_survive_a_change_of_the_module(self) -> None:
        finance = two_months()
        screen = _review(statement(part(BAKERY, CINEMA, name="Joint")), finance)
        pick(screen, "Compte", "Nouveau compte")
        field = named(screen, QLineEdit, "Nom du nouveau compte")
        type_in(field, "Vacances", is_done=False)
        _tick(screen, "CINEMA")
        finance.changed.emit()
        assert named(screen, QLineEdit, "Nom du nouveau compte") is field
        assert _saved(screen) == (PartChoice("", "Vacances", "EUR", {0: KEPT[0]}),)

    def test_what_a_bank_adds_meanwhile_is_compared_again(self) -> None:
        """Une banque connectée apporte la même opération pendant la vérification."""
        finance = two_months()
        finance.usual[0] = "main"
        screen = _review(statement(THREE), finance)
        _tick(screen, "CINEMA")
        finance.known[0, "main"] = ("maybe", "new", "saved")
        finance.changed.emit()
        said = shown_text(screen)
        assert finance_words.KNOWN_TEXTS["maybe"] in said and "REMBOURSEMENT" not in said
        # Désactivé avant, le cinéma l'est encore ; la boulangerie, elle, attend une réponse.
        assert not named(screen, ToggleSwitch, "Garder CINEMA").isChecked()
        assert not named(screen, ToggleSwitch, "Garder BOULANGERIE").isChecked()
        _tick(screen, "CINEMA")
        assert _saved(screen)[0].kept == {1: Decimal("-9.00")}

    def test_an_account_where_nothing_moved_keeps_its_balance(self) -> None:
        finance = two_months()
        finance.usual[0] = "savings"
        nothing = part(closing=Decimal("812.30"), closing_day=date(2026, 12, 28))
        screen = _review(statement(nothing), finance)
        assert "Solde final : 812,30 €" in shown_text(screen)
        assert finance_import.NOTHING_KEPT not in shown_text(screen)
        _press(screen, "Enregistrer le solde")
        assert finance.asked == [("save_statement", (PartChoice("savings", "Livret", "EUR", {}),))]

    @pytest.mark.parametrize(
        ("known", "told"),
        # Une ligne écartée manque toujours : Iris n'a pas « tout » ce relevé.
        [("saved", finance_import.ALREADY_SAVED), ("refused", finance_import.NOTHING_NEW)],
    )
    def test_a_statement_already_saved_has_nothing_to_add(self, known: str, told: str) -> None:
        finance = two_months()
        finance.usual[0] = "main"
        finance.known[0, "main"] = ("saved", known, "saved")
        read = part(BAKERY, CINEMA, REFUND, closing=Decimal("9.00"), closing_day=MAIN.balance_day)
        screen = open_screen(finance, "Budget")
        finance.show_statement(statement(read))
        said = shown_text(screen)
        texts = {
            text
            for text in (
                finance_import.ALREADY_SAVED,
                finance_import.NOTHING_NEW,
                finance_import.NOTHING_KEPT,
            )
            if text in said
        }
        assert texts == {told} and finance_import.OTHERS_REMEMBERED not in said
        # Rien à enregistrer, donc rien à annuler ni à corriger.
        shown = button_texts(screen)
        assert not {"Annuler", "Enregistrer 0 opérations", "Iris a mal lu ?"} & set(shown)
        _press(screen, "Fermer")
        assert finance.asked == [("forget_file",)]
        assert "Budget de chaque mois" in shown_text(screen)

    def test_a_line_left_out_is_said_to_be_remembered(self) -> None:
        """Rouvrir ce relevé pour répondre plus tard ne la proposerait plus."""
        screen = _review(statement(THREE))
        assert finance_import.OTHERS_REMEMBERED not in shown_text(screen)
        _tick(screen, "CINEMA")
        assert finance_import.OTHERS_REMEMBERED in shown_text(screen)
        _tick(screen, "CINEMA")
        assert finance_import.OTHERS_REMEMBERED not in shown_text(screen)

    def test_one_account_already_saved_does_not_close_the_other(self) -> None:
        """La personne n'y garde rien pour l'instant, mais elle peut changer d'avis."""
        finance = two_months()
        finance.usual.update({0: "main", 1: "savings"})
        finance.known[0, "main"] = ("saved",)
        read = statement(part(BAKERY, name="Courant"), part(CINEMA, name="Livret"))
        screen = _review(read, finance)
        _tick(screen, "CINEMA")
        said = shown_text(screen)
        assert finance_import.NOTHING_KEPT in said and finance_import.ALREADY_SAVED not in said
        _tick(screen, "CINEMA")
        assert _saved(screen)[1].kept == {0: Decimal("-9.00")}

    def test_a_line_left_out_before_can_still_be_added(self) -> None:
        finance = two_months()
        finance.usual[0] = "main"
        finance.known[0, "main"] = ("saved", "refused", "saved")
        screen = _review(statement(THREE), finance)
        _tick(screen, "CINEMA")
        assert finance_import.NOTHING_NEW not in shown_text(screen)
        assert _saved(screen)[0].kept == {1: Decimal("-9.00")}

    @pytest.mark.parametrize(
        ("day", "is_newer"),
        [(date(2026, 12, 29), True), (date(2026, 12, 28), False), (None, False)],
        ids=["plus récent", "déjà connu", "sans jour"],
    )
    def test_only_a_newer_balance_is_worth_saving_alone(
        self, day: date | None, is_newer: bool
    ) -> None:
        """Un relevé peut n'apprendre qu'un solde : celui d'un fichier qui n'en donnait pas."""
        finance = two_months(accounts=(MAIN, SAVINGS))
        finance.usual[0] = "main"
        finance.known[0, "main"] = ("saved", "saved", "saved")
        read = part(BAKERY, CINEMA, REFUND, closing=Decimal("9.00"), closing_day=day)
        screen = _review(statement(read), finance)
        assert ("Enregistrer le solde" in button_texts(screen)) is is_newer
        assert (finance_import.ALREADY_SAVED in shown_text(screen)) is not is_newer

    @pytest.mark.parametrize("is_known", [False, True], ids=["nouveau compte", "compte connu"])
    def test_a_balance_is_not_saved_alone_when_no_line_is_kept(self, is_known: bool) -> None:
        finance = two_months() if is_known else FakeFinance(accounts=(), state="empty")
        finance.usual[0] = "main"
        read = part(BAKERY, closing=Decimal("90.00"), closing_day=date(2026, 12, 31))
        screen = _review(statement(read), finance)
        _tick(screen, "BOULANGERIE")
        assert finance_import.NOTHING_KEPT in shown_text(screen)
        assert not _save_button(screen).isEnabled()

    def test_the_button_names_the_balance_only_when_it_is_all_that_is_saved(self) -> None:
        quiet = part(closing=Decimal("812.30"), closing_day=date(2026, 12, 28), name="Livret")
        read = statement(quiet, part(BAKERY, name="Courant"))
        screen = _review(read, FakeFinance(accounts=(), state="empty"))
        assert _save_button(screen).text() == "Enregistrer 1 opération"
        _tick(screen, "BOULANGERIE")
        assert _save_button(screen).text() == "Enregistrer le solde"
        pick(screen, "Compte", "Ne pas garder ce compte")
        assert finance_import.NOTHING_KEPT in shown_text(screen)

    def test_an_empty_account_without_any_balance_saves_nothing(self) -> None:
        screen = _review(statement(part()))
        assert finance_import.NOTHING_KEPT in shown_text(screen)
        assert not _save_button(screen).isEnabled()

    def test_a_reading_can_be_given_up(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Budget")
        finance.is_reading_file = True
        finance.changed.emit()
        _press(screen, "Annuler")
        assert finance.asked == [("forget_file",)]
        assert "Budget de chaque mois" in shown_text(screen)

    def test_cancelling_goes_back_where_the_person_was(self) -> None:
        finance = two_months()
        screen = open_screen(finance, "Budget")
        finance.show_statement(statement(THREE))
        assert "Budget de chaque mois" not in shown_text(screen)
        _press(screen, "Annuler")
        assert finance.asked == [("forget_file",)]
        assert "Budget de chaque mois" in shown_text(screen)

    def test_a_saved_statement_leads_to_the_overview(self) -> None:
        finance = two_months()
        finance.usual[0] = "main"
        screen = open_screen(finance, "Budget")
        finance.show_statement(statement(THREE))
        _saved(screen)
        assert shown_button(screen, "Vue d'ensemble").isChecked()
        assert "3 opérations ajoutées" in shown_text(screen)

    def test_a_new_reading_of_the_same_lines_keeps_the_answers(self) -> None:
        finance = two_months()
        finance.usual[0] = "main"
        screen = _review(statement(THREE), finance)
        _tick(screen, "CINEMA")
        finance.is_reading_file = True
        finance.changed.emit()
        assert "Lecture du relevé…" in shown_text(screen)
        assert "Vérifie ce qu'Iris a lu" not in shown_text(screen)
        # Les mêmes montants, dans l'autre sens : la personne a dit que ce sont des achats.
        turned = ((BAKERY, "3.20"), (CINEMA, "9.00"), (REFUND, "-42.10"))
        lines = [replace(line, amount=Decimal(amount)) for line, amount in turned]
        finance.show_statement(statement(part(*lines)))
        assert _saved(screen)[0].kept == {0: Decimal("3.20"), 2: Decimal("-42.10")}

    @pytest.mark.parametrize(
        "lines",
        [
            (CINEMA, BAKERY, REFUND),
            (BAKERY, replace(CINEMA, label="THEATRE"), REFUND),
            (BAKERY, replace(CINEMA, amount=Decimal("-9.50")), REFUND),
            (BAKERY, CINEMA),
        ],
        ids=["ordre", "libellé", "montant", "nombre"],
    )
    def test_other_lines_are_checked_again(self, lines: tuple[FoundOperation, ...]) -> None:
        """Une réponse irait à la mauvaise ligne."""
        finance = two_months()
        finance.usual[0] = "main"
        screen = _review(statement(THREE), finance)
        for name in ("BOULANGERIE", "CINEMA"):
            _tick(screen, name)
        finance.show_statement(statement(part(*lines)))
        assert len(_saved(screen)[0].kept) == len(lines)
