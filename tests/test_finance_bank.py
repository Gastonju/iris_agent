"""Une banque connectée : quand elle est relue, et ce que ses réponses changent dans le livre."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from modules.finance_tracker.entities.bank_link import BankLink, BankProblem
from modules.finance_tracker.entities.bank_statement import (
    BankStatement,
    FoundOperation,
    LineDoubt,
    StatementPart,
)
from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.entities.operation import Account
from modules.finance_tracker.use_cases import edit_ledger, follow_bank
from modules.finance_tracker.use_cases.follow_bank import Reading
from modules.finance_tracker.use_cases.save_statement import add_part, add_statement, find_account
from shared.bookkeeping import PartChoice
from tests._finance import MAIN, SAVINGS, found, ledger, operation, statement

_D = Decimal
_HOUR = 3600
_NOW = 1_798_538_400  # 29 décembre 2026, 10 h, temps universel
_LINK = BankLink("session-1", "Banque Imaginaire", "FR", date(2027, 6, 27))
_LINKED = replace(MAIN, bank_id="compte-1")

_BREAD = found(date(2026, 12, 21), "CARTE 21/12 BOULANGERIE DU PORT", "-4.10")
_RENT = found(date(2026, 12, 22), "PRLV LOYER RESIDENCE DES PINS", "-600")
_PAY = found(date(2026, 12, 28), "VIR SALAIRE DECEMBRE", "1500", reference="r-1")


def _part(*lines: FoundOperation, bank: str = "compte-1", **changes: object) -> StatementPart:
    known = {"closing": _D("2146.30"), "closing_day": date(2026, 12, 29), **changes}
    return StatementPart("Compte courant 4567", "EUR", lines, bank_ids=(bank,), **known)  # type: ignore[arg-type]


def _followed(*operations: object, **changes: object) -> Ledger:
    """Un livre dont le compte courant est déjà relié, et sa dernière lecture d'hier réglée."""
    link = replace(_LINK, settled=_NOW - 24 * _HOUR, reads=(_NOW - 24 * _HOUR,))
    known = {"accounts": (_LINKED, SAVINGS), "links": (link,), **changes}
    return ledger(*operations, **known)  # type: ignore[arg-type]


def _read(book: Ledger, *parts: StatementPart, now: int = _NOW) -> tuple[Ledger, BankStatement]:
    return follow_bank.add_reading(book, "session-1", Reading(parts), now)


def _labels(book: Ledger) -> list[str]:
    return [line.label for line in book.operations]


def _keep_all(part: StatementPart, account: str = "", name: str = "Courant") -> PartChoice:
    kept = {rank: line.amount for rank, line in enumerate(part.operations) if line.amount}
    return PartChoice(account, name, "EUR", kept)


# ─── Quand la relire ──────────────────────────────────────────────────────────


def test_a_bank_is_read_four_times_a_day_at_most() -> None:
    three = tuple(_NOW - hours * _HOUR for hours in (20, 9, 2))
    assert follow_bank.next_read(replace(_LINK, reads=three), _NOW) == 0
    four = (_NOW - 23 * _HOUR, *three)
    assert follow_bank.next_read(replace(_LINK, reads=four), _NOW) == _NOW + _HOUR
    # Celle d'avant-hier ne compte plus.
    old = (_NOW - 25 * _HOUR, *three)
    assert follow_bank.next_read(replace(_LINK, reads=old), _NOW) == 0


def test_a_bank_that_says_too_often_is_left_alone_for_six_hours() -> None:
    book = follow_bank.note_problem(_followed(), "session-1", BankProblem.TOO_MANY, _NOW)
    (link,) = book.links
    assert follow_bank.next_read(link, _NOW) == _NOW + 6 * _HOUR
    assert follow_bank.next_read(link, _NOW + 6 * _HOUR) == 0
    assert not follow_bank.is_due(link, _NOW + 5 * _HOUR, has_forgotten=True)


def test_a_request_that_never_left_is_not_counted() -> None:
    book = _followed()
    for problem in (BankProblem.UNREACHABLE, BankProblem.NOT_ALLOWED):
        assert follow_bank.note_problem(book, "session-1", problem, _NOW) == book
    counted = follow_bank.note_problem(book, "session-1", BankProblem.UNREADABLE, _NOW)
    assert counted.links[0].reads == (_NOW - 24 * _HOUR, _NOW)


