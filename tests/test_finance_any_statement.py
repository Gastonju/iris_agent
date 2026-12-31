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


def test_the_day_is_written_beside_the_balance_of_the_evening(tmp_path: Path) -> None:
    """« 03/12/2026 | Solde du jour | 1 950,00 », puis les opérations de ce jour, sans date."""
    sheet = Sheet()
    sheet.add((50, "Date"), (120, "Libelle"), (-545, "Montant"), gap=18)
    for day, balance, lines in (
        ("03/12/2026", "1 950,00", (("SALAIRE", "+1 850,00"), ("CHEQUE 0001234", "-12,00"))),
        ("14/12/2026", "1 300,00", (("LOYER", "-650,00"), ("TOTAL ENERGIES RELAIS", "-45,00"))),
        ("28/12/2026", "1 284,00", (("LIBRAIRIE", "-16,00"),)),
    ):
        sheet.add((50, day), (120, "Solde du jour"), (-545, balance), gap=24)
        for label, amount in lines:
            sheet.add((120, label), (-545, amount), gap=14)
    (part,) = _read(sheet.write(tmp_path / "releve.pdf")).parts
    assert [(line.day.day if line.day else 0, line.label) for line in part.operations] == [
        (3, "SALAIRE"),
        (3, "CHEQUE 0001234"),
        (14, "LOYER"),
        (14, "TOTAL ENERGIES RELAIS"),
        (28, "LIBRAIRIE"),
    ]
    assert amounts(part) == ["1850.00", "-12.00", "-650.00", "-45.00", "-16.00"]


def test_the_end_of_a_label_may_begin_with_a_date(tmp_path: Path) -> None:
    """« 02/12/26 14:32 GARE », sous un libellé, n'est ni une opération, ni le jour d'une autre."""
    sheet = Sheet()
    sheet.add((50, "Date"), (120, "Libelle"), (-545, "Montant"), gap=18)
    sheet.add((120, "Ancien solde au 30/11/2026"), (-545, "100,00"))
    sheet.add((50, "03/12/2026"), (120, "CARTE BOULANGERIE"), (-545, "-12,50"))
    sheet.add((120, "02/12/26 14:32 GARE"), gap=9)
    sheet.add((120, "PRLV LOYER"), (-545, "-61,37"))
    sheet.add((50, "07/12/2026"), (120, "TOTAL GARAGE"), (-545, "-45,10"))
    sheet.add((120, "VIR RECU MARTIN"), (-545, "850,00"))
    # Le montant est au bout de la dernière ligne du libellé.
    sheet.add((50, "14/12/2026"), (120, "CARTE LIBRAIRIE"))
    sheet.add((120, "12/12/26 09:10 VILLE"), (-545, "-20,00"), gap=9)
    sheet.add((120, "Nouveau solde au 28/12/2026"), (-545, "811,03"))
    (part,) = _read(sheet.write(tmp_path / "releve.pdf")).parts
    assert [(line.day.day if line.day else 0, line.label) for line in part.operations] == [
        (3, "CARTE BOULANGERIE 02/12/26 14:32 GARE"),
        (3, "PRLV LOYER"),
        (7, "TOTAL GARAGE"),
        (7, "VIR RECU MARTIN"),
        (14, "CARTE LIBRAIRIE 12/12/26 09:10 VILLE"),
    ]
    assert amounts(part) == ["-12.50", "-61.37", "-45.10", "850.00", "-20.00"]
    assert (part.check, doubts(part)) == (_RIGHT, [()] * 5)


