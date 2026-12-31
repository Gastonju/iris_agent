"""Relevés de compte : les banques de plusieurs pays, ce qui se lit de deux façons, et les pièges.

Chaque montant attendu est calculé à la main, à partir du relevé écrit juste au-dessus.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from modules.finance_tracker.entities.bank_statement import (
    BalanceCheck,
    BankStatement,
    ColumnRole,
    LineDoubt,
    StatementPart,
)
from modules.finance_tracker.use_cases.read_statement import read_statement
from modules.finance_tracker.use_cases.read_surroundings import LineKind, kind_of_line
from shared.table_cells import Habits
from shared.table_file import read_table_file
from tests._bank_files import BANK_FILES, ExpectedPart, write_workbook
from tests._finance import TODAY
from tests._statement_text import amounts as _amounts
from tests._statement_text import days as _days
from tests._statement_text import doubts as _doubts
from tests._statement_text import labels as _labels
from tests._statement_text import only_part as _only_part
from tests._statement_text import read as _read

_DAY, _LABEL, _AMOUNT = ColumnRole.DAY, ColumnRole.LABEL, ColumnRole.AMOUNT
_BALANCE, _IGNORED = ColumnRole.BALANCE, ColumnRole.IGNORED
_RIGHT, _WRONG, _IMPOSSIBLE = BalanceCheck.RIGHT, BalanceCheck.WRONG, BalanceCheck.IMPOSSIBLE
# Des intitulés qu'Iris ne connaît pas, et une seule façon de les lire : la personne la donne.
_GREEK = """
Ημερομηνία;Περιγραφή;Ποσό;Υπόλοιπο
24/12/2026;ΦΟΥΡΝΟΣ;-4,10;195,90
03/12/2026;ΜΙΣΘΟΣ;100,00;200,00
"""
_GREEK_ROLES = (_DAY, _LABEL, _AMOUNT, _BALANCE)


# ─── Les banques ──────────────────────────────────────────────────────────────


def _read_bank(name: str, folder: Path) -> BankStatement:
    """Lit l'un des relevés inventés, à partir d'un vrai fichier."""
    file = BANK_FILES[name]
    path = folder / "releve.csv"
    path.write_bytes(file.text.encode(file.encoding))
    return read_statement(read_table_file(path), TODAY)


def _as_expected(part: StatementPart) -> ExpectedPart:
    """Un compte lu, écrit comme ce qu'on en attend."""
    return ExpectedPart(
        tuple(zip(_days(part), _amounts(part), strict=True)),
        part.name,
        part.currency,
        part.check,
        None if part.closing is None else str(part.closing),
        None if part.closing_day is None else str(part.closing_day),
        part.skipped,
    )


@pytest.mark.parametrize("name", BANK_FILES)
def test_the_same_code_reads_every_bank(name: str, tmp_path: Path) -> None:
    statement = _read_bank(name, tmp_path)
    assert tuple(map(_as_expected, statement.parts)) == BANK_FILES[name].parts
    assert not statement.asks_day_order
    assert not any(doubts for part in statement.parts for doubts in _doubts(part))


@pytest.mark.parametrize(
    ("name", "label"),
    [
        # Écrit sur plusieurs lignes, avec des espaces à la fin de chacune.
        ("Crédit Agricole", "VIREMENT EN VOTRE FAVEUR EXEMPLE SAS"),
        # Avec qui, puis quoi, puis le genre de l'opération.
        ("Sparkasse", "BEISPIEL GMBH LOHN GEHALT GEHALT NOVEMBER"),
        ("LHV", "Näidis OÜ Töötasu"),
        # Le nom est aussi dans le texte : il n'est pas répété.
        ("Swedbank", "'000000******0000 02.12.26 SADAMA PAGAR"),
        ("Société Générale", "VIR RECU 0000 DE: EXEMPLE SAS MOTIF: SALAIRE"),
        # Sans intitulés, le libellé est la colonne qui change le plus.
        ("BNP Paribas", "VIR SEPA RECU /DE EXEMPLE SAS /MOTIF SALAIRE"),
        # Ni le classement de la banque, ni le titulaire, ni le nom du compte.
        ("N26 en allemand", "Beispiel GmbH Gehalt"),
        ("KBC", "OVERSCHRIJVING LOON"),
        ("UBS en français", "Virement EXEMPLE SA SALAIRE"),
        ("Raiffeisen en Hongrie", "MINTA KFT BÉR"),
    ],
)
def test_the_label_gathers_what_the_bank_says(name: str, label: str, tmp_path: Path) -> None:
    assert _read_bank(name, tmp_path).parts[0].operations[0].label == label


def test_a_label_on_several_lines_keeps_its_words_apart(tmp_path: Path) -> None:
    text = 'Date;Libellé;Débit\r\n24/12/2026;"PAIEMENT PAR CARTE\r\nX1234 BOULANGERIE";4,10\r\n'
    (tmp_path / "releve.csv").write_bytes(text.encode("cp1252"))
    _, line = read_table_file(tmp_path / "releve.csv")
    assert str(line[1]).split() == ["PAIEMENT", "PAR", "CARTE", "X1234", "BOULANGERIE"]


def test_a_workbook_with_real_dates_and_numbers(tmp_path: Path) -> None:
    rows = [
        ["Compte n° 00012345678"],
        ["Date", "Libellé", "Montant", "Solde"],
        [date(2026, 12, 3), "VIR EXEMPLE SAS", 1200.0, 1200.0],
        # Ce qu'un tableur écrit vraiment pour -12,34 puis pour 1 200,00 - 12,34 - 0,10.
        [date(2026, 12, 4), "EPICERIE DES LILAS", -12.340000000000002, 1187.66],
        [date(2026, 12, 5), "CAFE DU PORT", -0.1, 1187.5600000000002],
    ]
    path = write_workbook(tmp_path / "releve.xlsx", rows)
    (part,) = read_statement(read_table_file(path), TODAY).parts
    assert _days(part) == ["2026-12-03", "2026-12-04", "2026-12-05"]
    assert _amounts(part) == ["1200", "-12.34", "-0.1"]
    assert (part.name, part.check) == ("Compte n° 00012345678", _RIGHT)
    assert part.closing == Decimal("1187.56")


# ─── Les colonnes ─────────────────────────────────────────────────────────────


def test_unknown_titles_are_explained_by_the_person() -> None:
    asked = _read(_GREEK)
    assert asked.parts == ()
    assert [column.title for column in asked.columns] == _GREEK.split()[0].split(";")
    assert asked.columns[2].samples == ("-4,10", "100,00")
    # Ce que le contenu laisse deviner est déjà rempli.
    assert [column.role for column in asked.columns] == [_DAY, _LABEL, _AMOUNT, _IGNORED]

    answered = _read(_GREEK, roles=_GREEK_ROLES)
    (part,) = answered.parts
    assert (_days(part), _amounts(part)) == (["2026-12-03", "2026-12-24"], ["100.00", "-4.10"])
    # 200,00 après le salaire, puis 200,00 - 4,10.
    assert (part.check, part.closing) == (_RIGHT, Decimal("195.90"))
    assert answered.layout.roles == _GREEK_ROLES


def test_a_remembered_layout_is_not_explained_twice() -> None:
    layout = _read(_GREEK, roles=_GREEK_ROLES).layout
    following = _GREEK.replace("ΦΟΥΡΝΟΣ;-4,10;195,90", "ΚΑΦΕΣ;-2,00;198,00")
    statement = _read(following, layouts=(layout,))
    assert _amounts(statement.parts[0]) == ["100.00", "-2.00"]
    assert statement.layout == layout


def test_what_the_person_chooses_now_wins_over_what_was_remembered() -> None:
    layout = _read(_GREEK, roles=(_DAY, _LABEL, _BALANCE, _AMOUNT)).layout
    (part,) = _read(_GREEK, layouts=(layout,), roles=_GREEK_ROLES).parts
    assert _amounts(part) == ["100.00", "-4.10"]


def test_columns_in_another_order_are_another_layout() -> None:
    first = _read("Date;Libellé;Montant\n24/12/2026;CAFE;-4,10")
    second = _read("Montant;Date;Libellé\n-4,10;24/12/2026;CAFE", layouts=(first.layout,))
    assert second.layout.signature != first.layout.signature
    assert [part.operations for part in second.parts] == [part.operations for part in first.parts]


def test_a_signature_depends_on_the_titles_alone() -> None:
    first = _read("Date;Libellé;Montant au 24/12/2026\n24/12/2026;LOYER;-650,00").layout.signature
    second = _read("Date;Libellé;Montant au 05/01/2027\n03/01/2027;CAFE;12,00").layout.signature
    assert first == second
    # Un point-virgule de trop au bout des lignes ne change rien.
    longer = _read("Date;Libellé;Montant au 05/01/2027;\n03/01/2027;CAFE;12,00;").layout.signature
    assert longer == first
    # Une empreinte : ni compte, ni montant, ni même un intitulé ne s'y lit.
    assert len(first) == 32 and set(first) <= set("0123456789abcdef")


def test_a_text_that_never_changes_is_a_label_for_want_of_another() -> None:
    """Le nom du titulaire, ou celui du compte, répété sur chaque ligne."""
    lines = (("03", "SALAIRE", "100,00"), ("04", "CAFE", "-4,10"), ("05", "LOYER", "-20,00"))
    both = "\n".join(f"{day}/12/2026;JEAN EXEMPLE;{label};{sum_}" for day, label, sum_ in lines)
    for titles in ("Nom;Libellé", "Libellé;Détails"):
        part = _only_part(f"Date;{titles};Montant\n{both}")
        assert _labels(part) == ["SALAIRE", "CAFE", "LOYER"], titles
    alone = "\n".join(f"{day}/12/2026;JEAN EXEMPLE;{sum_}" for day, _, sum_ in lines)
    assert set(_labels(_only_part(f"Date;Nom;Montant\n{alone}"))) == {"JEAN EXEMPLE"}
    # Deux achats au même endroit ne sont pas un titulaire.
    twice = "24/12/2026;CAFE;noir;-4,10\n" * 2
    assert set(_labels(_only_part(f"Date;Libellé;Détails;Montant\n{twice}"))) == {"CAFE noir"}


@pytest.mark.parametrize(
    ("titles", "bread", "bus", "labels"),
    [
        ("Catégorie;Mémo", "Alimentation générale;PAIN", "Transports;BUS", ["PAIN", "BUS"]),
        ("Kategorie;Notiz", "Lebensmittel und mehr;BROT", "Verkehr;BUS", ["BROT", "BUS"]),
        # Il vaut mieux que rien.
        ("Catégorie", "Alimentation", "Transports", ["Alimentation", "Transports"]),
        ("Note", "PAIN DU PORT", "BUS", ["PAIN DU PORT", "BUS"]),
    ],
)
def test_the_category_of_the_bank_is_the_last_label_to_choose(
    titles: str, bread: str, bus: str, labels: list[str]
) -> None:
    text = f"Date;{titles};Montant\n03/12/2026;{bread};-4,10\n04/12/2026;{bus};-1,70"
    assert _labels(_only_part(text)) == labels


@pytest.mark.parametrize(
    "titles",
    [
        "Solde initial;Solde final",
        "Opening Balance;Closing Balance",
        "Anfangssaldo;Endsaldo",
        "Saldo inicial;Saldo final",
    ],
)
def test_the_balance_before_an_operation_is_not_the_one_after(titles: str) -> None:
    part = _only_part(f"""
        Date;Libellé;Montant;{titles}
        03/12/2026;SALAIRE;100,00;50,00;150,00
        04/12/2026;CAFE;-20,00;150,00;130,00
    """)
    assert (part.check, part.closing) == (_RIGHT, Decimal("130.00"))


