"""Retrouve le tableau d'un relevé écrit dans un PDF, d'après la place de ses mots.

Un PDF ne contient pas de tableau : seulement des mots, posés sur une page. Une opération se
reconnaît à sa date, son libellé et son montant ; une colonne, aux cellules de même sorte placées
l'une sous l'autre.
"""

from __future__ import annotations

import math
import re
from collections.abc import Container, Iterable, Mapping, Sequence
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
# « 45,00 | S » : le côté est parfois loin de son nombre, dans une colonne à lui.
_SIDE_GAP = 4.0
# Un espace entre un signe et son nombre. Plus loin, « - » marque peut-être la case vide d'à côté.
_SIGN_GAP = 0.5
_NEXT_LINE = 2.5
_FEWEST_TITLES = 3
_MOST_FOLLOWERS = 8
_LONGEST_NAME = 60

# Tous les tirets qu'un PDF met à la place du signe moins.
_MINUS = "-\u2212\u2013\u2014\u2010\u2011\u2012\ufe63\uff0d\u00ad"
# Façons courantes d'écrire une monnaie, en plus de son code : « 12,00 DH », « 12,00 F CFA »,
# « R$ 12,00 », « Rs. 12,00 ». « LE » et « DEN » n'y sont pas : devant « 14.12 », ce sont des mots.
_MARKS = (
    r"(?:[A-Z][A-Za-z]{0,2})?[$₵]|U\$S|[£¥￥฿\u20a0-\u20bf]|руб|грн|лв|дин|[BFLNPQR]"
    r"|(?i:euros?|eur|dhs?|dt|da|(?:f ?)?cfa|s?frs?|lei|leu|k[rcč]|z[łl]|ft|km|tl|din|r[smp]|php|tk"
    r"|bs|gs|kz|mt|[ktu]?shs?)"
)
_CURRENCY = rf"(?:(?:{'|'.join(sorted(CURRENCY_CODES))}|{_MARKS})\.?)"
# « S/ » au Pérou et « K » en Zambie sont jetés : derrière la somme, ils voudraient dire « Soll » et
# « Kredit ».
_SILENT_CURRENCY = r"(?:[BS]/\.?|K)"
_WHOLE_NUMBER = r"\d{1,3}(?:[ .,'’\u00a0\u202f]?\d{3})*"


def _amounts(number: str) -> re.Pattern[str]:
    # Les étoiles sont celles d'un renvoi.
    return re.compile(
        rf"\*{{0,3}}(?P<before>[{_MINUS}+(]?\s?"
        rf"(?:(?P<currency>{_CURRENCY})|{_SILENT_CURRENCY})?\s?[{_MINUS}+]?)"
        rf"\s?(?P<number>{number})\s?\)?\s?(?P<unit>{_CURRENCY})?\s?"
        rf"(?P<side>[{_MINUS}+]|C[Rr]|D[RrBb]|OD|[CDHKS])?\*{{0,3}}"
    )


