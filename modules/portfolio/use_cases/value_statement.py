"""Rapproche un cours et des comptes : capitalisation, valeur d'entreprise, bénéfice par action.

Trois erreurs classiques sont écartées : un cours d'avant la publication des comptes, un nombre
d'actions écrit en milliers, et un titre qui ne vaut pas une action. Dans le doute, il n'y a pas de
résultat.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal

from modules.portfolio.entities.company_accounts import SHARES, Figure, Filing, Origin
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.daily_price import PriceKind
from modules.portfolio.entities.quote import ExchangeRate, Quote
from modules.portfolio.entities.statement import (
    MARKET_MEASURES,
    Amount,
    Caveat,
    Found,
    Gap,
    Measure,
    Reason,
    Statement,
    StatementHistory,
    StatementKind,
)
from modules.portfolio.use_cases.derive_amounts import (
    combine,
    find_amount,
    first_gap,
    with_caveats,
)

# Couvre un week-end prolongé.
_FRESH_PRICE_DAYS = 7
# Un exercice, plus le temps de publier le suivant.
_FRESH_ACCOUNTS_DAYS = 456
# Des actions créées dans l'année écartent deux comptages ; une erreur d'unité les sépare de mille.
_SAME_COUNT_FACTOR = Decimal("2.5")
# En dessous, l'arrondi au centime du bénéfice par action fausse la division.
_SMALLEST_EPS_TO_COMPARE = Decimal("0.02")
_SMALLEST_EPS_TO_DIVIDE_BY = Decimal("0.5")
_ROUNDING = Decimal("0.005")
# Au-delà, la moyenne d'un exercice s'écarte de plus d'un cinquième du nombre du dernier jour dans
# une société sur trois : entrée en bourse, grosse augmentation de capital, fusion.
_STEADY_COUNT_FACTOR = Decimal("1.25")
# Des sociétés écrivent tous leurs nombres d'actions en milliers ou en millions : ils se confirment
# alors à tort. Le bénéfice par action, lui, montre l'erreur, et la prouve s'il tombe juste.
_UNIT_ERRORS = (Decimal(1000), Decimal(1_000_000))
_SAME_UNIT_FACTOR = Decimal("1.25")
# Sans bénéfice par action, un écart pareil avec le bilan trahit la même erreur.
_LEAST_PRICE_TO_BOOK = Decimal("0.05")
_GREATEST_PRICE_TO_ASSETS = Decimal(1000)


def choose_statement(history: StatementHistory, day: date) -> Statement | None:
    """Douze mois les plus récents dont les comptes étaient déjà publiés ce jour-là.

    Args:
        history: Relevés de la société.
        day: Jour du cours à rapprocher, ou jour du calcul.
    """
    known = [
        statement
        for statement in (*history.years, *history.trailing_years)
        if statement.filing.published <= day
    ]
    # À date égale, l'exercice : ses comptes sont audités et donnent un bénéfice par action.
    return max(known, key=lambda s: (s.end, s.kind is StatementKind.YEAR), default=None)


def value_statement(
    statement: Statement,
    quote: Quote,
    today: date,
    rate: ExchangeRate | None = None,
    others: Iterable[Statement] = (),
) -> Statement:
    """Ajoute à un relevé les montants qui dépendent d'un cours.

    Args:
        statement: Douze mois de comptes.
        quote: Cours d'un titre de la société.
        today: Jour du calcul.
        rate: Taux pour ramener le cours à la devise des comptes, si elle est différente.
        others: Autres relevés de la société, pour confirmer son nombre d'actions.

    Returns:
        Le même relevé. Chaque montant de marché y est présent, ou dit pourquoi il manque.
    """
    if quote.day < statement.filing.published:
        return _without(statement, Reason.PRICE_BEFORE_ACCOUNTS)
    if not quote.one_share:
        return _without(statement, Reason.UNKNOWN_SHARE_RATIO)
    split = _split_since(statement.filing.published, quote)
    if isinstance(split, Gap):
        return _without(statement, split.reason)
    price = _price(statement, quote, today, rate)
    witnesses = [other for other in others if _is_witness(other, statement, quote)]
    shares = _times(_share_count(statement, witnesses), split)
    market_cap = _product(Measure.MARKET_CAP, price, shares, statement.currency)
    if _is_out_of_scale(market_cap, statement):
        shares = market_cap = Gap(Reason.UNCONFIRMED_SHARE_COUNT, (Figure.SHARES_OUTSTANDING,))
    claims = _other_claims(statement)
    debt = find_amount(statement, Measure.NET_DEBT_WITH_LEASES)
    found: dict[Measure, Found] = {
        Measure.PRICE: price,
        Measure.SHARE_COUNT: shares,
        Measure.MARKET_CAP: market_cap,
        Measure.OTHER_CLAIMS: claims,
        Measure.ENTERPRISE_VALUE: combine(Measure.ENTERPRISE_VALUE, [market_cap, debt, claims]),
        Measure.EARNINGS_PER_SHARE: _earnings_per_share(statement, price, shares, split),
        Measure.DIVIDENDS_PER_SHARE: _dividends_per_share(statement, price, shares, split),
    }
    return replace(statement, market=found)


def _without(statement: Statement, reason: Reason) -> Statement:
    return replace(statement, market={m: Gap(reason, (Measure.PRICE,)) for m in MARKET_MEASURES})


def _split_since(published: date, quote: Quote) -> Amount | Gap | None:
    """Actions d'aujourd'hui pour une action des comptes, `None` si rien n'a changé.

    Les comptes sont déjà corrigés des divisions faites avant leur publication.
    """
    ratio, evidence, first_day = Decimal(1), [], None
    for jump in sorted(_since(published, quote), key=lambda jump: jump.first_new_day):
        clear = published <= jump.last_old_day and jump.first_new_day <= quote.day
        if jump.verdict is Verdict.UNKNOWN or not clear:
            return Gap(Reason.UNEXPLAINED_PRICE_JUMP)
        ratio *= Decimal(repr(jump.ratio))
        evidence.append(jump.evidence)
        first_day = jump.first_new_day
    if first_day is None:
        return None
    origin = Origin(Verdict.SPLIT)
    filing = Filing(first_day, "+".join(evidence))
    return Amount(Measure.SPLIT_RATIO, ratio, "", None, first_day, origin, filing)


def _since(published: date, quote: Quote) -> Iterable[PriceJump]:
    """Sauts qui comptent entre la publication des comptes et le cours."""
    return (
        jump
        for jump in quote.jumps or ()
        if jump.verdict is not Verdict.MARKET_MOVE
        and published < jump.first_new_day
        and jump.last_old_day < quote.day
    )


def _price(statement: Statement, quote: Quote, today: date, rate: ExchangeRate | None) -> Found:
    signs = {
        Caveat.REFERENCE_PRICE: quote.kind is PriceKind.SEC_REFERENCE,
        Caveat.OLD_PRICE: (today - quote.day).days > _FRESH_PRICE_DAYS,
        Caveat.OLD_ACCOUNTS: (quote.day - statement.end).days > _FRESH_ACCOUNTS_DAYS,
        Caveat.SPLITS_NOT_CHECKED: quote.jumps is None,
    }
    price = Amount(
        Measure.PRICE,
        quote.price,
        f"{quote.currency}/{SHARES}",
        None,
        quote.day,
        Origin(quote.kind),
        Filing(quote.day, quote.source),
        caveats=frozenset(caveat for caveat, present in signs.items() if present),
    )
    if quote.currency == statement.currency:
        return price
    if (
        rate is None
        or (rate.base, rate.target) != (quote.currency, statement.currency)
        # Un taux d'après le cours n'était pas encore connu ce jour-là.
        or not 0 <= (quote.day - rate.day).days <= _FRESH_PRICE_DAYS
    ):
        return Gap(Reason.NO_EXCHANGE_RATE, (Measure.EXCHANGE_RATE,))
    change = Amount(
        Measure.EXCHANGE_RATE,
        rate.rate,
        f"{rate.target}/{rate.base}",
        None,
        rate.day,
        Origin("exchange_rate"),
        Filing(rate.day, rate.source),
    )
    return _product(Measure.PRICE, price, change, f"{statement.currency}/{SHARES}")


def _product(quantity: Measure, first: Found, second: Found, unit: str) -> Found:
    if isinstance(first, Gap) or isinstance(second, Gap):
        return first_gap([first, second]) or Gap(Reason.MISSING_FIGURE)
    return Amount(
        quantity,
        first.value * second.value,
        unit,
        None,
        max(first.end, second.end),
        formula="{0} * {1}",
        parts=(first, second),
        caveats=first.caveats | second.caveats,
    )


def _quotient(quantity: Measure, top: Amount, bottom: Amount, unit: str) -> Amount:
    return Amount(
        quantity,
        top.value / bottom.value,
        unit,
        top.start,
        top.end,
        formula="{0} / {1}",
        parts=(top, bottom),
        caveats=top.caveats | bottom.caveats,
    )


def _times(count: Found, split: Amount | None) -> Found:
    if split is None or isinstance(count, Gap):
        return count
    return _product(Measure.SHARE_COUNT, count, split, SHARES)


def _is_witness(other: Statement, statement: Statement, quote: Quote) -> bool:
    """Vrai pour un relevé déjà publié et assez récent pour confirmer un nombre d'actions."""
    age = (statement.end - other.end).days
    return (
        other is not statement
        and other.filing.published <= quote.day
        and 0 <= age <= _FRESH_ACCOUNTS_DAYS
    )


