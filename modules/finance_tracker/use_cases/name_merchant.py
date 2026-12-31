"""Lit un libellé bancaire : qui il nomme, et comment l'argent est passé.

« CARTE 12/12/26 CARREFOUR CITY PARIS 11 CB*1234 » change à chaque achat. Sans ses dates, ses
numéros et les mots de la banque, il reste le marchand. Dans le doute, un mot est gardé : un
marchand vu comme deux se classe deux fois, deux marchands vus comme un seul se classeraient mal
en silence.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from typing import Generic, TypeVar

_T = TypeVar("_T")
# Tout est reclassé à chaque changement : chaque libellé n'est lu qu'une fois. Environ 1 Ko chacun.
_REMEMBERED = 32_768


class Means(StrEnum):
    """Ce que les mots de la banque disent d'une opération."""

    CARD = "card"
    DEBIT = "debit"
    TRANSFER = "transfer"
    # Un achat, sans dire comment il est payé : ce peut être une action en bourse.
    PURCHASE = "purchase"
    CHEQUE = "cheque"
    REFUND = "refund"


@dataclass(frozen=True, slots=True)
class Label:
    """Ce que dit un libellé.

    Attributes:
        words: Tous ses mots, en minuscules et sans accent.
        places: Places, parmi eux, de ceux qui nomment le marchand. Vide s'il ne nomme personne.
        means: Ce que la banque dit de l'opération.
    """

    words: tuple[str, ...]
    places: tuple[int, ...]
    means: frozenset[Means]

    @property
    def merchant(self) -> str:
        """Ce que les libellés d'un même marchand ont en commun, vide s'il ne nomme personne."""
        return " ".join([self.words[place] for place in self.places])


class Phrases(Generic[_T]):
    """Des suites de mots entiers, et ce que chacune veut dire."""

    def __init__(self, meanings: Iterable[tuple[_T, str]]) -> None:
        """Range les suites par leur premier mot : un libellé n'est comparé qu'à quelques-unes.

        Args:
            meanings: Un sens, et ses suites de mots, séparées par des virgules.
        """
        known: defaultdict[tuple[str, ...], list[_T]] = defaultdict(list)
        for meaning, phrases in meanings:
            for phrase in phrases.split(","):
                known[tuple(phrase.split())].append(meaning)
        self._by_first: defaultdict[str, list[tuple[tuple[str, ...], tuple[_T, ...]]]]
        self._by_first = defaultdict(list)
        # La plus longue d'abord : « uber eats » n'est pas un trajet en Uber.
        for words in sorted(known, key=len, reverse=True):
            self._by_first[words[0]].append((words, tuple(known[words])))

    def find(self, words: tuple[str, ...]) -> Iterator[tuple[int, int, tuple[_T, ...]]]:
        """Cherche ces suites dans un libellé, de gauche à droite, sans les faire se chevaucher.

        Args:
            words: Les mots du libellé.

        Yields:
            Début et fin de chaque suite trouvée, et ses sens.
        """
        start = 0
        while start < len(words):
            for phrase, meanings in self._by_first.get(words[start], ()):
                end = start + len(phrase)
                if words[start:end] == phrase:
                    yield start, end, meanings
                    start = end
                    break
            else:
                start += 1


# « H&M » est un mot ; « LIDL1234 » et « 5ASEC » en sont deux, un nom et un numéro.
_WORD = re.compile(r"[^\W\d_]{4,}|[^\W\d_]{1,2}&[^\W\d_]{1,2}\b|\d+(?=[^\W\d_]{4})|[^\W_]+")
# « 350,00 CZK / 1 euro = 24,31 » : le change d'un achat à l'étranger, écrit derrière le nom.
_EXCHANGE = re.compile(
    r"\b\d[\d.,]*\s?[a-z]{3}\s?/\s?1\s?(?:[a-z]{3}|euros?)\b\W{0,3}\d[\d.,]*", re.IGNORECASE
)
_SPACED_PAIR = re.compile(r"\b([^\W\d_]) & ([^\W\d_])\b")
# « G20 » ou « O2 » : un nom, s'il vient en premier. Ailleurs, c'est un numéro.
_SHORT_NAME = re.compile(r"[a-wyz]\d{1,2}[a-z]?")
# « 5KxRt3ab » ou « ABC-05-20260512 », derrière le nom d'un prélèvement : une référence, qui
# change à chaque fois. « JUDO2026 » et « AUTO-20260512 » sont un nom et une date : le nom reste.
_CODE = re.compile(
    r"(?![^\W\d_]{4,}\d+\b)(?=[^\W_]*\d)(?=[^\W_]*[^\W\d_])[^\W_]{6,}"
    r"|\b[^\W\d_]{1,5}(?:-\d+)+-\d{4,}"
)
_JOINTS = frozenset(".-'’&")