# Un montant a ses décimales : « 12 » seul est un numéro. Sauf dans un relevé qui n'en a nulle part,
# en yens ou en francs CFA.
_WITH_CENTS = _amounts(rf"{_WHOLE_NUMBER}[.,]\d{{2}}")
_WITHOUT_CENTS = _amounts(_WHOLE_NUMBER)
_SIGNS = frozenset({*_MINUS, "+"})
_SIDES = _SIGNS | {"CR", "Cr", "DR", "Dr", "DB", "Db", "OD", "C", "D", "H", "K", "S"}
# « 45,00- », « 45,00 S » (Soll), « 45,00 D » : l'argent sort. « H » (Haben), « C » et « K » : il
# entre. « OD » (overdrawn) : le compte est à découvert.
_OUT = frozenset({*_MINUS, "D", "DR", "Dr", "DB", "Db", "OD", "S"})
_POINT_DECIMALS = re.compile(r"\.\d{2}(?!\d)")
_NUMBER_START = re.compile(rf"\*{{0,3}}[{_MINUS}+(]?\s?\d{{1,3}}(?: \d{{3}})*")
_THREE_DIGITS = re.compile(r"\d{3}(?!\d)")
_ENDS_WITH_CENTS = re.compile(r"\d[.,]\d{2}\W*$")
_ODD_SUM = re.compile(r"[^\w%/]*\d[^%/]*[.,][^%/]*")
# Traits et puces dessinés avec des lettres.
_DECORATION = re.compile(r"[-=_.]{2,}|[*¨•|_=·]+")
_LETTERS = re.compile(r"[^\W\d_]{2,}")
_DIGIT = re.compile(r"\d")
_BALANCE = r"(?:solde|balance|saldo|saldi|kontostand|jaak)"
_HAS_BALANCE = re.compile(rf"\b{_BALANCE}\b")
_SUMMARY = re.compile(
    rf"(?:[a-z]+ ){{0,2}}(?:{_BALANCE}|total|totaux|totals|report|reporte|somme|summe|ubertrag"
    r"|carried forward|brought forward)\b"
)
# « dont frais 1,00 » : une partie de l'opération du dessus, déjà comptée.
_DETAIL = re.compile(
    r"(?:dont|y compris|inclu(?:s|se|ses|sief|ding|des?|ded|ye|id[oa]s?|indo)|incl|inkl(?:usive)?"
    r"|davon|darin|of which|di cui|waarvan|de l[oa]s cuales|d[oa]s quais|varav|hvor?av|hvoraf|heraf"
    r"|herav|w tym|z toho)\b"
)
_ACCOUNT = re.compile(r"\b(?:compte|livret|account|konto|iban|cuenta|conto|rekening)\b")
_ACCOUNT_NUMBER = re.compile(r"\d(?: ?\d){4,}")
ACCOUNT_TITLE = "Compte"


