"""Ce qu'Iris devine d'un commerce que les mots de son libellé ne disent pas.

Les libellés sont inventés. Les enseignes connues ne servent qu'à essayer le guide livré.
"""

from __future__ import annotations

import json
import logging
import lzma
from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from modules.finance_tracker.adapters.shop_guide import (
    GUIDE_FILE,
    HEADER_BYTES,
    IDEA_FLOORS,
    ShopGuideFile,
    load_shop_guide,
)
from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.ledger import Correction, Ledger
from modules.finance_tracker.entities.operation import Account
from modules.finance_tracker.use_cases.category_rules import recognise
from modules.finance_tracker.use_cases.classify import classify, list_guessed, list_unsorted
from modules.finance_tracker.use_cases.edit_ledger import accept_guesses
from modules.finance_tracker.use_cases.guess_shops import (
    guess_shops,
    left_to_accept,
    name_key,
    name_pieces,
    propose,
)
from modules.finance_tracker.use_cases.name_merchant import read_label
from shared.bookkeeping import UnsortedMerchant
from shared.module_status import ModuleStatus
from tests._finance import MAIN, TODAY, ledger, operation
from tests._finance_desk import Desk, keep_new

_PIECES = 4096
_OUTINGS, _SHOPPING = Category.OUTINGS, Category.SHOPPING


class _Guide:
    """Un guide qui connaît quelques noms, hésite sur d'autres, et retient ce qu'on lui demande."""

    def __init__(self, ideas: Mapping[str, Category] | None = None, **known: Category) -> None:
        self.known, self.ideas, self.asked = known, ideas or {}, list[str]()

    def category_of(self, words: tuple[str, ...]) -> Category | None:
        self.asked.append(" ".join(words))
        return self.known.get("_".join(words))

    def idea_of(self, words: tuple[str, ...]) -> Category | None:
        return self.ideas.get(" ".join(words))


def _guess(book: Ledger, guide: _Guide) -> dict[str, Category]:
    return guess_shops(book, classify(book), guide)


# ─── Ce qui se devine ─────────────────────────────────────────────────────────


def test_only_an_unknown_purchase_is_guessed() -> None:
    guide = _Guide(zorglubar=_OUTINGS, martin_paul=_SHOPPING, lydia_martin_paul=Category.HEALTH)
    book = ledger(
        operation(TODAY, "CARTE 12/12/26 ZORGLUBAR CB*1234", "-21", key="card"),
        operation(TODAY, "ZORGLUBAR", "-9", key="bare"),
        operation(TODAY, "AVOIR CARTE ZORGLUBAR", "5", key="refund"),
        operation(TODAY, "REMBOURSEMENT ZORGLUBAR", "9", key="given_back"),
        operation(TODAY, "CARTE MIRLITON", "-5", key="unknown"),
        # Une personne, un organisme, ou de l'argent reçu : rien de cela n'est un achat.
        operation(TODAY, "VIR SEPA MARTIN PAUL", "-80", key="transfer"),
        operation(TODAY, "PRLV SEPA MARTIN PAUL", "-80", key="debit"),
        operation(TODAY, "MARTIN PAUL", "80", key="received"),
        operation(TODAY, "CHEQUE 1234567", "-20", key="cheque"),
        operation(TODAY, "CARTE LYDIA MARTIN PAUL", "-20", key="to_a_friend"),
        # Les mots suffisent.
        operation(TODAY, "CARTE BOULANGERIE DU PORT", "-4", key="known"),
    )
    assert _guess(book, guide) == dict.fromkeys(("card", "bare", "refund", "given_back"), _OUTINGS)
    # Un nom n'est cherché qu'une fois.
    assert guide.asked == ["zorglubar", "mirliton"]


