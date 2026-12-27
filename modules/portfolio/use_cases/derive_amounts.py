"""Montants que les rapports ne donnent pas tels quels : EBITDA, dette totale, trésorerie libre…

Chaque règle dit d'où vient son résultat. Une composante absente n'est jamais prise pour zéro en
silence : soit le montant n'existe pas, soit une réserve la nomme.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal

from modules.portfolio.entities.accounting_standard import (
    IFRS,
    WHOLE_COST_OF_SALES,
    WHOLE_INVESTMENTS,
)
from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.metric import Average
from modules.portfolio.entities.statement import (
    MARKET_MEASURES,
    Amount,
    Caveat,
    Found,
    Gap,
    Measure,
    Quantity,
    Reason,
    Statement,
)

# Moyenne entre l'ouverture et la clôture.
AVERAGE = "({0} + {1}) / 2"
# Un total et la somme de ses morceaux, arrondis chacun de leur côté.
_ROUNDING = Decimal("0.005")
# Personne n'emprunte durablement à plus de 20 % : la dette publiée est sans doute incomplète.
_HIGHEST_INTEREST_RATE = Decimal("0.20")
_DAYS_IN_A_YEAR = 365
# En dessous, l'écart vient de quelques actions de salariés, pas d'actions préférentielles.
_SMALL_SHARE_OF_INCOME = Decimal("0.01")
# Une action préférentielle qui rapporterait plus par an n'est montrée qu'à sa valeur nominale.
_HIGHEST_PREFERRED_RATE = Decimal("0.25")
# En dessous, des actions détenues ne changent rien à l'argent disponible.
_SMALL_SHARE_OF_FUNDS = Decimal("0.05")


def find_amount(statement: Statement, wanted: Quantity | Average) -> Found:
    """Cherche un montant dans un relevé, en le calculant s'il le faut.

    Args:
        statement: Relevé d'une période.
        wanted: Chiffre publié, montant calculé, ou moyenne de bilan sur la période.

    Returns:
        Le montant avec sa preuve, ou la raison de son absence.
    """
    if isinstance(wanted, Average):
        return _average(statement, wanted.quantity)
    if wanted in MARKET_MEASURES:
        return statement.market.get(Measure(wanted), Gap(Reason.NO_PRICE, (Measure.PRICE,)))
    rule = _RULES.get(wanted)
    return rule(statement) if rule else _published(statement, wanted)


def with_caveats(amount: Amount, *caveats: Caveat) -> Amount:
    """Le même montant, avec des réserves de plus."""
    return replace(amount, caveats=amount.caveats.union(caveats))


def combine(
    quantity: Quantity, plus: Sequence[Found], minus: Sequence[Found] = (), *caveats: Caveat
) -> Found:
    """Additionne des montants et en retire d'autres.

    Args:
        quantity: Ce que mesure le résultat.
        plus: Montants à additionner.
        minus: Montants à retirer.
        caveats: Réserves propres à ce calcul.

    Returns:
        Le résultat, ou la raison pour laquelle il manque un morceau.
    """
    found = (*plus, *minus)
    if gap := first_gap(found):
        return gap
    parts = tuple(item for item in found if isinstance(item, Amount))
    if len({part.unit for part in parts}) > 1:
        return Gap(Reason.MIXED_UNITS, tuple(part.quantity for part in parts))
    signs = [1] * len(plus) + [-1] * len(minus)
    text = " ".join(f"{'+' if sign > 0 else '-'} {{{i}}}" for i, sign in enumerate(signs))
    return Amount(
        quantity,
        sum((sign * part.value for sign, part in zip(signs, parts, strict=True)), Decimal(0)),
        parts[0].unit,
        min((part.start for part in parts if part.start), default=None),
        max(part.end for part in parts),
        formula=text.removeprefix("+ "),
        parts=parts,
        caveats=frozenset(caveats).union(*(part.caveats for part in parts)),
    )


def first_gap(found: Sequence[Found]) -> Gap | None:
    """Ce qui manque parmi ces montants, réuni en une seule réponse, ou `None`."""
    gaps = [item for item in found if isinstance(item, Gap)]
    if not gaps:
        return None
    missing = dict.fromkeys(quantity for gap in gaps for quantity in gap.missing)
    return Gap(gaps[0].reason, tuple(missing))


def _published(statement: Statement, quantity: Quantity) -> Found:
    if isinstance(quantity, Figure):
        if quantity in statement.amounts:
            return statement.amounts[quantity]
        if quantity in statement.rejected:
            return Gap(Reason.REJECTED_FIGURE, (quantity,))
    return Gap(Reason.MISSING_FIGURE, (quantity,))


def _average(statement: Statement, quantity: Quantity) -> Found:
    closing = find_amount(statement, quantity)
    if isinstance(closing, Gap):
        return closing
    opening = find_amount(statement.opening, quantity) if statement.opening else None
    if not isinstance(opening, Amount) or opening.unit != closing.unit:
        return with_caveats(closing, Caveat.CLOSING_ONLY)
    changed = {Caveat.OTHER_TAG} if tags_of(opening) != tags_of(closing) else set()
    return Amount(
        quantity,
        (opening.value + closing.value) / 2,
        closing.unit,
        opening.end,
        closing.end,
        formula=AVERAGE,
        parts=(opening, closing),
        caveats=opening.caveats | closing.caveats | changed,
    )


def contents(amount: Amount) -> frozenset[Quantity]:
    """Chiffres publiés dont un montant est fait."""
    return frozenset(source.quantity for source in amount.sources())


def tags_of(amount: Amount) -> frozenset[str]:
    """Étiquettes de ces chiffres. Deux étiquettes différentes ne mesurent pas la même chose."""
    return frozenset(source.origin.tag for source in amount.sources() if source.origin)


def _gross_profit(statement: Statement) -> Found:
    published = _published(statement, Figure.GROSS_PROFIT)
    if isinstance(published, Amount) or published.reason is Reason.REJECTED_FIGURE:
        return published
    cost = _published(statement, Figure.COST_OF_REVENUE)
    if isinstance(cost, Gap) or not tags_of(cost) <= set(WHOLE_COST_OF_SALES):
        return published
    revenue = _published(statement, Figure.REVENUE)
    return combine(Figure.GROSS_PROFIT, [revenue], [cost], Caveat.GROSS_FROM_COST)


def _ebitda(statement: Statement) -> Found:
    ebitda = combine(
        Measure.EBITDA,
        [
            _published(statement, Figure.OPERATING_PROFIT),
            _published(statement, Figure.DEPRECIATION_AMORTIZATION),
        ],
    )
    revenue = _published(statement, Figure.REVENUE)
    if isinstance(ebitda, Amount) and isinstance(revenue, Amount) and ebitda.value > revenue.value:
        return with_caveats(ebitda, Caveat.PROFIT_ABOVE_SALES)
    return ebitda


def _common_income(statement: Statement) -> Found:
    """Bénéfice qui revient aux actions ordinaires du groupe."""
    common = _published(statement, Figure.NET_INCOME_COMMON)
    group = _published(statement, Figure.NET_INCOME_GROUP)
    whole = _published(statement, Figure.NET_INCOME)
    preferred = _published(statement, Figure.PREFERRED_EQUITY)
    if isinstance(common, Amount):
        found = common
    elif isinstance(group, Amount):
        has_preferred = isinstance(preferred, Amount) and preferred.value > 0
        found = with_caveats(group, *[Caveat.PREFERRED_DIVIDENDS_UNKNOWN] * has_preferred)
    elif isinstance(whole, Amount) and group.reason is Reason.MISSING_FIGURE:
        found = with_caveats(whole, Caveat.NO_MINORITY_SHOWN)
    else:
        return group
    return _renamed(_with_discontinued(statement, found), Measure.COMMON_INCOME)


def _total_income(statement: Statement) -> Found:
    """Bénéfice du groupe entier, part des minoritaires comprise, comme l'actif."""
    whole = _published(statement, Figure.NET_INCOME)
    if isinstance(whole, Amount):
        return _renamed(_with_discontinued(statement, whole), Measure.TOTAL_INCOME)
    group = _published(statement, Figure.NET_INCOME_GROUP)
    if isinstance(group, Gap) or whole.reason is Reason.REJECTED_FIGURE:
        return whole
    found = with_caveats(group, *[Caveat.MINORITY_LEFT_OUT] * _has_minorities(statement))
    return _renamed(_with_discontinued(statement, found), Measure.TOTAL_INCOME)