def test_a_clock_put_right_never_blocks_a_bank() -> None:
    later = tuple(_NOW + days * 24 * _HOUR for days in (300, 301, 302, 303))
    link = replace(_LINK, reads=later, paused_until=later[-1])
    assert follow_bank.next_read(link, _NOW) == 0
    assert follow_bank.is_due(link, _NOW, has_forgotten=False)


def test_iris_reads_again_twice_a_day() -> None:
    link = replace(_LINK, reads=(_NOW,), settled=_NOW)
    assert not follow_bank.is_due(link, _NOW + 11 * _HOUR, has_forgotten=True)
    assert follow_bank.is_due(link, _NOW + 12 * _HOUR, has_forgotten=False)
    # Il restait des lignes à vérifier, et Iris a redémarré : il faut les relire pour les montrer.
    left = replace(link, settled=_NOW - 48 * _HOUR)
    assert not follow_bank.is_due(left, _NOW + _HOUR, has_forgotten=False)
    assert follow_bank.is_due(left, _NOW + _HOUR, has_forgotten=True)


def test_nothing_is_asked_once_the_agreement_is_over() -> None:
    ended = replace(_LINK, until=date(2026, 12, 29))
    assert not follow_bank.is_due(ended, _NOW, has_forgotten=True)


def test_ten_days_are_read_again_each_time() -> None:
    assert follow_bank.first_day(_LINK) is None
    assert follow_bank.first_day(replace(_LINK, settled=_NOW)) == date(2026, 12, 19)


# ─── La première lecture ──────────────────────────────────────────────────────


def test_nothing_of_a_first_reading_is_saved_without_the_person() -> None:
    book = ledger(links=(_LINK,))
    part = _part(_BREAD, _RENT, _PAY)
    after, left = _read(book, part)
    assert (after.operations, after.accounts) == ((), book.accounts)
    assert (left.parts, left.session, left.read_at) == ((part,), "session-1", _NOW)
    assert (after.links[0].settled, after.links[0].reads) == (0, (_NOW,))
    assert follow_bank.count_waiting(after, left) == (1, 0)


def test_the_answer_of_the_person_is_remembered() -> None:
    savings = _part(found(date(2026, 12, 24), "VIR EPARGNE", "50"), bank="compte-2")
    after, left = _read(ledger(links=(_LINK,)), _part(_BREAD, _RENT, _PAY), savings)
    kept = PartChoice("", "Courant", "EUR", {0: _D("-4.10"), 2: _D(1500)})
    after = follow_bank.add_answer(after, left, [kept, PartChoice("", "", "EUR", {})])
    account = after.accounts[-1]
    assert (account.name, account.bank_id, account.statement_name) == ("Courant", "compte-1", "")
    assert (account.balance, account.balance_day) == (_D("2146.30"), date(2026, 12, 29))
    assert _labels(after) == [_BREAD.label, _PAY.label]
    assert [line.label for line in after.refused] == [_RENT.label]
    assert (after.links[0].settled, after.links[0].skipped) == (_NOW, ("compte-2",))
    # Rien à retenir de ses colonnes : elle n'en a pas.
    assert after.layouts == ()

    # À la lecture suivante, ni la ligne refusée ni le compte refusé ne reviennent.
    again, left = _read(after, _part(_BREAD, _RENT, _PAY), savings, now=_NOW + 12 * _HOUR)
    assert (_labels(again), left.parts) == (_labels(after), ())
    assert again.links[0].settled == _NOW + 12 * _HOUR


def test_an_account_where_nothing_moved_is_kept_if_the_person_names_it() -> None:
    after, left = _read(ledger(links=(_LINK,)), _part())
    named = follow_bank.add_answer(after, left, [PartChoice("", "Livret", "EUR", {})])
    assert (named.accounts[-1].name, named.accounts[-1].balance) == ("Livret", _D("2146.30"))
    refused = follow_bank.add_answer(after, left, [PartChoice("", "", "EUR", {})])
    assert (refused.accounts, refused.links[0].skipped) == (after.accounts, ("compte-1",))


def test_two_accounts_of_the_bank_never_share_one_of_iris() -> None:
    first, second = _part(_BREAD), _part(_RENT, bank="compte-2")
    after, left = _read(ledger(links=(_LINK,)), first, second)
    with pytest.raises(ValueError):
        follow_bank.add_answer(after, left, [_keep_all(first, "main"), _keep_all(second, "main")])


def test_an_answer_that_comes_after_disconnecting_is_refused() -> None:
    part = _part(_BREAD)
    after, left = _read(ledger(links=(_LINK,)), part)
    gone = follow_bank.remove_links(after, ["session-1"])
    with pytest.raises(ValueError):
        follow_bank.add_answer(gone, left, [_keep_all(part)])
    with pytest.raises(ValueError):
        _read(gone, part)


