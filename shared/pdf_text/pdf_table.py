"""Retrouve le tableau d'un relevé écrit dans un PDF, d'après la place de ses mots.

Un PDF ne contient pas de tableau : seulement des mots, posés sur une page. Une opération se
reconnaît à sa date, son libellé et son montant ; une colonne, aux cellules de même sorte placées
l'une sous l'autre.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from enum import Enum, auto
from functools import cached_property
from itertools import combinations, pairwise, product
from pathlib import Path
from statistics import median

from shared.pdf_text.pdf_rows import (
    ANNOUNCES_A_DAY,
    ENDS_WITH_CENTS,
    HAS_BALANCE,
    HAS_DIGIT,
    MINUS,
    MOST_FOLLOWERS,
    NEXT_LINE,
    SIDES,
    WITH_CENTS,
    WITHOUT_CENTS,
    Kind,
    Row,
    rows_of_a_page,
    seems_a_sum,
    signed,
    with_whole_operations,
)
from shared.pdf_text.pdf_words import Word, read_words
from shared.pdf_text.short_days import add_years, is_day
from shared.table_cells import simple_text

_LONGEST_NAME = 60

_ACCOUNT = re.compile(r"\b(?:compte|livret|account|konto|iban|cuenta|conto|rekening)\b")
_ACCOUNT_NUMBER = re.compile(r"\d(?: ?\d){4,}")
# « Date | N° de RIB | Devise | Période | Page » : ces intitulés-là parlent du relevé lui-même.
_ABOUT_THE_STATEMENT = re.compile(
    r"\b(?:page|pagina|seite|blatt|folio|feuillet|iban|rib|bic|swift|bban|blz|sort code"
    r"|periode|period|periodo|zeitraum|releve|statement|extrait|extracto|estratto|auszug\w*"
    r"|kontoauszug\w*|afschrift\w*|agence|branch|filiale|sucursal|oficina|guichet"
    r"|(?:n|no|nr|numero|number) (?:de |du )?(?:compte|account)|account (?:no|number)|kontonummer"
    r"|rekeningnummer|(?:n|numero) (?:de )?cuenta|numero conto)\b"
)
ACCOUNT_TITLE = "Compte"


@dataclass(frozen=True)
class _Column:
    """Une colonne : la sorte de ses cellules, `None` si elle est vide, ses bords, son intitulé."""

    kind: Kind | None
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
    # Rang du tableau que ces intitulés commencent.
    table: int = 0

    @property
    def text(self) -> str:
        return " ".join(self.cells.values())

    @property
    def is_balance(self) -> bool:
        return self.part is _Part.SUMMARY and bool(HAS_BALANCE.search(simple_text(self.text)))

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
    table = _Table(pages, height, WITH_CENTS)
    if not table.has_operations:
        without_cents = _Table(pages, height, WITHOUT_CENTS)
        table = without_cents if without_cents.has_operations else table
    return table.written(today)


# ─── Des lignes aux colonnes ──────────────────────────────────────────────────


def _title_rows(above: Sequence[Row], operations: Sequence[Row], height: float) -> list[int]:
    """La ligne des intitulés, au-dessus de la première opération, puis celles qui la complètent.

    « Date » est parfois un peu plus haut que les autres, et « opération » un peu plus bas : ils
    nomment la colonne qui est sous eux et que la ligne principale ne nomme pas.
    """
    main = next((at for at in reversed(range(len(above))) if above[at].may_be_titles), None)
    if main is None:
        return []
    titles = above[main].cells
    bands = [
        band
        for kind in (Kind.DAY, Kind.AMOUNT)
        for band in _bands(kind, _of_kind(operations, kind))
    ]
    untitled = [band for band in bands if not _is_beneath(band, titles)]
    places: list[Word | _Column] = [*titles, *untitled]
    beside = [
        index
        for index in (main - 1, main + 1)
        if 0 <= index < len(above)
        and above[index].is_wordy
        and abs(above[index].middle - above[main].middle) <= NEXT_LINE * height
        and all(_is_beneath(cell, places) for cell in above[index].cells)
        # « DEPOSITS AND ADDITIONS » passe sur plusieurs : c'est le nom de ce qui suit.
        and (len(above[index].cells) > 1 or not _is_over_many(above[index].cells[0], titles))
    ]
    return [main, *beside]


def _is_over_many(cell: Word, titles: Iterable[Word]) -> bool:
    return sum(_is_beneath(cell, [title]) for title in titles) > 1


def _is_beneath(cell: Word | _Column, others: Iterable[Word | _Column]) -> bool:
    """Vrai si l'un des autres est à la même place, plus haut ou plus bas."""
    return any(cell.left < one.right and one.left < cell.right for one in others)


