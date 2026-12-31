"""Une banque connectée : quand elle est relue, et ce que ses réponses changent dans le livre."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from modules.finance_tracker.entities.bank_link import (
    BankLink,
    BankProblem,
    BankToClose,
    ShownLine,
)
from modules.finance_tracker.entities.bank_statement import (
    BankStatement,
    FoundOperation,
    LineDoubt,
    StatementPart,
)
from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.entities.operation import Account, Operation, Period
from modules.finance_tracker.use_cases import edit_ledger, follow_bank
from modules.finance_tracker.use_cases.follow_bank import Reading
from modules.finance_tracker.use_cases.known_days import is_surely_missing
from modules.finance_tracker.use_cases.save_statement import add_part, add_statement, find_account
from shared.bookkeeping import PartChoice
from tests._finance import MAIN, SAVINGS, found, ledger, operation, statement

_D = Decimal
_HOUR = 3600
_NOW = 1_798_538_400  # 29 décembre 2026, 10 h, temps universel
_TODAY, _LATER = date(2026, 12, 29), date(2026, 12, 30)
_LINK = BankLink("session-1", "Banque Imaginaire", "FR", date(2027, 6, 27))
_YESTERDAY = date(2026, 12, 28)
_KNOWN = (Period(date(2026, 9, 1), _YESTERDAY),)
_LINKED = replace(MAIN, bank_id="compte-1", bank_day=_YESTERDAY, known=_KNOWN)
_LINKED_SAVINGS = replace(SAVINGS, bank_id="compte-2", bank_day=_YESTERDAY, known=_KNOWN)
_DOLLARS = Account(
    *("dollars", "Dollars", "USD"),
    bank_id="compte-1",
    bank_day=_TODAY,
    known=(Period(date(2026, 9, 1), _TODAY),),
)

_BREAD = found(date(2026, 12, 21), "CARTE 21/12 BOULANGERIE DU PORT", "-4.10")
_RENT = found(date(2026, 12, 22), "PRLV LOYER RESIDENCE DES PINS", "-600")
_PAY = found(date(2026, 12, 28), "VIR SALAIRE DECEMBRE", "1500", reference="r-1")
_FUEL = found(date(2026, 12, 24), "CB STATION AUTORISATION", "-150")
_NOTHING_KEPT = PartChoice("main", "", "EUR", {})


def _part(*lines: FoundOperation, bank: str = "compte-1", **changes: object) -> StatementPart:
    """Ce que la banque donne quand on lui demande dix jours de plus que ceux déjà connus."""
    known = {
        "closing": _D("2146.30"),
        "closing_day": _TODAY,
        "first_day": date(2026, 12, 18),
        "last_day": _TODAY,
        **changes,
    }
    return StatementPart("Compte courant 4567", "EUR", lines, bank_ids=(bank,), **known)  # type: ignore[arg-type]


def _followed(*operations: object, **changes: object) -> Ledger:
    """Un livre dont le compte courant est déjà relié, et sa dernière lecture d'hier réglée."""
    link = replace(_LINK, settled=_NOW - 24 * _HOUR, reads=(_NOW - 24 * _HOUR,), accounts=("main",))
    known = {"accounts": (_LINKED, SAVINGS), "links": (link,), **changes}
    return ledger(*operations, **known)  # type: ignore[arg-type]


def _read(
    book: Ledger, *parts: StatementPart, now: int = _NOW, before: BankStatement | None = None
) -> tuple[Ledger, BankStatement]:
    """Une lecture, comptée comme la connexion la compte : avant de la demander."""
    book = follow_bank.count_reading(book, "session-1", now)
    return follow_bank.add_reading(book, "session-1", Reading(parts), now, before)


def _labels(book: Ledger) -> list[str]:
    return [line.label for line in book.operations]


def _known_days(book: Ledger, account: int = 0) -> list[tuple[date, date]]:
    return [(period.first, period.last) for period in book.accounts[account].known]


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
    (link,) = follow_bank.note_failure(
        _followed(), "session-1", BankProblem.TOO_MANY, _NOW, has_left=True
    ).links
    assert follow_bank.next_read(link, _NOW) == _NOW + 6 * _HOUR
    assert follow_bank.next_read(link, _NOW + 6 * _HOUR) == 0
    assert not follow_bank.is_due(link, _NOW + 5 * _HOUR, has_forgotten=True)


@pytest.mark.parametrize("problem", [BankProblem.SERVICE_DOWN, BankProblem.UNREADABLE])
def test_a_reading_that_gave_nothing_is_counted(problem: BankProblem) -> None:
    counted = follow_bank.count_reading(_followed(), "session-1", _NOW)
    assert counted.links[0].reads == (_NOW - 24 * _HOUR, _NOW)
    failed = follow_bank.note_failure(counted, "session-1", problem, _NOW, has_left=True)
    assert failed == counted


def test_a_request_that_never_left_is_not_counted() -> None:
    counted = follow_bank.count_reading(_followed(), "session-1", _NOW)
    failed = follow_bank.note_failure(
        counted, "session-1", BankProblem.UNREACHABLE, _NOW, has_left=False
    )
    assert failed == _followed()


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


@pytest.mark.parametrize(
    ("last", "asked"),
    [
        # Jamais lu chez elle : tout ce qu'elle donne, même si des relevés en disent déjà.
        (None, None),
        (date(2026, 12, 28), date(2026, 12, 18)),
        # Un accord fini depuis des mois : la banque redonne tout au suivant.
        (date(2026, 6, 30), date(2026, 6, 20)),
        # Horloge remise à l'heure depuis.
        (date(2030, 1, 1), date(2026, 12, 19)),
    ],
)
def test_ten_days_are_read_again_each_time(last: date | None, asked: date | None) -> None:
    account = replace(_LINKED, bank_day=last)
    assert follow_bank.first_day(account, _TODAY) == asked


