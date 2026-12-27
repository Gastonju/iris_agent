"""Reconnaît l'indice que suit un fonds d'après son nom, ou répond qu'il ne sait pas.

« MSCI World Small Cap » ou « S&P 500 ESG » ne contiennent pas la même chose que l'indice dont ils
portent le nom. Un fonds n'est donc reconnu que si tous les autres mots de son nom sont connus et
ne changent rien à ce qu'il contient : son émetteur, sa devise, sa sorte de part. Au premier mot
inconnu, la réponse est « je ne sais pas ».
"""

from __future__ import annotations

import re

from modules.portfolio.entities.fund_contents import FollowedIndex
from modules.portfolio.entities.security import SecurityKind

# Des noms sont coupés à trente lettres dans les listes officielles : « iShares MSCI World Health ».
# Sans « UCITS », « ETF » ou « Hedged » après l'indice, la fin d'un nom aussi long manque
# peut-être.
_CUT_NAME = 28
_FUND_WORD = re.compile(r"\b(?:ucits?|etf|hedged)\b", re.IGNORECASE)
_EMERGING = r"(?:em|emerging(?: markets?)?)"


def _same(name: str, contents: str) -> FollowedIndex:
    return FollowedIndex(name, contents)


def _close(name: str, contents: str) -> FollowedIndex:
    return FollowedIndex(name, contents, is_same=False)


