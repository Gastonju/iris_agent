"""Dit si l'argent entre ou sort, là où le relevé n'écrit ni signe ni sens.

Les mots le disent presque toujours : « RETRAIT », « SALAIRE », ou la rubrique « Virements reçus ».
Les soldes tranchent le reste : un seul choix mène au centime près de l'ancien au nouveau.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal

from modules.finance_tracker.entities.category import SPENDING, Category
from modules.finance_tracker.use_cases.category_rules import recognise
from modules.finance_tracker.use_cases.name_merchant import Means, Phrases, read_label
from shared.table_cells import simple_text

_ONE = Decimal(1)
# Des frais sortent, sauf s'ils sont rendus. Certains mots vont dans les deux sens : le salaire de
# la nourrice, une note de frais.
_IN, _OUT, _FEE, _EITHER = 1, -1, -2, 0
# Ce que dit le premier de ces mots l'emporte : « FRAIS SUR VIREMENT RECU » sort.
_SAID = Phrases(
    (
        (
            _IN,
            """
            recu, recue, recus, recues, received, received from, received money from, payment from,
            en votre faveur, a votre faveur, a vostro favore, a su favor, zu ihren gunsten,
            remise de cheque, remise de cheques, remise cheque, remise cheques, remise chq,
            remise cb, remise carte, remise cartes, remise especes, versement especes,
            versement d especes, depot, depot especes, depot dab, depot cheque, cash deposit,
            check deposit, cheque deposit, mobile deposit, deposit, direct deposit, direct dep,
            dir dep, salaire, salaires, salary, payroll, gehalt, lohn, nomina, stipendio, salaris,
            palk, gutschrift, uberweisungsgutschrift, ueberweisungsgutschrift, giro credit,
            bank giro credit, bareinzahlung, ingreso, ingreso efectivo, abono, accredito,
            versamento contanti, interets crediteurs, habenzinsen, zinsgutschrift, credit interest,
            interest earned, interest paid, cashback, mobile check deposit, versement gab,
            versement dab, versement guichet, depot gab, atm deposit, atm cash deposit,
            atm check deposit, commission recue, commissions recues, rejet prlv, rejet prelevement,
            rejet de prelevement, bank credit, bonifico da
            """,
        ),
        (
            _OUT,
            """
            retrait, retraits, retrait dab, withdrawal, withdrawals, cash withdrawal, geldautomat,
            bargeldauszahlung, barauszahlung, cajero, reintegro, prelievo, prelevamento, geldopname,
            geldautomaat, sularahaautomaat, interets debiteurs, sollzinsen, debit interest,
            interest charged, emis, emise, envoye, sent, sent to, sent money to, payment to,
            bill payment, echeance pret, echeance de pret, remboursement pret,
            remboursement de pret, remboursement credit, remboursement emprunt, remb pret,
            loan payment, loan repayment, mortgage payment, standing order, dauerauftrag,
            home depot, office depot, abono mensual, abono anual, abono transporte,
            abono transportes, abono gimnasio, bonifico a favore di, disposizione di bonifico
            """,
        ),
        (
            _FEE,
            """
            dab, gab, atm, atm withdrawal, frais, commission, commissions, cotisation, cotisations,
            agios, fee, fees, charge, charges, entgelt, gebuhr, gebuehr, comision, commissione
            """,
        ),
        (
            _EITHER,
            """
            note de frais, notes de frais, depot de garantie, salaire nounou, salaire nourrice,
            salaire menage, salaire garde, salaire employe, salaire assistante
            """,
        ),
    )
)
_SPENT = frozenset({Means.CARD, Means.DEBIT, Means.PURCHASE, Means.CHEQUE})

# Une rubrique n'a que ces mots-là. « Virements reçus » : le participe dit le sens, quoi que dise
# le reste.
_SECTIONS_DONE: Mapping[str, int] = {
    **dict.fromkeys("recu recue recus recues received incoming entrants eingehend".split(), 1),
    **dict.fromkeys("emis emise emises effectues effectuees sent outgoing sortants".split(), -1),
}
_SECTIONS: Mapping[str, int] = {
    **dict.fromkeys(
        """
        deposit deposits addition additions credit credits remise remises versement versements depot
        depots entree entrees encaissement encaissements refund refunds remboursement remboursements
        avoir avoirs interest gutschrift gutschriften eingange einnahmen ingresos abonos entrate
        accrediti bijgeschreven salaires revenus
        """.split(),
        1,
    ),
    **dict.fromkeys(
        """
        withdrawal withdrawals subtraction subtractions debit debits paid fee fees charge charges
        purchase purchases retrait retraits prelevement prelevements paiement paiements achat achats
        depense depenses sortie sorties frais cotisation cotisations commissions lastschrift
        lastschriften belastung belastungen ausgange ausgaben cargos pagos compras uscite addebiti
        afgeschreven
        """.split(),
        -1,
    ),
}
_IN_A_SECTION = frozenset(
    """
    and et und y e other others autre autres andere otros altri atm card cards carte cartes check
    checks cheque cheques electronic electroniques online mobile cash especes bank banking bancaire
    bancaires banque virement virements transfer transfers transaction transactions operation
    operations mouvement mouvements payment payments sepa instant instantanes permanent permanents
    par by de des du la le les vos your mes en euro euros eur usd gbp money service services debited
    credited compte account continued suite automatiques automatic divers daily interet interets
    zelle wire wires ach bizum
    """.split()
)
# Le nom d'une carte ne dit pas un sens : « Credit card payments ».
_CARDS = ("credit card", "debit card", "carte de credit", "carte de debit", "cartes de credit")

# Plus de lignes sans aucun mot connu, et les essais prendraient trop de temps.
_MOST_UNKNOWN = 16
# Un choix de sens qui tomberait juste par hasard doit rester vingt fois moins probable.
_LUCK = 20


def side_said_in(label: str) -> int:
    """Sens de l'argent d'après les mots d'un libellé.

    Args:
        label: Le libellé écrit par la banque.

    Returns:
        1 s'il entre, -1 s'il sort, 0 si aucun mot ne le dit : « VIR SEPA MARTIN ».
    """
    read = read_label(label)
    is_refund = Means.REFUND in read.means
    said = next((meanings[0] for *_, meanings in _SAID.find(read.words)), None)
    if said == _FEE:
        return _IN if is_refund else _OUT
    if said is not None:
        return said
    if is_refund:
        # « VIR REMBOURSEMENT PAUL » : la personne rend cet argent, ou Paul le lui rend.
        return _EITHER if read.means & {Means.TRANSFER, Means.DEBIT} else _IN
    if spent_by := _SPENT & read.means:
        # « VIR MARTIN FACTURE 118 » : la personne la paie, ou Martin lui paie la sienne.
        is_unsure = spent_by == {Means.PURCHASE} and Means.TRANSFER in read.means
        return _EITHER if is_unsure else _OUT
    received, spent = recognise(read, _ONE), recognise(read, -_ONE)
    if received is Category.INCOME:
        return 0 if spent in SPENDING else 1
    # « VIR MARTIN LOYER » : elle paie son loyer, ou un ami lui rend sa part.
    return -1 if spent in SPENDING and Means.TRANSFER not in read.means else 0


def side_of_section(title: str) -> int | None:
    """Sens de l'argent de toutes les opérations d'une rubrique.

    Args:
        title: « Virements reçus », « ATM & debit card withdrawals »…

    Returns:
        1 s'il entre, -1 s'il sort, 0 si elle ne le dit pas : « Chèques ». `None` si rien ne montre
        que c'est une rubrique.
    """
    plain = simple_text(title)
    for card in _CARDS:
        plain = plain.replace(card, "card")
    words = plain.split()
    done = {_SECTIONS_DONE[word] for word in words if word in _SECTIONS_DONE}
    sides = done or {_SECTIONS[word] for word in words if word in _SECTIONS}
    if not words or not all(
        word in _SECTIONS_DONE or word in _SECTIONS or word in _IN_A_SECTION for word in words
    ):
        return None
    return sides.pop() if len(sides) == 1 else 0


def choose_sides(amounts: Sequence[Decimal], said: Sequence[int], moved: Decimal) -> Sequence[int]:
    """Le seul choix de sens qui donne exactement ce mouvement.

    Un mot se trompe parfois : si tous ensemble ne tombent pas juste, un seul peut être de trop.
    Mais une opération qui manque ferait le même écart : la personne dira le sens de celui-là.

    Args:
        amounts: Les montants, tous positifs.
        said: Ce que disent les mots de chacun : 1, -1, ou 0.
        moved: De combien ces montants ont changé le solde.

    Returns:
        1 ou -1 pour chacun, 0 pour celui dont le mot se trompe peut-être. Vide si aucun choix ne
        convient, ou si plusieurs conviennent.
    """
    unknown = [at for at, side in enumerate(said) if not side]
    left = moved - sum((a * side for a, side in zip(amounts, said, strict=True)), Decimal(0))
    whole = sum((amounts[at] for at in unknown), Decimal(0))
    if whole and abs(left) == whole:
        # Tout sort, ou tout entre : aucun autre choix ne va aussi loin.
        return [side or (1 if left > 0 else -1) for side in said]
    if len(unknown) > _MOST_UNKNOWN:
        return ()
    sides = list(said)
    if not unknown:
        wrong = [at for at, side in enumerate(said) if left == -2 * side * amounts[at]]
        if left and len(wrong) != 1:
            return ()
        for at in wrong if left else ():
            sides[at] = 0
        return sides
    smallest = min((_ONE.scaleb(_exponent(amount)) for amount in amounts), default=_ONE)
    choices = _signed_sums([amounts[at] for at in unknown]).get(left, ())
    if len(choices) != 1 or 2 ** len(unknown) * _LUCK > sum(amounts, Decimal(0)) / smallest:
        return ()
    for rank, at in enumerate(unknown):
        sides[at] = 1 if choices[0] >> rank & 1 else -1
    return sides


def _exponent(amount: Decimal) -> int:
    exponent = amount.as_tuple().exponent
    return exponent if isinstance(exponent, int) else 0


def _signed_sums(amounts: Sequence[Decimal]) -> Mapping[Decimal, tuple[int, ...]]:
    """Chaque somme possible, et les choix qui la donnent, deux au plus : un bit par montant."""
    sums: dict[Decimal, tuple[int, ...]] = {Decimal(0): (0,)}
    for rank, amount in enumerate(amounts):
        following: dict[Decimal, tuple[int, ...]] = {}
        for total, choices in sums.items():
            for side, bit in ((amount, 1 << rank), (-amount, 0)):
                both = (*following.get(total + side, ()), *(choice | bit for choice in choices))
                following[total + side] = both[:2]
        sums = following
    return sums
