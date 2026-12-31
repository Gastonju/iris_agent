"""Ce que la personne change dans ses comptes, et le relevé qu'elle y range."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from modules.finance_tracker.entities.bank_statement import (
    BalanceCheck,
    Known,
    Layout,
    LineDoubt,
    StatementPart,
)
from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.ledger import Budget, Correction, Due, Ledger, Repeat
from modules.finance_tracker.entities.operation import Account, Period
from modules.finance_tracker.use_cases import edit_ledger
from modules.finance_tracker.use_cases.classify import classify
from modules.finance_tracker.use_cases.save_statement import (
    add_part,
    add_statement,
    compare,
    find_account,
    remove_added,
)
from shared.bookkeeping import PartChoice
from tests._finance import MAIN, SAVINGS, found, ledger, operation, statement

_D = Decimal
_BREAD = operation(date(2026, 12, 3), "CARTE 03/12 BOULANGERIE DU PORT", "-4.10", key="bread")
_BREAD_AGAIN = operation(date(2026, 12, 9), "CARTE 09/12 BOULANGERIE DU PORT", "-5.20", key="more")
_REFUND = operation(date(2026, 12, 10), "CARTE 10/12 BOULANGERIE DU PORT", "2.00", key="refund")
_RENT = operation(date(2026, 12, 5), "PRLV LOYER RESIDENCE", "-600", key="rent")
_LEDGER = ledger(_BREAD, _BREAD_AGAIN, _REFUND, _RENT)
# Un employeur chez qui la personne achète aussi.
_SHOP = ledger(
    operation(date(2026, 12, 1), "VIR ZORGLUB SARL", "900", key="pay"),
    operation(date(2026, 12, 2), "VIR ZORGLUB SARL", "150", key="bonus"),
    operation(date(2026, 12, 9), "CARTE 08/12 ZORGLUB SARL", "-45", key="order"),
    operation(date(2026, 12, 16), "CARTE 15/12 ZORGLUB SARL", "-15", key="again"),
)
_EVERYTHING_ELSE = dict.fromkeys(("pay", "bonus", "order", "again"), Category.OTHER)

# ─── Classer ──────────────────────────────────────────────────────────────────


def _choices(changed: Ledger) -> dict[str, Category | None]:
    return {line.key: line.choice for line in changed.operations}


def test_one_line_is_classified_alone() -> None:
    changed = edit_ledger.choose_category(_LEDGER, "bread", Category.GROCERIES, for_all=False)
    assert _choices(changed) == {
        "bread": Category.GROCERIES,
        "more": None,
        "refund": None,
        "rent": None,
    }
    assert changed.corrections == ()


def test_a_merchant_is_learned_and_the_lines_chosen_before_follow() -> None:
    before = edit_ledger.choose_category(_LEDGER, "more", Category.OUTINGS, for_all=False)
    changed = edit_ledger.choose_category(before, "bread", Category.GROCERIES, for_all=True)
    assert set(_choices(changed).values()) == {None}
    (learned,) = changed.corrections
    assert learned.category is Category.GROCERIES
    # Le même marchand n'est appris qu'une fois : le dernier choix gagne.
    again = edit_ledger.choose_category(changed, "refund", Category.OUTINGS, for_all=True)
    assert again.corrections == (Correction(learned.merchant, Category.OUTINGS),)


def test_a_choice_given_up_is_forgotten() -> None:
    learned = edit_ledger.choose_category(_LEDGER, "rent", Category.OUTINGS, for_all=True)
    changed = edit_ledger.choose_category(learned, "rent", Category.HOUSING, for_all=False)
    # Seule de son marchand : la suivante ne reprend pas ce que la personne vient d'abandonner.
    assert (_choices(changed)["rent"], changed.corrections) == (Category.HOUSING, ())
    # À plusieurs, c'est une exception, tant qu'une autre suit encore ce qui a été appris.
    changed = edit_ledger.choose_category(_LEDGER, "more", Category.OUTINGS, for_all=True)
    for key, is_learned in (("bread", True), ("more", True), ("refund", False)):
        changed = edit_ledger.choose_category(changed, key, Category.HEALTH, for_all=False)
        assert bool(changed.corrections) is is_learned, key


def test_an_income_never_takes_the_choice_of_a_payment() -> None:
    before = edit_ledger.choose_category(_LEDGER, "bread", Category.GROCERIES, for_all=False)
    changed = edit_ledger.choose_category(before, "refund", Category.INCOME, for_all=True)
    assert _choices(changed)["bread"] is Category.GROCERIES


def test_an_income_is_learned_for_the_money_received_only() -> None:
    learned = edit_ledger.choose_category(_SHOP, "order", Category.OTHER, for_all=True)
    paid = edit_ledger.choose_category(learned, "pay", Category.INCOME, for_all=True)
    # Ce qui sort garde ce qui avait été appris.
    assert classify(paid) == {**_EVERYTHING_ELSE, "pay": Category.INCOME, "bonus": Category.INCOME}
    # Classer ensuite une dépense laisse le revenu où il est.
    sorted_later = edit_ledger.choose_category(paid, "again", Category.SHOPPING, for_all=True)
    assert classify(sorted_later) == {
        "pay": Category.INCOME,
        "bonus": Category.INCOME,
        "order": Category.SHOPPING,
        "again": Category.SHOPPING,
    }
    # Sauf si c'est l'argent reçu que la personne classe autrement.
    changed = edit_ledger.choose_category(sorted_later, "pay", Category.HEALTH, for_all=True)
    assert set(classify(changed).values()) == {Category.HEALTH}


def test_money_that_goes_out_teaches_no_income() -> None:
    # Un trop-perçu rendu à l'employeur : cette ligne-là seulement.
    changed = edit_ledger.choose_category(_SHOP, "order", Category.INCOME, for_all=True)
    assert (changed.corrections, _choices(changed)) == (
        (),
        {"pay": None, "bonus": None, "order": Category.INCOME, "again": None},
    )


@pytest.mark.parametrize("key", ["pay", "bonus", "order", "again"])
@pytest.mark.parametrize(
    ("category", "is_income_known"),
    [(Category.INCOME, False), (Category.SHOPPING, False), (Category.SHOPPING, True)],
)
def test_what_is_announced_is_what_changes(
    key: str, category: Category, is_income_known: bool
) -> None:
    before = edit_ledger.choose_category(_SHOP, "again", Category.OTHER, for_all=True)
    if is_income_known:
        before = edit_ledger.choose_category(before, "pay", Category.INCOME, for_all=True)
    old = classify(before)
    new = classify(edit_ledger.choose_category(before, key, category, for_all=True))
    changed = {known for known in new if new[known] is not old[known]}
    # De l'argent rendu n'apprend aucun revenu : rien n'est annoncé, et lui seul change.
    is_learned = category is not Category.INCOME or key in ("pay", "bonus")
    assert edit_ledger.list_alike(before, key, category) == (changed if is_learned else set())
    assert (is_learned or changed == {key}) and key in changed
    assert {new[known] for known in changed} == {category}


def test_a_label_that_names_nobody_teaches_nothing() -> None:
    nameless = operation(date(2026, 12, 4), "CARTE 04/12", "-9", key="nameless")
    changed = edit_ledger.choose_category(
        ledger(nameless), "nameless", Category.HEALTH, for_all=True
    )
    assert (_choices(changed), changed.corrections) == ({"nameless": Category.HEALTH}, ())


# ─── Le reste ─────────────────────────────────────────────────────────────────


def test_a_budget_is_replaced_then_removed() -> None:
    first = edit_ledger.set_budget(_LEDGER, Category.GROCERIES, "EUR", _D("250"))
    dollars = edit_ledger.set_budget(first, Category.GROCERIES, "USD", _D("90"))
    second = edit_ledger.set_budget(dollars, Category.GROCERIES, "EUR", _D("260.50"))
    assert {(known.currency, known.amount) for known in second.budgets} == {
        ("USD", _D("90")),
        ("EUR", _D("260.50")),
    }
    last = edit_ledger.set_budget(second, Category.GROCERIES, "EUR", None)
    assert last.budgets == (Budget(Category.GROCERIES, "USD", _D("90")),)


def test_an_account_leaves_with_its_operations() -> None:
    both = replace(
        _LEDGER, operations=(*_LEDGER.operations, operation(date(2026, 12, 5), "X", "9", "savings"))
    )
    left = edit_ledger.remove_account(both, "main")
    assert left.accounts == (SAVINGS,)
    assert [line.account for line in left.operations] == ["savings"]


def test_a_name_is_cleaned() -> None:
    renamed = edit_ledger.rename_account(_LEDGER, "main", "  Compte\u202e  joint\n")
    assert renamed.accounts[0].name == "Compte joint"
    assert len(edit_ledger.rename_account(_LEDGER, "main", "x" * 500).accounts[0].name) == 60


def test_a_due_keeps_its_place_when_it_changes() -> None:
    tax = Due("tax", "Impôt", date(2027, 9, 15), Repeat.YEARLY, "EUR", _D("812"))
    gym = Due("gym", "Sport", date(2027, 1, 5), Repeat.MONTHLY, "EUR")
    both = edit_ledger.save_due(edit_ledger.save_due(_LEDGER, tax), gym)
    changed = edit_ledger.save_due(both, replace(tax, name="Impôt sur le revenu"), "tax")
    assert [due.name for due in changed.dues] == ["Impôt sur le revenu", "Sport"]
    assert edit_ledger.remove_due(changed, "tax").dues == (gym,)


def test_a_direct_debit_is_hidden_once() -> None:
    once = edit_ledger.hide_due(_LEDGER, "salle de sport")
    assert edit_ledger.hide_due(once, "salle de sport").hidden_dues == ("salle de sport",)
    both = edit_ledger.hide_due(once, "loyer")
    assert edit_ledger.show_due(both, "salle de sport").hidden_dues == ("loyer",)


_DUE = Due("d", "Impôt", date(2027, 9, 15), Repeat.ONCE, "EUR")


@pytest.mark.parametrize(
    "ask",
    [
        lambda: edit_ledger.choose_category(_LEDGER, "absent", Category.HEALTH, for_all=False),
        lambda: edit_ledger.choose_category(_LEDGER, "bread", Category.TO_SORT, for_all=False),
        lambda: edit_ledger.remove_operation(_LEDGER, "absent"),
        lambda: edit_ledger.set_budget(_LEDGER, Category.INCOME, "EUR", _D(1)),
        lambda: edit_ledger.set_budget(_LEDGER, Category.HEALTH, "", _D(1)),
        lambda: edit_ledger.set_budget(_LEDGER, Category.HEALTH, "EUR", _D(0)),
        lambda: edit_ledger.set_budget(_LEDGER, Category.HEALTH, "EUR", _D("-1")),
        lambda: edit_ledger.set_budget(_LEDGER, Category.HEALTH, "EUR", _D("NaN")),
        lambda: edit_ledger.set_budget(_LEDGER, Category.HEALTH, "EUR", _D("1e400")),
        lambda: edit_ledger.rename_account(_LEDGER, "main", " \n "),
        lambda: edit_ledger.rename_account(_LEDGER, "absent", "Nom"),
        lambda: edit_ledger.remove_account(_LEDGER, "absent"),
        lambda: edit_ledger.save_due(_LEDGER, replace(_DUE, name=" ")),
        lambda: edit_ledger.save_due(_LEDGER, replace(_DUE, currency="euro")),
        lambda: edit_ledger.save_due(_LEDGER, replace(_DUE, amount=_D(0))),
        lambda: edit_ledger.save_due(_LEDGER, _DUE, "absent"),
        lambda: edit_ledger.remove_due(_LEDGER, "absent"),
        lambda: edit_ledger.hide_due(_LEDGER, ""),
        lambda: edit_ledger.show_due(_LEDGER, "absent"),
    ],
)
def test_an_impossible_change_is_refused(ask: Callable[[], Ledger]) -> None:
    with pytest.raises(ValueError):
        ask()


# ─── Ranger un relevé ─────────────────────────────────────────────────────────

_COFFEE = found(date(2026, 12, 20), "CARTE CAFE DU COIN", "-2.50")
_PAY = found(date(2026, 12, 22), "VIR SALAIRE", "1500", reference="r1")
_PART = StatementPart("", "EUR", (_COFFEE, _PAY), BalanceCheck.RIGHT, None, _D("2747.90"))


def _keep(
    part: StatementPart, account: str = "", name: str = "Compte joint", currency: str = "EUR"
) -> PartChoice:
    kept = {rank: line.amount for rank, line in enumerate(part.operations) if line.amount}
    return PartChoice(account, name, currency, kept)


def test_a_new_account_is_created_with_its_balance() -> None:
    after = add_statement(Ledger(), statement(_PART), [_keep(_PART)])
    (account,) = after.accounts
    assert (account.name, account.currency) == ("Compte joint", "EUR")
    # Le relevé ne date pas son solde : il vaut le jour de la dernière opération.
    assert (account.balance, account.balance_day) == (_D("2747.90"), date(2026, 12, 22))
    assert [(line.label, line.amount, line.reference) for line in after.operations] == [
        ("CARTE CAFE DU COIN", _D("-2.50"), ""),
        ("VIR SALAIRE", _D("1500"), "r1"),
    ]
    assert {line.account for line in after.operations} == {account.key}
    assert len({line.key for line in after.operations}) == 2


def test_the_same_statement_twice_adds_nothing() -> None:
    once = add_statement(Ledger(), statement(_PART), [_keep(_PART)])
    key = once.accounts[0].key
    assert [match.known for match in compare(once, _PART, key)] == [Known.SAVED] * 2
    twice = add_statement(once, statement(_PART), [_keep(_PART, key)])
    assert twice == once


def test_what_the_person_leaves_out_does_not_come_back() -> None:
    once = add_statement(
        Ledger(), statement(_PART), [PartChoice("", "Compte", "EUR", {1: _D(1500)})]
    )
    key = once.accounts[0].key
    assert [match.known for match in compare(once, _PART, key)] == [Known.REFUSED, Known.SAVED]
    # Le même relevé, sans rien changer, ne retient rien de plus.
    again = add_statement(once, statement(_PART), [PartChoice(key, "", "EUR", {})])
    assert again == once
    # Gardée cette fois, elle n'est plus écartée.
    kept = add_statement(once, statement(_PART), [_keep(_PART, key)])
    assert ([line.amount for line in kept.operations], kept.refused) == (
        [_D(1500), _D("-2.50")],
        (),
    )


def test_a_line_left_out_of_the_bank_is_asked_once_in_a_statement() -> None:
    bank = replace(_PART, bank_ids=("compte-1",))
    once = add_part(Ledger(), bank, PartChoice("", "Compte", "EUR", {1: _D(1500)}))
    key = once.accounts[0].key

    def known(book: Ledger, part: StatementPart) -> list[Known]:
        return [match.known for match in compare(book, part, key)]

    assert known(once, bank) == [Known.REFUSED, Known.SAVED]
    assert known(once, _PART) == [Known.LEFT_OUT, Known.SAVED]
    # Écartée là aussi, elle ne se demande plus, ni pour l'un ni pour l'autre.
    both = add_statement(once, statement(_PART), [PartChoice(key, "", "EUR", {})])
    assert [line.is_from_bank for line in both.refused] == [True, False]
    assert known(both, bank) == known(both, _PART) == [Known.REFUSED, Known.SAVED]
    # Gardée, elle n'est plus écartée.
    kept = add_statement(once, statement(_PART), [_keep(_PART, key)])
    assert (len(kept.operations), kept.refused) == (2, ())


def test_an_erased_operation_does_not_come_back_with_the_next_statement() -> None:
    once = add_statement(Ledger(), statement(_PART), [_keep(_PART)])
    left = edit_ledger.remove_operation(once, once.operations[0].key)
    assert [match.known for match in compare(left, _PART, once.accounts[0].key)] == [
        Known.REFUSED,
        Known.SAVED,
    ]
    # Avec le compte part ce qui en était refusé.
    assert edit_ledger.remove_account(left, once.accounts[0].key).refused == ()


def test_a_line_that_cannot_be_saved_is_not_remembered_either() -> None:
    lines = (
        _COFFEE,
        found(None, "PEAGE", "-7", LineDoubt.NO_DAY),
        found(date(2026, 12, 7), "", None),
    )
    part = StatementPart("", "EUR", lines)
    after = add_statement(Ledger(), statement(part), [_keep(StatementPart("", "EUR", (_COFFEE,)))])
    assert (len(after.operations), after.refused) == (1, ())


def test_the_days_covered_by_each_statement_are_remembered() -> None:
    november = replace(_PART, first_day=date(2026, 11, 1), last_day=date(2026, 11, 30))
    december = replace(_PART, first_day=date(2026, 12, 1), last_day=date(2026, 12, 28))
    after = add_statement(_LEDGER, statement(december), [_keep(december, "main")])
    # Le solde de départ se déduit : 2747,90 + 2,50 − 1500.
    first = Period(date(2026, 12, 1), date(2026, 12, 28), _D("1250.40"), _D("2747.90"))
    assert after.accounts[0].known == (first,)
    after = add_statement(after, statement(november), [_keep(november, "main")])
    assert [(period.first, period.last) for period in after.accounts[0].known] == [
        (date(2026, 11, 1), date(2026, 12, 28))
    ]
    # Un relevé qui ne dit pas ses jours n'invente rien.
    assert add_statement(_LEDGER, statement(_PART), [_keep(_PART, "main")]).accounts[0].known == ()


def test_an_account_opened_with_its_first_statement_starts_from_zero() -> None:
    first, last = date(2026, 12, 1), date(2026, 12, 28)
    part = replace(_PART, closing=_D("1497.50"), first_day=first, last_day=last)
    after = add_statement(Ledger(), statement(part), [_keep(part)])
    # 1497,50 + 2,50 − 1500.
    assert after.accounts[0].known == (Period(first, last, _D(0), _D("1497.50")),)


def test_two_identical_coffees_stay_two() -> None:
    two = StatementPart("", "EUR", (_COFFEE, _COFFEE))
    once = add_statement(Ledger(), statement(two), [_keep(two)])
    assert len(once.operations) == 2
    three = StatementPart("", "EUR", (_COFFEE, _COFFEE, _COFFEE))
    again = add_statement(once, statement(three), [_keep(three, once.accounts[0].key)])
    assert len(again.operations) == 3


def test_an_old_statement_never_replaces_a_newer_balance() -> None:
    old = replace(_PART, closing=_D("10"), closing_day=date(2026, 11, 30))
    after = add_statement(_LEDGER, statement(old), [_keep(old, "main")])
    assert (after.accounts[0].balance, after.accounts[0].balance_day) == (
        MAIN.balance,
        MAIN.balance_day,
    )
    new = replace(_PART, closing=_D("10"), closing_day=date(2026, 12, 29))
    after = add_statement(_LEDGER, statement(new), [_keep(new, "main")])
    assert (after.accounts[0].balance, after.accounts[0].balance_day) == (
        _D("10"),
        date(2026, 12, 29),
    )


def test_only_the_sign_of_an_amount_can_be_corrected() -> None:
    unsure = StatementPart(
        "", "EUR", (found(date(2026, 12, 20), "CAFE", "2.50", LineDoubt.NO_SIGN),)
    )
    after = add_statement(
        Ledger(), statement(unsure), [PartChoice("", "Compte", "EUR", {0: _D("-2.50")})]
    )
    assert after.operations[0].amount == _D("-2.50")
    # Relu, le même relevé ne sait toujours pas le sens : ce n'est pas une nouvelle opération.
    key = after.accounts[0].key
    assert [match.known for match in compare(after, unsure, key)] == [Known.SAVED]
    with pytest.raises(ValueError):
        add_statement(
            Ledger(), statement(unsure), [PartChoice("", "Compte", "EUR", {0: _D("-2.51")})]
        )


@pytest.mark.parametrize("amount", ["-1234", "-1.234"])
def test_an_amount_read_in_two_ways_is_saved_as_the_person_chose(amount: str) -> None:
    rent = found(date(2026, 12, 20), "LOYER", "-1234", LineDoubt.TWO_READINGS)
    unsure = StatementPart("", "EUR", (replace(rent, other=_D("-1.234")),))
    kept = [PartChoice("", "Compte", "EUR", {0: _D(amount)})]
    after = add_statement(Ledger(), statement(unsure), kept)
    assert after.operations[0].amount == _D(amount)
    key = after.accounts[0].key
    assert [match.known for match in compare(after, unsure, key)] == [Known.SAVED]
    with pytest.raises(ValueError):
        add_statement(
            Ledger(), statement(unsure), [PartChoice("", "Compte", "EUR", {0: _D("-12.34")})]
        )


@pytest.mark.parametrize(
    ("kept", "opening"),
    [
        ({0: "-10", 1: "-1234"}, "1341.50"),
        ({0: "10", 1: "-1.234"}, "88.734"),
        # Une ligne laissée de côté : rien ne dit si la banque l'a comptée, ni comment.
        ({0: "-10"}, None),
        ({1: "-1234"}, None),
    ],
    ids=["elles sortent", "autres réponses", "un montant tu", "un sens tu"],
)
def test_the_opening_balance_follows_the_answers_of_the_person(
    kept: dict[int, str], opening: str | None
) -> None:
    first, last = date(2026, 12, 1), date(2026, 12, 28)
    rent = found(last, "LOYER", "-1234", LineDoubt.TWO_READINGS)
    lines = (
        found(first, "MARCHE", "10", LineDoubt.NO_SIGN),
        replace(rent, other=_D("-1.234")),
        # Pas voulue, mais bien lue : la banque l'a comptée.
        found(last, "CAFE", "-2.50"),
    )
    part = StatementPart("", "EUR", lines, closing=_D("95"), first_day=first, last_day=last)
    amounts = {rank: _D(amount) for rank, amount in kept.items()}
    choices = [PartChoice("main", "", "EUR", amounts)]
    (account, _savings) = add_statement(ledger(), statement(part), choices).accounts
    expected = None if opening is None else _D(opening)
    assert account.known == (Period(first, last, expected, _D("95")),)


def test_an_opening_balance_is_not_guessed_when_an_answer_changes_what_is_not_counted_yet() -> None:
    day = date(2026, 12, 28)
    line = found(day, "MARCHE", "10", LineDoubt.NO_SIGN)
    part = StatementPart(
        "", "EUR", (line,), closing=_D("95"), first_day=day, last_day=day, uncounted=_D("10")
    )
    for answer, opening in (("-10", None), ("10", _D("95"))):
        choices = [PartChoice("main", "", "EUR", {0: _D(answer)})]
        (account, _savings) = add_statement(ledger(), statement(part), choices).accounts
        assert account.known == (Period(day, day, opening, None),)


def test_a_line_still_to_come_does_not_hide_the_opening_balance() -> None:
    """Le solde ne la compte pas, que la personne la garde ou non."""
    day = date(2026, 12, 28)
    rent = found(date(2027, 1, 3), "LOYER", "-650", LineDoubt.LATER)
    part = StatementPart(
        "",
        "EUR",
        (found(day, "CAFE", "-2.50"), rent),
        closing=_D("95"),
        first_day=day,
        last_day=day,
        uncounted=_D("-650"),
    )
    for kept in ({0: _D("-2.50")}, {0: _D("-2.50"), 1: _D("-650")}):
        choices = [PartChoice("main", "", "EUR", kept)]
        (account, _savings) = add_statement(ledger(), statement(part), choices).accounts
        assert account.known == (Period(day, day, _D("97.50"), None),)


def test_a_currency_given_by_the_person_is_remembered() -> None:
    silent = replace(_PART, currency=None)
    after = add_statement(Ledger(), statement(silent), [_keep(silent, currency="CHF")])
    assert after.accounts[0].currency == "CHF"
    assert [layout.currency for layout in after.layouts] == ["CHF"]
    # Le relevé suivant remplace la disposition retenue, sans en ajouter une.
    again = add_statement(after, statement(_PART), [_keep(_PART)])
    assert [layout.currency for layout in again.layouts] == [""]


def test_an_account_with_nothing_to_keep_is_not_created() -> None:
    other = replace(_PART, name="Livret", currency="USD")
    choices = [_keep(_PART), PartChoice("", "Livret", "USD", {})]
    after = add_statement(Ledger(), statement(_PART, other), choices)
    assert [account.currency for account in after.accounts] == ["EUR"]


_HOLE = StatementPart("", "EUR", (found(None, "?", "3"), found(date(2026, 12, 1), "?", None)))


@pytest.mark.parametrize(
    ("part", "choice", "changes"),
    [
        (_PART, _keep(_PART, "absent"), {}),
        (_PART, _keep(_PART, name="  "), {}),
        (_PART, _keep(replace(_PART, currency="USD"), "main"), {"part_currency": "USD"}),
        (replace(_PART, currency=None), _keep(_PART, currency="euros"), {}),
        (_PART, PartChoice("", "Compte", "EUR", {2: _D(1)}), {}),
        (_PART, PartChoice("", "Compte", "EUR", {-1: _D(1500)}), {}),
        (_PART, PartChoice("", "Compte", "EUR", {0: _D("NaN")}), {}),
        (_HOLE, PartChoice("", "Compte", "EUR", {0: _D(3)}), {}),
        (_HOLE, PartChoice("", "Compte", "EUR", {1: _D(3)}), {}),
        (_PART, _keep(_PART), {"asks_day_order": True}),
        (_PART, _keep(_PART), {"asks_if_card": True}),
    ],
)
def test_a_choice_that_does_not_fit_is_refused(
    part: StatementPart, choice: PartChoice, changes: dict[str, object]
) -> None:
    if "part_currency" in changes:
        part, changes = replace(part, currency="USD"), {}
    with pytest.raises(ValueError):
        add_statement(_LEDGER, statement(part, **changes), [choice])


def test_two_cards_kept_in_one_account_may_have_paid_the_same_coffee() -> None:
    first, second = (replace(_PART, name=name) for name in ("Carte 1", "Carte 2"))
    read = statement(first, second, asks_if_card=True, is_card=False)
    choices = [_keep(first, "main"), _keep(second, "main")]
    after = add_statement(_LEDGER, read, choices)
    assert len(after.operations) == len(_LEDGER.operations) + 2 * len(_PART.operations)
    # Le même fichier une fois de plus n'ajoute rien.
    assert add_statement(after, read, choices).operations == after.operations


def test_every_account_of_the_statement_needs_an_answer() -> None:
    with pytest.raises(ValueError):
        add_statement(_LEDGER, statement(_PART, _PART), [_keep(_PART)])
    with pytest.raises(ValueError):
        add_statement(_LEDGER, statement(), [])


# ─── Le retirer ───────────────────────────────────────────────────────────────


def test_undoing_removes_only_what_the_statement_added() -> None:
    dated = replace(_PART, closing_day=date(2026, 12, 29), name="FR-1")
    after = add_statement(_LEDGER, statement(dated), [_keep(dated, "main")])
    added = frozenset(line.key for line in after.operations[len(_LEDGER.operations) :])
    changed = edit_ledger.rename_account(after, "main", "Perso")
    changed = edit_ledger.set_budget(changed, Category.HEALTH, "EUR", _D(20))
    left = remove_added(changed, _LEDGER, added)
    assert left.operations == _LEDGER.operations
    assert left.accounts == (replace(MAIN, name="Perso"), SAVINGS)
    assert len(left.budgets) == 1


def test_undoing_gives_back_what_was_refused_before_and_forgets_the_rest() -> None:
    dated = replace(_PART, first_day=date(2026, 12, 20), last_day=date(2026, 12, 22))
    coffee = operation(date(2026, 12, 20), "CARTE CAFE DU COIN", "-2.50", key="refused")
    before = replace(_LEDGER, refused=(coffee,))
    # Le café est repris, le salaire est écarté.
    choice = PartChoice("main", "", "EUR", {0: _D("-2.50")})
    after = add_statement(before, statement(dated), [choice])
    assert [line.label for line in after.refused] == ["VIR SALAIRE"]
    added = {line.key for line in (*after.operations, *after.refused)}
    added -= {line.key for line in (*before.operations, *before.refused)}
    left = remove_added(after, before, frozenset(added))
    assert left == before


def test_undoing_removes_the_account_it_created() -> None:
    after = add_statement(_LEDGER, statement(_PART), [_keep(_PART)])
    added = frozenset(line.key for line in after.operations[len(_LEDGER.operations) :])
    assert remove_added(after, _LEDGER, added).accounts == _LEDGER.accounts


def test_undoing_forgets_what_was_said_of_the_statement() -> None:
    """Une mauvaise réponse sur ses dates se corrige ainsi."""
    before = replace(_LEDGER, layouts=(Layout("autre banque", ()),))
    after = add_statement(before, statement(_PART), [_keep(_PART)])
    assert [layout.signature for layout in after.layouts] == ["autre banque", "date|montant"]
    added = frozenset(line.key for line in after.operations[len(before.operations) :])
    assert remove_added(after, before, added) == before


# ─── De quel compte vient-il ? ────────────────────────────────────────────────

_TWIN = Account("twin", "Autre compte courant", "EUR")


def _with(*accounts: Account) -> Ledger:
    return replace(_LEDGER, accounts=(*_LEDGER.accounts, *accounts))


def test_nothing_proves_where_a_first_statement_goes() -> None:
    assert find_account(Ledger(), _PART) == ""
    # Un seul compte n'est pas une preuve : c'est peut-être le relevé du livret.
    assert find_account(ledger(_BREAD), replace(_PART, closing=None)) == ""


def test_the_number_written_by_the_bank_is_a_proof() -> None:
    known = _with(replace(_TWIN, statement_name="N° 00087654321"))
    assert find_account(known, replace(_PART, name="N° 00087654321")) == "twin"
    dollars = replace(_PART, name="N° 00087654321", currency="USD")
    assert find_account(known, dollars) == ""


def test_known_operations_are_a_proof_unless_the_number_says_otherwise() -> None:
    lines = tuple(
        found(line.day, line.label, str(line.amount)) for line in (_BREAD, _RENT, _BREAD_AGAIN)
    )
    part = StatementPart("", "EUR", (*lines, _COFFEE))
    assert find_account(_LEDGER, part) == "main"
    # Une seule ligne connue sur trois jours communs : un même virement vers deux livrets.
    other = tuple(replace(line, label="AUTRE", amount=_D("-77")) for line in lines[1:])
    assert find_account(_LEDGER, StatementPart("", "EUR", (lines[0], *other))) == ""
    numbered = replace(_LEDGER, accounts=(replace(MAIN, statement_name="N° 00012345678"), SAVINGS))
    assert find_account(numbered, replace(part, name="N° 00087654321")) == ""


def test_a_balance_that_follows_to_the_cent_is_a_proof() -> None:
    later = (found(date(2026, 12, 28), "A", "-10"), found(date(2026, 12, 29), "B", "-0.40"))
    # Le dernier solde connu du compte courant est 1 250,40 € le 28 décembre.
    part = StatementPart("", "EUR", later, BalanceCheck.RIGHT, None, _D("1240.00"))
    assert find_account(_LEDGER, part) == "main"
    assert find_account(_LEDGER, replace(part, closing=_D("1240.01"))) == ""
    assert find_account(_LEDGER, replace(part, check=BalanceCheck.WRONG)) == ""
    twin = replace(_TWIN, balance=MAIN.balance, balance_day=MAIN.balance_day)
    assert find_account(_with(twin), part) == ""


def test_what_the_balance_does_not_count_yet_changes_nothing_to_the_proof() -> None:
    lines = (found(date(2026, 12, 29), "A", "-10"), found(date(2026, 12, 29), "B", "-0.40"))
    # 1 250,40 € moins A font 1 240,40 € : la banque n'a pas encore compté B.
    part = StatementPart("", "EUR", lines, BalanceCheck.RIGHT, None, _D("1240.40"))
    assert find_account(_LEDGER, part) == ""
    part = replace(part, uncounted=_D("-0.40"), closing_day=lines[0].day)
    assert find_account(_LEDGER, part) == "main"
    known = replace(part, first_day=lines[0].day, last_day=lines[0].day)
    (period,) = add_statement(Ledger(), statement(known), [_keep(known)]).accounts[0].known
    # Son solde d'arrivée n'est pas celui du dernier jour : il ne prouverait rien de la suite.
    assert (period.opening, period.closing) == (_D("1250.40"), None)


def test_a_balance_of_zero_proves_nothing() -> None:
    empty = replace(_LEDGER, accounts=(replace(MAIN, balance=_D(0)), SAVINGS))
    part = StatementPart(
        "", "EUR", (found(date(2026, 12, 29), "A", "5"),), BalanceCheck.RIGHT, None, _D(5)
    )
    assert find_account(empty, part) == ""
