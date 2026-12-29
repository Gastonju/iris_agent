"""Retrouve le tableau d'un relevé écrit dans un PDF, d'après la place de ses mots.

Un PDF ne contient pas de tableau : seulement des mots, posés sur une page. Une opération se
reconnaît à sa date, son libellé et son montant ; une colonne, aux cellules de même sorte placées
l'une sous l'autre.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from enum import Enum, auto
from functools import cached_property
from itertools import pairwise
from pathlib import Path
from statistics import median

from shared.pdf_text.pdf_words import Word, read_words
from shared.pdf_text.short_days import add_years, is_day
from shared.table_cells import CURRENCY_CODES, simple_text

# Distances en hauteurs de ligne. Deux mots d'une même cellule se touchent presque.
_WORD_GAP = 1.0
# « 1 234,56 » : le « 1 » est étroit, et des banques écrivent comme une machine à écrire.
_DIGITS_GAP = 2.0
# Un signe est parfois loin de son nombre, dans une colonne à lui.
_SIGN_GAP = 4.0
_NEXT_LINE = 2.5
_FEWEST_TITLES = 3
_MOST_FOLLOWERS = 8
_LONGEST_NAME = 60

_CURRENCY = rf"(?:{'|'.join(sorted(CURRENCY_CODES))}|kr|zł|Kč|Ft|[$£¥\u20a0-\u20bf])"
_WHOLE_NUMBER = r"\d{1,3}(?:[ .,'’\u00a0\u202f]?\d{3})*"


def _amounts(number: str) -> re.Pattern[str]:
    return re.compile(
        rf"(?P<before>[-+−(]?\s?(?P<currency>{_CURRENCY})?\s?[-+−]?)\s?(?P<number>{number})"
        rf"\s?\)?\s?(?P<unit>{_CURRENCY})?\s?(?P<side>[-+−]|CR|DR|DB|[CDHS])?"
    )


# Un montant a ses décimales : « 12 » seul est un numéro. Sauf dans un relevé qui n'en a nulle part,
# en yens ou en francs CFA.
_WITH_CENTS = _amounts(rf"{_WHOLE_NUMBER}[.,]\d{{2}}")
_WITHOUT_CENTS = _amounts(_WHOLE_NUMBER)
_SIGNS = frozenset({"-", "+", "−"})
_SIDES = _SIGNS | {"CR", "DR", "DB", "C", "D", "H", "S"}
# « 45,00- », « 45,00 S » (Soll), « 45,00 D » : l'argent sort. « H » (Haben) et « C » : il entre.
_OUT = frozenset({"-", "−", "D", "DR", "DB", "S"})
_POINT_DECIMALS = re.compile(r"\.\d{2}(?!\d)")
_NUMBER_START = re.compile(r"[-+−(]?\s?\d{1,3}(?: \d{3})*")
_THREE_DIGITS = re.compile(r"\d{3}(?!\d)")
# Traits et puces dessinés avec des lettres.
_DECORATION = re.compile(r"[-=_.]{2,}|[*¨•|_=·]+")
_LETTERS = re.compile(r"[^\W\d_]{2,}")
_BALANCE = r"(?:solde|balance|saldo|saldi|kontostand|jaak)"
_HAS_BALANCE = re.compile(rf"\b{_BALANCE}\b")
_SUMMARY = re.compile(
    rf"(?:[a-z]+ ){{0,2}}(?:{_BALANCE}|total|totaux|totals|report|reporte|somme|summe|ubertrag"
    r"|carried forward|brought forward)\b"
)
_ACCOUNT = re.compile(r"\b(?:compte|livret|account|konto|iban|cuenta|conto|rekening)\b")
_ACCOUNT_NUMBER = re.compile(r"\d(?: ?\d){4,}")
ACCOUNT_TITLE = "Compte"


class _Kind(Enum):
    DAY = auto()
    TEXT = auto()
    AMOUNT = auto()


@dataclass(frozen=True)
class _Row:
    """Une ligne de la page : ses cellules, de gauche à droite, et leur sorte."""

    cells: tuple[Word, ...]
    kinds: tuple[_Kind, ...]

    @cached_property
    def middle(self) -> float:
        return sum(cell.middle for cell in self.cells) / len(self.cells)

    @cached_property
    def text(self) -> str:
        return " ".join(cell.text for cell in self.cells)

    @property
    def starts_with_day(self) -> bool:
        return self.kinds[0] is _Kind.DAY

    @property
    def has_amount(self) -> bool:
        return _Kind.AMOUNT in self.kinds

    @cached_property
    def has_label(self) -> bool:
        cells = zip(self.cells, self.kinds, strict=True)
        return any(kind is _Kind.TEXT and _LETTERS.search(cell.text) for cell, kind in cells)

    @cached_property
    def is_summary(self) -> bool:
        """Un solde, un total ou un report."""
        return _SUMMARY.match(simple_text(self.text)) is not None

    @cached_property
    def is_operation(self) -> bool:
        is_whole = _Kind.DAY in self.kinds and self.has_amount and self.has_label
        # « Solde au | 30/11/2026 | 1 234,56 » a aussi une date, mais pas au début.
        return is_whole and (self.starts_with_day or not self.is_summary)


@dataclass(frozen=True)
class _Column:
    """Une colonne : la sorte de ses cellules, `None` si elle est vide, ses bords, son intitulé."""

    kind: _Kind | None
    left: float
    right: float
    title: str = ""

    def gap(self, cell: Word | _Column) -> float:
        """Vide entre les deux, zéro si l'un est au-dessus de l'autre."""
        return max(self.left - cell.right, cell.left - self.right, 0.0)

    def offset(self, cell: Word) -> float:
        """Écart entre leurs bords gauches, leurs milieux ou leurs bords droits, au plus juste."""
        left, right = cell.left - self.left, cell.right - self.right
        return min(abs(left), abs(right), abs(left + right) / 2)

    def is_same(self, other: _Column) -> bool:
        """Vrai si cette colonne est, sur une autre page, la même que `other`."""
        if self.title and other.title:
            return self.title == other.title
        return self.gap(other) == 0 and (self.kind is other.kind or None in (self.kind, other.kind))


class _Part(Enum):
    # Adresse, mentions, période : hors du tableau.
    OUTSIDE = auto()
    TITLES = auto()
    OPERATION = auto()
    # Un solde ou un total, rangé dans les colonnes.
    SUMMARY = auto()


@dataclass
class _Line:
    """Une ligne rendue : ses textes, par numéro de colonne. Hors du tableau, de gauche à droite."""

    part: _Part
    cells: dict[int, str] = field(repr=False)
    # Lignes ajoutées à son libellé.
    followers: int = 0

    @property
    def text(self) -> str:
        return " ".join(self.cells.values())

    @property
    def is_balance(self) -> bool:
        return self.part is _Part.SUMMARY and bool(_HAS_BALANCE.search(simple_text(self.text)))

    def amount(self, amounts: re.Pattern[str]) -> str:
        """Son dernier montant, vide sans montant."""
        cells = reversed(self.cells.values())
        return next((cell for cell in cells if amounts.fullmatch(cell)), "")


def read_pdf_table(path: Path, today: date, max_pages: int) -> list[list[str]]:
    """Lit un relevé en PDF comme un fichier CSV : une ligne par opération, une cellule par colonne.

    Une date sans année reçoit la sienne, et un montant suivi de son signe le porte devant. Si le
    relevé contient plusieurs comptes, une première colonne les nomme. Bloquant (jusqu'à une seconde
    par page) : jamais sur le fil Qt.

    Args:
        path: Le PDF.
        today: Date du jour : aucune opération n'a lieu bien après elle.
        max_pages: Au-delà, le fichier est refusé en entier.

    Raises:
        PdfError: Fichier absent, abîmé, protégé, ou fait d'images.
        TooManyPagesError: Il a plus de `max_pages` pages.
    """
    pages = read_words(path, max_pages)
    height = median(word.height for words in pages for word in words) or 1.0
    tables = [_Table(height, amounts) for amounts in (_WITH_CENTS, _WITHOUT_CENTS)]
    for table in tables:
        for words in pages:
            table.add_page(words)
        if table.has_operations:
            return table.written(today)
    return tables[0].written(today)


# ─── Des mots aux lignes ──────────────────────────────────────────────────────


def _rows(words: Iterable[Word], height: float, amounts: re.Pattern[str]) -> list[_Row]:
    """Range les mots d'une page en lignes, de haut en bas, et réunit ceux qui se touchent."""
    lines: list[list[Word]] = []
    for word in sorted(words, key=lambda word: word.middle):
        if _DECORATION.fullmatch(word.text) and word.text not in _SIGNS:
            continue
        if lines and word.middle - lines[-1][0].middle <= height / 2:
            lines[-1].append(word)
        else:
            lines.append([word])
    rows = [_cells(line, height, amounts) for line in lines]
    sure = [cell for row in rows for cell in row if _is_sure_amount(cell, amounts)]
    shapes = _day_shapes(rows, sure)
    return [_Row(tuple(row), tuple(_kinds(row, sure, shapes, amounts))) for row in rows]


