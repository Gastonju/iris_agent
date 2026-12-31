"""Numéros, adresses et liens : ce qui n'en part pas vers l'IA, ce qu'on garde de sa réponse."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence

from shared.actions import MAX_SHORT_CHARS, Action
from shared.clean_text import clean_line
from shared.phone_number import is_international, tidy_phone, with_plain_digits

# ─── Un numéro, cherché dans la copie que donne `_seen` ───────────────────────
# Ce qui sépare deux de ses chiffres. Après une virgule et une espace, c'en est un autre.
_SIGN = r"(?:[ ./:\n-]|,(?!\s))"
_SIGNS = rf"{_SIGN}{{0,4}}"
# Les mêmes, sans changer de ligne.
_ON_LINE = r"(?:[ ./:-]|,(?!\s)){0,4}"
# « + 33 6 » est un numéro. Devant un autre, « + » et une espace veulent dire « et ».
_PLUS = r"(?:\+ ?(?=33)|\+)?"
# Français, chiffres deux par deux : le seul dont on sait où il finit.
_FRENCH = rf"(?:(?:\+ ?|00)33{_SIGNS}(?:0{_SIGNS})?[1-9]|0[1-9])(?:{_SIGNS}[0-9]{{2}}){{4}}"
_FRENCH_PHONE = re.compile(_FRENCH)
# Même contre un autre nombre : « code 4512 06 12 34 56 78 ».
_FRENCH_ALONE = re.compile(rf"(?<![0-9]){_FRENCH}(?![0-9])")
_PHONE = re.compile(
    # Autre chose commence après une fin de ligne, après deux signes, ou avec un autre numéro.
    rf"{_FRENCH}(?=\n|{_SIGN}{{2}}|{_SIGN}{_FRENCH})"
    rf"|{_PLUS}[0-9](?:{_SIGNS}[0-9]){{6,}}"
)
_MIN_DIGITS = 7
_LOCAL_PHONE = re.compile(r"[0-9]{7,15}")
# Plus court, un nombre peut être un prix ou une heure.
_FULL_PHONE_DIGITS = 9

# ─── Ce qui touche un numéro, ou en a l'air ───────────────────────────────────
_DAY, _MONTH, _YEAR = r"(?:0?[1-9]|[12][0-9]|3[01])", r"(?:0?[1-9]|1[0-2])", r"(?:19|20)[0-9]{2}"
_IN_MONTH = rf"(?:/{_MONTH}/|\.{_MONTH}\.|-{_MONTH}-)"
_FULL_DATE = rf"(?:{_DAY}{_IN_MONTH}{_YEAR}|{_YEAR}{_IN_MONTH}{_DAY})"
_SHORT_DATE = rf"{_DAY}{_IN_MONTH}[0-9]{{2}}"
# « 30/12 », « 12-15/01 », « 12/01-15/01 ».
_DAYS = rf"(?:{_DAY}(?:[/.]{_MONTH})?-)?{_DAY}[/.]{_MONTH}"
_HOUR, _MINUTE = r"(?:[01]?[0-9]|2[0-4])", r"[0-5][0-9]"
_CLOCK = rf"{_HOUR}[.:]{_MINUTE}"
# Entre une date et son heure : « 2027 20:30 », « 2027 - 20:30 », « 2027 : 20:30 ».
_THEN = r"[ \n:/,][ .:/\n-]{0,3}"
_WHEN = "|".join(
    (
        rf"{_FULL_DATE}(?:-{_FULL_DATE})?",
        # « janvier 2027 20:30 ». Dans « 555 123 2027 20:30 », 2027 finit un numéro ; dans
        # « 2027 06.12 34 56 78 », 06.12 en commence un.
        rf"(?<![0-9]\s)(?:{_DAY} )?{_YEAR}{_THEN}(?:{_HOUR}:{_MINUTE}|{_CLOCK}(?!\s?[0-9]))",
        rf"{_DAYS}{_THEN}{_HOUR}:{_MINUTE}",
        # « 20:30-22 », « 20:30 - 22:30 », « 20:30/22:30 », « 20-22:30 », « 8-10 pm ».
        rf"{_CLOCK}(?: ?[-/] ?{_CLOCK}|-{_HOUR})",
        rf"{_HOUR}-(?:{_CLOCK}|{_HOUR}(?=\s?(?:h|[ap]\.?m)\b))",
    )
)
# Une date avec son année entière ou son heure, deux heures : jamais un bout de numéro.
_SURE = re.compile(rf"(?<![0-9])(?<![0-9][./:-])(?:{_WHEN})(?![./:-]?[0-9])", re.IGNORECASE)
_AN_HOUR = re.compile(rf"(?<![0-9:]){_HOUR}:{_MINUTE}(?![0-9:])")
# « 20 h 30 (06 12… » : ses minutes ne commencent pas le numéro. Celles de « 20 h 06 02 34 56 78 »,
# si : il est entier, et aucune autre paire de chiffres ne le suit.
_SPACED_HOUR = re.compile(
    rf"(?<![0-9]){_HOUR}(?: h ?| ?h )(?!{_FRENCH}(?![ ./:-]?[0-9]{{2}}(?![0-9])))"
    rf"{_MINUTE}(?=[ .:/,\n-]{{1,4}}[+0])",
    re.IGNORECASE,
)
_MOMENT = re.compile(rf"{_SHORT_DATE}(?:-{_SHORT_DATE})?|{_CLOCK}")
# À côté d'un numéro. Seul, « 06/12 » peut en être le début.
_DAY_AND_MONTH = re.compile(_DAYS)
_START = r"(?<![0-9])(?<![0-9][./:-])"
# Une année, ou un chiffre et deux signes : « janvier 2027 06 12… », « pour 4 (06 12… ».
_JUST_BEFORE = re.compile(
    rf"(?:(?<={_START}(?<![0-9] )(?:19|20)[0-9]{{2}})[ .:-]"
    rf"|(?<={_START}(?<![0-9] )[1-9])[ .:-]{{2}})"
    rf"(?=[ .:-]{{0,3}}0[1-9](?:{_ON_LINE}[0-9]){{7}})"
)
# Entier sur sa ligne : « pour 4 » au-dessus et « 1000 Bruxelles » en dessous n'en sont pas.
_OWN_LINE = re.compile(
    r"(\n[ ./:-]{0,3})?("
    # « +32 470 12 34 56 ». L'indicatif peut être seul sur la ligne d'avant.
    rf"(?:\+|{_START}00)(?:[0-9]{{1,3}}(?![0-9])\s{{0,2}}(?:{_ON_LINE}[0-9]){{9,}}|[0-9]{{10,}})"
    # « 0470 12 34 56 », mais pas « 09:30 06 12 34 56 », qui continue sur l'autre ligne.
    rf"|{_START}(?!(?:{_CLOCK}|{_DAYS}|{_SHORT_DATE}) )0[1-9](?:{_ON_LINE}[0-9]){{8,}}"
    # « 555-123-4567 ».
    rf"|{_START}(?:1[ .-]{{1,2}})?[2-9][0-9]{{2}}[ .-]{{0,2}}[0-9]{{3}}[ .-]?[0-9]{{4}}(?![0-9])"
    r")([ ./:-]{0,3}\n)?"
)
_WORD = re.compile(rf"{_PLUS}[0-9](?:[^\s,]*[0-9])?")
# « 20 h », « 4 personnes », « 1er janvier » : un petit nombre, et le mot qui va avec.
_SMALL_NUMBER_CHARS = 3
_COUNTED_WORD = "|".join(
    (
        r"h|heures?|hours?|min|mn|minutes?|[ap]\.?m|jours?|days?|nuits?|nights?",
        r"janv(?:ier)?|f[ée]v(?:r(?:ier)?)?|mars|avr(?:il)?|mai|juin|juil(?:let)?|ao[uû]t",
        r"sept(?:embre)?|oct(?:obre)?|nov(?:embre)?|d[ée]c(?:embre)?|jan(?:uary)?|feb(?:ruary)?",
        "march|april|may|june|july|august|september|october|november|december",
        "p|pers|personnes?|persons?|people|adultes?|adults?|enfants?|children|kids",
        "invités?|guests?|places?|couverts?|seats?|billets?|tickets?|euros?",
        "rue|avenue|boulevard|street",
    )
)
_COUNTED = re.compile(
    rf"\s?[€$£]|(?:er|e|[èe]me|nde?|st|rd|th|\s?(?:{_COUNTED_WORD}))(?![^\W\d_])", re.IGNORECASE
)

_HOUR_LETTER = re.compile(r"(?<=[0-9])h(?=[0-9])", re.IGNORECASE)
_KEPT_SIGNS = "+,./:\n"
_MIDDLE_DOTS = "\u00b7\u2022\u2027\u2219\u22c5\u30fb"
# Catégorie Unicode de tous les tirets.
_DASH = "Pd"

# ─── Une adresse, un lien ─────────────────────────────────────────────────────
# Sa fin ne commence jamais par un chiffre : « dîner @ 20.30 » donne une heure.
# Son début est celui d'un mot : cherchée depuis chaque lettre, elle figerait la fenêtre.
_NAME, _HOST = r"(?<![\w.%+-])[\w.%+-]+", r"[\w-]+(?:\.[\w-]+)*\.(?!\d)[\w-]+"
_EMAIL = re.compile(rf"{_NAME}@{_HOST}")
_GAP = r"\s{0,4}"
_MAIL_END = r"(?i:fr|com|net|org|eu|uk|ch|io|info)|be|ca|de|es|it|lu"
# La même, écrite autrement. Cherchée dans la copie que donne `_typed_sign`.
_LOOSE_EMAIL = re.compile(
    "|".join(
        (
            _EMAIL.pattern,
            # « ada @ exemple.fr », ou coupée par la fin d'une ligne.
            rf"{_NAME}{_GAP}@{_GAP}{_HOST}(?![\w.%+-]*@)",
            # « ada@exemple. Fr » : un clavier de téléphone ajoute l'espace et la majuscule.
            rf"{_NAME}@[\w-]+{_GAP}\.{_GAP}[a-zA-Z]{{2,6}}\b",
            # « ada @ exemple . fr », « ada @ exemple. fr ». Mais « Rdv @ Lyon. Ca va ? » commence
            # une phrase.
            rf"{_NAME}{_GAP}@{_GAP}[\w-]+\s{{1,4}}\.{_GAP}[a-zA-Z]{{2,6}}\b",
            rf"{_NAME}{_GAP}@{_GAP}[\w-]+\.\s{{1,4}}(?:{_MAIL_END})\b",
        )
    )
)
_WIDE_SIGNS = {**dict.fromkeys("\uff20\ufe6b", "@"), **dict.fromkeys("\uff0e\u3002\uff61", ".")}
# Le début d'un nom de site : « ...evil.ru » en a un, « 06.12.34.56.78/04… » n'en a pas.
_SITE_START = r"(?<![\w-])(?<![\w-]\.)"
_PAGE = r"(?::[0-9]+)?/(?:\S*[\w/])?"
_TWO_LETTERS_BEFORE = r"(?<=[^\W\d_]{2}\.)"
_SITE_END = "|".join(
    (
        # Suivie d'une page, toute fin compte. « M.Dupont/Julie » n'est pas un site.
        rf"(?:{_TWO_LETTERS_BEFORE}[^\W\d_]{{2,}}|[a-z]{{2,}}|[A-Z]{{2,}}){_PAGE}",
        r"(?i:com|org|biz|xyz)\b",
        # « Demain.Info » commence une phrase : ces mots-là s'écrivent d'un bloc.
        r"(?=[a-z]+\b|[A-Z]+\b)(?i:net|info|app|dev|pro|shop|store|online|site|website|space|page"
        r"|blog|tech|cloud|icu|top|vip|club|fun|live|link|click|mobi|fr|eu|io|ch|uk)\b",
        rf"{_TWO_LETTERS_BEFORE}(?:[a-z]{{2}}|[A-Z]{{2}})\b",
    )
)
_LINK = "|".join(
    (
        r"(?i:https?:/|www\.)\S*[\w/]",
        rf"{_SITE_START}(?!0)(?:[0-9]{{1,3}}\.){{3}}[0-9]{{1,3}}{_PAGE}",
        rf"{_SITE_START}(?:[\w-]+\.)+(?:{_SITE_END})",
    )
)
# L'adresse d'abord : le début de « jean.li@example.com » a l'air d'un site.
_ADDRESS = re.compile(rf"({_EMAIL.pattern}|{_LINK})")
_LINK_START = re.compile(r"(?:https?:/+)?(?:www\.)?", re.IGNORECASE)
_AT = re.compile(r"@|\barobase\b", re.IGNORECASE)

_MARK = re.compile(r"⟦([0-9]{1,4})⟧")
# À donner à l'IA avec un texte passé par `hide`.
MARK_RULE = (
    "« ⟦1⟧ » remplace un numéro ou une adresse qu'Iris garde pour elle : recopie ce signe tel quel."
)


def texts_of(drafts: Iterable[Action]) -> list[str]:
    """Tout ce qui est écrit dans des fiches."""
    return [text for draft in drafts for text in vars(draft).values() if isinstance(text, str)]


def private_words(texts: Iterable[str]) -> tuple[str, ...]:
    """Numéros et adresses écrits dans des textes, y compris au milieu d'un message."""
    found: set[str] = set()
    for text in texts:
        found.update(text[place] for place in (*_phones(text), *_emails(text)))
        # Un « ⟦1⟧ » écrit par la personne : `show` le prendrait pour un signe d'Iris.
        found.update(mark[0] for mark in _MARK.finditer(text))
    # Le plus long d'abord : un numéro peut en contenir un autre.
    return tuple(sorted(found, key=lambda word: (-len(word), word)))


