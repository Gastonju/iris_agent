"""Tests des arguments tirés du prix, de la prévision, du métier, de la marge et des salaires."""

from __future__ import annotations

from dataclasses import dataclass, replace

import pytest

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.idea import (
    Argument,
    CompanyEvent,
    Doubt,
    EventKind,
    Market,
    SalesForecast,
)
from modules.portfolio.entities.price_story import (
    USUAL_GAIN,
    Expectation,
    Hypothesis,
    Method,
    NoExpectation,
)
from modules.portfolio.entities.profile import CompanyRecord, FinancialProfile
from modules.portfolio.use_cases.build_financial_profile import build_financial_profile
from modules.portfolio.use_cases.find_doubts import find_doubts
from modules.portfolio.use_cases.prepare_statements import prepare_history
from tests._ideas import FILING
from tests._statements import TODAY, filed_quarters, filed_years

_M = 1e6
_YEAR_AGO_SALES = 100 * _M
_CASH = 100 * _M


@dataclass(frozen=True)
class _Company:
    """Chiffres dérivés d'une société, arrondis. `None` : Iris ne le connaît pas.

    Attributes:
        growth: Dernière hausse de ses ventes, sur un an.
        most_growth: Haut de la hausse que prévoit sa direction.
        needed: Croissance que son prix suppose, dix ans de suite.
        actual: Celle qu'elle a eue.
        margin: Marge opérationnelle des douze derniers mois.
        margins: La même, par exercice, du plus récent au plus ancien.
        pay: Salaires payés en actions, en part de l'argent que rapporte l'activité.
        year_change: Variation de son action sur un an.
    """

    sic: str = ""
    growth: float = 0.6
    most_growth: float | None = None
    needed: float | None = None
    actual: float | None = None
    margin: float | None = None
    margins: tuple[float | None, ...] = ()
    pay: float | None = None
    year_change: float | None = None


def _profile(company: _Company, cash: float | None = _CASH) -> FinancialProfile:
    """Sa fiche, tirée de comptes inventés qui donnent ces chiffres."""
    quarters = []
    for sales in (_YEAR_AGO_SALES * (1 + company.growth), *(_YEAR_AGO_SALES,) * 4):
        figures = {
            "revenue": sales,
            "operating_profit": None if company.margin is None else sales * company.margin,
            "operating_cash_flow": cash,
            "stock_compensation": None if company.pay is None else _CASH * company.pay,
        }
        quarters.append({name: value for name, value in figures.items() if value is not None})
    years = [
        {"revenue": 1_000.0} | ({} if margin is None else {"operating_profit": 1_000.0 * margin})
        for margin in company.margins
    ]
    history = prepare_history(filed_years(*years), filed_quarters(*quarters), TODAY)
    profile = build_financial_profile(CompanyRecord("1", "Company 1", history), TODAY)
    assert profile is not None
    cases = () if company.needed is None else (Hypothesis(USUAL_GAIN, company.needed),)
    return replace(profile, expectation=Expectation(Method.CASH, cases, company.actual))


def _forecast(most_growth: float | None) -> SalesForecast | None:
    if most_growth is None:
        return None
    return SalesForecast(_YEAR_AGO_SALES, _YEAR_AGO_SALES * (1 + most_growth), _YEAR_AGO_SALES)


def _arguments(
    company: _Company, profile: FinancialProfile | None = None
) -> dict[Doubt, float | None]:
    """Ses arguments, sans celui qui est toujours là."""
    profile = profile or _profile(company)
    found = find_doubts(
        profile.history,
        BusinessType.TECHNOLOGY,
        None,
        sic=company.sic,
        profile=profile,
        forecast=_forecast(company.most_growth),
        year_change=company.year_change,
    )
    arguments = {argument.doubt: argument.value for argument in found}
    assert Doubt.UNKNOWN_CAUSE in arguments
    del arguments[Doubt.UNKNOWN_CAUSE]
    return arguments


_PRICE, _SLOWDOWN = Doubt.DEMANDING_PRICE, Doubt.GUIDED_SLOWDOWN
_COMMODITY, _PEAK = Doubt.COMMODITY_PRICE, Doubt.PEAK_MARGIN
_PAY, _HIGH = Doubt.PAID_IN_SHARES, Doubt.STILL_HIGH