def _cells(line: Sequence[Word], height: float, amounts: re.Pattern[str]) -> list[Word]:
    cells: list[Word] = []
    for word in sorted(line, key=lambda word: word.left):
        # La date du début ne se mêle jamais au libellé qui la suit.
        ends_a_day = bool(cells) and all(is_day(cell.text) for cell in cells)
        joined = f"{cells[-1].text} {word.text}" if cells else word.text
        if (
            not cells
            or (ends_a_day and not is_day(joined))
            or word.left - cells[-1].right
            > height * _largest_gap(cells[-1].text, word.text, amounts)
        ):
            cells.append(word)
            continue
        last = cells[-1]
        cells[-1] = Word(
            joined,
            last.left,
            min(last.top, word.top),
            max(last.right, word.right),
            max(last.bottom, word.bottom),
        )
    return cells


def _largest_gap(before: str, after: str, amounts: re.Pattern[str]) -> float:
    """Vide permis entre deux mots d'une même cellule, en hauteurs de ligne."""
    if before in _SIGNS or (after in _SIDES and amounts.fullmatch(before)):
        return _SIGN_GAP
    is_number = _NUMBER_START.fullmatch(before) and _THREE_DIGITS.match(after)
    return _DIGITS_GAP if is_number else _WORD_GAP


