"""Pourquoi la personne a un titre : ce qui est gardé, ce qui est comparé, et qui peut le lire."""

from __future__ import annotations

import inspect
import json
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QScrollArea

import iris_mcp
from modules.portfolio import iris_tools
from modules.portfolio.adapters.holdings_file import HoldingsFile, NotesFile
from modules.portfolio.entities import note as note_entity
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.note import Note
from modules.portfolio.notes import Notes
from modules.portfolio.portfolio import Portfolio
from modules.portfolio.use_cases.explain_price import known_statement
from modules.portfolio.use_cases.follow_note import follow_note
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.launcher import holdings_page, note_card
from shared.launcher.company_brief import write_company_brief
from shared.launcher.company_page import CompanyPage
from shared.launcher.company_report import report_html
from shared.launcher.company_texts import CompanyTexts
from shared.launcher.holdings_page import HoldingsPage
from shared.launcher.note_card import NoteForm
from shared.module_status import ModuleStatus
from shared.security import sealed_file
from shared.security.sealed_file import LockedFile
from shared.ui_theme.theme import theme_manager
from tests._companies import APPLE as APPLE_NUMBER
from tests._companies import COMPANIES
from tests._holdings import (
    APPLE,
    LVMH,
    UNTIL,
    WORLD,
    FakeVault,
    closes,
    fund,
    price_book,
    purchase,
    rate_book,
    wave,
)
from tests._ideas import book, edition
from tests._portfolio import shown_button, shown_text, started_portfolio
from tests._securities import securities_edition
from tests._statements import TODAY

_WHY, _DOUBT = "Ses ventes grandissent vite.", "Deux trimestres de suite en baisse."
_WRITTEN = date(2026, 6, 19)
_NOTE = Note(LVMH, _WHY, _DOUBT, _WRITTEN, _WRITTEN)


# ─── Le fichier ───────────────────────────────────────────────────────────────


class TestFile:
    """Ces phrases disent ce que quelqu'un possède et pense : elles sont illisibles sans la clé."""

    def test_they_come_back_exactly(self, tmp_path: Path) -> None:
        vault, notes = FakeVault(), (_NOTE, replace(_NOTE, isin=APPLE, why=""))
        NotesFile(tmp_path, vault).save(notes)
        assert NotesFile(tmp_path, vault).load() == notes

    def test_nothing_can_be_read_in_the_file(self, tmp_path: Path) -> None:
        NotesFile(tmp_path, FakeVault()).save((_NOTE,))
        (path,) = tmp_path.iterdir()
        content = path.read_bytes()
        for secret in (LVMH, "ventes", "trimestres", "2026"):
            assert secret.encode() not in content

    def test_purchases_and_notes_have_two_files_and_two_keys(self, tmp_path: Path) -> None:
        vault = FakeVault()
        HoldingsFile(tmp_path, vault).save((purchase(),))
        NotesFile(tmp_path, vault).save((_NOTE,))
        assert len(set(vault.secrets.values())) == 2
        # Un fichier mis à la place de l'autre n'est jamais lu.
        (tmp_path / "mes-raisons.bin").replace(tmp_path / "mon-portefeuille.bin")
        with pytest.raises(LockedFile):
            HoldingsFile(tmp_path, vault).load()

    @pytest.mark.parametrize(
        "changes",
        [
            {"isin": "FR0000121015"},
            {"why": "", "doubt": ""},
            {"why": "x" * 201},
            {"why": None},
            {"checked_on": "2026-06-18"},
            {"written_on": "hier"},
            {"inconnu": 1},
        ],
        ids=["code", "vide", "trop long", "sans texte", "relue avant", "date", "champ"],
    )
    def test_an_impossible_note_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, changes: dict[str, object]
    ) -> None:
        file = NotesFile(tmp_path, FakeVault())
        write = sealed_file.plain
        with monkeypatch.context() as patch:
            # Écrit par un autre programme, qui ne vérifie rien.
            patch.setattr(file, "_read", lambda row: row)
            patch.setattr(
                sealed_file, "plain", lambda rows: [{**row, **changes} for row in write(rows)]
            )
            file.save((_NOTE,))
        with pytest.raises(LockedFile):
            file.load()