def _stacked(rows: Sequence[Row]) -> list[_Column]:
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
        nearest = min(over, key=lambda one: abs(one.left + one.right - middle), default=word)
        stacks.setdefault(nearest, []).append(word)
    texts = (sorted(words, key=lambda word: word.middle) for words in stacks.values())
    columns = [
        _Column(None, title.left, title.right, " ".join(word.text for word in words))
        for title, words in zip(stacks, texts, strict=True)
    ]
    return sorted(columns, key=lambda column: column.left)


def _bands(kind: Kind, cells: Iterable[Word], walls: Sequence[float] = ()) -> list[_Column]:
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


def _of_kind(rows: Iterable[Row], kind: Kind) -> list[Word]:
    """Les cellules de cette sorte."""
    return [
        cell for row in rows for cell, one in zip(row.cells, row.kinds, strict=True) if one is kind
    ]


def _hug_left(pages: Iterable[Sequence[Row]], height: float) -> bool | None:
    """Vrai si les montants sont collés au bord gauche de leur colonne, comme sur une page web.

    `None` si rien ne le dit : ils ont tous la même largeur.
    """
    votes = 0
    for operations in pages:
        cells = _of_kind(operations, Kind.AMOUNT)
        for band in _bands(Kind.AMOUNT, cells):
            own = [cell for cell in cells if band.gap(cell) == 0]
            is_left = max(cell.left for cell in own) - band.left <= height / 2
            is_right = band.right - min(cell.right for cell in own) <= height / 2
            votes += len(own) * (is_left - is_right)
    return votes > 0 if votes else None


def _columns(
    operations: Sequence[Row], titles: Sequence[_Column], hug_left: bool | None, height: float
) -> list[_Column]:
    """Bandes que les opérations occupent, une sorte de cellule à la fois, et leurs intitulés."""
    days, sums = (_bands(kind, _of_kind(operations, kind)) for kind in (Kind.DAY, Kind.AMOUNT))
    cells = []
    for row in operations:
        first, *others = _of_kind([row], Kind.TEXT)
        # « 6S0,00 », sous les montants, n'est pas un libellé.
        labels = (
            cell
            for cell in others
            if not HAS_DIGIT.search(cell.text) or all(one.gap(cell) for one in (*days, *sums))
        )
        cells += [first, *labels]
    walls = [*(title.left for title in titles), *(band.right for band in (*days, *sums))]
    texts = _bands(Kind.TEXT, cells, walls)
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
        columns[at].kind is Kind.AMOUNT and abs(columns[at].right - titles[rank].right) <= height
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
    if column.kind is not Kind.AMOUNT:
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
        is_text = last is not None and last.kind is column.kind is Kind.TEXT
        if last is not None and is_text and not (last.title and column.title):
            joined[-1] = replace(last, right=column.right, title=last.title or column.title)
        else:
            joined.append(column)
    return joined


# ─── Le tableau ───────────────────────────────────────────────────────────────


def _frames(pages: Iterable[_Page]) -> set[str]:
    """Intitulés du cadre où une banque écrit, sur chaque page, le compte et la période.

    Il n'a jamais qu'une ligne sous lui, et les opérations sont sous d'autres intitulés. Lu comme
    un tableau, il cacherait les vrais.
    """
    most: defaultdict[str, int] = defaultdict(int)
    for page in pages:
        for text, under in page.under_titles():
            most[text] = max(most[text], len(under))
    frames = {
        text
        for text, count in most.items()
        if count == 1 and _ABOUT_THE_STATEMENT.search(simple_text(text))
    }
    has_a_table = any(count for text, count in most.items() if text not in frames)
    return frames if has_a_table else set()