# Tous ces mots sont retirés du nom. Sans sens (`None`), ils n'apprennent rien d'autre.
# Le nom obtenu est gardé dans le fichier de la personne, avec ses corrections : changer cette
# liste ou les suivantes fait oublier celles des marchands dont le nom change.
_BANK_WORDS: Mapping[Means | None, str] = {
    Means.CARD: """
        carte, cartes, carte bancaire, carte bleue, cb, sans contact, paiement psc,
        card, cards, checkcard, check card, purchase authorized on, contactless, pos, visa,
        mastercard, maestro, apple pay, google pay, karte, kartenzahlung, kartenumsatz, girocard,
        debitkarte, kreditkarte, ec karte, ec cash, tarjeta, tarj, carta, pagobancomat,
        pagamento bancomat, bancontact, betaalpas, betaalkaart, bankkaart, pinpas, pinbetaling,
        betaalautomaat, bea nr, bea betaalpas, bea apple pay, bea google pay, debitcard, creditcard,
        kaart, kaardi, kaardimakse, kaardiost, ostukaart, deebetkaart, krediitkaart
    """,
    Means.DEBIT: """
        prlv, prlvt, prelev, prelevement, prelevements, avis de prelevement, domiciliation,
        direct debit, direct debits, dd, ach debit, autopay, auto pay,
        lastschrift, lastschrifteinzug, basislastschrift, folgelastschrift, erstlastschrift,
        firmenlastschrift, bankeinzug, abbuchung, recibo, recibos, adeudo, adeudos, domiciliacion,
        domiciliado, addebito, addebiti, addebito diretto, sdd, domiciliazione, incasso, incassant,
        doorlopend, algemeen doorlopend, domiciliering, otsekorraldus, otsekorralduse,
        otsekorraldusmakse, pusimakse, automaatmakse, e arve
    """,
    Means.TRANSFER: """
        vir, virt, virement, virements, vir permanent, virement permanent, transfert,
        transfer, transfers, xfer, tfr, trf, faster payment, faster payments, standing order,
        giro credit, bank giro credit, bgc, wire, zelle, payment from, sent money to,
        received money from, top up, uberweisung, ueberweisung, uberweisungsgutschrift,
        ueberweisungsgutschrift, onlineuberweisung, onlineueberweisung, echtzeituberweisung,
        echtzeitueberweisung, echtzeitgutschrift, umbuchung, ubertrag, uebertrag, dauerauftrag,
        gutschrift, transferencia, transferencias, transf, traspaso, traspasos, bizum, bonifico,
        bonifici, giroconto, trasferimento, overboeking, overschrijving, tikkie, ulekanne,
        maksekorraldus, valkmakse
    """,
    Means.PURCHASE: """
        achat, achats, facture, factures, purchase, purchases, invoice, kauf, einkauf, rechnung,
        compra, compras, factura, acquisto, acquisti, fattura, aankoop, factuur, arve
    """,
    Means.CHEQUE: """
        cheque, cheques, chq, remise de cheque, remise de cheques, remise cheque, remise cheques,
        remise chq, check, scheck, assegno
    """,
    Means.REFUND: """
        remboursement, remboursements, remb, rembt, avoir, annulation, annul, rejet, extourne,
        contrepassation, refund, refunded, reversal, chargeback, erstattung, ruckerstattung,
        rueckerstattung, ruckbuchung, rueckbuchung, storno, rucklastschrift, ruecklastschrift,
        reembolso, devolucion, rimborso, terugbetaling, terugboeking, tagastus, tagasimakse
    """,
    None: """
        paiement, paiements, reglement, sepa, inst, instantane, instantanee, europeen, emis,
        emis web, emise, recu, recue, effectue, en votre faveur, en faveur de, motif, libelle, lib,
        emetteur, creancier, echeance, ech, operation, debit, numero, num, n, no, nr, id, eur,
        logitel, payment, payments, payment to, bill payment, online payment, recurring,
        recurring payment, pmt, pymt, instant, zahlung, verwendungszweck, danke, sagt danke,
        auftraggeber, empfanger, pago, pagos, concepto, operacion, fecha, a favor de, pagamento,
        pagamenti, causale, disposizione, effettuato, operazione, a favore di, a vostro favore,
        betaling, omschrijving, naam, machtiging, kenmerk, transactie, datum, makse, selgitus
    """,
}
_BANK_PHRASES = Phrases(_BANK_WORDS.items())
# « To Paul Martin » : ainsi commencent les virements de Revolut.
_OPENS_A_TRANSFER = ("to", "from")

