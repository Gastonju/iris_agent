"""Relevés de compte entièrement inventés, à la forme de ceux qu'exportent de vraies banques.

Noms, numéros et montants n'existent pas. Ce que chaque relevé doit donner est calculé à la main,
opération par opération, jamais recopié du programme.
"""

from __future__ import annotations

import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.finance_tracker.entities.bank_statement import BalanceCheck

_RIGHT, _IMPOSSIBLE = BalanceCheck.RIGHT, BalanceCheck.IMPOSSIBLE


@dataclass(frozen=True)
class ExpectedPart:
    """Ce qu'un compte du relevé doit donner.

    Attributes:
        operations: Jour et montant, de la plus ancienne à la plus récente.
        name: Nom ou numéro du compte.
        currency: Devise, `None` si la banque ne l'écrit nulle part.
        check: Contrôle du solde.
        closing: Solde d'arrivée.
        closing_day: Son jour.
        skipped: Opérations en attente ou annulées.
    """

    operations: tuple[tuple[str, str], ...]
    name: str = ""
    currency: str | None = "EUR"
    check: BalanceCheck = _IMPOSSIBLE
    closing: str | None = None
    closing_day: str | None = None
    skipped: int = 0


@dataclass(frozen=True)
class BankFile:
    """Un relevé et ce qu'il doit donner."""

    text: str
    parts: tuple[ExpectedPart, ...]
    encoding: str = "utf-8"


# ─── France ───────────────────────────────────────────────────────────────────