class _Kind(Enum):
    DAY = auto()
    TEXT = auto()
    AMOUNT = auto()
    # Un « - » ou un « + » écrit à part.
    SIGN = auto()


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

    @property
    def sign_places(self) -> set[bool]:
        """Vrai si un signe à part est avant son premier montant, faux s'il est après le dernier."""
        ends = [kind for kind in self.kinds if kind in (_Kind.SIGN, _Kind.AMOUNT)]
        return {at == 0 for at in (0, -1) if ends[at] is _Kind.SIGN}

    @cached_property
    def has_label(self) -> bool:
        cells = zip(self.cells, self.kinds, strict=True)
        return any(kind is _Kind.TEXT and _LETTERS.search(cell.text) for cell, kind in cells)

    @cached_property
    def is_summary(self) -> bool:
        """Un solde, un total ou un report."""
        return _SUMMARY.match(simple_text(self.text)) is not None

    @cached_property
    def is_detail(self) -> bool:
        """« dont frais 1,00 » : une partie de l'opération du dessus."""
        return _DETAIL.match(simple_text(self.text)) is not None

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

    def offset(self, cell: Word | _Column) -> float:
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
    relevé contient plusieurs comptes, une première colonne les nomme. Bloquant, comme
    `read_words` : jamais sur le fil Qt.

    Args:
        path: Le PDF.
        today: Date du jour : aucune opération n'a lieu bien après elle.
        max_pages: Au-delà, le fichier est refusé en entier.

    Raises:
        PdfError: Fichier absent, abîmé, protégé, ou fait d'images.
        TooManyPagesError: Il a plus de `max_pages` pages, ou une page démesurée.
    """
    pages = read_words(path, max_pages)
    height = median(word.height for words in pages for word in words) or 1.0
    table = _Table(pages, height, _WITH_CENTS)
    if not table.has_operations:
        without_cents = _Table(pages, height, _WITHOUT_CENTS)
        table = without_cents if without_cents.has_operations else table
    return table.written(today)


# ─── Des mots aux lignes ──────────────────────────────────────────────────────


def _rows(words: Iterable[Word], height: float, amounts: re.Pattern[str]) -> list[_Row]:
    """Range les mots d'une page en lignes, de haut en bas, et réunit ceux qui se touchent."""
    lines: list[list[Word]] = []
    for word in sorted(words, key=lambda word: word.middle):
        if _DECORATION.fullmatch(word.text) and word.text not in _SIGNS:
            continue
        # Comparé au mot d'avant : un accent monte, une virgule descend, et la ligne est la même.
        if lines and word.middle - lines[-1][-1].middle <= height / 2:
            lines[-1].append(word)
        else:
            lines.append([word])
    rows = [_cells(line, height, amounts) for line in lines]
    sure = [cell for row in rows for cell in row if _is_sure_amount(cell, amounts)]
    shapes, below = _day_shapes(rows, sure), _bands(_Kind.AMOUNT, sure)
    return [_Row(tuple(row), tuple(_kinds(row, below, shapes, amounts))) for row in rows]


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
        return _SIGN_GAP if {before, after} & _SIGNS else _SIDE_GAP
    if _NUMBER_START.fullmatch(before) and _THREE_DIGITS.match(after):
        return _DIGITS_GAP
    # Deux montants ne sont jamais dans la même cellule, si serrées que soient leurs colonnes.
    are_two_sums = amounts.fullmatch(before) and _DIGIT.match(after.lstrip(f"{_MINUS}+"))
    return 0.0 if are_two_sums else _WORD_GAP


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
    row: Sequence[Word], sums: Sequence[_Column], shapes: set[str], amounts: re.Pattern[str]
) -> Iterable[_Kind]:
    """Sorte de chaque cellule.

    « 28.10 » est une date, ou un montant s'il est sous un montant (`sums`), ou si la page n'écrit
    pas ainsi ses jours (`shapes`).
    """
    has_amount = any(_is_sure_amount(cell, amounts) for cell in row)
    for index, cell in enumerate(row):
        is_amount = amounts.fullmatch(cell.text) is not None
        if cell.text in _SIGNS:
            yield _Kind.SIGN
            continue
        if not is_day(cell.text):
            yield _Kind.AMOUNT if is_amount else _Kind.TEXT
            continue
        is_only_one = 0 < index == len(row) - 1 and not has_amount
        is_below = any(cell.left < one.right and one.left < cell.right for one in sums)
        is_odd = bool(shapes) and _shape(cell.text) not in shapes
        is_sum = is_amount and (is_only_one or is_below or is_odd)
        yield _Kind.AMOUNT if is_sum else _Kind.DAY


# ─── Des lignes aux colonnes ──────────────────────────────────────────────────


def _title_rows(above: Sequence[_Row], height: float) -> list[int]:
    """La ligne des intitulés, au-dessus de la première opération, puis celles qui la complètent."""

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
    return [main, *beside]


def _stacked(rows: Sequence[_Row]) -> list[_Column]:
    """Un intitulé par colonne, encore vide. Son deuxième mot est parfois sous le premier.

    Args:
        rows: La ligne des intitulés, puis celles qui la complètent.
    """
    if not rows:
        return []
    stacks = {title: [title] for title in rows[0].cells}
    for word in (cell for row in rows[1:] for cell in row.cells):
        over = [title for title in stacks if title.left < word.right and word.left < title.right]
        middle = word.left + word.right
        stacks[min(over, key=lambda one: abs(one.left + one.right - middle))].append(word)
    texts = (sorted(words, key=lambda word: word.middle) for words in stacks.values())
    return [
        _Column(None, title.left, title.right, " ".join(word.text for word in words))
        for title, words in zip(stacks, texts, strict=True)
    ]


