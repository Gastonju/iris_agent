"""Écran du Finance Tracker : la connexion directe à une banque, pour qui a sa propre clé."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QMenu, QPushButton

from modules.finance_tracker.entities.bank_statement import (
    BankStatement,
    Layout,
    LineDoubt,
    StatementPart,
)
from modules.finance_tracker.entities.operation import Account
from shared.bookkeeping import ConnectedBank, PartChoice
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.launcher import finance_accounts, finance_connection, finance_screen
from shared.launcher.finance_page import breakable
from shared.launcher.finance_screen import FinanceScreen
from shared.launcher.finance_words import (
    ACCOUNTS,
    BANK_AGREEMENT,
    BANK_NOT_CLOSED,
    BANK_PROBLEM_TEXTS,
    BANK_TITLE,
    CHECK_TEXTS,
    DOUBT_TEXTS,
    KNOWN_TEXTS,
    TABS,
)
from shared.launcher.home_window import SCREEN_CONSENTS, HomeWindow
from shared.launcher.module_catalog import FINANCE_TRACKER_KEY, build_catalog
from shared.launcher.widgets import ToggleSwitch
from tests._finance import MAIN, SAVINGS, TODAY
from tests._finance_screen import (
    FakeConnection,
    FakeFinance,
    button_texts,
    connected,
    found,
    named,
    open_screen,
    part,
    settle,
    statement,
    two_months,
    type_in,
)
from tests._portfolio import pick, shown_button, shown_text

_COUNTRY, _NAME = "Pays de ta banque", "Nom de ta banque"
_ADDRESS = "Adresse de la dernière page"
_KEYLESS = "Iris ne te demande jamais l'accès à ta banque."
_NOTICE = "Iris a besoin de toi pour ta banque"
_ANOTHER = "Connecter une autre banque"


@pytest.fixture(autouse=True)
def _in_french(qt_app: QApplication) -> Iterator[None]:
    del qt_app
    yield
    translator.set_language(DEFAULT_LANGUAGE)


def _new_person() -> FakeFinance:
    """Personne n'a encore rien donné au module."""
    return FakeFinance(accounts=(), state="empty")


def _open(
    *links: ConnectedBank, is_allowed: bool = True
) -> tuple[FinanceScreen, FakeFinance, FakeConnection]:
    """L'onglet « Comptes », avec ces banques connectées."""
    finance = two_months()
    connection = FakeConnection(finance, *links, is_allowed=is_allowed)
    return open_screen(finance, ACCOUNTS), finance, connection


def _press(screen: FinanceScreen, text: str) -> None:
    QTest.mouseClick(shown_button(screen, text), Qt.MouseButton.LeftButton)


def _button(screen: FinanceScreen, name: str) -> QPushButton:
    """Bouton d'une banque, par son nom accessible."""
    return named(screen, QPushButton, name)


def _offered(button: QPushButton) -> list[str]:
    """Les réponses que propose un bouton de choix."""
    (menu,) = button.findChildren(QMenu)
    return [action.text() for action in menu.actions() if action.isVisible()]


def _choose(button: QPushButton, choice: str) -> None:
    (menu,) = button.findChildren(QMenu)
    next(action for action in menu.actions() if action.text() == choice).trigger()


def _account_buttons(screen: FinanceScreen) -> list[QPushButton]:
    """Le choix du compte, pour chaque compte du relevé."""
    return [
        button
        for button in screen.findChildren(QPushButton)
        if button.accessibleName() == "Compte" and button.isVisibleTo(screen)
    ]


# ─── Sans clé, puis l'accord ──────────────────────────────────────────────────