class TestPrivacy:
    """Écrit sur l'écran : aucune IA ne les lit. Claude, même relié, non plus."""

    def test_the_program_that_claude_starts_cannot_open_them(self) -> None:
        for module in (iris_mcp, iris_tools):
            assert "Notes" not in inspect.getsource(module)

    def test_a_note_never_shows_its_text_in_a_log(self) -> None:
        assert _WHY not in repr(_NOTE)
        assert _DOUBT not in repr(_NOTE)


# ─── Ce que le cours a fait depuis ────────────────────────────────────────────


class TestFollow:
    """Le cours d'aujourd'hui, face à celui du jour où la raison a été écrite."""

    def _prices(self, **changes: Any) -> Any:
        rising = [100.0] * 39 + [120.0] * 26
        return price_book({LVMH: rising, WORLD: [100.0] * 39 + [110.0] * 26, **changes})

    def test_the_change_is_counted_from_the_day_it_was_written(self) -> None:
        prices = self._prices()
        since = prices.weeks[38]
        note = replace(_NOTE, written_on=since, checked_on=since)
        found = follow_note(note, prices, rate_book(), Currency.EURO, UNTIL)
        assert found.own == pytest.approx(0.2)
        assert found.world == pytest.approx(0.1)
        # Écrite une semaine après la hausse : rien n'a bougé depuis.
        later = replace(note, written_on=prices.weeks[40])
        assert follow_note(later, prices, rate_book(), Currency.EURO, UNTIL).own == 0

    def test_it_is_counted_in_the_currency_of_the_reader(self) -> None:
        prices = self._prices()
        since = prices.weeks[38]
        rates = rate_book(USD=lambda day: 1.0 if day <= since else 1.1)
        note = replace(_NOTE, written_on=since, checked_on=since)
        found = follow_note(note, prices, rates, Currency.DOLLAR, UNTIL)
        assert found.own == pytest.approx(1.2 * 1.1 - 1)

    @pytest.mark.parametrize(
        ("days", "is_known"), [(0, False), (6, False), (7, True)], ids=["ce jour", "6 j", "7 j"]
    )
    def test_the_first_days_tell_nothing(self, days: int, is_known: bool) -> None:
        written = UNTIL - timedelta(days=days)
        note = replace(_NOTE, written_on=written, checked_on=written)
        found = follow_note(note, self._prices(), rate_book(), Currency.EURO, UNTIL)
        assert (found.own is not None) is is_known

    def test_a_security_without_a_price_gives_no_number(self) -> None:
        note = replace(_NOTE, isin=APPLE)
        found = follow_note(note, self._prices(), rate_book(), Currency.EURO, UNTIL)
        assert found.own is None
        assert found.world is not None

    @pytest.mark.parametrize(("days", "is_stale"), [(183, False), (184, True)])
    def test_after_six_months_it_is_time_to_read_it_again(self, days: int, is_stale: bool) -> None:
        note = replace(_NOTE, checked_on=TODAY - timedelta(days=days))
        found = follow_note(note, self._prices(), rate_book(), Currency.EURO, TODAY)
        assert found.is_stale is is_stale


# ─── Le module ────────────────────────────────────────────────────────────────


def _notes(folder: Path, vault: FakeVault, today: date = TODAY) -> Notes:
    notes = Notes(NotesFile(folder, vault), run=lambda work: work(), today=lambda: today)
    notes.open()
    return notes