# Comptes lus le 28 décembre 2026. Dans l'ordre des champs de `_Company`.
_COMPANIES = {
    "AGX": (
        _Company(
            *("1700", 0.64, None, -0.04, 0.19),
            *(0.159, (0.143, 0.101, 0.064, 0.092, 0.087, 0.059), None, 0.13),
        ),
        {_PEAK, _HIGH},
    ),
    "ALAB": (
        _Company(
            *("3674", 1.54, 1.77, 0.29, 1.20),
            *(0.255, (0.203, -0.293, -0.255, -0.754), 0.54, 0.24),
        ),
        {_PAY, _HIGH},
    ),
    "ALGM": (
        _Company(
            *("3674", 0.29, 0.26, 0.21, 0.09),
            *(0.075, (0.021, -0.027, 0.187, 0.209, 0.178, 0.021), 0.37, 0.23),
        ),
        {_PRICE, _SLOWDOWN, _PAY, _HIGH},
    ),
    "AMAT": (
        _Company(
            *("3674", 0.53, 0.65, 0.15, 0.08),
            *(0.322, (0.322, 0.292, 0.289, 0.289, 0.302, 0.299), 0.08, 0.16),
        ),
        {_PRICE, _HIGH},
    ),
    "CENX": (
        _Company(
            *("3334", 0.52, None, -0.13, 0.10),
            *(None, (0.063, 0.049, 0.013, None, None, None), None, -0.30),
        ),
        {_COMMODITY},
    ),
    "CORT": (
        _Company(
            *("2834", 0.64, None, 0.22, 0.17),
            *(0.115, (0.059, 0.203, 0.222, 0.280, 0.340, 0.362), None, -0.03),
        ),
        {_PRICE},
    ),
    "DDOG": (
        _Company(
            *("7372", 0.35, 0.26, 0.22, 0.42),
            *(0.023, (-0.013, 0.020, -0.016, -0.035, -0.019, -0.023), 0.68, 0.37),
        ),
        {_SLOWDOWN, _PAY, _HIGH},
    ),
    "DELL": (
        _Company(
            *("3571", 1.03, None, 0.11, 0.06),
            *(0.072, (0.072, 0.065, 0.061, 0.056, None, None), 0.07, 1.82),
        ),
        {_PRICE, _HIGH},
    ),
    "FIX": (
        _Company(
            *("1731", 0.54, None, None, None),
            *(None, (0.144, 0.107, 0.080, 0.061, 0.061, 0.067), 0.01, 0.23),
        ),
        {_HIGH},
    ),
    "HPE": (
        _Company(
            *("3570", 0.50, 0.57, 0.04, 0.11),
            *(0.098, (0.098, -0.013, 0.073, 0.072, 0.027, 0.041), 0.11, 1.02),
        ),
        {_PEAK, _HIGH},
    ),
    "IESC": (
        _Company(
            *("1731", 0.55, None, 0.14, 0.24),
            *(0.135, (0.135, 0.114, 0.104, 0.067, 0.026, 0.056), 0.04, -0.15),
        ),
        {_PEAK},
    ),
    "MKSI": (
        _Company(
            *("3823", 0.43, 0.48, 0.09, 0.11),
            *(0.182, (0.134, 0.139, -0.429, 0.174, 0.237, 0.195), 0.08, 0.19),
        ),
        {_HIGH},
    ),
    "MTSI": (
        _Company(
            *("3674", 0.63, 0.69, 0.23, 0.17),
            *(0.230, (0.230, 0.134, 0.101, 0.166, 0.197, 0.133), 0.246, 0.41),
        ),
        {_PRICE, _PEAK, _HIGH},
    ),
    "PBF": (
        _Company(
            *("2911", 0.59, None, -0.22, 0.14),
            *(0.098, (-0.002, -0.021, 0.077, 0.089, 0.022, -0.094), 0.01, 1.35),
        ),
        {_COMMODITY, _PEAK, _HIGH},
    ),
    "POWL": (
        _Company(
            *("3613", 0.33, None, 0.02, 0.22),
            *(0.211, (0.211, 0.197, 0.177, 0.089, 0.014, 0.002), 0.02, 0.48),
        ),
        {_PEAK, _HIGH},
    ),
    "SCCO": (
        _Company(
            *("1000", 0.39, None, 0.07, 0.11),
            *(0.586, (0.522, 0.486, 0.424, 0.441, 0.555, 0.391), None, -0.04),
        ),
        {_COMMODITY},
    ),
    "STRL": (
        _Company(
            *("1600", 1.27, None, None, None),
            *(0.182, (0.163, 0.125, 0.104, 0.090, 0.076, 0.075), 0.05, -0.06),
        ),
        {_PEAK},
    ),
    "TPL": (
        _Company(
            *("6792", 0.35, None, 0.13, 0.21),
            *(0.755, (0.742, 0.764, 0.770, 0.843, 0.804, 0.718), 0.03, None),
        ),
        {_COMMODITY},
    ),
}


