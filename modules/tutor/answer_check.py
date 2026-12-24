"""Vérifie une réponse chiffrée par un vrai calcul : une IA se trompe parfois en calculant."""

from __future__ import annotations

import ast
import math
import operator
import re
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise

_MAX_FORMULA_CHARS = 400
_MAX_EXPONENT = 1000.0
_MAX_FACTORIAL = 170
# Un arrondi compte comme juste s'il ne s'éloigne pas trop : 102 pour 101,89, mais pas 0 pour 0,4.
_ROUNDING_LIMIT = 0.005
# Un résultat obtenu en arrondissant les étapes, ou tronqué au lieu d'être arrondi.
_CLOSE_ENOUGH = 1e-4
# « 2 ans », « 3 étapes » : un petit nombre rond ne trahit rien.
_COMMON_UP_TO = 12
# « 2/3 » est exact.
_EXACT_DECIMALS = 12

_NUMBER = re.compile(r"[-+−]?\d+(?:[\s\u00a0\u202f']\d{3})*(?:[.,]\d+)*")
_ANSWER = re.compile(
    rf"(?:[^\W\d]\w*\s*[=≈]\s*|[=≈$€£]\s*)?({_NUMBER.pattern})\s*(%|[^\d\s+*/^=()-][^\d+*/^=()]*)?"
)


@dataclass(frozen=True)
class Number:
    """Nombre lu dans un texte, avec sa précision."""

    value: float
    decimals: int
    is_percent: bool = False


def read_answer(text: str) -> Number | None:
    """Lit « 101,89 € », « x = 5 % » ou « 2/3 ». `None` si la réponse n'est pas un nombre."""
    match = _ANSWER.fullmatch(text.strip())
    if match is None:
        result = calculate(text.replace(",", "."))
        return None if result is None else Number(result, _EXACT_DECIMALS)
    unit = match.group(2) or ""
    return _number(match.group(1), is_percent=unit.startswith("%"))


def is_right(answer: Number, expected: float) -> bool:
    """`answer` vaut `expected`, à l'arrondi près."""
    values = [answer.value, answer.value / 100] if answer.is_percent else [answer.value]
    decimals = [answer.decimals, answer.decimals + 2]
    return any(
        _is_close(value, expected, places) for value, places in zip(values, decimals, strict=False)
    )


def reveals(text: str, expected: float, statement: str) -> bool:
    """`text` donne le résultat, alors qu'il n'est pas dans l'énoncé."""
    if abs(expected) <= _COMMON_UP_TO and expected == round(expected):
        return False
    known = {number.value for number in _numbers(statement)}
    shown = _numbers(text)
    if any(
        _is_close(number.value, expected, number.decimals) and number.value not in known
        for number in shown
    ):
        return True
    # « 11 trèfles sur 50 cartes » : la division est toute prête.
    return any(
        bottom.value != 0
        and not {top.value, bottom.value} <= known
        and _is_close(top.value / bottom.value, expected, _EXACT_DECIMALS)
        for top, bottom in pairwise(shown)
    )


def calculate(formula: str) -> float | None:
    """Calcule une formule écrite par l'IA, sans jamais l'exécuter comme du code.

    Args:
        formula: Nombres, `+ - * / **`, parenthèses et fonctions de `_FUNCTIONS`.

    Returns:
        Le résultat, `None` si la formule contient autre chose ou n'a pas de résultat.
    """
    if not formula or len(formula) > _MAX_FORMULA_CHARS:
        return None
    try:
        result = _value(ast.parse(formula.replace("^", "**").strip(), mode="eval").body)
    except (SyntaxError, ValueError, TypeError, ArithmeticError, RecursionError):
        return None
    return result if math.isfinite(result) else None


def _is_close(value: float, expected: float, decimals: int) -> bool:
    gap, size = abs(value - expected), abs(expected)
    if gap <= size * _CLOSE_ENOUGH:
        return True
    half_unit = 0.5 * 10**-decimals
    return gap <= half_unit * (1 + _CLOSE_ENOUGH) and gap <= size * _ROUNDING_LIMIT


def _numbers(text: str) -> list[Number]:
    return [_number(match.group()) for match in _NUMBER.finditer(text)]


def _number(digits: str, *, is_percent: bool = False) -> Number:
    digits = re.sub(r"[\s\u00a0\u202f']", "", digits).replace("−", "-")
    separators = re.findall(r"[.,]", digits)
    # « 1.234.567 » : le même signe plusieurs fois sépare les milliers.
    if len(separators) > 1 and len(set(separators)) == 1:
        return Number(float(re.sub(r"[.,]", "", digits)), 0, is_percent)
    whole, separator, decimals = digits, "", ""
    if separators:
        whole, separator, decimals = digits.rpartition(separators[-1])
    whole = re.sub(r"[.,]", "", whole)
    return Number(float(f"{whole}.{decimals or 0}"), len(decimals), is_percent)


def _power(base: float, exponent: float) -> float:
    if abs(exponent) > _MAX_EXPONENT:
        raise ValueError("exposant trop grand")
    result = base**exponent
    if isinstance(result, complex):
        raise ValueError("résultat complexe")
    return float(result)


def _factorial(number: float) -> float:
    if number != int(number) or number > _MAX_FACTORIAL:
        raise ValueError("factorielle impossible")
    return float(math.factorial(int(number)))


def _combinations(total: float, chosen: float) -> float:
    if total > _MAX_EXPONENT:
        raise ValueError("combinaison trop grande")
    return float(math.comb(int(total), int(chosen)))


def _normal_cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


_OPERATORS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: _power,
}
_FUNCTIONS: dict[str, Callable[..., float]] = {
    "sqrt": math.sqrt,
    "exp": math.exp,
    "ln": math.log,
    "log": math.log,
    "log10": math.log10,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "abs": abs,
    "factorial": _factorial,
    "comb": _combinations,
    "normal_cdf": _normal_cdf,
}
FORMULA_FUNCTIONS = tuple(_FUNCTIONS)
_CONSTANTS = {"pi": math.pi, "e": math.e}


def _value(node: ast.expr) -> float:
    match node:
        case ast.Constant(value=int() | float() as number) if not isinstance(number, bool):
            return float(number)
        case ast.Name(id=name) if name in _CONSTANTS:
            return _CONSTANTS[name]
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            return -_value(operand)
        case ast.UnaryOp(op=ast.UAdd(), operand=operand):
            return _value(operand)
        case ast.BinOp(left=left, op=sign, right=right) if type(sign) in _OPERATORS:
            return _OPERATORS[type(sign)](_value(left), _value(right))
        case ast.Call(func=ast.Name(id=name), args=args, keywords=[]) if name in _FUNCTIONS:
            return _FUNCTIONS[name](*(_value(argument) for argument in args))
    raise ValueError("formule non reconnue")
