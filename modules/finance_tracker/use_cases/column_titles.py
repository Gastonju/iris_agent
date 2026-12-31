"""Intitulés des colonnes d'un relevé, dans les langues des banques. Aucun ne nomme une banque.

Ils sont écrits comme les rend `simple_text` : sans majuscule, sans accent et sans ponctuation.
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
        *("fecha de la operacion", "f operacion", "fecha operativa", "f operativa", "f oper"),
        *("data operazione", "data operacao"),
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
        *("datuma", "dagsetning", "tanggal"),
    ),
    ColumnRole.SIDE: (
        *("sens", "sens de l operation", "debit ou credit", "debit credit indicator"),
        *("credit debit indicator", "direction", "d c", "c d", "dc", "s h", "cr dr", "dr cr"),
        *("d a", "d h"),
    ),
    ColumnRole.BALANCE: (
        *("solde", "solde apres operation", "running balance", "running bal", "balance"),
        *("account balance", "accountbalance", "closing balance", "saldo", "kontostand"),
        *("saldo na mutatie", "saldo na trn", "saldo nach buchung", "saldo contabile", "jaak"),
        *("atlikums", "likutis", "sold", "zustatek", "egyenleg", "bakiye", "eindsaldo", "endsaldo"),
        *("zostatok", "stanje", "stada"),
    ),
    ColumnRole.FEE: (
        *("frais", "fee", "fees", "total fees", "commission", "commissions", "teenustasu"),
        *("gebuhr", "gebuhren", "gebuehr", "gebuehren", "comision", "comisiones", "commissioni"),
        *("commissione", "comissao", "costo", "kosten", "avgift", "gebyr", "oplata", "poplatek"),
        *("poplatok", "dij", "naknada", "mokestis"),
    ),
    ColumnRole.DEBIT: (
        *("debit", "debits", "montant debit", "debit amount", "withdrawal", "withdrawals"),
        *("withdrawal amount", "withdrawal amt", "paid out", "money out", "retrait", "retraits"),
        *("sortie", "sorties", "depense", "depenses", "soll", "belastung", "belastungen"),
        *("lastschrift", "ausgabe", "ausgaben", "ausgang", "cargo", "cargos", "debe", "debito"),
        *("debitos", "gasto", "gastos", "retiro", "retiros", "uscita", "uscite", "addebito"),
        *("addebiti", "dare", "saida", "saidas", "debet", "af", "uit", "uitgaven", "deebet"),
        *("uttag", "wyplaty", "obciazenia", "ut", "ut fra konto", "ut av konto", "outflow"),
        *("terheles", "kiadas", "isplata", "duguje", "breme", "borc", "debets", "debetas"),
        *("lasten", "subtractions", "outgoing"),
    ),
    ColumnRole.CREDIT: (
        *("credit", "credits", "montant credit", "credit amount", "deposit", "deposits"),
        *("deposit amount", "deposit amt", "paid in", "money in", "depot", "depots", "versement"),
        *("versements", "entree", "entrees", "recette", "recettes", "haben", "gutschrift"),
        *("gutschriften", "einnahme", "einnahmen", "eingang", "abono", "abonos", "haber"),
        *("credito", "creditos", "ingreso", "ingresos", "deposito", "depositos", "entrata"),
        *("entrate", "accredito", "accrediti", "avere", "entrada", "entradas", "bij"),
        *("inkomsten", "kreedit", "kredit", "insattning", "wplaty", "uznania", "inn"),
        *("inn pa konto", "inflow", "jovairas", "bevetel", "uplata", "potrazuje", "dobro"),
        *("alacak", "kredits", "kreditas", "gunsten", "additions", "incoming"),
    ),
    ColumnRole.AMOUNT: (
        *("montant", "montant de l operation", "montant operation", "montant net", "net amount"),
        *("transaction amount", "amount", "net", "betrag", "umsatz", "buchungsbetrag", "importe"),
        *("cantidad", "monto", "importo", "valor", "montante", "bedrag", "transactiebedrag"),
        *("summa", "suma", "belopp", "belob", "belop", "maara", "kwota", "castka", "osszeg"),
        *("osszege", "tutar", "islem tutari", "objem", "iznos", "znesek", "upphaed"),
        *("somme", "gross", "value", "valeur", "import"),
    ),
    ColumnRole.CURRENCY: (
        *("devise", "devise du compte", "currency", "currency code", "ccy", "wahrung", "waehrung"),
        *("whg", "monnaie", "monn", "devizanem", "devizaneme", "penznem", "para birimi"),
        *("divisa", "moneda", "valuta", "valuuta", "munt", "muntsoort", "moeda", "waluta", "mena"),
        *("valutacode", "valuta code", "valuutta", "valiuta"),
    ),
    ColumnRole.STATUS: (
        *("statut", "status", "state", "etat", "estado", "stato", "olek", "info"),
        *("contabilizzazione", "buchungsstatus", "transaction status", "stan", "stav", "stare"),
        *("allapot", "durum", "tila", "busena", "statuss"),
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
        *("bank account", "compte bancaire", "nom de compte", "cuenta bancaria", "bankrekening"),
        *("kontobezeichnung", "nome conto", "nome da conta", "nazwa rachunku"),
        # Une même application range plusieurs comptes dans un fichier.
        *("product", "produit", "producto", "prodotto", "produto", "produkt", "termek", "produs"),
        *("proizvod", "produktas", "produkts"),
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
        *(
            "concepto",
            "concepte",
            "descripcion",
            "movimiento",
            "descrizione",
            "descrizione operazioni",
        ),
        *("causale", "operazione", "descricao", "historico", "lancamento", "omschrijving"),
        *("beschrijving", "beschreibung", "beskrivelse", "descriere", "aciklama", "tytul"),
        *("buchungstext", "verwendungszweck", "selgitus", "maksajums", "paskirtis", "opis"),
        *("opis operacji", "tekst", "text", "beskrivning", "forklaring", "rubrik", "selite"),
        *("saaja maksaja", "popis", "title", "zprava pro prijemce", "zprava", "kozlemeny"),
        *("leiras", "megnevezes", "namen", "detalii", "maksajuma merkis", "aprasymas", "skyring"),
        "keterangan",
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
        *("tip", "tipus", "tipas"),
        *("reference de paiement", "zahlungsreferenz", "poznamka", "purpose"),
    )
)
# Une colonne « Type » qui ne dit que « Débit » ou « Crédit » donne le sens.
MAYBE_A_SIDE = frozenset(
    {"type", "transaction type", "typ", "type de transaction", "details", "tipo", "rodzaj"}
)
VALUE_DAY = re.compile(
    r"\b(?:valeur|val|value|[vw]alut\w*|wert\w*|valor|vaartus\w*|rente\w*|ertek\w*|arvo\w*)\b"
)
# Un achat à l'étranger : son montant et sa devise d'origine ne sont pas ceux du compte.
FOREIGN = re.compile(
    r"\b(?:orig\w*|foreign|local|instructed|exchange|change|etranger\w*|en devises?|contre valeur"
    r"|ursprung\w*|fremd\w*|oorspr\w*|extranjer\w*|ester[oai]|francs|puvodni|eredeti"
    r"|oryginaln\w*|utl|utland\w*|valutabel\w*)\b"
)
# « Exchange rate », « Frais de change » : écrits partout, ils ne disent rien de la devise.
RATE_OR_FEE = re.compile(r"\b(?:rate|taux|fees?|frais|commissions?)\b")
# « Montant en devise du compte », « Kwota w walucie rachunku » : les deux mots ensemble disent la
# devise du compte, même à côté de la somme d'origine.
AN_ACCOUNT = re.compile(
    r"\b(?:compte|account|rachunku|uctu|cuenta|conto|conta|rekening|konto|szamla)\b"
)
A_CURRENCY = re.compile(
    r"\b(?:devise|currency|waluta|walucie|mena|mene|divisa|moneda|valuta|moeda|wahrung|penznem)\b"
)
# « Credit Card », « Available Credit » : ces mots-là parlent d'une carte ou d'une limite, pas de
# l'argent reçu.
NOT_MONEY = re.compile(
    r"\b(?:card|carte|cartes|carta|cartao|tarjeta|karte|karta|kort|kaart|kartya"
    r"|ref|reference|referenz|referentie|referencia|riferimento|no|nr|num\w*|id|code|type|typ|tipo"
    r"|available|disponib\w*|disponivel|verfugbar\w*|limit\w*|plafond|line|ligne|linea"
    r"|iban|account|compte|konto|cuenta|conto|conta|rekening)\b"
)
# Le compte de l'autre, pas celui de la personne.
OTHER_PARTY = re.compile(
    r"\b(?:tegenrekening|tegenpartij|contrepartie|counter ?party|partner|payee|payer|beneficiar\w*"
    r"|beneficiaire|saaja|maksja|empfanger|zahlungsbeteiligter|destinat\w*|recipient|sender"
    r"|gegenkonto|contrapart\w*|contropart\w*|protiuc\w*|protistran\w*|kontrahent\w*"
    r"|ellenoldali)\b"
)
# « Account number » est celui de la personne chez une banque, celui du bénéficiaire chez l'autre.
_MAYBE_OF_THE_OTHER = frozenset(
    {"account number", "account no", "iban", "iban bban", "kontonummer", "konto", "szamlaszam"}
    | {"cislo uctu"}
)
# Ceux-là sont toujours ceux de la personne. « Til konto », « IBAN / Konto-Nr. » ne le disent pas.
OWN_ACCOUNT = frozenset(TITLES[ColumnRole.ACCOUNT]) - _MAYBE_OF_THE_OTHER
# Ce que la personne peut dépenser, une moyenne ou une prévision : pas ce qu'elle a.
NOT_THE_BALANCE = re.compile(
    r"\b(?:available|disponible|disponibile|disponivel|disponibel\w*|verfugbar\w*|rendelkezesre"
    r"|dostupn\w*|dostepn\w*|beschikba\w*|tillganglig\w*|kaytettav\w*|vaba|pieejam\w*|autorisee?"
    r"|average|mean|moyen\w*|medio|durchschnitt\w*|gemiddeld\w*|genomsnitt\w*"
    r"|minim\w*|maxim\w*|massimo|mindest\w*"
    r"|prevu\w*|previ[st]\w*|venir|projected|expected|forecast|voraussichtlich\w*)\b"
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
    *("debiteur", "ausgang", "outflow", "outgoing", "terheles", "kiadas", "obciazenie"),
    *("isplata", "breme", "borc", "debets", "debetas"),
    # « 800.00 OD » : un découvert, chez les banques anglaises.
    "od",
)
_IN = (
    *("credit", "credits", "c", "crdt", "cr", "kredit", "kreedit", "k", "credito", "haben", "h"),
    *("abono", "haber", "avere", "a", "in", "entrata", "entree", "entrada", "gutschrift"),
    "deposit",
    *("bij", "crediteur", "eingang", "inflow", "incoming", "jovairas", "bevetel", "uznanie"),
    *("uplata", "dobro", "alacak", "kredits", "kreditas"),
)
# Ce que chaque mot d'une colonne de sens dit du montant : il sort (-1), ou il entre (1).
SIDES: Mapping[str, int] = {**dict.fromkeys(_OUT, -1), **dict.fromkeys(_IN, 1)}