# Dans l'ordre : le premier motif qui convient l'emporte, donc le plus précis d'abord. `None` pour
# un indice dont Iris ne connaît rien d'assez proche.
_INDEXES: tuple[tuple[str, FollowedIndex | None], ...] = (
    (r"msci world", _same("MSCI World", "msci-world")),
    (r"ftse developed world", _close("FTSE Developed", "msci-world")),
    (
        r"msci (?:acwi imi|all country world investable markets)",
        _close("MSCI ACWI IMI", "msci-acwi"),
    ),
    (r"msci (?:acwi|all country world)", _same("MSCI ACWI", "msci-acwi")),
    (r"ftse all[- ]world", _close("FTSE All-World", "msci-acwi")),
    (r"s&p ?500 equal[- ]weight", _same("S&P 500 Equal Weight", "sp-500-equal")),
    (r"s&p ?500", _same("S&P 500", "sp-500")),
    (r"msci usa", _close("MSCI USA", "sp-500")),
    (r"s&p (?:midcap )?400(?: u\.?s\.? mid cap)?", _same("S&P MidCap 400", "sp-400")),
    (r"s&p small ?cap 600", _same("S&P SmallCap 600", "sp-600")),
    (r"nasdaq ?-? ?100", _same("Nasdaq-100", "nasdaq-100")),
    (r"russell 2000(?: u\.?s\.? small cap)?", _same("Russell 2000", "russell-2000")),
    (rf"msci {_EMERGING} asia", _same("MSCI Emerging Markets Asia", "msci-em-asia")),
    (rf"msci {_EMERGING} imi", _same("MSCI Emerging Markets IMI", "msci-em-imi")),
    (rf"msci {_EMERGING}", _same("MSCI Emerging Markets", "msci-em")),
    (r"ftse emerging markets?", _close("FTSE Emerging", "msci-em")),
    (r"euro stoxx 50", _same("EURO STOXX 50", "euro-stoxx-50")),
    (r"euro stoxx", _close("EURO STOXX", "msci-emu")),
    (r"msci emu", _same("MSCI EMU", "msci-emu")),
    (r"stoxx europe 600", _close("STOXX Europe 600", "msci-europe-imi")),
    (r"msci europe imi", _same("MSCI Europe IMI", "msci-europe-imi")),
    (r"msci europe", _close("MSCI Europe", "msci-europe-imi")),
    (r"ftse developed europe", _close("FTSE Developed Europe", "msci-europe-imi")),
    (r"cac ?40", _close("CAC 40", "msci-france")),
    (r"msci france", _same("MSCI France", "msci-france")),
    (r"dax®?(?: germany)?", _same("DAX", "dax")),
    (r"msci germany", _same("MSCI Germany", "msci-germany")),
    (r"ibex ?35", _close("IBEX 35", "msci-spain")),
    (r"msci spain", _close("MSCI Spain", "msci-spain")),
    (r"ftse mib", _close("FTSE MIB", "msci-italy")),
    (r"msci italy", _close("MSCI Italy", "msci-italy")),
    (r"msci switzerland(?: 20/35)?", _close("MSCI Switzerland", "msci-switzerland")),
    (r"ftse 100", _close("FTSE 100", "msci-uk")),
    (r"msci (?:uk|united kingdom)", _same("MSCI United Kingdom", "msci-uk")),
    (r"msci japan imi", _close("MSCI Japan IMI", "msci-japan")),
    (r"msci japan", _same("MSCI Japan", "msci-japan")),
    (r"ftse japan", _close("FTSE Japan", "msci-japan")),
    (r"(?:japan |japon )?\(?topix\)?", _close("TOPIX", "msci-japan")),
    # Les actions de Shanghai et de Shenzhen seulement.
    (r"msci china a\b", None),
    (r"msci china", _same("MSCI China", "msci-china")),
    (r"csi ?300", _same("CSI 300", "csi-300")),
    (r"china large cap|ftse china 50", _same("FTSE China 50", "ftse-china-50")),
    (r"ftse china", _close("FTSE China", "msci-china")),
    (r"msci india", _same("MSCI India", "msci-india")),
    (r"ftse india", _close("FTSE India", "msci-india")),
    (r"msci korea(?: 20/35)?", _close("MSCI Korea", "msci-korea")),
    (r"ftse korea", _close("FTSE Korea", "msci-korea")),
    (r"msci taiwan(?: 20/35| capped)?", _close("MSCI Taiwan", "msci-taiwan")),
    (r"ftse taiwan", _close("FTSE Taiwan", "msci-taiwan")),
    (r"msci brazil", _close("MSCI Brazil", "msci-brazil")),
    (r"ftse brazil", _close("FTSE Brazil", "msci-brazil")),
    (r"msci canada", _close("MSCI Canada", "msci-canada")),
    (r"msci australia", _same("MSCI Australia", "msci-australia")),
    (
        r"msci pacific ex[- ]japan",
        _same("MSCI Pacific ex Japan", "msci-pacific-ex-japan"),
    ),
    # Seul celui d'iShares suit l'indice S&P Global Clean Energy.
    (
        r"^ishares global clean energy(?: transition)?",
        _same("S&P Global Clean Energy", "clean-energy"),
    ),
)
_PATTERNS = tuple(
    (re.compile(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])", re.IGNORECASE), followed)
    for pattern, followed in _INDEXES
)
# Nom de chaque indice dont Iris connaît le contenu exact, par code.
INDEX_NAMES = {
    followed.contents: followed.name
    for _, followed in _INDEXES
    if followed is not None and followed.is_same
}
# Tout ce qui, dans un nom, ne change rien à ce que contient le fonds.
_ISSUERS = (
    "accion|amundi|axa im|bbva|beta etf|blackrock|bnp paribas|bnpp|cm-am|csif|deka|dws|dz bank"
    "|easy|eqqq|fineco am|finanzen\\.net|franklin|global x|hsbc|invesco|ishares|jpm(?:organ)?"
    "|l&g|legal & general|lyxor|multi units (?:france|luxembourg)|ossiam|sparindex|spdr|ssga"
    "|state street|ubs|vanguard|x-?trackers|d-x|ss|harvest"
)
_SHARES = (
    "ucits?|etfs?|index|indice|solutions|core|prime|physical|swap|sf|dr|pea|monde|global|inde|blue"
    "|plc|sicav|icav|fund|irl|ie|lu|lux|de|class|cmn|shares?|units?|the|to|daily|monthly|unhedged"
    "|(?:pf)?hdg|hedge?d?|h?(?:usd|eur|euro|gbp|chf|jpy|sek|nok|dkk|pln|mxn|aud|cad|sgd)"
    "|acc(?:umulating|umulation)?|dist?|distributing|distribution|capitali[sz]ation|cap|nr|ii+"
    "|thesaurierend|aussch(?:ü|ue)ttend"
    # « 1C » est une sorte de part, « 2x » un effet de levier.
    "|[a-z]|\\d[a-wyz]|[a-z]-(?:acc|dis|dist)"
)
_HARMLESS = re.compile(rf"(?<![a-z0-9])(?:{_ISSUERS}|{_SHARES})(?![a-z0-9])", re.IGNORECASE)
_LETTERS = re.compile(r"\w")


def find_index(name: str, kind: SecurityKind) -> FollowedIndex | None:
    """Indice que suit un fonds, `None` si son nom ne le dit pas clairement.

    Args:
        name: Nom du titre.
        kind: Sa nature : seul un fonds suit un indice.
    """
    if kind is not SecurityKind.FUND:
        return None
    for pattern, followed in _PATTERNS:
        found = pattern.search(name)
        if found is None:
            continue
        before, after = name[: found.start()], name[found.end() :]
        if len(name) >= _CUT_NAME and not _FUND_WORD.search(after):
            return None
        left = _HARMLESS.sub(" ", f"{before} | {after}")
        return None if _LETTERS.search(left) else followed
    return None
