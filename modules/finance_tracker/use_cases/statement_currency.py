"""Trouve la devise d'un relevé, et ce qu'elle dit de ses nombres."""

from __future__ import annotations

import re

from shared.table_cells import Cell, find_currency, simple_text

# Toutes les monnaies en cours (ISO 4217), et le lev, que la Bulgarie a quitté en 2026.
_CODES = frozenset(
    """
    AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN
    BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS
    GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW
    KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD
    NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD
    SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES
    VND VUV WST XAF XCD XCG XOF XPF YER ZAR ZMW ZWG
    """.split()
)
THREE_DECIMALS = frozenset({"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"})
NO_DECIMALS = frozenset(
    {"BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG", "RWF", "UGX", "VND", "VUV"}
    | {"XAF", "XOF", "XPF"}
)
_ONLY_A_CODE = re.compile(r"\s*([A-Za-z]{3})\s*")
_EURO = re.compile(r"\beuros?\b", re.IGNORECASE)
# « TRY », « ALL », « BOB » sont aussi des mots : dans une phrase, un code ne compte que seul, entre
# parenthèses, ou contre un nombre.
_CODE_IN_A_SENTENCE = re.compile(
    r"^\W*([A-Z]{3})\W*$|\(\s*([A-Z]{3})\s*\)|\d\s*([A-Z]{3})\b|\b([A-Z]{3})\s*[-+]?\d"
)
_ABOUT_CURRENCY = re.compile(r"\b(?:devise|currency|w(?:a|ae)hrung|divisa|moneda|valuuta|munt)\b")


def currency_in_title(title: Cell) -> str | None:
    """Devise nommée par un intitulé, ou écrite à côté d'un montant.

    Args:
        title: « Amount (EUR) », « Débit euros », « -12,50 € »…

    Returns:
        Son code, `None` si rien ne la nomme : « $ » est le signe d'une vingtaine de monnaies.
    """
    if not isinstance(title, str):
        return None
    if found := find_currency(title.replace("$", " "), _CODES):
        return found[0]
    return "EUR" if _EURO.search(title) else None


def currency_in_column(cell: Cell) -> str | None:
    """Devise d'une cellule d'une colonne de devises.

    Args:
        cell: « EUR », « eur », « € »… Un code inconnu est gardé : la colonne dit que c'en est un.
    """
    found = _ONLY_A_CODE.fullmatch(cell) if isinstance(cell, str) else None
    return found[1].upper() if found else currency_in_title(cell)


def is_a_currency(cell: Cell) -> bool:
    """Vrai si une cellule ne contient que le code d'une monnaie.

    Args:
        cell: « EUR »… mais pas « ACH ».
    """
    return isinstance(cell, str) and cell in _CODES


def currency_in_sentence(cell: Cell) -> str | None:
    """Devise nommée dans le texte qui entoure le tableau.

    Args:
        cell: « Solde au 28/12/2026 : 1 234,56 € », « CHF »…
    """
    if not isinstance(cell, str):
        return None
    if _ABOUT_CURRENCY.search(simple_text(cell)):
        return currency_in_title(cell)
    codes = (code for found in _CODE_IN_A_SENTENCE.findall(cell) for code in found if code)
    # Sans ses codes, il reste les signes « € » et « £ », et le mot « euros ».
    signs = re.sub(r"\b[A-Z]{3}\b", " ", cell)
    return next((code for code in codes if code in _CODES), None) or currency_in_title(signs)
