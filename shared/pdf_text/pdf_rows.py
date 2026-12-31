"""Range les mots d'une page de relevé en lignes, et dit ce qu'est chaque cellule.

Un jour, un texte, un montant ou un signe écrit à part. Une opération est une ligne qui a un jour,
un libellé et un montant ; des banques les écrivent sur deux ou trois lignes, réunies ici.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from enum import Enum, auto
from functools import cached_property
from itertools import pairwise
from statistics import median

from shared.pdf_text.pdf_words import Word
from shared.pdf_text.short_days import is_day
from shared.table_cells import CURRENCY_CODES, simple_text

# Distances en hauteurs de ligne. Deux mots d'une même cellule se touchent presque.
_WORD_GAP = 1.0
# « 1 234,56 » : le « 1 » est étroit, et des banques écrivent comme une machine à écrire.
_DIGITS_GAP = 2.0
# « 45,00 | S » : le côté est parfois loin de son nombre, dans une colonne à lui.
_SIDE_GAP = 4.0
# En largeurs de lettre, pour une police où elles sont toutes aussi larges : un seul espace, et le
# blanc autour d'une parenthèse.
_TYPED_GAP = 1.9
# Les mots courts, et ceux de quelques lignes, ont parfois la même largeur par hasard.
_LONG_WORD = 5
_FEWEST_LONG_WORDS = 10
_ALMOST_THE_SAME = 0.1
# Un espace entre un signe et son nombre. Plus loin, « - » marque peut-être la case vide d'à côté.
_SIGN_GAP = 0.5
NEXT_LINE = 2.5
MOST_FOLLOWERS = 8
# Deux façons de réunir les opérations se valent, à peu de lignes près.
_ALMOST_ALL = 0.8
_FEWEST_TITLES = 3

# Tous les tirets qu'un PDF met à la place du signe moins.
MINUS = "-\u2212\u2013\u2014\u2010\u2011\u2012\ufe63\uff0d\u00ad"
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
        rf"\*{{0,3}}(?P<before>[{MINUS}+(]?\s?"
        rf"(?:(?P<currency>{_CURRENCY})|{_SILENT_CURRENCY})?\s?[{MINUS}+]?)"
        rf"\s?(?P<number>{number})\s?\)?\s?(?P<unit>{_CURRENCY})?\s?"
        rf"(?:(?P<side>[{MINUS}+]|C[Rr]|D[RrBb]|OD|A[Ff]|B[Ii][Jj]|[CDHKS])(?:\s{_CURRENCY})?)?"
        r"\*{0,3}"
    )


# Un montant a ses décimales : « 12 » seul est un numéro. Sauf dans un relevé qui n'en a nulle part,
# en yens ou en francs CFA.
WITH_CENTS = _amounts(rf"{_WHOLE_NUMBER}[.,]\d{{2}}")
WITHOUT_CENTS = _amounts(_WHOLE_NUMBER)
_SIGNS = frozenset({*MINUS, "+"})
SIDES = _SIGNS | {"CR", "Cr", "DR", "Dr", "DB", "Db", "OD", "C", "D", "H", "K", "S"}
SIDES |= {"AF", "Af", "BIJ", "Bij"}
# « 45,00- », « 45,00 S » (Soll), « 45,00 D », « 45,00 Af » : l'argent sort. « H » (Haben), « C »,
# « K » et « Bij » : il entre. « OD » (overdrawn) : le compte est à découvert.
_OUT = frozenset({*MINUS, "D", "DR", "Dr", "DB", "Db", "OD", "S", "AF", "Af"})
_POINT_DECIMALS = re.compile(r"\.\d{2}(?!\d)")
_NUMBER_START = re.compile(rf"\*{{0,3}}[{MINUS}+(]?\s?\d{{1,3}}(?: \d{{3}})*")
_THREE_DIGITS = re.compile(r"\d{3}(?!\d)")
ENDS_WITH_CENTS = re.compile(r"\d[.,]\d{2}\W*$")
_ODD_SUM = re.compile(r"[^\w%/]*\d[^%/]*[.,][^%/]*")
# Traits et puces dessinés avec des lettres.
_DECORATION = re.compile(r"[-=_.]{2,}|[*¨•|_=·]+")
_LETTERS = re.compile(r"[^\W\d_]{2,}")
HAS_DIGIT = re.compile(r"\d")
_BALANCE = r"(?:solde|balance|saldo|saldi|kontostand|jaak)"
# « TOTAL ENERGIES » et « NEW BALANCE STORE » sont des marchands.
_A_SHOP = r"(?! (?:energies?|access|direct|express|relais|station|store|shop|outlet|paris|lyon)\b)"
HAS_BALANCE = re.compile(rf"\b{_BALANCE}\b")
_SUMMARY = re.compile(
    rf"(?:[a-z]+ ){{0,2}}(?:{_BALANCE}|total|totaux|totals|somme|summe|ubertrag"
    rf"|report(?:er?)?|riport(?:o|are)|suma (?:y sigue|anterior)"
    rf"|carried forward|brought forward|[bc] f)\b{_A_SHOP}"
)
# « dont frais 1,00 » : une partie de l'opération du dessus, déjà comptée.
_DETAIL = re.compile(
    r"(?:dont|y compris|inclu(?:s|se|ses|sief|ding|des?|ded|ye|id[oa]s?|indo)|incl|inkl(?:usive)?"
    r"|davon|darin|of which|di cui|waarvan|de l[oa]s cuales|d[oa]s quais|varav|hvor?av|hvoraf|heraf"
    r"|herav|w tym|z toho)\b"
)
# « Buchungsdatum: 04.05.2026 », au-dessus des opérations de ce jour.
ANNOUNCES_A_DAY = re.compile(
    r"(?:buchungsdatum|buchungstag|datum|date|jour|fecha|data|dato|dag)\s*:?\s+(?=\S)",
    re.IGNORECASE,
)


class Kind(Enum):
    DAY = auto()
    TEXT = auto()
    AMOUNT = auto()
    # Un « - » ou un « + » écrit à part.
    SIGN = auto()


@dataclass(frozen=True)
class Row:
    """Une ligne de la page : ses cellules, de gauche à droite, et leur sorte."""

    cells: tuple[Word, ...]
    kinds: tuple[Kind, ...]

    @property
    def pairs(self) -> tuple[tuple[Word, Kind], ...]:
        """Chaque cellule et sa sorte."""
        return tuple(zip(self.cells, self.kinds, strict=True))

    @cached_property
    def middle(self) -> float:
        return sum(cell.middle for cell in self.cells) / len(self.cells)

    @cached_property
    def text(self) -> str:
        return " ".join(cell.text for cell in self.cells)

    @cached_property
    def is_wordy(self) -> bool:
        """Vrai sans aucun chiffre."""
        return HAS_DIGIT.search(self.text) is None

    @property
    def may_be_titles(self) -> bool:
        """Vrai si elle peut être la ligne d'intitulés d'un tableau."""
        return self.is_wordy and len(self.cells) >= _FEWEST_TITLES

    @property
    def starts_with_day(self) -> bool:
        return self.kinds[0] is Kind.DAY

    @property
    def has_amount(self) -> bool:
        return Kind.AMOUNT in self.kinds

    @property
    def sign_places(self) -> set[bool]:
        """Vrai si un signe à part est avant son premier montant, faux s'il est après le dernier."""
        ends = [kind for kind in self.kinds if kind in (Kind.SIGN, Kind.AMOUNT)]
        return {at == 0 for at in (0, -1) if ends[at] is Kind.SIGN}

    @cached_property
    def has_label(self) -> bool:
        return any(kind is Kind.TEXT and _LETTERS.search(cell.text) for cell, kind in self.pairs)

    @cached_property
    def is_summary(self) -> bool:
        """Un solde, un total ou un report."""
        return _SUMMARY.match(simple_text(self.text)) is not None

    @cached_property
    def is_detail(self) -> bool:
        """« dont frais 1,00 » : une partie de l'opération du dessus."""
        return _DETAIL.match(simple_text(self.text)) is not None

    @property
    def is_known(self) -> bool:
        """Vrai si elle a déjà son jour, ou n'est pas une opération."""
        return Kind.DAY in self.kinds or self.is_summary or self.is_detail

    @cached_property
    def is_dated_summary(self) -> bool:
        """« 4 mai 2026 | Solde du jour | 1 234,56 », mais pas « TOTAL GARAGE », un marchand."""
        others = " ".join(cell.text for cell, kind in self.pairs if kind is not Kind.DAY)
        found = _SUMMARY.match(simple_text(others))
        return self.starts_with_day and bool(found and HAS_BALANCE.search(found[0]))

    @cached_property
    def is_operation(self) -> bool:
        is_whole = Kind.DAY in self.kinds and self.has_amount and self.has_label
        # « Solde au | 30/11/2026 | 1 234,56 » a aussi une date, mais pas au début.
        return is_whole and (self.starts_with_day or not self.is_summary)


