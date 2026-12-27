"""Retrouve les achats dans le relevé de n'importe quel courtier, sans en connaître aucun.

Les colonnes se reconnaissent à leur intitulé, en français, en anglais ou en allemand. Deux sortes
de relevés existent : la liste de ce qui est détenu, et la liste des opérations, dont les ventes
sont déduites. Rien n'est enregistré ici : la personne vérifie chaque ligne avant. Un nombre ou une
date qui se lit de deux façons n'est jamais deviné en silence : la ligne porte son doute.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from itertools import combinations

from modules.portfolio.entities.broker_statement import FoundLine, LineDoubt, Statement
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.use_cases.read_cells import (
    Cell,
    Habits,
    find_currency,
    find_habits,
    simple_text,
)

Row = Sequence[Cell]


class _Field(StrEnum):
    ISIN = "isin"
    QUANTITY = "quantity"
    PAID_PRICE = "paid_price"
    PAID_TOTAL = "paid_total"
    PRICE = "price"
    AMOUNT = "amount"
    CURRENCY = "currency"
    STATUS = "status"
    SIDE = "side"
    DAY = "day"
    NAME = "name"


# Intitulés de chaque colonne, le plus précis en premier. Une colonne ne sert qu'une fois, dans cet
# ordre : « Prix de revient total » est pris avant que « prix » ne le réclame.
_TITLES: Mapping[_Field, tuple[str, ...]] = {
    _Field.ISIN: ("isin", "code isin", "isin code"),
    _Field.PAID_TOTAL: (
        "prix de revient total",
        "cout total",
        "montant investi",
        "total cost",
        "cost basis",
        "book value",
        "valeur d achat",
        "einstandswert",
        "kaufwert",
    ),
    _Field.PAID_PRICE: (
        "pru",
        "prix de revient unitaire",
        "prix de revient",
        "prix moyen",
        "prix d achat",
        "prix de revient moyen",
        "cout moyen",
        "cours d achat",
        "buying price",
        "average price",
        "avg price",
        "average cost",
        "average cost price",
        "purchase price",
        "open price",
        "cost price",
        "cost basis price",
        "kaufpreis",
        "einstandskurs",
        "einstandspreis",
    ),
    _Field.QUANTITY: (
        "quantite",
        "quantity",
        "qte",
        "qty",
        "no of shares",
        "nombre de titres",
        "nombre de parts",
        "nombre",
        "nb titres",
        "shares",
        "units",
        "anzahl",
        "stuck",
        "stucke",
        "nominal",
    ),
    _Field.CURRENCY: (
        "devise",
        "currency price share",
        "currency primary",
        "currency",
        "ccy",
        "wahrung",
    ),
    _Field.DAY: (
        "date d execution",
        "date operation",
        "date d operation",
        "date de l operation",
        "trade date",
        "date d achat",
        "date",
        "date time",
        "time",
        "datum",
    ),
    _Field.STATUS: ("statut", "status", "etat"),
    _Field.SIDE: (
        "sens",
        "buy sell",
        "achat vente",
        "side",
        "type d operation",
        "nature",
        "operation",
        "transaction type",
        "action",
        "type",
        "transaction",
        "typ",
        "libelle operation",
    ),
    _Field.PRICE: (
        "prix d execution",
        "cours d execution",
        "prix d exe",
        "execution price",
        "price share",
        "price per share",
        "trade price",
        "t price",
        "prix unitaire",
        "unit price",
        "cours",
        "prix",
        "price",
        "kurs",
        "preis",
    ),
    _Field.AMOUNT: (
        "montant brut",
        "gross amount",
        "montant net",
        "net amount",
        "montant",
        "amount",
        "total",
        "total amount",
        "betrag",
        "valeur",
        "value",
        "valorisation",
    ),
    _Field.NAME: (
        "libelle",
        "nom",
        "name",
        "titre",
        "valeur",
        "produit",
        "product",
        "designation",
        "security",
        "instrument",
        "description",
        "wertpapier",
        "bezeichnung",
    ),
}
_BUY = re.compile(r"\b(?:achat|acquisition|souscription|buy|bought|purchase|kauf|savings plan)\b")
_SELL = re.compile(r"\b(?:vente|cession|sell|sold|sale|verkauf)\b")
# Ni acheté ni vendu : l'ordre n'a pas été exécuté.
_NOT_DONE = re.compile(
    r"\b(?:annul|cancel|rejet|reject|refus|expir|storn|abgelehnt|verfallen|pending|attente"
    r"|non execut|unfilled|failed|echou)"
)
# Des titres qui arrivent, partent ou se multiplient sans achat ni vente.
_MOVE = re.compile(
    r"\b(?:transfer|livraison|umbuchung|einbuchung|ausbuchung|ubertrag|division|split|regroupement"
    r"|attribution|gratuit|fusion|merger|spin|bonus)"
)
_GOING_OUT = re.compile(r"\b(?:sortant|sortie|out|outgoing|withdrawal|retrait|ausbuchung|abgang)")
# Une colonne de gains n'est ni un prix, ni un montant.
_GAIN = re.compile(r"\b(?:plus value|moins value|gain|profit|perte|pnl|p l|variation|performance)")
# Un jour qui n'est pas celui de l'achat : édition du relevé, paiement, cours…
_OTHER_DAY = re.compile(
    r"\b(?:report|rapport|valeur|value|settle|reglement|livraison|echeance|expiry|maturity|cours"
    r"|quote|price|paiement|payment|valuta|holding period)"
)
# Dans la liste de ce qui est détenu, une simple « Date » est celle du relevé.
_PURCHASE_DAY = re.compile(r"\b(?:achat|acquisition|purchase|open|trade|execution|operation|kauf)")
# Intitulés de pays qui écrivent le jour avant le mois.
_DAY_FIRST_TITLE = re.compile(
    r"\b(?:quantite|qte|devise|libelle|montant|sens|cours|anzahl|stuck|wahrung|kurs|bezeichnung)\b"
)
_HEADER_ROWS = 40
_SMALLEST_QUANTITY = 1e-6
# Frais et taux de change écartent un peu le montant ; un nombre mal lu l'écarte de cent ou mille.
_FAR_FROM_AMOUNT = 5.0
# Sans colonnes, trois nombres dont l'un est le produit des deux autres sont le meilleur indice.
_SAME_PRODUCT = 0.005
_LINES_AFTER = 4
_NUMBER = re.compile(r"\d[\d.,'’]*")
_START_OF_THOUSANDS = re.compile(r"\d{1,3}")
_REST_OF_THOUSANDS = re.compile(r"\d{3}(?:[.,]\d+)?")


@dataclass(frozen=True)
class _Trade:
    """Une opération : `quantity` est toujours positive.

    `is_move` : les titres arrivent, partent ou se multiplient sans achat ni vente.
    """

    line: FoundLine
    quantity: float
    is_out: bool
    is_move: bool = False


@dataclass(frozen=True)
class _Table:
    """Un tableau dont les colonnes sont reconnues."""

    header: Row
    columns: Mapping[_Field, int]
    habits: Habits
    currencies: tuple[str, ...]
    today: date
    is_history: bool = False

    def cell(self, row: Row, field: _Field) -> Cell:
        """Cellule d'un champ, vide s'il n'a pas de colonne."""
        index = self.columns.get(field)
        return row[index] if index is not None and index < len(row) else ""

    def lists_trades(self, rows: Iterable[Row]) -> bool:
        """Vrai pour une liste d'opérations, faux pour la liste de ce qui est détenu.

        Un prix de revient ne se trouve que dans la seconde. Un sens d'opération, une quantité ou
        une somme négative ne se trouvent que dans la première.
        """
        if _Field.PAID_PRICE in self.columns:
            return False
        return _Field.SIDE in self.columns or any(
            (self.habits.number(self.cell(row, field)) or 0) < 0
            for row in rows
            for field in (_Field.QUANTITY, _Field.AMOUNT)
        )

    def number(self, row: Row, field: _Field) -> float | None:
        """Nombre d'un champ, sans son signe."""
        value = self.habits.number(self.cell(row, field))
        return None if value is None else abs(value)

    def trade(self, row: Row) -> _Trade | None:
        """Achat, vente ou transfert d'une ligne, `None` si ce n'en est pas une."""
        isin = _isin_in(str(self.cell(row, _Field.ISIN)))
        quantity = self.habits.number(self.cell(row, _Field.QUANTITY))
        side = self._side(row)
        is_sell, is_buy = bool(_SELL.search(side)), bool(_BUY.search(side))
        is_move = not is_sell and not is_buy and bool(_MOVE.search(side))
        is_other = bool(side) and not (is_sell or is_buy or is_move)
        if isin is None or not quantity or is_other:
            # Une ligne de total, un dividende, des frais : rien à voir avec ce qui est détenu.
            return None
        size = abs(quantity)
        price, source = self._price(row, size)
        currency, scale = self._currency(row, source)
        line = FoundLine(
            isin=isin,
            name=" ".join(str(self.cell(row, _Field.NAME)).split()),
            quantity=size,
            price=None if price is None else price * scale,
            currency=currency,
            day=self._day(row),
            doubts=tuple(self._doubts(row, size, source)),
        )
        if is_move:
            # Le prix écrit à côté est celui du jour du transfert, pas celui qui a été payé.
            line = replace(line, price=None, currency=None, doubts=(LineDoubt.MOVED,))
            return _Trade(line, size, quantity < 0 or bool(_GOING_OUT.search(side)), is_move=True)
        return _Trade(line, size, is_sell or quantity < 0)

    def is_not_done(self, row: Row) -> bool:
        """Vrai pour une opération annulée, refusée, ou qui attend encore."""
        status = simple_text(str(self.cell(row, _Field.STATUS)))
        return bool(_NOT_DONE.search(status) or _NOT_DONE.search(self._side(row)))

    def _side(self, row: Row) -> str:
        return simple_text(str(self.cell(row, _Field.SIDE))) if self.is_history else ""

    def _day(self, row: Row) -> date | None:
        """Jour de l'achat, `None` s'il n'est pas écrit ou s'il n'est pas encore passé."""
        title = simple_text(str(self.header[self.columns.get(_Field.DAY, 0)]))
        if not self.is_history and not _PURCHASE_DAY.search(title):
            return None
        day = self.habits.day(self.cell(row, _Field.DAY))
        return day if day and day <= self.today else None

    def _doubts(self, row: Row, quantity: float, source: _Field) -> Iterable[LineDoubt]:
        """Ce qui empêche d'être sûr d'une ligne."""
        if not self.is_history and source not in (_Field.PAID_PRICE, _Field.PAID_TOTAL):
            yield LineDoubt.TODAY_PRICE
        read = (_Field.QUANTITY, source)
        if any(self.habits.has_two_readings(self.cell(row, field)) for field in read):
            yield LineDoubt.TWO_READINGS
        # Le cours et le montant sont souvent là, même quand le prix payé vient d'ailleurs.
        price, amount = self.number(row, _Field.PRICE), self.number(row, _Field.AMOUNT)
        if price and amount and source is not _Field.AMOUNT:
            scale = self._currency(row, _Field.PRICE)[1]
            if not _fits(quantity, price * scale, amount):
                yield LineDoubt.OTHER_AMOUNT
        if self._day(row) and self.habits.has_two_days(self.cell(row, _Field.DAY)):
            yield LineDoubt.DAY_OR_MONTH

    def _price(self, row: Row, quantity: float) -> tuple[float | None, _Field]:
        """Prix d'un titre, et la colonne d'où il vient."""
        for field, is_total in (
            (_Field.PAID_PRICE, False),
            (_Field.PAID_TOTAL, True),
            (_Field.PRICE, False),
            (_Field.AMOUNT, True),
        ):
            if value := self.number(row, field):
                return (value / quantity if is_total else value), field
        return None, _Field.PRICE

    def _currency(self, row: Row, source: _Field) -> tuple[str | None, float]:
        """Devise du prix : à côté du nombre, dans son intitulé, dans sa colonne ou juste après."""
        index = self.columns.get(source, -1)
        after = index + 1
        has_unnamed_column = 0 < after < min(len(row), len(self.header)) and not self.header[after]
        for cell in (
            self.cell(row, source),
            self.header[index] if index >= 0 else "",
            row[after] if has_unnamed_column else "",
            self.cell(row, _Field.CURRENCY),
        ):
            if found := find_currency(cell, self.currencies):
                return found
        return None, 1.0