# ─── Les suivantes ────────────────────────────────────────────────────────────


def test_only_what_is_surely_new_is_added_alone() -> None:
    saved = operation(_BREAD.day, _BREAD.label, "-4.10")  # type: ignore[arg-type]
    lookalike = operation(date(2026, 12, 22), "LOYER DECEMBRE", "-600")
    unsure = found(date(2026, 12, 27), "CAFE", "2.50", LineDoubt.NO_SIGN)
    part = _part(_BREAD, _RENT, unsure, _PAY)
    after, left = _read(_followed(saved, lookalike), part)
    assert _labels(after) == [_BREAD.label, "LOYER DECEMBRE", _PAY.label]
    assert after.operations[-1].reference == "r-1"
    assert (after.accounts[0].balance, after.accounts[0].name) == (_D("2146.30"), MAIN.name)
    # Les deux douteuses attendent, et la lecture n'est pas réglée : rien ne se perd.
    assert follow_bank.count_waiting(after, left) == (0, 2)
    assert after.links[0].settled == _NOW - 24 * _HOUR
    assert after.links[0].reads == (_NOW - 24 * _HOUR, _NOW)

    # La personne en garde une, refuse l'autre : la lecture d'après n'en reparle pas.
    done = follow_bank.add_answer(after, left, [PartChoice("main", "", "EUR", {2: _D("-2.50")})])
    assert _labels(done)[-1] == "CAFE"
    again, left = _read(done, part, now=_NOW + 12 * _HOUR)
    assert (again.operations, left.parts) == (done.operations, ())


@pytest.mark.parametrize("reference", ["r-7", ""])
def test_a_correction_of_the_bank_is_asked_once(reference: str) -> None:
    day = date(2026, 12, 24)
    old = operation(day, "CB STATION SERVICE", "-150.00", key="old", reference=reference)
    part = _part(found(day, "CB STATION SERVICE", "-62.30", reference=reference))
    after, left = _read(_followed(old), part)
    assert (after.operations, follow_bank.count_waiting(after, left)) == ((old,), (0, 1))

    # Gardée puis l'ancienne effacée, ou refusée : la question ne revient pas.
    kept = follow_bank.add_answer(after, left, [_keep_all(part, "main")])
    kept = edit_ledger.remove_operation(kept, "old")
    refused = follow_bank.add_answer(after, left, [PartChoice("main", "", "EUR", {})])
    for book, amount in ((kept, _D("-62.30")), (refused, _D("-150.00"))):
        again, left = _read(book, part, now=_NOW + 12 * _HOUR)
        assert ([line.amount for line in again.operations], left.parts) == ([amount], ())


def test_two_identical_coffees_stay_two() -> None:
    coffee = found(date(2026, 12, 26), "CARTE CAFE DU COIN", "-2.50")
    after, _ = _read(_followed(), _part(coffee, coffee))
    assert len(after.operations) == 2
    again, _ = _read(after, _part(coffee, coffee, coffee), now=_NOW + 12 * _HOUR)
    assert len(again.operations) == 3


def test_a_line_or_an_account_erased_by_the_person_never_comes_back() -> None:
    part = _part(_BREAD, _RENT)
    after, _ = _read(_followed(), part)
    erased = edit_ledger.remove_operation(after, after.operations[0].key)
    again, left = _read(erased, part, now=_NOW + 12 * _HOUR)
    assert (_labels(again), left.parts) == ([_RENT.label], ())
    gone = edit_ledger.remove_account(again, "main")
    assert (gone.operations, gone.refused, gone.accounts) == ((), (), (SAVINGS,))
    last, left = _read(gone, part, now=_NOW + 24 * _HOUR)
    assert (last.operations, last.accounts, left.parts) == ((), (SAVINGS,), ())


def test_what_is_older_than_the_question_is_ignored() -> None:
    old = found(date(2026, 12, 1), "TRES VIEILLE", "-9")
    refused = operation(date(2026, 12, 2), "REFUSEE", "-1")
    after, left = _read(_followed(refused=(refused,)), _part(old, _PAY))
    # Hier moins dix jours : le 18. Un vieux refus reste : un relevé peut encore l'apporter.
    assert (_labels(after), left.parts, after.refused) == ([_PAY.label], (), (refused,))


