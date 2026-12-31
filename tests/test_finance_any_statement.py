"""N'importe quel relevé se lit sans rien demander : les mêmes opérations, écrites autrement.

Chaque présentation est celle d'une vraie famille de banques. Les noms et les montants sont
inventés.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pytest

from modules.finance_tracker.entities.bank_statement import (
    BalanceCheck,
    BankStatement,
    ColumnRole,
    LineDoubt,
)
from modules.finance_tracker.use_cases.find_sides import (
    choose_sides,
    side_of_section,
    side_said_in,
)
from modules.finance_tracker.use_cases.read_statement import read_statement
from shared.table_file import read_table_file
from tests._finance import TODAY
from tests._statement_shapes import MOVED, SHAPES, WRITTEN, Shape, Sheet, online_bank
from tests._statement_text import amounts, doubts, labels, only_part, read

_RIGHT, _WRONG = BalanceCheck.RIGHT, BalanceCheck.WRONG


def _read(path: Path) -> BankStatement:
    return read_statement(read_table_file(path, TODAY), TODAY)


def _asks_nothing(statement: BankStatement) -> bool:
    """Vrai si la personne n'a rien à répondre, ni à vérifier."""
    lines = [line for part in statement.parts for line in part.operations]
    asks = statement.asks_day_order or statement.asks_if_card
    return bool(lines) and not asks and not any(line.doubts for line in lines)


# ─── Du fichier aux opérations ────────────────────────────────────────────────


@pytest.mark.parametrize("shape", SHAPES.values(), ids=SHAPES)
def test_the_same_operations_whatever_the_layout(tmp_path: Path, shape: Shape) -> None:
    statement = _read(shape.write(tmp_path / "releve.pdf"))
    (part,) = statement.parts
    assert sorted((line.day, line.amount) for line in part.operations) == sorted(
        (one.day, one.value) for one in shape.operations
    )
    assert _asks_nothing(statement)
    assert (part.check is _RIGHT) is shape.is_proven


@pytest.mark.parametrize("opening", ["120,50", "-613,20"])
def test_a_frame_with_a_date_above_the_real_table(tmp_path: Path, opening: str) -> None:
    """Le cadre « Date, N° de RIB, Période, Montant » n'est pas le tableau des opérations."""
    statement = _read(online_bank(tmp_path / "releve.pdf", opening))
    (part,) = statement.parts
    assert [line.amount for line in part.operations] == [one.value for one in WRITTEN]
    assert _asks_nothing(statement)
    assert (part.check, part.currency) == (_RIGHT, "EUR")
    assert part.closing == Decimal(opening.replace(",", ".")) + MOVED


def test_the_sections_of_a_statement_give_the_side(tmp_path: Path) -> None:
    """États-Unis : tout est positif, seul le titre de la rubrique dit le sens."""
    sheet = Sheet()
    sheet.add((50, "Statement period 05/01/2026 - 05/31/2026"))
    for title, is_in in (("Deposits and Additions", True), ("Withdrawals and Other Debits", False)):
        sheet.add((50, title), gap=26)
        sheet.add((50, "Date"), (120, "Description"), (500, "Amount"))
        for one in WRITTEN:
            if (one.value > 0) is is_in:
                sheet.add((50, f"{one.day:%m/%d}"), (120, "MARTIN"), (-545, f"{abs(one.value):,}"))
    statement = _read(sheet.write(tmp_path / "releve.pdf"))
    (part,) = statement.parts
    assert sorted(line.amount or 0 for line in part.operations) == sorted(
        one.value for one in WRITTEN
    )
    assert _asks_nothing(statement)


