"""Intitulés des colonnes d'un relevé, dans les langues des banques. Aucun ne nomme une banque.

Ils sont écrits comme les rend `simple_text` : sans majuscule, sans accent et sans ponctuation. Une
lettre comme « ø » ou « ł » y disparaît : « Beløb » devient « belb ».
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from modules.finance_tracker.entities.bank_statement import ColumnRole

# Le plus précis d'abord : une colonne ne sert qu'une fois, et chaque rôle n'en prend qu'une.
# « Debit amount » doit être pris avant que « amount » ne le réclame.
TITLES: Mapping[ColumnRole, tuple[str, ...]] = {
    # Le jour de l'opération, puis celui où la banque l'a écrite. La date de valeur vient à part.
    ColumnRole.DAY: (
        *("date d operation", "date de l operation", "date operation", "date op", "date d achat"),
        *("date de transaction", "date de la transaction", "date transaction", "transaction date"),
        *("trans date", "started date", "date de debut", "startdatum", "trade date"),
        *("fecha operacion", "fecha de operacion"),
        *("fecha de la operacion", "f operacion", "data operazione", "data operacao"),
        *("data da operacao", "data operacji", "data transakcji", "transaktionsdatum"),
        *("tranzakcio datuma", "datum provedeni", "islem tarihi"),
        *("transaktionsdag", "transactiedatum", "umsatzdatum", "kuupaev", "date", "datum", "jour"),
        *("fecha", "data", "dato", "dag", "datums", "tarih", "paivamaara", "date d execution"),
        *("date comptable", "date de comptabilisation", "booking date", "posting date"),
        *("posted date", "post date", "date posted", "buchungstag", "buchungsdatum", "buchung"),
        *("data contabile", "data registrazione", "fecha contable", "boekdatum", "boekingsdatum"),
        *("data lancamento", "data de lancamento", "bokforingsdag", "bokforingsdatum"),
        *("bogforingsdato", "bokforingsdato", "kirjauspaiva", "completed date"),
        *("konyveles datuma", "konyvelesi datum", "datum zauctovani", "datum zauctovania"),
    ),
    ColumnRole.SIDE: (
        *("sens", "sens de l operation", "debit ou credit", "debit credit indicator"),
        *("credit debit indicator", "direction", "d c", "c d", "dc", "s h", "cr dr", "dr cr"),
    ),
    ColumnRole.BALANCE: (
        *("solde", "solde apres operation", "running balance", "running bal", "balance"),
        *("account balance", "accountbalance", "closing balance", "saldo", "kontostand"),
        *("saldo na mutatie", "saldo na trn", "saldo nach buchung", "saldo contabile", "jaak"),
        *("atlikums", "likutis", "sold", "zustatek", "egyenleg", "bakiye", "eindsaldo", "endsaldo"),
    ),
    ColumnRole.FEE: (
        *("frais", "fee", "fees", "total fees", "commission", "commissions", "teenustasu"),
        *("gebuhr", "gebuhren", "gebuehr", "gebuehren", "comision", "comisiones", "commissioni"),
        *("commissione", "comissao", "costo", "kosten", "avgift", "gebyr", "oplata", "poplatek"),
    ),
    ColumnRole.DEBIT: (
        *("debit", "debits", "montant debit", "debit amount", "withdrawal", "withdrawals"),
        *("withdrawal amount", "withdrawal amt", "paid out", "money out", "retrait", "retraits"),
        *("sortie", "sorties", "depense", "depenses", "soll", "belastung", "belastungen"),
        *("lastschrift", "ausgabe", "ausgaben", "ausgang", "cargo", "cargos", "debe", "debito"),
        *("debitos", "gasto", "gastos", "retiro", "retiros", "uscita", "uscite", "addebito"),
        *("addebiti", "dare", "saida", "saidas", "debet", "af", "uit", "uitgaven", "deebet"),
        *("uttag", "wyplaty", "obciazenia", "ut", "ut fra konto", "ut av konto", "outflow"),
        *("terheles", "kiadas"),
    ),
    ColumnRole.CREDIT: (
        *("credit", "credits", "montant credit", "credit amount", "deposit", "deposits"),
        *("deposit amount", "deposit amt", "paid in", "money in", "depot", "depots", "versement"),
        *("versements", "entree", "entrees", "recette", "recettes", "haben", "gutschrift"),
        *("gutschriften", "einnahme", "einnahmen", "eingang", "abono", "abonos", "haber"),
        *("credito", "creditos", "ingreso", "ingresos", "deposito", "depositos", "entrata"),
        *("entrate", "accredito", "accrediti", "avere", "entrada", "entradas", "bij"),
        *("inkomsten", "kreedit", "kredit", "insattning", "wplaty", "uznania", "inn"),
        *("inn pa konto", "inflow", "jovairas", "bevetel"),
    ),
    ColumnRole.AMOUNT: (
        *("montant", "montant de l operation", "montant operation", "montant net", "net amount"),
        *("transaction amount", "amount", "net", "betrag", "umsatz", "buchungsbetrag", "importe"),
        *("cantidad", "monto", "importo", "valor", "montante", "bedrag", "transactiebedrag"),
        *("summa", "suma", "belopp", "belb", "belp", "maara", "kwota", "castka", "osszeg"),
        *("osszege", "tutar", "islem tutari"),
        *("somme", "gross", "value", "valeur"),
    ),
    ColumnRole.CURRENCY: (
        *("devise", "devise du compte", "currency", "currency code", "ccy", "wahrung", "waehrung"),
        *("whg", "monnaie", "monn", "devizanem", "devizaneme", "penznem", "para birimi"),
        *("divisa", "moneda", "valuta", "valuuta", "munt", "muntsoort", "moeda", "waluta", "mena"),
    ),
    ColumnRole.STATUS: (
        *("statut", "status", "state", "etat", "estado", "stato", "olek", "info"),
        *("contabilizzazione", "buchungsstatus", "transaction status"),
    ),
    # Le compte de la personne. Son numéro d'abord : deux livrets peuvent porter le même nom.
    ColumnRole.ACCOUNT: (
        *("numero de compte", "numero du compte", "numero compte", "n de compte", "no de compte"),
        *("accountnum", "account num", "client account", "kliendi konto", "auftragskonto"),
        *("iban auftragskonto", "rekeningnummer", "rekening", "numero de cuenta", "cuenta"),
        *("numero conto", "conto o carta", "conto", "conta", "rachunek", "compte", "account"),
        *("account number", "account no", "iban bban", "kontonummer", "konto", "iban"),
        *("szamlaszam", "cislo uctu"),
        *("account name", "account label", "accountlabel", "nom du compte", "kontoname"),
        # Une même application range plusieurs comptes dans un fichier.
        *("product", "produit", "producto", "prodotto", "produto", "produkt"),
    ),
    # Ce qui ne sert qu'à une seule opération.
    ColumnRole.REFERENCE: (
        *("transaction id", "id transaction", "id de transaction", "transfer wise id"),
        *("arhiveerimistunnus", "identificador", "transaction no", "numero de transaction"),
        *("numero d operation", "reference de l operation", "reference operation"),
        *("transaction reference", "transactiereferentie", "transfer reference", "archive id"),
        *("n de transaction", "id transakce", "id pohybu", "tranzakcioazonosito"),
        *("unique id", "reference", "id"),
    ),
    # Avec qui, puis quoi.
    ColumnRole.LABEL: (
        *("payee", "merchant", "partner name", "counterparty name", "counter party"),
        *("counterparty", "beneficiary payer", "name description", "name", "nom"),
        *("nom de la contrepartie", "beneficiaire", "tiers", "saaja maksja nimi", "saaja maksja"),
        *("beguenstigter zahlungspflichtiger", "begunstigter zahlungspflichtiger"),
        *("begunstigter auftraggeber", "auftraggeber empfanger", "empfanger zahlungspflichtiger"),
        *("name zahlungsbeteiligter",),
        *("zahlungsempfanger in", "zahlungsempfanger", "sender empfanger", "empfanger"),
        *("empfaenger", "naam omschrijving", "naam tegenpartij", "naam", "beneficiary"),
        *("recipient", "partner nev", "partner neve", "nazev protiuctu", "nazov protiuctu"),
        *("libelle", "libelle de l operation", "libelle operation", "libelle simplifie", "label"),
        *("transaction description", "description", "designation", "intitule", "motif", "objet"),
        *("concepto", "descripcion", "movimiento", "descrizione", "descrizione operazioni"),
        *("causale", "operazione", "descricao", "historico", "lancamento", "omschrijving"),
        *("beschrijving", "beschreibung", "beskrivelse", "descriere", "aciklama", "tytul"),
        *("buchungstext", "verwendungszweck", "selgitus", "maksajums", "paskirtis", "opis"),
        *("opis operacji", "tekst", "text", "beskrivning", "forklaring", "rubrik", "selite"),
        *("saaja maksaja", "popis", "title", "zprava pro prijemce", "zprava", "kozlemeny"),
        *("narrative", "narration", "particulars", "memo", "transaction", "operation", "details"),
    ),
}
# Suite du libellé : ce que la banque écrit d'autre sur l'opération, son genre compris.
DETAILS = frozenset(
    (
        *("communication", "communications", "message", "notes", "note", "notes and tags"),
        *("detail", "detail de l ecriture", "complement", "informations complementaires"),
        *("libelle complementaire", "payment reference", "notifications", "transaction details"),
        *("mededelingen", "vrije mededeling", "umsatzart", "umsatztyp", "vorgang"),
        *("vorgang verwendungszweck", "mas datos", "observaciones", "dettagli"),
        *("descrizione completa", "meddelande", "melding", "besked", "viesti", "tapahtuma"),
        *("transaction type", "type", "type d operation", "type operation", "type de transaction"),
        *("typ", "typ transakcji", "mutatiesoort", "nature", "nature de l operation"),
        *("transaktionstyp", "typ transakce", "tranzakcio tipusa", "tipo", "rodzaj", "reason"),
        *("reference de paiement", "zahlungsreferenz", "poznamka", "purpose"),
    )
)
# Une colonne « Type » qui ne dit que « Débit » ou « Crédit » donne le sens.
MAYBE_A_SIDE = frozenset(
    {"type", "transaction type", "typ", "type de transaction", "details", "tipo", "rodzaj"}
)
VALUE_DAY = re.compile(r"\b(?:valeur|val|value|valut\w*|wert\w*|valor|vaartus\w*|rente\w*)\b")
# Un achat à l'étranger : son montant et sa devise d'origine ne sont pas ceux du compte.
FOREIGN = re.compile(
    r"\b(?:orig\w*|foreign|local|instructed|exchange|change|etranger\w*|en devises?|contre valeur"
    r"|ursprung\w*|fremd\w*|oorspr\w*|extranjer\w*|ester[oai]|francs|puvodni|eredeti"
    r"|oryginaln\w*)\b"
)
# Le compte de l'autre, pas celui de la personne.
OTHER_PARTY = re.compile(
    r"\b(?:tegenrekening|tegenpartij|contrepartie|counter ?party|partner|payee|payer|beneficiar\w*"
    r"|beneficiaire|saaja|maksja|empfanger|zahlungsbeteiligter|destinat\w*|recipient|sender"
    r"|gegenkonto|contrapart\w*|contropart\w*|protiuc\w*|kontrahent\w*|ellenoldali)\b"
)
# « Account number » est celui de la personne chez une banque, celui du bénéficiaire chez l'autre.
MAYBE_OF_THE_OTHER = frozenset(
    {"account number", "account no", "iban", "iban bban", "kontonummer", "konto", "szamlaszam"}
    | {"cislo uctu"}
)
NOT_THE_BALANCE = re.compile(
    r"\b(?:available|disponible|disponibile|verfugbar\w*|rendelkezesre|dostupn\w*|dostepn\w*)\b"
)
# Le solde d'avant l'opération, ou celui du début du mois répété sur chaque ligne.
OPENING_TITLE = re.compile(
    r"\b(?:initial\w*|inicial|iniziale|opening|start\w*|begin\w*|depart|debut|previous|precedent\w*"
    r"|anterior|before|avant|anfang\w*)\b"
)
# Le classement de la banque n'est pas ce qui s'est passé : « Loisirs », « Alimentation ».
CATEGORY = re.compile(r"[ck]ategor")
_OUT = (
    *("debit", "debits", "d", "dbit", "dr", "db", "debet", "deebet", "debito", "soll", "s", "af"),
    *("cargo", "debe", "dare", "out", "uscita", "sortie", "saida", "belastung", "withdrawal"),
    *("debiteur", "ausgang", "outflow", "outgoing", "terheles", "kiadas"),
)
_IN = (
    *("credit", "credits", "c", "crdt", "cr", "kredit", "kreedit", "k", "credito", "haben", "h"),
    *("abono", "haber", "avere", "in", "entrata", "entree", "entrada", "gutschrift", "deposit"),
    *("bij", "crediteur", "eingang", "inflow", "incoming", "jovairas", "bevetel"),
)
# Ce que chaque mot d'une colonne de sens dit du montant : il sort (-1), ou il entre (1).
SIDES: Mapping[str, int] = {**dict.fromkeys(_OUT, -1), **dict.fromkeys(_IN, 1)}