class TestBeforeConnecting:
    """Rien ne se voit sans clé, et rien n'est demandé sans accord."""

    @pytest.mark.parametrize("finance", [_new_person(), two_months()], ids=["vide", "rempli"])
    def test_nothing_shows_without_a_key(self, finance: FakeFinance) -> None:
        for tab in TABS:
            said = shown_text(open_screen(finance, tab))
            assert BANK_TITLE not in said and "Enable Banking" not in said

    def test_the_welcome_page_tells_the_truth_about_the_bank(self) -> None:
        assert _KEYLESS in shown_text(open_screen(_new_person()))
        finance = _new_person()
        FakeConnection(finance)
        said = shown_text(open_screen(finance))
        assert "Ce qu'Iris garde reste sur ce PC" in said and _KEYLESS not in said
        assert "Importer un relevé" in button_texts(open_screen(finance))

    @pytest.mark.parametrize("is_new", [True, False], ids=["accueil", "comptes"])
    def test_the_person_agrees_before_anything_else(self, is_new: bool) -> None:
        finance = _new_person() if is_new else two_months()
        FakeConnection(finance, is_allowed=False)
        screen = open_screen(finance, "" if is_new else ACCOUNTS)
        said = shown_text(screen)
        assert BANK_TITLE in said and BANK_AGREEMENT in said
        assert _COUNTRY not in said
        _press(screen, "J'accepte")
        assert finance.asked == [("set_allowed", True)]
        said = shown_text(screen)
        assert _COUNTRY in said and BANK_AGREEMENT not in said

    def test_the_agreement_says_what_leaves_this_pc(self) -> None:
        given = (
            "Enable Banking reçoit ton pays, le nom de ta banque et ta langue, et voit passer tes "
            "opérations. Iris relit tes comptes deux fois par jour."
        )
        assert given in BANK_AGREEMENT
        assert "dans un fichier que seul Iris peut lire" in BANK_AGREEMENT

    def test_the_catalogue_only_promises_that_nothing_is_sent_for_a_statement(self) -> None:
        (module,) = (
            module
            for section in build_catalog(frozenset({FINANCE_TRACKER_KEY}))
            for module in section.modules
            if module.key == FINANCE_TRACKER_KEY
        )
        assert "Quand tu importes un relevé, rien n'est envoyé" in module.long_description
        assert "dans un fichier que seul Iris peut lire" in module.long_description

    def test_banks_can_still_be_disconnected_without_consent(self) -> None:
        screen, _finance, _connection = _open(connected(), is_allowed=False)
        assert _button(screen, "Déconnecter : Banque des Dunes").isEnabled()
        assert "J'accepte" in button_texts(screen)
        assert _ANOTHER not in shown_text(screen)


# ─── Se connecter ─────────────────────────────────────────────────────────────


class TestConnecting:
    """Le pays, la banque, puis l'adresse de la page où elle renvoie."""

    def test_the_country_then_the_bank(self) -> None:
        screen, finance, connection = _open()
        assert _button(screen, _COUNTRY).text().startswith("Choisir")
        pick(screen, _COUNTRY, "Estonie")
        assert finance.asked == [("look_up", "EE")]
        assert "Un instant…" in shown_text(screen) and _COUNTRY not in shown_text(screen)
        connection.answer(step="idle", banks=("Banque des Dunes", "Crédit & Lune"))
        assert _button(screen, _COUNTRY).text().startswith("Estonie")
        _press(screen, "Crédit && Lune")
        assert finance.asked[1:] == [("connect_to", "Crédit & Lune")]

    def test_countries_follow_the_alphabet(self) -> None:
        screen, _finance, _connection = _open()
        names = _offered(_button(screen, _COUNTRY))
        assert len(names) == len(set(names)) == 30
        assert names[:4] == ["Allemagne", "Autriche", "Belgique", "Bulgarie"]
        # Les accents ne changent pas l'ordre : « Grèce » vient avant « Hongrie ».
        assert names.index("Grèce") + 1 == names.index("Hongrie")

    def test_a_long_list_is_searched_by_name(self) -> None:
        screen, _finance, connection = _open()
        banks = [f"Banque {number:03}" for number in range(100)]
        connection.answer(country="FR", banks=("Épargne du Nord", *banks))
        shown = [text for text in button_texts(screen) if text.startswith(("Banque ", "Ép"))]
        assert shown == ["Épargne du Nord", *banks[:7]]
        assert "Et 93 autres : tape leur nom." in shown_text(screen)
        name = named(screen, QLineEdit, _NAME)
        type_in(name, "epargne", is_done=False)
        assert "Épargne du Nord" in button_texts(screen)
        assert "Banque 000" not in button_texts(screen) and "Et 9" not in shown_text(screen)
        type_in(name, "banque 09", is_done=False)
        assert "Et 2 autres : tape leur nom." in shown_text(screen)
        type_in(name, "zzz", is_done=False)
        assert "Aucune banque de ce nom dans ce pays." in shown_text(screen)

    def test_the_address_is_pasted_here(self) -> None:
        screen, finance, connection = _open()
        connection.answer(step="waiting")
        said = shown_text(screen)
        assert "c'est normal" in said and _COUNTRY not in said
        type_in(named(screen, QLineEdit, _ADDRESS), "https://exemple.test/?code=a", is_done=False)
        _press(screen, "Continuer")
        type_in(named(screen, QLineEdit, _ADDRESS), "https://exemple.test/?code=b")
        assert finance.asked == [
            ("finish", "https://exemple.test/?code=a"),
            ("finish", "https://exemple.test/?code=b"),
        ]

    def test_a_wrong_address_can_be_corrected(self) -> None:
        screen, _finance, connection = _open()
        connection.answer(step="waiting", problem="wrong_address")
        assert BANK_PROBLEM_TEXTS["wrong_address"] in shown_text(screen)
        assert named(screen, QLineEdit, _ADDRESS).isEnabled()

    def test_the_person_can_give_up(self) -> None:
        screen, finance, connection = _open()
        connection.answer(step="waiting")
        _press(screen, "Annuler")
        assert finance.asked == [("cancel",)]
        assert _COUNTRY in shown_text(screen)

    def test_the_accounts_are_being_read(self) -> None:
        screen, _finance, connection = _open(connected())
        connection.answer(step="reading")
        assert "Iris lit tes comptes…" in shown_text(screen)
        assert not _button(screen, "Mettre à jour : Banque des Dunes").isEnabled()

    def test_an_access_that_may_be_open_is_said_beside_the_last_failure(self) -> None:
        screen, _finance, connection = _open()
        connection.answer(problem="unreachable", may_be_open=True)
        for problem in ("unreachable", "maybe_open"):
            assert BANK_PROBLEM_TEXTS[problem] in shown_text(screen)

    @pytest.mark.parametrize("problem", BANK_PROBLEM_TEXTS)
    def test_a_failure_is_explained(self, problem: str) -> None:
        screen, _finance, connection = _open()
        connection.answer(problem=problem)
        assert BANK_PROBLEM_TEXTS[problem] in shown_text(screen)

    @pytest.mark.parametrize("problem", ["unreachable", "service_down"])
    def test_a_service_that_did_not_answer_is_asked_again(self, problem: str) -> None:
        screen, finance, connection = _open()
        assert "Réessayer" not in button_texts(screen)
        pick(screen, _COUNTRY, "Estonie")
        connection.answer(step="idle", problem=problem)
        _press(screen, "Réessayer")
        # Le pays est encore le bon.
        assert finance.asked == [("look_up", "EE")] * 2

    def test_only_the_list_of_banks_is_asked_again(self) -> None:
        screen, _finance, connection = _open(connected())
        connection.answer(country="EE", problem="not_closed")
        assert "Réessayer" not in button_texts(screen)
        # Sa banque est encore là : la personne la choisit à nouveau.
        connection.answer(problem="unreachable", banks=("Banque des Dunes",))
        assert "Réessayer" not in button_texts(screen)

    @pytest.mark.parametrize("step", ["asking", "waiting", "reading"])
    def test_another_bank_waits_until_this_one_is_done(self, step: str) -> None:
        screen, _finance, connection = _open(connected())
        assert _ANOTHER in shown_text(screen)
        connection.answer(step=step)
        assert _ANOTHER not in shown_text(screen)


