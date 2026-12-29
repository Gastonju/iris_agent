"""Lit, dans les annonces d'une société, les ventes qu'elle prévoit pour le prochain trimestre.

Le bas de cette prévision devient le seuil sous lequel la société est jugée en échec : un chiffre
est lu juste, ou pas du tout. Seules sont donc comprises les tournures d'une liste courte, et
toujours pour un trimestre nommé dans l'annonce. Entre ce nom et le montant, un mot inconnu fait
taire. La taille est vérifiée en plus : une année ou un petit métier ne pèsent pas autant qu'un
trimestre.

Essai du 29 décembre 2026 sur 3 822 annonces : 218 sociétés ont une prévision lisible, toutes
relues avec leur texte. Restent hors de portée les prévisions d'un seul montant, qui n'ont pas de
bas, et les tableaux où chaque période a sa propre ligne de titre.

Limite connue : une ligne chiffrée ou longue, entre le titre et le montant, est sautée. Si elle
seule dit qu'il s'agit d'un métier, et que ce métier fait plus de la moitié des ventes, son chiffre
serait pris pour celui de la société. Aucune des annonces relues n'est dans ce cas.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.idea import Announcement, SalesForecast
from modules.portfolio.entities.statement import Statement, StatementHistory, StatementKind
from modules.portfolio.use_cases.calculate_metrics import year_before
from modules.portfolio.use_cases.derive_amounts import tags_of
from modules.portfolio.use_cases.find_obstacles import announced_since
from modules.portfolio.use_cases.fiscal_years import follows
from modules.portfolio.use_cases.prepare_statements import is_full_year

# Le « $ » d'une annonce ne dit pas duquel il s'agit : les comptes doivent être en dollars
# américains.
_CURRENCY = "USD"
_QUARTER_DAYS = 91
_QUARTERS_A_YEAR = 4
_SAME_DAY_MARGIN = 10

# « 278 à 288 millions », « 11 100 +/- 500 ».
_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_UNIT = r"billion|million|thousand|mm\b|[BMK]\b"
_SIGN = r"(?:US\s?)?\$\s?"
_RANGE = re.compile(
    rf"{_SIGN}(?P<low>{_NUMBER})\s?(?P<low_unit>{_UNIT})?\s?(?P<link>to|and|[-–—])\s?"
    rf"(?:{_SIGN})?(?P<high>{_NUMBER})(?:\s?(?P<high_unit>{_UNIT}))?"
    rf"|{_SIGN}(?P<middle>{_NUMBER})\s?(?P<unit>{_UNIT})?,?\s?"
    rf"(?:plus or minus|\+\s?/\s?[-–—]|±)\s?(?:{_SIGN})?"
    rf"(?P<margin>{_NUMBER})(?:\s?(?P<margin_unit>{_UNIT}|%|percent))?",
    re.I,
)
_THOUSAND, _MILLION, _BILLION = Decimal(1_000), Decimal(1_000_000), Decimal(1_000_000_000)
_SCALES = {
    "thousand": _THOUSAND,
    "k": _THOUSAND,
    "million": _MILLION,
    "mm": _MILLION,
    "m": _MILLION,
    "billion": _BILLION,
    "b": _BILLION,
}
# « (en millions, sauf par action) », écrit une fois au-dessus d'un tableau.
_TABLE_UNIT = re.compile(r"\bin (thousand|million|billion)s\b", re.I)

# Rien d'autre que ces mots entre « ventes » et le montant : le « C » de « C$ » en fait une autre
# monnaie.
_SUBJECT = re.compile(
    r"(?:\b(?:total|net|consolidated|worldwide|reported|gaap)\s+)*\b(?:revenues?|sales)\b"
    r"(?:\W{0,3}\b(?:to|be|is|are|will|expected|anticipated|projected|estimated"
    r"|increase to|decrease to|in|within an?|within the|the|an?|range|range from|between|of|for"
    r"|approximately|guidance|outlook|fiscal|ending)\b)*\W{0,4}$",
    re.I,
)
# Les seuls mots permis entre le nom du trimestre et le montant. Tout autre mot peut changer le sens
# du chiffre : un métier (« Cloud »), une ancienne prévision (« previous »), une prévision retirée
# (« no longer »), ou celle d'un autre (« analysts »).
_VERB = (
    # « Project revenue » est un métier, pas un verbe.
    r"(?:expect|anticipat|project(?=s|ed|ing)|forecast|estimat|guid|provid|initiat|introduc|issu"
    r"|reaffirm|announc)"
)
_IN_A_SENTENCE = (
    rf"{_VERB}(?:e?s?|ing|ance)|we|the|its|company(?:[’']s)?|management|for|in|to|that|is|are|now"
    r"|currently|revenues?|sales|report|generate|outlook|fiscal|ending"
)
_IN_A_TITLE = (
    rf"{_IN_A_SENTENCE}|our|of|and|full|year|fy|quarterly|business outlook|current|results"
    r"|expectations|summary|(?:the|as) follow(?:ing|s)|achieve|both|financial|(?:non-|u\.s\. )?gaap"
    r"|reconciling items|metric|range|(?:dollars )?in millions|diluted|net|earnings|income|eps"
    r"|(?:except )?per (?:common )?share(?: amounts| data)?|\d"
)
_SENTENCE, _TITLE = (
    re.compile(rf"(?:\W*\b(?:{words})\d*\b)*\W*", re.I) for words in (_IN_A_SENTENCE, _IN_A_TITLE)
)
# Le nom de la société, devant son verbe : « Astera Labs estimates ». « Analysts expect » n'en est
# pas un, « Consensus estimates » non plus.
_COMPANY = re.compile(
    r"(?:\b(?!Street\b|Consensus\b)(?=\w{0,30}[A-Z])[\w&.’'-]{1,30}\s+){1,4}"
    rf"(?=(?:(?:currently|now|management|is)\s+)*{_VERB}(?:e?s|ing)\b)"
)
# « D'après les conditions actuelles du marché, … » : la raison ne change pas le chiffre.
_BASED_ON = re.compile(r"\bbased on [^,:]*[,:]", re.I)
# Ce qui peut suivre le montant : une ponctuation, une autre case du tableau, une période, « et »,
# « avec » ou une comparaison. « Par an » ou « sur deux trimestres » en changeraient le sens.
_AFTER = re.compile(
    r"\s*(?:$|[\n.;:|–—-]|,(?!\s*(?:which\s+)?(?:exclud|(?:before|from|net|not)\b))|[$\d]"
    r"|(?:and(?!\s*\$)|with|compared|in|for|during)\b)",
    re.I,
)
# Le début de la case d'à côté, dans un tableau. « 6 % à 7 % » n'est pas un autre montant.
_BESIDE = re.compile(r"\s*(?:to\b|[-–—]?\s*(?=(?:US\s?)?\$)|(?=\d[\d,.]*(?!\s?%|[\d,.])))", re.I)

_ORDINALS = ("first", "second", "third", "fourth")
_MONTHS = tuple(
    "january february march april may june july august september october november december".split()
)
# Un trimestre nommé, « T4 2026 » ou « trimestre clos le 31 décembre » ; une comparaison, qui ne
# nomme rien ; ou toute autre période.
_PERIOD = re.compile(
    r"(?:\bfiscal\s+(?:year\s+)?)?(?:\b(?P<year_before>20\d\d|FY\s?['’]?\d\d)\s+)?(?:\bfiscal\s+)?"
    rf"(?:\b(?P<ordinal>{'|'.join(_ORDINALS)})[\s-]+(?:fiscal\s+)?quarter\b"
    r"|\bF?Q(?P<rank>[1-4])|\b(?P<rank_before>[1-4])Q)"
    r"(?:(?:[\s,-]{0,3}\b(?:of|in|for|the|our|its|fiscal|calendar|year|FY)\b)*[\s,-]{0,3}"
    r"(?P<year>20\d\d|(?:FY\s?['’]?|['’]|(?<=\dQ))\d\d(?!\d)))?"
    r"|(?P<ending>\b(?:quarter|three[\s-]months?)\s+end(?:ing|ed)\s+)?"
    rf"\b(?P<month>{'|'.join(_MONTHS)})\s+(?P<day>\d{{1,2}})\b(?:,?\s+(?P<date_year>20\d\d))?"
    r"|(?P<comparison>\byear[\s-]+(?:over|on)[\s-]+year\b|\b(?:prior|last|previous)[\s-]+year\b"
    r"|\byear[\s-]+ago\b)"
    r"|\b(?:20\d\d|FY\s?['’]?\d\d|years?|annual\w*|months|half|H[12]|[12]H)\b",
    re.I,
)
# « … de 12 à 14 millions pour le quatrième trimestre ».
_FOR = re.compile(r"[ ,]{0,2}(?:in|for|during)\s+(?:(?:the|our|its)\s+)?", re.I)
# « Ancienne prévision : », au-dessus du titre qui nomme le trimestre.
_FORECAST = r"(?:guidance|outlook|forecasts?|expectations?|estimates?)\b"
_OLD = re.compile(rf"\b(?:prior|previous|former|old|original|initial) {_FORECAST}", re.I)
# « Prévisions du troisième trimestre », rappelées une fois ce trimestre publié.
_ANY_FORECAST = re.compile(rf"\b{_FORECAST}", re.I)
_RESULTS = re.compile(r"\bresults\b", re.I)
_PRELIMINARY = re.compile(r"\bpreliminary\b", re.I)
_SENTENCE_END = re.compile(r"[;\n]|\.(?=\s+\W?[A-Z])")
# « Abonnements : 653 à 659 millions », une autre ligne du tableau.
_FIGURES = re.compile(r"[$%]")
_LONGEST_SENTENCE = 400
_LONGEST_TITLE = 60
# Une phrase coupée par un retour à la ligne.
_CUT_LINE = re.compile(r"(?<=[a-z,])\n(?=[$a-z])")

# D'un trimestre au suivant, ou d'une année à l'autre, les ventes bougent rarement plus. Le
# 29 décembre 2026, aucune prévision annuelle relevée ne valait moins de trois fois le dernier
# trimestre.
_LEAST, _MOST = Decimal("0.6"), Decimal("1.6")
_MOST_OF_TWELVE_MONTHS = Decimal("0.6")

_Amounts = tuple[Decimal, Decimal]


@dataclass(frozen=True)
class _Quarter:
    """De quoi reconnaître un trimestre dans un texte.

    Attributes:
        end: Son dernier jour, à quelques jours près.
        rank: Son rang dans l'exercice, de 1 à 4, `None` si aucun exercice n'est connu.
        years: Ce que la société peut appeler l'année de cet exercice, sur deux chiffres.
    """

    end: date
    rank: int | None
    years: frozenset[int]


@dataclass(frozen=True)
class _Awaited:
    """Le trimestre attendu, et des ventes auxquelles comparer sa prévision.

    Attributes:
        quarter: Ce trimestre.
        last: Le dernier publié.
        just_before: Ventes du dernier publié.
        year_ago: Ventes du même trimestre, un an plus tôt.
        twelve_months: Ventes des douze derniers mois, `None` si un trimestre manque.
    """

    quarter: _Quarter
    last: _Quarter
    just_before: Decimal
    year_ago: Decimal
    twelve_months: Decimal | None


def read_sales_forecast(
    announcements: Iterable[Announcement], history: StatementHistory
) -> SalesForecast | None:
    """Ventes prévues pour le trimestre qui suit le dernier publié : lues juste, ou pas du tout.

    Args:
        announcements: Ses annonces de résultats, dans n'importe quel ordre.
        history: Ses comptes. Elle a au moins un trimestre.
    """
    awaited = _next_quarter(history)
    if awaited is None:
        return None
    found: dict[date, set[_Amounts]] = {}
    for said in announced_since(history.quarters[0], announcements):
        found.setdefault(said.day, set()).update(_forecasts(said, awaited))
    # Deux réponses différentes : ce sont peut-être celles de deux métiers. Et une annonce plus
    # récente qui ne redonne pas la prévision l'a peut-être changée, ou retirée.
    every = set[_Amounts]().union(*found.values())
    if len(every) != 1 or not found[max(found)]:
        return None
    amounts = every.pop()
    if not _has_the_size(amounts, awaited):
        return None
    low, high = amounts
    return SalesForecast(float(low), float(high), float(awaited.year_ago))


def _next_quarter(history: StatementHistory) -> _Awaited | None:
    latest = history.quarters[0]
    if latest.kind is not StatementKind.QUARTER or latest.currency != _CURRENCY:
        return None
    sales, year_ago = _sales(latest), _sales_a_year_before(history)
    if sales is None or year_ago is None or min(sales, year_ago) <= 0:
        return None
    following, last = (
        _quarter_ending(end, history.years)
        for end in (latest.end + timedelta(_QUARTER_DAYS), latest.end)
    )
    whole = next((year for year in history.trailing_years if year.end == latest.end), None)
    return _Awaited(following, last, sales, year_ago, _sales(whole) if whole else None)


def _sales(statement: Statement) -> Decimal | None:
    amount = statement.amounts.get(Figure.REVENUE)
    return amount.value if amount else None


def _quarter_ending(end: date, years: Sequence[Statement]) -> _Quarter:
    if not years or not is_full_year(years[0]):
        return _Quarter(end, None, frozenset())
    since = round((end - years[0].end).days / _QUARTER_DAYS)
    rank = (since - 1) % _QUARTERS_A_YEAR + 1
    # L'exercice de février 2026 à janvier 2027 est « 2026 » pour les uns, « 2027 » pour les autres.
    closing = end + timedelta((_QUARTERS_A_YEAR - rank) * _QUARTER_DAYS)
    opening = closing - timedelta(_QUARTERS_A_YEAR * _QUARTER_DAYS)
    margin = timedelta(_SAME_DAY_MARGIN)
    names = {(opening + margin).year % 100, (closing - margin).year % 100}
    return _Quarter(end, rank, frozenset(names))


def _sales_a_year_before(history: StatementHistory) -> Decimal | None:
    """Ventes du trimestre attendu, un an plus tôt : jamais celles d'un trimestre voisin."""
    latest = history.quarters[0]
    before = year_before(latest, history.quarters)
    if before is None:
        return None
    same = next((q for q in history.quarters if follows(before.end, q.start)), None)
    if same is not None and Figure.REVENUE in same.rejected:
        return None
    if same is None or _sales(same) is None:
        return _rest_of_the_year(before, history.years, latest)
    return _sales(same) if _same_tag(same, latest) else None