@pytest.mark.parametrize("carried", ["A reporter", "Suma y sigue", "A riportare"])
def test_the_sum_of_a_page_is_not_an_operation(tmp_path: Path, carried: str) -> None:
    sheet = Sheet()
    sheet.add((50, "Date"), (120, "Libelle"), (-545, "Montant"), gap=18)
    sheet.add((50, "03/12/2026"), (120, "NEW BALANCE CENTRE"), (-545, "-12,50"))
    sheet.add((50, "04/12/2026"), (120, "VIR RECU MARTIN"), (-545, "50,00"))
    sheet.add((120, "PRLV LOYER"), (-545, "-20,00"))
    sheet.add((50, "05/12/2026"), (120, "CARTE LIBRAIRIE"), (-545, "-16,00"))
    sheet.add((120, carried), (-545, "1,50"))
    (part,) = _read(sheet.write(tmp_path / "releve.pdf")).parts
    assert [line.day.day for line in part.operations if line.day] == [3, 4, 4, 5]
    assert amounts(part) == ["-12.50", "50.00", "-20.00", "-16.00"]


def test_a_letter_a_little_farther_than_the_others_still_gives_the_side(tmp_path: Path) -> None:
    """Un « 1 » est plus étroit : la lettre de cette ligne ne fait pas une colonne de plus."""
    sheet = Sheet()
    sheet.add((50, "Date"), (120, "Libelle"), (505, "Montant"), (544, "Sens"), gap=18)
    for day, label, amount, side in (
        ("03/12/2026", "CARTE BOULANGERIE", "112,50", "D"),
        ("04/12/2026", "VIR RECU MARTIN", "912,44", "C"),
        ("05/12/2026", "CARTE GARE", "0,91", "D"),
        ("07/12/2026", "PRLV LOYER", "700,00", "D"),
        ("14/12/2026", "CARTE LIBRAIRIE", "148,06", "D"),
    ):
        sheet.add((50, day), (120, label), (-533, amount), (557, side))
    statement = _read(sheet.write(tmp_path / "releve.pdf"))
    (part,) = statement.parts
    assert amounts(part) == ["-112.50", "912.44", "-0.91", "-700.00", "-148.06"]
    assert doubts(part) == [()] * 5


def test_a_statement_written_like_a_typewriter(tmp_path: Path) -> None:
    """Un espace y est aussi large qu'une lettre : il ne sépare pas deux colonnes."""
    sheet = Sheet()
    sheet.add(
        (50, "Date"), (120, "Value date"), (200, "Description"), (390, "Amount (GBP)"), gap=18
    )
    for day, value, label, amount in (
        ("03 DEC 26", "04 DEC 26", "CARD PAYMENT BAKERY", "-  12.50"),
        ("04 DEC 26", "05 DEC 26", "DIRECT DEBIT ENERGY", "- 161.37"),
        ("07 DEC 26", "08 DEC 26", "BANK CREDIT MARTIN", "+ 911.90"),
        ("14 DEC 26", "15 DEC 26", "CASH WITHDRAWAL STATION", "- 700.00"),
    ):
        sheet.add((50, day), (120, value), (200, label), (400, amount))
    (part,) = _read(sheet.write(tmp_path / "releve.pdf", font="Courier")).parts
    assert [line.day.day for line in part.operations if line.day] == [3, 4, 7, 14]
    assert labels(part)[0] == "CARD PAYMENT BAKERY"
    assert amounts(part) == ["-12.50", "-161.37", "911.90", "-700.00"]


# ─── Rien de faux n'est dit juste ─────────────────────────────────────────────


def test_the_day_of_value_is_never_an_amount() -> None:
    """« 04.12.26 », sous « Valeur », se lirait 41 226 ; les montants sont sous « Sens »."""
    part = only_part("""
        Date;Valeur;Libellé;Sens;Montant
        03.12.26;04.12.26;SALAIRE;+1850,00;
        05.12.26;05.12.26;RETRAIT DAB;-60,00;
        14.12.26;15.12.26;PRLV LOYER;-650,00;
    """)
    assert amounts(part) == ["1850.00", "-60.00", "-650.00"]


def test_balances_prove_columns_without_a_known_title() -> None:
    part = only_part("""
        Date;Libellé;Montant;(EUR)
        ;Ancien solde au 30/11/2026;;+100,00
        03/12/2026;CARTE BOULANGERIE;;-12,50
        04/12/2026;VIR MARTIN;;+61,37
        ;Nouveau solde au 28/12/2026;;+148,87
    """)
    assert (amounts(part), part.check) == (["-12.50", "61.37"], _RIGHT)


