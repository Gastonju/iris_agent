"""Relevés inventés, aux mises en page des vraies banques : aucun mot ni montant n'est réel."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from tests._pdf_files import table_row, write_pdf

_TOP = 842
_LINES_A_PAGE = 14
# Jour, libellé, suite du libellé, montant : négatif s'il sort.
OPERATIONS = (
    ("04/05/2026", "CARTE 02/05/26 BOULANGERIE TEST CB*0000", "", "-4,20"),
    ("04/05/2026", "VIR SEPA MARTIN EXEMPLE", "Loyer partage mai", "350,00"),
    ("05/05/2026", "PRLV SEPA FOURNISSEUR ENERGIE", "REF 000111222", "-61,37"),
    ("06/05/2026", "CARTE 05/05/26 SUPERMARCHE FICTIF CB*0000", "", "-1 083,15"),
    ("07/05/2026", "VIR INST EMPLOYEUR INVENTE", "Salaire mai 2026", "1 912,44"),
    ("11/05/2026", "RETRAIT DAB 10/05/26 GARE TEST CB*0000", "", "-60,00"),
    ("12/05/2026", "CARTE 11/05/26 CINEMA FICTIF CB*0000", "", "-11,90"),
    ("13/05/2026", "AVOIR 12/05/26 MAGASIN TEST CB*0000", "", "25,99"),
    ("18/05/2026", "VIR SEPA PROPRIETAIRE EXEMPLE", "LOYER MAI", "-700,00"),
    ("20/05/2026", "PRLV SEPA OPERATEUR MOBILE TEST", "REF 000333444", "-12,99"),
    ("21/05/2026", "CARTE 20/05/26 LIBRAIRIE FICTIVE CB*0000", "", "-18,50"),
    ("22/05/2026", "*FRAIS PAIEMENT HORS ZONE EURO", "", "-1,08"),
    ("26/05/2026", "VIR INST AMI INVENTE", "Restaurant du 23 mai 2026", "22,00"),
    ("28/05/2026", "CARTE 27/05/26 STATION TEST CB*0000", "", "-48,06"),
    ("29/05/2026", "CARTE 28/05/26 PHARMACIE FICTIVE CB*0000", "", "-7,35"),
    ("30/05/2026", "PRLV SEPA SALLE DE SPORT TEST", "", "-29,90"),
)


def amount(text: str) -> Decimal:
    """« 1 083,15 » en nombre."""
    return Decimal(text.replace(" ", "").replace(",", "."))


def written(value: Decimal) -> str:
    """Un nombre comme une banque française l'écrit, sans son signe."""
    return f"{abs(value):,.2f}".replace(",", " ").replace(".", ",")


MOVED = sum((amount(text) for *_, text in OPERATIONS), Decimal(0))


def online_bank(path: Path, opening: str = "120,50") -> Path:
    """Un cadre en haut de chaque page, des intitulés sur trois lignes, aucun signe nulle part.

    Le solde final est écrit sous « Débit » s'il est négatif, sous « Crédit » sinon.
    """
    closing = amount(opening) + MOVED
    chunks = [
        OPERATIONS[at : at + _LINES_A_PAGE] for at in range(0, len(OPERATIONS), _LINES_A_PAGE)
    ]
    pages = []
    for number, chunk in enumerate(chunks, start=1):
        top = 301 if number == 1 else 106
        rows = _frame(top, f"{number}/{len(chunks)}")
        y = top + 83.0
        rows += [table_row(_TOP - y, (379, "MOUVEMENTS EN EUR"), size=10)]
        rows += _titles(y + 20)
        y += 46
        if number == 1:
            rows.append(_line(y, (327, "SOLDE AU : 30/04/2026"), _side(amount(opening))))
        for day, label, more, text in chunk:
            y += 11.7
            value = amount(text)
            rows.append(_line(y, (46, day), (95, label), (375, day), _side(value)))
            if more:
                y += 11.7
                rows.append(_line(y, (113, more)))
        if number == len(chunks):
            y += 20
            rows.append(_line(y, (146, "Nouveau solde en EUR :"), _side(closing)))
            y += 20
            rows.append(
                _line(y, (146, "Montant frais bancaires* :"), (-480, "1,08"), (-545, "0,00"))
            )
        rows.append(
            _line(790, (60, "Banque Inventée - SA au capital de 100 000,00 € - RCS Test 000"))
        )
        rows.append(_line(800, (60, "* Montant de l'ensemble des frais du mois")))
        pages.append("\n".join(rows))
    return write_pdf(path, *pages)