@pytest.mark.parametrize("roles", [(), (_DAY, _LABEL), (_IGNORED, _LABEL, _AMOUNT, _BALANCE)])
def test_choices_that_are_not_enough_are_asked_again(roles: tuple[ColumnRole, ...]) -> None:
    statement = _read(_GREEK, roles=roles)
    assert statement.parts == () and len(statement.columns) == 4


@pytest.mark.parametrize("is_newest_first", [True, False])
def test_balances_prove_which_column_is_which(is_newest_first: bool) -> None:
    titles, *lines = """Ημερομηνία;Περιγραφή;Ποσό;Υπόλοιπο
24/12/2026;ΦΟΥΡΝΟΣ;-4,10;1.081,60
15/12/2026;ΕΝΟΙΚΙΟ;-900,00;1.085,70
04/12/2026;ΚΑΦΕΣ;-14,30;1.985,70
03/12/2026;ΜΙΣΘΟΣ;1.500,00;2.000,00""".splitlines()
    statement = _read("\n".join([titles, *(lines if is_newest_first else lines[::-1])]))
    assert [column.role for column in statement.columns] == list(_GREEK_ROLES)
    (part,) = statement.parts
    assert _amounts(part) == ["1500.00", "-14.30", "-900.00", "-4.10"]
    assert part.check is _RIGHT


def test_balances_prove_a_debit_and_a_credit_column_too() -> None:
    # 50,00 d'entrées, puis 4,00, 2,00 et 1,00 de sorties : 100,00 ; 96,00 ; 94,00 ; 93,00.
    statement = _read("""
        24/12/2026;PAIN;1,00;;93,00
        23/12/2026;CAFE;2,00;;94,00
        22/12/2026;MARCHE;4,00;;96,00
        21/12/2026;SALAIRE;;50,00;100,00
    """)
    debit, credit = ColumnRole.DEBIT, ColumnRole.CREDIT
    assert statement.layout.roles == (_DAY, _LABEL, debit, credit, _BALANCE)
    assert _amounts(statement.parts[0]) == ["50.00", "-4.00", "-2.00", "-1.00"]


def test_a_file_without_titles_is_read_when_there_is_only_one_way() -> None:
    text = "24/12/2026;HARBOUR BAKERY;-4.10\n03/12/2026;EXAMPLE LTD;1,236.50"
    statement = _read(text)
    assert _amounts(statement.parts[0]) == ["1236.50", "-4.10"]
    assert [column.title for column in statement.columns] == ["", "", ""]
    # Un autre mois de la même banque.
    other = _read("05/11/2026;RENT;-900.00\n02/11/2026;EXAMPLE LTD;1,236.50")
    assert other.layout.signature == statement.layout.signature


def test_the_last_line_of_a_file_without_titles_is_an_operation_too() -> None:
    part = _only_part("24/12/2026;-4,10\n03/12/2026;100,00")
    assert (_amounts(part), part.closing) == (["100.00", "-4.10"], None)


def test_two_columns_of_days_without_titles_are_asked() -> None:
    asked = _read("28/12/2026;24/12/2026;CAFE;-4,10\n04/12/2026;03/12/2026;SALAIRE;100,00")
    assert asked.parts == ()
    # Les mêmes jours dans les deux colonnes : la réponse ne changerait rien.
    same = _only_part("24/12/2026;24/12/2026;CAFE;-4,10\n03/12/2026;03/12/2026;SALAIRE;100,00")
    assert _days(same) == ["2026-12-03", "2026-12-24"]


def test_a_known_balance_explains_an_unknown_amount() -> None:
    # 100,00 ; 96,00 ; 94,00 ; 93,00 : la colonne inconnue dit de combien le solde a changé.
    statement = _read("""
        Date;Libellé;Zyxw;Solde
        24/12/2026;PAIN;-1,00;93,00
        23/12/2026;CAFE;-2,00;94,00
        22/12/2026;MARCHE;-4,00;96,00
        21/12/2026;SALAIRE;50,00;100,00
    """)
    assert [column.role for column in statement.columns] == [_DAY, _LABEL, _AMOUNT, _BALANCE]
    assert _amounts(statement.parts[0]) == ["50.00", "-4.00", "-2.00", "-1.00"]


def test_a_file_without_titles_nor_signs_is_not_guessed() -> None:
    lines = "24/12/2026;HARBOUR BAKERY;4.10\n10/12/2026;CARD;0.00\n03/12/2026;EXAMPLE LTD;1,236.50"
    statement = _read(lines)
    assert statement.parts == () and len(statement.columns) == 3


# ─── Les dates ────────────────────────────────────────────────────────────────

_TWO_WAYS = """
Date;Description;Amount
03/04/2026;SHOP;-1.00
05/06/2026;SALARY;100.00
04/05/2026;RENT;-9.00
"""


def test_a_date_that_reads_two_ways_is_asked() -> None:
    asked = _read(_TWO_WAYS)
    assert asked.asks_day_order and asked.layout.month_first is None
    # En attendant, le jour en premier : 3 avril, 4 mai, 5 juin.
    assert _days(asked.parts[0]) == ["2026-04-03", "2026-05-04", "2026-06-05"]


@pytest.mark.parametrize(
    ("lines", "today"),
    [
        # Aujourd'hui, 3 avril, ou le 4 mars : les deux sont possibles.
        ("03/04/2026;SHOP;-1.00", date(2026, 4, 3)),
        # Un achat du 7, déjà écrit le 5 : ce relevé anglais ne parle pas du 12 juillet.
        ("01/12/2026;A;-1.00\n04/12/2026;B;-1.00\n07/12/2026;C;-1.00", date(2026, 12, 5)),
        # Des cartes ne sont débitées qu'un mois et demi plus tard : ici, le 1er février.
        ("01/02/2027;A;-1.00", date(2026, 12, 18)),
        # Ce relevé américain n'est pas tout à fait rangé, et 11 mai, 12 mars, 12 février le sont.
        ("11/05/2026;A;-1.00\n12/03/2026;B;-1.00\n12/02/2026;C;-1.00", date(2026, 12, 5)),
        # Bien rangées dans un seul sens : cela arrive aussi par hasard.
        ("11/05/2026;A;-1.00\n12/05/2026;B;-1.00\n01/06/2026;C;-1.00", TODAY),
        # Deux avenirs impossibles : l'horloge du PC est fausse.
        ("03/04/2026;SHOP;-1.00", date(2020, 1, 1)),
    ],
)
def test_what_proves_nothing_about_dates_is_asked(lines: str, today: date) -> None:
    asked = _read(f"Date;Description;Amount\n{lines}", today)
    assert asked.asks_day_order and asked.is_waiting


@pytest.mark.parametrize(
    ("month_first", "days"),
    [
        (True, ["2026-03-04", "2026-04-05", "2026-05-06"]),
        (False, ["2026-04-03", "2026-05-04", "2026-06-05"]),
    ],
)
def test_the_answer_about_dates_is_followed_and_remembered(
    month_first: bool, days: list[str]
) -> None:
    answered = _read(_TWO_WAYS, month_first=month_first)
    assert _days(answered.parts[0]) == days
    assert not answered.is_waiting and answered.layout.month_first is month_first

    # Une autre banque a peut-être les mêmes intitulés : la question se voit encore, sans bloquer.
    again = _read(_TWO_WAYS, layouts=(answered.layout,))
    assert _days(again.parts[0]) == days
    assert again.asks_day_order and not again.is_waiting
    # Et la réponse peut changer.
    other = _read(_TWO_WAYS, layouts=(answered.layout,), month_first=not month_first)
    assert _days(other.parts[0]) != days
    assert other.asks_day_order and other.layout.month_first is not month_first


@pytest.mark.parametrize(
    ("lines", "today", "first_day"),
    [
        # Un nombre plus grand que 12, dans un sens puis dans l'autre.
        ("03/04/2026;A;-1.00\n24/04/2026;B;-1.00", TODAY, "2026-04-03"),
        ("04/03/2026;A;-1.00\n04/24/2026;B;-1.00", TODAY, "2026-04-03"),
        # Là où la virgule précède les centimes, le jour précède le mois.
        ("03/04/2026;A;-1,00\n04/04/2026;B;-1,00", TODAY, "2026-04-03"),
        # Personne n'écrit le mois en premier avec des points.
        ("03.04.2026;A;-1.00\n04.04.2026;B;-1.00", TODAY, "2026-04-03"),
        # Le 3 septembre n'est pas encore arrivé : c'est donc le 9 mars.
        ("03/09/2026;A;-1.00\n03/08/2026;B;-1.00", date(2026, 3, 10), "2026-03-08"),
        # Un achat de carte débité le 4 janvier : le 1er avril serait trop loin.
        ("03/11/2026;A;-1.00\n04/01/2027;B;-1.00", date(2026, 11, 26), "2026-11-03"),
        # Le 1er février est trop loin d'un jour : c'est donc le 2 janvier.
        ("01/02/2027;A;-1.00", date(2026, 12, 17), "2027-01-02"),
    ],
)
def test_the_file_often_proves_the_order_of_its_dates(
    lines: str, today: date, first_day: str
) -> None:
    statement = _read(f"Date;Description;Amount\n{lines}", today)
    assert not statement.asks_day_order
    assert _days(statement.parts[0])[0] == first_day


@pytest.mark.parametrize("known", [True, False])
@pytest.mark.parametrize(
    ("lines", "today", "first_day"),
    [
        ("03/04/2026;A;-1.00\n24/04/2026;B;-1.00", TODAY, "2026-04-03"),
        ("03/04/2026;A;-1,00\n04/04/2026;B;-1,00", TODAY, "2026-04-03"),
        ("03/09/2026;A;-1.00\n03/08/2026;B;-1.00", date(2026, 3, 10), "2026-03-08"),
    ],
)
def test_a_proof_is_worth_more_than_any_answer(
    known: bool, lines: str, today: date, first_day: str
) -> None:
    text = f"Date;Description;Amount\n{lines}"
    layout = replace(_read(text, today).layout, month_first=known)
    for statement in (
        _read(text, today, layouts=(layout,)),
        # Donnée pour une autre colonne, avant de dire laquelle est celle des dates.
        _read(text, today, month_first=known),
    ):
        assert not statement.asks_day_order
        assert _days(statement.parts[0])[0] == first_day


def test_a_statement_with_no_doubt_does_not_forget_the_answer() -> None:
    layout = _read(_TWO_WAYS, month_first=True).layout
    text = "Date;Description;Amount\n03/03/2026;SHOP;-1.00"
    statement = _read(text, layouts=(layout,))
    assert not statement.asks_day_order and statement.layout.month_first is True


def test_another_table_of_the_file_may_prove_the_order_of_its_dates() -> None:
    first = "Date;Description;Amount\n12/03/2026;A;-1.00\n12/04/2026;B;-1.00"
    second = "Date;Description;Amount\n12/24/2026;C;-1.00"
    statement = _read(f"Compte n° 00012345678\n{first}\n\nCompte n° 00087654321\n{second}")
    assert not statement.asks_day_order
    assert [_days(part) for part in statement.parts] == [
        ["2026-12-03", "2026-12-04"],
        ["2026-12-24"],
    ]