def _rest_of_the_year(
    third: Statement, years: Iterable[Statement], latest: Statement
) -> Decimal | None:
    """Ventes d'un quatrième trimestre que la société n'a données que dans son exercice entier."""
    second = third.opening
    first = second.opening if second else None
    if second is None or first is None:
        return None
    # Le même premier jour : ces trois trimestres sont bien les siens.
    year = next(
        (y for y in years if is_full_year(y) and abs((y.start - first.start).days) <= 1), None
    )
    if year is None or not _same_tag(year, first, second, third, latest):
        return None
    whole, *parts = (_sales(statement) or Decimal(0) for statement in (year, first, second, third))
    return whole - sum(parts)


def _same_tag(*statements: Statement) -> bool:
    """Vrai si tous donnent leurs ventes, et sous la même étiquette comptable."""
    amounts = [statement.amounts.get(Figure.REVENUE) for statement in statements]
    return None not in amounts and len({tags_of(amount) for amount in amounts if amount}) == 1


def _forecasts(said: Announcement, awaited: _Awaited) -> Iterator[_Amounts]:
    """Fourchettes de ventes de l'annonce qui portent sur le trimestre attendu."""
    text = _CUT_LINE.sub(" ", said.text)
    for found in _RANGE.finditer(text):
        start, end = found.span()
        before = _SENTENCE_END.split(text[max(0, start - _LONGEST_SENTENCE) : start])[-1]
        if not (_AFTER.match(text, end) and _is_about_sales(before, found["link"])):
            continue
        amounts = _read_amounts(found, text)
        if amounts is None or not _stands_alone(amounts, text, end):
            continue
        is_named = _is_named(before, text, end, awaited)
        if is_named is None:
            is_named = _is_under_its_title(text[: start - len(before)], awaited)
        if is_named is None:
            is_named = _is_told_by_its_size(amounts, said, awaited)
        if is_named:
            yield amounts