# Le solde actuel est répété sur chaque ligne, avec un point quand les montants ont une virgule.
BOURSORAMA = BankFile(
    "dateOp;dateVal;label;category;categoryParent;supplierFound;amount;comment;accountNum;"
    "accountLabel;accountbalance\n"
    '2026-12-27;2026-12-27;"VIR SEPA LOYER DECEMBRE";"Loyer";"Logement";;-1 050,00;;00012345678;'
    '"Compte courant";842.17\n'
    '2026-12-24;2026-12-24;"CARTE 23/12/26 BOULANGERIE DU PORT CB*0000";"Alimentation";'
    '"Vie quotidienne";"boulangerie du port";-4,10;;00012345678;"Compte courant";842.17\n'
    '2026-12-24;2026-12-24;"CARTE 23/12/26 BOULANGERIE DU PORT CB*0000";"Alimentation";'
    '"Vie quotidienne";"boulangerie du port";-4,10;;00012345678;"Compte courant";842.17\n'
    '2026-12-03;2026-12-03;"VIR SALAIRE EXEMPLE SAS";"Salaire";"Revenus";;2 345,67;;00012345678;'
    '"Compte courant";842.17\n',
    (
        ExpectedPart(
            (
                ("2026-12-03", "2345.67"),
                ("2026-12-24", "-4.10"),
                ("2026-12-24", "-4.10"),
                ("2026-12-27", "-1050.00"),
            ),
            name="00012345678",
            currency=None,
            closing="842.17",
            closing_day="2026-12-27",
        ),
    ),
)
CREDIT_AGRICOLE = BankFile(
    "Téléchargement du 28/12/2026;\r\n\r\nM. EXEMPLE JEAN\r\nCompte de Dépôt n° 00012345678;\r\n"
    "Solde au 28/12/2026 1 234,56 €\r\n\r\n"
    "Liste des opérations du compte entre le 01/12/2026 et le 28/12/2026;\r\n\r\n"
    "Date;Libellé;Débit euros;Crédit euros;\r\n"
    '24/12/2026;"PAIEMENT PAR CARTE          \r\nX0000 BOULANGERIE DU PORT 23/12   \r\n";4,10;;\r\n'
    '05/12/2026;"PRELEVEMENT          \r\nASSURANCE EXEMPLE É   \r\n";1 012,00;;\r\n'
    '03/12/2026;"VIREMENT EN VOTRE FAVEUR          \r\nEXEMPLE SAS   \r\n";;2 345,67;\r\n',
    (
        ExpectedPart(
            (("2026-12-03", "2345.67"), ("2026-12-05", "-1012.00"), ("2026-12-24", "-4.10")),
            name="Compte de Dépôt n° 00012345678",
            closing="1234.56",
            closing_day="2026-12-28",
        ),
    ),
    encoding="cp1252",
)
# La seconde colonne de montants est en francs, plus de vingt ans après.
BANQUE_POSTALE = BankFile(
    "Numéro Compte   ;0000000X000\nType         ;CCP\nCompte tenu en  ;euros\n"
    "Date            ;28/12/2026\nSolde (EUROS)   ;512,30\nSolde (FRANCS)  ;3360,47\n\n"
    "Date;Libellé;Montant(EUROS);Montant(FRANCS)\n"
    '27/12/2026;"ACHAT CB EPICERIE DES LILAS 26.12.26";-45,30;-297,15\n'
    '12/12/2026;"VIREMENT DE EXEMPLE SAS";1200,00;7871,48\n',
    (
        ExpectedPart(
            (("2026-12-12", "1200.00"), ("2026-12-27", "-45.30")),
            name="0000000X000",
            closing="512.30",
            closing_day="2026-12-28",
        ),
    ),
    encoding="cp1252",
)
# Rien ne dit que la première ligne donne le compte, puis son solde à la fin.
SOCIETE_GENERALE = BankFile(
    '="0000000012345678";01/12/2026;28/12/2026;2;28/12/2026;1023,35 EUR\n\n'
    "Date de l'opération;Libellé;Détail de l'écriture;Montant de l'opération;Devise\n"
    "27/12/2026;CARTE X0000 26/12;CARTE X0000 26/12 EPICERIE DES LILAS;-45,30;EUR\n"
    "04/12/2026;VIR RECU;VIR RECU 0000 DE: EXEMPLE SAS MOTIF: SALAIRE;1100,00;EUR\n",
    (
        ExpectedPart(
            (("2026-12-04", "1100.00"), ("2026-12-27", "-45.30")),
            name="0000000012345678",
            closing="1023.35",
            closing_day="2026-12-28",
        ),
    ),
    encoding="cp1252",
)
# Aucun intitulé : le compte et son solde sont au-dessus.
BNP_PARIBAS = BankFile(
    "Compte de chèques;Compte de chèques;****0000;28/12/2026;;512,30\n"
    "27/12/2026;Paiement CB;Carte;PAIEMENT CB 2612 EPICERIE DES LILAS;-45,30\n"
    "03/12/2026;Virement;Virement;VIR SEPA RECU /DE EXEMPLE SAS /MOTIF SALAIRE;1 200,00\n",
    (
        ExpectedPart(
            (("2026-12-03", "1200.00"), ("2026-12-27", "-45.30")),
            name="****0000",
            currency=None,
            closing="512.30",
            closing_day="2026-12-28",
        ),
    ),
    encoding="cp1252",
)
# Aucun intitulé non plus : la dernière ligne est le solde, pas une opération.
LCL = BankFile(
    "27/12/2026;-45,30;Carte;;CB EPICERIE DES LILAS 26/12/26;0;Divers\n"
    "03/12/2026;1200,00;Virement;;VIR SEPA EXEMPLE SAS;;\n"
    "28/12/2026;512,30;;;00000 000000X\n",
    (
        ExpectedPart(
            (("2026-12-03", "1200.00"), ("2026-12-27", "-45.30")),
            name="00000 000000X",
            currency=None,
            closing="512.30",
            closing_day="2026-12-28",
        ),
    ),
    encoding="cp1252",
)
# Le jour où la banque a écrit l'opération vient avant celui de l'opération.
CAISSE_EPARGNE = BankFile(
    "Date de comptabilisation;Libelle simplifie;Libelle operation;Reference;Informations "
    "complementaires;Type operation;Categorie;Sous categorie;Debit;Credit;Date operation;"
    "Date de valeur;Pointage operation\n"
    "28/12/2026;EPICERIE DES LILAS;CB EPICERIE DES LILAS FACT 261226;0AB12CD;;Carte bancaire;"
    "Alimentation;Courses;-45,30;;26/12/2026;28/12/2026;0\n"
    "03/12/2026;EXEMPLE SAS;VIR EXEMPLE SAS;0AB12CE;SALAIRE DE NOVEMBRE;Virement recu;Revenus;"
    "Salaire;;+1200,00;03/12/2026;03/12/2026;0\n",
    (ExpectedPart((("2026-12-03", "1200.00"), ("2026-12-26", "-45.30")), currency=None),),
)

# ─── Allemagne ────────────────────────────────────────────────────────────────