def test_words_do_not_prove_columns_that_the_balances_deny() -> None:
    """Sept libellés sur huit sont d'accord, mais le compte est faux : la personne choisit."""
    statement = read("""
        Date;Libellé;;Montant;Sens
        ;Ancien solde au 30/11/2026;+100,00;;
        03/12/2026;CARTE BOULANGERIE;-12,50;;
        04/12/2026;PRLV ENERGIE;-61,37;;
        05/12/2026;VIR RECU MARTIN;+1912,44;;
        07/12/2026;VIR EMIS DURAND;-700,00;;
        08/12/2026;CARTE LIBRAIRIE;-48,06;;
        09/12/2026;PRLV TELEPHONE;-29,90;;
        10/12/2026;RETRAIT DAB;-60,00;;
        11/12/2026;CARTE GARE;;0,91;D
        ;Nouveau solde au 28/12/2026;+1099,70;;
    """)
    assert statement.parts == ()


def test_an_account_is_not_the_detail_of_a_payment_by_card() -> None:
    """Deux versements sur le livret font la même somme qu'un achat : ce sont deux comptes."""
    statement = read("""
        Compte courant n° 00012345678
        Date;Libellé;Montant
        ;Ancien solde au 30/11/2026;1000,00
        03/12/2026;SALAIRE;+1850,00
        14/12/2026;CARTE MAGASIN;-200,00
        ;Nouveau solde au 28/12/2026;2650,00
        Livret A n° 00087654321
        Date;Opération;Montant
        ;Ancien solde au 30/11/2026;500,00
        05/12/2026;VERSEMENT;+100,00
        12/12/2026;VERSEMENT;+100,00
        ;Nouveau solde au 28/12/2026;700,00
    """)
    assert [amounts(part) for part in statement.parts] == [
        ["1850.00", "-200.00"],
        ["100.00", "100.00"],
    ]


def test_purchases_in_dollars_are_not_the_detail_of_a_payment_in_euros() -> None:
    statement = read("""
        Compte n° 00012345678
        Date;Libellé;Montant;Devise
        03/12/2026;SALAIRE;1850,00;EUR
        14/12/2026;CARTE HOTEL;-120,00;EUR
        Compte n° 00087654321
        Date;Opération;Montant;Devise
        05/12/2026;RESTAURANT;-80,00;USD
        12/12/2026;TAXI;-40,00;USD
    """)
    assert [(part.currency, amounts(part)) for part in statement.parts] == [
        ("EUR", ["1850.00", "-120.00"]),
        ("USD", ["-80.00", "-40.00"]),
    ]


def test_a_missing_line_is_not_hidden_by_a_word_that_seems_wrong() -> None:
    """Il manque 100,00 : dire que ce retrait de 50,00 est entré tomberait juste, à tort."""
    part = only_part("""
        Date;Libellé;Montant
        ;Ancien solde au 30/11/2026;1000,00
        03/12/2026;SALAIRE;1850,00
        05/12/2026;RETRAIT DAB;50,00
        14/12/2026;PRLV LOYER;650,00
        ;Nouveau solde au 28/12/2026;2250,00
    """)
    assert part.check is not _RIGHT
    # C'est la seule ligne à vérifier : si son mot dit vrai, l'écart est ce qui manque.
    assert (part.gap, amounts(part)[1]) == (Decimal(100), "-50.00")
    assert doubts(part) == [(), (LineDoubt.ONLY_WORDS,), ()]


def test_a_total_is_forgotten_but_not_an_operation_of_the_same_amount() -> None:
    """« 3I/12/2026 » est un jour illisible : cette ligne se vérifie, même si elle tombe juste."""
    text = """
        Date;Libellé;Montant
        03/12/2026;SALAIRE;1500,00
        05/12/2026;LOYER;-800,00
        {day};{label};700,00
    """
    assert len(only_part(text.format(day="3I/12/2026", label="LIVRET")).operations) == 3
    assert len(only_part(text.format(day="", label="VIR LIVRET")).operations) == 3
    assert len(only_part(text.format(day="", label="A votre crédit")).operations) == 2


