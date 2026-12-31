"""Ce que dit l'état écrit à côté d'une opération : elle a eu lieu, pas encore, ou jamais.

Un mot inconnu ne tranche pas : la personne vérifie la ligne. Tous sont écrits comme les rend
`simple_text` : sans majuscule, sans accent et sans ponctuation.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence, Set

from shared.table_cells import simple_text

_DONE = (
    r"(?:termine|terminee?s?|terminad\w*|terminat[aeio]|complet\w*|effectu\w*|efectuad\w*"
    r"|effettuat\w*|efetuad\w*|execut\w*|ejecutad\w*|eseguit\w*|ausgefuhrt|uitgevoerd|utford|udfort"
    r"|utfort|suoritettu|tehtud|wykonan\w*|zrealizowan\w*|provedeno?|realis\w*|realizad\w*"
    r"|comptabilis\w*|contabili[sz]\w*|booked|gebucht|verbucht|geboekt|verwerkt|bogfort|bokford"
    r"|bokfort|kirjattu|konyvelt|zaksi?egowan\w*|zauctovan\w*|posted|settled|cleared|success\w*"
    r"|succeeded|paid|paye\w*|pagad\w*|pagat\w*|bezahlt|betaald|betalt|betald|valide\w*|validad\w*"
    r"|approved|approuv\w*|aprobad\w*|aprovad\w*|approvat\w*|genehmigt|goedgekeurd|accept\w*"
    r"|confirm\w*|bestatigt|bevestigd|processed|procesad\w*|processad\w*|verarbeitet|traitee?s?"
    r"|abgeschlossen|erledigt|afgerond|voltooid|received|recue?s?|sent|envoye\w*|enviad\w*"
    r"|inviat\w*|issued|done|ok|closed|finished|finali[sz]\w*|concluid\w*|efetivad\w*|liquidad\w*"
    r"|debitee?s?|creditee?s?|debited|credited|genomford|gennemfort|gjennomfort|tamamlandi"
    r"|slutfor[dt]|fullfort|zakonczon\w*|dokoncen\w*|befejez\w*|efectuat\w*|izvrsen\w*"
    r"|izveden\w*|ivykd\w*|izpildit\w*)"
)
_NOT = r"(?:non|not|no|nicht|niet|ikke|inte|ej|nie|pas|nao|ne|nu|ei)"
# En attente, bloquée, refusée, annulée, ou rendue avant d'être passée.
_NOT_DONE = (
    r"(?:pending|awaiting|attente|a venir|en cours|en traitement|vorgemerkt|ausstehend|offen"
    r"|pendiente|pendente|attesa|auth?ori[sz]\w*|(?:on )?hold|held|scheduled|processing|openstaand"
    r"|ootel|venter|afventer|odotta\w*|oczekuj\w*|ceka(?:jic\w*|nju)?|beklemede|initiated"
    r"|bekliyor|w toku|cakajuc\w*|fuggoben|asteptare|vantande|obdelavi|laukiama|gaida"
    r"|afwachting|in progress"
    r"|in transit|in behandeling|in bearbeitung|in elaborazione|in corso|en proceso|w realizacji"
    r"|em processamento|da contabilizzare|under behandling|suspen\w*|sospes\w*"
    r"|(?:ge)?re[sz]er[vw]\w*|vara(?:us|ttu)|broneeri\w*|(?:ge)?blo(?:ck|kk?|qu|ccat)\w*|gesperrt"
    r"|retenid\w*|cativ\w*|un(?:booked|posted|settled|cleared|processed|confirmed|paid)"
    r"|nierozliczon\w*|nezauctovan\w*|void\w*|ann?ul\w*|cancel\w*|storn\w*|iptal|rechaz\w*"
    r"|recusad\w*|rejet\w*|reject\w*|refus\w*|rifiut\w*|declin\w*|denied|failed|echou\w*|echec"
    r"|abgelehnt|geweigerd|a[vf]vis\w*|odrzucon\w*|revert\w*|returned|retourne\w*|devuelt\w*"
    r"|devolvid\w*|zuruckge\w*|expired|cofniet\w*|zamitnut\w*|elutasit\w*|respins\w*"
    r"|kanseller\w*|avbrut\w*|odbijen\w*|geri alindi|tagasi lukatud)"
)
# Au début d'un titre seulement : « Découvert autorisé » et « Returned checks » parlent d'autre
# chose que d'opérations qui n'ont pas eu lieu.
_OPERATIONS = (
    r"(?:transactions?|operations?|mouvements?|payments?|paiements?|virements?|prelevements?|achats?"
    r"|umsatze|buchungen|movimientos|operaciones|movimenti|operazioni|transacoes|movimentos"
    r"|transacties|(?:par )?cartes?|card|bancaires?)"
)
_SECTION_NOT_DONE = re.compile(
    rf"(?:{_OPERATIONS} )*(?:pending|upcoming|scheduled|reverted|declined|cancell?ed|failed|a venir"
    r"|en attente|en cours|annule\w*|refuse\w*|rejete\w*|vorgemerkte?|ausstehende?|offene"
    r"|pendientes?|pendentes?|in attesa|in sospeso|openstaande?|in behandeling)\b"
)
_SAYS_DONE = re.compile(rf"\b{_DONE}\b")
_SAYS_NOT_DONE = re.compile(rf"\b(?:{_NOT_DONE}|{_NOT} {_DONE})\b")


def is_not_done(text: str) -> bool:
    """Vrai si un état dit que l'opération n'a pas eu lieu, ou pas encore.

    Args:
        text: « En attente », « Refusé », « Not booked »…
    """
    return _SAYS_NOT_DONE.search(simple_text(text)) is not None


def is_section_not_done(title: str) -> bool:
    """Vrai si un titre annonce des opérations qui n'ont pas eu lieu, ou pas encore.

    Args:
        title: « Opérations à venir », « Reverted from May 1 », « Vorgemerkte Umsätze »…
    """
    return _SECTION_NOT_DONE.match(simple_text(title)) is not None


def is_a_state(text: str) -> bool:
    """Vrai si un texte dit que l'opération a eu lieu, ou non.

    Args:
        text: « Umsatz gebucht », « En attente »… mais pas « avec Paul ».
    """
    return is_not_done(text) or _SAYS_DONE.search(simple_text(text)) is not None


def doubtful_states(states: Sequence[str]) -> Set[str]:
    """États d'un relevé qui ne disent pas si l'opération a eu lieu.

    Args:
        states: Celui de chaque opération, vide si rien n'est écrit.

    Returns:
        Ceux qu'Iris ne connaît pas, à côté d'un autre qu'elle connaît ou qui est écrit partout.
        Aucun si la colonne ne contient que des remarques, toutes différentes.
    """
    written = set(filter(None, states))
    unknown = {state for state in written if not is_a_state(state)}
    if unknown != written:
        return unknown
    usual = {state for state, count in Counter(states).items() if 2 * count >= len(states)}
    return unknown - usual if usual else frozenset()