def _is_sure_amount(cell: Word, amounts: re.Pattern[str]) -> bool:
    return amounts.fullmatch(cell.text) is not None and not is_day(cell.text)


def _day_shapes(rows: Iterable[Sequence[Word]], sure: Sequence[Word]) -> set[str]:
    """Façons dont la page écrit ses jours. Vide si « 28.10 » n'y est jamais un montant."""
    points = sum(_POINT_DECIMALS.search(cell.text) is not None for cell in sure)
    if points <= len(sure) / 2:
        return set()
    return {_shape(row[0].text) for row in rows if is_day(row[0].text)}


def _shape(text: str) -> str:
    """« 28.10 » et « 03.12 » ont la même, « 8.27 » et « 28 Oct » en ont une autre."""
    return re.sub(r"\d", "0", text)


def _kinds(
    row: Sequence[Word], sure: Sequence[Word], shapes: set[str], amounts: re.Pattern[str]
) -> Iterable[_Kind]:
    """Sorte de chaque cellule.

    « 28.10 » est une date, ou un montant s'il est sous un montant, ou si la page n'écrit pas
    ainsi ses jours (`shapes`).
    """
    has_amount = any(_is_sure_amount(cell, amounts) for cell in row)
    for index, cell in enumerate(row):
        is_amount = amounts.fullmatch(cell.text) is not None
        if not is_day(cell.text):
            yield _Kind.AMOUNT if is_amount else _Kind.TEXT
            continue
        is_only_one = 0 < index == len(row) - 1 and not has_amount
        is_below = any(cell.left < other.right and other.left < cell.right for other in sure)
        is_odd = bool(shapes) and _shape(cell.text) not in shapes
        is_sum = is_amount and (is_only_one or is_below or is_odd)
        yield _Kind.AMOUNT if is_sum else _Kind.DAY


# ─── Des lignes aux colonnes ──────────────────────────────────────────────────


def _title_rows(above: Sequence[_Row], height: float) -> list[int]:
    """Lignes des intitulés, au-dessus de la première opération. Ils en prennent parfois deux."""

    def is_wordy(index: int) -> bool:
        return not any(character.isdigit() for character in above[index].text)

    main = next(
        (
            index
            for index in reversed(range(len(above)))
            if is_wordy(index) and len(above[index].cells) >= _FEWEST_TITLES
        ),
        None,
    )
    if main is None:
        return []
    beside = [
        index
        for index in (main - 1, main + 1)
        if 0 <= index < len(above)
        and is_wordy(index)
        and abs(above[index].middle - above[main].middle) <= _NEXT_LINE * height
        and all(
            any(cell.left < title.right and title.left < cell.right for title in above[main].cells)
            for cell in above[index].cells
        )
    ]
    return sorted((main, *beside))