@pytest.mark.parametrize(("company", "expected"), _COMPANIES.values(), ids=_COMPANIES)
def test_real_companies(company: _Company, expected: set[Doubt]) -> None:
    assert set(_arguments(company)) == expected


class TestLimits:
    """Chaque règle, juste au-dessus et juste en dessous de sa limite."""

    @pytest.mark.parametrize(("needed", "said"), [(0.101, True), (0.1, False), (0.099, False)])
    def test_the_price_supposes_more_than_was_done(self, needed: float, said: bool) -> None:
        found = _arguments(_Company(needed=needed, actual=0.1))
        assert found == ({_PRICE: needed} if said else {})

    @pytest.mark.parametrize(("most_growth", "said"), [(0.579, True), (0.581, False)])
    def test_a_slowdown_of_two_points(self, most_growth: float, said: bool) -> None:
        found = _arguments(_Company(growth=0.6, most_growth=most_growth))
        assert found == ({_SLOWDOWN: pytest.approx(most_growth)} if said else {})

    @pytest.mark.parametrize(
        ("sic", "said"),
        [
            *(("0999", False), ("1000", True), ("1499", True), ("1500", False)),
            *(("2899", False), ("2900", True), ("2999", True), ("3000", False)),
            *(("3309", False), ("3310", True), ("3399", True), ("3400", False)),
            *(("6791", False), ("6792", True), ("6793", False)),
        ],
    )
    def test_the_businesses_that_follow_a_commodity(self, sic: str, said: bool) -> None:
        assert _arguments(_Company(sic=sic)) == ({_COMMODITY: None} if said else {})

    @pytest.mark.parametrize(("margin", "said"), [(0.151, True), (0.15, False), (0.149, False)])
    def test_a_margin_half_above_its_middle(self, margin: float, said: bool) -> None:
        found = _arguments(_Company(margin=margin, margins=(0.3, 0.1, 0.05)))
        assert found == ({_PEAK: pytest.approx(margin / 0.1)} if said else {})

    @pytest.mark.parametrize(
        ("margins", "said"),
        [
            ((0.1, 0.1, 0.1), True),
            ((0.1, 0.1), False),
            # Un exercice sans marge connue ne compte pas.
            ((0.1, 0.1, None), False),
            ((0.1, 0.1, None, 0.1), True),
            # Face à une perte, ou à rien, un rapport ne se lit pas.
            ((0.1, 0.0, -0.1), False),
            ((0.1, -0.1, -0.1), False),
            ((), False),
        ],
    )
    def test_a_middle_needs_three_years(
        self, margins: tuple[float | None, ...], said: bool
    ) -> None:
        assert (_PEAK in _arguments(_Company(margin=0.3, margins=margins))) is said

    @pytest.mark.parametrize(("pay", "said"), [(0.251, True), (0.25, False), (0.249, False)])
    def test_a_quarter_of_the_cash_paid_in_shares(self, pay: float, said: bool) -> None:
        assert _arguments(_Company(pay=pay)) == ({_PAY: pytest.approx(pay)} if said else {})

    @pytest.mark.parametrize(("change", "said"), [(0.001, True), (0.0, False), (-0.001, False)])
    def test_a_share_above_its_price_a_year_ago(self, change: float, said: bool) -> None:
        assert _arguments(_Company(year_change=change)) == ({_HIGH: change} if said else {})