def _is_about_sales(before: str, link: str | None) -> bool:
    """Vrai si la phrase mène tout droit des ventes entières de la société au montant."""
    plain = _PERIOD.sub(" ", before)
    subject = _SUBJECT.search(plain)
    if subject is None:
        return False
    # « 55 et 75 millions en 2026 et 2025 » n'est pas une fourchette.
    if link and link.lower() == "and" and not re.search("between|range", subject[0], re.I):
        return False
    return _is_plain(plain[: subject.start()], _SENTENCE)


def _is_plain(said: str, allowed: re.Pattern[str]) -> bool:
    """Vrai si rien, dans ces mots, ne peut changer le sens du montant qui suit."""
    for harmless in (_PERIOD, _BASED_ON, _COMPANY):
        said = harmless.sub(" ", said)
    return allowed.fullmatch(said) is not None


def _read_amounts(found: re.Match[str], text: str) -> _Amounts | None:
    """Bas et haut d'une fourchette, `None` si son unité n'est pas écrite."""
    above = _TABLE_UNIT.findall(text, 0, found.start())
    of_the_table = above[-1] if above else None
    if found["low"]:
        # « De 1,1 à 1,2 milliard » : l'unité du second montant vaut aussi pour le premier.
        unit = found["high_unit"] or (None if found["low_unit"] else of_the_table)
        if unit is None:
            return None
        low = _amount(found["low"], found["low_unit"] or unit)
        high = _amount(found["high"], unit)
    else:
        unit = found["unit"] or of_the_table
        if unit is None:
            return None
        middle, margin_unit = _amount(found["middle"], unit), found["margin_unit"]
        if margin_unit in ("%", "percent"):
            margin = middle * _amount(found["margin"]) / 100
        else:
            margin = _amount(found["margin"], margin_unit or unit)
        low, high = middle - margin, middle + margin
    return (low, high) if 0 < low < high else None