def test_a_statement_never_hides_what_the_bank_adds_later() -> None:
    """L'accord finit, un relevé dit la suite, puis l'accord est redonné."""
    december = StatementPart(
        *("", "EUR", (_BREAD,)), first_day=date(2026, 12, 1), last_day=date(2026, 12, 28)
    )
    known = (Period(date(2026, 9, 1), date(2026, 11, 30)),)
    account = replace(_LINKED, bank_day=date(2026, 11, 30), known=known)
    book = add_statement(
        _followed(accounts=(account, SAVINGS)), statement(december), [_keep_all(december, "main")]
    )
    assert _known_days(book) == [(date(2026, 9, 1), date(2026, 12, 28))]
    since = follow_bank.first_day(book.accounts[0], _TODAY)
    assert since == date(2026, 11, 20)
    # Payé le 28 novembre, et donné par la banque après sa dernière lecture.
    late = found(date(2026, 11, 28), "GARAGE DU PORT", "-450")
    after, left = _read(book, _part(late, _BREAD, first_day=since))
    assert (_labels(after), left.parts) == ([_BREAD.label, "GARAGE DU PORT"], ())
    assert after.accounts[0].bank_day == _TODAY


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
    assert (after.links[0].settled, after.links[0].skipped) == (_NOW, (("compte-2", "EUR"),))
    assert after.links[0].accounts == (account.key,)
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
    assert refused.accounts == after.accounts
    assert refused.links[0].skipped == (("compte-1", "EUR"),)


def test_a_named_account_is_kept_even_with_nothing_ticked() -> None:
    """« Écarté » veut dire que la personne l'a choisi, pas qu'elle n'a rien coché."""
    after, left = _read(ledger(links=(_LINK,)), _part(_BREAD, _RENT))
    named = follow_bank.add_answer(after, left, [PartChoice("", "Courant", "EUR", {})])
    assert (named.accounts[-1].name, named.accounts[-1].balance) == ("Courant", _D("2146.30"))
    assert (named.operations, named.links[0].skipped) == ((), ())
    assert [line.label for line in named.refused] == [_BREAD.label, _RENT.label]
    again, left = _read(named, _part(_BREAD, _RENT, _PAY), now=_NOW + 12 * _HOUR)
    assert (_labels(again), left.parts) == ([_PAY.label], ())


def test_only_the_currency_left_out_is_ignored() -> None:
    dollars = replace(_part(found(date(2026, 12, 20), "COFFEE", "-3")), currency="USD")
    after, left = _read(ledger(links=(_LINK,)), _part(_BREAD), dollars)
    choices = [_keep_all(_part(_BREAD)), PartChoice("", "", "USD", {})]
    after = follow_bank.add_answer(after, left, choices)
    assert after.links[0].skipped == (("compte-1", "USD"),)
    again, left = _read(after, _part(_BREAD, _PAY), dollars, now=_NOW + 12 * _HOUR)
    assert (_labels(again), left.parts) == ([_BREAD.label, _PAY.label], ())
    pounds = replace(dollars, currency="GBP")
    _, left = _read(again, _part(_BREAD, _PAY), dollars, pounds, now=_NOW + 24 * _HOUR)
    assert left.parts == (pounds,)


def test_what_waits_in_one_currency_never_mixes_with_another() -> None:
    dollars = replace(_part(found(date(2026, 12, 20), "COFFEE", "-3")), currency="USD")
    after, left = _read(ledger(links=(_LINK,)), _part(_BREAD), dollars)
    # Les euros ne sont pas donnés cette fois-ci, et les dollars ne repartent que du 25.
    less = replace(dollars, operations=(), first_day=date(2026, 12, 25), last_day=_LATER)
    _, left = _read(after, less, now=_NOW + 24 * _HOUR, before=left)
    assert [(part.currency, part.operations) for part in left.parts] == [
        ("USD", dollars.operations),
        ("EUR", (_BREAD,)),
    ]


def test_the_person_gives_the_currency_the_bank_does_not_say() -> None:
    silent = replace(_part(found(_TODAY, "CAFE", "-2", LineDoubt.NO_CURRENCY)), currency=None)
    after, left = _read(ledger(links=(_LINK,)), silent)
    kept = follow_bank.add_answer(after, left, [PartChoice("", "Courant", "CHF", {0: _D(-2)})])
    assert (kept.accounts[-1].currency, kept.links[0].skipped) == ("CHF", ())
    assert kept.links[0].accounts == (kept.accounts[-1].key,)
    refused = follow_bank.add_answer(after, left, [PartChoice("", "", "", {})])
    assert refused.links[0].skipped == (("compte-1", ""),)


def test_the_oldest_days_of_a_first_reading_are_kept_until_the_answer() -> None:
    """La banque donne tout l'historique pendant une heure, puis quatre-vingt-dix jours."""
    start, limit = date(2025, 1, 5), date(2026, 10, 1)
    old = found(start, "VIR ARRIVEE", "2000")
    # Sans jour, rien ne dit si elles sont anciennes : l'une est redonnée, l'autre non.
    toll = found(None, "PEAGE", "-7", LineDoubt.NO_DAY)
    fine = found(None, "AMENDE", "-90", LineDoubt.NO_DAY)
    whole = _part(old, _BREAD, toll, fine, first_day=start)
    after, left = _read(ledger(links=(_LINK,)), whole)
    less = _part(_BREAD, _PAY, toll, first_day=limit, last_day=_LATER)
    again, left = _read(after, less, now=_NOW + 24 * _HOUR, before=left)
    (part,) = left.parts
    assert part.operations == (old, _BREAD, _PAY, fine, toll)
    assert (part.first_day, part.last_day) == (start, _LATER)
    # Trois mois sans réponse : il manque des jours entre les deux, et Iris ne le cache pas.
    late = found(date(2027, 2, 1), "CINEMA", "-9")
    far = _part(late, first_day=date(2027, 1, 10), last_day=date(2027, 4, 10))
    _, left = _read(again, far, now=_NOW + 102 * 24 * _HOUR, before=left)
    assert left.parts[0].operations == (old, _BREAD, _PAY, late, fine, toll)
    assert left.parts[0].first_day == date(2027, 1, 10)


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
        follow_bank.add_reading(gone, "session-1", Reading((part,)), _NOW)