class TestNotes:
    """Écrire, corriger, relire, effacer."""

    def test_a_correction_keeps_the_first_day(self, qt_app: QApplication, tmp_path: Path) -> None:
        del qt_app
        vault = FakeVault()
        assert _notes(tmp_path, vault, _WRITTEN).write(LVMH, f"  {_WHY}\n", _DOUBT)
        later = _notes(tmp_path, vault)
        assert later.find(LVMH) == _NOTE
        assert later.write(LVMH, "Autre raison.", "")
        changed = _notes(tmp_path, vault).find(LVMH)
        # Sans cela, changer d'histoire remettrait le compteur à zéro.
        assert changed == Note(LVMH, "Autre raison.", "", _WRITTEN, TODAY)

    def test_reading_it_again_changes_only_that_day(
        self, qt_app: QApplication, tmp_path: Path
    ) -> None:
        del qt_app
        vault = FakeVault()
        _notes(tmp_path, vault, _WRITTEN).write(LVMH, _WHY, _DOUBT)
        notes = _notes(tmp_path, vault)
        assert notes.confirm(LVMH)
        assert notes.find(LVMH) == replace(_NOTE, checked_on=TODAY)
        assert not notes.confirm(APPLE)

    def test_two_empty_texts_erase_it(self, qt_app: QApplication, tmp_path: Path) -> None:
        del qt_app
        vault = FakeVault()
        notes = _notes(tmp_path, vault)
        notes.write(LVMH, _WHY, "")
        assert notes.write(LVMH, " ", "")
        assert _notes(tmp_path, vault).find(LVMH) is None

    def test_a_vault_that_refuses_changes_nothing(
        self, qt_app: QApplication, tmp_path: Path
    ) -> None:
        del qt_app
        vault = FakeVault()
        notes = _notes(tmp_path, vault)
        vault.is_answering = False
        assert not notes.write(LVMH, _WHY, "")
        assert notes.find(LVMH) is None

    def test_a_lost_key_erases_nothing(self, qt_app: QApplication, tmp_path: Path) -> None:
        del qt_app
        _notes(tmp_path, FakeVault()).write(LVMH, _WHY, "")
        before = (tmp_path / "mes-raisons.bin").read_bytes()
        notes = _notes(tmp_path, FakeVault())
        assert notes.is_unreadable
        assert notes.find(LVMH) is None
        notes.forget({LVMH})
        assert (tmp_path / "mes-raisons.bin").read_bytes() == before
        assert notes.write(APPLE, _WHY, "")
        assert not notes.is_unreadable
        kept = [path.read_bytes() for path in tmp_path.iterdir()]
        assert len(kept) == 2
        assert before in kept

    @pytest.mark.parametrize("is_opened_again", [True, False])
    def test_a_file_held_for_a_moment_loses_nothing(
        self, qt_app: QApplication, tmp_path: Path, is_opened_again: bool
    ) -> None:
        del qt_app
        vault = FakeVault()
        _notes(tmp_path, vault).write(LVMH, _WHY, _DOUBT)
        vault.is_answering = False
        notes = _notes(tmp_path, vault)
        assert notes.is_unreadable
        vault.is_answering = True
        if is_opened_again:
            notes.open()
            assert (notes.is_unreadable, notes.find(LVMH) is None) == (False, False)
        assert notes.write(APPLE, _WHY, "")
        again = _notes(tmp_path, vault)
        assert None not in (again.find(LVMH), again.find(APPLE))
        assert len(list(tmp_path.iterdir())) == 1

    def test_nothing_is_saved_before_they_are_read(
        self, qt_app: QApplication, tmp_path: Path
    ) -> None:
        del qt_app
        vault = FakeVault()
        _notes(tmp_path, vault).write(LVMH, _WHY, "")
        early = Notes(NotesFile(tmp_path, vault), run=lambda _: None, today=lambda: TODAY)
        early.open()
        # Enregistrer maintenant effacerait celles qui n'ont pas encore été lues.
        assert not early.write(APPLE, _WHY, "")
        early.forget({LVMH})
        assert _notes(tmp_path, vault).find(LVMH) is not None


# ─── L'écran ──────────────────────────────────────────────────────────────────


Make = Callable[..., Portfolio]


@pytest.fixture
def make(qt_app: QApplication, tmp_path: Path) -> Iterator[Make]:
    """Un vrai module, avec LVMH, Apple, leurs cours et les comptes d'Apple."""
    del qt_app
    made: list[Portfolio] = []

    def _make(today: date = TODAY, vault: FakeVault | None = None) -> Portfolio:
        known = price_book({WORLD: closes(wave(1)), LVMH: closes(wave(2)), APPLE: closes(wave(3))})
        units = {**dict.fromkeys(Currency, 1.25), "EUR": 1.0}
        module = started_portfolio(
            tmp_path / "pc",
            edition(
                tmp_path / f"robot{len(made)}",
                book(),
                prices=known,
                rates={week: units for week in known.weeks},
                companies=COMPANIES,
            ),
            today=today,
            vault=vault,
            securities=securities_edition(tmp_path / f"list{len(made)}"),
        )
        module.companies.open()
        made.append(module)
        return module

    yield _make
    for module in made:
        module.stop()
    translator.set_language(DEFAULT_LANGUAGE)


def _page(module: Portfolio) -> HoldingsPage:
    return HoldingsPage(theme_manager.current, module, on_title=print)