def _bands(kind: _Kind, cells: Iterable[Word], walls: Sequence[float] = ()) -> list[_Column]:
    """Bandes que ces cellules occupent, de gauche à droite.

    Args:
        kind: Leur sorte.
        cells: Les cellules de toutes les lignes.
        walls: Pour des libellés : ce qui en sépare deux qui ne sont pas l'un sous l'autre.
    """
    bands: list[_Column] = []
    for cell in sorted(cells, key=lambda cell: cell.left):
        last = bands[-1].right if bands else 0.0
        is_split = cell.left > last and (
            not walls or any(last < wall <= cell.right for wall in walls)
        )
        if bands and not is_split:
            bands[-1] = replace(bands[-1], right=max(last, cell.right))
        else:
            bands.append(_Column(kind, cell.left, cell.right))
    return bands


def _of_kind(rows: Iterable[_Row], kind: _Kind) -> list[Word]:
    """Les cellules de cette sorte."""
    return [
        cell for row in rows for cell, one in zip(row.cells, row.kinds, strict=True) if one is kind
    ]


def _hug_left(pages: Iterable[Sequence[_Row]], height: float) -> bool | None:
    """Vrai si les montants sont collés au bord gauche de leur colonne, comme sur une page web.

    `None` si rien ne le dit : ils ont tous la même largeur.
    """
    votes = 0
    for operations in pages:
        cells = _of_kind(operations, _Kind.AMOUNT)
        for band in _bands(_Kind.AMOUNT, cells):
            own = [cell for cell in cells if band.gap(cell) == 0]
            is_left = max(cell.left for cell in own) - band.left <= height / 2
            is_right = band.right - min(cell.right for cell in own) <= height / 2
            votes += len(own) * (is_left - is_right)
    return votes > 0 if votes else None


def _columns(
    operations: Sequence[_Row], titles: Sequence[_Column], hug_left: bool | None, height: float
) -> list[_Column]:
    """Bandes que les opérations occupent, une sorte de cellule à la fois, et leurs intitulés."""
    days, sums = (_bands(kind, _of_kind(operations, kind)) for kind in (_Kind.DAY, _Kind.AMOUNT))
    cells = []
    for row in operations:
        first, *others = _of_kind([row], _Kind.TEXT)
        # « 6S0,00 », sous les montants, n'est pas un libellé.
        labels = (
            cell
            for cell in others
            if not _DIGIT.search(cell.text) or all(one.gap(cell) for one in (*days, *sums))
        )
        cells += [first, *labels]
    walls = [*(title.left for title in titles), *(band.right for band in (*days, *sums))]
    texts = _bands(_Kind.TEXT, cells, walls)
    if hug_left is None:
        starts = (abs(title.left - band.left) for title in titles for band in texts)
        # Des intitulés centrés sont au plus près de leur colonne, où que soient les montants.
        hug_left = False if min(starts, default=0.0) <= height else None
    return _without_holes(_titled([*days, *texts, *sums], titles, hug_left, height))


def _titled(
    columns: Sequence[_Column], titles: Sequence[_Column], hug_left: bool | None, height: float
) -> list[_Column]:
    """Donne à chaque colonne son intitulé, en commençant par les mieux placés.

    Un intitulé n'en nomme qu'une. S'il n'a pas d'opération sous lui, il garde une colonne vide.
    """
    pairs = sorted(
        (column.gap(title), column.offset(title), at, rank)
        for at, column in enumerate(columns)
        for rank, title in enumerate(titles)
        if _may_name(title, column, titles, columns, hug_left)
    )
    names: dict[int, int] = {}
    for _, _, at, rank in pairs:
        if at not in names and rank not in names.values():
            names[at] = rank
    named = [
        replace(column, title=titles[names[at]].title) if at in names else column
        for at, column in enumerate(columns)
    ]
    # Une case finit avec son intitulé s'il est collé à droite, sinon là où commence le suivant.
    end_with_title = any(
        columns[at].kind is _Kind.AMOUNT and abs(columns[at].right - titles[rank].right) <= height
        for at, rank in names.items()
    )
    ends = [*(title.left for title in titles[1:]), math.inf]
    empty = [
        title if end_with_title else replace(title, right=max(title.right, ends[rank]))
        for rank, title in enumerate(titles)
        if rank not in names.values()
    ]
    return sorted([*named, *empty], key=lambda column: column.left)