def read_broker_lines(rows: Sequence[Row], currencies: Iterable[str], today: date) -> Statement:
    """Lit un tableau, ou le texte d'un PDF, dont chaque ligne n'a qu'une cellule.

    Args:
        rows: Lignes et cellules du fichier.
        currencies: Devises qu'Iris sait convertir.
        today: Date du jour : une date plus tardive est mal lue.
    """
    known, habits = tuple(currencies), find_habits(cell for row in rows for cell in row)
    for index, row in enumerate(rows[:_HEADER_ROWS]):
        columns = _find_columns(row)
        if _Field.ISIN in columns and _Field.QUANTITY in columns:
            table, below = _Table(row, columns, habits, known, today), rows[index + 1 :]
            if any(_DAY_FIRST_TITLE.search(simple_text(str(title))) for title in row):
                # Un mois écrit en premier se serait déjà trahi par un « 25 » en second.
                table = replace(table, habits=replace(habits, is_order_sure=True))
            table = replace(table, is_history=table.lists_trades(below))
            done = [row for row in below if not table.is_not_done(row)]
            statement = _hold([trade for row in done if (trade := table.trade(row))])
            return replace(statement, cancelled=len(below) - len(done))
    return Statement(tuple(_read_text([str(cell) for row in rows for cell in row], habits, known)))