def _share_count(statement: Statement, witnesses: Iterable[Statement]) -> Found:
    """Nombre d'actions, seulement si un autre chiffre des comptes le confirme.

    Des sociétés l'écrivent en milliers, d'autres n'étiquettent qu'une de leurs sortes d'actions.
    """
    earlier = sorted(witnesses, key=lambda witness: witness.end, reverse=True)
    guesses = [_implied_count(accounts) for accounts in (statement, *earlier)]
    implied = [guess for guess in guesses if guess is not None]
    closing = _in_units(find_amount(statement, Figure.SHARES_OUTSTANDING), implied)
    average = _in_units(find_amount(statement, Figure.DILUTED_SHARES), implied)
    before = [
        find_amount(accounts, figure)
        for accounts in earlier
        for figure in (Figure.SHARES_OUTSTANDING, Figure.DILUTED_SHARES)
    ]
    if isinstance(closing, Amount) and _is_confirmed(closing, average, *implied, *before):
        return closing
    unconfirmed = Gap(Reason.UNCONFIRMED_SHARE_COUNT, (Figure.SHARES_OUTSTANDING,))
    if _has_moved(statement, earlier):
        return unconfirmed
    if isinstance(average, Amount) and _is_confirmed(average, *implied, *before):
        return with_caveats(average, Caveat.AVERAGE_SHARES)
    if isinstance(closing, Amount) or isinstance(average, Amount):
        return unconfirmed
    if implied and abs(implied[0].parts[1].value) >= _SMALLEST_EPS_TO_DIVIDE_BY:
        return with_caveats(implied[0], Caveat.SHARES_FROM_EPS)
    return Gap(Reason.MISSING_FIGURE, (Figure.SHARES_OUTSTANDING,))