# ─── Une banque connectée ─────────────────────────────────────────────────────


class TestConnected:
    """Ce qu'on sait d'une banque, et ce qu'on peut lui demander."""

    def test_what_is_known(self) -> None:
        screen, finance, _connection = _open(connected())
        said = shown_text(screen)
        assert "Banque des Dunes" in said.splitlines() and _ANOTHER in said
        assert "dernière lecture : 28 décembre 2026 à 21:05" in said
        assert "Iris peut lire jusqu'au 26 juin 2027" in said
        assert "Prochaine lecture possible" not in said and "Vérifier" not in button_texts(screen)
        QTest.mouseClick(
            _button(screen, "Mettre à jour : Banque des Dunes"), Qt.MouseButton.LeftButton
        )
        assert finance.asked == [("refresh", "link")]

    def test_a_bank_never_read(self) -> None:
        screen, _finance, _connection = _open(connected(read_at=None))
        assert "jamais lue" in shown_text(screen)

    @pytest.mark.parametrize(
        ("moment", "text"),
        [
            (datetime(2026, 12, 29, 22, 0), "aujourd'hui à 22:00"),
            (datetime(2026, 12, 30, 4, 7), "demain à 04:07"),
        ],
    )
    def test_the_next_reading_must_wait(self, moment: datetime, text: str) -> None:
        screen, finance, _connection = _open(connected(next_read=moment))
        assert f"Prochaine lecture possible : {text}" in shown_text(screen)
        refresh = _button(screen, "Mettre à jour : Banque des Dunes")
        QTest.mouseClick(refresh, Qt.MouseButton.LeftButton)
        assert not refresh.isEnabled() and finance.asked == []

    @pytest.mark.parametrize(
        ("accounts", "lines", "text"),
        [
            (1, 0, "1 nouveau compte à ajouter"),
            (0, 2, "2 opérations à vérifier"),
            (2, 1, "2 nouveaux comptes à ajouter · 1 opération à vérifier"),
        ],
    )
    def test_what_iris_did_not_file(self, accounts: int, lines: int, text: str) -> None:
        screen, finance, _connection = _open(connected(new_accounts=accounts, to_check=lines))
        assert text in shown_text(screen).splitlines()
        QTest.mouseClick(_button(screen, "Vérifier : Banque des Dunes"), Qt.MouseButton.LeftButton)
        assert finance.asked == [("check", "link")]

    def test_a_first_reading_is_checked_before_iris_is_closed(self) -> None:
        """La banque ne donne tout l'historique que juste après l'accord."""
        advice = (
            "Fais-le avant de fermer Iris : ta banque ne redonnera peut-être pas les opérations "
            "les plus anciennes."
        )
        for bank, is_said in ((connected(new_accounts=1), True), (connected(to_check=3), False)):
            assert (advice in shown_text(_open(bank)[0])) is is_said

    def test_two_banks_of_the_same_name_are_told_apart(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[str] = []
        monkeypatch.setattr(
            finance_connection, "confirm", lambda *texts, **_: asked.append(str(texts[2]))
        )
        screen, finance, _connection = _open(connected(), connected(key="other", country="BE"))
        said = shown_text(screen).splitlines()
        assert "Banque des Dunes (France)" in said and "Banque des Dunes (Belgique)" in said
        for action in ("Mettre à jour", "Déconnecter"):
            button = _button(screen, f"{action} : Banque des Dunes (Belgique)")
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        assert finance.asked == [("refresh", "other")]
        assert "chez Banque des Dunes (Belgique)." in asked[0]

    @pytest.mark.parametrize(
        ("bank", "text"),
        [
            (connected(until=TODAY), "Iris peut lire jusqu'au 29 décembre 2026"),
            (
                connected(until=TODAY - timedelta(days=1)),
                "Iris pouvait lire jusqu'au 28 décembre 2026",
            ),
            (
                connected(until=TODAY, problem="expired"),
                "Iris pouvait lire jusqu'au 29 décembre 2026",
            ),
            # Retiré chez la banque, des mois avant sa fin.
            (connected(problem="expired"), "Iris ne peut plus lire"),
        ],
    )
    def test_an_agreement_that_is_over_is_told_in_the_past(
        self, bank: ConnectedBank, text: str
    ) -> None:
        said = shown_text(_open(bank)[0]).splitlines()
        assert f"dernière lecture : 28 décembre 2026 à 21:05 · {text}" in said

    @pytest.mark.parametrize(
        ("bank", "is_asked"),
        [
            (connected(until=TODAY + timedelta(days=8)), False),
            (connected(until=TODAY + timedelta(days=7)), True),
            (connected(until=TODAY - timedelta(days=1)), True),
            (connected(problem="expired"), True),
        ],
    )
    def test_the_consent_is_renewed_in_time(self, bank: ConnectedBank, is_asked: bool) -> None:
        screen, finance, _connection = _open(bank)
        assert ("Renouvelle ton accord" in shown_text(screen)) is is_asked
        assert ("Renouveler" in button_texts(screen)) is is_asked
        if is_asked:
            QTest.mouseClick(
                _button(screen, "Renouveler : Banque des Dunes"), Qt.MouseButton.LeftButton
            )
            assert finance.asked == [("renew", "link")]

    def test_a_failed_reading_is_explained(self) -> None:
        screen, _finance, _connection = _open(connected(problem="bank_down"))
        assert BANK_PROBLEM_TEXTS["bank_down"] in shown_text(screen)

    @pytest.mark.parametrize("is_agreed", [True, False])
    def test_disconnecting_asks_first(
        self, is_agreed: bool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[str] = []

        def confirm(*texts: object, **_options: object) -> bool:
            asked.extend(str(text) for text in texts[1:])
            return is_agreed

        monkeypatch.setattr(finance_connection, "confirm", confirm)
        screen, finance, _connection = _open(connected())
        QTest.mouseClick(
            _button(screen, "Déconnecter : Banque des Dunes"), Qt.MouseButton.LeftButton
        )
        assert "Banque des Dunes" in asked[1] and "y restent" in asked[1]
        assert finance.asked == ([("disconnect_from", "link")] if is_agreed else [])

    def test_erasing_everything_tells_that_banks_are_disconnected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[str] = []

        def confirm(*texts: object, **_options: object) -> bool:
            asked.append(str(texts[2]))
            return False

        monkeypatch.setattr(finance_accounts, "confirm", confirm)
        for links in ((), (connected(),)):
            screen, _finance, _connection = _open(*links)
            _press(screen, "Tout effacer")
        assert ["déconnectées" in text for text in asked] == [False, True]
        # Sans la clé, Iris ne peut plus le faire : il ne le promet pas.
        finance = two_months()
        FakeConnection(finance, connected())
        finance.connection = None
        _press(open_screen(finance, ACCOUNTS), "Tout effacer")
        assert BANK_PROBLEM_TEXTS["no_key"] in asked[2] and "déconnectées" not in asked[2]

    def test_starting_over_tells_that_a_bank_may_stay_connected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Le livre qui la connaissait est mis de côté : Iris ne pourra plus la déconnecter."""
        asked: list[str] = []

        def confirm(*texts: object, **_options: object) -> bool:
            asked.append(str(texts[2]))
            return False

        monkeypatch.setattr(finance_screen, "confirm", confirm)
        keyless, silent, open_vault = (two_months(state="locked") for _ in range(3))
        # Un coffre muet ne donne pas la clé non plus : seul l'accord dit qu'il y en a une.
        for finance in (silent, open_vault):
            FakeConnection(finance)
        silent.connection = None
        for finance in (keyless, silent, open_vault):
            _press(open_screen(finance), "Repartir de zéro")
        advice = "Si une banque était connectée, retire aussi ton accord sur son site."
        assert [advice in text for text in asked] == [False, True, True]


class TestNotice:
    """La vue d'ensemble prévient : la lecture se fait seule, personne ne regarde les comptes."""

    @pytest.mark.parametrize(
        ("bank", "text"),
        [
            (connected(to_check=2), "Banque des Dunes : 2 opérations à vérifier"),
            (connected(problem="expired"), "Banque des Dunes : Renouvelle ton accord"),
        ],
    )
    def test_a_bank_that_waits_shows_first(self, bank: ConnectedBank, text: str) -> None:
        finance = two_months()
        FakeConnection(finance, connected(key="other", name="Autre"), bank)
        screen = open_screen(finance)
        said = shown_text(screen)
        assert _NOTICE in said and text in said and "Autre" not in said
        shown_button(screen, "Voir").click()
        settle()
        assert BANK_TITLE in shown_text(screen)

    def test_two_banks_of_the_same_name_both_say_what_waits(self) -> None:
        finance = two_months()
        belgian = connected(key="other", country="BE", to_check=2)
        FakeConnection(finance, connected(new_accounts=1), belgian)
        said = shown_text(open_screen(finance))
        assert "Banque des Dunes (France) : 1 nouveau compte à ajouter" in said
        assert "Banque des Dunes (Belgique) : 2 opérations à vérifier" in said

    def test_a_name_is_followed_by_an_english_colon_in_english(self) -> None:
        translator.set_language("en")
        finance = two_months()
        FakeConnection(finance, connected(new_accounts=1))
        assert "Banque des Dunes: 1 new account to add" in shown_text(open_screen(finance))

    def test_nothing_to_say(self) -> None:
        finance = two_months()
        FakeConnection(finance, connected())
        assert _NOTICE not in shown_text(open_screen(finance))


# ─── Ce que la banque a donné ─────────────────────────────────────────────────

_COFFEE = found(date(2026, 12, 3), "CAFE DU PORT", "-2.40")
_WAGES = found(date(2026, 12, 1), "SALAIRE", "2000.00")
_LATER = found(date(2027, 1, 3), "LOYER", "-650.00", LineDoubt.LATER)


def _given(*parts: StatementPart) -> BankStatement:
    """Des opérations lues chez la banque : sans colonnes, elles ne viennent d'aucun fichier."""
    return BankStatement(Layout("", ()), (), parts, session="link", read_at=1)


def _from_bank(*lines: object, ids: Sequence[str] = ("a1",), **changes: object) -> StatementPart:
    known = {"name": "Compte de dépôt", "bank_ids": tuple(ids), "closing": Decimal("812.30")}
    return part(*lines, **{**known, **changes})  # type: ignore[arg-type]


def _review(
    *parts: StatementPart, accounts: Sequence[Account] = (MAIN, SAVINGS)
) -> tuple[FinanceScreen, FakeFinance]:
    finance = two_months(accounts=accounts) if accounts else _new_person()
    FakeConnection(finance, connected())
    screen = open_screen(finance)
    finance.show_statement(_given(*parts))
    return screen, finance


def _with_a_withdrawn_one(
    withdrawn: int = 1, wages: str = "new"
) -> tuple[FinanceScreen, FakeFinance]:
    """Un salaire, et des cafés enregistrés que la banque ne donne plus."""
    followed = Account("main", "Compte courant", "EUR", bank_id="a1")
    finance = two_months(accounts=(followed,))
    FakeConnection(finance, connected())
    finance.known[0, "main"] = (*["gone"] * withdrawn, wages)
    screen = open_screen(finance)
    coffees = [replace(_COFFEE, doubts=(LineDoubt.GONE,))] * withdrawn
    finance.show_statement(_given(_from_bank(*coffees, _WAGES)))
    return screen, finance


class TestReview:
    """Les opérations d'une banque se vérifient comme un relevé, sans colonnes ni contrôle."""

    def test_the_words_of_a_file_are_not_used(self) -> None:
        screen, _finance = _review(_from_bank(_COFFEE, _LATER), accounts=())
        said = shown_text(screen)
        assert "Ta banque a donné ces opérations" in said
        assert "Compte donné par ta banque : Compte de dépôt" in said
        assert "Compare avec le site de ta banque" in said
        assert "Solde" in said.splitlines() and "812,30 €" in said
        assert "relevé" not in said and "Le compte est bon ?" not in said
        assert not any(text in said for text in CHECK_TEXTS.values())
        assert "Iris a mal lu ?" not in button_texts(screen)

    def test_an_unknown_balance_is_not_zero(self) -> None:
        screen, _finance = _review(_from_bank(_COFFEE, closing=None), accounts=())
        said = shown_text(screen).splitlines()
        assert said[said.index("Solde") + 1] == "–"

    def test_the_name_given_by_the_bank_is_proposed(self) -> None:
        screen, finance = _review(_from_bank(_COFFEE), accounts=())
        assert named(screen, QLineEdit, "Nom du nouveau compte").text() == "Compte de dépôt"
        _press(screen, "Enregistrer 1 opération")
        kept = {0: Decimal("-2.40")}
        assert finance.asked == [
            ("save_statement", (PartChoice("", "Compte de dépôt", "EUR", kept),))
        ]

    def test_an_account_of_another_bank_is_not_offered(self) -> None:
        taken = Account("taken", "Déjà relié", "EUR", bank_id="z9")
        screen, _finance = _review(_from_bank(_COFFEE), accounts=(MAIN, taken))
        assert _offered(_button(screen, "Compte")) == [
            "Compte courant (EUR)",
            "Nouveau compte",
            "Ne pas garder ce compte",
        ]

    def test_an_account_known_by_an_older_mark_is_offered_without_being_chosen(self) -> None:
        """C'est peut-être lui sous une nouvelle empreinte, ou sa carte."""
        older = Account("main", "Compte courant", "EUR", bank_id="b2")
        screen, _finance = _review(_from_bank(_COFFEE, ids=("a1", "b2")), accounts=(older,))
        assert "Où enregistrer ces opérations ?" in shown_text(screen)
        assert _offered(_button(screen, "Compte")) == [
            "Compte courant (EUR)",
            "Nouveau compte",
            "Ne pas garder ce compte",
        ]

    def test_an_account_already_followed_is_not_asked_again(self) -> None:
        followed = Account("main", "Compte & courant", "EUR", bank_id="a1")
        screen, finance = _review(_from_bank(_COFFEE, _LATER), accounts=(followed, SAVINGS))
        said = shown_text(screen)
        assert "Compte & courant" in said and "Où enregistrer ces opérations ?" not in said
        assert not _account_buttons(screen)
        _press(screen, "Enregistrer 1 opération")
        assert finance.asked[-1] == (
            "save_statement",
            (PartChoice("main", "Compte & courant", "EUR", {0: Decimal("-2.40")}),),
        )

    def test_only_the_surest_account_is_offered(self) -> None:
        card = Account("card", "Ma carte", "EUR", bank_id="b2")
        followed = Account("main", "Compte suivi", "EUR", bank_id="a1")
        screen, _finance = _review(_from_bank(_COFFEE, ids=("a1", "b2")), accounts=(card, followed))
        assert "Compte suivi" in shown_text(screen) and not _account_buttons(screen)
        _press(screen, "Enregistrer 1 opération")

    def test_what_the_bank_leaves_unclear_is_explained_and_never_ticked_alone(self) -> None:
        followed = Account("main", "Compte courant", "EUR", bank_id="a1")
        finance = two_months(accounts=(followed,))
        FakeConnection(finance, connected())
        finance.known[0, "main"] = ("changed", "new", "new")
        screen = open_screen(finance)
        no_currency = found(date(2026, 12, 4), "TAXI", "-15.00", LineDoubt.NO_CURRENCY)
        finance.show_statement(_given(_from_bank(_COFFEE, no_currency, _WAGES)))
        said = shown_text(screen)
        assert KNOWN_TEXTS["changed"] in said and DOUBT_TEXTS["no_currency"] in said
        _press(screen, "Enregistrer 1 opération")
        kept = {2: Decimal("2000.00")}
        assert finance.asked[-1] == (
            "save_statement",
            (PartChoice("main", "Compte courant", "EUR", kept),),
        )

    def test_an_operation_the_bank_withdrew_stays_unless_the_person_erases_it(self) -> None:
        screen, finance = _with_a_withdrawn_one()
        said = shown_text(screen)
        assert DOUBT_TEXTS["gone"] in said and KNOWN_TEXTS["gone"] in said
        # Elle est encore dans Iris : ni ajoutée, ni comptée dans ce qui arrive, ni à activer.
        assert "Compare avec" not in said
        assert "Argent sorti\n0,00 €" in said and "sera effacée" not in said
        toggle = named(screen, ToggleSwitch, "Garder CAFE DU PORT")
        assert toggle.isChecked()
        QTest.mouseClick(toggle, Qt.MouseButton.LeftButton)
        assert "1 opération sera effacée d'Iris." in shown_text(screen)
        _press(screen, "Enregistrer 1 opération")
        assert finance.asked[-1] == (
            "save_statement",
            (PartChoice("main", "Compte courant", "EUR", {1: Decimal("2000.00")}),),
        )

    def test_an_operation_the_bank_withdrew_can_be_the_only_question(self) -> None:
        screen, finance = _with_a_withdrawn_one(wages="saved")
        _press(screen, "Terminer")
        assert finance.asked[-1] == (
            "save_statement",
            (PartChoice("main", "Compte courant", "EUR", {0: Decimal("-2.40")}),),
        )

    def test_what_the_bank_withdrew_is_said_in_english(self) -> None:
        translator.set_language("en")
        screen, _finance = _with_a_withdrawn_one(withdrawn=2)
        for toggle in screen.findChildren(ToggleSwitch):
            if toggle.isVisibleTo(screen) and toggle.accessibleName().endswith("CAFE DU PORT"):
                QTest.mouseClick(toggle, Qt.MouseButton.LeftButton)
        said = shown_text(screen)
        assert "Your bank no longer gives this transaction" in said
        assert "2 transactions will be erased from Iris." in said

    def test_keeping_nothing_is_an_answer(self) -> None:
        followed = Account("main", "Compte courant", "EUR", bank_id="a1")
        screen, finance = _review(_from_bank(_LATER), accounts=(followed,))
        assert "1 ligne à vérifier est sans réponse : Iris ne te la montrera plus." in shown_text(
            screen
        )
        _press(screen, "Terminer")
        assert finance.asked == [
            ("save_statement", (PartChoice("main", "Compte courant", "EUR", {}),))
        ]

    def test_an_account_can_be_left_out(self) -> None:
        screen, finance = _review(
            _from_bank(_COFFEE, _LATER), _from_bank(_WAGES, ids=("b2",), name="Livret bleu")
        )
        assert len(_account_buttons(screen)) == 2
        _choose(_account_buttons(screen)[0], "Ne pas garder ce compte")
        said = shown_text(screen)
        # Ses lignes ne sont plus à vérifier, ni comptées comme refusées.
        assert "CAFE DU PORT" not in said and "à vérifier" not in said
        _choose(_account_buttons(screen)[1], "Livret (EUR)")
        _press(screen, "Enregistrer 1 opération")
        assert finance.asked == [
            (
                "save_statement",
                (
                    PartChoice("", "", "EUR", {}),
                    PartChoice("savings", "Livret", "EUR", {0: Decimal("2000.00")}),
                ),
            )
        ]

    @pytest.mark.parametrize("accounts", [(), (MAIN, SAVINGS)], ids=["seul", "avec d'autres"])
    def test_an_account_left_out_before_is_offered_with_nothing_ticked(
        self, accounts: Sequence[Account]
    ) -> None:
        screen, finance = _review(_from_bank(_COFFEE, _WAGES, was_left_out=True), accounts=accounts)
        assert _button(screen, "Compte").text().startswith("Ne pas garder ce compte")
        assert "CAFE DU PORT" not in shown_text(screen)
        _press(screen, "Terminer")
        assert finance.asked == [("save_statement", (PartChoice("", "", "EUR", {}),))]

    def test_an_account_left_out_before_can_be_taken_back(self) -> None:
        screen, finance = _review(_from_bank(_COFFEE, _WAGES, was_left_out=True))
        _choose(_button(screen, "Compte"), "Nouveau compte")
        _press(screen, "Enregistrer 2 opérations")
        kept = {0: Decimal("-2.40"), 1: Decimal("2000.00")}
        assert finance.asked == [
            ("save_statement", (PartChoice("", "Compte de dépôt", "EUR", kept),))
        ]

    def test_an_account_where_nothing_moved_is_still_created(self) -> None:
        screen, finance = _review(_from_bank(name="Livret bleu"), accounts=())
        _press(screen, "Terminer")
        assert finance.asked == [("save_statement", (PartChoice("", "Livret bleu", "EUR", {}),))]


class TestFileWithSeveralAccounts:
    """Un relevé de plusieurs comptes : l'un d'eux peut être laissé de côté."""

    def test_one_of_them_can_be_left_out(self) -> None:
        finance = two_months()
        screen = open_screen(finance)
        finance.usual[1] = "savings"
        finance.show_statement(statement(part(_COFFEE, name="1"), part(_WAGES, name="2")))
        pick(screen, "Compte", "Ne pas garder ce compte")
        _press(screen, "Enregistrer 1 opération")
        name, choices = finance.asked[-1]
        assert name == "save_statement" and isinstance(choices, tuple)
        assert choices[0] == PartChoice("", "", "EUR", {}) and choices[1].account == "savings"

    def test_leaving_everything_out_saves_nothing(self) -> None:
        finance = two_months()
        screen = open_screen(finance)
        finance.show_statement(statement(part(_COFFEE, name="1"), part(_WAGES, name="2")))
        for rank in range(2):
            _choose(_account_buttons(screen)[rank], "Ne pas garder ce compte")
        assert not shown_button(screen, "Enregistrer 0 opérations").isEnabled()

    def test_the_only_account_cannot_be(self) -> None:
        finance = two_months()
        screen = open_screen(finance)
        finance.show_statement(statement(part(_COFFEE)))
        assert "Ne pas garder ce compte" not in _offered(_button(screen, "Compte"))


class TestConsents:
    """La page « Consentements » : l'accord se donne et se retire là aussi."""

    @staticmethod
    def _page(finance: FakeFinance) -> HomeWindow:
        window = HomeWindow(finance=finance)
        window._navigate(SCREEN_CONSENTS)
        return window

    def test_it_is_only_there_with_a_key(self) -> None:
        assert BANK_TITLE not in shown_text(self._page(two_months()))

    def test_an_agreement_already_given_is_withdrawn_even_without_a_key(self) -> None:
        finance = two_months()
        FakeConnection(finance)
        finance.connection = None
        window = self._page(finance)
        assert BANK_TITLE in shown_text(window)
        _switches(window)[-1].toggled.emit(False)
        assert finance.asked == [("set_allowed", False)]

    @pytest.mark.parametrize("problem", BANK_NOT_CLOSED)
    def test_a_disconnection_left_to_finish_is_said_where_it_was_asked(self, problem: str) -> None:
        finance = two_months()
        connection = FakeConnection(finance)
        window = self._page(finance)
        finance.changed.connect(window.schedule_refresh)
        # Ce qui a empêché de se connecter ne regarde pas l'accord.
        connection.answer(problem="wrong_address")
        settle()
        assert BANK_PROBLEM_TEXTS["wrong_address"] not in shown_text(window)
        for is_allowed in (True, False):
            connection.answer(problem=problem, is_allowed=is_allowed)
            settle()
            assert BANK_PROBLEM_TEXTS[problem] in shown_text(window)
        connection.answer(problem=None)
        settle()
        assert BANK_PROBLEM_TEXTS[problem] not in shown_text(window)

    def test_it_is_given_and_withdrawn(self) -> None:
        finance = two_months()
        FakeConnection(finance, is_allowed=False)
        window = self._page(finance)
        assert BANK_AGREEMENT in shown_text(window)
        assert "tes banques sont déconnectées" in shown_text(window)
        for is_allowed in (True, False):
            # La dernière ligne de la page : celle qui vient d'être refaite.
            *_, switch = _switches(window)
            assert switch.isChecked() is not is_allowed
            switch.toggled.emit(is_allowed)
            assert finance.asked[-1] == ("set_allowed", is_allowed)
            assert _switches(window)[-1].isChecked() is is_allowed


def _switches(window: HomeWindow) -> list[ToggleSwitch]:
    settle()
    return [found for found in window.findChildren(ToggleSwitch) if found.isVisibleTo(window)]


def test_a_very_long_name_can_wrap() -> None:
    name = "x" * 60
    followed = Account("main", name, "EUR", bank_id="a1")
    screen, _finance = _review(_from_bank(_LATER), accounts=(followed,))
    assert breakable(name) in shown_text(screen)


def test_a_toggle_keeps_a_doubtful_line() -> None:
    followed = Account("main", "Compte courant", "EUR", bank_id="a1")
    screen, finance = _review(_from_bank(_LATER), accounts=(followed,))
    QTest.mouseClick(named(screen, ToggleSwitch, "Garder LOYER"), Qt.MouseButton.LeftButton)
    _press(screen, "Enregistrer 1 opération")
    assert finance.asked[-1] == (
        "save_statement",
        (PartChoice("main", "Compte courant", "EUR", {0: Decimal("-650.00")}),),
    )