def rows_of_a_page(words: Iterable[Word], height: float, amounts: re.Pattern[str]) -> list[Row]:
    """Range les mots d'une page en lignes, de haut en bas, et réunit ceux qui se touchent."""
    lines: list[list[Word]] = []
    words = sorted(words, key=lambda word: word.middle)
    typed = _TYPED_GAP * _letter_width(words) / height
    for word in words:
        if _DECORATION.fullmatch(word.text) and word.text not in _SIGNS:
            continue
        # Comparé au mot d'avant : un accent monte, une virgule descend, et la ligne est la même.
        if lines and word.middle - lines[-1][-1].middle <= height / 2:
            lines[-1].append(word)
        else:
            lines.append([word])
    rows = _with_their_sides([_cells(line, height, typed, amounts) for line in lines], amounts)
    sure = [cell for row in rows for cell in row if _is_sure_amount(cell, amounts)]
    shapes = _day_shapes(rows, sure)
    return [Row(tuple(row), tuple(_kinds(row, sure, shapes, amounts))) for row in rows]


def _letter_width(words: Iterable[Word]) -> float:
    """Largeur d'une lettre si elles ont toutes la même, comme sur une machine à écrire, sinon 0."""
    widths = [
        (word.right - word.left) / len(word.text) for word in words if len(word.text) >= _LONG_WORD
    ]
    if len(widths) < _FEWEST_LONG_WORDS:
        return 0.0
    usual = median(widths)
    alike = sum(abs(width - usual) <= _ALMOST_THE_SAME * usual for width in widths)
    return usual if alike >= _ALMOST_ALL * len(widths) else 0.0


