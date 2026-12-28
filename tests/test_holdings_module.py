"""Achats de la personne : leur fichier chiffré, et ce que la fenêtre d'Iris en sait."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from modules.portfolio.adapters import holdings_file
from modules.portfolio.adapters.holdings_feeds import HoldingsFeeds
from modules.portfolio.adapters.holdings_file import HoldingsFile, LockedHoldings
from modules.portfolio.entities.broker_statement import FileProblem
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.holding import Purchase
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.holdings import Holdings, HoldingsState
from shared.web_file import WebFile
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
    wave,
)
from tests._ideas import book, edition
from tests._statements import TODAY

_NOW = datetime(2026, 12, 26, 9, 30)

# ─── Le fichier ───────────────────────────────────────────────────────────────


def _bought() -> tuple[Purchase, ...]:
    return purchase(LVMH, 2.5, 612.3, name="LVMH é"), fund(day=None, currency="USD")


def test_purchases_come_back_exactly(tmp_path: Path) -> None:
    vault = FakeVault()
    HoldingsFile(tmp_path, vault).save(_bought())
    assert HoldingsFile(tmp_path, vault).load() == _bought()


def test_nothing_can_be_read_in_the_file(tmp_path: Path) -> None:
    vault = FakeVault()
    HoldingsFile(tmp_path, vault).save(_bought())
    (path,) = tmp_path.iterdir()
    content = path.read_bytes()
    (key,) = vault.secrets.values()
    for secret in (LVMH, "LVMH", "612.3", "quantity", key):
        assert secret.encode() not in content
    assert base64.b64decode(key) not in content


def test_two_identical_saves_do_not_look_alike(tmp_path: Path) -> None:
    file = HoldingsFile(tmp_path, FakeVault())
    contents = set()
    for _ in range(3):
        file.save(_bought())
        contents.add(next(tmp_path.iterdir()).read_bytes())
    assert len(contents) == 3


def test_someone_who_never_entered_anything_has_no_file_and_no_key(tmp_path: Path) -> None:
    vault = FakeVault()
    assert HoldingsFile(tmp_path, vault).load() == ()
    assert (list(tmp_path.iterdir()), vault.secrets) == ([], {})


def _silent(vault: FakeVault, path: Path) -> None:
    del path
    vault.is_answering = False


def _lost_key(vault: FakeVault, path: Path) -> None:
    del path
    vault.secrets.clear()


def _other_key(vault: FakeVault, path: Path) -> None:
    del path
    vault.secrets = dict.fromkeys(vault.secrets, base64.b64encode(bytes(32)).decode())


def _short_key(vault: FakeVault, path: Path) -> None:
    del path
    vault.secrets = dict.fromkeys(vault.secrets, "YWJj")


def _accented_key(vault: FakeVault, path: Path) -> None:
    del path
    vault.secrets = dict.fromkeys(vault.secrets, "é")


def _changed_byte(vault: FakeVault, path: Path) -> None:
    del vault
    content = bytearray(path.read_bytes())
    content[-1] ^= 1
    path.write_bytes(content)


def _cut(vault: FakeVault, path: Path) -> None:
    del vault
    path.write_bytes(path.read_bytes()[:25])


def _another_file(vault: FakeVault, path: Path) -> None:
    del vault
    path.write_text("autre chose")


@pytest.mark.parametrize(
    "damage",
    [
        _silent,
        _lost_key,
        _other_key,
        _short_key,
        _accented_key,
        _changed_byte,
        _cut,
        _another_file,
    ],
)
def test_a_file_that_does_not_open_is_neither_shown_nor_lost(
    tmp_path: Path, damage: Callable[[FakeVault, Path], None]
) -> None:
    vault = FakeVault()
    file = HoldingsFile(tmp_path, vault)
    file.save(_bought())
    (path,) = tmp_path.iterdir()
    damage(vault, path)
    before = path.read_bytes()
    with pytest.raises(LockedHoldings):
        file.load()
    assert path.read_bytes() == before


@pytest.mark.parametrize("damage", [_silent, _lost_key, _short_key, _accented_key])
def test_a_lost_key_is_never_replaced_while_the_file_exists(
    tmp_path: Path, damage: Callable[[FakeVault, Path], None]
) -> None:
    vault = FakeVault()
    file = HoldingsFile(tmp_path, vault)
    file.save(_bought())
    (path,) = tmp_path.iterdir()
    before = path.read_bytes()
    damage(vault, path)
    with pytest.raises(LockedHoldings):
        file.save([])
    assert path.read_bytes() == before


def test_without_a_vault_nothing_is_written_in_clear(tmp_path: Path) -> None:
    vault = FakeVault()
    vault.is_answering = False
    with pytest.raises(LockedHoldings):
        HoldingsFile(tmp_path, vault).save(_bought())
    assert list(tmp_path.iterdir()) == []


def test_a_disk_that_refuses_keeps_the_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vault = FakeVault()
    file = HoldingsFile(tmp_path, vault)
    file.save(_bought())

    def refuse(*_: object) -> None:
        raise OSError("disque plein")

    monkeypatch.setattr(Path, "replace", refuse)
    with pytest.raises(LockedHoldings):
        file.save([])
    assert file.load() == _bought()


def test_a_locked_file_is_set_aside_not_deleted(tmp_path: Path) -> None:
    vault = FakeVault()
    file = HoldingsFile(tmp_path, vault)
    file.save(_bought())
    before = next(tmp_path.iterdir()).read_bytes()
    file.set_aside(_NOW)
    assert file.load() == ()
    (kept,) = tmp_path.iterdir()
    assert (kept.name, kept.read_bytes()) == ("mon-portefeuille.20261226-093000.bin", before)
    file.set_aside(_NOW)  # Plus rien à mettre de côté : sans effet.


@pytest.mark.parametrize(
    "changes",
    [
        {"isin": "FR0000121015"},
        {"quantity": 0},
        {"quantity": -1},
        {"quantity": "2"},
        {"price": -1},
        {"kind": "autre"},
        {"day": "hier"},
        {"inconnu": 1},
    ],
)
def test_an_impossible_purchase_is_refused_even_with_the_right_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, changes: dict[str, object]
) -> None:
    file = HoldingsFile(tmp_path, FakeVault())
    write = holdings_file.plain
    with monkeypatch.context() as patch:
        # Écrit par un autre programme, qui ne vérifie rien.
        patch.setattr(file, "_read", lambda row: row)
        patch.setattr(
            holdings_file, "plain", lambda rows: [{**row, **changes} for row in write(rows)]
        )
        file.save(_bought()[:1])
    with pytest.raises(LockedHoldings):
        file.load()


# ─── Le module ────────────────────────────────────────────────────────────────


class _Site:
    """Fichiers en ligne, et la liste de ce qui a été demandé."""

    def __init__(self, files: Path | None) -> None:
        self.files = files
        self.asked: list[str] = []

    def download(self, address: str, max_bytes: int) -> WebFile | None:
        del max_bytes
        self.asked.append(address)
        if self.files is None:
            return None
        return WebFile(address, (self.files / address.rpartition("/")[2]).read_bytes())


@pytest.fixture
def online(tmp_path: Path) -> _Site:
    """Une édition avec les cours de deux titres et du fonds Monde."""
    prices = price_book(
        {WORLD: closes(wave(1)), LVMH: closes(wave(2)), APPLE: closes(wave(3))}, UNTIL
    )
    days = [week for week in prices.weeks]
    others = {name: 1.25 for name in Currency if name != Currency.EURO}
    rates = {day: {**others, "NOK": 11.5} for day in days}
    return _Site(edition(tmp_path / "online", book(), prices=prices, rates=rates))


def _holdings(
    folder: Path,
    site: _Site,
    vault: FakeVault | None = None,
    today: Callable[[], date] = lambda: TODAY,
    run: Callable[[Callable[[], None]], None] = lambda work: work(),
) -> Holdings:
    return Holdings(
        HoldingsFile(folder / "pc", vault or FakeVault()),
        HoldingsFeeds(folder / "copies", site.download),
        run=run,
        today=today,
    )


def _new(holdings: Holdings, isin: str = LVMH, **changes: object) -> Purchase:
    known: dict[str, object] = {
        "name": "LVMH",
        "kind": "share",
        "quantity": 2.0,
        "price": 100.0,
        "currency": "EUR",
        "day": date(2025, 12, 19),
        **changes,
    }
    return holdings.new_purchase(isin, **known)  # type: ignore[arg-type]


def test_an_empty_portfolio_downloads_nothing(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    holdings = _holdings(tmp_path, online)
    assert holdings.state is HoldingsState.READING
    holdings.open()
    assert (holdings.state, holdings.review, online.asked) == (HoldingsState.EMPTY, None, [])


def test_the_first_purchase_brings_the_prices_of_everything_followed(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    vault = FakeVault()
    holdings = _holdings(tmp_path, online, vault)
    holdings.open()
    assert holdings.add([_new(holdings)])
    assert holdings.state is HoldingsState.READY
    review = holdings.review
    assert review is not None and review.risk is not None
    assert review.valuation.lines[0].kind is SecurityKind.SHARE
    # Aucune adresse demandée ne dit ce que contient le portefeuille.
    assert online.asked and not any(LVMH in address for address in online.asked)
    # Au lancement suivant, les achats et les cours sont là sans Internet.
    again = _holdings(tmp_path, _Site(None), vault)
    again.open()
    assert again.purchases == holdings.purchases
    assert again.review == review


def test_the_calculation_follows_the_chosen_currency(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    chosen: list[tuple[Currency, float | None]] = [(Currency.EURO, 0.02)]
    holdings = _holdings(tmp_path, online)
    holdings.use_basis(lambda: chosen[0])
    holdings.open()
    holdings.add([_new(holdings)])
    first = holdings.review
    assert first is not None and first.risk is not None and first.risk.reward is not None
    assert holdings.review is first  # Pas recalculé à chaque affichage.
    chosen[0] = (Currency.YEN, None)
    second = holdings.review
    assert second is not None and second.risk is not None
    assert second.valuation.value == pytest.approx(first.valuation.value * 1.25)
    assert second.risk.reward is None


def test_a_purchase_can_be_corrected_and_removed(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    holdings = _holdings(tmp_path, online)
    holdings.open()
    first, second = _new(holdings), _new(holdings, APPLE)
    holdings.add([first, second])
    corrected = _new(holdings, quantity=3.0)
    holdings.add([corrected], replacing=first.key)
    assert holdings.purchases == (second, corrected)
    holdings.remove(second.key)
    assert holdings.purchases == (corrected,)
    holdings.remove(corrected.key)
    assert (holdings.state, holdings.review) == (HoldingsState.EMPTY, None)


def test_trying_a_purchase_saves_nothing(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    holdings = _holdings(tmp_path, online)
    assert holdings.simulate(purchase()) is None
    holdings.open()
    holdings.add([_new(holdings)])
    before = holdings.review
    after = holdings.simulate(_new(holdings, APPLE))
    assert before is not None and before.risk is not None
    assert after is not None and after.risk is not None
    # Deux titres sans lien : un pari devient deux.
    assert (before.risk.bets, after.risk.bets) == (1, 2)
    assert len(holdings.purchases) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"quantity": 0.0},
        {"quantity": float("nan")},
        {"price": -1.0},
        {"price": float("nan")},
        {"currency": "XYZ"},
        {"day": date(2026, 12, 27)},
        {"kind": "autre"},
        {"isin": "FR0000121015"},
    ],
)
def test_an_impossible_purchase_is_refused(
    qt_app: QApplication, tmp_path: Path, online: _Site, changes: dict[str, object]
) -> None:
    del qt_app
    holdings = _holdings(tmp_path, online)
    with pytest.raises(ValueError):
        _new(holdings, **changes)


def test_the_currencies_of_the_central_bank_can_be_paid(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    holdings = _holdings(tmp_path, online)
    assert holdings.currencies == tuple(Currency)
    holdings.open()
    holdings.add([_new(holdings)])
    assert holdings.currencies == (*Currency, "NOK")
    assert "Source: ECB statistics." in holdings.notices


def test_prices_that_do_not_come_are_asked_again(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    files, online.files = online.files, None
    holdings = _holdings(tmp_path, online)
    holdings.open()
    assert holdings.add([_new(holdings)])
    assert (holdings.state, holdings.review) == (HoldingsState.NO_PRICES, None)
    online.files = files
    holdings.open()
    assert holdings.state is HoldingsState.READY


def test_prices_are_asked_once_a_day(qt_app: QApplication, tmp_path: Path, online: _Site) -> None:
    del qt_app
    day = [TODAY]
    holdings = _holdings(tmp_path, online, today=lambda: day[0])
    holdings.open()
    holdings.add([_new(holdings)])
    asked = len(online.asked)
    holdings.open()
    holdings.add([_new(holdings, APPLE)])
    assert len(online.asked) == asked
    day[0] = date(2026, 12, 27)
    holdings.open()
    assert len(online.asked) > asked


def test_an_unexpected_error_does_not_stop_the_next_try(
    qt_app: QApplication, tmp_path: Path, online: _Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    del qt_app

    def run(work: Callable[[], None]) -> None:
        try:
            work()
        except RuntimeError:
            pass  # Comme dans un fil à part : l'erreur s'y arrête.

    def fail(*_: object) -> None:
        raise RuntimeError("imprévu")

    holdings = _holdings(tmp_path, online, run=run)
    holdings.open()
    with monkeypatch.context() as patch:
        patch.setattr(HoldingsFeeds, "refresh", fail)
        holdings.add([_new(holdings)])
    assert holdings.state is HoldingsState.NO_PRICES
    holdings.open()
    assert holdings.state is HoldingsState.READY


def test_a_locked_portfolio_shows_nothing_and_accepts_nothing(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    vault = FakeVault()
    first = _holdings(tmp_path, online, vault)
    first.open()
    first.add([_new(first)])
    vault.is_answering = False
    holdings = _holdings(tmp_path, online, vault)
    holdings.open()
    assert (holdings.state, holdings.purchases) == (HoldingsState.LOCKED, ())
    assert not holdings.add([_new(holdings)])
    # Le coffre répond à nouveau au lancement suivant : tout est encore là.
    vault.is_answering = True
    later = _holdings(tmp_path, online, vault)
    later.open()
    assert later.purchases == first.purchases


def test_starting_over_keeps_the_old_file(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    vault = FakeVault()
    first = _holdings(tmp_path, online, vault)
    first.open()
    first.add([_new(first)])
    vault.secrets.clear()
    holdings = _holdings(tmp_path, online, vault)
    holdings.open()
    assert holdings.start_over()
    assert holdings.state is HoldingsState.EMPTY
    assert holdings.add([_new(holdings)])
    assert len(list((tmp_path / "pc").iterdir())) == 2


def test_a_very_long_name_does_not_lock_the_portfolio(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    """Un relevé peut donner un nom de 263 caractères, que la lecture refuserait ensuite."""
    del qt_app
    vault = FakeVault()
    first = _holdings(tmp_path, online, vault)
    first.open()
    assert first.add([_new(first, name="Fonds " * 43 + "Monde")])
    later = _holdings(tmp_path, online, vault)
    later.open()
    assert later.state is not HoldingsState.LOCKED
    (kept,) = later.purchases
    assert (len(kept.name), kept.name[-1]) == (200, "…")


def test_what_could_not_be_read_again_never_replaces_the_file(tmp_path: Path) -> None:
    file = HoldingsFile(tmp_path, FakeVault())
    file.save(_bought())
    with pytest.raises(LockedHoldings):
        file.save([purchase(LVMH, name="x" * 201)])
    assert file.load() == _bought()


def test_a_file_held_for_a_moment_is_tried_again(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    vault = FakeVault()
    first = _holdings(tmp_path, online, vault)
    first.open()
    first.add([_new(first)])
    vault.is_answering = False
    holdings = _holdings(tmp_path, online, vault)
    holdings.open()
    assert holdings.state is HoldingsState.LOCKED
    vault.is_answering = True
    holdings.open()
    assert holdings.purchases == first.purchases
    assert holdings.state is not HoldingsState.LOCKED


def test_a_statement_is_read_without_saving_anything(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    path = tmp_path / "releve.csv"
    path.write_text(f"ISIN;Quantité;PRU;Devise\n{LVMH};3;612,30;EUR\n", encoding="utf-8")
    holdings = _holdings(tmp_path, online)
    holdings.open()
    holdings.read_file(path)
    assert holdings.statement is not None
    assert [line.isin for line in holdings.statement.lines] == [LVMH]
    assert (holdings.purchases, holdings.is_reading_file) == ((), False)
    holdings.forget_file()
    assert holdings.statement is None


@pytest.mark.parametrize(
    ("name", "content", "expected"),
    [
        ("vide.csv", "Nom;Montant\nLoyer;700\n", FileProblem.NO_ISIN),
        ("releve.doc", "x", FileProblem.UNSUPPORTED),
    ],
)
def test_a_statement_that_gives_nothing_says_why(
    qt_app: QApplication,
    tmp_path: Path,
    online: _Site,
    name: str,
    content: str,
    expected: FileProblem,
) -> None:
    del qt_app
    (tmp_path / name).write_text(content, encoding="utf-8")
    holdings = _holdings(tmp_path, online)
    holdings.open()
    holdings.read_file(tmp_path / name)
    assert (holdings.statement, holdings.file_problem) == (None, expected)


def test_a_damaged_edition_keeps_the_copy_of_the_day_before(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    vault = FakeVault()
    first = _holdings(tmp_path, online, vault)
    first.open()
    first.add([_new(first)])
    assert online.files is not None
    for path in online.files.iterdir():
        if "manifest" in path.name:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            path.write_text(json.dumps(manifest)[:-20], encoding="utf-8")
    again = _holdings(tmp_path, online, vault)
    again.open()
    assert again.review == first.review


def test_purchases_are_worth_what_their_latest_price_says(
    qt_app: QApplication, tmp_path: Path, online: _Site
) -> None:
    del qt_app
    holdings = _holdings(tmp_path, online)
    holdings.open()
    bought = _new(holdings)
    holdings.add([bought, replace(bought, key="autre", quantity=1.0)])
    review = holdings.review
    assert review is not None
    assert review.valuation.value == pytest.approx(3 * closes(wave(2))[-1], rel=1e-4)