def test_a_date_in_a_label_proves_nothing_about_the_others() -> None:
    first = "Date;Description;Amount\n03/04/2026;A;-1.00\n04/05/2026;B;-1.00"
    second = "Description;Date;Amount\nBOOKING 12/24/2026;04/06/2026;-1.00"
    assert _read(f"{first}\n\n{second}").is_waiting


def test_a_date_that_reads_one_way_corrects_an_older_answer() -> None:
    wrong = _read(_TWO_WAYS, month_first=True).layout
    later = _read(_TWO_WAYS.replace("05/06/2026", "25/06/2026"), layouts=(wrong,))
    assert later.layout.month_first is False
    assert _days(later.parts[0]) == ["2026-04-03", "2026-05-04", "2026-06-25"]


def test_the_day_of_the_operation_wins_over_its_value_date() -> None:
    text = "Date valeur;Date opération;Libellé;Montant\n28/12/2026;24/12/2026;CAFE;-4,10"
    assert _days(_only_part(text)) == ["2026-12-24"]


@pytest.mark.parametrize(
    ("written", "day"),
    [
        ("20261224", date(2026, 12, 24)),
        ("2026-12-24T10:11:12.123Z", date(2026, 12, 24)),
        ("2026/1/5", date(2026, 1, 5)),
        ("2026.12.24.", date(2026, 12, 24)),
        ("24-Dec-26", date(2026, 12, 24)),
        ("24 déc. 2026", date(2026, 12, 24)),
        ("5 ene 2026", date(2026, 1, 5)),
        ("5 ott 2026", date(2026, 10, 5)),
        ("5 mrt 2026", date(2026, 3, 5)),
        ("5 mai 2026", date(2026, 5, 5)),
        ("5 maj 2026", date(2026, 5, 5)),
        ("Dec 24, 2026", date(2026, 12, 24)),
        (datetime(2026, 12, 24, 10, 11), date(2026, 12, 24)),
        ("24/12", None),
        ("31/02/2026", None),
    ],
)
def test_dates_of_every_country(written: str, day: date | None) -> None:
    assert Habits().day(written) == day


# ─── Les montants ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("written", "amount"),
    [
        ("12,50", "12.50"),
        ("1 234,56", "1234.56"),
        ("1.234,56", "1234.56"),
        ("1,234.56", "1234.56"),
        ("1'234.50", "1234.50"),
        # Les groupes de chiffres de l'Inde.
        ("1,50,000.00", "150000.00"),
        ("-12,50 €", "-12.50"),
        ("-€12.50", "-12.50"),
        ("€ -12,50", "-12.50"),
        ("12,50-", "-12.50"),
        ("(12.50)", "-12.50"),
        ("−12,50", "-12.50"),
        ("+12,50EUR", "12.50"),
        ("12,50 euros", "12.50"),
        ("R$ 1.234,56", "1234.56"),
        ("Rs.12.50", "12.50"),
        ("-.50", "-0.50"),
        ("12.-", "12"),
        ("0,00", "0.00"),
        # Ce qu'un tableur garde de 12,34, de 0,1 + 0,2, puis d'un solde.
        (12.340000000000002, "12.34"),
        (0.30000000000000004, "0.3"),
        (1187.5600000000002, "1187.56"),
        (-1200.0, "-1200"),
    ],
)
def test_a_sum_is_exact_however_it_is_written(written: str | float, amount: str) -> None:
    assert str(Habits(",").exact(written)) == amount


@pytest.mark.parametrize(
    "written",
    ["", "-", "€", "CARTE 1234 PORT", "24/12/2026", "12,50 le 24", "#REF!", "9" * 40, float("nan")],
)
def test_what_is_not_a_sum_is_not_read_as_one(written: str | float) -> None:
    assert Habits(",").exact(written) is None


def test_a_sum_that_reads_two_ways_says_so() -> None:
    part = _only_part("Date;Description;Amount\n2026-12-03;SALARY;1,234\n2026-12-04;RENT;-1,050")
    # Mille plutôt qu'un et des millièmes : presque aucune monnaie n'en a.
    assert _amounts(part) == ["1234", "-1050"]
    assert _doubts(part) == [(LineDoubt.TWO_READINGS,)] * 2


@pytest.mark.parametrize(
    ("text", "amounts"),
    [
        # Le dinar tunisien a trois décimales, le yen aucune.
        (
            "Date;Libellé;Montant (TND)\n2026-12-03;SALAIRE;1,234\n2026-12-04;CAFE;-2,500",
            "1.234 -2.500",
        ),
        (
            "Date;Description;Amount (JPY)\n2026-12-03;SALARY;1,234\n2026-12-04;TEA;-500",
            "1234 -500",
        ),
        # Un autre montant du fichier le prouve, dans la même colonne ou dans celle du solde.
        ("Date;Description;Amount\n2026-12-03;SALARY;1,234\n2026-12-04;TEA;-2.50", "1234 -2.50"),
        ("Date;Libellé;Montant;Solde\n2026-12-03;LOYER;-1.234;1.300,50", "-1234"),
    ],
)
def test_a_currency_or_the_rest_of_the_file_settles_it(text: str, amounts: str) -> None:
    part = _only_part(text)
    assert _amounts(part) == amounts.split()
    assert not any(_doubts(part))


@pytest.mark.parametrize(
    "others",
    [("1850.00", "-4.10"), ("1,850.00", "-4.10"), ("1850", "-4.1")],
)
def test_thousandths_among_cents_are_not_sure(others: tuple[str, str]) -> None:
    """« 1.650 » : sans doute mille six cent cinquante, dans un fichier fait à la main."""
    salary, bread = others
    part = _only_part(
        f"Date;Libellé;Montant\n03/12/2026;SALAIRE;{salary}\n14/12/2026;LOYER;-1.650\n"
        f"24/12/2026;PAIN;{bread}"
    )
    assert _amounts(part)[1] == "-1.650"
    assert _doubts(part) == [(), (LineDoubt.TWO_READINGS,), ()]


@pytest.mark.parametrize(
    ("rent", "read", "other"),
    [
        ("-1,050;0", "-1050", "-1.050"),
        ("-1.650;0", "-1.650", "-1650"),
        # Des frais, peut-être déjà dans le montant : lui n'a qu'une lecture.
        ("-1500;5", "-1505", "-1500"),
        ("-12.50;0.50", "-13.00", "-12.50"),
        # Le montant a deux lectures, et ses frais s'ajoutent à chacune.
        ("-1.650;0.50", "-2.150", "-1650.50"),
        ("-650;0", "-650", "None"),
    ],
)
def test_both_amounts_are_given_when_one_is_not_sure(rent: str, read: str, other: str) -> None:
    salary = "1,234" if "," in rent else "1850.00"
    part = _only_part(
        f"Date;Libellé;Montant;Frais\n03/12/2026;SALAIRE;{salary};0\n14/12/2026;LOYER;{rent}"
    )
    line = part.operations[1]
    assert (str(line.amount), str(line.other)) == (read, other)


def test_a_right_balance_proves_how_an_amount_is_read() -> None:
    rows = (
        "Date;Libellé;Montant;Solde",
        "02/12/2026;LOYER;-650.25;1349.75",
        "03/12/2026;INTERETS;1.650;{}",
        "14/12/2026;MARCHE;-20.10;{}",
    )
    small = _only_part("\n".join(rows).format("1351.40", "1331.30"))
    assert (small.check, _doubts(small)) == (_RIGHT, [(), (), ()])
    assert small.operations[1].other is None
    big = _only_part("\n".join(rows).format("2999.75", "2979.65"))
    assert (big.check, big.operations[1].other) == (_WRONG, Decimal(1650))
    assert _doubts(big) == [(), (LineDoubt.TWO_READINGS,), ()]


def test_both_amounts_of_a_purchase_go_out() -> None:
    text = "Date;Libellé;Montant\n03/12/2026;MERCI;-300.00\n14/12/2026;HOTEL;1.650"
    (part,) = _read(text, is_card=True).parts
    line = part.operations[1]
    assert (line.amount, line.other) == (Decimal("-1.650"), Decimal(-1650))


@pytest.mark.parametrize(
    ("title", "salary"),
    [("Montant (KWD)", "1850.00"), ("Montant", "1850.000"), ("Montant", "0.500")]
    + [("Montant", "0.000")],
)
def test_thousandths_are_sure_where_they_are_usual(title: str, salary: str) -> None:
    part = _only_part(
        f"Date;Libellé;{title}\n03/12/2026;SALAIRE;+{salary}\n14/12/2026;LOYER;-1.650\n"
        "24/12/2026;PAIN;-4.10"
    )
    assert (_amounts(part)[1], _doubts(part)) == ("-1.650", [(), (), ()])
    # « 1 850,000 » le prouve aussi pour la colonne d'à côté.
    part = _only_part("""
        Date;Libellé;Débit;Crédit
        03/12/2026;SALAIRE;;1 850,000
        14/12/2026;LOYER;650,000;
        24/12/2026;PAIN;4,100;
    """)
    assert (_amounts(part)[1], _doubts(part)) == ("-650.000", [(), (), ()])


@pytest.mark.parametrize(
    ("written", "doubts"),
    [
        ("0,50", (LineDoubt.NO_SIGN,)),
        ("0,50 EUR", (LineDoubt.NO_SIGN,)),
        ("+0,50", ()),
        ("0,50 CR", ()),
    ],
)
def test_nothing_says_if_the_money_goes_out(written: str, doubts: tuple[LineDoubt, ...]) -> None:
    part = _only_part(f"Date;Libellé;Montant\n24/12/2026;MARTIN;{written}")
    assert (_amounts(part), _doubts(part)) == (["0.50"], [doubts])


_UNSIGNED = [
    "03/12/2026;MERCATO;25,00;75,00",
    "04/12/2026;BONIFICO STIPENDIO;50,00;125,00",
    "05/12/2026;PRELIEVO BANCOMAT;20,00;105,00",
]


@pytest.mark.parametrize("is_newest_first", [False, True])
def test_a_balance_next_to_each_amount_gives_back_its_sign(is_newest_first: bool) -> None:
    lines = _UNSIGNED[::-1] if is_newest_first else _UNSIGNED
    part = _only_part("\n".join(["Data;Descrizione;Importo;Saldo", *lines]))
    signs = {operation.label: operation.amount for operation in part.operations}
    assert signs["BONIFICO STIPENDIO"] == Decimal("50.00")
    assert signs["PRELIEVO BANCOMAT"] == Decimal("-20.00")
    # Rien n'est écrit avant la plus ancienne : elle seule se vérifie.
    doubts = {operation.label: operation.doubts for operation in part.operations}
    assert doubts == {
        "MERCATO": (LineDoubt.NO_SIGN,),
        "BONIFICO STIPENDIO": (),
        "PRELIEVO BANCOMAT": (),
    }


def test_both_ends_of_the_balance_leave_no_doubt() -> None:
    part = _only_part("""
        Date;Libellé;Montant;Solde
        01/12/2026;SOLDE INITIAL;;0,00
        03/12/2026;SALAIRE;100,00;100,00
        04/12/2026;PRIME;50,00;150,00
        31/12/2026;SOLDE FINAL;;150,00
    """)
    assert part.check is _RIGHT and not any(_doubts(part))


