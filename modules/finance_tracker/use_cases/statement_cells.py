"""Lit une cellule d'un relevé : un jour, une somme, un sens ou un texte, et rien d'autre.

Sous un tableau, « Page 2 » ou « Édité le 28/12/2026 » tombent dans les mêmes colonnes que les
opérations : une cellule ne compte que si elle ne contient que ce qu'on y cherche.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from modules.finance_tracker.use_cases.column_titles import SIDES
from shared.clean_text import one_line
from shared.table_cells import Cell, Habits, simple_text
from shared.typed_json import LONGEST_TEXT

_WORD = r"[^\W\d_]+"
# La date commence la cellule, après un jour de la semaine au plus. Au milieu, comme dans
# « (..1234) 2026-12-26 Rimi », elle fait partie d'un libellé.
_DAY = re.compile(
    rf"\W*(?:{_WORD}\W+)?(?:\d{{8}}|\d{{1,4}}(?i:er|st|nd|rd|th)?\W{{1,2}}(?:\d{{1,2}}|{_WORD})"
    r"\W{1,3}\d{1,4})(?!\d)"
    rf"|\W*{_WORD}\W+\d{{1,2}}\W{{1,3}}\d{{4}}"
)
_LETTER = re.compile(r"[^\W\d_]")
_LETTERS_AND_DIGITS = re.compile(r"[^\W_]+")
# « T10:11:12Z », « 10:11 AM CEST » : une heure peut suivre la date, pas un libellé.
_MOST_LETTERS_OF_A_TIME = 6
# Un numéro de compte peut ressembler à une date : « 15361128 ».
_FIRST_YEAR = 1970
# « 12.50 DR », « 12,50 S », « 12.50 O/D » : le sens est écrit derrière le nombre.
_SIDE_AFTER = re.compile(r"\d\s*([A-Za-z]{1,6}|[Oo]/[Dd])\W*$")
_SIGNS = {"+": 1, "-": -1, "−": -1}
# « ="0001234" » ou « '0001234 » : ainsi, Excel garde les zéros du début.
_FORMULA = re.compile(r'="([^"]*)"|\'(\d\S*)')
# « ******** » : un trait dessiné entre deux lignes. Un tiret seul peut vouloir dire « débit ».
_RULE = re.compile(r"[-–—=*_.#~ ]{2,}")
# Bien plus que le plus long des libellés, même étalé sur plusieurs lignes.
_LONGEST_CELL = 2000


def tidy(cell: Cell) -> Cell:
    """La même cellule, sans espace autour et de longueur raisonnable.

    Args:
        cell: La cellule. Faite d'espaces ou d'un trait, elle est vide.
    """
    if not isinstance(cell, str):
        return cell
    text = cell[:_LONGEST_CELL].strip()
    if _RULE.fullmatch(text):
        return ""
    found = _FORMULA.fullmatch(text)
    return found[1] or found[2] or "" if found else text


def read_day(cell: Cell, habits: Habits) -> date | None:
    """Jour d'une cellule, `None` si elle contient autre chose qu'une date et une heure.

    Args:
        cell: La cellule.
        habits: Comment ce relevé écrit ses dates.
    """
    if isinstance(cell, str):
        found = _DAY.match(cell)
        if not found or len(_LETTER.findall(cell, found.end())) > _MOST_LETTERS_OF_A_TIME:
            return None
    day = habits.day(cell)
    return day if day and day.year >= _FIRST_YEAR else None


def is_blank(cell: Cell) -> bool:
    """Vrai si une colonne de sommes ne dit rien ici : des banques y écrivent un tiret.

    Args:
        cell: La cellule.
    """
    return isinstance(cell, str) and not cell.strip(" -–—")


def read_sum(cell: Cell, habits: Habits) -> Decimal | None:
    """Somme d'une cellule, avec son signe.

    Args:
        cell: La cellule.
        habits: Comment cette colonne écrit ses nombres.
    """
    amount = habits.exact(cell)
    side = _side_after(cell) if amount else None
    return amount if amount is None or side is None else abs(amount) * side


def has_written_sign(cell: Cell) -> bool:
    """Vrai si une somme positive dit elle-même que l'argent entre : « +12,50 », « 12.50 CR ».

    Args:
        cell: La cellule.
    """
    return isinstance(cell, str) and (cell.startswith("+") or _side_after(cell) is not None)


def _side_after(cell: Cell) -> int | None:
    found = _SIDE_AFTER.search(cell) if isinstance(cell, str) else None
    return SIDES.get(found[1].replace("/", "").lower()) if found else None


def read_side(cell: Cell) -> int | None:
    """Sens d'une cellule : -1 si l'argent sort, 1 s'il entre, `None` si elle ne le dit pas.

    Args:
        cell: « D », « Débit », « Af », « CRDT », « + »…
    """
    if not isinstance(cell, str):
        return None
    return SIDES.get(simple_text(cell)) or _SIGNS.get(cell)


def read_text(cell: Cell) -> str:
    """Texte d'une cellule, sur une ligne et sans caractère caché.

    Args:
        cell: La cellule. Un nombre entier d'Excel perd son « .0 ».
    """
    if isinstance(cell, float):
        return str(Habits().exact(cell) or "")
    return one_line(str(cell), LONGEST_TEXT)


def has_letters(text: str) -> bool:
    """Vrai si un texte n'est pas fait que de chiffres et de signes.

    Args:
        text: Le texte.
    """
    return _LETTER.search(text) is not None


def comparable(text: str) -> str:
    """Texte sans accent, sans majuscule et sans ponctuation, quel que soit son alphabet.

    Args:
        text: Un libellé. `simple_text` effacerait le grec ou le cyrillique.
    """
    plain = text.casefold()
    if not plain.isascii():
        letters = unicodedata.normalize("NFKD", plain)
        plain = "".join(char for char in letters if not unicodedata.combining(char))
    return " ".join(_LETTERS_AND_DIGITS.findall(plain)) or " ".join(text.split())


def join_texts(cells: Iterable[Cell]) -> str:
    """Libellé fait de plusieurs cellules, sans rien écrire deux fois.

    Args:
        cells: Les cellules, la plus importante en premier.
    """
    kept: dict[str, str] = {}
    for text in map(read_text, cells):
        # Entre deux espaces, « Üür » n'est pas dans « Üürileandja ».
        plain = f" {comparable(text)} "
        if not text or any(plain in known for known in kept):
            continue
        # « RIMI » puis « 1234 RIMI TALLINN » : le second dit tout.
        kept = {known: written for known, written in kept.items() if known not in plain}
        kept[plain] = text
    return one_line(" ".join(kept.values()), LONGEST_TEXT)