def _find_columns(row: Row) -> dict[_Field, int]:
    """Associe chaque champ à sa colonne : les intitulés exacts d'abord, puis ceux qui précisent."""
    titles = [simple_text(cell) if isinstance(cell, str) else "" for cell in row]
    free = {
        index: f" {title} "
        for index, title in enumerate(titles)
        if title and not _GAIN.search(title) and not str(row[index]).lstrip().startswith("+")
    }
    found: dict[_Field, int] = {}
    for is_exact in (True, False):
        for field, words in _TITLES.items():
            matches = (
                index
                for word in words
                for index, title in free.items()
                if (title == f" {word} " if is_exact else f" {word} " in title)
                and not (field is _Field.DAY and _OTHER_DAY.search(title))
            )
            if field not in found and (match := next(matches, None)) is not None:
                found[field] = match
                del free[match]
    return found


def _isin_in(text: str) -> str | None:
    words = re.findall(r"[A-Z0-9]+", text.upper())
    return next((word for word in words if is_valid_isin(word)), None)


def _fits(quantity: float, price: float, amount: float) -> bool:
    """Vrai si le montant n'est pas cent ou mille fois trop grand pour ce prix."""
    return 1 / _FAR_FROM_AMOUNT < quantity * price / amount < _FAR_FROM_AMOUNT


