"""Tests des dates de relevé écrites sans leur année."""

from datetime import date

import pytest

from shared.pdf_text.short_days import add_years, is_day

TODAY = date(2027, 1, 10)
PERIOD = ("Du 01/12/2026 au 31/12/2026",)


@pytest.mark.parametrize(
    "text",
    ["03/12", "03.12.", "3-12", "31/12/2026", "03.12.26", "2026-12-03", "12/16"]
    + ["3 déc.", "1er décembre 2026", "03 Dec 26", "Dec 3", "December 3, 2026", "3. Dez."],
)
def test_a_day(text: str) -> None:
    assert is_day(text)


@pytest.mark.parametrize(
    "text", ["", "32/13", "12.34", "3", "12 rue", "Dec", "03/12 Boulangerie", "2026", "30/02"]
)
def test_not_a_day(text: str) -> None:
    assert not is_day(text)


@pytest.mark.parametrize(
    ("days", "others", "expected"),
    [
        (["03/12", "28/12"], PERIOD, ["2026-12-03", "2026-12-28"]),
        # Une seule date suffit, même sans jour, même écrite en lettres.
        (["03.12.", "28.12."], ("Kontoauszug 12/2026",), ["2026-12-03", "2026-12-28"]),
        (["3 déc.", "28 déc."], ("Décembre 2026",), ["2026-12-03", "2026-12-28"]),
        (["Dec 3", "Dec 28"], ("December 31, 2026",), ["2026-12-03", "2026-12-28"]),
        # D'une année à l'autre, dans les deux sens.
        (["31/12", "02/01"], ("Au 05/01/2027",), ["2026-12-31", "2027-01-02"]),
        (["02/01", "31/12"], ("Au 05/01/2027",), ["2027-01-02", "2026-12-31"]),
        # Presque un an entre deux opérations d'un livret, dans les deux sens.
        (["05/01", "31/12"], ("31/12/2025", "31/12/2026"), ["2026-01-05", "2026-12-31"]),
        (["31/12", "05/01"], ("31/12/2025", "31/12/2026"), ["2026-12-31", "2026-01-05"]),
        # Une date plus loin, comme celle d'un tarif, ne compte pas plus que la période.
        (["10/12", "06/01"], ("Du 08/12/2026", "au 08/01/2027", "Tarifs au 01/01/2026", "4,10"))
        + (["2026-12-10", "2027-01-06"],),
        # Une fin de validité, un an plus tard, non plus.
        (["05/10", "20/12"], ("Du 01/10/2025 au 31/12/2025", "Carte valable au 31/12/2026"))
        + (["2025-10-05", "2025-12-20"],),
        # Trois mois dont on ne connaît que la fin.
        (["05/11", "20/12"], ("Au 31/12/2026",), ["2026-11-05", "2026-12-20"]),
        # Le solde du 31 décembre 2025 compte déjà ce qui est daté de ce jour.
        (["31/12"], ("Solde au 31/12/2025", "Solde au 31/12/2026"), ["2026-12-31"]),
        # Le mois d'abord.
        (["12/03", "12/16"], ("Through 12/31/2026",), ["2026-12-03", "2026-12-16"]),
        (["10/02", "10/05"], ("10/01/2026 - 10/31/2026",), ["2026-10-02", "2026-10-05"]),
        # Tout est au-dessous de 12, mais un seul des deux sens tient dans la période.
        (["09/02", "09/08"], ("09/01/2026 - 10/01/2026",), ["2026-09-02", "2026-09-08"]),
        (["02/09", "08/09"], ("01/09/2026 - 01/10/2026",), ["2026-09-02", "2026-09-08"]),
    ],
)
def test_the_year_comes_from_the_statement(
    days: list[str], others: tuple[str, ...], expected: list[str]
) -> None:
    assert add_years([[day] for day in days], others, TODAY) == [[day] for day in expected]


def test_the_other_dates_of_an_operation_follow_its_day() -> None:
    rows = [["30/12", "02/01"], ["31/12", "31/12"], ["31/12", "04/01"]]

    assert add_years(rows, PERIOD, TODAY) == [
        ["2026-12-30", "2027-01-02"],
        ["2026-12-31", "2026-12-31"],
        ["2026-12-31", "2027-01-04"],
    ]


def test_a_whole_value_date_gives_its_year_to_the_day() -> None:
    assert add_years([["31.12", "02.01.27"]], (), TODAY) == [["2026-12-31", "02.01.27"]]


def test_a_year_of_two_digits_after_a_written_month() -> None:
    assert add_years([["03 Dec 26"], ["2026-12-05"]], (), TODAY) == [["2026-12-03"], ["2026-12-05"]]


@pytest.mark.parametrize(
    ("days", "others"),
    [
        # Aucune date dans le relevé, ou bien trop loin.
        (["03/12", "28/12"], ("1 234,56",)),
        (["03/12", "28/12"], ("Contrat du 15/06/2019",)),
        # Rien ne dit si « 03/05 » est le 3 mai ou le 5 mars.
        (["03/05", "04/05"], ("4.50", "12.50")),
        # Le 2 décembre 2025, ou le 12 février 2026 ?
        (["02/12"], ("12/05/2025 - 03/02/2026",)),
    ],
)
def test_a_day_stays_short_rather_than_wrong(days: list[str], others: tuple[str, ...]) -> None:
    assert add_years([[day] for day in days], others, TODAY) == [[day] for day in days]


@pytest.mark.parametrize(
    ("day", "period", "expected"),
    [
        ("02/01", "02/01/2026 through 03/03/2026", "02/01/2026"),
        ("05/03", "05/03/2026 - 06/03/2026", "05/03/2026"),
        ("2-1", "02/01/2026 - 03/03/2026", "2-1-2026"),
    ],
)
def test_a_sure_year_is_given_even_when_the_order_is_not(
    day: str, period: str, expected: str
) -> None:
    assert add_years([[day]], (period,), TODAY) == [[expected]]


def test_never_after_today() -> None:
    assert add_years([["28/12"]], ("Au 31/12/2026",), date(2026, 12, 1)) == [["28/12"]]