# ─── Les suivantes ────────────────────────────────────────────────────────────


def test_only_what_is_surely_new_is_added_alone() -> None:
    saved = operation(_BREAD.day, _BREAD.label, "-4.10")  # type: ignore[arg-type]
    lookalike = operation(date(2026, 12, 22), "LOYER DECEMBRE", "-600")
    unsure = found(date(2026, 12, 27), "CAFE", "2.50", LineDoubt.NO_SIGN)
    part, before = _part(_BREAD, _RENT, unsure, _PAY), _followed(saved, lookalike)
    after, left = _read(before, part)
    assert _labels(after) == [_BREAD.label, "LOYER DECEMBRE", _PAY.label]
    assert after.operations[-1].reference == "r-1"
    assert (after.accounts[0].balance, after.accounts[0].name) == (_D("2146.30"), MAIN.name)
    # Les deux douteuses attendent, et la lecture n'est pas réglée : rien ne se perd.
    assert follow_bank.count_waiting(after, left) == (0, 2)
    assert (after.links[0].settled, _known_days(after)) == (_NOW - 24 * _HOUR, _known_days(before))
    assert after.links[0].reads == (_NOW - 24 * _HOUR, _NOW)

    # La personne en garde une, refuse l'autre : la lecture d'après n'en reparle pas.
    done = follow_bank.add_answer(after, left, [PartChoice("main", "", "EUR", {2: _D("-2.50")})])
    assert _labels(done)[-1] == "CAFE"
    assert (done.links[0].settled, _known_days(done)) == (_NOW, [(date(2026, 9, 1), _TODAY)])
    again, left = _read(done, part, now=_NOW + 12 * _HOUR)
    assert (again.operations, left.parts) == (done.operations, ())


@pytest.mark.parametrize("reference", ["r-7", ""])
def test_a_correction_of_the_bank_is_asked_once(reference: str) -> None:
    known = {"key": "old", "reference": reference, "is_from_bank": True}
    old = operation(_FUEL.day, "CB STATION SERVICE", "-150.00", **known)  # type: ignore[arg-type]
    part = _part(found(_FUEL.day, "CB STATION SERVICE", "-62.30", reference=reference))
    after, left = _read(_followed(old), part)
    assert (after.operations, follow_bank.count_waiting(after, left)) == ((old,), (0, 1))

    # Gardée puis l'ancienne effacée, ou refusée : la question ne revient pas.
    both = follow_bank.add_answer(after, left, [_keep_all(part, "main")])
    kept = edit_ledger.remove_operation(both, "old")
    refused = follow_bank.add_answer(after, left, [_NOTHING_KEPT])
    for book, amount in ((kept, _D("-62.30")), (refused, _D("-150.00"))):
        again, left = _read(book, part, now=_NOW + 12 * _HOUR)
        assert ([line.amount for line in again.operations], left.parts) == ([amount], ())

    # Gardée à côté de l'ancienne : la banque ne donne plus celle-là, Iris demande quoi en faire.
    again, left = _read(both, part, now=_NOW + 12 * _HOUR)
    assert (len(again.operations), follow_bank.count_waiting(again, left)) == (2, (0, 1))
    done = follow_bank.add_answer(again, left, [_NOTHING_KEPT])
    assert [line.amount for line in done.operations] == [_D("-62.30")]


# ─── Ce que la banque ne donne plus ───────────────────────────────────────────


def test_an_operation_the_bank_takes_back_is_asked_once() -> None:
    """Un paiement annulé : sans question, Iris le compterait toujours."""
    before, _ = _read(_followed(), _part(_BREAD, _FUEL, _PAY))
    part = _part(_BREAD, _PAY, last_day=_LATER)
    after, left = _read(before, part, now=_NOW + 24 * _HOUR)
    # Rien ne s'efface sans la personne, et ces jours restent à relire jusqu'à sa réponse.
    assert (after.operations, after.accounts) == (before.operations, before.accounts)
    assert follow_bank.count_waiting(after, left) == (0, 1)
    left = follow_bank.left_to_check(after, left)
    (rank,) = (rank for rank, line in enumerate(left.parts[0].operations) if line.doubts)
    assert left.parts[0].operations[rank] == replace(_FUEL, doubts=(LineDoubt.GONE,))

    # Effacée, ou gardée quand même : la question ne revient pas.
    for kept, count in (({}, 2), ({rank: _D(-150)}, 3)):
        done = follow_bank.add_answer(after, left, [PartChoice("main", "", "EUR", kept)])
        assert (done.refused, done.accounts[0].bank_day) == ((), _LATER)
        assert follow_bank.count_waiting(done, left) == (0, 0)
        again, none = _read(done, part, now=_NOW + 36 * _HOUR)
        assert (len(again.operations), none.parts) == (count, ())
        # La banque la redonne : elle est là, une seule fois.
        last, none = _read(again, _part(_BREAD, _FUEL, _PAY), now=_NOW + 48 * _HOUR)
        assert (_labels(last).count(_FUEL.label), none.parts) == (1, ())


def test_an_operation_corrected_beyond_recognition_counts_once() -> None:
    """L'essence, réservée puis payée : le montant et le libellé changent ensemble."""
    book, _ = _read(_followed(), _part(_FUEL, _PAY))
    part = _part(found(_FUEL.day, "CARTE TOTAL ENERGIES", "-62.30"), _PAY)
    after, left = _read(book, part, now=_NOW + 12 * _HOUR)
    # La nouvelle est sûre, l'ancienne attend la réponse.
    assert (len(after.operations), follow_bank.count_waiting(after, left)) == (3, (0, 1))
    done = follow_bank.add_answer(after, left, [_NOTHING_KEPT])
    assert _labels(done) == [_PAY.label, "CARTE TOTAL ENERGIES"]


