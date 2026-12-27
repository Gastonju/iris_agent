"""Dit de quelle monnaie et de quel endroit dépend un titre, d'après son code et son nom.

Le contenu des fonds n'est connu que pour les grands indices (voir `look_inside`). Pour les autres,
leur nom suit celui de leur indice, et suffit souvent ; sinon, la réponse est « inconnu », jamais
une supposition. Deux pièges sont évités : la devise écrite à la fin d'un nom (« USD Acc ») est
celle des parts, pas celle de ce qu'il contient ;
et beaucoup de sociétés sont enregistrées aux îles Caïmans ou en Irlande sans y avoir d'activité.
"""

from __future__ import annotations

import re

from modules.portfolio.entities.holding import Exposure, Place
from modules.portfolio.entities.security import SecurityKind

_EURO_AREA = "AT BE CY DE EE ES FI FR GR HR IT LT LV MC MT NL PT SI SK".split()
# Pays d'enregistrement qui disent quelque chose. Les autres sont trop rares, ou accueillent surtout
# des sociétés d'ailleurs (Caïmans, Bermudes, Irlande, Luxembourg, Jersey…).
_COUNTRIES: dict[str, tuple[str, Place]] = {
    **dict.fromkeys(_EURO_AREA, ("EUR", Place.EURO_AREA)),
    "US": ("USD", Place.UNITED_STATES),
    "GB": ("GBP", Place.EUROPE),
    "CH": ("CHF", Place.EUROPE),
    "SE": ("SEK", Place.EUROPE),
    "NO": ("NOK", Place.EUROPE),
    "DK": ("DKK", Place.EUROPE),
    "PL": ("PLN", Place.EUROPE),
    "CZ": ("CZK", Place.EUROPE),
    "HU": ("HUF", Place.EUROPE),
    "RO": ("RON", Place.EUROPE),
    "IS": ("ISK", Place.EUROPE),
    "JP": ("JPY", Place.ASIA),
    "CN": ("CNY", Place.ASIA),
    "HK": ("HKD", Place.ASIA),
    "SG": ("SGD", Place.ASIA),
    "KR": ("KRW", Place.ASIA),
    "TW": ("TWD", Place.ASIA),
    "IN": ("INR", Place.ASIA),
    "ID": ("IDR", Place.ASIA),
    "MY": ("MYR", Place.ASIA),
    "PH": ("PHP", Place.ASIA),
    "TH": ("THB", Place.ASIA),
    "CA": ("CAD", Place.ELSEWHERE),
    "AU": ("AUD", Place.ELSEWHERE),
    "NZ": ("NZD", Place.ELSEWHERE),
    "BR": ("BRL", Place.ELSEWHERE),
    "MX": ("MXN", Place.ELSEWHERE),
    "ZA": ("ZAR", Place.ELSEWHERE),
    "TR": ("TRY", Place.ELSEWHERE),
}


def _words(pattern: str) -> re.Pattern[str]:
    """Des mots entiers, en majuscules ou non."""
    return re.compile(rf"(?<![A-Z])(?:{pattern})(?![A-Z])", re.IGNORECASE)


# Ce qui, dans un nom de fonds, parle de son émetteur ou de ce qu'il ne contient pas.
_NOISE = re.compile(
    r"^.*?\bplc\b\s*[-–—]\s*|\bmulti units (?:france|luxembourg)\b|\bglobal x\b"
    r"|\bex[- ]+\w+",
    re.IGNORECASE,
)
# Des assurances contre autre chose que les monnaies.
_OTHER_HEDGE = re.compile(
    r"\b(?:interest rate|tail|inflation|beta)[- ]+(?:hedged?|hdg)\b|\bhedged equity\b",
    re.IGNORECASE,
)
# Le fonds annule les mouvements des monnaies : « EUR Hedged », « hedged to USD », « hEUR »,
# « EUR (H) », « [H EUR] », « MXN Acc (H) ». Mais pas « China A-H », ni « Janus H High Yield ».
_CODE = "EUR|USD|GBP|CHF|JPY|CAD|AUD|MXN|SEK|NOK|DKK|PLN|SGD|EURO|€"
_HEDGED = re.compile(
    rf"(?<![A-Z])(?:hedge?d?|(?:pf)?hdg|hed|(?:{_CODE})[ -]?H|(?<!-)h ?(?:{_CODE}))(?![A-Z])"
    r"|\(H\)",
    re.IGNORECASE,
)
_HEDGED_TO = re.compile(
    rf"(?<![A-Z])({_CODE})(?: (?:acc|dis|dist))?[ -]*(?:hed|hdg|\(H\)|H(?![A-Z]))"
    rf"|(?:hedged?|hdg)[ -]*(?:to )?({_CODE})|(?<![A-Z-])h ?({_CODE})(?![A-Z])",
    re.IGNORECASE,
)
_SPELLINGS = {"EURO": "EUR", "€": "EUR"}