# L'année n'a que deux chiffres, et une opération est encore en attente.
SPARKASSE = BankFile(
    '"Auftragskonto";"Buchungstag";"Valutadatum";"Buchungstext";"Verwendungszweck";"Glaeubiger ID";'
    '"Mandatsreferenz";"Kundenreferenz (End-to-End)";"Sammlerreferenz";"Lastschrift '
    'Ursprungsbetrag";"Auslagenersatz Ruecklastschrift";"Beguenstigter/Zahlungspflichtiger";'
    '"Kontonummer/IBAN";"BIC (SWIFT-Code)";"Betrag";"Waehrung";"Info"\n'
    '"DE00000000000000000000";"28.12.26";"28.12.26";"KARTENZAHLUNG";"2026-12-28T10:11 Debitk.0";"";'
    '"";"";"";"";"";"MARKTHALLE//BERLIN/DE";"DE00111111111111111111";"XXXXDE00XXX";"-9,99";"EUR";'
    '"Umsatz vorgemerkt"\n'
    '"DE00000000000000000000";"27.12.26";"27.12.26";"KARTENZAHLUNG";"2026-12-26T10:11 Debitk.0";"";'
    '"";"";"";"";"";"MARKTHALLE//BERLIN/DE";"DE00111111111111111111";"XXXXDE00XXX";"-45,30";"EUR";'
    '"Umsatz gebucht"\n'
    '"DE00000000000000000000";"30.11.26";"30.11.26";"LOHN  GEHALT";"GEHALT NOVEMBER";"";"";"";"";'
    '"";"";"BEISPIEL GMBH";"DE00222222222222222222";"XXXXDE00XXX";"2.100,55";"EUR";'
    '"Umsatz gebucht"\n',
    (
        ExpectedPart(
            (("2026-11-30", "2100.55"), ("2026-12-27", "-45.30")),
            name="DE00000000000000000000",
            skipped=1,
        ),
    ),
    encoding="cp1252",
)
# Le montant d'origine d'un achat à l'étranger est juste à côté de celui du compte.
N26 = BankFile(
    '"Booking Date","Value Date","Partner Name","Partner Iban",Type,"Payment Reference",'
    '"Account Name","Amount (EUR)","Original Amount","Original Currency","Exchange Rate"\n'
    '2026-12-03,2026-12-03,"Beispiel GmbH",DE00222222222222222222,"Credit Transfer","Gehalt",'
    '"Main Account",2100.55,,,\n'
    '2026-12-19,2026-12-21,"Harbour Bakery",,Presentment,,"Main Account",-4.98,5.2,USD,1.0441767\n',
    (
        ExpectedPart(
            (("2026-12-03", "2100.55"), ("2026-12-19", "-4.98")),
            name="Main Account",
        ),
    ),
)
# Du plus récent au plus ancien : 1 000,00 au départ.
ING_DIBA = BankFile(
    "Umsatzanzeige;Datei erstellt am: 28.12.2026 10:11\n\nIBAN;DE00 0000 0000 0000 0000 00\n"
    "Kontoname;Girokonto\nBank;ING\nKunde;Max Beispiel\nZeitraum;01.12.2026 - 28.12.2026\n"
    "Saldo;2.427,10;EUR\n\nSortierung;Datum absteigend\n\n"
    "Buchung;Wertstellungsdatum;Auftraggeber/Empfänger;Buchungstext;Verwendungszweck;Saldo;Währung;"
    "Betrag;Währung\n"
    "27.12.2026;27.12.2026;MARKTHALLE;Lastschrift;NR 0000 BERLIN;2.427,10;EUR;-23,45;EUR\n"
    "15.12.2026;15.12.2026;BEISPIEL GMBH;Gehalt/Rente;GEHALT;2.450,55;EUR;2.100,55;EUR\n"
    "01.12.2026;01.12.2026;HAUSVERWALTUNG;Dauerauftrag;MIETE;350,00;EUR;-650,00;EUR\n",
    (
        ExpectedPart(
            (("2026-12-01", "-650.00"), ("2026-12-15", "2100.55"), ("2026-12-27", "-23.45")),
            name="DE00 0000 0000 0000 0000 00",
            check=_RIGHT,
            closing="2427.10",
            closing_day="2026-12-27",
        ),
    ),
    encoding="cp1252",
)

# ─── Lituanie, Estonie ────────────────────────────────────────────────────────