def _has_moved(statement: Statement, earlier: Iterable[Statement]) -> bool:
    """Vrai si la moyenne de l'exercice ne dit rien du nombre d'actions du dernier jour.

    Sur douze derniers mois, la moyenne est celle du seul dernier trimestre : elle est assez proche.
    """
    if statement.kind is not StatementKind.YEAR:
        return False
    before = next((each for each in earlier if each.kind is StatementKind.YEAR), None)
    if before is None:
        return False
    recent, old = _average_count(statement), _average_count(before)
    return (
        recent is not None
        and old is not None
        and not _agree_within(_STEADY_COUNT_FACTOR, recent.value, old.value)
    )


def _average_count(statement: Statement) -> Amount | None:
    published = find_amount(statement, Figure.DILUTED_SHARES)
    return published if isinstance(published, Amount) else _implied_count(statement)


def _implied_count(statement: Statement) -> Amount | None:
    """Bénéfice divisé par bénéfice par action, si l'arrondi de ce dernier le permet."""
    income = find_amount(statement, Measure.COMMON_INCOME)
    per_share = find_amount(statement, Figure.EPS_DILUTED)
    if isinstance(income, Gap) or isinstance(per_share, Gap):
        return None
    if abs(per_share.value) < _SMALLEST_EPS_TO_COMPARE or income.value / per_share.value <= 0:
        return None
    return _quotient(Measure.SHARE_COUNT, income, per_share, SHARES)