def _with_their_sides(rows: Sequence[list[Word]], amounts: re.Pattern[str]) -> list[list[Word]]:
    """Recolle « 0,91 | D » si la page a déjà « 61,37 D » : ce n'est pas une autre colonne."""
    are_joined = any(
        (found := amounts.fullmatch(cell.text)) and found["side"] and found["side"] not in _SIGNS
        for row in rows
        for cell in row
    )
    return [_with_its_side(row, amounts) for row in rows] if are_joined else [*rows]


def _with_its_side(row: Sequence[Word], amounts: re.Pattern[str]) -> list[Word]:
    cells: list[Word] = []
    for cell in row:
        found = amounts.fullmatch(cells[-1].text) if cells else None
        if found and not found["side"] and cell.text in SIDES - _SIGNS:
            cells[-1] = _joined(cells[-1], cell)
        else:
            cells.append(cell)
    return cells


def _joined(word: Word, other: Word) -> Word:
    """Les deux dans une même cellule."""
    return Word(
        f"{word.text} {other.text}",
        word.left,
        min(word.top, other.top),
        max(word.right, other.right),
        max(word.bottom, other.bottom),
    )


def _cells(
    line: Sequence[Word], height: float, typed: float, amounts: re.Pattern[str]
) -> list[Word]:
    """Réunit les mots d'une ligne qui sont dans la même cellule.

    Args:
        line: Ses mots.
        height: Hauteur d'une ligne.
        typed: Largeur d'un espace de machine à écrire, en hauteurs de ligne, 0 pour une autre
            police.
        amounts: Ce qu'est un montant.
    """
    cells: list[Word] = []
    line = sorted(line, key=lambda word: word.left)
    for index, word in enumerate(line):
        # La date du début ne se mêle jamais au libellé qui la suit.
        ends_a_day = bool(cells) and all(is_day(cell.text) for cell in cells)
        joined = f"{cells[-1].text} {word.text}" if cells else word.text
        # « 4 mai », puis « de », puis « 2026 ».
        following = line[index + 1].text if index + 1 < len(line) else ""
        if (
            not cells
            or (ends_a_day and not (is_day(joined) or is_day(f"{joined} {following}")))
            or word.left - cells[-1].right
            > height * _largest_gap(cells[-1].text, word.text, typed, amounts)
        ):
            cells.append(word)
        else:
            cells[-1] = _joined(cells[-1], word)
    return cells