def hide(text: str, words: tuple[str, ...]) -> str:
    """Met un signe à la place de chaque mot de `words`."""
    if not words:
        return text
    # En un seul passage : un signe déjà posé ne doit pas être caché à son tour.
    hidden = re.compile("|".join(map(re.escape, words)))
    return hidden.sub(lambda word: f"⟦{words.index(word[0]) + 1}⟧", text)


def show(text: str, words: tuple[str, ...]) -> str:
    """Remet les mots cachés par `hide`. Un signe inconnu disparaît."""

    def word_of(mark: re.Match[str]) -> str:
        number = int(mark[1])
        return words[number - 1] if 1 <= number <= len(words) else ""

    return _MARK.sub(word_of, text)


def phone_said(value: object, request: str) -> str:
    """Numéro donné par l'IA, seulement si la personne l'a écrit en entier.

    Args:
        value: Ce que l'IA a rendu.
        request: La demande entière : coupée, elle ferait passer un bout de numéro pour un vrai.

    Returns:
        Le numéro de la demande, sans espaces, sans indicatif deviné (voir `tidy_phone`), ou vide.
    """
    wanted = _line(value) if isinstance(value, str) else ""
    for place in _phones(request):
        phone = _tidy(request[place], "")
        is_valid = is_international(phone) or _LOCAL_PHONE.fullmatch(phone) is not None
        if is_valid and not _is_mixed(_seen(request[place])) and _line(phone) == wanted:
            return phone
    return ""