def test_what_the_person_decided_is_never_guessed_again() -> None:
    guide = _Guide(zorglubar=_OUTINGS)
    chosen = operation(TODAY, "CARTE ZORGLUBAR", "-21", key="o", choice=Category.TO_SORT)
    assert _guess(ledger(chosen), guide) == {}
    learned = Correction("zorglubar", Category.HEALTH)
    book = ledger(operation(TODAY, "CARTE ZORGLUBAR", "-21"), corrections=(learned,))
    assert _guess(book, guide) == {}


def test_guesses_are_listed_by_merchant_and_no_longer_to_sort() -> None:
    book = ledger(
        operation(date(2026, 12, 3), "CARTE 03/12 ZORGLUBAR", "-9", key="a1"),
        operation(date(2026, 12, 9), "CARTE 09/12 ZORGLUBAR", "-21", key="a2"),
        operation(date(2026, 12, 9), "CARTE 09/12 MIRLITON", "-900", key="b"),
    )
    guessed = _guess(book, _Guide(zorglubar=_OUTINGS))
    found = UnsortedMerchant("a2", "ZORGLUBAR", 2, Decimal(-30), "EUR", "outings")
    assert list_guessed(book, guessed, "EUR") == (found,)
    assert list_guessed(book, guessed, "USD") == ()
    assert [line.key for line in list_unsorted(book, classify(book) | guessed, "EUR")] == ["b"]


def test_accepting_changes_only_what_was_guessed() -> None:
    """Le forfait prélevé et le salaire portent le même nom que l'achat, et n'ont rien à y voir."""
    guide = _Guide(orange=_SHOPPING, zorglubar=_OUTINGS)
    book = ledger(
        operation(TODAY, "CARTE 12/12 ORANGE", "-49", key="phone"),
        operation(TODAY, "PRLV SEPA ORANGE", "-29.99", key="plan"),
        operation(TODAY, "CARTE 03/12 ZORGLUBAR", "-9", key="meal"),
        operation(TODAY, "CARTE 09/12 ZORGLUBAR", "-21", key="chosen", choice=Category.HEALTH),
        operation(TODAY, "VIR SEPA ZORGLUBAR", "1200", key="salary"),
        corrections=(Correction("lili", Category.OTHER),),
    )
    before = classify(book)
    guessed = _guess(book, guide)
    assert guessed == {"phone": _SHOPPING, "meal": _OUTINGS}
    after = accept_guesses(book, guessed)
    assert classify(after) == before | guessed
    assert (before["plan"], before["salary"]) == (Category.SUBSCRIPTIONS, Category.TO_SORT)
    assert after.corrections == book.corrections


def test_a_shop_accepted_once_is_not_asked_again() -> None:
    guide = _Guide(zorglubar=_OUTINGS)
    book = ledger(
        operation(TODAY, "CARTE 03/12 ZORGLUBAR", "-9", key="old", choice=_OUTINGS),
        operation(TODAY, "CARTE 09/12 ZORGLUBAR", "-21", key="new"),
    )
    guessed = _guess(book, guide)
    assert guessed == {"new": _OUTINGS}
    assert left_to_accept(book, guessed) == {}
    # Elle a dit autre chose de ce commerce : Iris demande encore.
    other = ledger(replace(book.operations[0], choice=_SHOPPING), book.operations[1])
    assert left_to_accept(other, guessed) == guessed


def test_the_shop_behind_a_go_between_is_guessed() -> None:
    guide = _Guide(zorglubar=_OUTINGS, abc_mirliton=_SHOPPING, mirliton=Category.HEALTH)
    book = ledger(
        operation(TODAY, "CARTE 12/12/26 ABC*ZORGLUBAR CB*1234", "-21", key="behind"),
        # Le nom entier passe avant : il dit davantage.
        operation(TODAY, "CARTE 12/12/26 ABC *MIRLITON CB*1234", "-9", key="whole"),
        # Rien ne suit l'étoile qu'un numéro.
        operation(TODAY, "CARTE 12/12/26 QUINCAMPOIX CB*1234", "-9", key="alone"),
    )
    assert _guess(book, guide) == {"behind": _OUTINGS, "whole": _SHOPPING}
    assert guide.asked == ["abc zorglubar", "zorglubar", "abc mirliton", "quincampoix"]


