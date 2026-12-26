r"""Formules LaTeX dites avec des mots : `K_t^{\alpha}` devient « K t puissance alpha »."""

from __future__ import annotations

import re
from dataclasses import dataclass

_SIGN_RE = re.compile(r"\\[a-zA-Z]+|\\.|\d+(?:[.,]\d+)?|\s+|.", re.DOTALL)
_CLOSING = {"(": ")", "[": "]", "{": "}", r"\{": r"\}", r"\langle": r"\rangle"}

# Signe : (français, anglais).
_GREEK = {
    **{
        name: (name, name)
        for name in (
            "alpha gamma delta epsilon iota kappa lambda mu nu xi pi rho sigma tau upsilon phi psi"
        ).split()
    },
    "beta": ("bêta", "beta"),
    "zeta": ("zêta", "zeta"),
    "eta": ("êta", "eta"),
    "theta": ("thêta", "theta"),
    "chi": ("khi", "chi"),
    "omega": ("oméga", "omega"),
}
_GREEK_SIGNS = dict(
    zip(
        "αβγδεζηθικλμνξπρστυφχψω",
        "alpha beta gamma delta epsilon zeta eta theta iota kappa "
        "lambda mu nu xi pi rho sigma tau upsilon phi chi psi omega".split(),
        strict=True,
    )
)
_EQUAL, _PLUS, _MINUS = ("égale", "equals"), ("plus", "plus"), ("moins", "minus")
_TIMES, _OVER = ("fois", "times"), ("sur", "over")
_LEQ = ("inférieur ou égal à", "less than or equal to")
_GEQ = ("supérieur ou égal à", "greater than or equal to")
_NEQ, _APPROX = ("différent de", "not equal to"), ("environ égal à", "approximately equal to")
_IN, _TO = ("appartient à", "in"), ("tend vers", "tends to")
_IMPLIES, _INFINITY = ("donc", "implies"), ("l'infini", "infinity")
_PARTIAL, _PM = ("d rond", "partial"), ("plus ou moins", "plus or minus")
_AND_SO_ON = ("et ainsi de suite", "and so on")
# Ces signes séparent deux termes : une parenthèse autour doit alors s'entendre.
_OPERATORS = {
    "=": _EQUAL, "+": _PLUS, "-": _MINUS, "−": _MINUS, "/": _OVER,
    "<": ("inférieur à", "less than"), ">": ("supérieur à", "greater than"),
    "≤": _LEQ, "≥": _GEQ, "≠": _NEQ, "≈": _APPROX, "∈": _IN, "→": _TO, "±": _PM,
    r"\leq": _LEQ, r"\le": _LEQ, r"\geq": _GEQ, r"\ge": _GEQ, r"\neq": _NEQ, r"\ne": _NEQ,
    r"\approx": _APPROX, r"\simeq": _APPROX, r"\sim": ("suit", "follows"),
    r"\equiv": ("équivaut à", "is equivalent to"), 
    r"\propto": ("proportionnel à", "proportional to"),
    r"\in": _IN, r"\to": _TO, r"\rightarrow": _TO, r"\longrightarrow": _TO, r"\mapsto": _TO,
    r"\Rightarrow": _IMPLIES, r"\implies": _IMPLIES,
    r"\iff": ("équivaut à", "if and only if"), r"\Leftrightarrow": ("équivaut à", "if and only if"),
    r"\pm": _PM, r"\ll": ("très inférieur à", "much less than"),
    r"\gg": ("très supérieur à", "much greater than"),
}  # fmt: skip
_OTHERS = {
    "×": _TIMES, "·": _TIMES, "*": _TIMES, r"\times": _TIMES, r"\cdot": _TIMES,
    "∞": _INFINITY, r"\infty": _INFINITY, "∂": _PARTIAL, r"\partial": _PARTIAL,
    "∇": ("nabla", "nabla"), r"\nabla": ("nabla", "nabla"),
    "!": ("factorielle", "factorial"),
    "%": ("pour cent", "percent"), r"\%": ("pour cent", "percent"),
    "…": _AND_SO_ON, r"\ldots": _AND_SO_ON, r"\cdots": _AND_SO_ON, r"\dots": _AND_SO_ON,
    r"\mid": ("sachant", "given"), r"\forall": ("pour tout", "for all"),
    r"\exists": ("il existe", "there exists"), r"\circ": ("degrés", "degrees"),
    r"\ell": ("l", "l"), r"\cup": ("union", "union"), r"\cap": ("inter", "intersection"),
}  # fmt: skip
_FUNCTIONS = {
    r"\ln": ("logarithme de", "log of"), r"\log": ("logarithme de", "log of"),
    r"\exp": ("exponentielle de", "exponential of"), r"\det": ("déterminant de", "determinant of"),
    r"\sin": ("sinus de", "sine of"), r"\cos": ("cosinus de", "cosine of"),
    r"\tan": ("tangente de", "tangent of"), r"\Pr": ("probabilité de", "probability of"),
}  # fmt: skip
# Avec des bornes : « somme de i égale 1 à n, de », « limite quand x tend vers 0, de ».
_WITH_BOUNDS = {
    r"\sum": ("somme", "sum"), "∑": ("somme", "sum"), r"\prod": ("produit", "product"),
    r"\int": ("intégrale", "integral"), "∫": ("intégrale", "integral"),
    r"\lim": ("limite", "limit"), r"\max": ("maximum", "maximum"),
    r"\min": ("minimum", "minimum"), r"\sup": ("maximum", "supremum"),
    r"\inf": ("minimum", "infimum"),
}  # fmt: skip
_ACCENTS = {
    r"\dot": ("point", "dot"), r"\ddot": ("deux points", "double dot"),
    r"\hat": ("chapeau", "hat"), r"\widehat": ("chapeau", "hat"), r"\bar": ("barre", "bar"),
    r"\overline": ("barre", "bar"), r"\tilde": ("tilde", "tilde"),
    r"\widetilde": ("tilde", "tilde"), r"\vec": ("vecteur", "vector"),
}  # fmt: skip
_POWERS = {
    "2": ("au carré", "squared"),
    "3": ("au cube", "cubed"),
    "*": ("étoile", "star"),
    r"\ast": ("étoile", "star"),
    r"\star": ("étoile", "star"),
    "'": ("prime", "prime"),
    r"\prime": ("prime", "prime"),
    r"\circ": ("degrés", "degrees"),
    r"\top": ("transposée", "transposed"),
    "+": ("plus", "plus"),
    "-": ("moins", "minus"),
}
_LETTERS = {"y": ("i grec", "y"), "w": ("double v", "w")}
_PLAIN_TEXT = frozenset({r"\text", r"\textbf", r"\textit", r"\mathrm", r"\operatorname"})
_FRACTIONS = frozenset({r"\frac", r"\dfrac", r"\tfrac"})
_NO_PAUSE = frozenset(
    {"^", "_", ")", "]", "}", r"\}", r"\right", r"\mid", r"\cdot", r"\times", "×"}
)
_PAUSES = frozenset({",", ";", ":", "&", r"\\", r"\quad", r"\qquad"})