@pytest.mark.parametrize(
    ("titles", "out", "entered"),
    [
        ("Montant;Sens", "4,10;Débit", "100,00;Crédit"),
        ("Montant;D/C", "4,10;D", "100,00;C"),
        # « Dare », « Avere ».
        ("Importo;D/A", "4,10;D", "100,00;A"),
        ("Bedrag;Af Bij", "4,10;Af", "100,00;Bij"),
        ("Summa;Deebet/Kreedit", "4,10;D", "100,00;K"),
        ("Amount;Credit Debit Indicator", "4,10;DBIT", "100,00;CRDT"),
        ("Amount;Type", "4,10;Debit", "100,00;Credit"),
        # « S » et « H », sans intitulé.
        ("Umsatz; ", "4,10;S", "100,00;H"),
        ("Montant;+/-", "4,10;-", "100,00;+"),
        ("Montant;+/-", "4,10;−", "100,00;+"),
        # Le sens est écrit contre le nombre, ou répète un signe déjà là.
        ("Amount;Notes", "4,10 DR;", "100,00 CR;"),
        ("Summa;Deebet/Kreedit", "-4,10;D", "100,00;K"),
        # Le débit est positif et le crédit négatif : tout est à retourner.
        ("Amount;Type", "4,10;Debit", "-100,00;Credit"),
        # Une seule colonne signée, malgré les deux mots.
        ("Débit/Crédit; ", "-4,10;", "100,00;"),
        # La même somme écrite deux fois, signée ou non.
        ("Montant;Débit;Crédit", "-4,10;4,10;", "100,00;;100,00"),
        ("Montant;Débit;Crédit", "4,10;4,10;", "100,00;;100,00"),
        # Deux colonnes : le débit est positif, déjà négatif, ou un tiret remplace le vide.
        ("Débit;Crédit", "4,10;", ";100,00"),
        ("Débit;Crédit", "-4,10;", ";100,00"),
        ("Debit;Credit", "4,10;-", "-;100,00"),
        # Une carte de crédit écrit parfois ses remboursements en négatif.
        ("Debit;Credit", "4,10;", ";-100,00"),
    ],
)
def test_every_way_to_say_that_money_goes_out(titles: str, out: str, entered: str) -> None:
    part = _only_part(f"Date;Libellé;{titles}\n03/12/2026;SALAIRE;{entered}\n24/12/2026;CAFE;{out}")
    assert _amounts(part) == ["100.00", "-4.10"]
    assert not any(_doubts(part))


def test_a_sign_that_contradicts_its_column_is_doubtful() -> None:
    part = _only_part("""
        Date;Libellé;Montant;Sens
        03/12/2026;SALAIRE;100,00;Crédit
        04/12/2026;CAFE;-4,10;Débit
        05/12/2026;LOYER;-20,00;Débit
        06/12/2026;REMBOURSEMENT;-5,00;Crédit
    """)
    assert _doubts(part) == [(), (), (), (LineDoubt.NO_SIGN,)]


def test_a_cancelled_debit_comes_back() -> None:
    part = _only_part("""
        Date;Libellé;Débit;Crédit
        22/12/2026;CAFE;4,10;
        23/12/2026;ANNULATION CAFE;-4,10;
        24/12/2026;CAFE;4,10;
    """)
    assert _amounts(part) == ["-4.10", "4.10", "-4.10"]


def test_a_purchase_abroad_keeps_the_amount_of_the_account() -> None:
    part = _only_part("""
        Date;Description;Original Amount;Original Currency;Amount;Currency
        2026-12-24;DINER;-5.20;USD;-4.98;EUR
    """)
    assert (_amounts(part), part.currency) == (["-4.98"], "EUR")


# ─── Des achats écrits en positif ─────────────────────────────────────────────

# Un relevé de carte : 45,90, 82,13 et 15,49 dépensés, puis 300,00 versés pour la payer.
_CARD = """
Date;Description;Montant
03/12/2026;LIBRAIRIE EXEMPLE;45,90
05/12/2026;EPICERIE DES LILAS;82,13
10/12/2026;PRELEVEMENT MERCI;-300,00
24/12/2026;CINEMA DU PORT;15,49
"""
_CARD_AS_WRITTEN = ["45.90", "82.13", "-300.00", "15.49"]
_CARD_AS_PURCHASES = ["-45.90", "-82.13", "300.00", "-15.49"]
# Un compte courant de la même banque, aux mêmes intitulés.
_USUAL = """
Date;Description;Montant
03/12/2026;SALAIRE;1500,00
05/12/2026;LOYER;-600,00
06/12/2026;CAFE;-2,50
"""
_USUAL_AMOUNTS = ["1500.00", "-600.00", "-2.50"]


def test_positive_amounts_are_perhaps_purchases() -> None:
    asked = _read(_CARD)
    assert (asked.asks_if_card, asked.is_card, asked.is_waiting) == (True, None, True)
    # En attendant la réponse, ce qui est écrit ne change pas.
    assert _amounts(asked.parts[0]) == _CARD_AS_WRITTEN
    assert not any(_doubts(asked.parts[0]))


@pytest.mark.parametrize(
    ("is_card", "amounts"), [(True, _CARD_AS_PURCHASES), (False, _CARD_AS_WRITTEN)]
)
def test_the_answer_about_purchases_is_followed_and_remembered(
    is_card: bool, amounts: list[str]
) -> None:
    answered = _read(_CARD, is_card=is_card)
    assert (answered.is_card, answered.is_waiting) == (is_card, False)
    assert _amounts(answered.parts[0]) == amounts
    # Le mois d'après, elle est déjà donnée, et se change encore.
    known = _read(_CARD, layouts=(answered.layout,))
    assert (known.asks_if_card, known.is_card, known.is_waiting) == (True, is_card, False)
    assert (_amounts(known.parts[0]), known.layout) == (amounts, answered.layout)
    changed = _read(_CARD, layouts=(answered.layout,), is_card=not is_card)
    assert (changed.layout.is_card, _amounts(changed.parts[0]) == amounts) == (not is_card, False)


@pytest.mark.parametrize(
    "text",
    [
        _USUAL,
        "Date;Libellé;Montant\n03/12/2026;SALAIRE;+100,00\n04/12/2026;CAFE;-4,10",
        "Date;Libellé;Montant;Sens\n03/12/2026;SALAIRE;100,00;C\n04/12/2026;CAFE;4,10;D",
        "Date;Libellé;Débit;Crédit\n03/12/2026;SALAIRE;;100,00\n04/12/2026;CAFE;4,10;",
    ],
    ids=["surtout des sorties", "un signe plus", "un sens", "deux colonnes"],
)
def test_a_statement_that_says_what_comes_in_is_not_asked(text: str) -> None:
    statement = _read(text)
    assert (statement.asks_if_card, statement.is_card, statement.is_waiting) == (False, None, False)


def test_another_account_with_the_titles_of_a_card_is_asked_again() -> None:
    card = _read(_CARD, is_card=True).layout
    asked = _read(_USUAL, layouts=(card,))
    # Sans cette question, le salaire deviendrait une dépense.
    assert asked.is_waiting and _amounts(asked.parts[0]) == _USUAL_AMOUNTS
    answered = _read(_USUAL, layouts=(card,), is_card=False)
    assert not answered.is_waiting and _amounts(answered.parts[0]) == _USUAL_AMOUNTS
    # Ce « non » ne vaut que pour lui : la carte sera demandée à nouveau.
    assert answered.layout.is_card is None
    assert _read(_CARD, layouts=(answered.layout,)).is_waiting


@pytest.mark.parametrize(
    ("lines", "purchases"),
    [
        (
            "03/12/2026;REWE;23,40\n08/12/2026;ZAHLUNG ERHALTEN BESTEN DANK;-100,00\n"
            "18/12/2026;ZAHLUNG ERHALTEN BESTEN DANK;-60,00",
            ["-23.40", "100.00", "60.00"],
        ),
        (
            "05/12/2026;LIBRAIRIE;45,90\n09/12/2026;AVOIR DISQUES;-20,00\n"
            "10/12/2026;PRELEVEMENT AUTOMATIQUE ENREGISTRE-MERCI;-300,00",
            ["-45.90", "20.00", "300.00"],
        ),
        ("10/12/2026;PAYMENT RECEIVED - THANK YOU;-300,00", ["300.00"]),
    ],
    ids=["deux paiements", "un avoir", "aucun achat"],
)
def test_a_card_that_thanks_for_a_payment_is_asked_too(lines: str, purchases: list[str]) -> None:
    """Un mois où elle a surtout été payée : la plupart de ses montants sont négatifs."""
    text = f"Date;Description;Montant\n{lines}"
    assert _read(text).is_waiting
    assert _amounts(_read(text, is_card=True).parts[0]) == purchases


def test_a_payment_the_card_took_back_proves_nothing() -> None:
    """Ici les achats sortent déjà : le retourner en ferait des rentrées d'argent."""
    statement = _read("""
        Date;Description;Montant
        03/12/2026;LIBRAIRIE;-45,90
        10/12/2026;PRELEVEMENT MERCI;300,00
        12/12/2026;PRELEVEMENT MERCI;-300,00
        13/12/2026;EPICERIE;-12,00
    """)
    assert not statement.asks_if_card


@pytest.mark.parametrize("title", ["Montant", "Débit"])
def test_the_person_says_it_is_a_card_even_when_nothing_shows_it(title: str) -> None:
    text = f"""
        Date;Description;{title}
        03/12/2026;LIBRAIRIE;45,90
        05/12/2026;AVOIR DISQUES;-20,00
        09/12/2026;AVOIR EPICERIE;-8,00
    """
    read = _read(text)
    assert (read.asks_if_card, read.may_be_card, read.is_waiting) == (False, True, False)
    assert _amounts(read.parts[0]) == ["45.90", "-20.00", "-8.00"]
    answered = _read(text, is_card=True)
    assert (answered.asks_if_card, answered.may_be_card, answered.is_card) == (True, False, True)
    assert _amounts(answered.parts[0]) == ["-45.90", "20.00", "8.00"]
    # Un compte ordinaire de la même banque aurait les mêmes colonnes : elle est redemandée.
    assert _read(text, layouts=(answered.layout,)).is_waiting


@pytest.mark.parametrize(
    "text",
    [
        "Date;Libellé;Montant;Solde\n03/12/2026;CAFE;-4,10;95,90\n04/12/2026;AVOIR;5,00;100,90",
        "Date;Libellé;Montant\n03/12/2026;SALAIRE;+100,00\n04/12/2026;CAFE;-4,10",
        "Date;Libellé;Débit;Crédit\n03/12/2026;SALAIRE;;100,00\n04/12/2026;CAFE;4,10;",
        "Date;Libellé;Débit\n03/12/2026;LOYER;-600,00\n04/12/2026;CAFE;-4,10",
        "Date;Libellé;Montant\n03/12/2026;LIBRAIRIE;45,90\n05/12/2026;EPICERIE;82,13",
    ],
    ids=["des soldes justes", "un signe plus", "deux colonnes", "que des débits", "sans signe"],
)
def test_a_statement_that_proves_its_signs_never_offers_to_turn_them(text: str) -> None:
    """Le dernier pose déjà la question ligne par ligne."""
    assert not _read(text).may_be_card


def test_a_card_without_any_sign_is_not_asked_line_by_line_twice() -> None:
    text = "Date;Description;Montant\n03/12/2026;MARTIN;45,90\n05/12/2026;LEROY;82,13"
    first = _read(text)
    # Chaque ligne pose déjà la question : elle n'est pas posée en plus pour tout le relevé.
    assert not first.asks_if_card
    assert _doubts(first.parts[0]) == [(LineDoubt.NO_SIGN,)] * 2
    known = _read(text, layouts=(_read(_CARD, is_card=True).layout,))
    assert _amounts(known.parts[0]) == ["-45.90", "-82.13"]
    assert not any(_doubts(known.parts[0]))