def _has_minorities(statement: Statement) -> bool:
    whole = _published(statement, Figure.EQUITY)
    group = _published(statement, Figure.EQUITY_GROUP)
    return isinstance(whole, Amount) and isinstance(group, Amount) and whole.value != group.value


def _with_discontinued(statement: Statement, income: Amount) -> Amount:
    sold = _published(statement, Figure.DISCONTINUED_INCOME)
    if isinstance(sold, Amount) and sold.value:
        return with_caveats(income, Caveat.DISCONTINUED_INCLUDED)
    return income


def _renamed(amount: Amount, quantity: Quantity) -> Amount:
    """Le même montant sous son nom de calcul, avec le chiffre publié comme preuve."""
    return Amount(
        quantity,
        amount.value,
        amount.unit,
        amount.start,
        amount.end,
        formula="{0}",
        parts=(amount,),
        caveats=amount.caveats,
    )


def _total_equity(statement: Statement) -> Found:
    whole = _published(statement, Figure.EQUITY)
    if isinstance(whole, Amount):
        return _renamed(whole, Measure.TOTAL_EQUITY)
    group = _published(statement, Figure.EQUITY_GROUP)
    # Une société américaine n'étiquette le total que si elle a des minoritaires.
    if isinstance(group, Amount) and whole.reason is Reason.MISSING_FIGURE:
        return _renamed(group, Measure.TOTAL_EQUITY)
    return whole