def _buttons(page: HoldingsPage) -> list[str]:
    return [found.text() for found in page.findChildren(QPushButton) if found.isVisibleTo(page)]


def _fields(page: HoldingsPage) -> tuple[QLineEdit, QLineEdit]:
    (form,) = [f for f in page.findChildren(NoteForm) if f.isVisibleTo(page)]
    why, doubt = form.findChildren(QLineEdit)
    return why, doubt


class TestPage:
    """Dans « Ton portefeuille »."""

    def test_from_the_button_to_the_reason(self, make: Make) -> None:
        module = make()
        assert module.holdings.add([purchase(LVMH, name="LVMH"), fund()])
        page = _page(module)
        assert shown_text(page).count("Écrit le") == 0
        shown_button(page, "Écrire pourquoi").click()
        why, doubt = _fields(page)
        why.setText(_WHY)
        doubt.setText(_DOUBT)
        shown_button(page, "Enregistrer").click()
        text = shown_text(page)
        assert f"« {_WHY} »" in text
        assert f"Ce qui te ferait changer d'avis : « {_DOUBT} »" in text
        # Écrite aujourd'hui : aucun mouvement n'est affiché comme un résultat.
        assert "Trop tôt, ou pas de cours" in text
        assert not [form for form in page.findChildren(NoteForm) if form.isVisibleTo(page)]
        # L'autre titre propose encore d'en écrire une.
        assert shown_button(page, "Écrire pourquoi")

    def test_months_later_the_facts_are_next_to_it(self, make: Make) -> None:
        vault = FakeVault()
        early = make(today=date(2026, 3, 20), vault=vault)
        early.holdings.add([purchase(LVMH, name="LVMH", entered_on=date(2026, 3, 20))])
        early.holdings.notes.write(LVMH, _WHY, _DOUBT)
        page = _page(make(vault=vault))
        text = shown_text(page)
        assert "Écrit le 20 mars 2026. Depuis, son cours :" in text
        assert "pour un fonds Monde" in text
        assert "Relue pour la dernière fois le 20 mars 2026. Est-ce toujours vrai ?" in text
        shown_button(page, "Toujours vrai").click()
        assert "Est-ce toujours vrai ?" not in shown_text(page)
        assert "Écrit le 20 mars 2026." in shown_text(page)

    def test_it_can_be_corrected_and_erased(self, make: Make) -> None:
        module = make()
        module.holdings.add([purchase(LVMH, name="LVMH")])
        module.holdings.notes.write(LVMH, _WHY, _DOUBT)
        page = _page(module)
        shown_button(page, "Modifier").click()
        why, doubt = _fields(page)
        assert (why.text(), doubt.text()) == (_WHY, _DOUBT)
        shown_button(page, "Effacer").click()
        assert module.holdings.notes.find(LVMH) is None
        assert _WHY not in shown_text(page)

    def test_a_fresh_reason_has_nothing_to_confirm(self, make: Make) -> None:
        module = make()
        module.holdings.add([purchase(LVMH, name="LVMH")])
        module.holdings.notes.write(LVMH, _WHY, "")
        assert "Toujours vrai" not in _buttons(_page(module))

    def test_a_long_portfolio_does_not_become_a_long_list(self, make: Make) -> None:
        module = make()
        codes = [LVMH, APPLE, WORLD, "FR0000120271", "FR0000120321", "US5949181045"]
        module.holdings.add([purchase(code, name=f"Titre {n}") for n, code in enumerate(codes)])
        module.holdings.notes.write(codes[-1], _WHY, "")
        page = _page(module)
        # Celui qui a une raison, puis trois qui n'en ont pas.
        assert (_buttons(page).count("Modifier"), _buttons(page).count("Écrire pourquoi")) == (1, 3)
        shown_button(page, "Voir les 6 titres").click()
        assert _buttons(page).count("Écrire pourquoi") == 5

    def _scrolled(self, module: Portfolio, qt_app: QApplication) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.resize(900, 400)
        area.setWidget(_page(module))
        area.show()
        qt_app.processEvents()
        area.verticalScrollBar().setValue(area.verticalScrollBar().maximum())
        return area

    def test_a_click_does_not_move_the_page(self, make: Make, qt_app: QApplication) -> None:
        vault, day = FakeVault(), date(2026, 3, 20)
        early = make(today=day, vault=vault)
        early.holdings.add([purchase(LVMH, name="LVMH", entered_on=day)])
        early.holdings.notes.write(LVMH, _WHY, _DOUBT)
        module = make(vault=vault)
        area = self._scrolled(module, qt_app)
        page, bar = area.widget(), area.verticalScrollBar()
        assert isinstance(page, HoldingsPage)
        bar.setValue(bar.maximum() // 2)
        before = bar.value()
        assert before > 0
        for act in (module.holdings.changed.emit, shown_button(page, "Toujours vrai").click):
            act()
            for _ in range(3):
                qt_app.processEvents()
            assert bar.value() == before
        area.close()

    def test_the_form_is_brought_into_view(self, make: Make, qt_app: QApplication) -> None:
        module = make()
        module.holdings.add([purchase(LVMH, name="LVMH"), purchase(APPLE, name="Apple")])
        area = self._scrolled(module, qt_app)
        page = area.widget()
        assert isinstance(page, HoldingsPage)
        shown_button(page, "Écrire pourquoi").click()
        for _ in range(3):
            qt_app.processEvents()
        assert page.focusWidget() is _fields(page)[0]
        (form,) = [found for found in page.findChildren(NoteForm) if found.isVisibleTo(page)]
        top = form.mapTo(area.viewport(), QPoint(0, 0)).y()
        assert 0 <= top < area.viewport().height()
        # Un seul formulaire à la fois : les autres boutons attendent.
        assert not shown_button(page, "Écrire pourquoi").isEnabled()
        area.close()

    def test_a_vault_that_refuses_is_said_and_keeps_what_was_typed(self, make: Make) -> None:
        vault = FakeVault()
        module = make(vault=vault)
        module.holdings.add([purchase(LVMH, name="LVMH")])
        page = _page(module)
        shown_button(page, "Écrire pourquoi").click()
        why, _ = _fields(page)
        why.setText(_WHY)
        vault.is_answering = False
        shown_button(page, "Enregistrer").click()
        assert "Iris n'a pas pu l'enregistrer" in shown_text(page)
        assert _fields(page)[0].text() == _WHY

    def test_new_prices_do_not_erase_what_is_being_typed(self, make: Make) -> None:
        module = make()
        module.holdings.add([purchase(LVMH, name="LVMH")])
        page = _page(module)
        shown_button(page, "Écrire pourquoi").click()
        _fields(page)[0].setText("Une phrase à moitié")
        module.holdings.changed.emit()
        assert _fields(page)[0].text() == "Une phrase à moitié"

    def test_selling_everything_forgets_it(self, make: Make) -> None:
        module = make()
        bought = purchase(LVMH, name="LVMH")
        second = purchase(LVMH, 2, name="LVMH")
        module.holdings.add([bought, second])
        module.holdings.notes.write(LVMH, _WHY, "")
        module.holdings.remove(bought.key)
        assert module.holdings.notes.find(LVMH) is not None
        module.holdings.remove(second.key)
        assert module.holdings.notes.find(LVMH) is None

    def test_starting_over_keeps_the_reasons_for_later(self, make: Make) -> None:
        module = make()
        holdings = module.holdings
        bought = (purchase(LVMH, name="LVMH"), purchase(APPLE, name="Apple"))
        assert holdings.add(bought)
        assert holdings.notes.write(LVMH, _WHY, "") and holdings.notes.write(APPLE, _WHY, "")
        assert holdings.start_over()
        # Entrer à nouveau LVMH ne doit pas effacer ce qui est écrit sur Apple.
        assert holdings.add(bought[:1])
        assert holdings.notes.find(LVMH) and holdings.notes.find(APPLE)

    def test_removing_the_last_purchase_warns_about_the_reason(
        self, make: Make, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        module = make()
        asked: list[str] = []

        def refuse(_parent: object, _title: str, question: str, *_: str, **__: bool) -> bool:
            asked.append(question)
            return False

        monkeypatch.setattr(holdings_page, "confirm", refuse)
        first = purchase(LVMH, name="LVMH")
        module.holdings.add([first])
        page = _page(module)
        page._remove(first)
        module.holdings.notes.write(LVMH, _WHY, "")
        page._remove(first)
        module.holdings.add([replace(first, key="autre")])
        page._remove(first)
        assert ["sera effacé aussi" in question for question in asked] == [False, True, False]

    def test_text_that_looks_like_code_stays_text(self, make: Make) -> None:
        module = make()
        module.holdings.add([purchase(LVMH, name="LVMH")])
        module.holdings.notes.write(LVMH, "<b>gras</b> {own}", "")
        labels = [label.text() for label in _page(module).findChildren(QLabel)]
        assert "« <b>gras</b> {own} »" in labels

    def test_the_longest_text_is_the_same_everywhere(self) -> None:
        assert note_card.LONGEST_NOTE == note_entity.LONGEST_NOTE


def _sheet(module: Portfolio) -> Mapping[str, Any]:
    module.companies.show(APPLE)
    sheet = module.companies.sheet
    assert sheet is not None
    assert sheet.status is ModuleStatus.RUNNING
    return sheet.document


class TestCompany:
    """Sur la fiche de la société : ses comptes d'alors, et ceux d'aujourd'hui."""

    def _open(self, module: Portfolio) -> CompanyPage:
        return CompanyPage(
            theme_manager.current,
            module.companies,
            APPLE,
            on_back=lambda: None,
            holdings=module.holdings,
        )

    def test_accounts_then_and_now(self, make: Make) -> None:
        vault, day = FakeVault(), date(2026, 3, 20)
        early = make(today=day, vault=vault)
        early.holdings.add([purchase(APPLE, name="Apple", entered_on=day)])
        early.holdings.notes.write(APPLE, _WHY, _DOUBT)
        module = make(vault=vault)
        document = _sheet(module)
        earlier = module.companies.look_back(day)
        assert earlier is not None
        assert earlier["period"]["end"] < document["company_overview"]["period"]["end"]
        rows, period = CompanyTexts(document, earlier).since()
        assert rows
        assert "Comptes connus ce jour-là" in period
        text = shown_text(self._open(module))
        for part in ("Ta raison de l'avoir", _WHY, _DOUBT, "Ce jour-là", rows[0][0], rows[0][1]):
            assert part.replace("\u202f", " ") in text

    def test_no_accounts_since(self, make: Make) -> None:
        module = make()
        module.holdings.add([purchase(APPLE, name="Apple")])
        module.holdings.notes.write(APPLE, _WHY, "")
        document = _sheet(module)
        rows, period = CompanyTexts(document, module.companies.look_back(TODAY)).since()
        assert (rows, period) == ([], "Aucun nouveau compte n'est sorti depuis.")

    def test_no_accounts_were_known_that_day(self, make: Make) -> None:
        module = make()
        document = _sheet(module)
        assert module.companies.look_back(date(2001, 1, 1)) is None
        rows, period = CompanyTexts(document, None).since()
        assert rows == []
        assert "ne connaît pas" in period

    def test_without_a_reason_the_sheet_is_as_before(self, make: Make) -> None:
        module = make()
        module.holdings.add([purchase(APPLE, name="Apple")])
        _sheet(module)
        assert "Ta raison de l'avoir" not in shown_text(self._open(module))

    def test_neither_the_pdf_nor_the_ai_receives_it(self, make: Make) -> None:
        module = make()
        module.holdings.add([purchase(APPLE, name="Apple")])
        module.holdings.notes.write(APPLE, _WHY, _DOUBT)
        document = _sheet(module)
        written = [
            json.dumps(document, ensure_ascii=False),
            report_html(CompanyTexts(document), ()),
            *write_company_brief(document, ()),
        ]
        for text in written:
            assert _WHY not in text
            assert _DOUBT not in text

    def test_only_reports_already_out_are_used(self, make: Make) -> None:
        module = make()
        module.companies.show(APPLE_NUMBER)
        sheet = module.companies.sheet
        assert sheet is not None
        assert sheet.profile is not None
        history, currency = sheet.profile.history, sheet.profile.statement.currency
        latest = history.years[0]
        eve = latest.filing.published - timedelta(days=1)
        known = known_statement(history, currency, eve)
        assert known is not None
        assert known.end < latest.end


@pytest.mark.parametrize("language", ["en"])
def test_in_english(make: Make, language: str) -> None:
    module = make()
    module.holdings.add([purchase(LVMH, name="LVMH"), purchase(APPLE, name="Apple")])
    module.holdings.notes.write(LVMH, "Sales", "")
    translator.set_language(language)
    text = shown_text(_page(module))
    for part in ("Why you hold them", "“Sales”", "Too early, or no price"):
        assert part in text