def _columns(operations: Sequence[_Row], titles: Sequence[_Row]) -> list[_Column]:
    """Bandes que les opérations occupent, une sorte de cellule à la fois, et leurs intitulés."""
    columns: list[_Column] = []
    for kind in _Kind:
        bands: list[_Column] = []
        cells = [
            cell
            for row in operations
            for cell, sort in zip(row.cells, row.kinds, strict=True)
            if sort is kind
        ]
        for cell in sorted(cells, key=lambda cell: cell.left):
            if bands and cell.left <= bands[-1].right:
                bands[-1] = replace(bands[-1], right=max(bands[-1].right, cell.right))
            else:
                bands.append(_Column(kind, cell.left, cell.right))
        columns += bands
    return _without_holes(_titled(columns, [cell for row in titles for cell in row.cells]))


def _titled(columns: list[_Column], titles: Sequence[Word]) -> list[_Column]:
    """Donne à chaque colonne ses intitulés. Un intitulé sans opération garde une colonne vide."""
    alone = []
    for title in titles:
        above = [index for index, column in enumerate(columns) if column.gap(title) == 0]
        if above:
            index = min(above, key=lambda index: columns[index].offset(title))
            text = f"{columns[index].title} {title.text}".strip()
            columns[index] = replace(columns[index], title=text)
        else:
            alone.append(title)
    for index, column in enumerate(columns):
        beside = None if column.title else _title_beside(column, columns, alone)
        if beside is not None:
            columns[index] = replace(column, title=beside.text)
            alone.remove(beside)
    empty: list[_Column] = []
    for title in alone:
        # Le deuxième mot d'un intitulé est sous le premier.
        near = next((index for index, one in enumerate(empty) if one.gap(title) == 0), None)
        if near is None:
            empty.append(_Column(None, title.left, title.right, title.text))
        else:
            empty[near] = replace(empty[near], title=f"{empty[near].title} {title.text}")
    return sorted([*columns, *empty], key=lambda column: column.left)


def _title_beside(
    column: _Column, columns: Sequence[_Column], titles: Sequence[Word]
) -> Word | None:
    """Intitulé d'une colonne qui n'est pas sous lui : à gauche d'un montant, à droite d'un texte.

    Un montant est collé au bord droit de sa colonne, un texte à son bord gauche.
    """
    for is_before in sorted((True, False), reverse=column.kind is _Kind.AMOUNT):
        beside = [title for title in titles if (title.left < column.left) is is_before]
        title = min(beside, key=column.gap, default=None)
        if title is None:
            continue
        first, last = sorted((title.left, column.left))
        if not any(first < other.left < last for other in columns):
            return title
    return None


def _without_holes(columns: Sequence[_Column]) -> list[_Column]:
    """Réunit les morceaux d'un même libellé, que le hasard de quelques lignes a séparés."""
    joined: list[_Column] = []
    for column in columns:
        last = joined[-1] if joined else None
        is_text = last is not None and last.kind is column.kind is _Kind.TEXT
        if last is not None and is_text and not (last.title and column.title):
            joined[-1] = replace(last, right=column.right, title=last.title or column.title)
        else:
            joined.append(column)
    return joined


# ─── Le tableau ───────────────────────────────────────────────────────────────