class _Page:
    """Une page, ou l'un de ses tableaux, et le numéro de ses lignes sûres.

    Une ligne sûre a un jour, un libellé et un montant bien lus.
    """

    def __init__(self, rows: list[Row], height: float) -> None:
        self.rows = rows
        self._height = height
        self.sure = [index for index, row in enumerate(self.rows) if row.is_operation]
        # Le cadre du relevé, sa date, son compte et sa période : ses lignes.
        self.frame: set[int] = set()
        # Vrai si un autre tableau que celui d'avant commence ici.
        self.is_new = False

    def tables(self) -> Iterable[_Page]:
        """Sépare ses tableaux : le détail d'une carte n'a pas les intitulés du compte."""
        cuts, current = [0], None
        for index, row in enumerate(self.rows):
            if index in self.frame or not self._heads_a_table(index):
                continue
            if current and not _are_alike(current, row):
                cuts.append(index)
            current = row
        if len(cuts) == 1:
            return [self]
        return [self._part(*ends) for ends in pairwise((*cuts, len(self.rows)))]

    def _part(self, start: int, end: int) -> _Page:
        part = _Page(self.rows[start:end], self._height)
        part.frame = {index - start for index in self.frame if start <= index < end}
        part.sure = [index for index in part.sure if index not in part.frame]
        return part

    @property
    def head(self) -> Row | None:
        """Sa ligne d'intitulés, `None` si elle n'en a pas, ou si ce n'en sont peut-être pas."""
        main = self.titles[0] if self.titles else None
        return None if main is None or not self._heads_a_table(main) else self.rows[main]

    def _heads_a_table(self, index: int) -> bool:
        """Vrai si des opérations commencent juste sous ces intitulés, colonne par colonne."""
        row = self.rows[index]
        first = next((at for at in self.sure if at > index), None)
        if not row.may_be_titles or first is None:
            return False
        below = self.rows[first]
        # Un intitulé tient parfois sur deux lignes.
        if below.middle - row.middle > 2 * NEXT_LINE * self._height:
            return False
        columns = [_Column(None, cell.left, cell.right) for cell in row.cells]
        ends = [next(cell for cell, kind in below.pairs if kind is Kind.DAY)]
        ends += [cell for cell, kind in below.pairs if kind is Kind.AMOUNT][-1:]
        reach = NEXT_LINE * self._height
        return all(min(column.gap(cell) for column in columns) <= reach for cell in ends)

    @cached_property
    def titles(self) -> list[int]:
        """Numéro de ses lignes d'intitulés, la principale en premier."""
        above = self.rows[: self.sure[0]] if self.sure else []
        return _title_rows(above, self.pick(self.sure), self._height)

    def under_titles(self) -> Iterable[tuple[str, list[int]]]:
        """Chaque ligne qui peut être celle des intitulés, et les lignes datées en dessous."""
        heads = [index for index, row in enumerate(self.rows) if row.may_be_titles]
        for head, following in pairwise((*heads, len(self.rows))):
            dated = [
                index
                for index in range(head + 1, following)
                if self.rows[index].starts_with_day or index in self.sure
            ]
            yield self.rows[head].text, dated

    def leave_out(self, frames: Container[str]) -> None:
        """Sort du tableau les cadres qui ont ces intitulés."""
        for index, row in enumerate(self.rows):
            if row.may_be_titles and row.text in frames:
                self.frame.add(index)
                # Ses intitulés tiennent parfois sur deux lignes.
                while index and self._is_close_and_wordy(index - 1):
                    index -= 1
                    self.frame.add(index)
        for text, under in self.under_titles():
            if text in frames:
                self.frame.update(under)
        self.sure = [index for index in self.sure if index not in self.frame]

    def _is_close_and_wordy(self, index: int) -> bool:
        above, below = self.rows[index : index + 2]
        return above.is_wordy and below.middle - above.middle <= NEXT_LINE * self._height

    def pick(self, indexes: Iterable[int]) -> list[Row]:
        """Ces lignes."""
        return [self.rows[index] for index in indexes]