def test_a_friend_paid_by_paypal_is_not_a_shop() -> None:
    guide = _Guide({"durand paul": _SHOPPING}, durand_paul=Category.HEALTH)
    book = ledger(operation(TODAY, "CARTE 12/12/26 PayPal *DURAND PAUL", "-21", key="a"))
    assert _guess(book, guide) == propose(book, classify(book), guide) == {}


# ─── Ce qui se propose ────────────────────────────────────────────────────────


def test_a_doubtful_shop_and_a_transfer_are_only_proposed() -> None:
    # Pour une idée, le nom du commerce seul passe avant : l'autre mot la brouille.
    ideas = {"zorglubar": _OUTINGS, "abc zorglubar": _SHOPPING, "mirliton": _SHOPPING}
    guide = _Guide({**ideas, "durand paul": _SHOPPING})
    book = ledger(
        operation(TODAY, "CARTE 12/12/26 ABC*ZORGLUBAR CB*1234", "-21", key="shop"),
        operation(TODAY, "VIR INST DURAND PAUL", "-80", key="sent"),
        # Compté comme reçu avant et après l'accord : jamais une dépense négative.
        operation(TODAY, "VIR SEPA DURAND PAUL", "30", key="returned"),
        operation(TODAY, "VIR SEPA ZORGLUB SARL", "1800", key="wages"),
        operation(TODAY, "VIR SEPA", "-15", key="to_nobody"),
        # Un achat rendu par virement n'est pas un revenu : Iris demande.
        operation(TODAY, "CARTE 12/12/26 QUINCAMPOIX CB*1234", "-50", key="bought"),
        operation(TODAY, "VIR SEPA QUINCAMPOIX", "50", key="given_back"),
        operation(TODAY, "PRLV SEPA MIRLITON", "-9", key="debit"),
        operation(TODAY, "CHEQUE 1234567", "-9", key="cheque"),
        operation(TODAY, "CARTE MIRLITON", "-9", key="left", choice=Category.TO_SORT),
        operation(TODAY, "VIR SEPA LOYER DURAND ANNE", "-500", key="known"),
    )
    found = {
        "shop": _OUTINGS,
        "sent": Category.TRANSFERS,
        "returned": Category.INCOME,
        "wages": Category.INCOME,
        "to_nobody": Category.TRANSFERS,
    }
    assert propose(book, classify(book), guide) == found
    # Un virement se voit sans guide.
    del found["shop"]
    assert propose(book, classify(book), None) == found


def test_what_is_guessed_is_not_proposed_too() -> None:
    guide = _Guide({"zorglubar": _SHOPPING}, zorglubar=_OUTINGS)
    book = ledger(operation(TODAY, "CARTE ZORGLUBAR", "-21", key="a"))
    assert propose(book, classify(book) | _guess(book, guide), guide) == {}


@pytest.mark.parametrize("label", ["VIR SEPA", "VIR INST DURAND PAUL"])
def test_a_transfer_accepted_once_says_nothing_of_the_next(label: str) -> None:
    book = ledger(
        operation(TODAY, label, "-15", key="old", choice=Category.TRANSFERS),
        operation(TODAY, label, "-900", key="new"),
        operation(TODAY, label, "1800", key="received"),
    )
    ideas = propose(book, classify(book), None)
    assert ideas == {"new": Category.TRANSFERS, "received": Category.INCOME}
    assert left_to_accept(book, ideas) == ideas


def test_money_received_from_nobody_known_is_not_a_refund() -> None:
    book = ledger(
        operation(TODAY, "CHEQUE 1234567", "-9", key="cheque"),
        operation(TODAY, "VIR SEPA", "1800", key="received"),
    )
    assert propose(book, classify(book), None) == {"received": Category.INCOME}