def _may_name(
    title: _Column,
    column: _Column,
    titles: Sequence[_Column],
    columns: Sequence[_Column],
    hug_left: bool | None,
) -> bool:
    """Vrai si cet intitulé peut être celui de cette colonne, même sans être au-dessus d'elle."""
    if column.kind is not _Kind.AMOUNT:
        if column.gap(title) == 0:
            # Un long libellé passe aussi sous les intitulés suivants.
            return title is next(one for one in titles if column.gap(one) == 0)
        first, last = sorted((title.left, column.left))
        return not any(first < one.left < last for one in columns)
    if hug_left is None:
        return True
    # Collé au bord droit, un montant est parfois loin de son intitulé, et tout près du suivant.
    if hug_left:
        return title is next((one for one in titles if one.right > column.left), None)
    return title is next((one for one in reversed(titles) if one.left < column.right), None)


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


class _Page:
    """Une page, et le numéro de ses lignes sûres : un jour, un libellé et un montant bien lus."""

    def __init__(self, words: Iterable[Word], height: float, amounts: re.Pattern[str]) -> None:
        self.rows = _rows(words, height, amounts)
        self.sure = [index for index, row in enumerate(self.rows) if row.is_operation]
        self.titles = _title_rows(self.rows[: self.sure[0]], height) if self.sure else []

    def pick(self, indexes: Iterable[int]) -> list[_Row]:
        """Ces lignes."""
        return [self.rows[index] for index in indexes]