def test_the_balance_of_a_card_is_what_the_person_owes() -> None:
    text = """
        Date;Description;Montant;Solde
        03/12/2026;LIBRAIRIE;45,90;45,90
        05/12/2026;EPICERIE;82,13;128,03
        10/12/2026;PRELEVEMENT MERCI;-100,00;28,03
    """
    (part,) = _read(text, is_card=True).parts
    assert (part.check, part.closing) == (_RIGHT, Decimal("-28.03"))
    # Écrit au-dessus du tableau, il change de signe aussi : 28,03 = 0,00 + 128,03 - 100,00.
    above = "Ancien solde;0,00\nNouveau solde;28,03\n\n" + "\n".join(
        line.strip().rpartition(";")[0] for line in text.strip().splitlines()
    )
    (part,) = _read(above, is_card=True).parts
    assert (part.check, part.closing) == (_RIGHT, Decimal("-28.03"))


_OWED = """
    Date;Description;Debit;Credit;Balance
    03/12/2026;LIBRAIRIE;45.90;;545.90
    05/12/2026;EPICERIE;82.13;;628.03
    10/12/2026;PAYMENT THANK YOU;;500.00;128.03
    11/12/2026;PARKING;3.00;;131.03
"""
_OWED_AMOUNTS = ["-45.90", "-82.13", "500.00", "-3.00"]


def _newest_first(text: str) -> str:
    titles, *lines = text.strip().splitlines()
    return "\n".join((titles, *reversed(lines)))


@pytest.mark.parametrize(
    "text",
    [
        _OWED,
        _newest_first(_OWED),
        """
        Date;Description;Amount;Balance
        03/12/2026;LIBRAIRIE;-45.90;545.90
        05/12/2026;EPICERIE;-82.13;628.03
        10/12/2026;PAYMENT THANK YOU;500.00;128.03
        11/12/2026;PARKING;-3.00;131.03
        """,
        """
        Previous balance;500.00
        New balance;131.03

        Date;Description;Debit;Credit
        03/12/2026;LIBRAIRIE;45.90;
        05/12/2026;EPICERIE;82.13;
        10/12/2026;PAYMENT THANK YOU;;500.00
        11/12/2026;PARKING;3.00;
        """,
        """
        Previous balance;$500.00
        New balance;$131.03

        Date;Description;Amount
        03/12/2026;LIBRAIRIE;45.90
        05/12/2026;EPICERIE;82.13
        10/12/2026;PAYMENT THANK YOU;500.00 CR
        11/12/2026;PARKING;3.00
        """,
    ],
    ids=["deux colonnes", "à l'envers", "achats négatifs", "soldes à part", "paiement marqué"],
)
def test_a_balance_that_rises_with_each_purchase_is_owed(text: str) -> None:
    statement = _read(text)
    (part,) = statement.parts
    assert (_amounts(part), statement.asks_if_card) == (_OWED_AMOUNTS, False)
    assert (part.check, part.gap, part.closing) == (_RIGHT, None, Decimal("-131.03"))
    assert part.opening in (None, Decimal("-500.00"))


@pytest.mark.parametrize("count", [2, 3])
def test_a_balance_that_follows_the_other_way_is_not_always_owed(count: int) -> None:
    """Dans la comptabilité d'une entreprise, le débit de sa banque est ce qui y entre."""
    ledger = """
        Date;Libellé;Débit;Crédit;Solde
        03/12/2026;CLIENT DURIEZ;500,00;;1500,00
        05/12/2026;LOYER;;400,00;1100,00
        10/12/2026;ASSURANCE;;60,00;1040,00
    """
    (part,) = _read("\n".join(ledger.strip().splitlines()[: count + 1])).parts
    assert (part.check, part.closing) == (_WRONG, Decimal([1100, 1040][count - 2]))


def test_a_refunded_purchase_does_not_make_a_debt() -> None:
    """L'achat et son remboursement s'annulent : dans les deux sens, le compte est bon."""
    (part,) = _read("""
        Date;Libellé;Montant;Solde
        03/12/2026;LIBRAIRIE;-45,90;954,10
        04/12/2026;CINEMA;-12,00;942,10
        05/12/2026;CINEMA REMBOURSE;12,00;954,10
    """).parts
    assert (part.check, part.closing) == (_RIGHT, Decimal("954.10"))


def test_a_statement_without_any_sign_nor_debt_stays_wrong() -> None:
    """Deux achats le même jour : la dette les expliquerait aussi, à l'envers."""
    text = """
        Date;Libellé;Montant;Solde
        02/12/2026;MARTIN;2,50;997,50
        03/12/2026;LEROY;45,90;
        03/12/2026;MOREAU;82,13;869,47
        04/12/2026;PETIT;3,00;866,47
    """
    (part,) = _read(text).parts
    assert part.closing == Decimal("866.47")
    assert _amounts(part)[3] == "-3.00"
    assert part.check is _WRONG


_RISING = """
    Date;Libellé;Montant;Solde
    03/12/2026;LIBRAIRIE;45,90;545,90
    05/12/2026;EPICERIE;82,13;628,03
    10/12/2026;MERCI;500,00;128,03
    11/12/2026;PARKING;3,00;131,03
"""


def test_balances_that_rise_do_not_say_whose_money_it_is() -> None:
    """Un livret où la personne verse, ou une carte dont la dette grandit : elle le dit."""
    asked = _read(_RISING)
    assert (asked.asks_if_card, asked.is_waiting) == (True, True)
    card = _read(_RISING, is_card=True)
    (part,) = card.parts
    # Aucun solde ne précède la première ligne : ce sont ses mots qui disent qu'elle sort.
    assert _amounts(part) == ["-45.90", "-82.13", "500.00", "-3.00"]
    assert (part.check, part.closing) == (_RIGHT, Decimal("-131.03"))
    assert _doubts(part) == [(LineDoubt.ONLY_WORDS,), (), (), ()]
    savings = _read(_RISING, is_card=False)
    (part,) = savings.parts
    assert _amounts(part)[1:] == ["82.13", "-500.00", "3.00"]
    assert (part.check, part.closing) == (_RIGHT, Decimal("131.03"))
    # Les autres lignes contredisent les mots : ils ne décident plus de celle-ci.
    assert _doubts(part) == [(LineDoubt.NO_SIGN,), (), (), ()]
    for answered in (card, savings):
        assert not answered.is_waiting
        assert not _read(_RISING, layouts=(answered.layout,)).is_waiting


def test_the_balances_of_two_cards_are_read_apart() -> None:
    text = """
        Date;Libellé;Montant;Solde;Compte
        03/12/2026;LIBRAIRIE;45,90;545,90;Carte bleue
        04/12/2026;CINEMA;12,00;92,00;Carte verte
        05/12/2026;EPICERIE;82,13;628,03;Carte bleue
        06/12/2026;MUSEE;9,00;101,00;Carte verte
    """
    assert _read(text).asks_if_card
    (blue, green) = _read(text, is_card=True).parts
    assert [_amounts(part)[1:] for part in (blue, green)] == [["-82.13"], ["-9.00"]]
    assert (blue.closing, green.closing) == (Decimal("-628.03"), Decimal("-101.00"))


def test_balances_that_fall_say_that_the_money_goes_out() -> None:
    falling = """
        Date;Libellé;Montant;Solde
        03/12/2026;LIBRAIRIE;45,90;454,10
        05/12/2026;EPICERIE;82,13;371,97
        10/12/2026;SALAIRE;500,00;871,97
        11/12/2026;PARKING;3,00;868,97
    """
    statement = _read(falling)
    assert not statement.asks_if_card
    assert _amounts(statement.parts[0])[1:] == ["-82.13", "500.00", "-3.00"]


# ─── Les frais ────────────────────────────────────────────────────────────────


def test_balances_say_if_fees_are_already_counted() -> None:
    # 100,00 - 51,00 = 49,00 : le retrait de 50,00 contient déjà son euro de frais.
    part = _only_part("""
        Date;Libellé;Montant;Frais;Solde
        03/12/2026;SALAIRE;100,00;0,00;100,00
        04/12/2026;RETRAIT;-51,00;1,00;49,00
        05/12/2026;RETRAIT;-21,00;1,00;28,00
    """)
    assert _amounts(part) == ["100.00", "-51.00", "-21.00"]
    assert part.check is _RIGHT and not any(_doubts(part))
    # 100,00 - 50,00 - 1,00 = 49,00 : ici, les frais viennent en plus, écrits en négatif.
    part = _only_part("""
        Date;Libellé;Montant;Frais;Solde
        03/12/2026;SALAIRE;100,00;0,00;100,00
        04/12/2026;RETRAIT;-50,00;-1,00;49,00
        05/12/2026;RETRAIT;-20,00;-1,00;28,00
    """)
    assert _amounts(part) == ["100.00", "-51.00", "-21.00"]
    assert part.check is _RIGHT and not any(_doubts(part))


def test_balances_say_it_for_sums_without_a_sign_too() -> None:
    part = _only_part("""
        Date;Libellé;Montant;Frais;Solde
        03/12/2026;SALAIRE;100,00;0,00;100,00
        04/12/2026;RETRAIT;51,00;1,00;49,00
        05/12/2026;RETRAIT;21,00;1,00;28,00
    """)
    assert _amounts(part)[1:] == ["-51.00", "-21.00"]
    assert part.check is _RIGHT


@pytest.mark.parametrize("written", ["", "49,00"])
def test_a_balance_written_once_a_day_says_it_too(written: str) -> None:
    """Rien sur les autres lignes du jour, ou bien le solde du soir répété partout."""
    part = _only_part(f"""
        Date;Libellé;Montant;Frais;Solde
        03/12/2026;SALAIRE;100,00;0,00;100,00
        04/12/2026;RETRAIT;-41,00;1,00;{written}
        04/12/2026;CAFE;-10,00;0,00;49,00
        05/12/2026;PAIN;-21,00;0,00;28,00
    """)
    assert (_amounts(part)[1], part.check) == ("-41.00", _RIGHT)


def test_fees_that_nothing_explains_are_doubtful() -> None:
    text = (
        "Date;Libellé;Montant;Frais\n03/12/2026;SALAIRE;100,00;0,00\n04/12/2026;RETRAIT;-50,00;1,00"
    )
    first = _read(text)
    assert _amounts(first.parts[0]) == ["100.00", "-51.00"]
    assert _doubts(first.parts[0]) == [(), (LineDoubt.FEES,)]
    # Une disposition retenue ne le prouve pas plus ; la personne, si.
    assert any(_doubts(_only_part(text, layouts=(first.layout,))))
    assert not any(_doubts(_only_part(text, roles=first.layout.roles)))


def test_the_fees_of_an_unreadable_amount_are_not_asked() -> None:
    part = _only_part("""
        Date;Libellé;Montant;Frais
        03/12/2026;CAFE;-4,10;0,00
        04/12/2026;RETRAIT;#REF!;1,00
    """)
    assert _doubts(part) == [(), (LineDoubt.NO_AMOUNT,)]


def test_a_net_amount_already_contains_its_fees() -> None:
    part = _only_part("""
        Date;Nom;Avant commission;Commission;Net
        03/12/2026;VENTE;100,00;-3,20;96,80
        04/12/2026;ACHAT;-20,00;0,00;-20,00
    """)
    assert _amounts(part) == ["96.80", "-20.00"]
    assert not any(_doubts(part))