def test_two_tables_with_other_titles_on_the_same_page(tmp_path: Path) -> None:
    """Le détail de la carte remplace sa somme : ses achats ne comptent qu'une fois."""
    sheet = Sheet()
    sheet.add((50, "Date"), (120, "Libelle"), (370, "Valeur"), (440, "Debit"), (520, "Credit"))
    sheet.add((120, "ANCIEN SOLDE AU 30/11/2026"), (-545, "100,00"))
    sheet.add((50, "03/12/2026"), (120, "SALAIRE"), (370, "03/12/2026"), (-545, "1 850,00"))
    sheet.add((50, "14/12/2026"), (120, "LOYER"), (370, "14/12/2026"), (-465, "650,00"))
    sheet.add(
        (50, "28/12/2026"), (120, "PAIEMENTS PAR CARTE"), (370, "28/12/2026"), (-465, "16,10")
    )
    sheet.add((120, "NOUVEAU SOLDE AU 28/12/2026"), (-545, "1 283,90"))
    sheet.add((50, "RELEVE DE VOTRE CARTE"), gap=30)
    sheet.add((50, "Date"), (120, "Commerce"), (500, "Montant"))
    sheet.add((50, "20/12/2026"), (120, "BOULANGERIE"), (-545, "4,10"))
    sheet.add((50, "24/12/2026"), (120, "LIBRAIRIE"), (-545, "12,00"))
    statement = _read(sheet.write(tmp_path / "releve.pdf"))
    (part,) = statement.parts
    assert (labels(part), part.check) == (["SALAIRE", "LOYER", "BOULANGERIE", "LIBRAIRIE"], _RIGHT)
    assert amounts(part) == ["1850.00", "-650.00", "-4.10", "-12.00"]


def test_a_layout_iris_misreads_is_never_said_to_be_right(tmp_path: Path) -> None:
    """Deux chèques côte à côte sur une ligne : il en manque un, et le contrôle le voit."""
    sheet = Sheet()
    for sentence in ("Beginning balance 500.00", "Ending balance 365.00"):
        sheet.add((50, sentence))
    sheet.add((50, "Date"), (120, "Amount"), (200, "Description"), gap=26)
    sheet.add((50, "05/04/2026"), (-160, "25.00"), (200, "PURCHASE MARTIN"))
    sheet.add((50, "Checks"), gap=26)
    head = ((0, "Date"), (60, "Check number"), (150, "Amount"))
    sheet.add(*((x + shift, text) for shift in (50, 300) for x, text in head))
    row = ((50, "05/06/2026"), (110, "101"), (-235, "50.00"))
    sheet.add(*row, (300, "05/11/2026"), (360, "102"), (-485, "60.00"))
    parts = _read(sheet.write(tmp_path / "releve.pdf")).parts
    assert all(part.check is not _RIGHT for part in parts)


# ─── Un seul intitulé, plusieurs lectures ─────────────────────────────────────


def test_the_words_give_the_side_when_nothing_is_signed() -> None:
    part = only_part("""
        Date;Libellé;Montant
        03/12/2026;VIREMENT RECU MARTIN;350,00
        14/12/2026;RETRAIT DAB;60,00
        20/12/2026;MARTIN;12,00
    """)
    assert amounts(part) == ["350.00", "-60.00", "12.00"]
    assert doubts(part) == [(), (), (LineDoubt.NO_SIGN,)]


def test_the_balances_win_over_a_word() -> None:
    """« SALAIRE » entre presque toujours : ici, c'est celui que la personne verse."""
    part = only_part("""
        Date;Libellé;Montant
        ;Ancien solde au 30/11/2026;1000,00
        03/12/2026;SALAIRE EMPLOYE DE MAISON;300,00
        14/12/2026;MARTIN;50,00
        ;Nouveau solde au 28/12/2026;750,00
    """)
    assert (amounts(part), part.check) == (["-300.00", "50.00"], _RIGHT)
    assert doubts(part) == [(), ()]


def test_the_title_of_a_day_is_not_an_operation() -> None:
    part = only_part("""
        Date;Libellé;Montant
        03/12/2026;Solde du jour : 1 950,00 €;
        03/12/2026;SALAIRE;1850,00
        14/12/2026;SOLDE LOYER;
        14/12/2026;LOYER;-650,00
    """)
    # Sans aucune somme écrite, « SOLDE LOYER » reste à vérifier : il ne disparaît pas.
    assert labels(part) == ["SALAIRE", "SOLDE LOYER", "LOYER"]