def test_one_of_two_identical_coffees_taken_back_leaves_the_other() -> None:
    coffee = found(date(2026, 12, 26), "CARTE CAFE DU COIN", "-2.50")
    book, _ = _read(_followed(), _part(coffee, coffee))
    after, left = _read(book, _part(coffee), now=_NOW + 12 * _HOUR)
    assert (len(after.operations), follow_bank.count_waiting(after, left)) == (2, (0, 1))
    # Effacé à la main pendant que la question attend : il n'y a plus rien à demander.
    by_hand = edit_ledger.remove_operation(after, after.operations[0].key)
    assert follow_bank.count_waiting(by_hand, left) == (0, 0)
    done = follow_bank.add_answer(after, left, [_NOTHING_KEPT])
    again, none = _read(done, _part(coffee), now=_NOW + 24 * _HOUR)
    assert (len(again.operations), none.parts) == (1, ())


_OLD_RENT = (_RENT.day, "LOYER", "-600")


@pytest.mark.parametrize(
    "line",
    [
        operation(*_OLD_RENT),
        operation(*_OLD_RENT, account="savings", is_from_bank=True),
        operation(date(2026, 12, 20), "LOYER", "-600", is_from_bank=True),
        operation(*_OLD_RENT, is_from_bank=True, other_day=date(2026, 12, 17)),
        operation(date(2027, 1, 3), "LOYER", "-600", is_from_bank=True),
    ],
    ids=[
        *("d'un relevé", "d'un autre compte", "des premiers jours relus"),
        *("achetée avant ces jours", "à venir"),
    ],
)
def test_only_what_the_bank_should_give_again_is_asked(line: Operation) -> None:
    withdrawn = operation(_FUEL.day, "ESSENCE", "-150", is_from_bank=True)  # type: ignore[arg-type]
    others = [replace(line, key=f"other-{number}") for number in range(3)]
    _, left = _read(_followed(withdrawn, *others), _part(_BREAD, _PAY))
    (part,) = left.parts
    assert [found.label for found in part.operations if found.doubts] == ["ESSENCE"]


def test_what_is_withdrawn_from_a_card_debited_once_a_month_is_asked() -> None:
    """Des semaines entre l'achat et le débit : la banque redonne pourtant les autres."""
    books, hotel, shoes = (
        replace(found(_YESTERDAY, label, amount), other_day=date(2026, 12, day))
        for day, label, amount in (
            (2, "LIBRAIRIE", "-9"),
            (8, "HOTEL", "-90"),
            (15, "BOTTES", "-60"),
        )
    )
    book, _ = _read(_followed(), _part(books, hotel, shoes))
    _, left = _read(book, _part(books, shoes), now=_NOW + 12 * _HOUR)
    (part,) = left.parts
    assert [line.label for line in part.operations if line.doubts] == ["HOTEL"]
    # Plus rien d'aussi ancien : elle choisit peut-être d'après la date d'achat.
    _, left = _read(book, _part(hotel, shoes), now=_NOW + 12 * _HOUR)
    assert left.parts == ()


def test_an_answer_that_is_not_whole_asks_nothing() -> None:
    book, _ = _read(_followed(), _part(_RENT, _FUEL, _PAY))
    # Presque plus rien d'un coup : c'est la banque qui répond mal.
    for lines in ((), (_PAY,)):
        _, left = _read(book, _part(*lines), now=_NOW + 12 * _HOUR)
        assert left.parts == ()
    # Un compte du même numéro n'a pas répondu : cette opération est peut-être à lui.
    for is_partial, asked in ((True, 0), (False, 1)):
        part = replace(_part(_RENT, _PAY), is_partial=is_partial)
        _, left = _read(book, part, now=_NOW + 12 * _HOUR)
        assert len(left.parts) == asked


def test_the_days_of_an_account_half_read_are_not_known() -> None:
    """Un autre compte du même numéro n'a pas répondu. La réponse de la personne n'y change rien."""
    fee = found(_TODAY, "FRAIS", None)
    after, left = _read(_followed(), _part(_BREAD, fee, is_partial=True))
    assert _labels(after) == [_BREAD.label]
    assert (after.accounts[0].bank_day, after.accounts[0].known) == (_YESTERDAY, _KNOWN)
    after = follow_bank.add_answer(after, left, [_NOTHING_KEPT])
    assert (after.accounts[0].bank_day, after.accounts[0].known) == (_YESTERDAY, _KNOWN)
    assert after.links[0].shown == (ShownLine("main", fee),)


def test_what_the_bank_took_back_still_waits_when_it_gives_less_days() -> None:
    book, _ = _read(_followed(), _part(_RENT, _PAY))
    after, left = _read(book, _part(_PAY), now=_NOW + 12 * _HOUR)
    late = _part(_PAY, first_day=date(2026, 12, 27))
    after, left = _read(after, late, now=_NOW + 24 * _HOUR, before=left)
    assert follow_bank.count_waiting(after, left) == (0, 1)
    done = follow_bank.add_answer(after, left, [_NOTHING_KEPT])
    assert _labels(done) == [_PAY.label]


def test_a_statement_never_changes_what_the_bank_should_give_again() -> None:
    book, _ = _read(_followed(), _part(_RENT, _PAY))
    file = StatementPart("", "EUR", (replace(_RENT, label="LOYER"),))
    after = add_statement(book, statement(file), [_NOTHING_KEPT])
    assert (after.operations, len(after.refused)) == (book.operations, 1)


# ─── Ce qui attend, et ce qui revient ─────────────────────────────────────────