def _largest_gap(before: str, after: str, typed: float, amounts: re.Pattern[str]) -> float:
    """Vide permis entre deux mots d'une même cellule, en hauteurs de ligne."""
    if before in _SIGNS or (after in SIDES and amounts.fullmatch(before)):
        return max(_SIGN_GAP, typed) if {before, after} & _SIGNS else _SIDE_GAP
    if _NUMBER_START.fullmatch(before) and _THREE_DIGITS.match(after):
        return _DIGITS_GAP
    # Deux montants ne sont jamais dans la même cellule, si serrées que soient leurs colonnes.
    are_two_sums = amounts.fullmatch(before) and HAS_DIGIT.match(after.lstrip(f"{MINUS}+"))
    return 0.0 if are_two_sums else max(_WORD_GAP, typed)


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
    row: Sequence[Word], sums: Sequence[Word], shapes: set[str], amounts: re.Pattern[str]
) -> Iterable[Kind]:
    """Sorte de chaque cellule.

    « 28.10 » est une date, ou un montant s'il est sous un montant (`sums`), ou si la page n'écrit
    pas ainsi ses jours (`shapes`).
    """
    has_amount = any(_is_sure_amount(cell, amounts) for cell in row)
    for index, cell in enumerate(row):
        is_amount = amounts.fullmatch(cell.text) is not None
        if cell.text in _SIGNS:
            yield Kind.SIGN
            continue
        if not is_day(cell.text):
            yield Kind.AMOUNT if is_amount else Kind.TEXT
            continue
        is_only_one = 0 < index == len(row) - 1 and not has_amount
        is_below = any(cell.left < one.right and one.left < cell.right for one in sums)
        is_odd = bool(shapes) and _shape(cell.text) not in shapes
        is_sum = is_amount and (is_only_one or is_below or is_odd)
        yield Kind.AMOUNT if is_sum else Kind.DAY


# ─── Une opération écrite sur plusieurs lignes ────────────────────────────────


@dataclass(frozen=True)
class _Way:
    """Une façon de réunir les opérations.

    Attributes:
        pages: Les lignes de chaque page, une fois réunies.
        gaps: Pour chaque opération réunie, le plus grand blanc entre deux de ses lignes.
    """

    pages: Sequence[list[Row]]
    gaps: Sequence[float]


def with_whole_operations(pages: Sequence[list[Row]], height: float) -> Sequence[list[Row]]:
    """Réunit le jour, le libellé et le montant qu'une banque écrit sur des lignes différentes.

    Le jour est en titre, au-dessus de plusieurs opérations, ou bien une opération tient sur deux ou
    trois lignes. Rien ne change si la plupart sont déjà entières.

    Args:
        pages: Les lignes de chaque page.
        height: Hauteur d'une ligne.
    """
    pages = [_with_dated_labels(rows, height) for rows in _with_joined_days(pages, height)]
    own = sum(row.is_operation and not row.is_dated_summary for rows in pages for row in rows)
    ways = (
        _with_days_above(pages, height),
        _with_other_half(pages, height, step=-1),
        _with_other_half(pages, height, step=1),
    )
    most = max(own, *(len(way.gaps) for way in ways))
    if most == own:
        return pages
    # « Jour, montant, jour, montant » : le blanc est plus grand entre deux opérations que dedans.
    likely = [way for way in ways if len(way.gaps) >= max(own + 1, _ALMOST_ALL * most)]
    return min(likely, key=lambda way: (round(median(way.gaps) / height, 1), -len(way.gaps))).pages


def _with_dated_labels(rows: Sequence[Row], height: float) -> list[Row]:
    """Rend au libellé la date par laquelle commence sa suite : « 02/05/26 14:32 ALPHA ».

    Elle est sous le libellé de l'opération du dessus, et pas sous son jour.
    """
    found: list[Row] = []
    operation: Row | None = None
    has_amount = False
    above = 0.0
    for row in rows:
        is_near, above = row.middle - above <= NEXT_LINE * height, row.middle
        if not is_near or row.is_summary or row.may_be_titles:
            operation = None
        is_whole = has_amount and row.has_amount
        if operation and row.starts_with_day and not is_whole and _is_under_label(row, operation):
            row = Row(row.cells, (Kind.TEXT, *row.kinds[1:]))
        elif row.starts_with_day:
            operation, has_amount = (row if row.has_label else None), False
        has_amount |= row.has_amount
        found.append(row)
    return found


