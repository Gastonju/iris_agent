"""Le classement des opérations sur le PC : marchands, mots reconnus, virements entre comptes.

Tous les libellés sont inventés, écrits à la façon des banques de chaque pays.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from itertools import accumulate

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.ledger import Correction, Ledger
from modules.finance_tracker.entities.operation import Account, Operation
from modules.finance_tracker.use_cases.category_rules import _CARD_BILLS, _FLOORS
from modules.finance_tracker.use_cases.classify import classify, list_unsorted
from modules.finance_tracker.use_cases.name_merchant import (
    merchant_of,
    read_label,
    readable_name,
)
from shared.bookkeeping import UnsortedMerchant
from tests._finance import MAIN, SAVINGS, TODAY, ledger, operation

_DOLLARS = Account("usd", "Compte en dollars", "USD")


def _category(label: str, amount: str, **changes: object) -> Category:
    return classify(ledger(operation(TODAY, label, amount, key="o"), **changes))["o"]


@pytest.mark.parametrize(
    ("first", "second", "merchant"),
    [
        (
            "CARTE 12/12/26 CARREFOUR CITY PARIS 11 CB*1234",
            "CARTE 19/12/26 CARREFOUR CITY PARIS 11 CB*1234",
            "carrefour city paris",
        ),
        (
            "FACTURE CARTE DU 121226 CHEZ LULU LYON CARTE 4974XXXXXXXX1234",
            "FACTURE CARTE DU 030127 CHEZ LULU LYON CARTE 4974XXXXXXXX1234",
            "chez lulu lyon",
        ),
        (
            "PRLV SEPA FREE MOBILE ECH/121226 ID EMETTEUR/FR63ZZZ459654 MDT/FM-12345678-1",
            "PRLV SEPA FREE MOBILE ECH/120127 ID EMETTEUR/FR63ZZZ459654 MDT/FM-12345678-1",
            "free mobile",
        ),
        ("VIR LOYER NOVEMBRE 2026", "VIR LOYER MARS 2027", "loyer"),
        # Celui qui encaisse n'est pas le marchand.
        ("CARTE 12/12/26 SUMUP *CHEZ LULU", "CARTE 19/12/26 CHEZ LULU", "chez lulu"),
        ("CARTE SQ *CHEZ LULU", "CARTE ZETTLE_*CHEZ LULU", "chez lulu"),
        ("PRLV PAYPAL EUROPE 4512", "PRLV SEPA PAYPAL EUROPE", "paypal europe"),
        # Derrière un prélèvement, un code change à chaque fois.
        (
            "PRLV SEPA CLUB MIRLITON - Port-Vert 123456789012345 -5KxRt3ab",
            "PRLV SEPA CLUB MIRLITON - Port-Vert MIR-05-20260512 -12KqZbTu",
            "club mirliton port vert",
        ),
        ("PRLV SEPA LILI PRELEV123 --123456", "PRLV SEPA LILI PRELEV124", "lili"),
        # Un nom suivi d'une date reste un nom, et ces deux-là restent différents.
        ("PRLV SEPA CLUB JUDO2026", "PRLV SEPA CLUB JUDO2027", "club judo"),
        ("PRLV SEPA CREDIT AUTO-20260512", "PRLV SEPA CREDIT AUTO", "credit auto"),
        # Ailleurs qu'en prélèvement, un code peut être le nom.
        ("CARTE CLUB 5KxRt3ab", "CARTE 12/12 CLUB 5KxRt3ab", "club kxrt"),
        # Collé au nom, il en fait partie : le numéro d'un magasin.
        ("PRLV LIDL1234", "PRLV SEPA LIDL 4321", "lidl"),
        ("VIR SEPA MARTIN PAUL REF : 2026-ABC-12", "VIR INST MARTIN PAUL", "martin paul"),
        (
            "Kartenzahlung REWE SAGT DANKE. 12345//BERLIN/DE 2026-12-12T12:34:56",
            "REWE SAGT DANKE. 98765//BERLIN/DE 2027-01-03T09:04:06",
            "rewe berlin",
        ),
        ("Kaardimakse RIMI TALLINN 12.12.2026", "RIMI TALLINN (Kaardimakse) 1234", "rimi tallinn"),
        (
            "CARD PAYMENT TO TESCO STORES 9876 ON 14 DEC",
            "CARD PAYMENT TO TESCO STORES 1234 ON 3 JAN 2027",
            "tesco stores",
        ),
        ("H & M 054 LYON", "CARTE H&M 123 LYON", "h&m lyon"),
        ("Carte Café de la Gare", "CARTE CAFE DE LA GARE", "cafe de la gare"),
        # Le change d'un achat à l'étranger n'est pas une partie du nom.
        (
            "CARTE 12/12/26 CHEZ LULU CB*1234 350,00 CZK / 1 euro = 24,310000000",
            "CARTE 19/12/26 CHEZ LULU CB*1234 1250000,00 VND / 1 euro 28000,500000000",
            "chez lulu",
        ),
        ("CARTE LIDL1234 GRENOBLE", "CARTE LIDL 9876 GRENOBLE", "lidl grenoble"),
        ("To Paul Martin", "Payment from Paul Martin", "paul martin"),
        # Jan est un prénom, puis un mois.
        ("VIR JAN DE VRIES 12 JAN 2027", "VIR JAN DE VRIES 12 FEB 2027", "jan de vries"),
    ],
)
def test_labels_of_one_merchant_have_the_same_name(first: str, second: str, merchant: str) -> None:
    assert merchant_of(first) == merchant_of(second) == merchant


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("VIR SEPA MARTIN PAUL", "VIR SEPA DURAND ANNE"),
        ("VIR SEPA MARTIN PAUL", "VIR SEPA MARTIN ANNE"),
        ("CARTE CARREFOUR CITY PARIS", "CARTE CARREFOUR MARKET PARIS"),
        ("CARTE CHEZ LULU", "CARTE CHEZ LILI"),
        ("PRLV SEPA FREE", "PRLV SEPA FREE MOBILE"),
        ("CARTE UBER", "CARTE UBER EATS"),
        ("Überweisung über Müller", "Überweisung Uber Müller"),
        ("CARTE G20 PARIS", "CARTE PARIS"),
    ],
)
def test_two_merchants_are_never_one(first: str, second: str) -> None:
    assert merchant_of(first) != merchant_of(second)
    assert merchant_of(first) and merchant_of(second)


@pytest.mark.parametrize(
    "label",
    [
        "",
        "   ",
        "***",
        "12/12/2026",
        "CB",
        "CARTE 12/12/26",
        "CARTE X1234 4974XXXXXXXX1234",
        "PAIEMENT PAR CARTE",
        "VIR SEPA 12345",
        "PRLV SEPA 12345 SARL",
        "CHEQUE N° 1234567",
        "Kartenzahlung 12.12.2026",
        "Top-Up by *1234",
        "X" * 200,
    ],
)
def test_a_label_without_a_name_names_nobody(label: str) -> None:
    assert merchant_of(label) == ""
    assert readable_name(label) == ""


def test_a_very_long_label_keeps_its_name() -> None:
    assert merchant_of(("CARTE 12/12 BOULANGERIE DU PORT " * 9)[:200]) == "boulangerie du port"


@pytest.mark.parametrize(
    ("label", "name"),
    [
        ("PRLV SEPA L'ORANGE BLEUE 12/2026 REF 1234", "L'ORANGE BLEUE"),
        ("CARTE NETFLIX.COM 866-579-7172", "NETFLIX.COM"),
        ("Carte 12/12 Café de la Gare", "Café de la Gare"),
        ("CARTE H & M LYON", "H&M LYON"),
        ("VIR SEPA JEAN-PAUL MARTIN", "JEAN-PAUL MARTIN"),
    ],
)
def test_the_name_shown_is_written_as_the_bank_does(label: str, name: str) -> None:
    assert readable_name(label) == name


@given(st.text(max_size=200))
@settings(max_examples=300, deadline=None)
def test_any_text_can_be_read(label: str) -> None:
    read = read_label(label)
    assert read.merchant == merchant_of(label)
    assert bool(readable_name(label)) == bool(read.merchant)
    assert _category(label, "-1") in Category


_SPENT: dict[Category, list[str]] = {
    Category.GROCERIES: [
        "CARTE 12/12/26 CARREFOUR CITY PARIS 11 CB*1234",
        "PAIEMENT CB 1512 LIDL 1234 LYON",
        "CB E.LECLERC 14/12",
        "CARTE LECLERC RENNES",
        "CARTE ARTISAN BOULANGER DUPONT",
        "CARTE CARREFOUR CITY RUE DU DOCTEUR ROUX",
        "Kartenzahlung REWE SAGT DANKE. 12345//Berlin/DE",
        "COMPRA TARJ. MERCADONA VALENCIA",
        "PAGAMENTO POS ESSELUNGA MILANO",
        "BEA, Betaalpas ALBERT HEIJN 1234,PAS123",
        "BANCONTACT DELHAIZE GENT",
        "Kaardimakse SELVER ABC TALLINN",
        "CARD PAYMENT TO SAINSBURY'S",
        "CHECKCARD 1212 TRADER JOE'S #123",
    ],
    Category.HOUSING: [
        "VIR LOYER DECEMBRE",
        "PRLV SEPA EDF CLIENTS PARTICULIERS",
        "PRLV TOTALENERGIES",
        "PRLV VEOLIA EAU",
        "Dauerauftrag Miete Dezember",
        "Lastschrift Stadtwerke München",
        "RECIBO IBERDROLA CLIENTES",
        "BONIFICO AFFITTO DICEMBRE",
        "OVERBOEKING HUUR DECEMBER",
        "Otsekorraldus Eesti Energia AS",
        "STANDING ORDER RENT",
        "ACH DEBIT CON EDISON",
    ],
    Category.TRANSPORT: [
        "CARTE SNCF VOYAGEURS",
        "CARTE SNCF BILLETTERIE",
        "ABONNEMENT SNCF",
        "CARTE TOTAL 1234",
        "CARTE STATION U LYON",
        "CARTE INTERMARCHE DAC",
        "CARTE PARKING CARREFOUR",
        "CARTE GARAGE DU CARREFOUR",
        "CARTE UBER TRIP",
        "Kartenzahlung DB Vertrieb GmbH",
        "COMPRA TARJ. RENFE VIAJEROS",
        "PAGAMENTO POS TRENITALIA",
        "Kaardimakse BOLT.EU/O/2612",
        "TFL TRAVEL CH",
        "MTA*NYCT PAYGO NEW YORK",
    ],
    Category.OUTINGS: [
        "CARTE BRASSERIE DU PORT",
        "CARTE MC DONALD'S LYON",
        "CARTE UBER EATS PARIS",
        "CARTE CINEMA DU PORT",
        "CARTE ACCOR ARENA",
        "CARTE IKEA RESTAURANT",
        "Kartenzahlung Gasthaus zur Post",
        "PAGAMENTO POS TRATTORIA DA GINO",
        "Kaardimakse KOHVIK MOON",
        "CARD PAYMENT TO WETHERSPOON",
    ],
    Category.SHOPPING: [
        "CARTE AMZN MKTP FR*AB12C3D45",
        "CARTE FNAC LYON",
        "CARTE H & M LYON",
        "CARTE ACTION 1234 LYON",
        "CARTE BOULANGER 12",
        "COMPRA EN EL CORTE INGLES",
        "PURCHASE AUTHORIZED ON 12/12 TARGET T-1234",
    ],
    Category.SUBSCRIPTIONS: [
        "PAYPAL *SPOTIFY",
        "CARTE APPLE.COM/BILL",
        "CARTE AMAZON PRIME FR",
        "PRLV SEPA FREE",
        "PRLV SEPA ORANGE",
        "PRLV SEPA SFR",
        "PRLV SEPA BASIC FIT FRANCE",
        "PRLV SEPA MIRLITON FITNESS PORT-VERT",
        "PRLV CROSSFIT DU PORT",
        "Lastschrift 1&1 Telecom GmbH",
        "RECIBO MOVISTAR",
        "INCASSO ZIGGO SERVICES",
        "Tele2 Eesti AS",
        "DIRECT DEBIT TV LICENCE",
    ],
    Category.HEALTH: [
        "CARTE PHARMACIE DU PORT",
        "CARTE CABINET DENTAIRE DU PORT",
        "CARTE CLINIQUE DU PORT",
        "Kartenzahlung Apotheke am Markt",
        "Kaardimakse APTEEK 1",
        "CARD PAYMENT TO BOOTS 1234",
        "CHECKCARD CVS/PHARMACY #1234",
    ],
    Category.EDUCATION: ["PRLV SEPA CNED", "CARTE AUTO ECOLE DU PORT", "VIR COLLEGEGELD 2026"],
    Category.TRAVEL: [
        "CARTE AIR FRANCE",
        "CARTE BOOKING.COM",
        "CARTE HOTEL DU PORT",
        "CARTE EUROPCAR LYON",
        "CARTE CAMPING DE LA PLAGE",
    ],
    Category.INSURANCE: [
        "PRLV SEPA MAIF",
        "PRLV MUTUELLE DU PORT",
        "Lastschrift HUK-COBURG",
        "INCASSO ZILVEREN KRUIS",
        "ACH DEBIT GEICO",
    ],
    Category.TAXES: [
        "PRLV SEPA DGFIP IMPOT",
        "AMENDE.GOUV ANTAI",
        "Finanzamt Berlin",
        "F24 AGENZIA ENTRATE",
        "BELASTINGDIENST",
        "MAKSU- JA TOLLIAMET",
        "DD COUNCIL TAX",
    ],
    Category.BANK_FEES: [
        "FRAIS DE TENUE DE COMPTE",
        "COTISATION CARTE VISA",
        "AGIOS 12/2026",
        "Kontoführungsentgelt",
        "COMISION MANTENIMIENTO",
        "CANONE MENSILE CONTO",
        "MONTHLY MAINTENANCE FEE",
    ],
    Category.CASH: [
        "RETRAIT DAB 1234",
        "CB RETRAIT DU 12/12",
        "RETRAIT 12/12 CARREFOUR LYON",
        "Bargeldauszahlung Geldautomat Sparkasse",
        "REINTEGRO CAJERO 1234",
        "PRELIEVO BANCOMAT 12/12",
        "Sularaha väljavõtmine automaadist",
        "ATM WITHDRAWAL 1234",
    ],
    Category.OTHER: [
        "VIR SEPA DON CROIX ROUGE",
        # Des dépenses courantes qui n'ont pas de catégorie à elles.
        "CARTE COIFFURE DU PORT",
        "CARTE BARBIER DU PORT",
        "CARTE TABAC DU CARREFOUR",
        "CARTE CLINIQUE VETERINAIRE DU PORT",
        "CARTE LA POSTE 123456",
        "CARTE SUMUP *SALON DE COIFFURE",
        "CARTE RELAY 1234 LYON",
        "CARTE UPS 1234 LYON",
        "CARTE DHL EXPRESS",
        # Une aide que l'organisme reprend.
        "PRLV SEPA CAF DU PORT",
        "Kartenzahlung Friseursalon Berlin",
        "TARJETA PELUQUERIA DEL PUERTO",
    ],
    Category.INTERNAL: [
        "VIR LIVRET A",
        "VIR EPARGNE",
        "VIR SEPA TRADE REPUBLIC",
        "VIR INST BOURSE DIRECT",
        "ACHAT COMPTANT TOTALENERGIES",
        "Umbuchung Tagesgeldkonto",
        "Exchanged to USD",
    ],
    Category.TO_SORT: [
        # Des personnes, pas des enseignes.
        "VIR MARTIN PAUL",
        "VIR LECLERC ANNE",
        "VIR HILTON ANNE",
        "VIR MARTIN PAUL RESTAURANT",
        "Überweisung an Paul Müller",
        "BIZUM A JUAN",
        # Un mot connu, mais pas dans ce sens.
        "CARTE LE GARAGE",
        "CARTE ORANGE PRESSEE",
        "CARTE MAIRIE D ORANGE",
        "CARTE BONNE ACTION",
        "CARTE RETRAIT COLIS DU PORT",
        "CARTE RETRAIT EN MAGASIN DU PORT",
        "CB RETRAIT EN MAGASIN DU PORT",
        "CARTE VAULT ESCALADE",
        "CARTE MUSTER AG ZUERICH SFR 20.00",
        "VIR CAISSE D EPARGNE",
        "VIR SALAIRE NOUNOU",
        "Bike Rent Barcelona",
        "TRANSFER POCKET MONEY PAUL",
        "ACHAT TOTAL 12",
        "COMPRA REPSOL 12",
        # Le début d'un mot n'est pas ce mot.
        "CARTE TOTALEMENT FLEURS",
        "CARTE ACTIONNAIRE DU PORT",
        "CARTE ORANGERIE DU PARC",
        "CARTE BARRIERE DU PORT",
        "CARTE BOLTON CHAUSSEURS",
        # Deux sens possibles.
        "CARTE HOTEL RESTAURANT DU PORT",
        "CARTE BAR TABAC LE BALTO",
        # Rien ne le dit.
        "CARTE LE PETIT MARCHE",
        "CARTE SUMUP *CHEZ LULU",
        "CARTE DR MARTIN",
        "PRLV SEPA PAYPAL EUROPE SARL",
        "BOLLETTA TIM",
        "VENMO PAYMENT 1234",
        "CHEQUE 1234567",
        "",
    ],
}
_RECEIVED: dict[Category, list[str]] = {
    Category.INCOME: [
        "VIR SEPA SALAIRE ACME",
        "VIR SALAIRE RESTAURANT DU PORT",
        "VIR SEPA RECU CAF DU RHONE",
        "VIR SEPA CROUS BOURSE",
        "VIR AGIRC ARRCO RETRAITE",
        "INTERETS LIVRET A",
        "Gutschrift Gehalt Dezember",
        "NOMINA DICIEMBRE EMPRESA",
        "STIPENDIO DICEMBRE",
        "SALARIS DECEMBER",
        "TÖÖTASU detsember",
        "BGC SALARY ACME LTD",
        "PAYROLL ACME INC DIRECT DEP",
        "HMRC CHILD BENEFIT",
    ],
    # De l'argent rendu diminue la dépense.
    Category.HEALTH: ["VIR CPAM DU RHONE", "VIR MUTUELLE DU PORT"],
    Category.TAXES: ["VIR DGFIP REMB IMPOT REVENU", "IRS TREAS 310 TAX REF"],
    Category.SHOPPING: ["CARTE AMAZON EU SARL", "REMBOURSEMENT AMAZON EU SARL", "AVOIR ZARA"],
    Category.HOUSING: ["REJET PRLV LOYER", "VIR REMBOURSEMENT TROP PAYE EDF"],
    Category.INSURANCE: ["REJET PRLV MUTUELLE DU PORT"],
    Category.INTERNAL: ["VIR LIVRET A", "VIR DEGIRO"],
    # Peut-être un remboursement, peut-être un salaire.
    Category.TO_SORT: [
        "VIR MARTIN PAUL",
        "VIR LOYER MARTIN",
        "AMAZON EU SARL",
        "Uber Payments BV",
        "VIR RESTAURANT DU PORT",
        "VIR DIRECTION REGIONALE DES FINANCES PUBLIQUES",
        "REMISE CHEQUE 1234567",
        "",
    ],
}


@pytest.mark.parametrize(
    ("label", "amount", "category"),
    [
        (label, amount, category)
        for amount, expected in (("-20", _SPENT), ("20", _RECEIVED))
        for category, labels in expected.items()
        for label in labels
    ],
)
def test_a_label_goes_where_a_person_would_put_it(
    label: str, amount: str, category: Category
) -> None:
    assert _category(label, amount) is category


@pytest.mark.parametrize(
    "label", ["CARTE CAFÉ DE LA GARE", "carte cafe de la gare", "Carte Cafe\u0301 De La Gare"]
)
def test_accents_and_capitals_change_nothing(label: str) -> None:
    assert _category(label, "-3") is Category.OUTINGS


def test_every_rule_can_be_reached_and_none_contradicts_another() -> None:
    for tables in _FLOORS:
        for when, table in tables:
            known: dict[str, Category] = {}
            for category, phrases in table.items():
                for phrase in phrases.split(","):
                    words = tuple(phrase.split())
                    assert words, f"une virgule de trop dans {when}, {category}"
                    # « tele2 » ne serait jamais trouvé : le lecteur en fait deux mots.
                    assert read_label(phrase).words == words
                    assert known.setdefault(" ".join(words), category) is category


def test_every_way_to_name_a_card_bill_can_be_found() -> None:
    for phrase in _CARD_BILLS.split(","):
        assert read_label(phrase).words == tuple(phrase.split()) != ()


def test_a_correction_holds_for_the_merchant_and_only_for_it() -> None:
    book = ledger(
        operation(date(2026, 12, 3), "CARTE 03/12 CHEZ LULU LYON", "-12", key="first"),
        operation(date(2026, 12, 9), "CARTE 09/12 CHEZ LULU LYON", "-15", key="second"),
        operation(date(2026, 12, 9), "CARTE 09/12 CHEZ LILI LYON", "-15", key="other"),
        corrections=(Correction("chez lulu lyon", Category.OUTINGS),),
    )
    assert classify(book) == {
        "first": Category.OUTINGS,
        "second": Category.OUTINGS,
        "other": Category.TO_SORT,
    }


def test_the_person_decides_before_the_words() -> None:
    learned = (Correction("carrefour lyon", Category.HOUSING),)
    label = "CARTE 12/12 CARREFOUR LYON"
    assert _category(label, "-9") is Category.GROCERIES
    assert _category(label, "-9", corrections=learned) is Category.HOUSING
    line = operation(TODAY, label, "-9", key="o", choice=Category.TRAVEL)
    assert classify(ledger(line, corrections=learned)) == {"o": Category.TRAVEL}


def test_a_merchant_learned_as_income_only_earns_when_money_comes_in() -> None:
    learned = (Correction("boulangerie du port", Category.INCOME),)
    label = "VIR BOULANGERIE DU PORT"
    assert _category(label, "900", corrections=learned) is Category.INCOME
    # Ce qui sort reste classé comme avant : par les mots, ou par ce qui a été appris d'autre.
    bread = "CARTE BOULANGERIE DU PORT"
    for paid in (label, bread):
        assert _category(paid, "-2", corrections=learned) is _category(paid, "-2")
    assert _category(bread, "-2") is Category.GROCERIES
    both = (*learned, Correction("boulangerie du port", Category.OUTINGS))
    for corrections in (both, both[::-1]):
        assert _category(label, "900", corrections=corrections) is Category.INCOME
        assert _category(bread, "-2", corrections=corrections) is Category.OUTINGS


def test_a_label_without_a_name_learns_nothing() -> None:
    learned = (Correction("", Category.GROCERIES),)
    assert _category("CHEQUE 1234567", "-9", corrections=learned) is Category.TO_SORT


def _pair(out: str, back: str, days: int = 0, arrival: str = "100") -> list[Category]:
    """Catégories d'une sortie de 100 € du compte courant, et d'une entrée sur le livret."""
    book = ledger(
        operation(TODAY, out, "-100", key="out"),
        operation(TODAY + timedelta(days=days), back, arrival, account="savings", key="back"),
    )
    return list(classify(book).values())


@pytest.mark.parametrize(
    ("out", "back", "days"),
    [
        ("VIR SEPA DURAND ANNE", "VIR SEPA DURAND ANNE", 0),
        ("VIR MA BANQUE", "VIR DURAND ANNE", 4),
        ("VIR MA BANQUE", "VIR DURAND ANNE", -4),
        # Un seul des deux parle de virement.
        ("VIR MA BANQUE", "Durand Anne", 1),
        ("Durand Anne", "Payment from Durand Anne", 1),
        ("COMPTE COURANT", "VIREMENT RECU", 1),
        # Recharger un compte par carte n'est pas un achat.
        ("CARTE REVOLUT**1234*", "Top-Up by *1234", 0),
        # Le même virement, vers le compte commun d'où part le vrai loyer.
        ("VIR DURAND ANNE LOYER", "VIR DURAND ANNE LOYER", 1),
        ("Umbuchung", "Gutschrift Durand Anne", 2),
        ("TRASPASO CUENTA", "TRASPASO CUENTA", 0),
        ("GIROCONTO", "BONIFICO DURAND ANNE", 1),
        ("OVERBOEKING DURAND", "OVERBOEKING DURAND", 1),
        ("Ülekanne Durand", "Ülekanne Durand", 1),
        ("FASTER PAYMENT A DURAND", "FASTER PAYMENT A DURAND", 0),
    ],
)
def test_a_transfer_between_ones_accounts_is_internal(out: str, back: str, days: int) -> None:
    assert _pair(out, back, days) == [Category.INTERNAL, Category.INTERNAL]


@pytest.mark.parametrize(
    ("out", "back", "days", "arrival"),
    [
        # Trop loin, ou pas le même montant.
        ("VIR MA BANQUE", "VIR DURAND ANNE", 6, "100"),
        ("VIR MA BANQUE", "VIR DURAND ANNE", -5, "100"),
        ("VIR MA BANQUE", "VIR DURAND ANNE", 0, "100.01"),
        # Une dépense sur un compte, un ami qui rembourse sur l'autre.
        ("CARTE RESTAURANT DU PORT", "VIR MARTIN PAUL", 0, "100"),
        ("RESTAURANT DU PORT", "VIR MARTIN PAUL", 0, "100"),
        ("CARTE CHEZ LULU", "VIR MARTIN PAUL", 0, "100"),
        ("CHEZ LULU", "VIR MARTIN PAUL", 0, "100"),
        ("PRLV SEPA CHEZ LULU", "VIR MARTIN PAUL", 0, "100"),
        # Même au même nom : on ne se paie pas soi-même par carte ou par prélèvement.
        ("PRLV SEPA DURAND ANNE", "VIR DURAND ANNE", 0, "100"),
        ("CARTE DURAND ANNE", "VIR DURAND ANNE", 0, "100"),
        ("ACHAT DURAND ANNE", "VIR DURAND ANNE", 0, "100"),
        ("CHEQUE 1234567", "VIR MARTIN PAUL", 0, "100"),
        ("VIR LOYER AGENCE DU PORT", "VIR MARTIN PAUL", 0, "100"),
        ("VIR MARTIN PAUL", "REMBOURSEMENT CHEZ LULU", 0, "100"),
        ("VIR MARTIN PAUL", "REMISE CHEQUE 1234567", 0, "100"),
        # Aucun des deux ne parle de virement.
        ("Durand Anne", "Durand Anne", 0, "100"),
        # Une carte qu'Iris ne suit pas, et un ami qui rend la même somme sur un autre compte.
        ("PRLV SEPA AMERICAN EXPRESS", "VIR MARTIN PAUL", 0, "100"),
        ("AMERICAN EXPRESS", "VIR SALAIRE ACME", 0, "100"),
        ("AMERICAN EXPRESS", "REMISE CHEQUE 1234567", 0, "100"),
        ("CHEQUE 1234567", "VIR RECU", 0, "100"),
        # Un achat fait avec la carte.
        ("CREDIT CARD PURCHASE ZORGLUB", "VIR RECU", 0, "100"),
        ("CREDIT CARD CARREFOUR", "VIR RECU", 0, "100"),
    ],
)
def test_a_coincidence_is_not_a_transfer(out: str, back: str, days: int, arrival: str) -> None:
    assert Category.INTERNAL not in _pair(out, back, days, arrival)


# Le même paiement d'une carte de crédit, écrit par le compte d'où il part, puis par la carte.
_CARD_PAYMENTS = [
    ("PRLV SEPA AMERICAN EXPRESS CARTE-FRANCE", "PRELEVEMENT AUTOMATIQUE ENREGISTRE-MERCI"),
    ("PRLV SEPA ZORGLUB FINANCE", "VOTRE REGLEMENT, MERCI"),
    ("CHEQUE 1234567", "PAIEMENT - MERCI"),
    ("KREDITKARTENABRECHNUNG", "EINZUG DES RECHNUNGSBETRAGES"),
    ("LASTSCHRIFT ZORGLUB BANK", "ZAHLUNG/ÜBERWEISUNG ERHALTEN BESTEN DANK"),
    ("LIQUIDACION TARJETAS", "SU PAGO, GRACIAS"),
    ("ADDEBITO CARTA DI CREDITO", "PAGAMENTO RICEVUTO - GRAZIE"),
    ("INCASSO INT CARD SERVICES", "GEINCASSEERD VORIG SALDO"),
    ("DIRECT DEBIT BARCLAYCARD", "PAYMENT, THANK YOU"),
    # La carte d'un magasin.
    ("DIRECT DEBIT TESCO BANK CREDIT CARD", "DIRECT DEBIT PAYMENT - THANK YOU"),
    ("CHASE CREDIT CRD AUTOPAY PPD ID: 4760039224", "AUTOMATIC PAYMENT - THANK YOU"),
    ("AMERICAN EXPRESS ACH PMT", "ONLINE PAYMENT - THANK YOU"),
    ("DISCOVER E-PAYMENT 1234", "INTERNET PAYMENT - THANK YOU"),
    ("CREDIT CARD PAYMENT VISA", "PAYMENT - THANK YOU / PAIEMENT - MERCI"),
    ("PAYMENT VISA CARD 1234", "PAYMENT RECEIVED THANK YOU"),
]


@pytest.mark.parametrize(
    ("out", "back"),
    [
        *_CARD_PAYMENTS,
        # La carte ne remercie pas.
        ("RELEVE DIFFERE CARTE 4978****1234", "PRELEVEMENT"),
        ("BARCLAYCARD", "PAYMENT RECEIVED"),
        # Un nom devant, comme dans un virement : l'autre moitié lève le doute.
        ("DD AMERICAN EXPRESS", "AMERICAN EXPRESS PAYMENT RECEIVED THANK YOU"),
    ],
)
def test_paying_a_card_iris_follows_is_neither_spent_nor_received(out: str, back: str) -> None:
    for days in (-2, 0, 3):
        assert _pair(out, back, days) == [Category.INTERNAL, Category.INTERNAL]


@pytest.mark.parametrize(("out", "back"), _CARD_PAYMENTS)
def test_half_of_a_card_payment_says_what_it_can(out: str, back: str) -> None:
    # Sans la carte, ses achats sont inconnus : ce que l'on paie est bien dépensé.
    assert _category(out, "-100") is not Category.INTERNAL
    # Sans le compte, ce que la carte reçoit n'est pas un revenu.
    assert _category(back, "100") is Category.INTERNAL
    # Un paiement refusé, que la carte reprend.
    assert _category(back, "-100") is not Category.INTERNAL


def test_thanks_from_a_client_are_not_those_of_a_card() -> None:
    for label in ("DUPONT SARL PAYMENT THANK YOU", "VIR DUPONT SARL REGLEMENT MERCI"):
        assert _category(label, "100") is Category.TO_SORT


def test_a_purchase_of_the_same_amount_does_not_pay_the_card() -> None:
    found = [Category.TO_SORT, Category.INTERNAL]
    assert _pair("CARTE CHEZ LULU", "VOTRE REGLEMENT, MERCI") == found
    assert _pair("VIR LOYER AGENCE DU PORT", "VOTRE REGLEMENT, MERCI")[0] is Category.HOUSING


def test_a_card_bill_never_takes_the_arrival_of_a_transfer() -> None:
    # Iris suit le livret, mais pas la carte.
    book = ledger(
        operation(TODAY, "PRLV SEPA AMERICAN EXPRESS", "-100", key="bill"),
        operation(TODAY - timedelta(days=1), "VIR MA BANQUE", "-100", key="own"),
        operation(TODAY, "VIR RECU", "100", account="savings", key="back"),
    )
    assert classify(book) == {
        "bill": Category.TO_SORT,
        "own": Category.INTERNAL,
        "back": Category.INTERNAL,
    }


def test_a_salary_does_not_vanish_when_the_same_amount_leaves_elsewhere() -> None:
    assert _pair("VIR LIVRET A", "VIR SALAIRE ACME") == [Category.INTERNAL, Category.INCOME]


def test_a_transfer_needs_two_known_accounts() -> None:
    out = operation(TODAY, "VIR DURAND ANNE", "-100", key="out")
    for account in ("main", "inconnu"):
        back = operation(TODAY, "VIR DURAND ANNE", "100", account=account, key="back")
        assert classify(ledger(out, back)) == {"out": Category.TO_SORT, "back": Category.TO_SORT}


def _exchange(out: str, back: str, days: int = 0, *others: Operation) -> set[str]:
    """Ce qui est vu comme un virement de 100 € vers le compte en dollars."""
    book = ledger(
        operation(TODAY, out, "-100", key="out"),
        operation(TODAY + timedelta(days=days), back, "108.20", account="usd", key="back"),
        *others,
        accounts=(MAIN, SAVINGS, _DOLLARS),
    )
    return {key for key, found in classify(book).items() if found is Category.INTERNAL}


@pytest.mark.parametrize(
    ("out", "back", "days"),
    [
        ("VIR SEPA DURAND ANNE", "TRANSFER FROM DURAND ANNE", 3),
        ("VIR DURAND ANNE", "VIR DURAND ANNE", -3),
        ("VIR VERS COMPTE DOLLARS", "VIR DEPUIS COMPTE EUROS", 0),
        ("CHANGE EUR/USD", "CHANGE EUR/USD", 0),
        ("Converted 100.00 EUR to 108.20 USD", "Converted 100.00 EUR to 108.20 USD", 0),
    ],
)
def test_a_sure_transfer_between_two_currencies_is_internal(out: str, back: str, days: int) -> None:
    assert _exchange(out, back, days) == {"out", "back"}


@pytest.mark.parametrize(
    ("out", "back", "days"),
    [
        ("VIR DURAND ANNE", "TRANSFER FROM DURAND ANNE", 4),
        # Un ami payé en euros, un client qui paie en dollars : aucun montant ne les départage.
        ("VIR MARTIN PAUL", "TRANSFER FROM ACME", 0),
        ("VIR MARTIN PAUL", "VIREMENT RECU", 0),
        ("VIR MARTIN PAUL", "ZELLE PAYMENT FROM PAUL", 0),
        ("VIR COMPTE EN DOLLARS", "VIREMENT RECU", 0),
        ("VIREMENT EMIS", "VIREMENT RECU", 0),
        # L'un des deux ne parle ni de virement ni de change, ou dit déjà à quoi il sert.
        ("CHEZ DURAND", "TRANSFER FROM DURAND", 0),
        ("CARTE DURAND ANNE", "TRANSFER FROM DURAND ANNE", 0),
        ("VIR LOYER DURAND ANNE", "TRANSFER FROM DURAND ANNE", 0),
    ],
)
def test_an_unsure_transfer_between_two_currencies_stays_to_sort(
    out: str, back: str, days: int
) -> None:
    assert _exchange(out, back, days) == set()


def test_two_answers_to_a_transfer_between_two_currencies_prove_nothing() -> None:
    label = "VIR DURAND ANNE"
    again = operation(TODAY, label, "54.10", account="usd", key="again")
    assert _exchange(label, label, 1, again) == set()
    sent_again = operation(TODAY, label, "-50", key="again")
    assert _exchange(label, label, 1, sent_again) == set()
    # Le même montant dans la même devise l'emporte.
    aside = operation(TODAY, label, "100", account="savings", key="aside")
    assert _exchange(label, label, 1, aside) == {"out", "aside"}


def test_one_arrival_answers_one_departure_the_closest() -> None:
    book = ledger(
        operation(date(2026, 12, 1), "VIR MA BANQUE", "-100", key="far"),
        operation(date(2026, 12, 3), "VIR MA BANQUE", "-100", key="close"),
        operation(date(2026, 12, 4), "VIR RECU", "100", account="savings", key="back"),
    )
    assert classify(book) == {
        "far": Category.TO_SORT,
        "close": Category.INTERNAL,
        "back": Category.INTERNAL,
    }


def _repeated(days: Sequence[int], delays: Sequence[int]) -> tuple[list[Operation], ...]:
    """Le même virement, parti ces jours-là et reçu après ces délais."""
    starts = [date(2026, 1, 5) + timedelta(days=day) for day in days]
    outs = [operation(day, "VIR MA BANQUE", "-100", key=f"out{day}") for day in starts]
    backs = [
        operation(day + timedelta(days=delay), "VIR RECU", "100", "savings", key=f"back{day}")
        for day, delay in zip(starts, delays, strict=True)
    ]
    return outs, backs


def test_a_weekly_transfer_received_four_days_later_is_never_forgotten() -> None:
    outs, backs = _repeated(range(0, 329, 7), [4] * 47)
    for lines in ((*outs, *backs), (*backs, *outs[::-1])):
        assert set(classify(ledger(*lines)).values()) == {Category.INTERNAL}
    # Le dernier n'est pas encore arrivé : c'est lui qui reste, pas celui de janvier.
    found = classify(ledger(*outs, *backs[:-1]))
    assert [key for key, kind in found.items() if kind is Category.TO_SORT] == [outs[-1].key]


@given(st.lists(st.tuples(st.integers(1, 9), st.integers(0, 5)), min_size=1, max_size=40))
def test_the_same_transfer_again_and_again_is_never_forgotten(
    steps: list[tuple[int, int]],
) -> None:
    days = list(accumulate(step for step, _ in steps))
    outs, backs = _repeated(days, [delay for _, delay in steps])
    assert set(classify(ledger(*outs, *backs)).values()) == {Category.INTERNAL}


def test_a_common_name_says_more_than_the_date() -> None:
    book = ledger(
        operation(date(2026, 12, 2), "VIR DURAND ANNE", "-100", key="own"),
        operation(date(2026, 12, 4), "VIR MARTIN PAUL", "-100", key="friend"),
        operation(date(2026, 12, 4), "VIR DURAND ANNE", "100", account="savings", key="back"),
    )
    assert classify(book) == {
        "own": Category.INTERNAL,
        "friend": Category.TO_SORT,
        "back": Category.INTERNAL,
    }


def test_what_the_person_said_holds_against_a_transfer() -> None:
    out = operation(TODAY, "VIR DURAND ANNE", "-100", key="out")
    back = operation(TODAY, "VIR DURAND ANNE", "100", account="savings", key="back")
    learned = (Correction("durand anne", Category.HOUSING),)
    found = classify(ledger(out, back, corrections=learned))
    assert found == {"out": Category.HOUSING, "back": Category.HOUSING}
    # Classé « entre mes comptes », un marchand entraîne l'autre moitié du virement.
    deposit = operation(TODAY, "VERSEMENT 12", "100", account="savings", key="back")
    learned = (Correction("durand anne", Category.INTERNAL),)
    found = classify(ledger(out, deposit, corrections=learned))
    assert found == {"out": Category.INTERNAL, "back": Category.INTERNAL}


def test_nothing_to_classify() -> None:
    assert classify(Ledger()) == {}
    zeros = [operation(TODAY, "VIR", "0", account, key=account) for account in ("main", "savings")]
    assert set(classify(ledger(*zeros)).values()) == {Category.TO_SORT}


def test_what_is_unsorted_is_listed_by_merchant_the_heaviest_first() -> None:
    book = ledger(
        operation(date(2026, 12, 9), "CARTE 09/12 CHEZ LULU", "-30", key="a2"),
        operation(date(2026, 12, 3), "CARTE 03/12 CHEZ LULU", "-12.50", key="a1"),
        operation(date(2026, 12, 9), "CARTE 09/12/26 CHEZ LULU", "-2", key="a3"),
        operation(date(2026, 12, 5), "VIR MARTIN PAUL", "80", key="b"),
        operation(date(2026, 12, 5), "CARTE LIDL", "-500", key="sorted"),
        operation(date(2026, 12, 6), "CHEQUE 1234567", "-20", key="c1"),
        operation(date(2026, 12, 7), "CHEQUE 7654321", "-20", key="c2"),
        operation(date(2026, 12, 7), "CARTE CHEZ LILI", "-900", account="usd", key="dollars"),
        accounts=(MAIN, _DOLLARS),
    )
    categories = classify(book)
    # 30 + 12,50 + 2. Le jour de la dernière a deux opérations : c'est la dernière ajoutée.
    assert list_unsorted(book, categories, "EUR") == (
        # Son nom, sans la date d'un seul de ses achats.
        UnsortedMerchant("b", "MARTIN PAUL", 1, Decimal(80), "EUR"),
        UnsortedMerchant("a3", "CHEZ LULU", 3, Decimal("-44.50"), "EUR"),
        # Deux chèques : rien ne dit qu'ils se ressemblent.
        UnsortedMerchant("c1", "CHEQUE 1234567", 1, Decimal(-20), "EUR"),
        UnsortedMerchant("c2", "CHEQUE 7654321", 1, Decimal(-20), "EUR"),
    )
    (dollars,) = list_unsorted(book, categories, "USD")
    assert (dollars.key, dollars.amount) == ("dollars", Decimal(-900))
    assert list_unsorted(book, categories, "GBP") == ()
    assert list_unsorted(Ledger(), {}, "EUR") == ()


def test_the_money_received_speaks_for_a_merchant_to_sort() -> None:
    book = ledger(
        operation(date(2026, 12, 1), "VIR ZORGLUB", "900", key="pay"),
        operation(date(2026, 12, 9), "CARTE ZORGLUB", "-45", key="order"),
    )
    # « Revenus » choisi sur sa ligne doit concerner l'argent reçu, pas le dernier achat.
    (merchant,) = list_unsorted(book, classify(book), "EUR")
    assert (merchant.key, merchant.count) == ("pay", 2)


def test_fifteen_thousand_operations_are_classified_at_once() -> None:
    labels = (
        "CARTE {0:%d/%m/%y} CARREFOUR CITY PARIS CB*{1}",
        "CARTE {0:%d/%m/%y} CHEZ LULU {1}",
        "PRLV SEPA EDF REF {1}",
        "VIR SEPA MARTIN PAUL {1}",
        "VIR DURAND ANNE",
    )
    operations = []
    for number in range(15_000):
        day = TODAY - timedelta(days=number % 1500)
        label = labels[number % len(labels)].format(day, number)
        amount = str(number % 89 - 60)
        account = "savings" if number % 3 else "main"
        operations.append(operation(day, label, amount, account, key=str(number)))
    start = time.monotonic()
    assert len(classify(ledger(*operations))) == 15_000
    assert time.monotonic() - start < 10


@pytest.mark.parametrize("per_day", [1, 5, 7_500])
def test_thousands_of_identical_transfers_do_not_freeze_iris(per_day: int) -> None:
    days = [TODAY - timedelta(days=n // per_day) for n in range(7_500)]
    outs = [operation(day, "VIR DURAND", "-10", key=f"out{n}") for n, day in enumerate(days)]
    backs = [
        operation(day + timedelta(days=1), "VIR MARTIN", "10", account="savings", key=f"back{n}")
        for n, day in enumerate(days)
    ]
    start = time.monotonic()
    found = classify(ledger(*outs, *backs))
    assert time.monotonic() - start < 10
    assert set(found.values()) == {Category.INTERNAL}