def email_said(value: object, request: str) -> str:
    """Adresse e-mail donnée par l'IA, seulement si la personne l'a écrite. Sinon vide."""
    wanted = _tight(value).casefold() if isinstance(value, str) else ""
    for place in _emails(request):
        email = _tight(request[place])
        # Une adresse avec un accent est presque toujours mal écrite : mieux vaut la redemander.
        if email.casefold() == wanted and email.isascii() and len(email) <= MAX_SHORT_CHARS:
            return email
    return ""


def is_address_lost(
    request: str, rows: Sequence[Mapping[str, object]], cards: Iterable[Action]
) -> bool:
    """La personne a donné un numéro ou une adresse, et aucune fiche ne l'a.

    Args:
        request: La demande entière.
        rows: Les fiches telles que l'IA les a écrites.
        cards: Les fiches d'avant la demande, et celles d'après.
    """
    if not addresses_in([request]) <= addresses_in(texts_of(cards)):
        return True
    # « 06, 12, 34, 56, 78 » : l'IA y a lu un numéro, pas Iris.
    for phone in (row.get("phone") for row in rows):
        end = _digits(phone)[-_FULL_PHONE_DIGITS:] if isinstance(phone, str) else ""
        is_there = len(end) >= _MIN_DIGITS and end in _digits(request)
        if is_there and not phone_said(phone, request):
            return True
    # « thomas@pro », « thomas arobase pro point fr » : l'IA y a vu une adresse, pas Iris.
    is_unreadable = any(row.get("email") and not email_said(row["email"], request) for row in rows)
    return is_unreadable and _AT.search(request) is not None