# Les frais s'ajoutent au montant : 295,90 - 50,00 - 1,00 = 244,90.
REVOLUT = BankFile(
    "Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance\n"
    "TOPUP,Current,2026-12-01 08:00:00,2026-12-01 08:00:05,Top-up,200.00,0.00,EUR,COMPLETED,"
    "300.00\n"
    "CARD_PAYMENT,Current,2026-12-03 10:11:12,2026-12-04 03:00:00,Harbour Bakery,-4.10,0.00,EUR,"
    "COMPLETED,295.90\n"
    "ATM,Current,2026-12-05 18:00:00,2026-12-06 03:00:00,Cash at Exemple Bank,-50.00,1.00,EUR,"
    "COMPLETED,244.90\n"
    "CARD_PAYMENT,Current,2026-12-06 09:00:00,,Hotel Exemple,-120.00,0.00,EUR,REVERTED,\n"
    "EXCHANGE,Current,2026-12-10 12:00:00,2026-12-10 12:00:00,Exchanged to USD,-100.00,0.50,EUR,"
    "COMPLETED,144.40\n"
    "EXCHANGE,Current,2026-12-10 12:00:00,2026-12-10 12:00:00,Exchanged to USD,107.30,0.00,USD,"
    "COMPLETED,107.30\n"
    "CARD_PAYMENT,Current,2026-12-12 09:00:00,2026-12-13 03:00:00,Diner,-7.30,0.00,USD,COMPLETED,"
    "100.00\n"
    "CARD_PAYMENT,Current,2026-12-28 09:00:00,,Harbour Bakery,-9.99,0.00,EUR,PENDING,\n",
    (
        ExpectedPart(
            (
                ("2026-12-01", "200.00"),
                ("2026-12-03", "-4.10"),
                ("2026-12-05", "-51.00"),
                ("2026-12-10", "-100.50"),
            ),
            name="Current",
            check=_RIGHT,
            closing="144.40",
            closing_day="2026-12-10",
            skipped=2,
        ),
        ExpectedPart(
            (("2026-12-10", "107.30"), ("2026-12-12", "-7.30")),
            name="Current",
            currency="USD",
            check=_RIGHT,
            closing="100.00",
            closing_day="2026-12-12",
        ),
    ),
)
# Soldes et mouvements additionnés sont des lignes datées du tableau. K : l'argent entre.
SWEDBANK = BankFile(
    '"Kliendi konto";"Reatüüp";"Kuupäev";"Saaja/Maksja";"Selgitus";"Summa";"Valuuta";'
    '"Deebet/Kreedit";"Arhiveerimistunnus";"Tehingu tüüp";"Viitenumber";"Dokumendi number";\n'
    '"EE000000000000000000";"10";"01.12.2026";"";"Algsaldo";"1000,00";"EUR";"K";"";"AS";"";"";\n'
    '"EE000000000000000000";"20";"03.12.2026";"SADAMA PAGAR";"\'000000******0000 02.12.26 SADAMA '
    'PAGAR";"12,50";"EUR";"D";"2026120300000001";"K";"";"";\n'
    '"EE000000000000000000";"20";"15.12.2026";"NÄIDIS OÜ";"Töötasu";"1500,00";"EUR";"K";'
    '"2026121500000002";"MK";"";"7";\n'
    '"EE000000000000000000";"20";"27.12.2026";"ÜÜRILEANDJA";"Üür";"300,25";"EUR";"D";'
    '"2026122700000003";"MK";"1234561";"8";\n'
    '"EE000000000000000000";"82";"28.12.2026";"";"Käive";"312,75";"EUR";"D";"";"K2";"";"";\n'
    '"EE000000000000000000";"82";"28.12.2026";"";"Käive";"1500,00";"EUR";"K";"";"K2";"";"";\n'
    '"EE000000000000000000";"86";"28.12.2026";"";"Lõppsaldo";"2187,25";"EUR";"K";"";"LS";"";"";\n',
    (
        ExpectedPart(
            (("2026-12-03", "-12.50"), ("2026-12-15", "1500.00"), ("2026-12-27", "-300.25")),
            name="EE000000000000000000",
            check=_RIGHT,
            closing="2187.25",
            closing_day="2026-12-28",
        ),
    ),
)
# D et C répètent le signe que le montant a déjà.
LHV = BankFile(
    '"Kliendi konto","Dokumendi number","Kuupäev","Saaja/maksja konto","Saaja/maksja nimi",'
    '"Saaja panga kood","Tühi","Deebet/Kreedit (D/C)","Summa","Viitenumber","Arhiveerimistunnus",'
    '"Selgitus","Teenustasu","Valuuta","Isikukood või registrikood"\n'
    '"EE000000000000000000","1","2026-12-03","EE001111111111111111","Näidis OÜ","","","C",'
    '"1500.00","","AB26120300001","Töötasu","0.00","EUR","10000000"\n'
    '"EE000000000000000000","2","2026-12-27","","SADAMA PAGAR","","","D","-12.50","",'
    '"AB26122700002","(..0000) 2026-12-26 10:11 SADAMA PAGAR \\TALLINN","0.00","EUR",""\n',
    (
        ExpectedPart(
            (("2026-12-03", "1500.00"), ("2026-12-27", "-12.50")),
            name="EE000000000000000000",
        ),
    ),
)