def _amount(number: str, unit: str | None = None) -> Decimal:
    return Decimal(number.replace(",", "")) * (_SCALES[unit.lower()] if unit else 1)


def _stands_alone(amounts: _Amounts, text: str, end: int) -> bool:
    """Faux si un autre montant suit dans le tableau, et que rien ne dit lequel est le bon.

    La même fourchette répétée ne gêne pas, ni celle de l'année entière.
    """
    beside = _BESIDE.match(text, end)
    if beside is None:
        return True
    other = _RANGE.match(text, beside.end())
    there = _read_amounts(other, text) if other else None
    return there is not None and (there == amounts or there[0] > 2 * amounts[1])


def _is_named(before: str, text: str, end: int, awaited: _Awaited) -> bool | None:
    """La phrase nomme-t-elle le trimestre attendu ? `None` si elle ne nomme aucune période."""
    follow = _FOR.match(text, end)
    if follow:
        # « … pour notre branche Data Center » : ce ne sont pas les ventes entières.
        period = _PERIOD.match(text, follow.end())
        return period is not None and bool(_names(period, awaited.quarter))
    named = _periods(before, awaited.quarter)
    return named[-1] if named else None


def _is_under_its_title(above: str, awaited: _Awaited) -> bool | None:
    """Le titre au-dessus nomme-t-il le trimestre attendu ? `None` si aucun ne nomme de période."""
    *lines, beginning = above.split("\n")
    titles = iter((beginning, *filter(_is_title, reversed(lines))))
    for said in titles:
        is_plain, of_the_last = _is_plain(said, _TITLE), _periods(said, awaited.last)
        if not all(of_the_last):
            # « Prévisions du quatrième trimestre et de l'année » : la taille départage.
            is_awaited = any(_periods(said, awaited.quarter))
            return is_plain and is_awaited and not _OLD.search(next(titles, ""))
        if of_the_last and _ANY_FORECAST.search(said) and not _RESULTS.search(said):
            return False
        # Le titre des résultats publiés ne dit rien de la prévision qui suit.
        if not (is_plain or of_the_last or _FIGURES.search(said)):
            return False
    return None