class _Table:
    """Le tableau du relevé, complété page après page."""

    def __init__(self, height: float, amounts: re.Pattern[str]) -> None:
        self._height, self._amounts = height, amounts
        self._columns: list[_Column] = []
        # Celles de la page lue, sous leur numéro dans le tableau.
        self._here: dict[int, _Column] = {}
        self._lines: list[_Line] = []
        # Des banques n'écrivent la date qu'une fois par jour.
        self._shares_days = False

    @property
    def has_operations(self) -> bool:
        """Vrai si une opération a été trouvée."""
        return any(line.part is _Part.OPERATION for line in self._lines)

    def add_page(self, words: Sequence[Word]) -> None:
        """Ajoute les lignes d'une page."""
        rows = _rows(words, self._height, self._amounts)
        operations = [index for index, row in enumerate(rows) if row.is_operation]
        titles = _title_rows(rows[: operations[0]], self._height) if operations else []
        if operations:
            found = _columns([rows[i] for i in operations], [rows[i] for i in titles])
            self._here = self._numbered(found)
            if not titles:
                # Une page qui continue le tableau ne répète pas toujours ses intitulés.
                self._here = {**dict(enumerate(self._columns)), **self._here}
        # Un deuxième tableau, plus bas, les répète.
        repeated = {rows[index].text for index in titles}
        operation: _Line | None = None
        above = 0.0
        for index, row in enumerate(rows):
            is_near, above = row.middle - above <= _NEXT_LINE * self._height, row.middle
            if row.text in repeated:
                self._add_titles()
                operation = None
                continue
            if row.is_operation or (operations and _opens(rows, index)):
                operation = self._add(_Part.OPERATION, self._aligned(row))
            elif operation is None or not self._continues(operation, row, is_near):
                is_inside = index < max(operations, default=0) or (is_near and self._shares_days)
                operation = self._same_day(operation, row) if operation and is_inside else None
                if operation is None:
                    self._add_other(row)

    def written(self, today: date) -> list[list[str]]:
        """Toutes les lignes, avec le nom du compte devant s'il y en a plusieurs.

        Args:
            today: Date du jour.
        """
        accounts = _accounts(self._lines, self._amounts)
        others = [text for line in self._lines for text in self._proofs(line)]
        operations = [line for line in self._lines if line.part is _Part.OPERATION]
        places = [self._days(line) for line in operations]
        rows = [
            [line.cells[i] for i in place] for line, place in zip(operations, places, strict=True)
        ]
        for line, place, days in zip(
            operations, places, add_years(rows, others, today), strict=True
        ):
            line.cells.update(zip(place, days, strict=True))
        names = [_account_name(lines) for lines in accounts]
        names = [name or f"{ACCOUNT_TITLE} {rank}" for rank, name in enumerate(names, start=1)]
        has_many = len(set(names)) > 1
        return [
            self._row(line, name if has_many else "")
            for lines, name in zip(accounts, names, strict=True)
            for line in lines
        ]

    def _numbered(self, found: Iterable[_Column]) -> dict[int, _Column]:
        """Donne à chaque colonne d'une page son numéro dans le tableau, ou un nouveau."""
        here: dict[int, _Column] = {}
        for column in found:
            known = (
                index
                for index, one in enumerate(self._columns)
                if index not in here and one.is_same(column)
            )
            index = next(known, len(self._columns))
            if index == len(self._columns):
                self._columns.append(column)
            elif self._columns[index].kind is None:
                self._columns[index] = replace(column, title=self._columns[index].title)
            here[index] = column
        return here

    def _add(self, part: _Part, cells: dict[int, str]) -> _Line:
        line = _Line(part, cells)
        self._lines.append(line)
        return line

    def _add_titles(self) -> None:
        if not any(line.part is _Part.TITLES for line in self._lines):
            self._add(_Part.TITLES, {})

    def _add_other(self, row: _Row) -> None:
        if self._has_amount(row):
            self._add(_Part.SUMMARY, self._aligned(row))
        else:
            self._add(_Part.OUTSIDE, dict(enumerate(cell.text for cell in row.cells)))

    def _continues(self, operation: _Line, row: _Row, is_near: bool) -> bool:
        """Ajoute à une opération la suite de son libellé, ou son montant s'il vient plus bas."""
        if not is_near or row.is_summary:
            return False
        label = max(
            (index for index, column in self._here.items() if column.kind is _Kind.TEXT),
            key=lambda index: self._here[index].right - self._here[index].left,
        )
        if self._has_amount(row):
            if operation.amount(self._amounts):
                return False
            for index, text in self._aligned(row).items():
                operation.cells[index] = f"{operation.cells.get(index, '')} {text}".strip()
            return True
        cells = row.cells[1:] if row.starts_with_day else row.cells
        is_under = row.starts_with_day or cells[0].left >= self._here[label].left - self._height
        if not is_under or operation.followers >= _MOST_FOLLOWERS:
            return False
        texts = (operation.cells.get(label, ""), *(cell.text for cell in cells))
        operation.cells[label] = " ".join(texts).strip()
        operation.followers += 1
        return True

    def _same_day(self, operation: _Line, row: _Row) -> _Line | None:
        """Une opération sans date a celle de l'opération du dessus."""
        if row.is_summary or not row.has_label or not self._has_amount(row):
            return None
        self._shares_days = True
        days = {
            index: text
            for index, text in operation.cells.items()
            if self._columns[index].kind is _Kind.DAY
        }
        return self._add(_Part.OPERATION, {**days, **self._aligned(row)})

    def _aligned(self, row: _Row) -> dict[int, str]:
        """Les textes d'une ligne, sous le numéro de leur colonne."""
        cells: dict[int, str] = {}
        for cell, kind in zip(row.cells, row.kinds, strict=True):
            index = self._nearest(cell, kind)
            text = _signed(cell.text, self._amounts) if kind is _Kind.AMOUNT else cell.text
            cells[index] = f"{cells.get(index, '')} {text}".strip()
        return cells

    def _nearest(self, cell: Word, kind: _Kind) -> int:
        fitting = {
            index: column for index, column in self._here.items() if column.kind in (kind, None)
        }
        columns = fitting or self._here
        return min(
            columns, key=lambda index: (columns[index].gap(cell), columns[index].offset(cell))
        )

    def _has_amount(self, row: _Row) -> bool:
        """Vrai si un montant de la ligne est dans une colonne de montants."""
        return any(
            kind is _Kind.AMOUNT and column.kind in (kind, None) and column.gap(cell) == 0
            for cell, kind in zip(row.cells, row.kinds, strict=True)
            for column in self._here.values()
        )

    def _days(self, line: _Line) -> list[int]:
        """Colonnes où cette opération a une date."""
        columns = self._columns
        return [
            index
            for index, text in sorted(line.cells.items())
            if columns[index].kind is _Kind.DAY and is_day(text)
        ]

    def _proofs(self, line: _Line) -> Iterable[str]:
        """Ce qui, dans une ligne, dit la période du relevé et sa façon d'écrire les nombres."""
        if line.part is not _Part.OPERATION:
            return line.cells.values()
        columns = self._columns
        return [text for i, text in line.cells.items() if columns[i].kind is _Kind.AMOUNT]

    def _row(self, line: _Line, account: str) -> list[str]:
        if line.part is _Part.OUTSIDE:
            return list(line.cells.values())
        titles = {index: column.title for index, column in enumerate(self._columns)}
        cells = titles if line.part is _Part.TITLES else line.cells
        row = [cells.get(index, "") for index in range(len(self._columns))]
        if not account:
            return row
        return [ACCOUNT_TITLE if line.part is _Part.TITLES else account, *row]