def _frame(top: float, page: str) -> list[str]:
    return [
        _line(top, (47, "Date"), (95, "N° de RIB"), (262, "Devise"), (293, "Période"))
        + "\n"
        + _line(top, (412, "Montant du*"), (472, "TAEG*"), (524, "Page")),
        _line(top + 11, (95, "Banque"), (129, "Guichet"), (163, "N° de compte"), (228, "Clé RIB")),
        _line(
            top + 23,
            *((46, "30/05/2026"), (97, "00000"), (131, "00000"), (167, "00000000000")),
            *((237, "00"), (266, "EUR"), (296, "du 30/04/2026 au 30/05/2026")),
            *((422, "200,00 €"), (473, "8,000000 %"), (531, page)),
        ),
    ]


def _titles(y: float) -> list[str]:
    return [
        _line(y, (47, "Date")),
        _line(y + 6.5, (96, "Libellé"), (381, "Valeur"), (442, "Débit"), (507, "Crédit")),
        _line(y + 13, (47, "opération")),
    ]


def _side(value: Decimal) -> tuple[float, str]:
    return (-480 if value < 0 else -545, written(value))


def _line(y: float, *cells: tuple[float, str]) -> str:
    return table_row(_TOP - y, *cells, size=8)


# ─── Les mêmes opérations, à la façon de banques d'une vingtaine de pays ──────

_CARD = "CB*"
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


@dataclass(frozen=True)
class Written:
    """Une opération, telle qu'un relevé l'écrit.

    Attributes:
        day: Son jour.
        label: Son libellé.
        more: La suite du libellé, souvent vide.
        value: Son montant, négatif s'il sort.
        balance: Le solde du compte juste après elle.
        opens: Vrai pour la première de son jour.
        closes: Vrai pour la dernière de son jour.
    """

    day: date
    label: str
    more: str
    value: Decimal
    balance: Decimal
    opens: bool
    closes: bool


def _all_written() -> tuple[Written, ...]:
    days = [date(int(day[6:]), int(day[3:5]), int(day[:2])) for day, *_ in OPERATIONS]
    found, balance = [], OPENING
    for at, (_, label, more, text) in enumerate(OPERATIONS):
        balance += amount(text)
        opens = at == 0 or days[at - 1] != days[at]
        closes = at + 1 == len(days) or days[at + 1] != days[at]
        found.append(Written(days[at], label, more, amount(text), balance, opens, closes))
    return tuple(found)


OPENING = Decimal("120.50")
CLOSING = OPENING + MOVED
WRITTEN = _all_written()
_OUT = sum((one.value for one in WRITTEN if one.value < 0), Decimal(0))
_IN = sum((one.value for one in WRITTEN if one.value > 0), Decimal(0))
_CARD_ONLY = tuple(one for one in WRITTEN if _CARD in one.label and "DAB" not in one.label)

Cells = Sequence[tuple[float, str]]
Style = Callable[[Decimal], str]


@dataclass(frozen=True)
class Shape:
    """Une présentation.

    Attributes:
        lines: Les lignes qu'elle écrit pour une opération. La première est plus espacée.
        titles: Ses lignes d'intitulés.
        head: Les phrases en haut du relevé.
        before: Les lignes entre les intitulés et la première opération.
        after: Celles qui suivent la dernière.
        operations: Les opérations écrites, dans l'ordre du relevé.
        breaks_at: Rang des opérations qui commencent une page.
        is_proven: Vrai si ses soldes prouvent que tout est lu.
    """

    lines: Callable[[Written], Sequence[Cells]]
    titles: Sequence[Cells] = ()
    head: Sequence[str] = ()
    before: Sequence[Cells] = ()
    after: Sequence[Cells] = ()
    operations: Sequence[Written] = WRITTEN
    breaks_at: Sequence[int] = ()
    is_proven: bool = True

    def write(self, path: Path) -> Path:
        """Écrit le relevé."""
        sheet = Sheet()
        for sentence in self.head:
            sheet.add((50, sentence), gap=14)
        sheet.add(gap=20)
        for cells in (*self.titles, *self.before):
            sheet.add(*cells)
        for at, one in enumerate(self.operations):
            if at in self.breaks_at:
                sheet.turn()
            for rank, cells in enumerate(self.lines(one)):
                sheet.add(*cells, gap=9 if rank else 14)
        for cells in self.after:
            sheet.add(*cells, gap=18)
        return sheet.write(path)