@pytest.mark.parametrize("title", ["Electronic Payments", "Chèques", "Opérations par carte"])
def test_a_section_that_says_no_side_does_not_keep_the_one_before(title: str) -> None:
    part = only_part(f"""
        Date;Libellé;Montant
        Virements reçus;;
        13/12/2026;MARTIN;1850,00
        {title};;
        14/12/2026;DURAND;61,37
    """)
    assert (amounts(part)[0], doubts(part)) == ("1850.00", [(), (LineDoubt.NO_SIGN,)])


def test_the_end_of_a_label_is_not_a_section() -> None:
    part = only_part("""
        Date;Libellé;Montant
        13/12/2026;VIR MARTIN;50,00
        ;Remboursement;
        14/12/2026;DURAND;80,00
    """)
    assert labels(part) == ["VIR MARTIN Remboursement", "DURAND"]
    assert doubts(part) == [(LineDoubt.NO_SIGN,)] * 2


def test_operations_to_come_under_their_own_title_are_left_out() -> None:
    part = only_part("""
        Date;Libellé;Montant
        13/12/2026;MARTIN;-50,00
        14/12/2026;DURAND;80,00

        Opérations à venir;;
        28/12/2026;LOYER;-650,00
    """)
    assert (labels(part), part.skipped) == (["MARTIN", "DURAND"], 1)


# ─── Un seul intitulé, plusieurs lectures ─────────────────────────────────────


def test_the_words_give_the_side_when_nothing_is_signed() -> None:
    """Sans solde pour les prouver, la personne les vérifie : un seul clic suffit."""
    part = only_part("""
        Date;Libellé;Montant
        03/12/2026;VIREMENT RECU MARTIN;350,00
        14/12/2026;RETRAIT DAB;60,00
        20/12/2026;MARTIN;12,00
    """)
    assert amounts(part) == ["350.00", "-60.00", "12.00"]
    assert doubts(part) == [(LineDoubt.ONLY_WORDS,)] * 2 + [(LineDoubt.NO_SIGN,)]


def test_the_balances_say_what_the_words_do_not() -> None:
    """« SALAIRE EMPLOYE » est reçu, ou c'est celui que la personne verse."""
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
        ("VIR EMIS REMBOURSEMENT PAUL", -1),
        ("PRLV REMBOURSEMENT PRET 0012", -1),
        ("REMBOURSEMENT FRAIS", 1),
        ("ATM FEE REFUND", 1),
        ("ATM CASH DEPOSIT", 1),
        ("COMMISSION RECUE", 1),
        ("REJET PRLV SEPA ENERGIE", 1),
        ("CARTE HOME DEPOT 4421", -1),
        ("ABONO MENSUAL GIMNASIO", -1),
        ("NOMINA DICIEMBRE", 1),
        ("PRELIEVO BANCOMAT", -1),
        # Rien ne dit qui a payé l'autre.
        ("VIR SEPA MARTIN", 0),
        ("VIR MARTIN LOYER", 0),
        ("VIR REMBOURSEMENT PAUL", 0),
        ("VIR EMPLOYEUR NOTE DE FRAIS", 0),
        ("VIR SALAIRE NOUNOU", 0),
        ("DEPOT DE GARANTIE", 0),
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
        # Une rubrique qui ne le dit pas, ou qui dit les deux.
        ("Chèques", 0),
        ("Débits et crédits", 0),
        # Un marchand, ou un compte.
        ("Remise en forme Martin", None),
        ("Livret A", None),
        ("", None),
    ],
)
def test_the_side_said_by_a_section(title: str, side: int | None) -> None:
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
        # Un mot se trompe, ou il manque une ligne : la personne le dira.
        (["300.00", "50.00"], [1, -1], "-350.00", [0, -1]),
        (["300.00", "300.00"], [1, 1], "0.00", []),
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