def _opens(rows: Sequence[_Row], index: int) -> bool:
    """Vrai pour une date dont le montant vient plus bas, avant toute autre date."""
    row = rows[index]
    if not row.starts_with_day or row.has_amount or not row.has_label:
        return False
    following = rows[index + 1 : index + 1 + _MOST_FOLLOWERS]
    after = next((one for one in following if one.starts_with_day or one.has_amount), None)
    return after is not None and not after.starts_with_day and not after.is_summary


def _signed(text: str, amounts: re.Pattern[str]) -> str:
    """« 45,00- », « 45,00 S » et « ($45.00) » deviennent « -45,00 », comme dans un tableur."""
    found = amounts.fullmatch(text)
    if found is None:
        return text
    is_out = found["side"] in _OUT or any(sign in found["before"] for sign in "-−(")
    unit = found["currency"] or found["unit"] or ""
    return f"{'-' if is_out else ''}{found['number']} {unit}".strip()


# ─── Plusieurs comptes ────────────────────────────────────────────────────────


def _accounts(lines: Sequence[_Line], amounts: re.Pattern[str]) -> list[Sequence[_Line]]:
    """Sépare les comptes d'un même relevé.

    Le solde final d'un compte, puis le solde de départ d'un autre : entre deux opérations, deux
    soldes différents. Le report d'une page à l'autre, lui, répète deux fois le même.
    """
    starts = [0]
    balances: list[int] = []
    has_operation = False
    for index, line in enumerate(lines):
        if line.is_balance:
            balances.append(index)
        elif line.part is _Part.OPERATION:
            if has_operation and len({lines[at].amount(amounts) for at in balances}) > 1:
                # Entre le premier et le dernier, des comptes sans aucune opération.
                starts += sorted({balances[0] + 1, balances[-2] + 1})
            balances, has_operation = [], True
    return [lines[start:end] for start, end in pairwise((*starts, len(lines)))]


def _account_name(lines: Sequence[_Line]) -> str:
    """Le texte qui porte le numéro du compte, au-dessus de sa première opération."""
    for line in lines:
        if line.part is _Part.OPERATION:
            break
        if _ACCOUNT.search(simple_text(line.text)) and _ACCOUNT_NUMBER.search(line.text):
            return line.text[:_LONGEST_NAME]
    return ""