_DEBT = (
    "bonds?|corp(?:orate)?|treasury|treasuries|govt?|government|high yield|tips|aggregate"
    "|overnight|floating rate|ultra-?short"
)
# Dans l'ordre : le premier motif qui convient l'emporte.
_FUNDS: tuple[tuple[re.Pattern[str], str | None, Place], ...] = (
    # Des mines de cuivre sont des sociétés, dans plusieurs pays.
    (_words("miners?|mining|producers?"), None, Place.UNKNOWN),
    (
        _words(
            "gold|silver|platinum|palladium|copper|crude|brent|wti|natural gas|commodity"
            "|commodities|aluminium|nickel|wheat|corn|industrial metals"
        ),
        None,
        Place.RAW_MATERIALS,
    ),
    (
        _words("em|em(?:erging)? (?:markets?|mkts?)|emerg(?:ing)?|frontier|latin america|lat am"),
        None,
        Place.EMERGING,
    ),
    (_words("world|acwi|all[- ]country|all[- ]world|global|international"), None, Place.WORLD),
    (
        _words(
            f"emu|euro ?zone|euro area|euro i?stoxx|(?:euro?|€) (?:{_DEBT})"
            "|dax|mdax|tecdax|germany|cac ?40|france|italy|ftse mib|btp|spain|ibex|netherlands|aex"
            "|belgium|bel ?20|austria|atx|portugal|finland|greece"
        ),
        "EUR",
        Place.EURO_AREA,
    ),
    (
        _words(f"uk|united kingdom|ftse (?:100|250|all-share)|gilts?|(?:gbp|£) (?:{_DEBT})"),
        "GBP",
        Place.EUROPE,
    ),
    (_words("switzerland|swiss|smi|smim|sli"), "CHF", Place.EUROPE),
    (_words("sweden|omx stockholm(?: 30)?"), "SEK", Place.EUROPE),
    (_words("norway|obx"), "NOK", Place.EUROPE),
    (_words("poland|wig ?20"), "PLN", Place.EUROPE),
    (_words("europe|european|nordic|stoxx"), None, Place.EUROPE),
    (_words("japan|topix|nikkei(?: 225)?"), "JPY", Place.ASIA),
    (_words("csi ?300|china a|china a[- ]shares?|china cny"), "CNY", Place.ASIA),
    (_words("india|nifty(?: 50)?"), "INR", Place.ASIA),
    (_words("korea"), "KRW", Place.ASIA),
    (_words("hong kong|hang seng(?: tech)?"), "HKD", Place.ASIA),
    (_words("singapore"), "SGD", Place.ASIA),
    (_words("asia|pacific|far east|china|taiwan|indonesia|vietnam"), None, Place.ASIA),
    (_words("canada"), "CAD", Place.ELSEWHERE),
    (_words("australia"), "AUD", Place.ELSEWHERE),
    (_words("brazil"), "BRL", Place.ELSEWHERE),
    (_words("mexico"), "MXN", Place.ELSEWHERE),
    (_words("south africa"), "ZAR", Place.ELSEWHERE),
    (
        _words(
            r"usa?|u\.s\.|united states|american?|s&p ?500|nasdaq[- ]*100|russell [12]000"
            rf"|dow jones industrial(?: average)?|(?:usd|\$) (?:{_DEBT})"
        ),
        "USD",
        Place.UNITED_STATES,
    ),
)
_IS_DEBT = _words(_DEBT)
_IN_DOLLARS = _words(r"usd|\$|u\.?s\.?")


def find_exposure(isin: str, name: str, kind: SecurityKind) -> Exposure:
    """De quoi dépend la valeur d'un titre.

    Args:
        isin: Son code : ses deux premières lettres sont le pays où il est enregistré.
        name: Son nom.
        kind: Sa nature.
    """
    if kind is SecurityKind.FUND:
        return _of_fund(name)
    if kind is SecurityKind.RECEIPT or isin[:2] not in _COUNTRIES:
        return Exposure(Place.UNKNOWN)
    currency, place = _COUNTRIES[isin[:2]]
    return Exposure(place, currency)


def find_place(country: str) -> Place:
    """Endroit où ranger une société d'un fonds.

    Args:
        country: Son pays, en deux lettres, vide s'il est inconnu.
    """
    if not country:
        return Place.UNKNOWN
    return _COUNTRIES[country][1] if country in _COUNTRIES else Place.ELSEWHERE


def _of_fund(name: str) -> Exposure:
    name = _OTHER_HEDGE.sub(" ", _NOISE.sub(" ", name))
    # La devise écrite après « UCITS » est celle des parts.
    contents = re.split(r"\bUCITS\b", name, maxsplit=1, flags=re.IGNORECASE)[0]
    currency, place = _found_in(contents)
    if place is Place.UNKNOWN:
        currency, place = _found_in(name)
    if _HEDGED.search(name):
        return Exposure(place, _hedged_to(name), is_hedged=True)
    # Des États émergents empruntent en dollars : le nom du fonds le dit.
    if currency is None and _IS_DEBT.search(contents) and _IN_DOLLARS.search(contents):
        currency = "USD"
    return Exposure(place, currency)


def _found_in(name: str) -> tuple[str | None, Place]:
    for words, currency, place in _FUNDS:
        if words.search(name):
            return currency, place
    return None, Place.UNKNOWN


def _hedged_to(name: str) -> str | None:
    found = _HEDGED_TO.search(name)
    if found is None:
        return None
    code = next(group for group in found.groups() if group).upper()
    return _SPELLINGS.get(code, code)