# ─── Les comptes et les devises ───────────────────────────────────────────────


@pytest.mark.parametrize("blank_line", ["\n", ""])
def test_two_accounts_one_under_the_other(blank_line: str) -> None:
    first, second = _read(f"""
        Compte de dépôt n° 00012345678;
        Solde au 28/12/2026 195,90 €

        Date;Libellé;Débit euros;Crédit euros
        24/12/2026;CAFE;4,10;
        03/12/2026;SALAIRE;;100,00{blank_line}
        Numéro de compte;00087654321
        Solde au 28/12/2026 501,10 €

        Date;Libellé;Débit euros;Crédit euros
        27/12/2026;INTERETS;;1,10
    """).parts
    assert (first.name, second.name) == ("Compte de dépôt n° 00012345678", "00087654321")
    assert (_amounts(first), _amounts(second)) == (["100.00", "-4.10"], ["1.10"])
    assert (first.closing, second.closing) == (Decimal("195.90"), Decimal("501.10"))
    assert first.currency == second.currency == "EUR"


def test_one_part_for_each_account_and_each_currency() -> None:
    parts = _read("""
        Compte;Date;Libellé;Montant;Devise
        A0001;24/12/2026;CAFE;-4,10;EUR
        B0002;20/12/2026;INTERETS;1,10;EUR
        A0001;05/12/2026;DINER;-7,30;USD
        A0001;03/12/2026;SALAIRE;100,00;EUR
    """).parts
    assert [(part.name, part.currency, _amounts(part)) for part in parts] == [
        ("A0001", "EUR", ["100.00", "-4.10"]),
        ("B0002", "EUR", ["1.10"]),
        ("A0001", "USD", ["-7.30"]),
    ]


def test_the_account_of_someone_else_is_not_an_account_of_the_person() -> None:
    part = _only_part("""
        Date;Libellé;IBAN;Montant
        24/12/2026;LOYER;XX00 0000 0000 0001;-650,00
        03/12/2026;SALAIRE;XX00 0000 0000 0002;100,00
    """)
    assert (part.name, _amounts(part)) == ("", ["100.00", "-650.00"])


def test_the_balance_under_the_table_belongs_to_its_only_account() -> None:
    part = _only_part("""
        Compte;Date;Libellé;Montant
        A0001;24/12/2026;CAFE;-4,10
        A0001;03/12/2026;SALAIRE;100,00
        ;28/12/2026;Solde au 28/12/2026;195,90
    """)
    assert (part.name, _amounts(part)) == ("A0001", ["100.00", "-4.10"])
    assert (part.closing, part.closing_day) == (Decimal("195.90"), date(2026, 12, 28))


@pytest.mark.parametrize(
    ("text", "currency"),
    [
        ("Date;Libellé;Montant (CHF)\n24/12/2026;CAFE;-4,10", "CHF"),
        ("Date;Libellé;Débit euros;Crédit euros\n24/12/2026;CAFE;4,10;", "EUR"),
        ("Date;Libellé;Montant\n24/12/2026;CAFE;-4,10 €", "EUR"),
        ("Devise : EUR;\n\nDate;Libellé;Montant\n24/12/2026;CAFE;-4,10", "EUR"),
        ("Solde;195,90 €\n\nDate;Libellé;Montant\n24/12/2026;CAFE;-4,10", "EUR"),
        # « $ » est le signe d'une vingtaine de monnaies.
        ("Date;Description;Amount\n2026-12-24;COFFEE;-$4.10", None),
        ("Date;Libellé;Montant\n24/12/2026;CAFE;-4,10", None),
    ],
)
def test_the_currency_is_where_the_bank_writes_it(text: str, currency: str | None) -> None:
    assert _only_part(text).currency == currency


# ─── Ce qui n'a pas eu lieu ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "status",
    [
        *("En attente", "Refusé", "Annulée", "À venir", "PENDING", "REVERTED", "Declined"),
        *("Umsatz vorgemerkt", "Pendiente", "Autorizzato", "Ootel", "Venter", "Avvist"),
    ],
)
def test_what_did_not_happen_is_left_aside_and_counted(status: str) -> None:
    part = _only_part(f"""
        Date;Libellé;Montant;Statut
        27/12/2026;HOTEL;-120,00;{status}
        24/12/2026;CAFE;-4,10;Terminé
    """)
    assert (_labels(part), part.skipped) == (["CAFE"], 1)


def test_a_status_written_in_place_of_the_day_is_understood() -> None:
    part = _only_part("Date;Libellé;Montant\nEn attente;HOTEL;-120,00\n24/12/2026;CAFE;-4,10")
    assert (_labels(part), part.skipped) == (["CAFE"], 1)


def test_a_statement_with_nothing_done_yet_is_one_empty_part() -> None:
    part = _only_part("""
        Date;Libellé;Montant;Devise;Statut
        27/12/2026;HOTEL;-120,00;EUR;En attente
        26/12/2026;HOTEL;-90,00;EUR;En attente
    """)
    assert (part.operations, part.currency, part.skipped) == ((), "EUR", 2)


# ─── Le contrôle du solde ─────────────────────────────────────────────────────


def test_a_balance_wrong_by_one_cent_is_wrong() -> None:
    # 200,00 - 4,10 = 195,90, et non 195,89.
    text = (
        "Date;Libellé;Montant;Solde\n24/12/2026;CAFE;-4,10;195,89\n03/12/2026;SALAIRE;100,00;200,00"
    )
    part = _only_part(text)
    assert (part.check, part.gap) == (_WRONG, Decimal("0.01"))
    # Sans solde sur chaque ligne : 100,00 + 100,00 - 4,10 = 195,90 aussi.
    part = _only_part("""
        Ancien solde au 01/12/2026;100,00
        Nouveau solde au 28/12/2026;195,89

        Date;Libellé;Montant
        24/12/2026;CAFE;-4,10
        03/12/2026;SALAIRE;100,00
    """)
    assert (part.check, part.gap, part.closing) == (_WRONG, Decimal("0.01"), Decimal("195.89"))


def test_a_missing_operation_shows_in_the_balance() -> None:
    # Entre 200,00 et 183,60, il manque 12,30 : 200,00 - 4,10 = 195,90.
    text = (
        "Date;Libellé;Montant;Solde\n24/12/2026;CAFE;-4,10;183,60\n03/12/2026;SALAIRE;100,00;200,00"
    )
    part = _only_part(text)
    assert (part.check, part.gap) == (_WRONG, Decimal("12.30"))


@pytest.mark.parametrize("is_newest_first", [True, False])
def test_the_balance_is_checked_in_both_directions(is_newest_first: bool) -> None:
    # Trois opérations du même jour : seuls les soldes disent laquelle est la dernière.
    lines = ["24/12/2026;C;-1,00;93,00", "24/12/2026;B;-2,00;94,00", "24/12/2026;A;-4,00;96,00"]
    ordered = lines if is_newest_first else lines[::-1]
    part = _only_part("\n".join(["Date;Libellé;Montant;Solde", *ordered]))
    assert (part.check, part.closing) == (_RIGHT, Decimal("93.00"))
    assert _labels(part) == ["A", "B", "C"]


def test_a_right_balance_survives_mixed_lines() -> None:
    # 100 -> 96 -> 94 -> 93 : la chaîne est complète, dans aucun des deux sens du relevé.
    part = _only_part("""
        Date;Libellé;Montant;Solde
        24/12/2026;B;-2,00;94,00
        24/12/2026;A;-4,00;96,00
        24/12/2026;C;-1,00;93,00
    """)
    assert (part.check, part.closing) == (_RIGHT, Decimal("93.00"))


def test_the_same_balance_on_every_line_proves_nothing() -> None:
    text = (
        "Date;Libellé;Montant;Solde\n24/12/2026;CAFE;-4,10;842,17\n03/12/2026;SALAIRE;100,00;842,17"
    )
    part = _only_part(text)
    assert (part.check, part.gap) == (_IMPOSSIBLE, None)
    assert (part.closing, part.closing_day) == (Decimal("842.17"), date(2026, 12, 24))


def test_an_operation_of_zero_leaves_the_balance_as_it_is() -> None:
    part = _only_part("""
        Date;Libellé;Montant;Solde
        03/12/2026;SALAIRE;100,00;100,00
        04/12/2026;CARTE OFFERTE;0,00;100,00
    """)
    assert part.check is _RIGHT


def test_a_balance_on_the_last_line_alone_is_the_closing_one() -> None:
    part = _only_part("""
        Date;Libellé;Montant;Solde
        24/12/2026;CAFE;-4,10;195,90
        23/12/2026;PAIN;-1,10;
        03/12/2026;SALAIRE;100,00;
    """)
    assert (part.check, part.closing) == (_IMPOSSIBLE, Decimal("195.90"))


def test_the_evening_balance_repeated_all_day_is_not_an_error() -> None:
    # 0 + 100 - 5 = 95 le 3 au soir, 95 - 3 - 2 = 90 le 4 au soir, 90 - 1 = 89 le 5.
    text = """
        Date;Libellé;Montant;Solde
        03/12/2026;SALAIRE;100,00;95,00
        03/12/2026;CAFE;-5,00;95,00
        04/12/2026;PAIN;-3,00;90,00
        04/12/2026;THE;-2,00;90,00
        05/12/2026;PAIN;-1,00;89,00
    """
    assert (_only_part(text).check, _only_part(text).closing) == (_RIGHT, Decimal("89.00"))
    part = _only_part(text.replace("-1,00;89,00", "-1,00;88,00"))
    assert (part.check, part.gap) == (_WRONG, Decimal("1.00"))


@pytest.mark.parametrize(
    ("before", "after", "check", "closing"),
    [
        ("Ancien solde;100,00\nNouveau solde;195,90\n\n", "", _RIGHT, "195.90"),
        ("Opening balance;100.00\nClosing balance;195.90\n\n", "", _RIGHT, "195.90"),
        ("Solde au 01/12/2026;100,00\nSolde au 28/12/2026;195,90\n\n", "", _RIGHT, "195.90"),
        ("Solde au 03/12/2026;100,00\nSolde au 24/12/2026;195,90\n\n", "", _RIGHT, "195.90"),
        (
            "",
            "\n28/12/2026;Solde final;195,90;\n01/12/2026;Solde initial;100,00;",
            _RIGHT,
            "195.90",
        ),
        # Sous le tableau, sans suivre ses colonnes.
        ("", "\nAncien solde;100,00\nNouveau solde au 28/12/2026;195,90", _RIGHT, "195.90"),
        ("", "\nCompte n° 00012345678\nSolde final;195,90", _IMPOSSIBLE, "195.90"),
        # Un seul des deux : rien à contrôler, mais le solde sert quand même.
        ("Solde au 28/12/2026;195,90\n\n", "", _IMPOSSIBLE, "195.90"),
        ("New balance;195.90\n\n", "", _IMPOSSIBLE, "195.90"),
        ("Solde;195,90\n\n", "", _IMPOSSIBLE, "195.90"),
        ("Solde débiteur au 28/12/2026;195,90\n\n", "", _IMPOSSIBLE, "-195.90"),
        ("Ancien solde;100,00\n\n", "", _IMPOSSIBLE, None),
        (
            "Solde au 1er décembre 2026;100,00\nSolde au 28 déc. 2026;195,90\n\n",
            "",
            _RIGHT,
            "195.90",
        ),
        # Un titre, et sa somme sur la ligne du dessous.
        ("Solde initial;Solde final\n100,00;195,90\n\n", "", _RIGHT, "195.90"),
        ("Compte;Solde\n00012345678;195,90\n\n", "", _IMPOSSIBLE, "195.90"),
        # Ce que la personne peut dépenser n'est pas ce qu'elle a.
        ("Solde disponible;500,00\n\n", "", _IMPOSSIBLE, None),
    ],
)
def test_balances_written_around_the_operations(
    before: str, after: str, check: BalanceCheck, closing: str | None
) -> None:
    lines = "Date;Libellé;Montant\n24/12/2026;CAFE;-4,10\n03/12/2026;SALAIRE;100,00"
    part = _only_part(f"{before}{lines}{after}")
    assert part.check is check
    assert part.closing == (None if closing is None else Decimal(closing))
    assert _labels(part) == ["SALAIRE", "CAFE"]