def _common_equity(statement: Statement) -> Found:
    """Capitaux propres des actions ordinaires du groupe."""
    group = _published(statement, Figure.EQUITY_GROUP)
    if isinstance(group, Gap):
        whole = _published(statement, Figure.EQUITY)
        if isinstance(whole, Gap) or group.reason is Reason.REJECTED_FIGURE:
            return group
        return _renamed(with_caveats(whole, Caveat.NO_MINORITY_SHOWN), Measure.COMMON_EQUITY)
    if _has_hidden_preferred(statement):
        group = with_caveats(group, Caveat.PREFERRED_NOT_SHOWN)
    preferred = _published(statement, Figure.PREFERRED_EQUITY)
    if isinstance(preferred, Amount) and preferred.value > 0:
        return combine(Measure.COMMON_EQUITY, [group], [preferred])
    return _renamed(group, Measure.COMMON_EQUITY)


def _has_hidden_preferred(statement: Statement) -> bool:
    """Vrai si du bénéfice va à des actions préférentielles que le bilan publié ne montre pas.

    Des sociétés n'étiquettent rien, d'autres seulement leur valeur nominale, presque nulle.
    """
    common = _published(statement, Figure.NET_INCOME_COMMON)
    group = _published(statement, Figure.NET_INCOME_GROUP)
    if isinstance(common, Gap) or isinstance(group, Gap):
        return False
    served_first = group.value - common.value
    preferred = _published(statement, Figure.PREFERRED_EQUITY)
    shown = preferred.value if isinstance(preferred, Amount) else Decimal(0)
    return (
        served_first > abs(group.value) * _SMALL_SHARE_OF_INCOME
        and served_first > shown * _HIGHEST_PREFERRED_RATE
    )