def _in_units(count: Found, implied: Sequence[Amount]) -> Found:
    """Le même nombre d'actions, converti si le bénéfice par action prouve une erreur d'unité."""
    if isinstance(count, Gap) or not implied or _is_confirmed(count, *implied):
        return count
    for size in _UNIT_ERRORS:
        if _agree_within(_SAME_UNIT_FACTOR, count.value * size, implied[0].value):
            return Amount(
                Measure.SHARE_COUNT,
                count.value * size,
                SHARES,
                None,
                count.end,
                formula=f"{{0}} * {size}",
                parts=(count,),
                caveats=count.caveats | {Caveat.SHARES_IN_THOUSANDS},
            )
    return count


def _is_out_of_scale(market_cap: Found, statement: Statement) -> bool:
    """Vrai si la valeur en bourse est sans rapport avec le bilan."""
    if isinstance(market_cap, Gap):
        return False
    equity = find_amount(statement, Measure.COMMON_EQUITY)
    assets = find_amount(statement, Figure.ASSETS)
    if isinstance(equity, Amount) and equity.value > 0:
        price_to_book = market_cap.value / equity.value
        if price_to_book < _LEAST_PRICE_TO_BOOK:
            return True
        # Le nombre écrit convenait déjà : c'est le bénéfice qui a une erreur d'unité.
        corrected = Caveat.SHARES_IN_THOUSANDS in market_cap.caveats
        if corrected and price_to_book / min(_UNIT_ERRORS) >= _LEAST_PRICE_TO_BOOK:
            return True
    return (
        isinstance(assets, Amount)
        and market_cap.value > assets.value * _GREATEST_PRICE_TO_ASSETS
        and assets.value > 0
    )


def _is_confirmed(count: Amount, *others: Found) -> bool:
    return any(isinstance(other, Amount) and _agree(count, other) for other in others)


def _agree(first: Amount, second: Amount) -> bool:
    return _agree_within(_SAME_COUNT_FACTOR, first.value, second.value)


def _agree_within(factor: Decimal, first: Decimal, second: Decimal) -> bool:
    # Deux zéros ne se confirment pas : une société cotée a des actions.
    low, high = sorted((abs(first), abs(second)))
    return 0 < low and high <= low * factor