def _are_alike(titles: Row, others: Row) -> bool:
    """Vrai pour les intitulés d'un même tableau, à un mot près."""
    one, other = ({simple_text(cell.text) for cell in row.cells} for row in (titles, others))
    return one <= other or other <= one or 2 * len(one & other) > len(one | other)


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
        # Rang du tableau en cours.
        self._table = 0
        # Des banques n'écrivent la date qu'une fois par jour.
        self._shares_days = False
        rows = [rows_of_a_page(page, height, amounts) for page in words]
        pages = [_Page(page, height) for page in with_whole_operations(rows, height)]
        frames = _frames(pages)
        for page in pages:
            page.leave_out(frames)
        pages = [table for page in pages for table in page.tables()]
        self._mark_new_tables(pages)
        # Les colonnes de chaque tableau.
        self._tables: list[set[int]] = [set()]
        operations = [page.pick(page.sure) for page in pages]
        self._hug_left = _hug_left(operations, height)
        self._sign_places = {
            place for rows in operations for row in rows for place in row.sign_places
        }
        self._has_value_days = _has_value_days(pages)
        found = self._find_columns(pages)
        self._together = self._sums_together(pages, found)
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

    @staticmethod
    def _mark_new_tables(pages: Iterable[_Page]) -> None:
        current = None
        for page in pages:
            if head := page.head:
                page.is_new = current is not None and not _are_alike(current, head)
                current = head

    def _sums_together(
        self, pages: Iterable[_Page], found: Iterable[dict[int, _Column]]
    ) -> set[frozenset[int]]:
        """Paires de colonnes qu'une même opération remplit : un montant et le solde."""
        together: set[frozenset[int]] = set()
        for page, columns in zip(pages, found, strict=True):
            self._here = columns
            for row in page.pick(page.sure):
                sums = {
                    self._nearest(cell, kind) for cell, kind in row.pairs if kind is Kind.AMOUNT
                }
                together.update(map(frozenset, combinations(sums, 2)))
        return together

    def _find_columns(self, pages: Sequence[_Page]) -> list[dict[int, _Column]]:
        """Les colonnes de chaque page, sous leur numéro. Aucune pour une page sans opération."""
        found: list[dict[int, _Column]] = []
        titles: list[_Column] = []
        for page in pages:
            # Une page qui continue le tableau ne répète pas toujours ses intitulés.
            titles = _stacked(page.pick(page.titles)) or titles
            if page.is_new:
                self._tables.append(set())
            known = {} if page.titles else {at: self._columns[at] for at in self._tables[-1]}
            sure = page.pick(page.sure)
            here = self._numbered(
                _columns(sure, titles, self._hug_left, self._height) if sure else ()
            )
            self._tables[-1].update(here)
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
        self._table += page.is_new
        inside = self._inside(page)
        rows = [
            self._reread(row) if index in inside else row for index, row in enumerate(page.rows)
        ]
        sure = (index for index, row in enumerate(rows) if row.is_operation)
        last = max((index for index in sure if index not in page.frame), default=0)
        # Un deuxième tableau, plus bas, les répète.
        titles = {row.text for row in page.pick(page.titles)}
        operation: _Line | None = None
        above = 0.0
        for index, row in enumerate(rows):
            is_near, above = row.middle - above <= NEXT_LINE * self._height, row.middle
            if index in page.frame:
                # Ses intitulés tiennent dans une cellule : ce ne sont pas ceux du tableau.
                self._add_outside(row, is_whole=self._has_begun or row.is_wordy)
                operation = None
                continue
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
        alike = {index for index, row in enumerate(rows) if any(map(seems_a_sum, row.cells[1:]))}
        if not sure:
            return alike
        first, last = max(page.titles, default=sure[0]), sure[-1]
        spaces = (below.middle - row.middle for row, below in pairwise(rows[first : last + 1]))
        # Les lignes d'un tableau ne sont jamais exactement à la même distance.
        reach = max((NEXT_LINE * self._height, *spaces)) + self._height / 2
        while last + 1 < len(rows) and rows[last + 1].middle - rows[last].middle <= reach:
            last += 1
        while not page.titles and first and rows[first].middle - rows[first - 1].middle <= reach:
            first -= 1
        return {*range(first, last + 1), *(at for at in alike if rows[at].starts_with_day)}

    def _lacks_its_sum(self, rows: Sequence[Row], index: int) -> bool:
        """Vrai pour une opération dont le montant est plus bas, ou manque."""
        row = rows[index]
        if not row.starts_with_day or row.has_amount or not row.has_label:
            return False
        following = rows[index + 1 : index + 1 + MOST_FOLLOWERS]
        after = next((one for one in following if one.starts_with_day or one.has_amount), None)
        if after is not None and not after.starts_with_day and not after.is_summary:
            return True
        return not (self._has_value_days and _is_value_day(rows, index))

    def _reread(self, row: Row) -> Row:
        """La même ligne, où un texte chiffré est ce que dit sa place : « l4/12 », « 6S0,00 ».

        Illisible, il est rendu tel quel dans sa colonne : la personne le verra.
        """
        kinds = tuple(
            self._kind_here(cell, kind, is_only_sum=not row.has_amount)
            for cell, kind in zip(row.cells, row.kinds, strict=True)
        )
        return Row(row.cells, kinds) if {Kind.DAY, Kind.AMOUNT} <= {*kinds} else row

    def _kind_here(self, cell: Word, kind: Kind, is_only_sum: bool) -> Kind:
        if kind is not Kind.TEXT or not HAS_DIGIT.search(cell.text) or not self._here:
            return kind
        column = self._here[_closest(self._here, cell)]
        if column.kind is Kind.TEXT or column.gap(cell) > 0:
            return kind
        if column.kind is Kind.DAY:
            # « l4/12/2026 LOYER », d'un seul tenant, reste un libellé.
            return Kind.DAY if cell.right <= column.right + self._height else kind
        # À côté d'un vrai montant, ce n'est peut-être qu'un libellé trop long.
        is_aligned = is_only_sum or column.offset(cell) <= self._height
        return Kind.AMOUNT if is_aligned else kind

    def _add(self, part: _Part, cells: dict[int, str]) -> _Line:
        line = _Line(part, cells)
        self._lines.append(line)
        self._has_begun |= part in (_Part.TITLES, _Part.OPERATION)
        return line

    def _add_titles(self) -> None:
        known = (line.table for line in self._lines if line.part is _Part.TITLES)
        if self._table not in known:
            self._add(_Part.TITLES, {}).table = self._table

    def _add_other(self, row: Row) -> None:
        if self._has_amount(row):
            self._add(_Part.SUMMARY, self._aligned(row))
        else:
            # Une seule cellule : tassées à gauche, « 29/12/2026 | Page | 3 » serait une opération.
            self._add_outside(row, is_whole=self._has_begun or row.starts_with_day)

    def _add_outside(self, row: Row, is_whole: bool) -> None:
        """Ajoute une ligne qui n'est pas du tableau, en une cellule si elle est entière."""
        texts = [row.text] if is_whole else [cell.text for cell in row.cells]
        self._add(_Part.OUTSIDE, dict(enumerate(texts)))

    def _continues(self, operation: _Line, row: Row, is_near: bool) -> bool:
        """Ajoute à une opération la suite de son libellé, ou son montant s'il vient plus bas."""
        if row.is_detail:
            self._lengthen(operation, row.cells)
            return True
        if not is_near or row.is_summary or ANNOUNCES_A_DAY.match(row.text):
            return False
        if len(row.cells) == 1 and row.text in SIDES:
            return self._add_side(operation, row.cells[0])
        if self._has_amount(row):
            aligned = self._aligned(row)
            if self._has_sum(operation) and not self._completes(operation, row, aligned):
                return False
            for index, text in aligned.items():
                operation.cells[index] = f"{operation.cells.get(index, '')} {text}".strip()
            return True
        cells = row.cells[1:] if row.starts_with_day else row.cells
        start = self._here[self._label].left - self._height
        is_under = row.starts_with_day or cells[0].left >= start
        if not is_under or operation.followers >= MOST_FOLLOWERS:
            return False
        self._lengthen(operation, cells)
        return True

    def _add_side(self, operation: _Line, side: Word) -> bool:
        """« CR », seul sous un montant, dit que cet argent entre."""
        for index, column in self._here.items():
            text = operation.cells.get(index, "")
            if column.gap(side) == 0 and self._amounts.fullmatch(text):
                operation.cells[index] = signed(f"{text} {side.text}", self._amounts)
                return True
        return False

    def _completes(self, operation: _Line, row: Row, cells: Container[int]) -> bool:
        """Vrai si l'opération n'avait que son solde, et cette ligne, son montant."""
        # Une colonne dont aucune ligne sûre n'a rien dit n'a pas encore de sorte.
        amounts = (Kind.AMOUNT, None)
        sums = [index for index in self._here if self._columns[index].kind in amounts]
        own = [index for index in sums if index in operation.cells]
        more = [index for index in sums if index in cells]
        pairs = [frozenset(pair) for pair in product(own, more)]
        return not row.starts_with_day and all(pair in self._together for pair in pairs)

    @property
    def _label(self) -> int:
        """Numéro de la colonne des libellés : la plus large."""
        texts = (index for index, column in self._here.items() if column.kind is Kind.TEXT)
        return max(texts, key=lambda index: self._here[index].right - self._here[index].left)

    def _lengthen(self, operation: _Line, cells: Iterable[Word]) -> None:
        """Ajoute ces textes à son libellé."""
        texts = (operation.cells.get(self._label, ""), *(cell.text for cell in cells))
        operation.cells[self._label] = " ".join(texts).strip()
        operation.followers += 1

    def _same_day(self, operation: _Line, row: Row) -> _Line | None:
        """Une opération sans date a celle de l'opération du dessus."""
        if row.is_summary or not row.has_label or not self._has_amount(row):
            return None
        days = [index for index, column in self._here.items() if column.kind is Kind.DAY]
        first = min(days, key=lambda index: self._here[index].left)
        if self._here[first].gap(row.cells[0]) == 0:
            # Il y a un texte à la place du jour : ce n'est pas forcément le même.
            return self._add(_Part.OPERATION, self._aligned(row))
        self._shares_days = True
        above = {index: operation.cells[index] for index in days if index in operation.cells}
        return self._add(_Part.OPERATION, {**above, **self._aligned(row)})

    def _aligned(self, row: Row) -> dict[int, str]:
        """Les textes d'une ligne, sous le numéro de leur colonne."""
        cells: dict[int, str] = {}
        for cell, kind in zip(row.cells, row.kinds, strict=True):
            if kind is Kind.SIGN:
                continue
            index = self._nearest(cell, kind)
            text = signed(cell.text, self._amounts) if kind is Kind.AMOUNT else cell.text
            cells[index] = f"{cells.get(index, '')} {text}".strip()
        for at, kind in enumerate(row.kinds):
            if kind is Kind.SIGN:
                self._add_sign(cells, row, at)
        return cells

    def _add_sign(self, cells: dict[int, str], row: Row, at: int) -> None:
        """Donne un signe écrit à part au montant d'à côté.

        Sauf si sa case est vide sur cette ligne : « - » y remplace un montant, ou dit le sens de
        l'opération. La suite d'Iris sait lire les deux.
        """
        sign = row.cells[at]
        columns = {index: one for index, one in self._here.items() if self._may_hold(index, sign)}
        index = _closest(columns, sign) if columns else None
        if index is not None and index not in cells:
            if self._columns[index].kind is None:
                cells[index] = "-" if sign.text in MINUS else sign.text
            return
        around = (one for one in (at - 1, at + 1) if 0 <= one < len(row.cells))
        beside = [row.cells[one] for one in around if row.kinds[one] is Kind.AMOUNT]
        # Tantôt avant le montant, tantôt après : ce sont des cases vides, pas des signes.
        if beside and len(self._sign_places) < 2:
            if self._sign_places:
                amount = beside[-1 if True in self._sign_places else 0]
            else:
                amount = min(
                    beside, key=lambda one: max(one.left - sign.right, sign.left - one.right)
                )
            index = self._nearest(amount, Kind.AMOUNT)
            cells[index] = signed(f"{sign.text} {cells[index]}", self._amounts)

    def _may_hold(self, index: int, sign: Word) -> bool:
        """Vrai si ce signe, écrit à part, peut être dans la case de cette colonne."""
        column = self._here[index]
        if index == self._label or column.kind is Kind.DAY or column.kind is Kind.TEXT:
            # Un long libellé passe sous les colonnes suivantes.
            return index != self._label and column.gap(sign) == 0
        middle = (sign.left + sign.right) / 2
        if self._hug_left:
            return column.kind is None or column.left <= middle
        return middle <= column.right

    def _nearest(self, cell: Word, kind: Kind) -> int:
        fitting = {
            index: column for index, column in self._here.items() if column.kind in (kind, None)
        }
        return _closest(fitting or self._here, cell)

    def _has_sum(self, operation: _Line) -> bool:
        """Vrai si elle a déjà son montant, même illisible."""
        is_written = any(self._columns[index].kind is Kind.AMOUNT for index in operation.cells)
        return is_written or bool(operation.amount(self._amounts))

    def _has_amount(self, row: Row) -> bool:
        """Vrai si un montant de la ligne est dans une colonne de montants."""
        return any(
            kind is Kind.AMOUNT and column.kind in (kind, None) and column.gap(cell) == 0
            for cell, kind in zip(row.cells, row.kinds, strict=True)
            for column in self._here.values()
        )

    def _days(self, line: _Line) -> list[int]:
        """Colonnes où cette opération a une date."""
        columns = self._columns
        return [
            index
            for index, text in sorted(line.cells.items())
            if columns[index].kind is Kind.DAY and is_day(text)
        ]

    def _proofs(self, line: _Line) -> Iterable[str]:
        """Ce qui, dans une ligne, dit la période du relevé et sa façon d'écrire les nombres."""
        if line.part is not _Part.OPERATION:
            return line.cells.values()
        columns = self._columns
        return [text for i, text in line.cells.items() if columns[i].kind is Kind.AMOUNT]

    def _row(self, line: _Line, account: str) -> list[str]:
        if line.part is _Part.OUTSIDE:
            return list(line.cells.values())
        titles = {index: self._columns[index].title for index in self._tables[line.table]}
        cells = titles if line.part is _Part.TITLES else line.cells
        row = [cells.get(index, "") for index in range(len(self._columns))]
        if not account:
            return row
        return [ACCOUNT_TITLE if line.part is _Part.TITLES else account, *row]


def _closest(columns: Mapping[int, _Column], cell: Word) -> int:
    """Numéro de la colonne la plus proche de cette cellule."""
    return min(columns, key=lambda index: (columns[index].gap(cell), columns[index].offset(cell)))


def _has_value_days(pages: Iterable[_Page]) -> bool:
    """Vrai si le relevé écrit, sous le jour, la date de valeur et la suite du libellé.

    Une seule fois ne prouve rien : ce peut être une opération dont le montant manque.
    """
    below = [_is_value_day(page.rows, index + 1) for page in pages for index in page.sure]
    return sum(below) > max(1, len(below) / 2)


def _is_value_day(rows: Sequence[Row], index: int) -> bool:
    """« 04.12.2026 Abschlag Dezember », juste sous l'opération du 03.12.2026."""
    if not 0 < index < len(rows):
        return False
    above, row = rows[index - 1], rows[index]
    if not above.is_operation or not row.starts_with_day or row.has_amount:
        return False
    # Un montant collé à son libellé, ou une date de valeur à côté du jour : c'est une opération.
    return above.kinds.count(Kind.DAY) == 1 and not ENDS_WITH_CENTS.search(row.text)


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