# ─── Pays-Bas, Suisse, Royaume-Uni ────────────────────────────────────────────

# « Af » : l'argent sort. « Bij » : il entre. Le montant n'a pas de signe.
ING_NETHERLANDS = BankFile(
    '"Datum";"Naam / Omschrijving";"Rekening";"Tegenrekening";"Code";"Af Bij";"Bedrag (EUR)";'
    '"Mutatiesoort";"Mededelingen";"Saldo na mutatie";"Tag"\n'
    '"20261220";"Verhuurder Voorbeeld";"NL00XXXX0000000000";"NL00XXXX1111111111";"OV";"Af";'
    '"700,00";"Overschrijving";"Huur december";"1287,50";""\n'
    '"20261204";"Bakkerij Haven";"NL00XXXX0000000000";"";"BA";"Af";"12,50";"Betaalautomaat";'
    '"Pasvolgnr: 001 03-12-2026 10:11";"1987,50";""\n'
    '"20261203";"Voorbeeld BV";"NL00XXXX0000000000";"NL00XXXX2222222222";"OV";"Bij";"1500,00";'
    '"Overschrijving";"Salaris november";"2000,00";""\n',
    (
        ExpectedPart(
            (("2026-12-03", "1500.00"), ("2026-12-04", "-12.50"), ("2026-12-20", "-700.00")),
            name="NL00XXXX0000000000",
            check=_RIGHT,
            closing="1287.50",
            closing_day="2026-12-20",
        ),
    ),
)
# Débits déjà négatifs, et un numéro de compte qui ressemble à un nombre.
UBS = BankFile(
    "Account number:;0000 00000000.00;\nIBAN:;CH00 0000 0000 0000 0000 A;\nFrom:;2026-12-01;\n"
    "Until:;2026-12-28;\nOpening balance:;1000.00;\nClosing balance:;2985.90;\nValued in:;CHF;\n"
    "Numbers of transactions in this period:;2;\n\n"
    "Trade date;Trade time;Booking date;Value date;Currency;Debit;Credit;Individual amount;Balance;"
    "Transaction no.;Description1;Description2;Description3;Footnotes\n"
    "2026-12-27;10:11:12;2026-12-28;2026-12-27;CHF;-14.10;;;2985.90;0000000TI0000001;"
    '"Bäckerei am Hafen;Zürich";"Debit card payment";;\n'
    "2026-12-03;;2026-12-03;2026-12-03;CHF;;2000.00;;3000.00;0000000TI0000002;"
    '"Beispiel AG";"Salary payment";;\n',
    (
        ExpectedPart(
            (("2026-12-03", "2000.00"), ("2026-12-27", "-14.10")),
            name="0000 00000000.00",
            currency="CHF",
            check=_RIGHT,
            closing="2985.90",
            closing_day="2026-12-27",
        ),
    ),
)
# Le signe de la livre est collé au nombre, et le mois est écrit en lettres.
NATIONWIDE = BankFile(
    '"Account Name:","FlexAccount ****00000"\n"Account Balance:","£1,232.40"\n'
    '"Available Balance: ","£1,132.40"\n\n'
    '"Date","Transaction type","Description","Paid out","Paid in","Balance"\n'
    '"03 Dec 2026","Bank credit","EXAMPLE LTD","","£1,236.50","£1,236.50"\n'
    '"24 Dec 2026","Visa purchase","HARBOUR BAKERY","£4.10","","£1,232.40"\n',
    (
        ExpectedPart(
            (("2026-12-03", "1236.50"), ("2026-12-24", "-4.10")),
            name="FlexAccount ****00000",
            currency="GBP",
            check=_RIGHT,
            closing="1232.40",
            closing_day="2026-12-24",
        ),
    ),
    encoding="cp1252",
)

# ─── États-Unis ───────────────────────────────────────────────────────────────