def _after_tax_operating_profit(statement: Statement) -> Found:
    operating = _published(statement, Figure.OPERATING_PROFIT)
    if isinstance(operating, Gap):
        return operating
    if operating.value <= 0:
        return _renamed(operating, Measure.AFTER_TAX_OPERATING_PROFIT)
    tax = _published(statement, Figure.INCOME_TAX)
    pretax = _published(statement, Figure.PRETAX_INCOME)
    if isinstance(tax, Gap):
        return tax
    if isinstance(pretax, Gap):
        return pretax
    if pretax.value <= 0 or not 0 <= tax.value / pretax.value <= 1:
        return Gap(Reason.TAX_RATE_UNUSABLE, (Figure.INCOME_TAX, Figure.PRETAX_INCOME))
    return Amount(
        Measure.AFTER_TAX_OPERATING_PROFIT,
        operating.value * (1 - tax.value / pretax.value),
        operating.unit,
        operating.start,
        operating.end,
        formula="{0} * (1 - {1} / {2})",
        parts=(operating, tax, pretax),
        caveats=operating.caveats | tax.caveats | pretax.caveats,
    )


def _total_debt(statement: Statement) -> Found:
    """Emprunts à court et long terme. Ni fournisseurs, ni provisions."""
    found = _debt_from_tags(statement)
    if isinstance(found, Gap):
        return found
    parts = [_published(statement, figure) for figure in _PARTS_OF_DEBT]
    largest = max((part.value for part in parts if isinstance(part, Amount)), default=Decimal(0))
    if largest > found.value * (1 + _ROUNDING):
        return Gap(Reason.PARTS_ABOVE_TOTAL, tuple(s.quantity for s in found.sources()))
    interest = _published(statement, Figure.INTEREST_EXPENSE)
    if isinstance(interest, Amount):
        yearly = interest.value * _DAYS_IN_A_YEAR / statement.days
        if yearly > found.value * _HIGHEST_INTEREST_RATE:
            return with_caveats(found, Caveat.DEBT_LOOKS_INCOMPLETE)
    return found


_PARTS_OF_DEBT = (
    Figure.LONG_TERM_DEBT,
    Figure.NONCURRENT_DEBT,
    Figure.CURRENT_DEBT,
    Figure.CURRENT_PORTION_OF_DEBT,
    Figure.SHORT_TERM_DEBT,
)


def _debt_from_tags(statement: Statement) -> Found:
    """Chaque société choisit ses étiquettes : de la réponse la plus complète à la moins sûre."""
    whole, long, noncurrent, current, portion, short = (
        _published(statement, figure) for figure in (Figure.DEBT, *_PARTS_OF_DEBT)
    )
    if isinstance(whole, Amount):
        return _renamed(whole, Measure.TOTAL_DEBT)
    if isinstance(noncurrent, Amount) and isinstance(current, Amount):
        return combine(Measure.TOTAL_DEBT, [noncurrent, current])
    if isinstance(noncurrent, Amount) and isinstance(portion, Amount):
        pieces = [noncurrent, portion]
    elif isinstance(long, Amount):
        # Elle comprend en principe la part de l'année, mais une société sur six l'entend autrement.
        due = current if isinstance(current, Amount) else portion
        unclear = isinstance(due, Amount) and due.value > long.value * _ROUNDING
        pieces = [with_caveats(long, *[Caveat.CURRENT_PORTION_UNCLEAR] * unclear)]
    elif isinstance(noncurrent, Amount):
        pieces = [with_caveats(noncurrent, Caveat.LONG_TERM_DEBT_ONLY)]
    else:
        return Gap(Reason.MISSING_FIGURE, (Figure.DEBT,))
    if isinstance(short, Amount):
        return combine(Measure.TOTAL_DEBT, [*pieces, short])
    other = _published(statement, Figure.OTHER_CURRENT_DEBT)
    if isinstance(other, Amount) and other.value:
        return combine(Measure.TOTAL_DEBT, pieces, (), Caveat.SHORT_TERM_DEBT_LEFT_OUT)
    return combine(Measure.TOTAL_DEBT, pieces, (), Caveat.SHORT_TERM_DEBT_NOT_SHOWN)