class TestUnknown:
    """Un chiffre inconnu ne donne ni argument, ni erreur."""

    @pytest.mark.parametrize(
        ("market", "expected"),
        [
            (Market.AMERICAN, [Doubt.UNKNOWN_CAUSE]),
            (Market.WORLD, [Doubt.MAYBE_BOUGHT, Doubt.UNREAD_NEWS]),
        ],
    )
    def test_nothing_is_known(self, market: Market, expected: list[Doubt]) -> None:
        history = _profile(_Company()).history
        found = find_doubts(history, BusinessType.UNKNOWN, None, market)
        assert [argument.doubt for argument in found] == expected

    def test_a_profile_without_any_figure(self) -> None:
        assert _arguments(_Company()) == {}

    @pytest.mark.parametrize(
        "expectation",
        [
            None,
            Expectation(Method.CASH, reason=NoExpectation.NOT_ENOUGH),
            Expectation(Method.CASH, actual=0.1),
            Expectation(Method.CASH, (Hypothesis(USUAL_GAIN, 0.5),)),
            # Pour une banque, ce nombre est une rentabilité, pas une croissance.
            Expectation(Method.CAPITAL, (Hypothesis(USUAL_GAIN, 0.5),), 0.1),
        ],
    )
    def test_a_price_that_says_nothing(self, expectation: Expectation | None) -> None:
        profile = replace(_profile(_Company()), expectation=expectation)
        assert _arguments(_Company(), profile) == {}

    def test_a_forecast_without_the_last_growth(self) -> None:
        company = _Company(most_growth=0.1)
        assert _SLOWDOWN in _arguments(company)
        profile = _profile(company)
        # Le même trimestre, un an plus tôt, n'est pas connu.
        recent = replace(profile.history, quarters=profile.history.quarters[:4])
        assert _arguments(company, replace(profile, history=recent)) == {}

    @pytest.mark.parametrize("sic", ["", "abc", "13A1", "-1311", "1311.0", " "])
    def test_a_code_that_is_not_one(self, sic: str) -> None:
        assert _arguments(_Company(sic=sic)) == {}

    def test_a_margin_unknown_over_twelve_months(self) -> None:
        assert _arguments(_Company(margin=None, margins=(0.1, 0.1, 0.1))) == {}

    @pytest.mark.parametrize("cash", [None, 0.0, -_CASH])
    def test_pay_without_any_cash_to_compare(self, cash: float | None) -> None:
        company = _Company(pay=0.5)
        assert _arguments(company, _profile(company, cash)) == {}


class TestOrder:
    """Le plus fort en premier, quel que soit le marché."""

    @pytest.mark.parametrize(
        ("market", "last"),
        [
            (Market.AMERICAN, [Doubt.UNKNOWN_CAUSE]),
            (Market.WORLD, [Doubt.MAYBE_BOUGHT, Doubt.UNREAD_NEWS]),
        ],
    )
    def test_every_argument_at_once(self, market: Market, last: list[Doubt]) -> None:
        rising = {"receivables": 80 * _M, "inventory": 80 * _M}
        flat = {"receivables": 40 * _M, "inventory": 40 * _M}
        sales = (160, 150, 140, 130, 100, 100, 100, 100, 150)
        quarters = [
            {
                "revenue": amount * _M,
                "operating_profit": amount * _M * 0.3,
                "depreciation_amortization": 0.0,
                "operating_cash_flow": 10 * _M,
                "stock_compensation": 5 * _M,
                "debt": 2_000 * _M,
                "cash": 0.0,
                **(rising if rank == 0 else flat),
            }
            for rank, amount in enumerate(sales)
        ]
        # Le dernier exercice est la somme de ses quatre trimestres, sinon ses comptes sont écartés.
        last_year = {"revenue": 430 * _M, "operating_profit": 129 * _M}
        usual = {"revenue": 400 * _M, "operating_profit": 40 * _M}
        years = filed_years(last_year, usual, usual)
        history = prepare_history(years, filed_quarters(*quarters), TODAY)
        profile = build_financial_profile(CompanyRecord("1", "Company 1", history), TODAY)
        assert profile is not None
        price = Expectation(Method.CASH, (Hypothesis(USUAL_GAIN, 0.2),), 0.1)
        found = find_doubts(
            history,
            BusinessType.MANUFACTURING,
            -0.4,
            market,
            sic="3334",
            profile=replace(profile, expectation=price),
            forecast=_forecast(0.1),
            year_change=0.3,
            events=(CompanyEvent(EventKind.IMPAIRMENT, TODAY, FILING),),
        )
        assert [argument.doubt for argument in found] == [
            Doubt.DEMANDING_PRICE,
            Doubt.GUIDED_SLOWDOWN,
            Doubt.DECLARED_EVENT,
            Doubt.COMMODITY_PRICE,
            Doubt.PEAK_MARGIN,
            Doubt.REBOUND,
            Doubt.UNPAID_SALES,
            Doubt.PILING_STOCKS,
            Doubt.WHOLE_SECTOR,
            Doubt.HEAVY_DEBT,
            *last,
            Doubt.PAID_IN_SHARES,
            Doubt.STILL_HIGH,
        ]
        assert found[-1] == Argument(Doubt.STILL_HIGH, 0.3)