def test_a_second_column_named_amount_is_the_balance() -> None:
    statement = read("""
        Description;Date;Incoming;Outgoing;Amount
        CAFE;29/12/2026;;-4,10;1060,90
        LIBRAIRIE;28/12/2026;;-15,00;1065,00
        HOTEL;28/12/2026;;-120,00;1080,00
        LOYER;14/12/2026;;-650,00;1200,00
        SALAIRE;03/12/2026;1850,00;;1850,00
    """)
    (part,) = statement.parts
    assert [column.role for column in statement.columns][-1] is ColumnRole.BALANCE
    assert (amounts(part), part.check) == (
        ["1850.00", "-650.00", "-120.00", "-15.00", "-4.10"],
        _RIGHT,
    )


# ─── Le sens de l'argent ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("label", "side"),
    [
        ("RETRAIT DAB 10/05 GARE", -1),
        ("CARTE 02/05 BOULANGERIE", -1),
        ("PRLV SEPA ENERGIE", -1),
        ("VIR RECU DE MARTIN", 1),
        ("FRAIS SUR VIREMENT RECU", -1),
        ("REMISE DE CHEQUES", 1),
        ("AVOIR CARTE MAGASIN", 1),
        ("SALARY DECEMBER", 1),
        ("ATM WITHDRAWAL", -1),
        ("GEHALT DEZEMBER", 1),
        ("BARGELDAUSZAHLUNG", -1),
        ("NOMINA DICIEMBRE", 1),
        ("PRELIEVO BANCOMAT", -1),
        # Rien ne dit qui a payé l'autre.
        ("VIR SEPA MARTIN", 0),
        ("VIR MARTIN LOYER", 0),
        ("", 0),
    ],
)
def test_the_side_said_by_the_words(label: str, side: int) -> None:
    assert side_said_in(label) == side


@pytest.mark.parametrize(
    ("title", "side"),
    [
        ("Virements reçus", 1),
        ("Virements émis", -1),
        ("Paiements par carte", -1),
        ("Deposits and Additions", 1),
        ("ATM & Debit Card Withdrawals", -1),
        ("Debit card purchases", -1),
        # Un achat, ou ce que la personne rembourse à sa carte.
        ("Credit card payments", 0),
        ("Gutschriften", 1),
        # Un marchand, un compte, ou les deux sens à la fois.
        ("Remise en forme Martin", 0),
        ("Compte courant", 0),
        ("Débits et crédits", 0),
        ("", 0),
    ],
)
def test_the_side_said_by_a_section(title: str, side: int) -> None:
    assert side_of_section(title) == side


def _sides(sums: Sequence[str], said: Sequence[int], moved: str) -> list[int]:
    return list(choose_sides([Decimal(one) for one in sums], said, Decimal(moved)))


@pytest.mark.parametrize(
    ("sums", "said", "moved", "sides"),
    [
        # 350,00 - 61,37 = 288,63 : un seul choix y mène.
        (["350.00", "61.37"], [0, 0], "288.63", [1, -1]),
        # Tout sort, même sans aucun mot connu.
        (["10.00"] * 40, [0] * 40, "-400.00", [-1] * 40),
        # Un mot s'est trompé.
        (["300.00", "50.00"], [1, -1], "-350.00", [-1, -1]),
        # Deux montants égaux, un seul entre : rien ne dit lequel.
        (["10.00", "10.00", "3.33"], [0, 0, 0], "3.33", []),
        # Aucun choix ne tombe juste.
        (["10.00", "5.00"], [0, 0], "7.00", []),
    ],
)
def test_the_only_choice_that_leads_to_the_balance(
    sums: Sequence[str], said: Sequence[int], moved: str, sides: Sequence[int]
) -> None:
    assert _sides(sums, said, moved) == sides


def test_too_many_choices_would_be_right_by_chance() -> None:
    """Quinze petits montants inconnus : plusieurs milliers de choix pour quelques euros."""
    sums = [f"{at}.{at:02}" for at in range(1, 16)]
    assert _sides(sums, [0] * 15, "3.03") == []