def test_a_question_left_for_weeks_loses_nothing() -> None:
    unsure = found(date(2026, 12, 27), "CAFE", "2.50", LineDoubt.NO_SIGN)
    book, _ = _read(_followed(), _part(unsure))
    # Iris a redémarré entre-temps : il ne reste que le livre.
    day = date(2027, 1, 19)
    first = follow_bank.first_day(book.accounts[0], day)
    assert first == date(2026, 12, 18)
    fresh = found(date(2027, 1, 5), "CINEMA", "-9")
    part = _part(unsure, fresh, first_day=first, last_day=day)
    book, left = _read(book, part, now=_NOW + 21 * 24 * _HOUR)
    # Le cinéma n'attend pas la réponse, le café est toujours là.
    assert (_labels(book), follow_bank.count_waiting(book, left)) == (["CINEMA"], (0, 1))
    done = follow_bank.add_answer(book, left, [PartChoice("main", "", "EUR", {})])
    assert (_labels(done), _known_days(done)) == (["CINEMA"], [(date(2026, 9, 1), day)])


def test_an_answer_never_makes_a_later_reading_forgotten() -> None:
    unsure = found(date(2026, 12, 27), "CAFE", "2.50", LineDoubt.NO_SIGN)
    after, left = _read(_followed(), _part(unsure))
    # Pendant que la personne répond, une lecture passe, où plus rien n'attend.
    again, _ = _read(after, _part(), now=_NOW + _HOUR)
    done = follow_bank.add_answer(again, left, [PartChoice("main", "", "EUR", {0: _D("-2.50")})])
    assert (done.links[0].settled, _labels(done)) == (_NOW + _HOUR, ["CAFE"])


def test_what_waits_stays_while_its_account_says_nothing() -> None:
    unsure = found(date(2026, 12, 27), "CAFE", "2.50", LineDoubt.NO_SIGN)
    first, second = _part(unsure), _part(_PAY, bank="compte-2")
    after, left = _read(_followed(accounts=(_LINKED, _LINKED_SAVINGS)), first, second)
    # Le livret, où rien n'attend, avance seul. Il est suivi maintenant.
    until = [(date(2026, 9, 1), _TODAY)]
    assert (_known_days(after), _known_days(after, 1)) == ([*_known_days(_followed())], until)
    assert after.links[0].accounts == ("main", "savings")
    reading = Reading((replace(second, last_day=_LATER),), BankProblem.SILENT_ACCOUNT)
    again, still = follow_bank.add_reading(
        after, "session-1", reading, _NOW + 24 * _HOUR, before=left
    )
    assert still.parts == left.parts
    assert _known_days(again, 1) == [(date(2026, 9, 1), _LATER)]
    # La personne a répondu depuis : ce compte peut rester muet, plus rien n'y attend.
    done = follow_bank.add_answer(again, still, [PartChoice("main", "", "EUR", {})])
    _, none = follow_bank.add_reading(done, "session-1", reading, _NOW + 48 * _HOUR, before=still)
    assert none.parts == ()


@pytest.mark.parametrize(
    ("lines", "closing"),
    [((_BREAD, _PAY), "3646.30"), ((), "2146.30")],
    ids=["les mêmes opérations", "le même solde"],
)
def test_an_account_that_waits_is_shown_once_when_its_mark_changes(
    lines: tuple[FoundOperation, ...], closing: str
) -> None:
    """Et avec toute son histoire : la banque ne la donne que la première fois."""
    book, old = ledger(links=(_LINK,)), found(date(2025, 3, 2), "VIR PRIME", "800")
    _, left = _read(book, _part(old, _BREAD, first_day=old.day))
    renamed = replace(_part(*lines, closing=_D(closing)), bank_ids=("nouvelle", "compte-1"))
    _, left = _read(book, renamed, now=_NOW + _HOUR, before=left)
    (part,) = left.parts
    assert (part.bank_ids, part.operations) == (renamed.bank_ids, (old, *lines))


def test_a_question_waits_once_when_the_mark_of_its_account_changes() -> None:
    """De ses deux opérations de ces jours-là, la banque a retiré l'une."""
    book, _ = _read(_followed(), _part(_BREAD, _FUEL))
    book, left = _read(book, _part(_BREAD), now=_NOW + 12 * _HOUR)
    moved = _part(_BREAD, _PAY, closing=_D("3646.30"), last_day=_LATER)
    renamed = replace(moved, bank_ids=("nouvelle", "compte-1"))
    book, left = _read(book, renamed, now=_NOW + 24 * _HOUR, before=left)
    assert follow_bank.count_waiting(book, left) == (0, 1)


def test_a_card_never_takes_what_waits_on_the_account_it_debits() -> None:
    """La banque ne donne que la carte, d'abord nouvelle puis connue : l'autre attend toujours."""
    # Leurs soldes sont les mêmes, mais ils sont nuls.
    book, nothing = ledger(links=(_LINK,)), _D(0)
    _, left = _read(book, _part(_BREAD, _RENT, closing=nothing))
    card = _part(_FUEL, closing=nothing, first_day=_FUEL.day)
    for hours in (1, 2):
        card = replace(card, bank_ids=("carte", "compte-1"))
        _, left = _read(book, card, now=_NOW + hours * _HOUR, before=left)
        assert [part.operations for part in left.parts] == [(_FUEL,), (_BREAD, _RENT)]