def _other_claims(statement: Statement) -> Found:
    """Part de la société qui n'est ni aux prêteurs, ni aux actions ordinaires du groupe.

    Minoritaires et actions remboursables se déduisent d'une égalité comptable : ce qui reste de
    l'actif une fois ôtées les dettes et la part du groupe.
    """
    group = find_amount(statement, Figure.EQUITY_GROUP)
    whole = find_amount(statement, Figure.EQUITY)
    preferred = find_amount(statement, Figure.PREFERRED_EQUITY)
    assets = find_amount(statement, Figure.ASSETS)
    liabilities = find_amount(statement, Figure.LIABILITIES)
    if isinstance(group, Amount):
        others = combine(Measure.OTHER_CLAIMS, [assets], [liabilities, group])
        if isinstance(others, Gap):
            others = combine(Measure.OTHER_CLAIMS, [whole], [group])
        if isinstance(others, Gap):
            # Rien ne montre de minoritaires : la part du groupe s'annule, il ne reste rien.
            others = combine(Measure.OTHER_CLAIMS, [group], [group], Caveat.NO_MINORITY_SHOWN)
    else:
        others = combine(Measure.OTHER_CLAIMS, [whole], [whole], Caveat.NO_MINORITY_SHOWN)
    if isinstance(others, Gap):
        return others
    size = assets.value if isinstance(assets, Amount) else abs(others.value)
    if others.value < -_ROUNDING * size:
        return Gap(Reason.PARTS_ABOVE_TOTAL, (Figure.LIABILITIES, Figure.EQUITY_GROUP))
    if isinstance(preferred, Amount) and preferred.value:
        return combine(Measure.OTHER_CLAIMS, [others, preferred])
    return others


def _earnings_per_share(
    statement: Statement, price: Found, shares: Found, split: Amount | None
) -> Found:
    """Bénéfice dilué par action publié, sinon bénéfice divisé par le nombre d'actions."""
    income = find_amount(statement, Measure.COMMON_INCOME)
    counted = _shared_out(Measure.EARNINGS_PER_SHARE, income, shares, statement.currency)
    published = find_amount(statement, Figure.EPS_DILUTED)
    if isinstance(published, Amount):
        return _checked(Measure.EARNINGS_PER_SHARE, published, split, price, counted)
    if isinstance(counted, Gap) or Caveat.AVERAGE_SHARES in counted.caveats:
        return counted
    return with_caveats(counted, Caveat.NOT_DILUTED)


def _dividends_per_share(
    statement: Statement, price: Found, shares: Found, split: Amount | None
) -> Found:
    """Dividende par action publié, sinon argent versé divisé par le nombre d'actions."""
    paid = find_amount(statement, Figure.DIVIDENDS_PAID)
    counted = _shared_out(Measure.DIVIDENDS_PER_SHARE, paid, shares, statement.currency)
    published = find_amount(statement, Figure.DIVIDEND_PER_SHARE)
    if isinstance(published, Amount):
        return _checked(Measure.DIVIDENDS_PER_SHARE, published, split, price, counted)
    if isinstance(counted, Gap):
        return counted
    return with_caveats(counted, Caveat.DIVIDENDS_FROM_CASH)


def _shared_out(quantity: Measure, total: Found, shares: Found, currency: str) -> Found:
    if isinstance(total, Gap) or isinstance(shares, Gap):
        return first_gap([total, shares]) or Gap(Reason.MISSING_FIGURE)
    return _quotient(quantity, total, shares, f"{currency}/{SHARES}")


def _checked(
    quantity: Measure, published: Amount, split: Amount | None, price: Found, counted: Found
) -> Found:
    """Montant par action publié, refusé s'il dépasse le cours sans que rien ne le confirme.

    Des sociétés l'écrivent mille fois trop grand.
    """
    if split is None:
        found = replace(published, quantity=quantity, formula="{0}", parts=(published,))
    else:
        found = _quotient(quantity, published, split, published.unit)
    # Deux zéros se confirment : ni dividende annoncé, ni argent versé.
    if isinstance(counted, Amount) and (found.value == counted.value or _agree(found, counted)):
        return found
    if isinstance(price, Amount) and abs(found.value) > price.value:
        return Gap(Reason.UNCONFIRMED_PER_SHARE, (published.quantity,))
    return with_caveats(found, Caveat.PER_SHARE_NOT_CONFIRMED)