def _is_title(line: str) -> bool:
    """Vrai si cette ligne peut changer le sens de celles d'en dessous."""
    return line.rstrip().endswith(":") or len(line) <= _LONGEST_TITLE or "exclud" in line.lower()


def _is_told_by_its_size(amounts: _Amounts, said: Announcement, awaited: _Awaited) -> bool:
    """Sans période au-dessus du montant, il faut sa taille, et le trimestre cité ailleurs.

    Une annonce sortie après la fin du trimestre attendu donne ses résultats, et prévoit le suivant.
    Une annonce de résultats provisoires chiffre le trimestre déjà fini.
    """
    if said.day > awaited.quarter.end or _PRELIMINARY.search(said.text):
        return False
    if awaited.twelve_months is None or not any(_periods(said.text, awaited.quarter)):
        return False
    is_part_of_a_year = amounts[1] <= _MOST_OF_TWELVE_MONTHS * awaited.twelve_months
    return is_part_of_a_year and _is_near(amounts, awaited.just_before)


def _has_the_size(amounts: _Amounts, awaited: _Awaited) -> bool:
    # À Noël, un magasin vend bien plus qu'à l'automne, mais comme l'an dernier à Noël.
    return _is_near(amounts, awaited.just_before) or _is_near(amounts, awaited.year_ago)