@pytest.mark.parametrize(
    ("sentence", "closing"),
    [
        ("Solde au 28/12/2026 : 195,90 €", "195.90"),
        ("Votre solde au 28/12/2026 est de 195,90 euros", "195.90"),
        ("Solde débiteur au 28/12/2026 : 195,90 €", "-195.90"),
        ("Closing balance: 195,90", "195.90"),
        ("Kontostand;195,90 €", "195.90"),
        ("Solde en EUR;195,90", "195.90"),
        ("Compte n° 00012345678;Solde : 195,90 €", "195.90"),
        ("Solde disponible : 500,00 €", None),
        ("Page 1 sur 2", None),
    ],
)
@pytest.mark.parametrize("is_above", [True, False])
def test_a_balance_may_be_said_in_a_sentence(
    sentence: str, closing: str | None, is_above: bool
) -> None:
    lines = "Date;Libellé;Montant\n24/12/2026;CAFE;-4,10\n03/12/2026;SALAIRE;100,00"
    part = _only_part(f"{sentence}\n\n{lines}" if is_above else f"{lines}\n{sentence}")
    assert part.closing == (None if closing is None else Decimal(closing))
    assert _labels(part) == ["SALAIRE", "CAFE"]


def test_a_balance_without_a_day_is_understood_by_its_place() -> None:
    part = _only_part("""
        Date;Libellé;Montant
        ;Solde;195,90
        24/12/2026;CAFE;-4,10
        ;Solde;200,00
        03/12/2026;SALAIRE;100,00
        ;Solde;100,00
    """)
    assert (part.check, part.closing) == (_RIGHT, Decimal("195.90"))


def test_a_balance_in_the_debit_column_is_negative() -> None:
    # Un découvert de 50,00, puis 100,00 de salaire.
    part = _only_part("""
        Date;Libellé;Débit;Crédit
        01/12/2026;Ancien solde;50,00;
        03/12/2026;SALAIRE;;100,00
        28/12/2026;Nouveau solde;;50,00
    """)
    assert (part.check, part.closing) == (_RIGHT, Decimal("50.00"))


def test_a_balance_that_is_owed_is_negative_without_any_sign() -> None:
    part = _only_part("""
        Date;Libellé;Montant
        30/11/2026;ANCIEN SOLDE DEBITEUR;20,00
        24/12/2026;CAFE;-4,10
        28/12/2026;NOUVEAU SOLDE DEBITEUR;24,10
    """)
    assert (part.check, part.closing, _amounts(part)) == (_RIGHT, Decimal("-24.10"), ["-4.10"])


def test_a_balance_that_ignores_the_columns_keeps_its_sign() -> None:
    part = _only_part("""
        Date;Débit;Crédit;Libellé
        24/12/2026;4,10;;CAFE
        03/12/2026;;100,00;SALAIRE
        Nouveau solde;195,90
    """)
    assert part.closing == Decimal("195.90")


_NOVEMBER = """
Ancien solde au 01/11/2026;100,00
Nouveau solde au 30/11/2026;96,00

Date;Libellé;Montant
12/11/2026;CAFE;-4,00
"""
_DECEMBER = """
Ancien solde au 01/12/2026;96,00
Nouveau solde au 28/12/2026;94,00

Date;Libellé;Montant
12/12/2026;PAIN;-2,00
"""


@pytest.mark.parametrize("months", [(_NOVEMBER, _DECEMBER), (_DECEMBER, _NOVEMBER)])
@pytest.mark.parametrize("are_balances_dated", [True, False])
def test_two_months_one_under_the_other_are_checked_from_end_to_end(
    months: tuple[str, str], are_balances_dated: bool
) -> None:
    text = "\n".join(months)
    part = _only_part(text if are_balances_dated else re.sub(r" au [\d/]+;", ";", text))
    assert _labels(part) == ["CAFE", "PAIN"]
    assert (part.check, part.closing) == (_RIGHT, Decimal("94.00"))


def test_a_statement_without_operation_keeps_its_balance() -> None:
    part = _only_part("""
        Date;Libellé;Montant;Devise
        01/12/2026;Solde initial;100,00;EUR
        28/12/2026;Solde final;100,00;EUR
    """)
    assert (part.operations, part.check, part.closing) == ((), _RIGHT, Decimal("100.00"))


# ─── Les jours qu'il couvre ───────────────────────────────────────────────────

_TWO_DAYS = "Date;Libellé;Montant\n03/12/2026;Boulangerie;-4,10\n20/12/2026;Loyer;-600,00\n"


@pytest.mark.parametrize(
    ("around", "first", "last"),
    [
        # Sans rien d'autre, ceux de ses opérations.
        ("{}", "2026-12-03", "2026-12-20"),
        ("Période;du 01/12/2026 au 28/12/2026\n{}", "2026-12-01", "2026-12-28"),
        ("Du;01/12/2026;au;28/12/2026\n{}", "2026-12-01", "2026-12-28"),
        # Rien n'est connu des jours à venir : on est le 29.
        ("Période du 01/12/2026 au 31/12/2026\n{}", "2026-12-01", "2026-12-29"),
        # Le jour de ses soldes : le premier est celui d'avant.
        (
            "Solde au 30/11/2026;1000,00\n{}Solde au 24/12/2026;395,90\n",
            "2026-12-01",
            "2026-12-24",
        ),
        # Une période où ces opérations ne sont pas parle d'autre chose, une année entière aussi.
        ("Taux du 01/10/2026 au 30/11/2026\n{}", "2026-12-03", "2026-12-20"),
        ("Frais du 01/01/2026 au 31/12/2026\n{}", "2026-12-03", "2026-12-20"),
        ("Solde au 31/12/2025;1000,00\n{}Solde au 20/12/2026;395,90\n", "2026-12-03", "2026-12-20"),
        # De deux qui conviennent, la plus courte.
        (
            "Intérêts du 01/10/2026 au 29/12/2026\nRelevé du 01/12/2026 au 22/12/2026\n{}",
            "2026-12-01",
            "2026-12-22",
        ),
    ],
)
def test_the_days_that_a_statement_covers(around: str, first: str, last: str) -> None:
    part = _only_part(around.format(_TWO_DAYS))
    assert (str(part.first_day), str(part.last_day)) == (first, last)
    assert len(part.operations) == 2


def test_a_month_where_nothing_moved_is_known_too() -> None:
    part = _only_part("Période du 01/11/2026 au 30/11/2026\nDate;Libellé;Montant;Solde\n")
    assert (part.first_day, part.last_day) == (date(2026, 11, 1), date(2026, 11, 30))


# ─── Ce qui n'est pas une opération, et ce qui ne se lit pas ──────────────────


def test_totals_and_footers_are_not_operations() -> None:
    part = _only_part("""
        Date;Libellé;Débit;Crédit;Solde
        Ancien solde au 01/12/2026;;;;50,00
        03/12/2026;SALAIRE;;100,00;150,00
        ;;;;
        04/12/2026;SOLDE DE TOUT COMPTE EXEMPLE SAS;;200,00;350,00
        05/12/2026;TOTAL;40,00;;310,00
        Total des opérations;;40,00;300,00;
        ;Total;40,00;300,00;
        Total;3;40,00;300,00;
        Nouveau solde au 28/12/2026;;;;310,00
        Nombre d'opérations;3;;;
        Nombre de crédits;;;2;
        Page 1/1;;;;
        Édité le 28/12/2026;;;;
        28/12/2026;;;;
    """)
    # Un solde de tout compte est un salaire, et une ligne datée « TOTAL », une station-service.
    assert _labels(part) == ["SALAIRE", "SOLDE DE TOUT COMPTE EXEMPLE SAS", "TOTAL"]
    assert _amounts(part) == ["100.00", "200.00", "-40.00"]
    assert (part.check, part.closing_day) == (_RIGHT, date(2026, 12, 28))


def test_a_shop_may_have_the_name_of_a_total_or_of_a_balance() -> None:
    part = _only_part("""
        Date;Libellé;Montant;Zyx
        24/12/2026;0001234;-40,00;Total
        23/12/2026;TOTAL;-30,00;
        22/12/2026;NEW BALANCE;-89,00;
        21/12/2026;APPLE TURNOVER;-2,50;
        ??;TOTAL;-20,00;
        ;Total;-90,00;
    """)
    assert _amounts(part) == ["-20.00", "-2.50", "-89.00", "-30.00", "-40.00"]
    assert part.closing is None


_OPENING, _CLOSING, _TOTAL = LineKind.OPENING, LineKind.CLOSING, LineKind.TOTAL


@pytest.mark.parametrize(
    ("kind", "texts"),
    [
        (
            _OPENING,
            "SOLDE DE DEBUT DE PERIODE|Solde d'ouverture|Solde du relevé précédent"
            "|STATEMENT OPENING BALANCE|BROUGHT FORWARD|Beginning balance as of December 1, 2026"
            "|Dein alter Kontostand|Saldovortrag|SALDO INIZIALE A VOSTRO CREDITO"
            "|Saldo vorig afschrift|Saldo początkowe",
        ),
        (
            _CLOSING,
            "SOLDE DE FIN DE PERIODE|Solde de clôture|Nouveau solde en EUR :"
            "|Balance carried forward to next statement|CARRIED FORWARD|Ending balance on 12/31"
            "|Neuer Kontostand zu Ihren Gunsten|Saldo final em 31-12-2026|Saldo końcowe",
        ),
        (
            LineKind.BALANCE,
            "SOLDE CREDITEUR AU 30/11/2026(*)|SOLDE AU 1ER DECEMBRE 2026|Solde en votre faveur"
            "|Balance at 31 December 2026|Kontostand am 30.11.2026, Auszug Nr. 11"
            "|Kontostand am 31.12.2026 um 20:02 Uhr|Saldo a 31 de diciembre de 2026",
        ),
        (
            _TOTAL,
            "TOTAUX DES MOUVEMENTS|Total des prélèvements|Total deposits and additions"
            "|TOTALS AT END OF PAGE|Übertrag auf Blatt 2|Summe der Belastungen|Totale entrate"
            "|Totaal afgeschreven",
        ),
        (
            None,
            "SOLDE DE TOUT COMPTE|SOLDE LOYER 30 NOVEMBRE 2026|SOLDE 12 FACTURES 2026"
            "|BALANCE GYM CLUB|SALDO DIENST GMBH|CARTE TOTAL PAIEMENT|TOTAL ACCESS A7"
            "|OTHER WITHDRAWALS|OPENING NIGHT THEATRE|LOYER DECEMBRE 2026",
        ),
    ],
)
def test_the_words_of_the_banks(kind: LineKind | None, texts: str) -> None:
    kinds = {text: kind_of_line(text, is_dated=False) for text in texts.split("|")}
    assert kinds == dict.fromkeys(texts.split("|"), kind)