def _digits(text: str) -> str:
    return "".join(filter(str.isdecimal, with_plain_digits(text)))


def addresses_in(texts: Iterable[str]) -> set[str]:
    """Numéros et adresses écrits dans des textes, sous une seule forme. À comparer.

    « Insta @ada.b » n'est pas une adresse : seules celles écrites d'un bloc comptent ici.
    """
    found: set[str] = set()
    for text in texts:
        found.update(email.casefold() for email in _EMAIL.findall(text))
        for place in _phones(text):
            line, french = _line(text[place]), _french_in(text[place])
            if french and not is_international(line):
                found |= french
            elif line and not _AN_HOUR.search(_seen(text[place])):
                # « mardi 12 20h30 4 personnes » est caché dans le doute : ce n'en est pas un.
                found.add(line)
    return found


def only_given(text: str, written: str) -> str:
    """Retire d'un texte de l'IA les liens, adresses et numéros que la personne n'a pas donnés.

    Args:
        text: Texte de l'IA, déjà sans caractère invisible : il cacherait un lien.
        written: Tout ce que la personne a écrit, nettoyé de même.
    """
    sites = {_site(found[0]) for found in _ADDRESS.finditer(written)}
    sites |= {_site(_tight(written[place])) for place in _emails(written)}
    # Ligne par ligne aussi : ce qui commence la suivante n'est pas toujours la fin du numéro.
    phones = _french_in(written) | {
        _line(part[place]) for part in (written, *written.splitlines()) for place in _phones(part)
    }
    # Un morceau sur deux est une adresse ou un lien : les chiffres de ceux qui restent aussi.
    pieces = _ADDRESS.split(text)
    pieces[::2] = [_without_others(piece, phones) for piece in pieces[::2]]
    pieces[1::2] = [piece if _site(piece) in sites else "" for piece in pieces[1::2]]
    return "".join(pieces)