class Sheet:
    """Des lignes posées l'une sous l'autre, page après page."""

    def __init__(self) -> None:
        self._pages: list[list[str]] = [[]]
        self._y = 60.0

    def add(self, *cells: tuple[float, str], gap: float = 12) -> None:
        """Ajoute une ligne, vide sans cellule."""
        self._y += gap
        if cells:
            self._pages[-1].append(_line(self._y, *cells))

    def turn(self) -> None:
        """Commence une page."""
        self._pages.append([])
        self._y = 60.0

    def write(self, path: Path, font: str = "Helvetica") -> Path:
        """Écrit le fichier."""
        return write_pdf(path, *map("\n".join, self._pages), font=font)


def _english(value: Decimal) -> str:
    return f"{abs(value):,.2f}"


def _german(value: Decimal) -> str:
    return written(value).replace(" ", ".")


def _swiss(value: Decimal) -> str:
    return _english(value).replace(",", "'")


def _minus(value: Decimal, style: Style) -> str:
    return ("-" if value < 0 else "") + style(value)


def _sides(value: Decimal, out: float, entered: float, style: Style = written) -> tuple[float, str]:
    """Un montant sans signe, sous « Débit » ou sous « Crédit »."""
    return (-out if value < 0 else -entered, style(value))


def _detail(x: float, one: Written) -> list[Cells]:
    """La suite du libellé, sur sa propre ligne."""
    return [[(x, one.more)]] if one.more else []


def _month(one: Written) -> str:
    return _MONTHS[one.day.month - 1]


def _french_columns(one: Written) -> Sequence[Cells]:
    day = f"{one.day:%d.%m}"
    return [
        [(45, day), (80, day), (130, one.label), _sides(one.value, 465, 545)],
        *_detail(130, one),
    ]


def _in_francs(value: Decimal) -> tuple[float, str]:
    return (-545, written(value * Decimal("6.55957")))


def _old_francs(one: Written) -> Sequence[Cells]:
    francs = _in_francs(one.value)
    first = [(45, f"{one.day:%d/%m}"), (90, one.label), _sides(one.value, 370, 450), francs]
    return [first, *_detail(90, one)]


def _booked_below(one: Written) -> Sequence[Cells]:
    sign, day = "-" if one.value < 0 else "+", f"{one.day:%d.%m.%Y}"
    return [
        [(50, one.label), (330, day), (-550, f"{sign}{_german(one.value)} €")],
        [(50, one.more or "Mastercard - Courses")],
        [(50, f"Date de valeur {day}")],
    ]


def _daily_balance(one: Written) -> Sequence[Cells]:
    balance = [(-565, _minus(one.balance, _english))] if one.closes else []
    day = f"{one.day.month}/{one.day.day}"
    first = [(50, day), (100, one.label), _sides(one.value, 505, 435, _english), *balance]
    return [first, *_detail(100, one)]


def _day_once(one: Written) -> Sequence[Cells]:
    day = [(50, f"{one.day:%d} {_month(one)} 26")] if one.opens else []
    owed = " D" if one.balance < 0 else ""
    balance = [(-545, _english(one.balance) + owed)] if one.closes else []
    first = [*day, (110, one.label), _sides(one.value, 395, 465, _english), *balance]
    return [first, *_detail(110, one)]


def _letter_after(one: Written) -> Sequence[Cells]:
    day = f"{one.day:%d.%m.}"
    letter = (540, "S" if one.value < 0 else "H")
    first = [(50, day), (95, day), (140, one.label), (-535, _german(one.value)), letter]
    return [first, *_detail(140, one)]