def test_a_line_that_cannot_be_kept_is_shown_once() -> None:
    no_day = found(None, "PEAGE", "-7.00", LineDoubt.NO_DAY)
    no_amount = found(date(2026, 12, 24), "", None, LineDoubt.NO_AMOUNT)
    after, left = _read(_followed(), _part(no_day, no_amount, _PAY))
    assert follow_bank.count_waiting(after, left) == (0, 2)
    done = follow_bank.add_answer(after, left, [PartChoice("main", "", "EUR", {})])
    assert follow_bank.count_waiting(done, left) == (0, 0)
    again, left = _read(done, _part(no_day, no_amount, _PAY, last_day=_LATER), now=_NOW + 86_400)
    assert (left.parts, _known_days(again)) == ((), [(date(2026, 9, 1), _LATER)])
    # Un deuxième péage pareil n'a jamais été montré, ni celui d'un autre compte.
    again, left = _read(done, _part(no_day, no_day, no_amount, _PAY), now=_NOW + 86_400)
    assert follow_bank.count_waiting(again, left) == (0, 1)
    assert follow_bank.left_to_check(again, left).parts[0].operations == (_PAY, no_day)
    both = replace(done, accounts=(done.accounts[0], _LINKED_SAVINGS))
    parts = _part(no_day, _PAY), _part(no_day, bank="compte-2")
    again, left = _read(both, *parts, now=_NOW + 86_400)
    assert follow_bank.count_waiting(again, left) == (0, 1)


def test_what_the_person_left_out_is_not_shown_again() -> None:
    unsure = found(date(2026, 12, 27), "CAFE", "2.50", LineDoubt.NO_SIGN)
    refused = operation(_RENT.day, _RENT.label, "-600", is_from_bank=True)  # type: ignore[arg-type]
    after, left = _read(_followed(refused=(refused,)), _part(_BREAD, _RENT, unsure))
    shown = follow_bank.left_to_check(after, left)
    assert shown.parts[0].operations == (_BREAD, unsure)
    done = follow_bank.add_answer(after, shown, [PartChoice("main", "", "EUR", {})])
    assert follow_bank.count_waiting(done, left) == (0, 0)
    assert follow_bank.left_to_check(done, left).parts == ()

    # Un deuxième café, pareil : sans le premier à côté, il passerait pour celui déjà écarté.
    again, left = _read(done, _part(_BREAD, unsure, unsure), now=_NOW + 12 * _HOUR)
    assert follow_bank.count_waiting(again, left) == (0, 1)
    shown = follow_bank.left_to_check(again, left)
    assert shown.parts[0].operations == (_BREAD, unsure, unsure)
    kept = [PartChoice("main", "", "EUR", {2: _D("-2.50")})]
    done = follow_bank.add_answer(again, shown, kept)
    again, left = _read(done, _part(_BREAD, unsure, unsure), now=_NOW + 24 * _HOUR)
    assert (_labels(again), left.parts) == ([_BREAD.label, "CAFE"], ())


def test_an_operation_given_twice_by_the_bank_is_asked_once() -> None:
    """Deux retraits pareils, ou un seul que la banque répète : la personne le dit."""
    cash = found(date(2026, 12, 26), "RETRAIT DAB GARE", "-100", reference="GAB42")
    again = replace(cash, doubts=(LineDoubt.REPEATED,))
    after, left = _read(_followed(), _part(cash, again))
    assert (_labels(after), follow_bank.count_waiting(after, left)) == ([cash.label], (0, 1))
    # Sans réponse, et dans l'autre ordre : la première n'est pas ajoutée une deuxième fois.
    part = _part(again, cash)
    after, left = _read(after, part, now=_NOW + 12 * _HOUR, before=left)
    assert (_labels(after), follow_bank.count_waiting(after, left)) == ([cash.label], (0, 1))
    for kept, count in (({}, 1), ({0: _D(-100)}, 2)):
        done = follow_bank.add_answer(after, left, [PartChoice("main", "", "EUR", kept)])
        last, none = _read(done, part, now=_NOW + 24 * _HOUR)
        assert (len(last.operations), none.parts) == (count, ())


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


def test_erasing_the_dollars_keeps_the_euros() -> None:
    book = _followed(accounts=(_LINKED, _DOLLARS))
    toll = found(None, "PEAGE", "-7", LineDoubt.NO_DAY)
    seen = tuple(ShownLine(key, toll) for key in ("main", "dollars"))
    book = replace(book, links=(replace(book.links[0], accounts=("main", "dollars"), shown=seen),))
    dollars = replace(_part(found(_TODAY, "COFFEE", "-3")), currency="USD")
    waiting = _read(book, _part(found(_TODAY, "CAFE", "2", LineDoubt.NO_SIGN)), dollars)[1]
    gone = edit_ledger.remove_account(book, "dollars")
    (link,) = gone.links
    assert (link.skipped, link.accounts) == ((("compte-1", "USD"),), ("main",))
    # Rien de ce compte ne reste dans le fichier.
    assert link.shown == seen[:1]
    # Un compte que la banque ne connaît pas ne la regarde pas.
    book = replace(book, accounts=(*book.accounts, SAVINGS))
    assert edit_ledger.remove_account(book, "savings").links == book.links
    again, left = _read(gone, _part(_PAY), dollars)
    assert (_labels(again), left.parts) == ([_PAY.label], ())
    # Ce qui attendait dans ce compte n'attend plus.
    unsure = replace(waiting, parts=(*waiting.parts, dollars))
    assert follow_bank.count_waiting(gone, unsure) == (0, 1)


def test_what_is_older_than_the_question_is_ignored() -> None:
    old = found(date(2026, 12, 1), "TRES VIEILLE", "-9")
    refused = operation(date(2026, 12, 2), "REFUSEE", "-1")
    after, left = _read(_followed(refused=(refused,)), _part(old, _PAY))
    # Hier moins dix jours : le 18. Un vieux refus reste : un relevé peut encore l'apporter.
    assert (_labels(after), left.parts, after.refused) == ([_PAY.label], (), (refused,))


@pytest.mark.parametrize(
    "problem",
    [None, BankProblem.PERIOD, BankProblem.SILENT_ACCOUNT, BankProblem.MISSING_ACCOUNT],
)
def test_a_missing_account_never_stops_the_others(problem: BankProblem | None) -> None:
    after, left = follow_bank.add_reading(
        _followed(), "session-1", Reading((_part(_PAY),), problem), _NOW
    )
    assert (_labels(after), left.parts, left.read_at) == ([_PAY.label], (), _NOW)
    (link,) = after.links
    assert (link.settled, link.read_at, link.paused_until) == (_NOW, _NOW, 0)
    assert _known_days(after) == [(date(2026, 9, 1), _TODAY)]


