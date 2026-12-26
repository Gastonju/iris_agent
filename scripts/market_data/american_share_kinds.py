"""Ce qu'est un titre coté aux États-Unis : une action, ou un certificat qui en représente d'autres.

Une société étrangère cote souvent des certificats (ADR, ADS). Un certificat vaut parfois une
action, parfois dix, parfois une demie, et aucun fichier ne donne ce nombre : multiplier son prix
par le nombre d'actions de la société donnerait une valeur fausse. La SEC ne dit pas non plus lequel
est un certificat ; deux indices de ses fichiers de titres non livrés le montrent.
"""

from __future__ import annotations

import re

from modules.portfolio.entities.quote import ShareKind

# Le libellé est coupé à trente lettres : « SPONSORED ADR » y perd souvent sa fin.
_CERTIFICATE = re.compile(
    r"\b(ADRS?|ADS|GDR|SPON\w*|DEPOS\w*|DEP REC\w*)\b|\bAMER(ICAN)? DEP|\bAMERICAN ?$"
)
_SHARE = re.compile(r"\b(ORD|ORDINARY|SHS|COM|COMMON|CL(ASS)? ?[A-C])\b")


def share_kind(national_code: str, description: str) -> ShareKind:
    """Reconnaît un titre à son numéro américain, puis à son libellé.

    Un numéro qui commence par une lettre est celui d'un titre étranger : l'action elle-même est
    cotée. Un certificat, lui, est créé par une banque américaine et porte un numéro américain.
    Mesuré sur les titres de 20-F de décembre 2026 : 625 numéros à lettre, dont trois libellés
    seulement parlent de certificat, à cause du nom de la société ou d'un ancien titre.

    Args:
        national_code: Numéro du titre. Il ne sert qu'ici : sa base est protégée, il n'est jamais
            publié.
        description: Libellé du titre dans le fichier.
    """
    text = description.upper()
    if national_code[:1].isalpha():
        return ShareKind.SHARE
    if _CERTIFICATE.search(text):
        return ShareKind.CERTIFICATE
    return ShareKind.SHARE if _SHARE.search(text) else ShareKind.UNCLEAR
