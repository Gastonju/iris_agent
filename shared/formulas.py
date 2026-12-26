"""Formules écrites en LaTeX dans une réponse de l'IA : consigne, repérage, coupure."""

from __future__ import annotations

import re

from shared.pdf_text.pdf_formulas import UNREADABLE_FORMULA

FORMULA_RULE = (
    "Sauf dans `quote`, écris toute formule, variable ou symbole en LaTeX entre deux signes $, et "
    "n'utilise jamais $ pour de l'argent : écris « dollars ». Ta réponse est du JSON : double "
    "chaque « \\ », par exemple $Y_t = \\\\alpha K_t$. Garde les formules exactes : mêmes lettres, "
    "mêmes parenthèses, mêmes notations, sans rien simplifier. "
    f"« {UNREADABLE_FORMULA} » remplace une formule qui n'a pas pu être lue : n'en donne aucune à "
    "sa place, dis avec des mots ce que le texte en explique. "
)

# Si l'IA oublie de doubler « \ » dans son JSON, `\frac` arrive en saut de page + `rac`.
# Un vrai retour à la ligne est courant : il n'est remplacé que devant la fin d'une commande.
_LOST_BACKSLASH = r"[\b\f\t\r](?=[a-zA-Z])|\n(?=(?:abla|e|eg|eq|exists|i|ot|otin|u)(?![a-zA-Z]))"
_LOST_BACKSLASH_RE = re.compile(_LOST_BACKSLASH)
_LOST_BACKSLASHES = {"\b": r"\b", "\f": r"\f", "\t": r"\t", "\r": r"\r", "\n": r"\n"}

# Devant les autres lettres, « \ » est interdit en JSON et disparaît : `\alpha` arrive en `alpha`.
_GREEK = dict(
    zip(
        "alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu "
        "xi pi rho varrho sigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi "
        "Pi Sigma Upsilon Phi Psi Omega".split(),
        "αβγδεεζηθθικλμνξπρρστυφφχψωΓΔΘΛΞΠΣΥΦΨΩ",
        strict=True,
    )
)
_FUNCTIONS = "ln log exp lim min max sup inf arg det dim ker sin cos tan sinh cosh Pr".split()
_SYMBOLS = [*_GREEK, *_FUNCTIONS] + (
    "partial nabla infty ell cdot cdots ldots leq geq neq approx simeq equiv "
    "propto pm mp mapsto implies iff Rightarrow Leftrightarrow Leftarrow leftarrow longrightarrow "
    "subset subseteq supset setminus emptyset exists langle lfloor lceil rfloor rceil perp "
    "parallel quad qquad"
).split()
_WITH_ARGUMENT = (
    "dot ddot hat widehat widetilde vec overline underline sqrt dfrac mathbb mathcal mathbf "
    "mathfrak mathscr mathit mathsf boldsymbol underbrace overbrace"
).split()
# Aussi des mots ou des indices ordinaires : `x_{sum}` n'est pas une somme.
_AMBIGUOUS = "in le ge ll gg sim mid cap cup circ star prime int iint oint sum prod".split()


def _any_of(names: list[str]) -> str:
    return "|".join(sorted(names, key=len, reverse=True))


_COMMAND_RE = re.compile(
    r"\\?(?P<words>(?:text|textbf|textit|mathrm|operatorname)\*?\{[^{}]*\})"
    r"|(?P<intact>\\(?:[a-zA-Z]+|.))"
    r"|(?<![a-zA-Z])(?P<accent>ddot|dot|hat|vec)(?P<letter>[a-zA-Z])(?![a-zA-Z])"
    # Une variable et plusieurs commandes peuvent se toucher : `Ksigmasqrt{T}`.
    r"|(?<![a-zA-Z])(?P<variable>[a-zA-Z]??)(?P<names>(?:"
    rf"{_any_of(_SYMBOLS)}|(?:{_any_of(_WITH_ARGUMENT)})(?=\s*[\[{{\\a-zA-Z])"
    r"|left(?=\s*[(\[{|.])|end(?=\{))+)(?![a-z])"
    rf"|(?<![a-zA-Z])(?P<ambiguous>{_any_of(_AMBIGUOUS)})(?=[\s_^\\])",
    re.DOTALL,
)
# Pour comparer avec le texte d'un document, où une formule n'a ni commande ni accolade.
_LATEX_RE = re.compile(
    rf"(?<![a-zA-Z]{{2}})\\?(?P<greek>{_any_of([*_GREEK])})(?![a-z])"
    r"|(?<![a-zA-Z])\\?(?:ddot|dot|hat|bar|tilde|vec|overline|dfrac|frac|sqrt|left|right|text|mathrm"
    r"|mathbb|mathcal|mathbf|operatorname)(?=\s*[\[{(|]|[a-zA-Z](?![a-zA-Z]))"
    r"|(?<![a-zA-Z])\\?(?:cdot|leq|geq|neq|infty|partial)(?![a-zA-Z])"
    rf"|\\(?!(?:{_any_of(_FUNCTIONS)})(?![a-zA-Z]))[a-zA-Z]+"
)
_NAME_RE = re.compile(_any_of([*_SYMBOLS, *_WITH_ARGUMENT, "left", "end"]))
# `\,` avant un « dx » arrive en virgule.
_INTEGRAL_COMMA_RE = re.compile(r"\s*(?<!\\),\s*(?=(?:d|\\mathrm\{d\})\s?[a-zA-Z](?![a-zA-Z]))")
_FRACTION_RE = re.compile(r"\\d?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}")
# Un seul signe entre parenthèses, hors d'une fonction : `(K)/(L)` devient `K/L`.
_LONE_SIGN_RE = re.compile(r"(?<![\w)])\((\w[₀-ₜᵢᵣᵤᵥⱼ]*)\)")
_INDEX_RE = re.compile(r"([_^])(?:\{([^{}]*)\}|(\w))")
_SMALL_SIGNS = {
    "_": str.maketrans("0123456789aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ"),
    "^": str.maketrans("0123456789nt", "⁰¹²³⁴⁵⁶⁷⁸⁹ⁿᵗ"),
}
_BARE_PERCENT_RE = re.compile(r"(?<!\\)%")