# Le mois vient d'abord, « Details » donne le sens, et chaque ligne a une virgule de trop.
CHASE = BankFile(
    "Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #\n"
    'DEBIT,12/24/2026,"COFFEE HOUSE 0000 SPRINGFIELD",-4.10,DEBIT_CARD,1095.90,,\n'
    'CHECK,12/15/2026,"CHECK 101",-900.00,CHECK_PAID,1100.00,101,\n'
    'CREDIT,12/03/2026,"EXAMPLE INC PAYROLL",1500.00,ACH_CREDIT,2000.00,,\n',
    (
        ExpectedPart(
            (("2026-12-03", "1500.00"), ("2026-12-15", "-900.00"), ("2026-12-24", "-4.10")),
            currency=None,
            check=_RIGHT,
            closing="1095.90",
            closing_day="2026-12-24",
        ),
    ),
)
# Un premier tableau résume le mois, et le solde de départ est la première ligne du second.
BANK_OF_AMERICA = BankFile(
    'Description,,Summary Amt.\nBeginning balance as of 12/01/2026,,"1,000.00"\n'
    'Total credits,,"500.00"\nTotal debits,,"-250.00"\n'
    'Ending balance as of 12/28/2026,,"1,250.00"\n\n'
    "Date,Description,Amount,Running Bal.\n"
    '12/01/2026,Beginning balance as of 12/01/2026,,"1,000.00"\n'
    '12/02/2026,"COFFEE HOUSE 0000","-4.10","995.90"\n'
    '12/15/2026,"EXAMPLE INC DES:PAYROLL","500.00","1,495.90"\n'
    '12/28/2026,"UTILITY CO BILL","-245.90","1,250.00"\n',
    (
        ExpectedPart(
            (("2026-12-02", "-4.10"), ("2026-12-15", "500.00"), ("2026-12-28", "-245.90")),
            currency=None,
            check=_RIGHT,
            closing="1250.00",
            closing_day="2026-12-28",
        ),
    ),
)

# ─── Espagne, Italie ──────────────────────────────────────────────────────────

# La devise est collée à chaque nombre.
CAIXABANK = BankFile(
    "Fecha;Fecha valor;Movimiento;Más datos;Importe;Saldo\n"
    "27/12/2026;27/12/2026;PANADERIA DEL PUERTO;TARJETA 0000;-12,30EUR;1.187,70EUR\n"
    "03/12/2026;03/12/2026;NOMINA;EJEMPLO SL;+1.100,00EUR;1.200,00EUR\n",
    (
        ExpectedPart(
            (("2026-12-03", "1100.00"), ("2026-12-27", "-12.30")),
            check=_RIGHT,
            closing="1187.70",
            closing_day="2026-12-27",
        ),
    ),
    encoding="cp1252",
)
# « Autorizzato » : l'achat n'est pas encore passé.
FINECO = BankFile(
    "Data_Operazione;Data_Valuta;Entrate;Uscite;Descrizione;Descrizione_Completa;Stato;Moneymap\n"
    "28/12/2026;28/12/2026;;-9,99;Multifunzione Contactless;PANETTERIA DEL PORTO;Autorizzato;\n"
    "27/12/2026;27/12/2026;;-12,30;Multifunzione Contactless;PANETTERIA DEL PORTO;Contabilizzato;\n"
    "03/12/2026;03/12/2026;1.100,00;;Stipendio;ESEMPIO SRL;Contabilizzato;\n",
    (
        ExpectedPart(
            (("2026-12-03", "1100.00"), ("2026-12-27", "-12.30")), currency=None, skipped=1
        ),
    ),
)

# ─── Formes relevées sur des exemples publiés par des projets libres ──────────