@pytest.mark.parametrize(
    ("before", "known"),
    [
        (_KNOWN, [(date(2026, 9, 1), date(2026, 12, 17))]),
        # Tous ces jours-là pouvaient encore changer.
        ([Period(date(2026, 12, 18), _YESTERDAY)], []),
        # Un relevé a dit la suite depuis : ses jours à lui sont sûrs.
        (
            [Period(date(2026, 9, 1), date(2027, 1, 31))],
            [(date(2026, 9, 1), date(2026, 12, 17)), (date(2026, 12, 29), date(2027, 1, 31))],
        ),
        (
            [*_KNOWN, Period(date(2027, 2, 1), date(2027, 2, 10))],
            [(date(2026, 9, 1), date(2026, 12, 17)), (date(2027, 2, 1), date(2027, 2, 10))],
        ),
        # Le même, avec son solde : il va jusqu'à ces jours-là.
        (
            [Period(date(2026, 9, 1), date(2027, 1, 31), closing=_D("12"))],
            [(date(2026, 9, 1), date(2027, 1, 31))],
        ),
    ],
)
def test_days_the_bank_no_longer_gives_leave_a_hole(
    before: Sequence[Period], known: list[tuple[date, date]]
) -> None:
    """Elle complète parfois les dix derniers jours : sans les relire, ils ne sont pas sûrs."""
    account = replace(_LINKED, known=tuple(before))
    late = _part(first_day=date(2027, 3, 1), last_day=date(2027, 5, 1))
    after, _ = _read(_followed(accounts=(account,)), late, now=_NOW + 123 * 24 * _HOUR)
    assert _known_days(after) == [*known, (date(2027, 3, 1), date(2027, 5, 1))]


def test_the_days_of_a_statement_stay_known_when_the_bank_starts_later() -> None:
    november = replace(MAIN, known=(Period(date(2026, 11, 1), date(2026, 11, 30)),))
    part = _part(_BREAD, first_day=date(2026, 12, 5))
    after, left = _read(ledger(links=(_LINK,), accounts=(november,)), part)
    done = follow_bank.add_answer(after, left, [_keep_all(part, "main")])
    assert _known_days(done) == [
        (date(2026, 11, 1), date(2026, 11, 30)),
        (date(2026, 12, 5), _TODAY),
    ]


def test_a_reading_never_proves_that_a_statement_is_missing() -> None:
    """Son solde compte peut-être ce qu'elle n'a pas donné, et des lignes en ont été retirées."""
    refused = operation(_RENT.day, _RENT.label, "-600", is_from_bank=True)  # type: ignore[arg-type]
    old = found(date(2026, 12, 1), "TRES VIEILLE", "-9")
    after, _ = _read(_followed(refused=(refused,)), _part(old, _RENT, _PAY))
    after = add_part(
        after,
        StatementPart("", "EUR", (), first_day=date(2027, 2, 1), last_day=date(2027, 2, 28)),
        PartChoice("main", "", "EUR", {}),
    )
    before, statement_after = after.accounts[0].known
    assert before == Period(date(2026, 9, 1), _TODAY)
    assert not is_surely_missing(before, replace(statement_after, opening=_D("100")))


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


def test_a_purchase_debited_after_a_long_week_end_counts_once() -> None:
    """La banque connectée ne donne que le débit, et son relevé les deux dates."""
    debit = found(date(2026, 12, 28), "CARTE MARCHE", "-162.30")
    bought = replace(debit, day=date(2026, 12, 21), other_day=debit.day)
    file, bank = StatementPart("", "EUR", (bought,)), _part(debit)
    after, _ = _read(_followed(), bank)
    both = add_statement(after, statement(file), [_keep_all(file, "main")])
    assert both.operations == after.operations
    # Dans l'autre sens aussi : le livre retient les deux dates du relevé.
    book = add_statement(_followed(), statement(file), [_keep_all(file, "main")])
    assert [(line.day, line.other_day) for line in book.operations] == [(bought.day, debit.day)]
    after, left = _read(book, bank)
    assert (after.operations, left.parts) == (book.operations, ())


def test_a_line_left_out_of_a_statement_never_hides_one_of_the_bank() -> None:
    """Son relevé date chaque repas du jour où il est débité : le lendemain."""
    first, second, third = (
        found(date(2026, 12, day), "CANTINE DU LAC", "-8.50") for day in (21, 22, 23)
    )
    after, _ = _read(_followed(), _part(first, second))
    # La ligne du 23, c'est le repas du 22 : la personne n'en veut pas.
    file = StatementPart("", "EUR", (second, third))
    after = add_statement(after, statement(file), [PartChoice("main", "", "EUR", {})])
    assert [line.day for line in after.refused] == [third.day]
    # Le vrai repas du 23 arrive ensuite par la banque.
    part = _part(first, second, third)
    after, left = _read(after, part, now=_NOW + 12 * _HOUR)
    assert (len(after.operations), follow_bank.count_waiting(after, left)) == (2, (0, 1))
    for kept, count in (({2: _D("-8.50")}, 3), ({}, 2)):
        done = follow_bank.add_answer(after, left, [PartChoice("main", "", "EUR", kept)])
        # La question ne se pose qu'une fois, même si la réponse est non.
        last, none = _read(done, part, now=_NOW + 24 * _HOUR)
        assert (len(last.operations), none.parts) == (count, ())


def test_a_statement_that_brings_the_waiting_lines_leaves_nothing_to_check() -> None:
    after, left = _read(_followed(operation(_RENT.day, "LOYER", "-600")), _part(_RENT))  # type: ignore[arg-type]
    assert follow_bank.count_waiting(after, left) == (0, 1)
    brought = replace(after, operations=(operation(_RENT.day, _RENT.label, "-600"),))  # type: ignore[arg-type]
    assert follow_bank.count_waiting(brought, left) == (0, 0)