# Une référence change à chaque fois. Elle va jusqu'au prochain espace : « REF : 2026-ABC-12 ».
_REFERENCES = dict.fromkeys(
    """
    ref refs reference references referenz referencia referentie riferimento mandatsref
    mandatsreferenz eref kref mref viide viitenumber
    """.split(),
    re.compile(r"\W*\S*"),
) | dict.fromkeys(
    # Ceux-ci n'en annoncent une que devant un signe ou un numéro : « rum » est aussi le rhum.
    "bic cred iban ics mandat mandate mdt rum".split(),
    re.compile(r"\s*[:/+]\s*\S*|\s+\S*\d\S*"),
)

_MONTHS = frozenset(
    """
    janvier fevrier juillet aout septembre octobre novembre decembre january february july september
    october november december januar februar marz oktober dezember enero febrero septiembre octubre
    noviembre diciembre gennaio febbraio settembre ottobre dicembre januari februari maart
    jaanuar veebruar aprill juuni juuli oktoober detsember
    """.split()
)
# Aussi des noms, des prénoms ou des mots : des mois seulement à côté d'un nombre ou d'un loyer.
_MAYBE_MONTHS = frozenset(
    """
    jan janv feb fev mar mars marts marzo apr april aprile avr avril abr abril may mai mei maggio
    mayo jun june juin juni junio giugno jul juli julio juil luglio aug august augustus ago agosto
    sep sept set oct okt ott nov dec dez dic ene gen mag giu lug
    """.split()
)
_EVERY_MONTH = frozenset("mois loyer loyers rent miete alquiler affitto huur".split())

# Ils encaissent pour un autre, dont le nom vient juste après : « SUMUP *BOULANGERIE MARTIN ».
# PayPal n'y est pas : « PRLV PAYPAL EUROPE » ne nomme personne d'autre.
_GO_BETWEENS = frozenset("izettle mollie nayax nyx payplug sq sumup tst yavin zettle".split())

# Petits mots qui annoncent la suite : ils partent avec la date ou le numéro qui les suit.
_LINKS = frozenset(
    """
    a al alla am an and at au aux bei by chez con da dal de del dem den der des di dia du e el en et
    fur for from il im in la las le les los met mit of om on ore op para par per por pour sur te the
    to ueber uhr um van vers via vom von with y
    """.split()
)
_OPENING_LINKS = frozenset("a by de du en for from par para por pour to vers".split())
# Seuls, ces mots ne nomment personne : une forme juridique, un pays, un bout d'adresse.
_NOBODY = _LINKS | frozenset(
    """
    ab ag as be bel bv cie co com corp de deu ee es esp est eu eurl fr fra gb gbr gmbh http https
    ie inc irl it ita limited llc ltd lu lux net nl nld nv org ou plc sa sarl sas sasu sl spa srl
    uk us usa www
    """.split()
)


def merchant_of(label: str) -> str:
    """Ce que les libellés d'un même marchand ont en commun.

    Args:
        label: Le libellé écrit par la banque.

    Returns:
        Son nom en minuscules et sans accent. Vide si le libellé ne nomme personne : il ne doit
        alors être rapproché d'aucun autre.
    """
    return read_label(label).merchant


def names_in(label: str) -> frozenset[str]:
    """Les mots qui nomment quelqu'un ou quelque chose, sans « de », « la » ni « SARL ».

    Args:
        label: Le libellé écrit par la banque, ou un nom tapé par la personne.
    """
    return frozenset(word for word in merchant_of(label).split() if _is_name(word))


@lru_cache(maxsize=_REMEMBERED)
def read_label(label: str) -> Label:
    """Lit un libellé.

    Args:
        label: Le libellé écrit par la banque.
    """
    label = _tidy(label)
    words = _split(label)
    removed: set[int] = set()
    means: set[Means] = set()
    for start, end, meanings in _BANK_PHRASES.find(words):
        removed.update(range(start, end))
        means.update(meaning for meaning in meanings if meaning is not None)
    if words and words[0] in _OPENS_A_TRANSFER:
        means.add(Means.TRANSFER)
    if not _REFERENCES.keys().isdisjoint(words):
        removed.update(_reference_places(label, words))
    if Means.DEBIT in means:
        removed.update(_code_places(label, words, removed))
    return Label(words, _name_places(words, removed), frozenset(means))