def test_a_purchase_and_a_transfer_of_one_name_are_two_lines() -> None:
    guide = _Guide({"chez mirlitou": _OUTINGS})
    book = ledger(
        operation(TODAY, "CARTE CHEZ MIRLITOU", "-20", key="shop"),
        operation(TODAY, "VIR INST CHEZ MIRLITOU", "-90", key="sent"),
    )
    lines = list_guessed(book, propose(book, classify(book), guide), "EUR")
    assert [(line.key, line.count, line.guess) for line in lines] == [
        ("sent", 1, Category.TRANSFERS),
        ("shop", 1, _OUTINGS),
    ]


# ─── Dans le module ───────────────────────────────────────────────────────────


@pytest.mark.usefixtures("qt_app")
def test_a_guess_counts_at_once_and_stays_marked_until_it_is_accepted(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.guide = _Guide(zorglubar=_OUTINGS)
    finance = desk.open(
        ledger(
            operation(TODAY, "CARTE ZORGLUBAR", "-21", key="a"),
            operation(TODAY, "CARTE MIRLITON", "-5", key="b"),
        )
    )
    (merchant,) = finance.guessed
    assert (merchant.label, merchant.guess, finance.unsorted_count) == ("ZORGLUBAR", "outings", 1)
    spent = {total.category: total.spent for total in finance.report(TODAY.replace(day=1)).totals}
    assert spent["outings"] == Decimal(21)
    marks = {line.key: (line.is_guessed, line.is_chosen) for line in finance.operations()}
    assert marks == {"a": (True, False), "b": (False, False)}

    assert finance.accept_guesses()
    assert finance.guessed == ()
    marks = {line.key: (line.is_guessed, line.is_chosen) for line in finance.operations()}
    assert marks == {"a": (False, True), "b": (False, False)}
    # Retenu dans son fichier : vrai demain, même sans guide.
    desk.guide = None
    assert desk.open().operations(category="outings")[0].key == "a"


@pytest.mark.usefixtures("qt_app")
def test_only_the_guesses_of_the_shown_currency_are_accepted(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.guide = _Guide(zorglubar=_OUTINGS)
    dollars = Account("us", "Dollars", "USD")
    finance = desk.open(
        ledger(
            operation(TODAY, "CARTE ZORGLUBAR", "-21", key="eur"),
            operation(TODAY, "CARTE ZORGLUBAR", "-30", key="usd", account="us"),
            accounts=(MAIN, dollars),
        )
    )
    finance.choose_currency("USD")
    assert finance.accept_guesses()
    choices = {line.key: line.choice for line in finance.ledger.operations}
    assert choices == {"eur": None, "usd": _OUTINGS}


@pytest.mark.usefixtures("qt_app")
def test_a_proposal_counts_only_once_accepted_then_for_the_next_ones(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.guide = _Guide({"mirliton": _SHOPPING})
    finance = desk.open(
        ledger(
            operation(TODAY, "CARTE MIRLITON", "-5", key="a"),
            operation(TODAY, "VIR INST DURAND PAUL", "-80", key="b"),
            operation(TODAY, "CARTE QUINCAMPOIX", "-7", key="c"),
        )
    )

    def categories() -> dict[str, str]:
        return {line.key: line.category for line in finance.operations()}

    assert [(shop.key, shop.guess) for shop in finance.proposed] == [
        ("b", "transfers"),
        ("a", "shopping"),
    ]
    assert [merchant.key for merchant in finance.unsorted] == ["c"]
    # Rien n'est rangé en silence.
    assert categories() == dict.fromkeys("abc", "to_sort") and finance.unsorted_count == 3
    assert finance.guessed == ()

    assert finance.accept_proposals()
    assert categories() == {"a": "shopping", "b": "transfers", "c": "to_sort"}
    assert (finance.proposed, finance.unsorted_count) == ((), 1)
    # Le mois suivant, le oui vaut encore pour le commerce, mais un virement se redemande.
    book = finance.ledger
    again = (
        operation(TODAY, "CARTE 14/12 MIRLITON", "-6", key="d"),
        operation(TODAY, "VIR INST DURAND PAUL", "-650", key="e"),
    )
    finance = desk.open(replace(book, operations=(*book.operations, *again)))
    assert (categories()["d"], categories()["e"]) == ("shopping", "to_sort")
    assert [merchant.key for merchant in finance.proposed] == ["e"]


@pytest.mark.usefixtures("qt_app")
def test_accepting_money_received_never_makes_spending_negative(tmp_path: Path) -> None:
    finance = Desk(tmp_path).open(
        ledger(
            operation(TODAY, "VIR SEPA DURAND PAUL", "1800", key="wages"),
            operation(TODAY, "VIR INST DURAND PAUL", "-35", key="gift"),
        )
    )
    assert finance.accept_proposals()
    report = finance.report(TODAY.replace(day=1))
    assert (report.income, report.spent) == (1800, 35)


@pytest.mark.usefixtures("qt_app")
def test_a_refund_cancels_the_purchase_that_was_guessed(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.guide = _Guide(zorglubar=_OUTINGS)
    finance = desk.open(
        ledger(
            operation(TODAY, "CARTE 12/12 ZORGLUBAR", "-50", key="a"),
            operation(TODAY, "REMBOURSEMENT ZORGLUBAR", "50", key="b"),
        )
    )
    report = finance.report(TODAY.replace(day=1))
    assert (report.income, report.spent) == (0, 0)


@pytest.mark.usefixtures("qt_app")
def test_a_guess_never_announces_a_bill(tmp_path: Path) -> None:
    """« VATEL » deviné « Études » : trois repas ne font pas des frais de scolarité à venir."""
    meals = [
        operation(date(2026, month, 5), "CARTE ZORGLUBAR", amount, key=str(month))
        for month, amount in ((10, "-12"), (11, "-55"), (12, "-31"))
    ]
    desk = Desk(tmp_path)
    desk.guide = _Guide(zorglubar=Category.EDUCATION)
    finance = desk.open(ledger(*meals))
    assert finance.guessed
    assert finance.upcoming == () and finance.silent_accounts == ()


@pytest.mark.usefixtures("qt_app")
def test_the_guide_is_read_only_when_there_is_something_to_guess(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.guide = _Guide(zorglubar=_OUTINGS)
    # Rien à classer : ses 30 Mo ne se lisent pas.
    finance = desk.open()
    assert finance._guide is None
    desk.give(finance, "Date;Libellé;Montant\n12/12/2026;CARTE 11/12 ZORGLUBAR;-21,00\n")
    assert finance.save_statement(keep_new(finance))
    # Le livre se montre d'abord, sans attendre.
    assert finance.unsorted_count == 1 and not finance.guessed
    desk.later.go()
    assert finance.guessed and finance.unsorted_count == 0
    finance.set_enabled(False)
    assert finance.guessed == () and finance._guide is None


@pytest.mark.usefixtures("qt_app")
def test_a_guide_read_too_late_is_not_kept(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.guide = _Guide(zorglubar=_OUTINGS)
    desk.file.save(ledger(operation(TODAY, "CARTE ZORGLUBAR", "-21")))
    finance = desk.make()
    finance.start()
    # Le livre est lu, le guide attend son tour.
    desk.later.works.pop(0)()
    assert finance.status is ModuleStatus.RUNNING and desk.later.works
    finance.set_enabled(False)
    desk.later.go()
    assert finance._guide is None
    finance.set_enabled(True)
    desk.later.go()
    assert finance.guessed


# ─── Le fichier du guide ──────────────────────────────────────────────────────


def test_a_name_has_one_number_whatever_its_spaces_and_its_end() -> None:
    assert name_key(("chez", "lulu")) == name_key(("chezlulu",))
    assert name_key(("au", "bon", "zorglub", "de", "strasbourg")) == name_key(
        ("au", "bon", "zorglub", "de", "stras")
    )
    assert name_key(("chez", "lulu")) != name_key(("chez", "lili"))
    assert len(set(name_pieces(("chez", "lulu")))) == len(list(name_pieces(("chez", "lulu"))))
    assert list(name_pieces(())) == []


def _write(
    path: Path, shops: dict[str, int], towns: tuple[str, ...] = (), piece: str = ""
) -> ShopGuideFile | None:
    """Un petit guide : « bar » pèse pour les sorties, si l'on donne `piece`."""

    def gaps(numbers: list[int]) -> bytes:
        steps = np.diff(np.array(numbers, np.uint32), prepend=np.uint32(0)).astype("<u4")
        return steps.view(np.uint8).reshape(-1, 4).T.tobytes()

    ranks = {name_key(tuple(name.split())): rank for name, rank in shops.items()}
    weights = np.zeros((3, _PIECES), np.int8)
    if piece:
        weights[0, [each % _PIECES for each in name_pieces((piece,))]] = 100
    header = {
        "categories": ["outings", "shopping", ""],
        "shops": len(ranks),
        "towns": len(towns),
        "pieces": _PIECES,
        "scale": 0.1,
        "biases": [-2.0, -2.0, -2.0],
        "floors": [0.8, 0.8, 0.8],
    }
    body = b"".join(
        (
            gaps(sorted(ranks)),
            bytes(ranks[key] for key in sorted(ranks)),
            gaps(sorted(name_key(tuple(town.split())) for town in towns)),
            weights.tobytes(),
        )
    )
    head = json.dumps(header).encode()
    path.write_bytes(len(head).to_bytes(HEADER_BYTES, "little") + head + lzma.compress(body))
    return load_shop_guide(path)


def test_a_known_shop_is_found_with_or_without_its_town(tmp_path: Path) -> None:
    shops = {"zorglubar": 0, "chez lulu": 1, "chez lulu nancy": 0, "douteux": 2}
    guide = _write(tmp_path / "shops.bin", shops, towns=("nancy", "saint jean de luz"))
    assert guide is not None

    def category(name: str) -> Category | None:
        return guide.category_of(tuple(name.split()))

    assert category("zorglubar") is category("zorglubar saint jean de luz") is _OUTINGS
    # Le nom entier passe avant : ce magasin-là n'est pas comme les autres.
    assert (category("chez lulu nancy"), category("chez lulu")) == (_OUTINGS, _SHOPPING)
    # Une ville seule n'est pas un commerce, et un mot de plus en fait un autre nom.
    assert category("nancy") is category("zorglubar vesoul") is None
    # Connu, mais les avis se partagent : rien n'est dit.
    assert category("douteux") is None


def test_an_unknown_name_is_recognised_by_its_pieces_or_left_alone(tmp_path: Path) -> None:
    guide = _write(tmp_path / "shops.bin", {"zorglub": 1, "tavernette": 2}, piece="tavernette")
    assert guide is not None
    assert guide.category_of(("tavernettes",)) is _OUTINGS
    assert guide.category_of(("quincampoix",)) is None
    # L'annuaire l'a dit douteux : le modèle ne tranche pas à sa place, mais il a son idée.
    assert guide.category_of(("tavernette",)) is None
    assert guide.idea_of(("tavernette",)) is _OUTINGS
    assert guide.idea_of(("quincampoix",)) is None


@pytest.mark.parametrize(
    "content", [None, b"", b"\0" * 40, b"\xff\xff\xff\x7f{}", b"\2\0\0\0{}", b"\2\0\0\0[]"]
)
def test_an_unreadable_guide_guesses_nothing(
    tmp_path: Path, content: bytes | None, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "shops.bin"
    if content is not None:
        path.write_bytes(content)
    with caplog.at_level(logging.WARNING):
        assert load_shop_guide(path) is None
    assert "Guide des commerces illisible" in caplog.text and str(tmp_path) not in caplog.text


def test_a_guide_cut_short_guesses_nothing(tmp_path: Path) -> None:
    path = tmp_path / "shops.bin"
    path.write_bytes(GUIDE_FILE.read_bytes()[:-1000])
    assert load_shop_guide(path) is None


def test_a_guide_bigger_than_it_says_guesses_nothing(tmp_path: Path) -> None:
    path = tmp_path / "shops.bin"
    assert _write(path, {"zorglubar": 0}) is not None
    content = path.read_bytes()
    end = HEADER_BYTES + int.from_bytes(content[:HEADER_BYTES], "little")
    body = lzma.decompress(content[end:])
    path.write_bytes(content[:end] + lzma.compress(body + bytes(50_000_000)))
    assert load_shop_guide(path) is None


# ─── Le guide livré ───────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def guide() -> ShopGuideFile:
    found = load_shop_guide()
    assert found is not None
    return found


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("BAGELSTEIN", Category.OUTINGS),
        ("NOZ STRASBOURG", Category.SHOPPING),
        ("NOZ", Category.SHOPPING),
        ("SPEEDY", Category.TRANSPORT),
        # Une carte française paie partout dans le monde. Des milliers de magasins : aucun doute.
        ("MIGROS", Category.GROCERIES),
        ("OXXO MEXICO", Category.GROCERIES),
        ("JOLLIBEE", Category.OUTINGS),
        ("SUPERDRUG", Category.HEALTH),
        # Absents de l'annuaire : le modèle a appris « pharmacie » et « coiffeur » en polonais.
        ("APTEKA POD ZORGLUBEM", Category.HEALTH),
        ("FRYZJER ZORGLUBSKI", Category.OTHER),
        # Une boulangerie, un prénom, un salon : trop de commerces portent ce nom.
        ("PAUL", None),
    ],
)
def test_the_guide_knows_what_a_name_does_not_say(
    guide: ShopGuideFile, name: str, category: Category | None
) -> None:
    label = read_label(f"CARTE 12/12/26 {name} CB*1234")
    assert recognise(label, Decimal(-20)) is None
    assert guide.category_of(tuple(label.merchant.split())) is category


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("HOTEL DE VILLE LYON", Category.OTHER),
        ("HOTEL DE POLICE", Category.OTHER),
        ("HOTEL DIEU", Category.HEALTH),
        ("HOTEL DES VENTES", Category.SHOPPING),
        ("COOP PANK", Category.BANK_FEES),
        # Ce qui précède compte davantage.
        ("PARKING HOTEL DE VILLE", Category.TRANSPORT),
        ("PHARMACIE HOTEL DE VILLE", Category.HEALTH),
    ],
)
def test_a_town_hall_is_not_a_hotel(name: str, category: Category) -> None:
    """Le guide y verrait un voyage : les mots le disent avant lui."""
    assert recognise(read_label(f"CARTE 12/12/26 {name} CB*1234"), Decimal(-20)) is category


def test_a_doubtful_name_still_gives_an_idea(guide: ShopGuideFile) -> None:
    assert guide.category_of(("chez", "mirlitou")) is None
    assert guide.idea_of(("chez", "mirlitou")) is _OUTINGS
    # Jamais ce qui n'a pas été mesuré, ni un genre que le guide ne connaît pas.
    assert IDEA_FLOORS.keys() <= set(guide.categories)
    assert not IDEA_FLOORS.keys() & {Category.HOUSING, Category.INSURANCE, Category.TO_SORT}


def test_the_guide_never_answers_what_was_not_measured(guide: ShopGuideFile) -> None:
    """Un loyer ou une assurance deviné à tort fausserait le budget sans que rien ne le dise."""
    answers = {guide.categories[rank] for rank in np.unique(guide.ranks)} - {None}
    assert answers == {
        Category.GROCERIES,
        Category.HEALTH,
        Category.OTHER,
        Category.OUTINGS,
        Category.SHOPPING,
        Category.TRANSPORT,
        Category.TRAVEL,
        Category.EDUCATION,
        Category.SUBSCRIPTIONS,
    }
    measured = [rank for rank, floor in enumerate(guide.floors) if floor <= 1]
    assert {guide.categories[rank] for rank in measured} == answers