def test_the_lines_left_out_of_a_statement_still_tell_its_account() -> None:
    file = StatementPart("", "EUR", _MONTH)
    kept = PartChoice("", "Compte", "EUR", {0: _D("-4.10"), 2: _D(1500)})
    book = add_statement(Ledger(links=(_LINK,)), statement(file), [kept])
    late = found(date(2026, 12, 28), "CARTE CAFE DU COIN", "-2.50")
    assert find_account(book, _part(_RENT, _PAY, late)) == book.accounts[0].key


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


def test_an_older_mark_of_an_account_needs_another_proof() -> None:
    """Une carte porte aussi celle du compte qu'elle débite."""
    renamed = replace(_part(_PAY), bank_ids=("nouvelle", "compte-1"))
    book = ledger(accounts=(replace(_LINKED, balance=_D("9.00"), balance_day=_YESTERDAY), SAVINGS))
    assert find_account(book, renamed) == ""
    # Son solde n'a pas bougé, ou bien c'est le solde de départ de ce que la banque donne.
    for closing in ("9.00", "1509.00"):
        assert find_account(book, replace(renamed, closing=_D(closing))) == "main"


def test_the_surest_mark_of_an_account_comes_first() -> None:
    card = replace(SAVINGS, bank_id="carte")
    both = replace(_part(), bank_ids=("carte", "compte-1"))
    assert find_account(ledger(accounts=(_LINKED, card)), both) == "savings"


@pytest.mark.parametrize("account", ["", "savings"], ids=["nouveau", "autre"])
def test_an_account_of_the_bank_goes_to_one_account_only(account: str) -> None:
    book, part = ledger(accounts=(_LINKED, SAVINGS)), _part(_BREAD)
    with pytest.raises(ValueError, match="relié"):
        add_part(book, part, PartChoice(account, "Copie", "EUR", {0: _BREAD.amount}))  # type: ignore[dict-item]


# ─── La connexion ─────────────────────────────────────────────────────────────


def test_renewing_an_agreement_continues_where_it_was() -> None:
    before = _followed().links[0]
    before = replace(before, shown=(ShownLine("main", _BREAD),), paused_until=_NOW)
    renewed = replace(_LINK, session="session-2", until=date(2027, 12, 1))
    book = follow_bank.add_link(replace(_followed(), links=(before,)), renewed)
    assert book.links == (replace(before, session="session-2", until=date(2027, 12, 1)),)
    assert book.to_close == (BankToClose("session-1", _LINK.until),)
    other = replace(_LINK, session="session-3", bank="Épargne du Port")
    assert len(follow_bank.add_link(book, other).links) == 2


def test_renewing_an_agreement_offers_again_what_was_left_out() -> None:
    joint, savings = _part(_RENT, bank="compte-2"), _part(_PAY, bank="compte-3")
    after, left = _read(ledger(links=(_LINK,)), _part(_BREAD), joint, savings)
    nothing = PartChoice("", "", "EUR", {})
    after = follow_bank.add_answer(after, left, [_keep_all(_part(_BREAD)), nothing, nothing])
    after = edit_ledger.remove_account(after, after.accounts[-1].key)
    every = (_part(_BREAD), joint, savings, _part(bank="compte-4"))
    after, left = _read(after, *every, now=_NOW + _HOUR)
    assert [part.bank_ids for part in left.parts] == [("compte-4",)]

    renewed = replace(_LINK, session="session-2")
    after = follow_bank.add_link(after, renewed)
    before, left = follow_bank.add_reading(after, "session-2", Reading(every), _NOW + 2 * _HOUR)
    assert follow_bank.count_waiting(before, left) == (4, 0)
    shown = follow_bank.left_to_check(before, left)
    # Le dernier est vraiment nouveau : la personne n'en a encore rien dit.
    assert [part.was_left_out for part in shown.parts] == [True, True, True, False]
    # Laissés de côté une fois de plus, ils ne reviennent pas avant l'accord suivant.
    after = follow_bank.add_answer(before, shown, [nothing] * 4)
    after, left = follow_bank.add_reading(after, "session-2", Reading(every), _NOW + 3 * _HOUR)
    assert (after.accounts, after.operations, left.parts) == (ledger().accounts, (), ())
    after = follow_bank.add_link(after, replace(_LINK, session="session-3"))
    after, left = follow_bank.add_reading(after, "session-3", Reading(every), _NOW + 4 * _HOUR)
    shown = follow_bank.left_to_check(after, left)
    assert [part.was_left_out for part in shown.parts] == [True] * 4


def test_disconnecting_keeps_the_accounts() -> None:
    refused = operation(date(2026, 12, 20), "REFUSEE", "-1")
    book = _followed(operation(date(2026, 12, 21), "GARDEE", "-2"), refused=(refused,))
    left = follow_bank.remove_links(book, ["session-1"])
    assert left == replace(book, links=())


def test_a_bank_left_is_kept_aside_until_it_is_closed() -> None:
    other = replace(_LINK, session="session-2", bank="Épargne du Port")
    book = replace(_followed(), links=(_LINK, other))
    left = follow_bank.leave(book, {"session-1": _LINK.until})
    assert left == replace(book, links=(other,), to_close=(BankToClose("session-1", _LINK.until),))
    # Demandé deux fois, elle n'y est qu'une.
    assert follow_bank.leave(left, {"session-1": _LINK.until}) == left
    # Son accord finit le 27 juin 2027 : jusqu'au soir, elle peut encore être lue.
    last = _NOW + 180 * 24 * _HOUR
    assert follow_bank.list_over(left, last) == []
    assert follow_bank.list_over(left, last + 24 * _HOUR) == ["session-1"]
    assert follow_bank.remove_links(left, ["session-1"]) == replace(book, links=(other,))