def _is_near(amounts: _Amounts, sales: Decimal) -> bool:
    return _LEAST * sales <= amounts[0] and amounts[1] <= _MOST * sales


def _periods(text: str, quarter: _Quarter) -> list[bool]:
    """Pour chaque période nommée, dans l'ordre : est-ce ce trimestre ?"""
    found = (_names(period, quarter) for period in _PERIOD.finditer(text))
    return [is_it for is_it in found if is_it is not None]


def _names(period: re.Match[str], quarter: _Quarter) -> bool | None:
    """Cette période est-elle ce trimestre ? `None` si c'est une comparaison ou une simple date."""
    if period["comparison"] or (period["month"] and not period["ending"]):
        return None
    if period["month"]:
        return _ends_with(period, quarter.end)
    rank = period["rank"] or period["rank_before"]
    if period["ordinal"]:
        rank = _ORDINALS.index(period["ordinal"].lower()) + 1
    year = period["year"] or period["year_before"]
    is_its_year = year is None or int(year[-2:]) in quarter.years
    return rank is not None and int(rank) == quarter.rank and is_its_year


def _ends_with(period: re.Match[str], end: date) -> bool:
    month = _MONTHS.index(period["month"].lower()) + 1
    try:
        day = date(int(period["date_year"] or end.year), month, int(period["day"]))
    except ValueError:
        return False
    return abs((day - end).days) <= _SAME_DAY_MARGIN