def test_a_line_that_adds_up_is_not_an_operation_even_with_a_day() -> None:
    part = _only_part("""
        Date;Libellé;Débit;Crédit
        03/12/2026;SALAIRE;;100,00
        24/12/2026;CAFE;4,10;
        28/12/2026;TOTAL DES OPERATIONS;4,10;100,00
        28/12/2026;Tout ensemble;4,10;100,00
    """)
    assert _labels(part) == ["SALAIRE", "CAFE", "Tout ensemble"]
    # Au débit et au crédit à la fois : ce n'est pas le montant d'une opération.
    assert part.operations[-1].amount is None
    assert _doubts(part)[-1] == (LineDoubt.NO_AMOUNT,)


@pytest.mark.parametrize("last", ["New Balance", "Solde", "SOLDE INTERMEDIAIRE A FIN DECEMBRE"])
def test_what_may_be_a_balance_is_never_counted_in_silence(last: str) -> None:
    lines = "Date;Libellé;Montant\n03/12/2026;SALAIRE;100,00\n24/12/2026;CAFE;-4,10"
    part = _only_part(f"{lines}\n28/12/2026;{last};95,90")
    assert _doubts(part) == [(), (), (LineDoubt.BALANCE,)]
    # Le solde de départ prouve que c'est celui d'arrivée.
    proven = _only_part(f"Ancien solde;0,00\n\n{lines}\n28/12/2026;{last};95,90")
    assert (_labels(proven), proven.check) == (["SALAIRE", "CAFE"], _RIGHT)
    assert proven.closing == Decimal("95.90")


def test_a_balance_next_to_an_operation_says_that_it_is_one() -> None:
    part = _only_part("""
        Date;Libellé;Montant;Solde
        03/12/2026;SOLDE DE TOUT COMPTE;100,00;250,00
        23/12/2026;NEW BALANCE;-89,00;161,00
        24/12/2026;VIR SOLDE LOYER;-4,10;156,90
    """)
    assert (part.check, _doubts(part)) == (_RIGHT, [(), (), ()])


def test_a_doubtful_line_that_cannot_be_read_is_not_lost() -> None:
    part = _only_part("""
        Date;Libellé;Montant;Solde
        03/12/2026;SALAIRE;100,00;250,00
        24/12/2026;CAFE;-4,10;245,90
        28/12/2026;SOLDE DU LOYER;??;??
    """)
    assert _labels(part) == ["SALAIRE", "CAFE", "SOLDE DU LOYER"]
    assert LineDoubt.NO_AMOUNT in _doubts(part)[-1]


def test_the_amount_of_the_balance_is_not_the_one_of_an_operation() -> None:
    part = _only_part("""
        Date;Libellé;Montant;Solde
        30/11/2026;SOLDE REPRIS;150,00;150,00
        03/12/2026;SALAIRE;100,00;250,00
        24/12/2026;CAFE;-4,10;245,90
    """)
    assert (part.check, _labels(part)) == (_RIGHT, ["SALAIRE", "CAFE"])


def test_a_second_table_of_something_else_is_left_out() -> None:
    part = _only_part("""
        Date;Libellé;Montant
        24/12/2026;CAFE;-4,10
        03/12/2026;SALAIRE;100,00

        Catégorie;Total
        Alimentation;-4,10
        Revenus;100,00
    """)
    assert _labels(part) == ["SALAIRE", "CAFE"]


def test_a_line_that_cannot_be_read_is_shown_not_lost() -> None:
    part = _only_part("""
        Date;Libellé;Montant
        27/12/2026;CAFE;-4,10
        ??;BOULANGERIE;-1,10
        05/12/2026;MARCHE;#REF!
        03/12/2026;SALAIRE;100,00
        ;LOYER;-650,00
    """)
    no_day, no_amount = (LineDoubt.NO_DAY,), (LineDoubt.NO_AMOUNT,)
    assert _labels(part) == ["LOYER", "SALAIRE", "MARCHE", "BOULANGERIE", "CAFE"]
    assert _days(part) == ["None", "2026-12-03", "2026-12-05", "None", "2026-12-27"]
    assert _amounts(part) == ["-650.00", "100.00", "None", "-1.10", "-4.10"]
    assert _doubts(part) == [no_day, (), no_amount, no_day, ()]
    assert [line.is_complete for line in part.operations] == [False, True, False, False, True]


def test_a_later_date_is_doubtful() -> None:
    part = _only_part("Date;Libellé;Montant\n30/12/2026;LOYER;-650,00\n29/12/2026;CAFE;-4,10")
    assert _doubts(part) == [(), (LineDoubt.LATER,)]


def test_operations_of_one_day_stay_in_their_order() -> None:
    lines = "24/12/2026;B;-1,00\n24/12/2026;A;-2,00"
    assert _labels(_only_part(f"Date;Libellé;Montant\n{lines}")) == ["B", "A"]


def test_the_same_operation_written_twice_is_two_operations() -> None:
    line = "24/12/2026;CAFE;-4,10\n"
    assert _amounts(_only_part(f"Date;Libellé;Montant\n{line}{line}")) == ["-4.10", "-4.10"]


def test_a_label_is_never_longer_than_the_ledger_accepts() -> None:
    part = _only_part(f"Date;Libellé;Montant\n24/12/2026;{'CAFE DU PORT ' * 40};-4,10")
    (label,) = _labels(part)
    assert len(label) <= 200 and label.startswith("CAFE DU PORT CAFE")


@pytest.mark.parametrize(
    ("titles", "cells", "label"),
    [
        ("Libellé;Type", "CAFE DU PORT;Carte", "CAFE DU PORT Carte"),
        ("Libellé;Type", ";Carte", "Carte"),
        ("Libellé;Type", "PAIEMENT CARTE CAFE;Carte", "PAIEMENT CARTE CAFE"),
        ("Libellé;Solde", "Retrait;95,90", "Retrait"),
        (
            "Bénéficiaire;Communication",
            "Café  du port;CARTE CAFE DU PORT 24/12",
            "CARTE CAFE DU PORT 24/12",
        ),
        # Deux textes qui n'ont en commun que leurs chiffres, en cyrillique.
        ("Libellé;Communication", "КАФЕ 12;МЕТРО 12", "КАФЕ 12 МЕТРО 12"),
        # Un intitulé inconnu près d'intitulés connus.
        ("Zyx;Catégorie", "CAFE DU PORT;Repas", "CAFE DU PORT"),
        ("Zyx;Date valeur", "CAFE;26 déc. 2026", "CAFE"),
        ("Zyx;Qwx", "CAFE;000123456789", "CAFE"),
        ("Type de libellé;Libellé", "Carte;CAFE", "CAFE"),
        # Une catégorie n'est pas un libellé, même plus longue.
        ("Libellé;Catégorie", "CAFE;Alimentation et restaurants", "CAFE"),
        # Le libellé déborde sur une colonne sans intitulé.
        ("Libellé; ", "PAIEMENT;CAFE DU PORT", "PAIEMENT CAFE DU PORT"),
    ],
)
def test_the_label_says_everything_once(titles: str, cells: str, label: str) -> None:
    assert _labels(_only_part(f"Date;Montant;{titles}\n24/12/2026;-4,10;{cells}")) == [label]


def test_a_label_goes_on_under_its_operation() -> None:
    part = _only_part("""
        Date;Libellé;Détail;Débit;Crédit
        24/12/2026;PAIEMENT PAR CARTE;;4,10;
        ;CAFE DU PORT 23/12;;;
        03/12/2026;VIREMENT;;;100,00
        ;EXEMPLE;SAS;;
        ;SALAIRE DE NOVEMBRE;;;

        ;Document sans valeur légale;;;
    """)
    assert _labels(part) == [
        "VIREMENT EXEMPLE SAS SALAIRE DE NOVEMBRE",
        "PAIEMENT PAR CARTE CAFE DU PORT 23/12",
    ]


@pytest.mark.parametrize(
    ("references", "kept"),
    [
        (("AB2612240001", "AB2612240002"), ["AB2612240001", "AB2612240002"]),
        # Des numéros qui recommencent à chaque relevé ne reconnaissent rien.
        (("1", "2"), ["", ""]),
        (("CARTE", "VIREMENT"), ["", ""]),
    ],
)
def test_only_a_unique_reference_is_kept(references: tuple[str, str], kept: list[str]) -> None:
    first, second = references
    part = _only_part(f"""
        Date;Libellé;Montant;Référence
        23/12/2026;CAFE;-4,10;{first}
        24/12/2026;CAFE;-4,10;{second}
    """)
    assert [operation.reference for operation in part.operations] == kept


def test_a_reference_used_twice_is_forgotten_even_in_a_known_layout() -> None:
    text = "Date;Libellé;Montant;Référence\n23/12/2026;A;-1,00;AB0001\n24/12/2026;B;-1,00;AB0002"
    layout = _read(text).layout
    assert ColumnRole.REFERENCE in layout.roles
    part = _only_part(text.replace("AB0002", "AB0001"), layouts=(layout,))
    assert [operation.reference for operation in part.operations] == ["", ""]


# ─── Les fichiers vides ou abîmés ─────────────────────────────────────────────


@pytest.mark.parametrize(
    "rows",
    [[], [[]], [[""], ["", ""]], [["Bonjour"], ["une lettre", "pas un relevé"]], [["1", "2"]]],
)
def test_a_file_without_operations_table_gives_nothing(rows: list[list[str]]) -> None:
    statement = read_statement(rows, TODAY)
    assert (statement.columns, statement.parts) == ((), ())
    assert not statement.asks_day_order


def test_titles_alone_are_an_empty_statement() -> None:
    statement = _read("Date;Libellé;Montant")
    assert [part.operations for part in statement.parts] == [()]
    assert [column.role for column in statement.columns] == [_DAY, _LABEL, _AMOUNT]


@pytest.mark.parametrize(
    "cell",
    [
        *("\x00", "9" * 50_000, "1," * 20_000, "-" * 20_000, " " * 20_000 + "1", "a 1 " * 10_000),
        *("²³", "1e999", "NaN", "31/12/9999", "00/00/0000", "20261332", "=1+1", "€", "--5", "( 5"),
        *("🍕🍕", "\u202e12,50", "Total", "Solde", "Date;Montant"),
        *(float("nan"), float("inf"), 1e308, 5e-324, date.min, date.max, True),
    ],
    ids=lambda cell: ascii(cell)[:12],
)
def test_an_absurd_cell_breaks_nothing(cell: str | float | date) -> None:
    lines = [
        ["24/12/2026", "CAFE", "-4,10", "95,90"],
        ["23/12/2026", "SALAIRE", "100,00", "100,00"],
    ]
    for at in range(4):
        broken = [[*lines[0][:at], cell, *lines[0][at + 1 :]], lines[1], [cell], [cell] * 5]
        for titles in ([], [["Date", "Libellé", "Montant", "Solde"]]):
            for part in read_statement([[cell], *titles, *broken], TODAY).parts:
                assert all(len(operation.label) <= 200 for operation in part.operations)


def test_nothing_private_shows_in_a_log(tmp_path: Path) -> None:
    written = repr(_read_bank("Swedbank", tmp_path))
    for secret in ("EE00", "PAGAR", "12.50", "2187.25", "2026120300000001"):
        assert secret not in written