# Trois textes, dont le classement de la banque : « Lebensmittel » n'est pas le nom du magasin.
N26_IN_GERMAN = BankFile(
    '"Datum","Empfänger","Kontonummer","Transaktionstyp","Verwendungszweck","Kategorie",'
    '"Betrag (EUR)","Betrag (Fremdwährung)","Fremdwährung","Wechselkurs"\n'
    '"2026-12-03","Beispiel GmbH","DE00000000000000000000","Gutschrift","Gehalt","Gehalt",'
    '"1200.00","","",""\n'
    '"2026-12-24","BACKHAUS AM HAFEN","","MasterCard Zahlung","","Lebensmittel","-4.10","-4.10",'
    '"EUR","1.0"\n',
    (ExpectedPart((("2026-12-03", "1200.00"), ("2026-12-24", "-4.10"))),),
)
BUNQ = BankFile(
    '"Datum","Bedrag","Rekening","Tegenrekening","Naam","Omschrijving"\n'
    '"2026-12-03","1.200,00","NL00BUNQ0000000000","NL00RABO0000000000","VOORBEELD BV","Salaris"\n'
    '"2026-12-24","-4,10","NL00BUNQ0000000000","","Bakkerij Haven",'
    '"Bakkerij Haven (UTRECHT, NL)"\n',
    (
        ExpectedPart(
            (("2026-12-03", "1200.00"), ("2026-12-24", "-4.10")),
            name="NL00BUNQ0000000000",
            currency=None,
        ),
    ),
)
# « Naam » est ici le titulaire du compte, et chaque somme est écrite deux fois.
KBC = BankFile(
    "Rekeningnummer;Rubrieknaam;Naam;Munt;Afschriftnummer;Datum;Omschrijving;Valuta;Bedrag;Saldo;"
    "credit;debet;rekeningnummer tegenpartij;BIC tegenpartij;Naam tegenpartij;Adres tegenpartij;"
    "gestructureerde mededeling;Vrije mededeling\n"
    "BE00 0000 0000 0000;;JAN VOORBEELD;EUR;;24/12/2026;BETALING BANCONTACT BAKKERIJ HAVEN;"
    "24/12/2026;-4,10;1135,90;;-4,10;;;;;;\n"
    "BE00 0000 0000 0000;;JAN VOORBEELD;EUR;;15/12/2026;DOMICILIERING ENERGIE;15/12/2026;-60,00;"
    "1140,00;;-60,00;;;;;;\n"
    "BE00 0000 0000 0000;;JAN VOORBEELD;EUR;;03/12/2026;OVERSCHRIJVING LOON;03/12/2026;1200,00;"
    "1200,00;1200,00;;;;;;;\n",
    (
        ExpectedPart(
            (("2026-12-03", "1200.00"), ("2026-12-15", "-60.00"), ("2026-12-24", "-4.10")),
            name="BE00 0000 0000 0000",
            check=_RIGHT,
            closing="1135.90",
            closing_day="2026-12-24",
        ),
    ),
    encoding="cp1252",
)
# La même banque suisse, en français : « Description » répète le nom du compte sur chaque ligne.
UBS_IN_FRENCH = BankFile(
    "Produit;Monn.;Description;Date de comptabilisation;Description 1;Description 2;Description 3;"
    "N° de transaction;Débit;Crédit;Solde\n"
    "0000 00000000.00A;CHF;Compte personnel UBS;24.12.2026;Paiement carte;BOULANGERIE DU LAC;"
    "1201 GENEVE;0000000TI0000003;4.10;;2'985.90\n"
    "0000 00000000.00A;CHF;Compte personnel UBS;15.12.2026;Ordre e-banking;REGIE EXEMPLE;;"
    "0000000TI0000002;10.00;;2'990.00\n"
    "0000 00000000.00A;CHF;Compte personnel UBS;03.12.2026;Virement;EXEMPLE SA;SALAIRE;"
    "0000000TI0000001;;2'000.00;3'000.00\n",
    (
        ExpectedPart(
            (("2026-12-03", "2000.00"), ("2026-12-15", "-10.00"), ("2026-12-24", "-4.10")),
            name="0000 00000000.00A",
            currency="CHF",
            check=_RIGHT,
            closing="2985.90",
            closing_day="2026-12-24",
        ),
    ),
)
REVOLUT_IN_FRENCH = BankFile(
    "Type,Produit,Date de début,Date de fin,Description,Montant,Frais,Devise,État,Solde\n"
    "Ajout de fonds,Actuel,2026-12-01 08:00:00,2026-12-01 08:00:05,Rechargement,200.00,0.00,EUR,"
    "TERMINÉ,300.00\n"
    "Retrait,Actuel,2026-12-05 18:00:00,2026-12-06 03:00:00,Distributeur du port,-50.00,1.00,EUR,"
    "TERMINÉ,249.00\n"
    "Virement,Épargne,2026-12-10 12:00:00,2026-12-10 12:00:00,Vers mon épargne,40.00,0.00,EUR,"
    "TERMINÉ,40.00\n"
    "Paiement par carte,Actuel,2026-12-28 09:00:00,,Boulangerie du Port,-9.99,0.00,EUR,"
    "EN ATTENTE,\n",
    (
        ExpectedPart(
            (("2026-12-01", "200.00"), ("2026-12-05", "-51.00")),
            name="Actuel",
            check=_RIGHT,
            closing="249.00",
            closing_day="2026-12-05",
            skipped=1,
        ),
        ExpectedPart(
            (("2026-12-10", "40.00"),),
            name="Épargne",
            closing="40.00",
            closing_day="2026-12-10",
        ),
    ),
)
RAIFFEISEN_HUNGARY = BankFile(
    '"Felhasználónév","Számlaszám","Könyvelés dátuma","Összeg","Devizanem","Partner név",'
    '"Partner IBAN száma","Partner számlaszáma","Könyvelési információk","Közlemény"\n'
    '"csomag","00000000-00000000-00000000","2026.12.24","-1250","HUF","PÉKSÉG A KIKÖTŐBEN","","",'
    '"","KENYÉR"\n'
    '"csomag","00000000-00000000-00000000","2026.12.03","450000","HUF","MINTA KFT","","",'
    '"","BÉR"\n',
    (
        ExpectedPart(
            (("2026-12-03", "450000"), ("2026-12-24", "-1250")),
            name="00000000-00000000-00000000",
            currency="HUF",
        ),
    ),
)
# « S A L D O » : la dernière ligne est le solde, et pas une rentrée d'argent.
BANCO_DO_BRASIL = BankFile(
    '"Data","Dependencia Origem","Histórico","Data do Balancete","Número do documento","Valor",\n'
    '"01/12/2026","","Saldo Anterior","","0","500.00",\n'
    '"03/12/2026","","Proventos","","100001","1200.00",\n'
    '"24/12/2026","0000-0","Compra com Cartão - 24/12 09:45 PADARIA DO PORTO","","100002",'
    '"-4.10",\n'
    '"28/12/2026","","S A L D O","","0","1695.90",\n',
    (
        ExpectedPart(
            (("2026-12-03", "1200.00"), ("2026-12-24", "-4.10")),
            currency=None,
            check=_RIGHT,
            closing="1695.90",
            closing_day="2026-12-28",
        ),
    ),
    encoding="cp1252",
)