def _without_others(text: str, phones: set[str]) -> str:
    """Retire les numéros qui ne sont pas parmi `phones`, sans l'heure qui les suit."""
    for place in reversed([*_phones(text)]):
        phone = _line(text[place])
        if len(phone.removeprefix("+")) >= _FULL_PHONE_DIGITS and phone not in phones:
            text = text[: place.start] + text[place.stop :]
    return text


def _phones(text: str) -> Iterator[slice]:
    """Place de chaque numéro, sans la date, l'heure ou le petit nombre qui le touche.

    Dans le doute, tout ce qui se suit y est : un bout de numéro serait celui de quelqu'un d'autre.
    """
    seen = _seen(text)
    for found in _PHONE.finditer(seen):
        words = [*_WORD.finditer(seen, *found.span())]
        is_counted = _COUNTED.match(text, found.end()) and len(words[-1][0]) <= _SMALL_NUMBER_CHARS
        if is_counted and not _FRENCH_PHONE.fullmatch(found[0]):
            words.pop()
        if all(_MOMENT.fullmatch(word[0]) for word in words):
            continue
        while words and not _FRENCH_PHONE.fullmatch(seen, words[0].start(), words[-1].end()):
            if _is_beside(words[-1][0]):
                words.pop()
            elif _is_beside(words[0][0]):
                words.pop(0)
            else:
                break
        if words:
            alone = slice(words[0].start(), words[-1].end())
            is_long = sum(map(str.isdecimal, seen[alone])) >= _MIN_DIGITS
            yield alone if is_long and not _is_split(seen[alone]) else slice(*found.span())