def _is_under_label(row: Row, operation: Row) -> bool:
    """Vrai si cette ligne commence sous le libellé de l'opération, et pas sous un de ses jours."""
    first = row.cells[0]
    over = {
        kind
        for cell, kind in operation.pairs
        if first.left < cell.right and cell.left < first.right
    }
    return over == {Kind.TEXT}


def _with_joined_days(pages: Sequence[list[Row]], height: float) -> Sequence[list[Row]]:
    """Recolle les jours coupés par une colonne trop étroite : « 31/05/202 » puis « 6 »."""
    own = sum(row.starts_with_day for rows in pages for row in rows)
    joined = [_joined_days(rows, height) for rows in pages]
    return [rows for rows, _ in joined] if sum(count for _, count in joined) > own else pages


def _joined_days(rows: Sequence[Row], height: float) -> tuple[list[Row], int]:
    left, count = [*rows], 0
    for at in range(len(rows)):
        for size in (3, 2):
            pieces = left[at : at + size]
            if len(pieces) < size or not all(row.cells for row in pieces):
                continue
            firsts = [row.cells[0] for row in pieces]
            are_stacked = all(
                abs(below.left - above.left) <= height
                and below.middle - above.middle <= NEXT_LINE * height
                for above, below in pairwise(firsts)
            )
            texts = [cell.text for cell in firsts]
            day = next(filter(is_day, (" ".join(texts), "".join(texts))), "")
            if not (are_stacked and day):
                continue
            whole = replace(firsts[0], text=day)
            left[at] = Row((whole, *pieces[0].cells[1:]), (Kind.DAY, *pieces[0].kinds[1:]))
            for below, row in enumerate(pieces[1:], start=at + 1):
                left[below] = Row(row.cells[1:], row.kinds[1:])
            count += 1
            break
    return [row for row in left if row.cells], count


def _with_days_above(pages: Sequence[list[Row]], height: float) -> _Way:
    """Donne à chaque opération le jour écrit au-dessus de son groupe, comme dans une application.

    « Lundi 4 mai 2026 », puis des lignes sans date.
    """
    edge = _left_edge(pages)
    dated: list[list[Row]] = []
    gaps: list[float] = []
    day, gap, is_first = "", 0.0, False
    beside: Word | None = None
    for rows in pages:
        dated.append([])
        above = rows[0].middle if rows else 0.0
        for row in rows:
            blank, above = row.middle - above, row.middle
            if found := _day_above(row):
                day, gap, is_first = found, 0.0, True
                # « 04/05/2026 | Solde du jour | 1 234,56 » : ce jour est sous « Date », les autres
                # y vont aussi.
                beside = row.cells[0] if row.is_dated_summary else None
            elif is_first:
                # Le blanc de la première vaut pour les suivantes, qui ont le même jour.
                gap = max(gap, blank)
            if row.starts_with_day and row.is_operation and not row.is_dated_summary:
                # Elle a son jour : celui d'au-dessus ne vaut plus pour les suivantes.
                day = ""
            if day and row.has_amount and row.has_label and not row.is_known:
                is_first = False
                gaps.append(gap)
                first = row.cells[0]
                cell = (
                    replace(beside, top=first.top, bottom=first.bottom)
                    if beside
                    else _on_the_left(first, day, edge, height)
                )
                row = Row((cell, *row.cells), (Kind.DAY, *row.kinds))
            dated[-1].append(row)
    return _Way(dated, gaps)


def _day_above(row: Row) -> str:
    """Le jour d'une ligne qui ne dit que lui, ou lui et le solde du soir. Vide pour toute autre."""
    if row.is_dated_summary:
        return row.cells[0].text
    day = ANNOUNCES_A_DAY.sub("", row.text, count=1)
    return day if is_day(day) else ""