BANK_FILES = {
    "Boursorama": BOURSORAMA,
    "Crédit Agricole": CREDIT_AGRICOLE,
    "La Banque Postale": BANQUE_POSTALE,
    "Société Générale": SOCIETE_GENERALE,
    "BNP Paribas": BNP_PARIBAS,
    "LCL": LCL,
    "Caisse d'Épargne": CAISSE_EPARGNE,
    "Sparkasse": SPARKASSE,
    "N26": N26,
    "ING-DiBa": ING_DIBA,
    "Revolut": REVOLUT,
    "Swedbank": SWEDBANK,
    "LHV": LHV,
    "ING Pays-Bas": ING_NETHERLANDS,
    "UBS": UBS,
    "Nationwide": NATIONWIDE,
    "Chase": CHASE,
    "Bank of America": BANK_OF_AMERICA,
    "CaixaBank": CAIXABANK,
    "Fineco": FINECO,
    "N26 en allemand": N26_IN_GERMAN,
    "bunq": BUNQ,
    "KBC": KBC,
    "UBS en français": UBS_IN_FRENCH,
    "Revolut en français": REVOLUT_IN_FRENCH,
    "Raiffeisen en Hongrie": RAIFFEISEN_HUNGARY,
    "Banco do Brasil": BANCO_DO_BRASIL,
}


# ─── Excel ────────────────────────────────────────────────────────────────────

_NAMESPACE = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
# Le style 1 affiche une date.
_STYLES = (
    f'<styleSheet {_NAMESPACE}><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs>'
    "</styleSheet>"
)
_EXCEL_START = date(1899, 12, 30)


def write_workbook(path: Path, rows: Sequence[Sequence[str | float | date]]) -> Path:
    """Écrit un classeur avec de vraies dates et de vrais nombres.

    Args:
        path: Où l'écrire.
        rows: Ses lignes.
    """
    content = "".join(f"<row>{''.join(map(_cell, row))}</row>" for row in rows)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as book:
        book.writestr("xl/styles.xml", _STYLES)
        sheet = f"<worksheet {_NAMESPACE}><sheetData>{content}</sheetData></worksheet>"
        book.writestr("xl/worksheets/sheet1.xml", sheet)
    return path


def _cell(value: str | float | date) -> str:
    if isinstance(value, date):
        return f'<c s="1"><v>{(value - _EXCEL_START).days}</v></c>'
    if isinstance(value, str):
        return f'<c t="inlineStr"><is><t>{value}</t></is></c>'
    return f"<c><v>{value!r}</v></c>"
