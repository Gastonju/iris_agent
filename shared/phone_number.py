"""Numéro de téléphone écrit à la main, mis sous la forme internationale qu'attend un lien."""

from __future__ import annotations

import re
import unicodedata

_FRANCE = "FR"
# `[0-9]` partout : pour Python, `\d` accepte aussi les chiffres arabes, qu'un lien refuse.
# Outre-mer, l'indicatif n'est pas +33 : la Réunion, Mayotte, les Antilles, la Guyane et
# Saint-Pierre ont chacun le leur.
_FRENCH_LOCAL = re.compile(r"0(?!262|263|269|508|590|594|596|639|69[0-4]|69[67])[1-9][0-9]{8}")
# « +44 07 » : le zéro du numéro local, écrit après l'indicatif. Dans ces pays seulement, il est
# toujours en trop.
_WITH_LOCAL_ZERO = re.compile(
    r"^(20|27|31|32|33|40|41|43|44|46|49|61|64|81|82|84|90|91"
    r"|212|213|262|353|358|590|594|596|972)0(?=[1-9])"
)
# Italie, Saint-Marin, Côte d'Ivoire, Burkina Faso, Bénin, Congo : là, « (0) » se compose.
_ZERO_IS_DIALED = re.compile(r"(?:\+|00)[^0-9]*(?:39|378|225|226|229|242)")
# Norme E.164 : quinze chiffres au plus, et aucun indicatif ne commence par zéro.
_INTERNATIONAL = re.compile(r"\+[1-9][0-9]{6,14}")
_FRENCH = re.compile(r"\+33[1-9][0-9]{8}")
_NOT_A_DIGIT = re.compile(r"[^0-9]")
# Un numéro court d'un service, ou un numéro complet.
_DIALED = re.compile(r"\+?[0-9]{2,15}")
# « * » et « # » commandent le téléphone au lieu d'appeler : renvoyer ses appels, par exemple. Après
# « , » ou « ; », il compose la suite plus tard : un poste, un code. Sans ces signes, les chiffres
# qu'ils séparent feraient le numéro de quelqu'un d'autre.
_MORE_THAN_A_NUMBER = re.compile(r"[*#＊＃]|[,;，；].*[0-9]", re.DOTALL)
# « (+33) 6 » commence par son « + », pas par la parenthèse.
_BEFORE_NUMBER = re.compile(r"^[^0-9+]+")
_WIDE_PLUS = "\uff0b"
# Catégorie Unicode des signes qui ne se voient pas, comme ceux du sens de lecture.
_INVISIBLE = "Cf"


def is_international(phone: str) -> bool:
    """Le numéro commence par « + » et un indicatif : il désigne la même ligne partout."""
    # Il manque souvent deux chiffres à un numéro français mal recopié.
    pattern = _FRENCH if phone.startswith("+33") else _INTERNATIONAL
    return pattern.fullmatch(phone) is not None


def to_dial(text: str) -> str:
    """Le numéro à composer, tel qu'il part à l'appli d'appels.

    Args:
        text: Numéro tel qu'il est écrit.

    Returns:
        Des chiffres, et leur « + » s'il y est. Vide si ce n'est pas un numéro, ou s'il y en a deux.
    """
    number = tidy_phone(text, "")
    return number if _DIALED.fullmatch(number) else ""


def with_plain_digits(text: str) -> str:
    """Le texte, signe pour signe, avec les chiffres 0 à 9 à la place de ceux d'une autre écriture.

    Args:
        text: N'importe quel texte. « ＋ » y devient « + ».
    """
    return "".join(
        str(unicodedata.decimal(sign)) if sign.isdecimal() else "+" if sign == _WIDE_PLUS else sign
        for sign in text
    )


def tidy_phone(text: str, country: str) -> str:
    """Retire les espaces et met l'indicatif quand il ne fait aucun doute.

    Args:
        text: Numéro tel qu'il est écrit.
        country: Pays du PC, en deux lettres. Un numéro local d'un autre pays que la France reste
            tel quel : deviner enverrait le message à quelqu'un d'autre.

    Returns:
        « +33612345678 », ou les seuls chiffres si l'indicatif n'est pas connu. Vide si une lettre
        s'y trouve (il est mal recopié), une commande du téléphone ou un code à composer ensuite :
        sans eux, il serait celui de quelqu'un d'autre.
    """
    # WhatsApp et les contacts d'un téléphone entourent un numéro de signes invisibles.
    seen = "".join(sign for sign in text if unicodedata.category(sign) != _INVISIBLE)
    written = with_plain_digits(seen)
    if any(letter.isalpha() for letter in written) or _MORE_THAN_A_NUMBER.search(written):
        return ""
    written = _BEFORE_NUMBER.sub("", written)
    if written.startswith(("+", "00")) and not _ZERO_IS_DIALED.match(written):
        # « +33 (0)6 » : ce zéro ne se compose pas depuis l'étranger.
        written = written.replace("(0)", "")
    digits = _NOT_A_DIGIT.sub("", written)
    if written.startswith("+") or digits.startswith("00"):
        digits = digits if written.startswith("+") else digits[2:]
        line = _WITH_LOCAL_ZERO.sub(r"\1", digits)
        return f"+{line}" if line else ""
    if country == _FRANCE and _FRENCH_LOCAL.fullmatch(digits):
        return f"+33{digits[1:]}"
    return digits