class _Table:
    """Le tableau du relevé, toutes pages réunies."""

    def __init__(
        self, words: Iterable[Sequence[Word]], height: float, amounts: re.Pattern[str]
    ) -> None:
        self._height, self._amounts = height, amounts
        self._columns: list[_Column] = []
        # Celles de la page lue, sous leur numéro dans le tableau.
        self._here: dict[int, _Column] = {}
        self._lines: list[_Line] = []
        self._has_begun = False
        # Des banques n'écrivent la date qu'une fois par jour.
        self._shares_days = False
        pages = [_Page(page, height, amounts) for page in words]
        operations = [page.pick(page.sure) for page in pages]
        self._hug_left = _hug_left(operations, height)
        self._sign_places = {
            place for rows in operations for row in rows for place in row.sign_places
        }
        self._has_value_days = _has_value_days(pages)
        found = self._find_columns(pages)
        self._here = next(filter(None, found), {})
        for page, columns in zip(pages, found, strict=True):
            self._here = columns or self._here
            self._add_page(page)

    @property
    def has_operations(self) -> bool:
        """Vrai si une opération a été trouvée."""
        return any(line.part is _Part.OPERATION for line in self._lines)

    def written(self, today: date) -> list[list[str]]:
        """Toutes les lignes, avec le nom du compte devant s'il y en a plusieurs.

        Args:
            today: Date du jour.

        Returns:
            Une cellule par colonne. Une seule par ligne si aucune opération n'a été trouvée : sans
            colonnes, un montant tomberait sous l'intitulé d'un autre.
        """
        if not self.has_operations:
            return [[line.text] for line in self._lines]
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

    def _find_columns(self, pages: Sequence[_Page]) -> list[dict[int, _Column]]:
        """Les colonnes de chaque page, sous leur numéro. Aucune pour une page sans opération."""
        found: list[dict[int, _Column]] = []
        titles: list[_Column] = []
        for page in pages:
            # Une page qui continue le tableau ne répète pas toujours ses intitulés.
            titles = _stacked(page.pick(page.titles)) or titles
            known = {} if page.titles else dict(enumerate(self._columns))
            sure = page.pick(page.sure)
            here = self._numbered(
                _columns(sure, titles, self._hug_left, self._height) if sure else ()
            )
            found.append({**known, **here} if sure else {})
        return found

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

    def _add_page(self, page: _Page) -> None:
        """Ajoute les lignes d'une page."""
        inside = self._inside(page)
        rows = [
            self._reread(row) if index in inside else row for index, row in enumerate(page.rows)
        ]
        last = max((index for index, row in enumerate(rows) if row.is_operation), default=0)
        # Un deuxième tableau, plus bas, les répète.
        titles = {row.text for row in page.pick(page.titles)}
        operation: _Line | None = None
        above = 0.0
        for index, row in enumerate(rows):
            is_near, above = row.middle - above <= _NEXT_LINE * self._height, row.middle
            if row.text in titles:
                self._add_titles()
                operation = None
                continue
            may_open = bool(page.sure) and index in inside
            if row.is_operation or (may_open and self._lacks_its_sum(rows, index)):
                operation = self._add(_Part.OPERATION, self._aligned(row))
            elif operation is None or not self._continues(operation, row, is_near):
                is_inside = index < last or (is_near and self._shares_days)
                operation = self._same_day(operation, row) if operation and is_inside else None
                if operation is None:
                    self._add_other(row)

    def _inside(self, page: _Page) -> Container[int]:
        """Lignes du tableau. Ailleurs, « 29/12/2026 Page 3 » n'est pas une opération."""
        rows, sure = page.rows, page.sure
        alike = {index for index, row in enumerate(rows) if any(map(_seems_a_sum, row.cells[1:]))}
        if not sure:
            return alike
        first, last = max(page.titles, default=sure[0]), sure[-1]
        spaces = (below.middle - row.middle for row, below in pairwise(rows[first : last + 1]))
        # Les lignes d'un tableau ne sont jamais exactement à la même distance.
        reach = max((_NEXT_LINE * self._height, *spaces)) + self._height / 2
        while last + 1 < len(rows) and rows[last + 1].middle - rows[last].middle <= reach:
            last += 1
        while not page.titles and first and rows[first].middle - rows[first - 1].middle <= reach:
            first -= 1
        return {*range(first, last + 1), *(at for at in alike if rows[at].starts_with_day)}

    def _lacks_its_sum(self, rows: Sequence[_Row], index: int) -> bool:
        """Vrai pour une opération dont le montant est plus bas, ou manque."""
        row = rows[index]
        if not row.starts_with_day or row.has_amount or not row.has_label:
            return False
        following = rows[index + 1 : index + 1 + _MOST_FOLLOWERS]
        after = next((one for one in following if one.starts_with_day or one.has_amount), None)
        if after is not None and not after.starts_with_day and not after.is_summary:
            return True
        return not (self._has_value_days and _is_value_day(rows, index))

    def _reread(self, row: _Row) -> _Row:
        """La même ligne, où un texte chiffré est ce que dit sa place : « l4/12 », « 6S0,00 ».

        Illisible, il est rendu tel quel dans sa colonne : la personne le verra.
        """
        kinds = tuple(
            self._kind_here(cell, kind, is_only_sum=not row.has_amount)
            for cell, kind in zip(row.cells, row.kinds, strict=True)
        )
        return _Row(row.cells, kinds) if {_Kind.DAY, _Kind.AMOUNT} <= {*kinds} else row

    def _kind_here(self, cell: Word, kind: _Kind, is_only_sum: bool) -> _Kind:
        if kind is not _Kind.TEXT or not _DIGIT.search(cell.text) or not self._here:
            return kind
        column = self._here[_closest(self._here, cell)]
        if column.kind is _Kind.TEXT or column.gap(cell) > 0:
            return kind
        if column.kind is _Kind.DAY:
            # « l4/12/2026 LOYER », d'un seul tenant, reste un libellé.
            return _Kind.DAY if cell.right <= column.right + self._height else kind
        # À côté d'un vrai montant, ce n'est peut-être qu'un libellé trop long.
        is_aligned = is_only_sum or column.offset(cell) <= self._height
        return _Kind.AMOUNT if is_aligned else kind

    def _add(self, part: _Part, cells: dict[int, str]) -> _Line:
        line = _Line(part, cells)
        self._lines.append(line)
        self._has_begun |= part in (_Part.TITLES, _Part.OPERATION)
        return line

    def _add_titles(self) -> None:
        if not any(line.part is _Part.TITLES for line in self._lines):
            self._add(_Part.TITLES, {})

    def _add_other(self, row: _Row) -> None:
        if self._has_amount(row):
            self._add(_Part.SUMMARY, self._aligned(row))
        elif self._has_begun or row.starts_with_day:
            # Une seule cellule : tassées à gauche, « 29/12/2026 | Page | 3 » serait une opération.
            self._add(_Part.OUTSIDE, {0: row.text})
        else:
            self._add(_Part.OUTSIDE, dict(enumerate(cell.text for cell in row.cells)))

    def _continues(self, operation: _Line, row: _Row, is_near: bool) -> bool:
        """Ajoute à une opération la suite de son libellé, ou son montant s'il vient plus bas."""
        if row.is_detail:
            self._lengthen(operation, row.cells)
            return True
        if not is_near or row.is_summary:
            return False
        if self._has_amount(row):
            if self._has_sum(operation):
                return False
            for index, text in self._aligned(row).items():
                operation.cells[index] = f"{operation.cells.get(index, '')} {text}".strip()
            return True
        cells = row.cells[1:] if row.starts_with_day else row.cells
        start = self._here[self._label].left - self._height
        is_under = row.starts_with_day or cells[0].left >= start
        if not is_under or operation.followers >= _MOST_FOLLOWERS:
            return False
        self._lengthen(operation, cells)
        return True

    @property
    def _label(self) -> int:
        """Numéro de la colonne des libellés : la plus large."""
        texts = (index for index, column in self._here.items() if column.kind is _Kind.TEXT)
        return max(texts, key=lambda index: self._here[index].right - self._here[index].left)

    def _lengthen(self, operation: _Line, cells: Iterable[Word]) -> None:
        """Ajoute ces textes à son libellé."""
        texts = (operation.cells.get(self._label, ""), *(cell.text for cell in cells))
        operation.cells[self._label] = " ".join(texts).strip()
        operation.followers += 1

    def _same_day(self, operation: _Line, row: _Row) -> _Line | None:
        """Une opération sans date a celle de l'opération du dessus."""
        if row.is_summary or not row.has_label or not self._has_amount(row):
            return None
        days = [index for index, column in self._here.items() if column.kind is _Kind.DAY]
        first = min(days, key=lambda index: self._here[index].left)
        if self._here[first].gap(row.cells[0]) == 0:
            # Il y a un texte à la place du jour : ce n'est pas forcément le même.
            return self._add(_Part.OPERATION, self._aligned(row))
        self._shares_days = True
        above = {index: operation.cells[index] for index in days if index in operation.cells}
        return self._add(_Part.OPERATION, {**above, **self._aligned(row)})

    def _aligned(self, row: _Row) -> dict[int, str]:
        """Les textes d'une ligne, sous le numéro de leur colonne."""
        cells: dict[int, str] = {}
        for cell, kind in zip(row.cells, row.kinds, strict=True):
            if kind is _Kind.SIGN:
                continue
            index = self._nearest(cell, kind)
            text = _signed(cell.text, self._amounts) if kind is _Kind.AMOUNT else cell.text
            cells[index] = f"{cells.get(index, '')} {text}".strip()
        for at, kind in enumerate(row.kinds):
            if kind is _Kind.SIGN:
                self._add_sign(cells, row, at)
        return cells

    def _add_sign(self, cells: dict[int, str], row: _Row, at: int) -> None:
        """Donne un signe écrit à part au montant d'à côté.

        Sauf si sa case est vide sur cette ligne : « - » y remplace un montant, ou dit le sens de
        l'opération. La suite d'Iris sait lire les deux.
        """
        sign = row.cells[at]
        columns = {index: one for index, one in self._here.items() if self._may_hold(index, sign)}
        index = _closest(columns, sign) if columns else None
        if index is not None and index not in cells:
            if self._columns[index].kind is None:
                cells[index] = "-" if sign.text in _MINUS else sign.text
            return
        around = (one for one in (at - 1, at + 1) if 0 <= one < len(row.cells))
        beside = [row.cells[one] for one in around if row.kinds[one] is _Kind.AMOUNT]
        # Tantôt avant le montant, tantôt après : ce sont des cases vides, pas des signes.
        if beside and len(self._sign_places) < 2:
            if self._sign_places:
                amount = beside[-1 if True in self._sign_places else 0]
            else:
                amount = min(
                    beside, key=lambda one: max(one.left - sign.right, sign.left - one.right)
                )
            index = self._nearest(amount, _Kind.AMOUNT)
            cells[index] = _signed(f"{sign.text} {cells[index]}", self._amounts)

    def _may_hold(self, index: int, sign: Word) -> bool:
        """Vrai si ce signe, écrit à part, peut être dans la case de cette colonne."""
        column = self._here[index]
        if index == self._label or column.kind is _Kind.DAY or column.kind is _Kind.TEXT:
            # Un long libellé passe sous les colonnes suivantes.
            return index != self._label and column.gap(sign) == 0
        middle = (sign.left + sign.right) / 2
        if self._hug_left:
            return column.kind is None or column.left <= middle
        return middle <= column.right

    def _nearest(self, cell: Word, kind: _Kind) -> int:
        fitting = {
            index: column for index, column in self._here.items() if column.kind in (kind, None)
        }
        return _closest(fitting or self._here, cell)

    def _has_sum(self, operation: _Line) -> bool:
        """Vrai si elle a déjà son montant, même illisible."""
        is_written = any(self._columns[index].kind is _Kind.AMOUNT for index in operation.cells)
        return is_written or bool(operation.amount(self._amounts))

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


