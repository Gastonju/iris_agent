"""Relevés de banque en PDF, du fichier aux opérations : rien de perdu, rien d'inventé.

Tous sont inventés et dessinés mot par mot. Chaque montant attendu se vérifie à la main, sur le
relevé écrit juste au-dessus.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from modules.finance_tracker.entities.bank_statement import (
    BankStatement,
    FoundOperation,
    LineDoubt,
)
from modules.finance_tracker.use_cases.read_statement import read_statement
from shared.table_file import read_table_file
from tests._finance import TODAY
from tests._pdf_files import signs, table_row, write_pdf

_PERIOD = "Releve du 01/12/2026 au 31/12/2026"
_TITLES = ((40, "Date"), (130, "Libelle"), (-420, "Debit"), (-520, "Credit"))
# Le bord droit des deux colonnes d'argent, sous leurs intitulés.
_DEBIT, _CREDIT = -420, -520


# Largeur de quelques lettres en Helvetica, pour une lettre d'un point de haut.
_WIDTHS = {**dict.fromkeys("ABEPSVXY", 0.667), **dict.fromkeys("CDHNRU", 0.722), "T": 0.611}
_WIDTHS |= {**dict.fromkeys("0123456789", 0.556), **dict.fromkeys(",/ ", 0.278), "I": 0.278}
_WIDTHS |= {"F": 0.611, "G": 0.778, "J": 0.5, "L": 0.556, "M": 0.833, "O": 0.778}


def _spelled_row(y: float, *cells: tuple[float, str]) -> str:
    """Une ligne dont chaque lettre est dessinée à part, à partir du bord gauche de sa cellule."""
    placed = []
    for x, text in cells:
        for sign in text:
            placed.append((sign, round(x, 1), y))
            x += _WIDTHS[sign] * 9
    return signs(*placed, size=9)


def _read(tmp_path: Path, *rows: str) -> BankStatement:
    path = write_pdf(tmp_path / "releve.pdf", "\n".join(rows))
    return read_statement(read_table_file(path, TODAY), TODAY)


def _operations(tmp_path: Path, *rows: str) -> list[FoundOperation]:
    (part,) = _read(tmp_path, *rows).parts
    return list(part.operations)


def _amounts(operations: list[FoundOperation]) -> list[Decimal | None]:
    return [operation.amount for operation in operations]


def _sums(written: str) -> list[Decimal | None]:
    """« 1850.00 ? » : une somme, puis une autre que la personne devra écrire elle-même."""
    return [None if one == "?" else Decimal(one) for one in written.split()]


def _labels(operations: list[FoundOperation]) -> list[str]:
    return [operation.label for operation in operations]


def _days(operations: list[FoundOperation]) -> list[str]:
    return [str(operation.day) for operation in operations]


# ─── Une somme entre du côté de son intitulé, ou nulle part ───────────────────


@pytest.mark.parametrize(
    "written",
    [
        "{} DH",
        "{} Dhs",
        "{} DT",
        "{} DA",
        "{} FCFA",
        "{} F CFA",
        "{} F",
        "{} lei",
        "{} euros",
        "{} Euro",
        "{} Fr.",
        "R$ {}",
        "S$ {}",
        "US$ {}",
        "R {}",
        "R{}",
        "Fr. {}",
        "SFr. {}",
        "Rs. {}",
        "Rs {}",
        "RM {}",
        "Rp {}",
        "S/ {}",
        "{}*",
        "*{}",
        "{} EUR*",
        "**{}**",
    ],
)
def test_the_side_of_a_sum_whatever_mark_comes_with_it(tmp_path: Path, written: str) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, written.format("1 850,00"))),
        table_row(700, (40, "14/12/2026"), (130, "LOYER"), (_DEBIT, written.format("650,00"))),
        table_row(680, (40, "24/12/2026"), (130, "BOULANGERIE"), (_DEBIT, written.format("4,10"))),
    )

    assert _amounts(operations) == _sums("1850.00 -650.00 -4.10")
    assert _labels(operations) == ["SALAIRE", "LOYER", "BOULANGERIE"]


@pytest.mark.parametrize(
    ("salary", "rent"),
    [
        ("2026.12.03", "2026.12.14"),
        ("2026.12.03.", "2026.12.14."),
        ("2026/12/03", "2026/12/14"),
        ("20261203", "20261214"),
        ("Thu 03 Dec 2026", "Mon 14 Dec 2026"),
        ("Thu, 03 Dec 2026", "Mon, 14 Dec 2026"),
        ("Thursday 3 Dec", "Monday 14 Dec"),
        ("jeu. 03/12/2026", "lun. 14/12/2026"),
        ("Do 03.12.2026", "Mo 14.12.2026"),
        ("jue 03/12", "lun 14/12"),
        ("03/12/2026*", "14/12/2026*"),
    ],
)
@pytest.mark.parametrize("titles", [("Money In", "Money Out"), ("Paid out", "Paid in")])
def test_the_side_of_a_sum_whatever_the_day_looks_like(
    tmp_path: Path, salary: str, rent: str, titles: tuple[str, str]
) -> None:
    into, out = (300, 400) if titles[0] == "Money In" else (400, 300)
    operations = _operations(
        tmp_path,
        table_row(760, (40, "Statement period 01/12/2026 - 31/12/2026")),
        table_row(740, (40, "Date"), (130, "Details"), (-300, titles[0]), (-400, titles[1])),
        table_row(720, (40, salary), (130, "SALARY"), (-into, "1,850.00")),
        table_row(700, (40, rent), (130, "LANDLORD"), (-out, "650.00")),
    )

    assert _days(operations) == ["2026-12-03", "2026-12-14"]
    assert _amounts(operations) == _sums("1850.00 -650.00")


@pytest.mark.parametrize("written", ["{} zorkmids", "~{}~"])
def test_a_statement_without_any_known_sum_gives_nothing(tmp_path: Path, written: str) -> None:
    statement = _read(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, written.format("1 850,00"))),
        table_row(700, (40, "14/12/2026"), (130, "LOYER"), (_DEBIT, written.format("650,00"))),
    )

    assert not statement.columns
    assert not statement.parts


@pytest.mark.parametrize("written", ["{} OD", "{} DR", "{} Dr", "{}DB", "—{}", "{}—", "–{}"])
def test_the_side_written_next_to_a_sum(tmp_path: Path, written: str) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, "Statement period 01/12/2026 - 31/12/2026")),
        table_row(740, (40, "Date"), (130, "Details"), (_CREDIT, "Amount")),
        table_row(720, (40, "03/12/2026"), (130, "SALARY"), (_CREDIT, "1,850.00 Cr")),
        table_row(700, (40, "14/12/2026"), (130, "LANDLORD"), (_CREDIT, written.format("650.00"))),
    )

    assert _amounts(operations) == _sums("1850.00 -650.00")


# ─── Chaque colonne d'argent sous son intitulé, quelle que soit la mise en page ───────


def test_a_long_label_below_the_title_of_the_sums(tmp_path: Path) -> None:
    long = "VIREMENT INSTANTANE DE LA FAMILLE POUR LE CADEAU"
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, (40, "Date"), (130, "Libelle"), (330, "Debit"), (440, "Credit")),
        table_row(720, (40, "03/12/2026"), (130, long), (_CREDIT, "50,00")),
        table_row(700, (40, "14/12/2026"), (130, "LOYER"), (_DEBIT, "650,00")),
    )

    assert _amounts(operations) == _sums("50 -650")
    assert _labels(operations) == [long, "LOYER"]


def test_a_foreign_sum_next_to_the_label(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, "1 850,00")),
        table_row(700, (40, "14/12/2026"), (130, "AVOIR"), (-380, "5,60 USD"), (_CREDIT, "5,20")),
        table_row(680, (40, "24/12/2026"), (130, "AVOIR"), (-380, "9,99 USD"), (_CREDIT, "9,31")),
    )

    assert _amounts(operations) == _sums("1850 5.20 9.31")


def test_titles_in_the_middle_and_sums_on_the_left(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, (50, "Date"), (180, "Libelle"), (370, "Debit"), (468, "Credit")),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (434, "850,00")),
        table_row(700, (40, "14/12/2026"), (130, "REMBOURSEMENT"), (434, "4,10")),
    )

    assert _amounts(operations) == _sums("850 4.10")


def test_the_first_debit_is_on_a_page_without_titles(tmp_path: Path) -> None:
    long = "VIREMENT INSTANTANE DE LA FAMILLE POUR LE CADEAU DE NOEL"
    page = (
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, long), (_CREDIT, "1 850,00")),
    )
    next_page = table_row(780, (40, "14/12/2026"), (130, "LOYER"), (_DEBIT, "650,00"))
    path = write_pdf(tmp_path / "releve.pdf", "\n".join(page), next_page)

    (part,) = read_statement(read_table_file(path, TODAY), TODAY).parts

    assert _amounts(list(part.operations)) == _sums("1850 -650")


def test_two_columns_of_sums_that_almost_touch(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, (40, "Date"), (130, "Libelle"), (-440, "Montant"), (-490, "Solde")),
        table_row(
            720, (40, "03/12/2026"), (130, "SALAIRE"), (-440, "111 850,00"), (-490, "111 950,00")
        ),
        table_row(700, (40, "14/12/2026"), (130, "LOYER"), (-440, "-650,00"), (-490, "111 300,00")),
    )

    assert _amounts(operations) == _sums("111850 -650")


def test_a_balance_written_out_of_the_columns(tmp_path: Path) -> None:
    (part,) = _read(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, "1 850,00")),
        table_row(700, (40, "14/12/2026"), (130, "LOYER"), (_DEBIT, "650,00")),
        table_row(680, (40, "Solde final au"), (200, "28/12/2026"), (-330, "1 295,90")),
    ).parts

    assert part.closing == Decimal("1295.90")


def test_the_name_of_the_table_just_above_its_titles(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(780, (40, "December 01, 2026 through December 31, 2026")),
        table_row(752, (40, "TRANSACTION DETAIL")),
        table_row(740, (40, "DATE"), (100, "DESCRIPTION"), (-450, "AMOUNT"), (-540, "BALANCE")),
        table_row(
            726, (40, "12/03"), (100, "Payroll 0001"), (-450, "1,850.00"), (-540, "1,950.00")
        ),
        table_row(712, (40, "12/14"), (100, "Rent 0002"), (-450, "-650.00"), (-540, "1,300.00")),
    )

    assert _days(operations) == ["2026-12-03", "2026-12-14"]
    assert _labels(operations) == ["Payroll 0001", "Rent 0002"]
    assert _amounts(operations) == _sums("1850 -650")


# ─── Un tiret seul : le signe d'une somme, ou une case vide ───────────────────


@pytest.mark.parametrize("dash", ["-", "\u2013", "\u2014"])
@pytest.mark.parametrize("width", [46, 58, 80])
@pytest.mark.parametrize("titles", [("Debit", "Credit", "Solde"), ("Credit", "Debit", "Solde")])
@pytest.mark.parametrize("has_balance", [True, False])
def test_a_dash_in_an_empty_cell_is_not_a_sign(
    tmp_path: Path, dash: str, width: int, titles: tuple[str, ...], has_balance: bool
) -> None:
    def row(y: float, day: str, label: str, **sums: str) -> str:
        cells = enumerate(titles if has_balance else titles[:2])
        placed = ((-420 - width * at, sums.get(title, dash)) for at, title in cells)
        return table_row(y, (40, day), (130, label), *placed)

    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        row(740, "Date", "Libelle", Debit="Debit", Credit="Credit", Solde="Solde"),
        row(720, "03/12/2026", "SALAIRE", Credit="1 850,00", Solde="1 950,00"),
        row(706, "14/12/2026", "LOYER", Debit="650,00", Solde="1 300,00"),
        row(692, "20/12/2026", "CAFE", Debit="4,10", Solde="1 295,90"),
        row(678, "24/12/2026", "PRIME", Credit="25,00", Solde="1 320,90"),
    )

    assert _labels(operations) == ["SALAIRE", "LOYER", "CAFE", "PRIME"]
    assert _amounts(operations) == _sums("1850 -650 -4.10 25")


def test_a_dash_where_no_operation_has_a_debit(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, (40, "Date"), (130, "Libelle"), (-460, "Debit"), (-520, "Credit")),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (-460, "-"), (-520, "1 850,00")),
        table_row(700, (40, "14/12/2026"), (130, "PRIME"), (-460, "-"), (-520, "2 000,00")),
    )

    assert _amounts(operations) == _sums("1850 2000")


def test_a_dash_far_from_the_title_of_the_last_column(tmp_path: Path) -> None:
    path = write_pdf(
        tmp_path / "releve.pdf",
        "\n".join(
            [
                table_row(740, (40, "Date"), (130, "Libelle"), (400, "Credit"), (470, "Debit")),
                table_row(
                    720, (40, "03/12/2026"), (130, "SALAIRE"), (-460, "1 850,00"), (-530, "-")
                ),
                table_row(700, (40, "14/12/2026"), (130, "PRIME"), (-460, "25,00"), (-530, "-")),
            ]
        ),
    )

    assert read_table_file(path, TODAY)[1:] == [
        ["03/12/2026", "SALAIRE", "1 850,00", "-"],
        ["14/12/2026", "PRIME", "25,00", "-"],
    ]


def test_a_dash_sometimes_before_and_sometimes_after_the_sums_is_never_a_sign(
    tmp_path: Path,
) -> None:
    """Une colonne vide sur toute une page finit avec son intitulé : son tiret est plus loin."""

    def row(y: float, day: str, label: str, *sums: str) -> str:
        places = zip((-430, -490, -560), sums, strict=True)
        return table_row(y, (40, day), (130, label), *places)

    titles = table_row(
        740, (40, "Date"), (130, "Libelle"), (-430, "Debit"), (-490, "Credit"), (-560, "Solde")
    )
    pages = (
        (
            table_row(760, (40, _PERIOD)),
            titles,
            row(720, "03/12/2026", "SALAIRE", "-", "1 850,00", "1 950,00"),
        ),
        (
            titles,
            row(720, "14/12/2026", "CAFE", "4,10", "-", "-"),
            row(700, "14/12/2026", "LOYER", "650,00", "-", "1 295,90"),
        ),
    )
    path = write_pdf(tmp_path / "releve.pdf", *("\n".join(page) for page in pages))

    (part,) = read_statement(read_table_file(path, TODAY), TODAY).parts

    assert _amounts(list(part.operations)) == _sums("1850 -4.10 -650")
    assert part.closing == Decimal("1295.90")


@pytest.mark.parametrize("dash", ["-", "\u2013"])
@pytest.mark.parametrize("title", ["Sens", "+/-", ""])
@pytest.mark.parametrize(("left", "right"), [(475, -520), (455, -520), (526, -520)])
def test_a_sign_in_its_own_column(
    tmp_path: Path, dash: str, title: str, left: int, right: int
) -> None:
    def row(y: float, day: str, label: str, sign: str, amount: str) -> str:
        cells = sorted([(left, sign), (right, amount)], key=lambda cell: abs(cell[0]))
        return table_row(y, (40, day), (130, label), *(cell for cell in cells if cell[1]))

    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        row(740, "Date", "Libelle", title, "Montant"),
        row(720, "03/12/2026", "SALAIRE", "+", "1 850,00"),
        row(700, "14/12/2026", "LOYER", dash, "650,00"),
        row(680, "20/12/2026", "CAFE", dash, "4,10"),
    )

    assert _amounts(operations) == _sums("1850 -650 -4.10")


def test_the_detached_sign_of_a_balance(tmp_path: Path) -> None:
    (part,) = _read(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES, (-600, "Solde")),
        table_row(
            720, (40, "03/12/2026"), (130, "PRIME"), (_CREDIT, "25,00"), (545, "-"), (-600, "75,00")
        ),
        table_row(
            700, (40, "14/12/2026"), (130, "CAFE"), (_DEBIT, "4,10"), (545, "-"), (-600, "79,10")
        ),
    ).parts

    assert _amounts(list(part.operations)) == _sums("25 -4.10")
    assert part.closing == Decimal("-79.10")


# ─── Une ligne qui a son jour est une opération, même illisible ───────────────


@pytest.mark.parametrize("space", [12, 30])
@pytest.mark.parametrize(
    ("written", "amount", "doubts"),
    [
        ("650", "650", ()),
        ("650 EUR", "650", ()),
        ("650,-", "650", ()),
        ("650.-", "650", ()),
        ("650,0", "650", ()),
        # Six cent cinquante, ou six cent cinquante mille ? Les autres ont des centimes.
        ("650,000", "650", (LineDoubt.TWO_READINGS,)),
        ("650,00*", "650", ()),
        # Un renvoi, puis des lettres prises pour des chiffres dans un relevé numérisé.
        ("650,00 (1)", "?", (LineDoubt.NO_AMOUNT,)),
        ("6S0,00", "?", (LineDoubt.NO_AMOUNT,)),
        ("65O,00", "?", (LineDoubt.NO_AMOUNT,)),
    ],
)
def test_a_sum_written_unlike_the_others_keeps_its_operation(
    tmp_path: Path, written: str, amount: str, doubts: tuple[LineDoubt, ...], space: int
) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, f"{_PERIOD} (EUR)")),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "VIR SALAIRE"), (_CREDIT, "1 850,00")),
        table_row(720 - space, (40, "14/12/2026"), (130, "REMBOURSEMENT"), (_CREDIT, written)),
        table_row(720 - 2 * space, (40, "24/12/2026"), (130, "BOULANGERIE"), (_DEBIT, "4,10")),
    )

    assert _labels(operations) == ["VIR SALAIRE", "REMBOURSEMENT", "BOULANGERIE"]
    assert _amounts(operations) == _sums(f"1850 {amount} -4.10")
    assert operations[1].doubts == doubts


@pytest.mark.parametrize("space", [12, 20, 30])
@pytest.mark.parametrize(
    "written", ["-10 -20 -30 ?", "? -20 -30 -40", "-10 ? ? -40", "-10 -20 ? ?", "? ? -30 -40"]
)
def test_unreadable_sums_at_the_top_in_the_middle_or_at_the_bottom(
    tmp_path: Path, written: str, space: int
) -> None:
    sums = ["6S0,00" if one == "?" else f"{one[1:]},00" for one in written.split()]
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        *(
            table_row(720 - space * at, (40, f"0{at + 3}/12/2026"), (130, "CARTE"), (_DEBIT, one))
            for at, one in enumerate(sums)
        ),
        table_row(60, (40, "29/12/2026"), (130, "Banque Imaginaire"), (_CREDIT, "Page 1/1")),
    )

    assert _amounts(operations) == _sums(written)


@pytest.mark.parametrize("space", [12, 20, 30])
def test_only_the_first_sum_is_readable(tmp_path: Path, space: int) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, "1 850,00")),
        table_row(720 - space, (40, "14/12/2026"), (130, "LOYER"), (_DEBIT, "6S0,00")),
        table_row(720 - 2 * space, (40, "24/12/2026"), (130, "CAFE"), (_DEBIT, "4,l0")),
    )

    assert _labels(operations) == ["SALAIRE", "LOYER", "CAFE"]


def test_a_date_out_of_the_table_is_not_an_operation(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(800, (40, "29/12/2026"), (130, "Banque Imaginaire"), (_CREDIT, "2")),
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, "1 850,00")),
        table_row(700, (40, "14/12/2026"), (130, "LOYER"), (_DEBIT, "650,00")),
        table_row(60, (40, "29/12/2026"), (130, "Page"), (_CREDIT, "2")),
    )

    assert _labels(operations) == ["SALAIRE", "LOYER"]


@pytest.mark.parametrize(
    "written", ["3", "3/3", "Page 3", "123456", "0012 3456", "4,90 %", "31.12.2026"]
)
@pytest.mark.parametrize("is_alone", [True, False])
def test_a_number_out_of_the_table_is_not_a_sum(
    tmp_path: Path, written: str, is_alone: bool
) -> None:
    table = [
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, "1 850,00")),
        table_row(700, (40, "14/12/2026"), (130, "LOYER"), (_DEBIT, "650,00")),
    ]
    other = table_row(60, (40, "29/12/2026"), (130, "Banque Imaginaire"), (_CREDIT, written))
    pages = [table, [other]] if is_alone else [[*table, other]]
    path = write_pdf(tmp_path / "releve.pdf", *("\n".join(page) for page in pages))

    (part,) = read_statement(read_table_file(path, TODAY), TODAY).parts

    assert _labels(list(part.operations)) == ["SALAIRE", "LOYER"]


@pytest.mark.parametrize("space", [11, 20, 30])
def test_an_operation_whose_sum_is_not_written(tmp_path: Path, space: int) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, "1 850,00")),
        table_row(720 - space, (40, "10/12/2026"), (130, "CAFE"), (_DEBIT, "4,10")),
        table_row(720 - 2 * space, (40, "14/12/2026"), (130, "LOYER")),
        table_row(720 - 3 * space, (40, "24/12/2026"), (130, "CADEAUX")),
    )

    assert _labels(operations) == ["SALAIRE", "CAFE", "LOYER", "CADEAUX"]
    assert _amounts(operations) == _sums("1850 -4.10 ? ?")


def test_an_unreadable_sum_when_a_value_date_is_below_each_day(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(740, (40, "Buchung"), (130, "Verwendungszweck"), (_CREDIT, "Betrag")),
        table_row(720, (40, "03.12.2026"), (130, "Lastschrift"), (_CREDIT, "-85,00")),
        table_row(709, (40, "04.12.2026"), (130, "Stadtwerke")),
        table_row(690, (40, "07.12.2026"), (130, "Kartenzahlung"), (_CREDIT, "-4,10")),
        table_row(679, (40, "08.12.2026"), (130, "Baeckerei")),
        table_row(660, (40, "09.12.2026"), (130, "Dauerauftrag"), (_CREDIT, "-6S0,00")),
        table_row(649, (40, "10.12.2026"), (130, "Miete")),
    )

    assert _amounts(operations) == _sums("-85 -4.10 ?")
    assert _labels(operations)[1:] == ["Kartenzahlung Baeckerei", "Dauerauftrag Miete"]


def test_the_balance_is_readable_but_not_the_sum(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES, (-560, "Solde")),
        table_row(
            720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, "1 850,00"), (-560, "1 950,00")
        ),
        table_row(700, (40, "14/12/2026"), (130, "LOYER"), (_DEBIT, "6S0,00"), (-560, "1 300,00")),
        table_row(680, (40, "24/12/2026"), (130, "CAFE"), (_DEBIT, "4,10"), (-560, "1 295,90")),
    )

    assert _labels(operations) == ["SALAIRE", "LOYER", "CAFE"]
    assert _amounts(operations) == _sums("1850 ? -4.10")


def test_an_operation_without_its_day_below_an_unreadable_sum(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, "1 850,00")),
        table_row(700, (40, "14/12/2026"), (130, "LOYER"), (_DEBIT, "6S0,00")),
        table_row(680, (130, "BOULANGERIE"), (_DEBIT, "4,10")),
        table_row(660, (40, "24/12/2026"), (130, "CAFE"), (_DEBIT, "2,50")),
    )

    assert _labels(operations) == ["SALAIRE", "LOYER", "BOULANGERIE", "CAFE"]
    assert _days(operations)[1:3] == ["2026-12-14", "2026-12-14"]
    assert _amounts(operations) == _sums("1850 ? -4.10 -2.50")


@pytest.mark.parametrize("first", [True, False])
def test_a_page_where_no_sum_is_readable(tmp_path: Path, first: bool) -> None:
    readable = (
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, "1 850,00")),
        table_row(700, (40, "24/12/2026"), (130, "CAFE"), (_DEBIT, "2,50")),
    )
    other = (
        table_row(740, *_TITLES),
        table_row(720, (40, "14/12/2026"), (130, "REMBOURSEMENT"), (_CREDIT, "650,-")),
    )
    pages = (other, readable) if first else (readable, other)
    path = write_pdf(tmp_path / "releve.pdf", *("\n".join(page) for page in pages))

    (part,) = read_statement(read_table_file(path, TODAY), TODAY).parts

    assert {(one.label, one.amount) for one in part.operations} == {
        ("SALAIRE", Decimal(1850)),
        ("REMBOURSEMENT", Decimal(650)),
        ("CAFE", Decimal("-2.50")),
    }


# ─── Un jour illisible n'est pas celui du dessus ──────────────────────────────


@pytest.mark.parametrize("day", ["l4/12/2026", "14 12 2026", "14122026", "14/13/2026"])
def test_an_unreadable_day_is_not_the_one_above(tmp_path: Path, day: str) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, "1 850,00")),
        table_row(700, (40, day), (130, "LOYER"), (_DEBIT, "650,00")),
        table_row(680, (40, "24/12/2026"), (130, "BOULANGERIE"), (_DEBIT, "4,10")),
    )

    assert _days(operations) == ["2026-12-03", "None", "2026-12-24"]
    assert _labels(operations) == ["SALAIRE", "LOYER", "BOULANGERIE"]
    assert _amounts(operations) == _sums("1850 -650 -4.10")
    assert operations[1].doubts == (LineDoubt.NO_DAY,)


@pytest.mark.parametrize("label", ["l4/12/2026 LOYER", "Frais du mois"])
def test_a_label_that_starts_below_the_days(tmp_path: Path, label: str) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SALAIRE"), (_CREDIT, "1 850,00")),
        table_row(700, (40, label), (_DEBIT, "650,00")),
        table_row(680, (40, "24/12/2026"), (130, "BOULANGERIE"), (_DEBIT, "4,10")),
    )

    assert _days(operations) == ["2026-12-03", "None", "2026-12-24"]
    assert _labels(operations) == ["SALAIRE", label, "BOULANGERIE"]
    assert _amounts(operations) == _sums("1850 -650 -4.10")


def test_a_label_cut_at_the_end_of_its_line(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(740, (40, "Date"), (-200, "Montant"), (240, "Libelle")),
        table_row(720, (40, "03/12/2026"), (-200, "-650,00"), (240, "ABONNEMENT SUPER-")),
        table_row(700, (40, "14/12/2026"), (-200, "-4,10"), (240, "CAFE")),
        table_row(680, (40, "24/12/2026"), (-200, "-2,50"), (240, "PAIN")),
    )

    assert _days(operations) == ["2026-12-03", "2026-12-14", "2026-12-24"]
    assert _labels(operations) == ["ABONNEMENT SUPER", "CAFE", "PAIN"]
    assert _amounts(operations) == _sums("-650 -4.10 -2.50")


# ─── Des façons de dessiner un relevé ─────────────────────────────────────────


def test_letters_drawn_one_by_one(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        _spelled_row(740, (40, "DATE"), (130, "LIBELLE"), (400, "DEBIT"), (490, "CREDIT")),
        _spelled_row(728, (40, "03/12/2026"), (130, "VIR SALAIRE"), (490, "1 850,00")),
        _spelled_row(716, (40, "14/12/2026"), (130, "LOYER"), (400, "650,00")),
        _spelled_row(704, (40, "24/12/2026"), (130, "CAFE DU PORT"), (400, "4,10")),
    )

    assert _days(operations) == ["2026-12-03", "2026-12-14", "2026-12-24"]
    assert _labels(operations) == ["VIR SALAIRE", "LOYER", "CAFE DU PORT"]
    assert _amounts(operations) == _sums("1850 -650 -4.10")


def test_a_sum_written_a_little_lower_than_its_label(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(740, *_TITLES),
        table_row(720, (40, "03/12/2026"), (130, "SOCIÉTÉ"), (-490, "1")),
        table_row(717.5, (_CREDIT, "850,00")),
        table_row(700, (40, "14/12/2026"), (130, "LOYER"), (_DEBIT, "650,00")),
        table_row(680, (40, "24/12/2026"), (130, "MUTUELLE"), (_CREDIT, "23,45")),
    )

    assert _labels(operations) == ["SOCIÉTÉ", "LOYER", "MUTUELLE"]
    assert _amounts(operations) == _sums("1850 -650 23.45")


# ─── Un détail chiffré n'est pas une opération de plus ────────────────────────


@pytest.mark.parametrize(
    "detail",
    [
        "dont commission de change",
        "Dont frais :",
        "(y compris commission",
        "davon Gebuehr",
        "darin enthalten",
        "inkl. Entgelt",
        "incl. fee",
        "Including fee",
        "of which fee",
        "di cui commissione",
        "waarvan kosten",
        "incluye comision",
        "dos quais comissao",
        "varav avgift",
    ],
)
def test_a_detail_with_its_own_sum(tmp_path: Path, detail: str) -> None:
    operations = _operations(
        tmp_path,
        table_row(760, (40, _PERIOD)),
        table_row(740, *_TITLES),
        table_row(720, (40, "14/12/2026"), (130, "RETRAIT ETRANGER"), (_DEBIT, "51,00")),
        table_row(709, (130, detail), (_DEBIT, "1,00")),
        table_row(690, (40, "24/12/2026"), (130, "BOULANGERIE"), (_DEBIT, "4,10")),
    )

    assert _amounts(operations) == _sums("-51 -4.10")
    assert _labels(operations) == [f"RETRAIT ETRANGER {detail} 1,00", "BOULANGERIE"]


# ─── L'année d'un jour court ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "period",
    [
        "Statement 01 DEC 26 to 31 DEC 26",
        "Statement 1st Dec 26 - 31st Dec 26",
        "Releve du 1er dec. 26 au 31 dec. 26",
    ],
)
def test_the_year_of_a_period_in_two_digits(tmp_path: Path, period: str) -> None:
    operations = _operations(
        tmp_path,
        table_row(780, (40, period)),
        table_row(765, (40, "Rates effective 01/01/2026")),
        table_row(740, (40, "Date"), (130, "Details"), (-420, "Paid out"), (-520, "Paid in")),
        table_row(720, (40, "03 DEC"), (130, "SALARY"), (_CREDIT, "1,850.00")),
        table_row(700, (40, "14 DEC"), (130, "LANDLORD"), (_DEBIT, "650.00")),
    )

    assert _days(operations) == ["2026-12-03", "2026-12-14"]


def test_an_hour_after_a_day_is_not_its_year(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(780, (40, "Printed on 28 Dec 14:30, balances at 31/12/2026")),
        table_row(740, (40, "Date"), (130, "Details"), (-420, "Paid out"), (-520, "Paid in")),
        table_row(720, (40, "03 DEC"), (130, "SALARY"), (_CREDIT, "1,850.00")),
        table_row(700, (40, "14 DEC"), (130, "LANDLORD"), (_DEBIT, "650.00")),
    )

    assert _days(operations) == ["2026-12-03", "2026-12-14"]