# Le second $ ne suit jamais une espace et ne précède jamais un chiffre : « 5 $ et 10 $ »
# reste de l'argent.
_FORMULA = r"\$\$([^$]+)\$\$|\$(?=%s)([^$]+)(?<=\S)\$(?!\d)|\\\((.+?)\\\)|\\\[(.+?)\\\]"
_FORMULA_RE = re.compile(_FORMULA % r"\S", re.DOTALL)
_DAMAGED_FORMULA_RE = re.compile(_FORMULA % rf"\S|{_LOST_BACKSLASH}", re.DOTALL)
# Notation oubliée hors des $ : `K_t^{α_2}`, `x^2`. Pas `nom_de_fichier`.
_BARE_RE = re.compile(
    r"(?<![\w\\])[A-Za-z\u0370-\u03ff]{1,2}(?:[_^](?:\{[^{}]*\}|[A-Za-z0-9\u0370-\u03ff]))+(?!\w)"
)
_MATH_SIGN_RE = re.compile(r"[\\_^=<>+≤≥≈∈]")
_WORDS_RE = re.compile(r"[^\W\d_]{3,}\s+[^\W\d_]{2,}")
_MAX_SYMBOL_CHARS = 3

_TOKEN_RE = re.compile(r"\\[a-zA-Z]+|\\.|\s+|.", re.DOTALL)
_OPENING = frozenset({"{", "(", "[", r"\left", r"\begin"})
_CLOSING = frozenset({"}", ")", "]", r"\right", r"\end"})
_RELATIONS = frozenset(
    "= < > ≤ ≥ ≈ ∈ → \\le \\leq \\ge \\geq \\ne \\neq \\approx \\sim \\simeq \\equiv \\propto \\in "
    "\\to \\mapsto \\implies \\Rightarrow \\iff \\Leftrightarrow".split()
)
_OPERATORS = frozenset({"+", "-", "−", r"\pm"})


def repair_formulas(text: str) -> str:
    """Remet les « \\ » perdus en route. À appeler avant de toucher aux espaces du texte."""

    def _repair(match: re.Match[str]) -> str:
        formula = _LOST_BACKSLASH_RE.sub(lambda lost: _LOST_BACKSLASHES[lost.group()], match[0])
        if r"\begin" in formula:
            # Fin de ligne d'un tableau : « \\ » est arrivé en « \ ».
            formula = re.sub(r"(?<!\\)\\(?=\s)", r"\\\\", formula)
        else:
            # Doublé une fois de trop.
            formula = re.sub(r"\\\\(?=[a-zA-Z])", r"\\", formula)
        return _restore_commands(formula)

    return _DAMAGED_FORMULA_RE.sub(_repair, text)


def without_latex(text: str) -> str:
    """Remplace les commandes par ce qu'on lit dans un document : `delta K` devient `δ K`."""
    text = _LOST_BACKSLASH_RE.sub(lambda lost: _LOST_BACKSLASHES[lost.group()], text)
    return _LATEX_RE.sub(lambda match: _GREEK.get(match["greek"], ""), text)


def hide_latex(text: str) -> str:
    """Comme `without_latex`, sans déplacer un seul caractère du texte."""
    return _LATEX_RE.sub(lambda match: _GREEK.get(match["greek"], "").ljust(len(match[0])), text)