def _with_other_half(pages: Sequence[list[Row]], height: float, step: int) -> _Way:
    """Complète chaque montant sans jour, ou sans libellé, avec les lignes d'à côté.

    Args:
        pages: Les lignes de chaque page.
        height: Hauteur d'une ligne.
        step: -1 pour chercher au-dessus du montant, 1 pour chercher en dessous.
    """
    edge = _left_edge(pages)
    found: list[list[Row]] = []
    gaps: list[float] = []
    for rows in pages:
        whole = [*rows]
        for at, row in enumerate(rows):
            if not row.has_amount or row.is_operation or row.is_summary or row.is_detail:
                continue
            other = _other_half(rows, at, step, height)
            if other is None:
                continue
            head, tail = sorted((at, other))
            merged, rest = _merged(whole[head], whole[tail], edge, height)
            if merged.is_operation:
                whole[head], whole[tail] = merged, rest
                between = rows[min(at, other) : max(at, other) + 1]
                gaps.append(max(low.middle - high.middle for high, low in pairwise(between)))
        found.append([row for row in whole if row.cells])
    return _Way(found, gaps)


def _other_half(rows: Sequence[Row], at: int, step: int, height: float) -> int | None:
    """Rang de la ligne qui a ce qui manque à ce montant, `None` s'il n'y en a pas."""
    needs_a_day = Kind.DAY not in rows[at].kinds
    found = None
    for other in range(at + step, at + step * (MOST_FOLLOWERS + 1), step):
        if not 0 <= other < len(rows):
            break
        row = rows[other]
        is_near = abs(row.middle - rows[other - step].middle) <= NEXT_LINE * height
        if not is_near or row.has_amount or row.is_summary or row.may_be_titles:
            break
        if needs_a_day:
            if row.starts_with_day:
                return other
        elif Kind.DAY in row.kinds:
            break
        elif row.has_label:
            found = other
            # Un libellé écrit au-dessus de son montant commence par sa première ligne.
            if step > 0:
                break
    return found


def _merged(head: Row, tail: Row, edge: float, height: float) -> tuple[Row, Row]:
    """L'opération entière, à la place de sa première ligne, et ce qui reste de la seconde."""
    texts = [cell for cell, kind in head.pairs if kind is Kind.TEXT]
    moved = [(cell, kind) for cell, kind in tail.pairs if kind is not Kind.TEXT or not texts]
    first, cells = head.cells[0], []
    for cell, kind in moved:
        cell = replace(cell, top=first.top, bottom=first.bottom)
        is_under = any(cell.left < one.right and one.left < cell.right for one in texts)
        if kind is Kind.DAY and is_under:
            cell = _on_the_left(cell, cell.text, edge, height)
        cells.append((cell, kind))
    both = sorted((*head.pairs, *cells), key=lambda pair: pair[0].left)
    rest = [pair for pair in tail.pairs if pair not in moved]
    return _row_of(both), _row_of(rest)


def _row_of(pairs: Sequence[tuple[Word, Kind]]) -> Row:
    return Row(tuple(cell for cell, _ in pairs), tuple(kind for _, kind in pairs))


def _left_edge(pages: Sequence[Sequence[Row]]) -> float:
    return min((cell.left for rows in pages for row in rows for cell in row.cells), default=0.0)


def _on_the_left(beside: Word, day: str, edge: float, height: float) -> Word:
    """Ce jour, dans une colonne à lui, à gauche de tout le reste."""
    return Word(day, edge - 9 * height, beside.top, edge - 2 * height, beside.bottom)


def signed(text: str, amounts: re.Pattern[str]) -> str:
    """« 45,00- », « 45,00 S » et « ($45.00) » deviennent « -45,00 », comme dans un tableur.

    « 45,00 CR » devient « +45,00 » : une banque ne marque parfois que l'argent qui entre.
    """
    found = amounts.fullmatch(text)
    if found is None:
        return text
    is_out = found["side"] in _OUT or any(sign in found["before"] for sign in f"{MINUS}(")
    unit = found["currency"] or found["unit"] or ""
    sign = "-" if is_out else "+" if found["side"] or "+" in found["before"] else ""
    return f"{sign}{found['number']} {unit}".strip()


def seems_a_sum(cell: Word) -> bool:
    """« 650 EUR », « 6S0,00 » et « 650,00 (1) », mais pas « 3 », « 4,90 % » ni « 31.12.2026 »."""
    if WITHOUT_CENTS.fullmatch(cell.text):
        return not cell.text.isdigit()
    digits, letters = (sum(map(test, cell.text)) for test in (str.isdigit, str.isalpha))
    is_like = _ODD_SUM.fullmatch(cell.text) is not None and digits > letters
    return is_like and not is_day(cell.text)