def readable_name(label: str) -> str:
    """Le nom du marchand, écrit comme sa banque l'écrit.

    Args:
        label: Le libellé écrit par la banque.
    """
    label = _tidy(label)
    found = list(_WORD.finditer(label))
    name, end = "", 0
    for word in (found[place] for place in read_label(label).places):
        between = label[end : word.start()]
        name += (between if between in _JOINTS else " ") + word[0]
        end = word.end()
    return name.strip()


def _tidy(label: str) -> str:
    """Le libellé sans son change, ses accents et ses « H & M » écrits toujours pareil."""
    if not label.isascii():
        label = unicodedata.normalize("NFKC", label)
    if "/" in label:
        label = _EXCHANGE.sub(" ", label)
    return _SPACED_PAIR.sub(r"\1&\2", label) if "&" in label else label


def _split(label: str) -> tuple[str, ...]:
    """Les mots, en minuscules et sans accent."""
    if label.isascii():
        return tuple(_WORD.findall(label.lower()))
    return tuple(_plain(word) for word in _WORD.findall(label))


def _plain(word: str) -> str:
    """Le mot en minuscules et sans accent, quel que soit son alphabet.

    `simple_text`, de `shared/`, ne garde que l'alphabet latin et coupe « PayPal » en deux.
    """
    word = word.casefold()
    if word == "über":
        return "ueber"  # Rien à voir avec Uber.
    letters = unicodedata.normalize("NFKD", word)
    return "".join(letter for letter in letters if letter.isalnum() or letter == "&")


def _reference_places(label: str, words: tuple[str, ...]) -> Iterator[int]:
    """Places des mots qui font partie d'une référence."""
    end = 0
    for index, (word, found) in enumerate(zip(words, _WORD.finditer(label), strict=True)):
        if found.start() < end:
            yield index
        elif (value := _REFERENCES.get(word)) and (rest := value.match(label, found.end())):
            end = rest.end()
            yield index


def _code_places(label: str, words: tuple[str, ...], removed: set[int]) -> Iterator[int]:
    """Places des mots pris dans un code, derrière le premier mot qui nomme quelqu'un."""
    name = next((at for at, word in enumerate(words) if at not in removed and _is_name(word)), None)
    if name is None:
        return
    places = [found.span() for found in _WORD.finditer(label)]
    # Collé au nom lui-même, « LIDL1234 » en fait partie.
    codes = [code.span() for code in _CODE.finditer(label, places[name][1])]
    for index in range(name + 1, len(words)):
        start, end = places[index]
        if any(first <= start and end <= last for first, last in codes):
            yield index


def _name_places(words: tuple[str, ...], removed: set[int]) -> tuple[int, ...]:
    """Places des mots qui nomment le marchand, aucune si ceux qui restent ne nomment personne."""
    kept: list[int] = []
    seen: set[str] = set()
    for index, word in enumerate(words):
        if index in removed or word in seen or word in _MONTHS or not word.strip("x"):
            continue
        if word in _MAYBE_MONTHS and _is_month(words, index):
            continue
        is_number = not word.isalpha() and "&" not in word
        if is_number and (kept or not _SHORT_NAME.fullmatch(word)):
            continue
        kept.append(index)
        if word not in _LINKS:
            seen.add(word)
    present = set(kept)
    for index in reversed(kept):
        if words[index] in _LINKS and index + 1 not in present:
            present.remove(index)
    kept = [index for index in kept if index in present]
    while kept and words[kept[0]] in _OPENING_LINKS:
        kept.pop(0)
    names = [index for index in kept if _is_name(words[index])]
    if len(names) > 1 and kept[0] == names[0] and words[kept[0]] in _GO_BETWEENS:
        kept.pop(0)
    return tuple(kept) if names else ()


def _is_name(word: str) -> bool:
    return len(word) > 1 and word not in _NOBODY


def _is_month(words: tuple[str, ...], index: int) -> bool:
    """Vrai si ce mot, à côté d'un nombre ou d'un loyer, est bien un mois."""
    before = words[index - 1] if index else ""
    after = words[index + 1] if index + 1 < len(words) else ""
    return before.isdecimal() or after.isdecimal() or before in _EVERY_MONTH