def formula_spans(text: str) -> list[tuple[int, int]]:
    """Début et fin de chaque formule, délimiteurs compris."""
    return [
        match.span()
        for match in _FORMULA_RE.finditer(text)
        if _is_formula(next(group for group in match.groups() if group is not None).strip())
    ]


def split_formulas(text: str) -> list[tuple[str, bool]]:
    """Sépare texte et formules.

    Returns:
        Morceaux `(contenu, est_une_formule)`, dans l'ordre, sans les délimiteurs.
    """
    pieces: list[tuple[str, bool]] = []
    position = 0
    for match in _FORMULA_RE.finditer(text):
        formula = next(group for group in match.groups() if group is not None).strip()
        if not _is_formula(formula):
            continue
        pieces += _split_bare(text[position : match.start()])
        pieces.append((formula, True))
        position = match.end()
    return pieces + _split_bare(text[position:])


def without_formula_signs(text: str) -> str:
    """Écrit les formules en texte simple, là où elles ne peuvent pas être dessinées."""

    def _plain(formula: str) -> str:
        previous = ""
        while formula != previous:
            previous = formula
            formula = _FRACTION_RE.sub(r"(\1)/(\2)", formula)
        plain = _INDEX_RE.sub(_small_sign, without_latex(formula))
        plain = plain.replace("{", "").replace("}", "")
        return _LONE_SIGN_RE.sub(r"\1", plain)

    return "".join(
        _plain(content) if is_formula else content for content, is_formula in split_formulas(text)
    )


def _small_sign(match: re.Match[str]) -> str:
    """Indice ou puissance en petits caractères, laissé tel quel s'ils n'existent pas."""
    signs = _SMALL_SIGNS[match[1]]
    content = match[2] or match[3] or ""
    if all(ord(sign) in signs for sign in content):
        return content.translate(signs)
    return f"{match[1]}{content}"


def breakable_parts(formula: str) -> list[str]:
    """Coupe une longue formule avant ses signes =, <, + ou −, comme dans un livre.

    Jamais à l'intérieur d'une parenthèse, d'une fraction ou d'un exposant.
    """
    parts = [""]
    depth = 0
    previous = ""
    for token in _TOKEN_RE.findall(formula):
        if token.isspace():
            parts[-1] += token
            continue
        if token in _OPENING:
            depth += 1
        elif token in _CLOSING:
            depth -= 1
        # « = −r » : ce signe moins appartient au terme qui suit.
        is_operator = token in _OPERATORS and previous not in _RELATIONS | _OPERATORS
        can_break = depth == 0 and previous not in {"", "_", "^"}
        if can_break and (token in _RELATIONS or is_operator):
            # Le groupe vide garde l'espace normal autour du signe en début de morceau.
            parts.append("{}")
        parts[-1] += token
        previous = token
    return parts


def _restore_commands(formula: str) -> str:
    """Remet le « \\ » disparu devant les noms de commandes : `alpha`, `dot{K}`, `sum_i`."""

    def _restore(match: re.Match[str]) -> str:
        if match["intact"]:
            return match["intact"]
        if match["accent"]:
            return rf"\{match['accent']}{{{match['letter']}}}"
        names = _NAME_RE.sub(r"\\\g<0>", match["names"] or "")
        restored = (match["variable"] or "") + (
            names or rf"\{match['words'] or match['ambiguous']}"
        )
        # `\alpha K` : sans l'espace, les deux noms n'en feraient qu'un.
        is_glued = formula[match.end() : match.end() + 1].isalpha()
        return f"{restored} " if is_glued else restored

    restored = _BARE_PERCENT_RE.sub(r"\\%", _COMMAND_RE.sub(_restore, formula))
    if r"\int" in restored:
        restored = _INTEGRAL_COMMA_RE.sub(r" \\, ", restored)
    return restored.replace(r"\left{", r"\left\{").replace(r"\right}", r"\right\}")


def _is_formula(content: str) -> bool:
    if _WORDS_RE.search(re.sub(r"\\[a-zA-Z]+(?:\{[^{}]*\})?", "", content)):
        return False
    is_symbol = len(content) <= _MAX_SYMBOL_CHARS and any(c.isalpha() for c in content)
    return is_symbol or _MATH_SIGN_RE.search(content) is not None


def _split_bare(text: str) -> list[tuple[str, bool]]:
    pieces: list[tuple[str, bool]] = []
    position = 0
    for match in _BARE_RE.finditer(text):
        pieces += [
            (text[position : match.start()], False),
            (_restore_commands(match.group()), True),
        ]
        position = match.end()
    pieces.append((text[position:], False))
    return [piece for piece in pieces if piece[0]]