def _day_above(one: Written) -> Sequence[Cells]:
    mark = "-" if one.value < 0 else ""
    amount_ = (-460 if one.value < 0 else -545, _german(one.value) + mark)
    above = [[(50, f"Buchungsdatum: {one.day:%d.%m.%Y}")]] if one.opens else []
    return [*above, [(50, one.label), (330, f"{one.day:%d.%m.}"), amount_], *_detail(50, one)]


def _day_as_title(one: Written) -> Sequence[Cells]:
    above = [[(50, f"Lundi {one.day.day} mai {one.day.year}")]] if one.opens else []
    sign = "-" if one.value < 0 else "+"
    return [*above, [(60, one.label), (-545, f"{sign}{written(one.value)} €")], *_detail(60, one)]


def _day_and_balance_as_title(one: Written) -> Sequence[Cells]:
    end = next(each for each in WRITTEN if each.day == one.day and each.closes).balance
    said = f"Saldo do dia: {_minus(end, lambda value: f'R$ {_german(value)}')}"
    above = [[(50, f"{one.day.day} de Maio de 2026"), (300, said)]] if one.opens else []
    amount_ = (-460, _minus(one.value, lambda value: f"R$ {_german(value)}"))
    balance = (-550, _minus(one.balance, lambda value: f"R$ {_german(value)}"))
    return [*above, [(50, one.label), amount_, balance]]


def _amount_below(one: Written) -> Sequence[Cells]:
    amount_ = (-480, ("- $" if one.value < 0 else "+ $") + _english(one.value))
    balance = (-550, ("-$" if one.balance < 0 else "$") + _english(one.balance))
    first = [(50, f"May {one.day.day}"), (100, one.label)]
    if not one.more:
        return [[*first, amount_, balance]]
    return [[*first, balance], [(100, one.more), amount_]]


def _three_lines(one: Written) -> Sequence[Cells]:
    sums = [(-455, _german(one.value)), (-545, _minus(one.balance, _german) + " EUR")]
    return [[(50, f"{one.day:%d-%m-%Y}"), (120, one.label)], [(120, "Oficina 0000 REF")], sums]


def _day_in_three(one: Written) -> Sequence[Cells]:
    sums = [_sides(one.value, 505, 425, _german), (-560, _minus(one.balance, _german))]
    return [
        [(50, f"{one.day:%d}")],
        [(50, "Mai"), (100, "Umsatz"), (180, one.label), *sums],
        [(50, "2026")],
    ]


def _day_cut(one: Written) -> Sequence[Cells]:
    day = f"{one.day:%d/%m/%Y}"
    sums = [(-465, _minus(one.value, _english)), (-550, _minus(one.balance, _english))]
    return [[(50, day[:-1]), (110, one.label), *sums], [(50, day[-1])]]


def _two_days(one: Written) -> Sequence[Cells]:
    day = f"{one.day:%Y.%m.%d}"
    sums = [_sides(one.value, 425, 480), (-545, _minus(one.balance, written))]
    return [[(50, day), (120, one.label), *sums], [(50, day), (120, one.more or "Tytul")]]


def _refund_marked_below(one: Written) -> Sequence[Cells]:
    first = [(50, f"{one.day:%d.%m.%y}"), (110, one.label), (-545, _english(one.value))]
    return [first, [(-545, "CR")]] if one.value > 0 else [first]


def _amount_above(one: Written) -> Sequence[Cells]:
    sign = "- $" if one.value < 0 else "+ $"
    return [
        [(-545, sign + _english(one.value))],
        [(50, f"{one.day:%d} MAY 2026"), (120, one.label)],
    ]


def _stuck_day(one: Written) -> Sequence[Cells]:
    owed = "OD" if one.balance < 0 else ""
    balance = [(-545, _english(one.balance) + owed)] if one.closes else []
    return [
        [
            (50, one.label),
            _sides(one.value, 345, 415, _english),
            (450, f"MAY{one.day:%d}"),
            *balance,
        ]
    ]


def _of_a_card(lines: Callable[[Written], Sequence[Cells]], *titles: Cells) -> Shape:
    head = ["Abrechnung vom 31.05.2026"]
    return Shape(lines, titles, head, operations=_CARD_ONLY, is_proven=False)


_NUMBER = "Compte n° 00011122233"
_OLD = f"Ancien solde au 30/04/2026 : {written(OPENING)} EUR"
_NEW = f"Nouveau solde au 31/05/2026 : {written(CLOSING)} EUR"