def _closest(columns: Mapping[int, _Column], cell: Word) -> int:
    """Numéro de la colonne la plus proche de cette cellule."""
    return min(columns, key=lambda index: (columns[index].gap(cell), columns[index].offset(cell)))


def _seems_a_sum(cell: Word) -> bool:
    """« 650 EUR », « 6S0,00 » et « 650,00 (1) », mais pas « 3 », « 4,90 % » ni « 31.12.2026 »."""
    if _WITHOUT_CENTS.fullmatch(cell.text):
        return not cell.text.isdigit()
    digits, letters = (sum(map(test, cell.text)) for test in (str.isdigit, str.isalpha))
    is_like = _ODD_SUM.fullmatch(cell.text) is not None and digits > letters
    return is_like and not is_day(cell.text)


def _has_value_days(pages: Iterable[_Page]) -> bool:
    """Vrai si le relevé écrit, sous le jour, la date de valeur et la suite du libellé.

    Une seule fois ne prouve rien : ce peut être une opération dont le montant manque.
    """
    below = [_is_value_day(page.rows, index + 1) for page in pages for index in page.sure]
    return sum(below) > max(1, len(below) / 2)


def _is_value_day(rows: Sequence[_Row], index: int) -> bool:
    """« 04.12.2026 Abschlag Dezember », juste sous l'opération du 03.12.2026."""
    if not 0 < index < len(rows):
        return False
    above, row = rows[index - 1], rows[index]
    if not above.is_operation or not row.starts_with_day or row.has_amount:
        return False
    # Un montant collé à son libellé, ou une date de valeur à côté du jour : c'est une opération.
    return above.kinds.count(_Kind.DAY) == 1 and not _ENDS_WITH_CENTS.search(row.text)


def _signed(text: str, amounts: re.Pattern[str]) -> str:
    """« 45,00- », « 45,00 S » et « ($45.00) » deviennent « -45,00 », comme dans un tableur."""
    found = amounts.fullmatch(text)
    if found is None:
        return text
    is_out = found["side"] in _OUT or any(sign in found["before"] for sign in f"{_MINUS}(")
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