def _hold(trades: Sequence[_Trade]) -> Statement:
    """Rejoue les opérations : une vente réduit tous les achats d'avant dans la même proportion.

    Un transfert ne dit ni ce qui a été payé, ni si les titres sont encore à la personne : toutes
    les lignes de ce titre sont alors à vérifier.
    """
    days = [trade.line.day for trade in trades if trade.line.day]
    if days and days[0] > days[-1]:
        trades = trades[::-1]
    held: defaultdict[str, list[FoundLine]] = defaultdict(list)
    unclear: list[str] = []
    moved = {trade.line.isin for trade in trades if trade.is_move}
    for trade in sorted(trades, key=lambda trade: trade.line.day or date.min):
        isin = trade.line.isin
        if trade.is_move and trade.is_out:
            continue
        if not trade.is_out:
            held[isin].append(trade.line)
            continue
        owned = sum(line.quantity or 0.0 for line in held[isin])
        left = owned - trade.quantity
        if left < -_SMALLEST_QUANTITY and isin not in unclear:
            unclear.append(isin)
        held[isin] = [
            replace(line, quantity=(line.quantity or 0.0) * left / owned)
            for line in held[isin]
            if left > _SMALLEST_QUANTITY
        ]
    return Statement(
        lines=tuple(
            replace(line, doubts=tuple(dict.fromkeys((*line.doubts, LineDoubt.MOVED))))
            if isin in moved
            else line
            for isin, lines in held.items()
            if isin not in unclear
            for line in lines
        ),
        sold=sum(not lines and isin not in unclear for isin, lines in held.items()),
        unclear=tuple(unclear),
    )