def _lease_debt(statement: Statement) -> Found:
    whole = _published(statement, Figure.LEASES)
    if isinstance(whole, Amount):
        return _renamed(whole, Measure.LEASE_DEBT)
    parts = combine(
        Measure.LEASE_DEBT,
        [
            _published(statement, Figure.NONCURRENT_LEASES),
            _published(statement, Figure.CURRENT_LEASES),
        ],
    )
    return parts if isinstance(parts, Amount) else Gap(whole.reason, (Figure.LEASES,))


def _debt_with_leases(statement: Statement) -> Found:
    """Dette à comparer à un résultat calculé avant les loyers.

    En IFRS, un loyer est un amortissement et un intérêt : le résultat avant amortissements ne le
    voit pas, il faut donc le compter dans la dette. En US GAAP, il reste une charge ordinaire.
    """
    debt = _total_debt(statement)
    if isinstance(debt, Gap) or statement.standard != IFRS.name:
        return debt
    leases = _lease_debt(statement)
    if isinstance(leases, Gap):
        return _renamed(with_caveats(debt, Caveat.LEASES_NOT_SHOWN), Measure.DEBT_WITH_LEASES)
    return combine(Measure.DEBT_WITH_LEASES, [debt, leases])


def _liquid_funds(statement: Statement) -> Found:
    """Trésorerie et placements qui se vendent vite.

    La plupart des sociétés américaines étiquettent leurs placements quand elles en ont. En IFRS,
    presque aucune ne le fait : leur absence ne dit donc rien, et le montant est approché.

    Des actions d'autres sociétés ne sont jamais ajoutées : sous la même étiquette, les unes se
    vendent demain, les autres sont gardées des années. Leur présence rend le montant approché.
    """
    cash = _published(statement, Figure.CASH)
    investments = _published(statement, Figure.SHORT_TERM_INVESTMENTS)
    if isinstance(investments, Amount):
        found = combine(Measure.LIQUID_FUNDS, [cash, investments])
        is_whole = tags_of(investments) <= set(WHOLE_INVESTMENTS)
        return found if is_whole else _without_listed_shares(statement, found)
    whole = _published(statement, Figure.CASH_AND_INVESTMENTS)
    # Quelques sociétés rangent sous cette étiquette une partie seulement de leur trésorerie.
    if isinstance(cash, Amount) and isinstance(whole, Amount) and whole.value >= cash.value:
        return _renamed(whole, Measure.LIQUID_FUNDS)
    is_ifrs = statement.standard == IFRS.name
    caveat = Caveat.INVESTMENTS_UNTAGGED if is_ifrs else Caveat.INVESTMENTS_NOT_SHOWN
    return _without_listed_shares(statement, combine(Measure.LIQUID_FUNDS, [cash], (), caveat))


def _without_listed_shares(statement: Statement, funds: Found) -> Found:
    """Prévient quand la société détient des actions qui ne sont pas dans ce montant."""
    shares = _published(statement, Figure.LISTED_SHARES)
    if isinstance(funds, Gap) or isinstance(shares, Gap):
        return funds
    if shares.value <= funds.value * _SMALL_SHARE_OF_FUNDS:
        return funds
    return with_caveats(funds, Caveat.LISTED_SHARES_LEFT_OUT)


def _net_debt(statement: Statement) -> Found:
    return combine(Measure.NET_DEBT, [_total_debt(statement)], [_liquid_funds(statement)])


def _net_debt_with_leases(statement: Statement) -> Found:
    debt = _debt_with_leases(statement)
    return combine(Measure.NET_DEBT_WITH_LEASES, [debt], [_liquid_funds(statement)])


def _invested_capital(statement: Statement) -> Found:
    """Argent confié à l'activité par les prêteurs et les actionnaires, hors trésorerie."""
    return combine(
        Measure.INVESTED_CAPITAL, [_total_equity(statement), _net_debt_with_leases(statement)]
    )