@pytest.mark.parametrize(
    ("problem", "is_settled"),
    [(None, True), (BankProblem.PERIOD, True), (BankProblem.BANK_DOWN, False)],
)
def test_a_reading_with_a_missing_account_is_not_settled(
    problem: BankProblem | None, is_settled: bool
) -> None:
    after, left = follow_bank.add_reading(
        _followed(), "session-1", Reading((_part(_PAY),), problem), _NOW
    )
    assert _labels(after) == [_PAY.label]
    assert (after.links[0].settled == _NOW, left.read_at == _NOW) == (is_settled, is_settled)


# ─── Avec un relevé ───────────────────────────────────────────────────────────

_MONTH = (
    found(date(2026, 12, 21), "CARTE 21/12 BOULANGERIE DU PORT", "-4.10"),
    found(date(2026, 12, 22), "PRLV LOYER RESIDENCE DES PINS", "-600"),
    found(date(2026, 12, 28), "VIR SALAIRE DECEMBRE", "1500"),
)


def test_a_statement_given_after_the_bank_adds_nothing() -> None:
    after, _ = _read(_followed(), _part(_BREAD, _RENT, _PAY))
    file = StatementPart("", "EUR", _MONTH)
    assert find_account(after, file) == "main"
    both = add_statement(after, statement(file), [_keep_all(file, "main")])
    assert both.operations == after.operations


def test_the_bank_read_after_a_statement_adds_nothing() -> None:
    file = StatementPart("", "EUR", _MONTH)
    book = add_statement(Ledger(links=(_LINK,)), statement(file), [_keep_all(file)])
    part = _part(_BREAD, _RENT, _PAY)
    after, left = _read(book, part)
    # Rien ne relie encore ce compte à la banque, sauf ses opérations : c'est la preuve.
    assert find_account(after, part) == book.accounts[0].key
    done = follow_bank.add_answer(after, left, [_keep_all(part, book.accounts[0].key)])
    assert (done.operations, len(done.accounts)) == (book.operations, 1)
    assert done.accounts[0].bank_id == "compte-1"


def test_a_statement_that_brings_the_waiting_lines_leaves_nothing_to_check() -> None:
    after, left = _read(_followed(operation(_RENT.day, "LOYER", "-600")), _part(_RENT))  # type: ignore[arg-type]
    assert follow_bank.count_waiting(after, left) == (0, 1)
    brought = replace(after, operations=(operation(_RENT.day, _RENT.label, "-600"),))  # type: ignore[arg-type]
    assert follow_bank.count_waiting(brought, left) == (0, 0)


def test_the_account_of_the_bank_is_recognised_by_its_mark_alone() -> None:
    others = (_LINKED, SAVINGS, Account("dollars", "Dollars", "USD", bank_id="compte-1"))
    book = ledger(accounts=others)
    assert find_account(book, _part()) == "main"
    assert find_account(book, replace(_part(), currency="USD")) == "dollars"
    # Un compte déjà relié à un autre n'est jamais proposé, même si les opérations se ressemblent.
    same = replace(
        book,
        operations=tuple(operation(line.day, line.label, str(line.amount)) for line in _MONTH),  # type: ignore[arg-type]
    )
    assert find_account(same, _part(*_MONTH, bank="compte-9")) == ""


@pytest.mark.parametrize("account", ["", "savings"], ids=["nouveau", "autre"])
def test_an_account_of_the_bank_goes_to_one_account_only(account: str) -> None:
    book, part = ledger(accounts=(_LINKED, SAVINGS)), _part(_BREAD)
    with pytest.raises(ValueError, match="relié"):
        add_part(book, part, PartChoice(account, "Copie", "EUR", {0: _BREAD.amount}))  # type: ignore[dict-item]


# ─── La connexion ─────────────────────────────────────────────────────────────


def test_renewing_an_agreement_continues_where_it_was() -> None:
    before = _followed().links[0]
    before = replace(before, skipped=("compte-2",), paused_until=_NOW)
    renewed = replace(_LINK, session="session-2", until=date(2027, 12, 1))
    book = follow_bank.add_link(replace(_followed(), links=(before,)), renewed)
    assert book.links == (replace(before, session="session-2", until=date(2027, 12, 1)),)
    other = replace(_LINK, session="session-3", bank="Épargne du Port")
    assert len(follow_bank.add_link(book, other).links) == 2


def test_disconnecting_keeps_the_accounts() -> None:
    refused = operation(date(2026, 12, 20), "REFUSEE", "-1")
    book = _followed(operation(date(2026, 12, 21), "GARDEE", "-2"), refused=(refused,))
    left = follow_bank.remove_links(book, ["session-1"])
    assert left == replace(book, links=())