@dataclass(frozen=True)
class _Part:
    """Morceau déjà en mots.

    `is_name` : une parenthèse qui suit contient son argument, comme dans `f(x)`.
    `factors` : nombre de variables à la suite, comme dans `A_t L_t`.
    """

    words: str = ""
    has_operator: bool = False
    is_name: bool = False
    factors: int = 0


def spoken_formula(formula: str, language: str) -> str:
    """Dit une formule avec des mots, sans exiger qu'elle soit bien écrite.

    Args:
        formula: LaTeX, sans ses délimiteurs. Une commande inconnue est passée.
        language: « fr » ou « en ».
    """
    words = _Speaker(formula, language).sequence(None).words
    return re.sub(r"[\s,]*,[\s,]*", ", ", " ".join(words.split())).strip(", ")


class _Speaker:
    def __init__(self, formula: str, language: str) -> None:
        self._signs: list[str] = _SIGN_RE.findall(formula)
        self._position = 0
        self._index = 0 if language == "fr" else 1

    def sequence(self, closing: str | None) -> _Part:
        """Lit jusqu'à `closing`, ou jusqu'au bout."""
        words: list[str] = []
        has_operator = False
        factors = 0
        previous = _Part()
        while (sign := self._next()) is not None and sign != closing:
            part = self._part(sign, previous)
            has_operator = has_operator or part.has_operator
            factors += part.factors
            words.append(part.words)
            # Un signe de mise en page ne sépare pas `f` de `\left(x\right)`.
            previous = part if part.words else previous
        return _Part(" ".join(words), has_operator, factors=factors)

    def _peek(self) -> str | None:
        """Prochain signe, espaces passées."""
        while self._position < len(self._signs):
            if not self._signs[self._position].isspace():
                return self._signs[self._position]
            self._position += 1
        return None

    def _next(self) -> str | None:
        sign = self._peek()
        if sign is not None:
            self._position += 1
        return sign

    def _group(self) -> _Part:
        """Argument d'une commande : ce qui est entre accolades, ou un seul signe."""
        sign = self._next()
        if sign is None:
            return _Part()
        return self.sequence("}") if sign == "{" else self._part(sign, _Part())

    def _pause(self) -> str:
        """Virgule si une autre variable suit : « A de t, H de t »."""
        following = self._peek()
        ends_here = following is None or following in _OPERATORS or following in _NO_PAUSE
        return "" if ends_here else ","

    def _say(self, words: tuple[str, str]) -> str:
        return words[self._index]

    def _part(self, sign: str, previous: _Part) -> _Part:
        if sign in _OPERATORS:
            return _Part(self._say(_OPERATORS[sign]), has_operator=True)
        if sign in ("^", "_"):
            return self._script(sign, previous)
        if sign in _CLOSING:
            return self._bracket(sign, previous)
        if sign in _FRACTIONS:
            return self._fraction()
        if sign in _WITH_BOUNDS:
            return self._bounded(sign)
        if sign in _FUNCTIONS:
            return _Part(self._say(_FUNCTIONS[sign]))
        if sign in _ACCENTS:
            return _Part(f"{self._group().words} {self._say(_ACCENTS[sign])}", is_name=True)
        if sign in ("'", r"\prime"):
            return _Part("prime", is_name=previous.is_name)
        if sign in _OTHERS:
            return _Part(self._say(_OTHERS[sign]))
        if sign in (r"\sqrt", "√"):
            return self._root()
        if sign in _PLAIN_TEXT:
            return self._plain_text()
        if sign in (r"\begin", r"\end"):
            self._group()
            return _Part(",")
        if sign in _PAUSES:
            return _Part(",")
        return self._name(sign)

    def _name(self, sign: str) -> _Part:
        greek = _GREEK_SIGNS.get(sign.lower()) or sign.removeprefix("\\var").lstrip("\\").lower()
        if greek in _GREEK:
            return _Part(self._say(_GREEK[greek]), is_name=True, factors=1)
        if not sign.isalnum():
            # Mise en page (`\left`, `\,`, `\mathbb`) ou commande inconnue.
            return _Part()
        words = self._say(_LETTERS.get(sign.lower(), (sign, sign)))
        return _Part(words, is_name=sign.isalpha(), factors=1)

    def _script(self, sign: str, previous: _Part) -> _Part:
        is_group = self._peek() == "{"
        start = self._position + is_group
        content = self._group()
        if sign == "_":
            return _Part(content.words, is_name=previous.is_name)
        raw = "".join(self._signs[start : self._position - is_group]).strip()
        if raw in _POWERS:
            return _Part(self._say(_POWERS[raw]), is_name=previous.is_name)
        # La pause dit où finit l'exposant : « puissance un moins alpha, fois L ».
        end = "," if content.has_operator else self._pause()
        return _Part(f"{self._say(('puissance', 'to the power'))} {content.words} {end}")

    def _bracket(self, sign: str, previous: _Part) -> _Part:
        content = self.sequence(_CLOSING[sign])
        if sign == "{":
            return _Part(content.words, content.has_operator, is_name=not content.has_operator)
        if content.has_operator or (content.factors > 1 and self._peek() == "^"):
            opening = self._say(("ouvrez la parenthèse", "open bracket"))
            closing = self._say(("fermez la parenthèse", "close bracket"))
            return _Part(f", {opening}, {content.words}, {closing},")
        if not previous.is_name:
            return _Part(content.words)
        return _Part(f"{self._say(('de', 'of'))} {content.words} {self._pause()}")

    def _fraction(self) -> _Part:
        top, bottom = self._group(), self._group()
        over = self._say((", le tout sur", ", all over") if top.has_operator else _OVER)
        return _Part(f"{top.words} {over} {bottom.words} {',' if bottom.has_operator else ''}")

    def _root(self) -> _Part:
        order = ""
        if self._peek() == "[":
            self._next()
            of_order = self._say(("d'ordre", "of order"))
            order = f"{of_order} {self.sequence(']').words} "
        content = self._group()
        start = self._say(("racine", "square root" if not order else "root"))
        end = "," if content.has_operator else ""
        return _Part(f"{start} {order}{self._say(('de', 'of'))} {content.words} {end}")

    def _bounded(self, sign: str) -> _Part:
        bounds = {}
        while (script := self._peek()) in ("_", "^"):
            self._next()
            bounds[script] = self._group().words
        low, high = bounds.get("_"), bounds.get("^")
        name, of = self._say(_WITH_BOUNDS[sign]), self._say(("de", "of"))
        if low and high:
            start, to = self._say(("de", "from")), self._say(("à", "to"))
            return _Part(f"{name} {start} {low} {to} {high} , {of}")
        if low:
            link = self._say(("quand", "as")) if sign == r"\lim" else self._say(("sur", "over"))
            return _Part(f"{name} {link} {low} , {of}")
        return _Part(f"{name} {of}")

    def _plain_text(self) -> _Part:
        if self._peek() != "{":
            return _Part()
        self._next()
        start = self._position
        while self._next() not in ("}", None):
            pass
        return _Part("".join(self._signs[start : self._position]).removesuffix("}"), is_name=True)