def _capital_expenditure(statement: Statement) -> Found:
    whole = _published(statement, Figure.CAPEX)
    if isinstance(whole, Amount):
        return _renamed(whole, Measure.CAPITAL_EXPENDITURE)
    tangible = _published(statement, Figure.CAPEX_TANGIBLE)
    if isinstance(tangible, Gap):
        return Gap(tangible.reason, (Measure.CAPITAL_EXPENDITURE,))
    others = [
        amount
        for figure in (Figure.CAPEX_INTANGIBLE, Figure.CAPEX_SOFTWARE)
        if isinstance(amount := _published(statement, figure), Amount)
    ]
    if not others:
        return _renamed(
            with_caveats(tangible, Caveat.INTANGIBLES_NOT_SHOWN), Measure.CAPITAL_EXPENDITURE
        )
    return combine(Measure.CAPITAL_EXPENDITURE, [tangible, *others])


def _free_cash_flow(statement: Statement) -> Found:
    caveats = []
    interest = _published(statement, Figure.INTEREST_PAID_IN_FINANCING)
    if isinstance(interest, Amount) and interest.value:
        caveats.append(Caveat.INTEREST_OUTSIDE_OPERATIONS)
    if statement.standard == IFRS.name:
        caveats.append(Caveat.RENTS_OUTSIDE_OPERATIONS)
    return combine(
        Measure.FREE_CASH_FLOW,
        [_published(statement, Figure.OPERATING_CASH_FLOW)],
        [_capital_expenditure(statement)],
        *caveats,
    )


def _accruals(statement: Statement) -> Found:
    """Part du bénéfice qui n'est pas passée par la caisse."""
    earned = _total_income(statement)
    return combine(Measure.ACCRUALS, [earned], [_published(statement, Figure.OPERATING_CASH_FLOW)])


def _quick_assets(statement: Statement) -> Found:
    receivables = _published(statement, Figure.RECEIVABLES)
    return combine(Measure.QUICK_ASSETS, [_liquid_funds(statement), receivables])


def _working_capital(statement: Statement) -> Found:
    return combine(
        Measure.WORKING_CAPITAL,
        [_published(statement, Figure.CURRENT_ASSETS)],
        [_published(statement, Figure.CURRENT_LIABILITIES)],
    )


def _capital(statement: Statement) -> Found:
    return combine(Measure.CAPITAL, [_total_debt(statement), _total_equity(statement)])


def _banking_income(statement: Statement) -> Found:
    """Revenus d'une banque, avant ses frais et ses pertes sur les prêts."""
    return combine(
        Measure.BANKING_INCOME,
        [
            _published(statement, Figure.NET_INTEREST_INCOME),
            _published(statement, Figure.NONINTEREST_INCOME),
        ],
    )


_RULES: Mapping[Quantity, Callable[[Statement], Found]] = {
    Figure.GROSS_PROFIT: _gross_profit,
    Measure.EBITDA: _ebitda,
    Measure.COMMON_INCOME: _common_income,
    Measure.TOTAL_INCOME: _total_income,
    Measure.AFTER_TAX_OPERATING_PROFIT: _after_tax_operating_profit,
    Measure.COMMON_EQUITY: _common_equity,
    Measure.TOTAL_EQUITY: _total_equity,
    Measure.TOTAL_DEBT: _total_debt,
    Measure.LEASE_DEBT: _lease_debt,
    Measure.DEBT_WITH_LEASES: _debt_with_leases,
    Measure.NET_DEBT: _net_debt,
    Measure.NET_DEBT_WITH_LEASES: _net_debt_with_leases,
    Measure.INVESTED_CAPITAL: _invested_capital,
    Measure.CAPITAL_EXPENDITURE: _capital_expenditure,
    Measure.FREE_CASH_FLOW: _free_cash_flow,
    Measure.ACCRUALS: _accruals,
    Measure.LIQUID_FUNDS: _liquid_funds,
    Measure.QUICK_ASSETS: _quick_assets,
    Measure.WORKING_CAPITAL: _working_capital,
    Measure.CAPITAL: _capital,
    Measure.BANKING_INCOME: _banking_income,
}