def _french_in(text: str) -> set[str]:
    """La ligne de chaque numéro français, même contre un autre nombre."""
    return {_line(found) for found in _FRENCH_ALONE.findall(_seen(text))}


def _is_split(phone: str) -> bool:
    """Sur deux lignes, il peut être fait de deux nombres : « pour 4 », puis « 5123 4567 »."""
    return "\n" in phone and not _FRENCH_PHONE.fullmatch(phone)


def _is_mixed(phone: str) -> bool:
    """Un nombre d'à côté s'y est peut-être mis : « code 4512 06 12 34 56 78 »."""
    if _FRENCH_PHONE.fullmatch(phone):
        return False
    has_a_french_one = _FRENCH_ALONE.search(phone) is not None
    return _is_split(phone) or (has_a_french_one and not phone.startswith(("+", "00")))


def _is_beside(word: str) -> bool:
    """Une date ou une heure : elle touche un numéro sans en faire partie."""
    return any(kind.fullmatch(word) for kind in (_MOMENT, _DAY_AND_MONTH))


def _seen(text: str) -> str:
    """Copie signe pour signe où un numéro ne s'écrit plus que d'une façon ou presque.

    Une place y est la même que dans le texte. Ce qui n'est sûrement pas d'un numéro, une date
    ou la fin d'une ligne, y est en lettres.
    """
    signs = "".join(map(_plain_sign, with_plain_digits(text)))
    signs = _HOUR_LETTER.sub(":", signs)
    for beside in (_SURE, _SPACED_HOUR, _JUST_BEFORE):
        signs = beside.sub(lambda found: "x" * len(found[0]), signs)
    return _OWN_LINE.sub(_cut_off, signs)


def _cut_off(line: re.Match[str]) -> str:
    """Un numéro entier, et une lettre à la place des fins de ligne qui l'entourent."""
    before, phone, after = line.groups(default="")
    return "x" * len(before) + phone + "x" * len(after)


def _plain_sign(sign: str) -> str:
    if sign.isalnum() or sign in _KEPT_SIGNS:
        return sign
    if unicodedata.category(sign) == _DASH:
        return "-"
    return "." if sign in _MIDDLE_DOTS else " "


def _emails(text: str) -> Iterator[slice]:
    """Place de chaque adresse e-mail, même coupée par des espaces ou des signes invisibles."""
    for found in _LOOSE_EMAIL.finditer("".join(map(_typed_sign, text))):
        yield slice(*found.span())


def _typed_sign(sign: str) -> str:
    """Le signe d'une adresse, tel qu'un clavier l'écrit. Invisible, il compte pour une lettre."""
    kind = unicodedata.category(sign)
    if kind == _DASH:
        return "-"
    # Un accent posé après sa lettre aussi : il est au milieu d'un mot.
    is_inside = kind[0] in "CM" and not sign.isspace()
    return "_" if is_inside else _WIDE_SIGNS.get(sign, sign)


def _tight(email: str) -> str:
    """L'adresse d'un bloc, comme une messagerie l'attend."""
    return clean_line(email, len(email)).replace(" ", "")


def _line(phone: str) -> str:
    """La ligne au bout du numéro, la même pour « 06… » et « +336… ». À comparer, pas à garder."""
    return _tidy(phone, "FR")


def _tidy(phone: str, country: str) -> str:
    """Le numéro sans ses signes. Dans une phrase, on écrit aussi « 06,12,34,56,78 »."""
    return tidy_phone(phone.replace(",", " "), country)


def _site(link: str) -> str:
    """Le lien, sans ce qui ne change pas où il mène. Une page garde ses majuscules."""
    site, slash, page = _LINK_START.sub("", link, count=1).partition("/")
    return f"{site.casefold()}{slash}{page}".rstrip("/")