def _read_text(
    lines: Sequence[str], habits: Habits, currencies: tuple[str, ...]
) -> Iterable[FoundLine]:
    """Cherche chaque code dans un texte sans colonnes, et les nombres qui le suivent."""
    codes = [(index, isin) for index, line in enumerate(lines) if (isin := _isin_in(line))]
    found: dict[str, FoundLine] = {}
    for position, (index, isin) in enumerate(codes):
        next_code = codes[position + 1][0] if position + 1 < len(codes) else len(lines)
        near = lines[index : max(index + 1, min(next_code, index + 1 + _LINES_AFTER))]
        quantity, price = _find_product(_numbers(near, isin, habits))
        currency = next(
            (known for line in near if (known := find_currency(line, currencies))), None
        )
        if isin not in found or found[isin].quantity is None:
            code, scale = currency or (None, 1.0)
            paid = None if price is None else price * scale
            found[isin] = FoundLine(isin, "", quantity, paid, code, None, (LineDoubt.TODAY_PRICE,))
    return found.values()


@dataclass(frozen=True)
class _Number:
    """Un nombre d'un texte, sa place, et s'il est écrit avec des décimales."""

    start: int
    end: int
    value: float
    has_decimals: bool

    def is_apart_from(self, other: _Number) -> bool:
        """Vrai si les deux n'ont aucun chiffre en commun."""
        return self.end <= other.start or other.end <= self.start


def _numbers(lines: Iterable[str], isin: str, habits: Habits) -> list[_Number]:
    """Nombres d'un texte, avec toutes leurs lectures.

    « 3 612,30 » peut être 3 titres à 612,30 € ou une somme de 3 612,30 € : les deux sont gardés.
    """
    text = "\n".join(lines).replace(isin, " " * len(isin))
    words = [found for found in _NUMBER.finditer(text) if habits.day(found[0]) is None]
    numbers = []
    for index, word in enumerate(words):
        end = word.end()
        spans = [(word.start(), end)]
        if _START_OF_THOUSANDS.fullmatch(word[0]):
            for following in words[index + 1 :]:
                is_next = following.start() == end + 1 and text[end] in " \u00a0\u202f"
                if not is_next or not _REST_OF_THOUSANDS.fullmatch(following[0]):
                    break
                end = following.end()
                spans.append((word.start(), end))
        for span in spans:
            written = text[slice(*span)]
            if value := habits.number(written):
                numbers.append(_Number(*span, value, habits.decimal in written))
    return numbers


def _find_product(numbers: Sequence[_Number]) -> tuple[float | None, float | None]:
    """Quantité et prix : deux nombres dont le produit est aussi écrit."""
    # Un titre à 50 € vaut 50 € : ce produit-là est évident, un autre est un meilleur indice.
    pairs = sorted(combinations(numbers, 2), key=lambda pair: 1 in (pair[0].value, pair[1].value))
    for first, second in pairs:
        if not first.is_apart_from(second):
            continue
        product = first.value * second.value
        if any(
            abs(product - other.value) <= _SAME_PRODUCT * other.value
            and other.is_apart_from(first)
            and other.is_apart_from(second)
            for other in numbers
        ):
            # « 612,30 × 3 » : le nombre écrit sans décimales est celui des titres.
            if first.has_decimals and not second.has_decimals:
                first, second = second, first
            return first.value, second.value
    return None, None