SHAPES: Mapping[str, Shape] = {
    "two dates without year": Shape(
        _french_columns,
        [
            [(45, "Date"), (80, "Date")],
            [(45, "opé."), (80, "valeur"), (130, "Libellé"), (440, "Débit"), (520, "Crédit")],
        ],
        ["RELEVE DE COMPTE", _NUMBER, "Date d'arrêté : 29 mai 2026"],
        [[(130, "Ancien solde créditeur au 30.04.2026"), (-545, written(OPENING))]],
        [
            [(130, "Total des opérations"), (-465, written(_OUT)), (-545, written(_IN))],
            [(130, "Nouveau solde créditeur au 29.05.2026"), (-545, written(CLOSING))],
        ],
    ),
    "old francs beside, currency sign of an old font": Shape(
        _old_francs,
        [
            [(45, "Date"), (90, "Opérations"), (330, "Débit (¤)"), (410, "Crédit (¤)")]
            + [(490, "Soit en francs")]
        ],
        ["Relevé de vos comptes - n° 5", "Compte Courant n° 00 111 22A 033"],
        [[(90, "Ancien solde au 30/04/2026"), (-450, written(OPENING)), _in_francs(OPENING)]],
        [[(90, "Nouveau solde au 30/05/2026"), (-450, written(CLOSING)), _in_francs(CLOSING)]],
    ),
    "label then day, signed": Shape(
        _booked_below,
        [[(50, "Description"), (330, "Date de réservation"), (510, "Montant")]],
        ["Relevé de compte", "01.05.2026 jusqu'au 31.05.2026"],
        after=[
            [(50, "Votre ancien solde"), (-550, f"+{_german(OPENING)} €")],
            [(50, "Votre nouveau solde"), (-550, f"+{_german(CLOSING)} €")],
        ],
        breaks_at=(8,),
    ),
    "US, balance at the end of each day": Shape(
        _daily_balance,
        [
            [(400, "Deposits/"), (460, "Withdrawals/"), (525, "Ending daily")],
            [(50, "Date"), (100, "Description"), (400, "Additions"), (460, "Subtractions")]
            + [(525, "balance")],
        ],
        [
            "Everyday Checking",
            "Statement period 05/01/2026 - 05/31/2026",
            f"Beginning balance on 5/1  ${_english(OPENING)}",
        ],
        after=[[(50, "Totals"), (-435, _english(_IN)), (-505, _english(_OUT))]],
    ),
    "UK, each day once": Shape(
        _day_once,
        [[(50, "Date"), (110, "Details"), (360, "Paid out"), (430, "Paid in"), (510, "Balance")]],
        ["Your Bank Account details", "1 May to 31 May 2026"],
        [[(50, "30 Apr 26"), (110, "BALANCE BROUGHT FORWARD"), (-545, _english(OPENING))]],
        [[(50, "31 May 26"), (110, "BALANCE CARRIED FORWARD"), (-545, _english(CLOSING))]],
    ),
    "Germany, S or H after the sum": Shape(
        _letter_after,
        [[(50, "Bu-Tag"), (95, "Wert"), (140, "Vorgang")]],
        ["Kontoauszug Nr. 5/2026", "Kontonummer 111222333"],
        [[(300, "alter Kontostand vom 30.04.2026"), (-535, _german(OPENING)), (540, "H")]],
        [[(300, "neuer Kontostand vom 29.05.2026"), (-535, _german(CLOSING)), (540, "H")]],
    ),
    "Germany, day above, minus behind": Shape(
        _day_above,
        [
            [(50, "Angaben zu den Umsätzen"), (330, "Valuta"), (400, "Zu Ihren Lasten")]
            + [(490, "Zu Ihren Gunsten")]
        ],
        ["Kontoauszug vom 31.05.2026"],
        [[(50, "Alter Kontostand vom 30.04.2026"), (-545, _german(OPENING))]],
        [[(50, "Neuer Kontostand vom 31.05.2026"), (-545, _german(CLOSING))]],
    ),
    "Netherlands, Af or Bij": Shape(
        lambda one: [
            [(50, f"{one.day:%d-%m-%Y}"), (120, one.label), (400, "BA"), (-520, _german(one.value))]
            + [(525, "Af" if one.value < 0 else "Bij")]
        ],
        [[(50, "Datum"), (120, "Naam / Omschrijving"), (400, "Code"), (490, "Bedrag (EUR)")]],
        [f"Beginsaldo {_german(OPENING)} EUR", f"Eindsaldo {_german(CLOSING)} EUR"],
    ),
    "Switzerland, value date between the sums": Shape(
        lambda one: [
            [(50, f"{one.day:%d.%m.%Y}"), (110, one.label), _sides(one.value, 380, 440, _swiss)]
            + [(455, f"{one.day:%d.%m.%Y}"), (-560, _minus(one.balance, _swiss))]
        ],
        [
            [(50, "Date"), (110, "Booking text"), (340, "Debit CHF"), (400, "Credit CHF")]
            + [(455, "Value date"), (515, "Balance CHF")]
        ],
        operations=WRITTEN[::-1],
    ),
    "Argentina, debits already negative": Shape(
        lambda one: [
            [(50, f"{one.day:%d/%m/%y}"), (110, one.label)]
            + [(-420 if one.value < 0 else -490, _minus(one.value, _german))]
            + [(-560, _minus(one.balance, _german))]
        ],
        [[(50, "FECHA"), (110, "CONCEPTO"), (380, "DEBITO"), (450, "CREDITO"), (520, "SALDO")]],
        [f"SALDO ANTERIOR {_german(OPENING)}"],
    ),
    "Brazil, day and balance above": Shape(
        _day_and_balance_as_title,
        head=["Extrato Conta Corrente", "Período: 01/05/2026 a 31/05/2026"],
    ),
    "Canada, MAY04 after the sums": Shape(
        _stuck_day,
        [
            [(50, "Description"), (300, "Withdrawals"), (380, "Deposits"), (450, "Date")]
            + [(510, "Balance")]
        ],
        ["Statement of account", "APR 30/26 - MAY 29/26"],
        [[(50, "STARTING BALANCE"), (450, "APR30"), (-545, _english(OPENING))]],
    ),
    "04MAY": Shape(
        lambda one: [
            [(50, f"{one.day:%d}MAY"), (110, one.label), _sides(one.value, 420, 490, _english)]
            + [(-560, _english(one.balance) + (" DR" if one.balance < 0 else ""))]
        ],
        [
            [(50, "DATE"), (110, "PARTICULARS"), (370, "WITHDRAWALS"), (450, "DEPOSITS")]
            + [(520, "BALANCE")]
        ],
        ["STATEMENT OF ACCOUNT", "FROM 01MAY2026 TO 31MAY2026"],
        [[(50, "30APR"), (110, "B/F BALANCE"), (-560, _english(OPENING))]],
        [[(110, "C/F BALANCE"), (-560, _english(CLOSING))]],
    ),
    "Malaysia, sign behind": Shape(
        lambda one: [
            [(50, f"{one.day:%d/%m/%y}"), (120, one.label)]
            + [(-460, _english(one.value) + ("-" if one.value < 0 else "+"))]
            + [(-560, _english(one.balance) + ("DR" if one.balance < 0 else ""))]
        ],
        [
            [(50, "ENTRY DATE"), (120, "TRANSACTION DESCRIPTION"), (380, "TRANSACTION AMOUNT")]
            + [(500, "STATEMENT BALANCE")]
        ],
        before=[[(120, "BEGINNING BALANCE"), (-560, _english(OPENING))]],
        after=[[(50, "ENDING BALANCE :"), (-560, _english(CLOSING))]],
    ),
    "one column, no sign, both balances": Shape(
        lambda one: [
            [(50, f"{one.day:%d/%m/%Y}"), (120, one.label), (-545, written(one.value))],
            *_detail(120, one),
        ],
        [[(50, "Date"), (120, "Libellé"), (500, "Montant")]],
        ["Relevé de compte", _NUMBER, _OLD],
        after=[[(50, _NEW)]],
    ),
    "titles that say nothing": Shape(
        lambda one: [[(50, f"{one.day:%d/%m/%Y}"), (120, one.label), _sides(one.value, 465, 545)]],
        [[(50, "Date"), (120, "Libellé"), (430, "Colonne A"), (510, "Colonne B")]],
        ["Situation de compte", _NUMBER, _OLD],
        after=[[(50, _NEW)]],
    ),
    "sums before the label": Shape(
        lambda one: [[(50, f"{one.day:%d/%m/%Y}"), _sides(one.value, 155, 230), (260, one.label)]],
        [[(50, "Date"), (120, "Débit"), (190, "Crédit"), (260, "Libellé")]],
        [_NUMBER, _OLD, _NEW],
    ),
    "each day is a title": Shape(
        _day_as_title,
        head=["Historique du compte", "Du 1 mai 2026 au 31 mai 2026"],
        is_proven=False,
    ),
    "amount on the second line": Shape(
        _amount_below,
        [[(50, "DATE"), (100, "DESCRIPTION"), (430, "AMOUNT"), (510, "BALANCE")]],
        ["Checking - 00011122", "STATEMENT PERIOD May 1 - May 31, 2026"],
        [[(50, "May 1"), (100, "Opening Balance"), (-550, f"${_english(OPENING)}")]],
        [[(50, "May 31"), (100, "Closing Balance"), (-550, f"${_english(CLOSING)}")]],
    ),
    "amount above the day": Shape(
        _amount_above,
        head=["Estado de cuenta", "Del 01 MAY 2026 al 31 MAY 2026"],
        is_proven=False,
    ),
    "three lines, no sign, newest first": Shape(
        _three_lines,
        [[(50, "DATA"), (120, "CONCEPTE"), (400, "IMPORT"), (500, "SALDO")]],
        ["Extracte del compte"],
        operations=WRITTEN[::-1],
    ),
    "day on three lines": Shape(
        _day_in_three,
        [
            [(50, "DATUM"), (100, "TYP"), (180, "BESCHREIBUNG"), (360, "ZAHLUNGSEINGANG")]
            + [(440, "ZAHLUNGSAUSGANG"), (520, "SALDO")]
        ],
        ["KONTOAUSZUG", "01 Mai 2026 - 31 Mai 2026"],
    ),
    "day cut before its last digit": Shape(
        _day_cut,
        [[(50, "Date"), (110, "Description"), (420, "(GBP) Amount"), (500, "(GBP) Balance")]],
        ["Personal Account statement", "01/05/2026 - 31/05/2026"],
        operations=WRITTEN[::-1],
    ),
    "two days one above the other, titles on the first page only": Shape(
        _two_days,
        [
            [(50, "Data ksieg."), (120, "Opis"), (380, "Obciazenia"), (450, "Uznania")]
            + [(515, "Saldo")],
            [(50, "Data waluty")],
        ],
        [f"Saldo poczatkowe: {written(OPENING)}"],
        after=[[(50, f"Saldo koncowe: {written(CLOSING)}")]],
        breaks_at=(8,),
    ),
    "both balances at the end": Shape(
        lambda one: [
            [(50, f"{one.day:%d.%m.}"), (90, f"{one.day:%d.%m.}"), (130, one.label)]
            + [_sides(one.value, 460, 550, _german)]
        ],
        [
            [(50, "Bu.Tag"), (90, "Wert"), (130, "Wir haben für Sie gebucht")]
            + [(400, "Belastung in EUR"), (490, "Gutschrift in EUR")]
        ],
        ["Kontoauszug Nummer 005 / 2026 vom 01.05.2026 bis 31.05.2026"],
        after=[
            [(130, "ALTER KONTOSTAND"), (-550, f"{_german(OPENING)} H EUR")],
            [(130, "NEUER KONTOSTAND"), (-550, f"{_german(CLOSING)} H EUR")],
        ],
    ),
    "a card, CR below a refund": _of_a_card(
        _refund_marked_below, [(50, "Details"), (400, "Foreign Spending"), (510, "Amount")]
    ),
    "a card, 18 05 and H for a refund": _of_a_card(
        lambda one: [
            [(50, f"{one.day:%d %m}"), (120, one.label), (400, f"{one.day:%d %m}")]
            + [(-545, _german(one.value)), *([(550, "H")] if one.value > 0 else [])]
        ],
        [(50, "Umsatzdatum"), (120, "Unternehmen"), (400, "Buchungsdatum"), (490, "Betrag in EUR")],
    ),
}
