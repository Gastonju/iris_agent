"""Les mots qui disent à quoi sert une opération.

Une règle trop vague est pire que pas de règle : elle se trompe en silence, alors qu'une opération à
classer se voit. Un mot qui est aussi une ville, un nom de famille ou un mot courant n'est donc ici
qu'avec ce qui lève le doute : un second mot, sa place, ou la façon dont l'argent est passé.

Téléphone et internet sont des abonnements ; trains et bus sont du transport, avions et voitures de
location des voyages ; l'énergie et l'eau vont avec le logement, les amendes avec les impôts.

Dans chaque liste, un pays après l'autre : France, Allemagne, Espagne, Italie, Belgique et Pays-Bas,
Estonie, Royaume-Uni, États-Unis. Un mot collé à un numéro s'écrit en deux : « tele 2 ».
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from decimal import Decimal
from enum import Enum, auto

from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.use_cases.name_merchant import Label, Means, Phrases


class _When(Enum):
    """Les opérations pour lesquelles des mots comptent."""

    ALWAYS = auto()
    # Argent reçu, mais pas rendu par une carte ou un prélèvement : personne n'y verse un salaire.
    RECEIVED = auto()
    # Payé par virement ou par prélèvement, ou en tête du nom : « BIKE RENT » est un vélo.
    PAID = auto()
    BY_TRANSFER = auto()
    # Argent reçu, quand ces mots ouvrent le libellé. Après un nom, c'est un client qui les écrit.
    CREDITED = auto()
    # La banque se sert elle-même : ni carte, ni virement, ni prélèvement.
    BY_THE_BANK = auto()
    # Argent sorti, ou rendu. Reçu sans plus de détail d'une clinique, c'est plutôt un salaire.
    SPENT = auto()
    # Pareil, mais jamais par virement : « VIR HILTON ANNE » va à une personne, et « VIR MARTIN
    # PAUL RESTAURANT » rembourse un ami.
    SPENT_ON_SITE = auto()
    # En tête du nom seulement : « GARAGE DU PORT », mais pas « LE GARAGE », qui est un bar.
    OPENING = auto()
    OPENING_BY_CARD = auto()
    OPENING_BY_DEBIT = auto()
    BY_DEBIT = auto()
    # Ces mots n'apprennent rien, mais ils en cachent un autre : « hôtel de ville ».
    NEVER = auto()


_RECEIVED: Mapping[Category, str] = {
    Category.INCOME: """
        salaire, salaires, paie, paye, remuneration, gratification, indemnites journalieres,
        pension, pensions, retraite, retraites, caf, allocation, allocations, apl, aide, aides,
        prime d activite, prime activite, prime exceptionnelle, prime de noel, france travail,
        pole emploi, bourse, bourses, crous, interets, dividende, dividendes,
        gehalt, gehaltszahlung, lohn, lohnzahlung, bezuge, bezuege, besoldung, ausbildungsvergutung,
        ausbildungsverguetung, kindergeld, elterngeld, arbeitslosengeld, burgergeld, buergergeld,
        wohngeld, bafog, bafoeg, rente, rentenzahlung, familienkasse, krankengeld, zinsen,
        habenzinsen, stipendium,
        nomina, nominas, salario, sueldo, pensiones, prestacion, prestaciones, subsidio, beca,
        becas, intereses, dividendo, dividendos,
        stipendio, stipendi, emolumenti, retribuzione, pensione, inps, assegno unico,
        borsa di studio, interessi, dividendi,
        salaris, loon, uitkering, vakantiegeld, kinderbijslag, zorgtoeslag, huurtoeslag, toeslagen,
        pensioen, uwv, svb, studiefinanciering,
        palk, tootasu, puhkusetasu, peretoetus, lapsetoetus, toetus, oppetoetus,
        sotsiaalkindlustusamet, tootukassa, intress, intressid,
        salary, payroll, wages, wage, stipend, child benefit, universal credit, housing benefit,
        unemployment, social security, ssa treas, direct deposit, direct dep, dir dep, interest,
        dividend, dividends, scholarship, bursary
    """,
    # Une mutuelle qui verse rembourse des soins.
    Category.HEALTH: """
        mutuelle, mutuelles, mgen, mgefi, lmde, heyme, krankenkasse
    """,
}

_BANK_FEES: Mapping[Category, str] = {
    Category.BANK_FEES: """
        frais bancaires, frais bancaire, frais de tenue de compte, frais tenue de compte,
        frais tenue compte, tenue de compte, frais de gestion de compte, forfait bancaire,
        cotisation carte, cotisation cb, cotis carte, cotisation visa, cotisation mastercard,
        cotisation compte, cotisation offre, cotisation bancaire, cotisation annuelle carte,
        cotisation mensuelle carte, cotisation trimestrielle carte, commission d intervention,
        commissions d intervention, commission intervention, commissions intervention,
        interets debiteurs, frais de rejet, frais rejet, frais d incident, frais incident,
        frais d impaye, frais impaye, frais de virement, frais virement, frais vir, frais paiement,
        frais de paiement, frais retrait, frais de retrait, frais carte, frais de change,
        frais change, commission de change, commission change, frais hors zone euro,
        droits de garde, frais de courtage, frais courtage,
        kontofuhrung, kontofuehrung, kontofuhrungsgebuhr, kontofuehrungsgebuehr,
        kontofuhrungsentgelt, kontofuehrungsentgelt, kontogebuhr, kontogebuehr, entgeltabschluss,
        kartenentgelt, kartengebuhr, kartengebuehr, kartenpreis, sollzinsen, dispozinsen,
        auslandseinsatzentgelt, bankgebuhr, bankgebuehr, bankgebuhren, bankgebuehren,
        comision, comisiones, cuota tarjeta, gastos bancarios,
        commissioni, commissione bonifico, commissione prelievo, canone conto, canone carta,
        canone mensile conto, spese tenuta conto, spese di tenuta conto,
        bankkosten, kosten rekening, kosten betaalrekening, kosten betaalpakket, beheerskosten,
        kaartkosten,
        hooldustasu, teenustasu, teenustasud, kaardi kuutasu, konto kuutasu,
        bank fee, bank fees, bank charges, account fee, account fees, monthly maintenance fee,
        account maintenance fee, monthly service fee, overdraft fee, overdraft interest,
        interest charge, interest charged, atm fee, foreign transaction fee,
        international transaction fee, non sterling transaction fee, wire fee, wire transfer fee,
        returned item fee, nsf fee, card delivery fee, premium plan fee, metal plan fee,
        plus plan fee
    """,
}
_TAKEN_BY_THE_BANK: Mapping[Category, str] = {Category.BANK_FEES: "agios, interets"}

# Vers son épargne, ses placements ou un autre de ses comptes, quand le libellé le dit.
_OWN_ACCOUNTS: Mapping[Category, str] = {
    Category.INTERNAL: """
        virement interne, vir interne, compte a compte, cpte a cpte, entre comptes,
        entre mes comptes, entre vos comptes, entre cuentas, giroconto, oma kontode vahel,
        oma konto, eigen rekening, eigen rekeningen, internal transfer, own account, own accounts,
        between accounts, between your accounts, between my accounts, exchanged to, top up by,
        apple pay top up, google pay top up,
        livret a, livret jeune, livret bleu, livret bourso, livret epargne, livret d epargne,
        livret developpement durable, livret de developpement durable, compte sur livret, ldd, ldds,
        epargne logement, plan epargne, plan d epargne, compte epargne, compte d epargne,
        epargne programmee, epargne automatique, versement epargne, epargne pension, compte titres,
        compte titre, achat comptant, vente comptant, achat titres, achat de titres, vente titres,
        vente de titres, ordre de bourse, achat bourse, vente bourse,
        sparkonto, sparbuch, tagesgeld, tagesgeldkonto, festgeld, festgeldkonto, sparplan,
        wertpapiersparplan, wertpapierdepot, bausparvertrag, bausparkasse,
        cuenta ahorro, cuenta ahorros, cuenta de ahorro, cuenta remunerada, plan de pensiones,
        fondo de inversion, fondos de inversion, deposito a plazo,
        conto deposito, libretto risparmio, libretto di risparmio, piano di accumulo,
        fondo pensione, compravendita titoli,
        spaarrekening, spaaropdracht, beleggingsrekening, effectenrekening, pensioensparen,
        saastukonto, kogumiskonto, kogumishoius, tahtajaline hoius, hoius, kasvukonto,
        investeerimiskonto,
        savings account, savings pot, savings vault, cash isa, lifetime isa, stocks shares isa,
        stocks and shares isa, roth ira, 401k, brokerage account,
        trade republic, traderepublic, degiro, flatexdegiro, flatex, smartbroker,
        scalable capital, interactive brokers, ibkr, bourse direct, boursedirect, saxo banque,
        saxo bank, etoro, trading 212, xtb, lightyear, linxea, yomoni, ramify, goodvest, cashbee,
        mon petit placement, myinvestor, indexa capital, finizens, moneyfarm, brand new day,
        meesman, grunfin, freetrade, moneybox, hargreaves lansdown, aj bell, interactive investor,
        vanguard group, vanguard brokerage, charles schwab, fidelity investments, robinhood, etrade,
        e trade, webull, betterment, wealthfront,
        binance, coinbase, coinhouse, bitpanda, bitstamp, bitvavo, crypto com, payward
    """,
}
# Trop courts, ou trop courants, pour compter hors d'un virement.
_OWN_ACCOUNTS_BY_TRANSFER: Mapping[Category, str] = {
    Category.INTERNAL: """
        epargne, livret, livrets, pel, cel, pea, cto, assurance vie, sparen, ahorro, ahorros,
        risparmio, risparmi, spaarpot, saastmine, savings, saving, vault, pocket
    """,
}

# Ce que seul le relevé d'une carte de crédit écrit quand on la rembourse. Ses achats y sont déjà
# comptés : ce paiement n'est ni un revenu, ni une seconde dépense.
_CARD_PAID: Mapping[Category, str] = {
    Category.INTERNAL: """
        paiement merci, paiement recu merci, paiement enregistre merci, paiement internet merci,
        paiement par internet merci, votre paiement merci, votre reglement merci, reglement merci,
        reglement recu merci, reglement enregistre merci, votre versement merci, versement merci,
        prelevement merci, prelevement recu merci, prelevement enregistre merci,
        prelevement automatique merci, prelevement automatique enregistre merci,
        merci de votre paiement, merci pour votre paiement, merci de votre reglement,
        merci pour votre reglement, paiement du releve, reglement du releve,
        einzug des rechnungsbetrages, einzug rechnungsbetrag, zahlung besten dank,
        zahlung vielen dank, zahlung danke, ihre zahlung besten dank, ihre zahlung vielen dank,
        zahlung erhalten besten dank, zahlung erhalten vielen dank,
        zahlung uberweisung erhalten besten dank, zahlung ueberweisung erhalten besten dank,
        zahlungseingang besten dank, zahlungseingang vielen dank, zahlung dankend erhalten,
        lastschrift dankend erhalten, per lastschrift dankend erhalten,
        besten dank fur ihre zahlung, besten dank fuer ihre zahlung,
        vielen dank fur ihre zahlung, vielen dank fuer ihre zahlung,
        pago gracias, su pago gracias, su pago muchas gracias, pago recibido gracias,
        su pago recibido gracias, pago recibido muchas gracias, gracias por su pago,
        muchas gracias por su pago, abono gracias, su abono gracias,
        pagamento grazie, pagamento ricevuto grazie, grazie per il pagamento,
        grazie per il suo pagamento, addebito in c c salvo buon fine,
        geincasseerd vorig saldo, betaling dank u, uw betaling dank u, betaling ontvangen dank u,
        dank u voor uw betaling, bedankt voor uw betaling, hartelijk dank voor uw betaling,
        hartelijk bedankt voor uw betaling,
        payment thank, payment received thank, payment received with thanks, your payment thank,
        automatic payment thank, automatic payment received thank, auto payment thank,
        autopay thank, autopay payment thank, autopay payment received thank,
        online payment thank, online payment received thank, internet payment thank,
        internet payment received thank, mobile payment thank, mobile payment received thank,
        web payment thank, phone payment thank, telephone payment thank, branch payment thank,
        electronic payment thank, electronic payment received thank, direct debit thank,
        direct debit received thank, direct debit payment thank,
        direct debit payment received thank, faster payment thank, faster payment received thank,
        thank you for your payment, thanks for your payment, directpay full balance,
        capital one autopay pymt, capital one mobile pymt, capital one online pymt
    """,
}
# Le même paiement, écrit par le compte d'où il part. Seul, c'est une vraie dépense : Iris ne
# connaît pas alors les achats de cette carte.
_CARD_BILLS = """
    releve differe, debit differe, debit mensuel carte, debit mensuel cb, releve carte, releve cb,
    releve visa, depenses carte, decompte visa, decompte mastercard, etat de depenses,
    carte de credit, carte credit, cartes de credit,
    kreditkartenabrechnung, kreditkarten abrechnung, kreditkarte abrechnung,
    abrechnung kreditkarte, kreditkartenausgleich, kreditkarten ausgleich, ausgleich kreditkarte,
    visa abrechnung, visa abr, mastercard abrechnung, mastercard abr,
    liquidacion tarjeta, liquidacion tarjetas, liquidacion de tarjeta, liquidacion de tarjetas,
    liquidacion de las tarjetas, liquidacion visa, recibo tarjeta, recibo tarjetas,
    recibo de tarjeta, recibo visa, recibo mastercard, pago tarjeta credito,
    pago tarjeta de credito, pago de tarjeta de credito, pago de tarjetas de credito,
    carta di credito, carta credito, carte di credito, estratto conto carta, cartasi, nexi,
    afrekening visa, afrekening mastercard, afrekening kredietkaart, afrekening creditcard,
    uitgavenstaat, international card services, int card services, creditcard,
    krediitkaardi makse, krediitkaardi arve,
    credit card, credit cards, credit crd, crcardpmt, ccpymt, cc pymt, cc payment,
    cardmember serv, cardmember services, payment to crd, american express, amex, applecard,
    barclaycard, capital one, citi card, citi autopay, discover e payment, synchrony bank
"""

# Avant tout nom d'enseigne : un distributeur est souvent celui d'un supermarché.
_CASH: Mapping[Category, str] = {
    Category.CASH: """
        retrait dab, retrait especes, retrait d especes, retrait d argent, retrait gab,
        retrait distributeur, retrait au distributeur, retrait cb, retrait carte,
        retrait par carte, retrait bancontact, retrait automate, retrait guichet, cb retrait du,
        geldautomat, bargeld, bargeldauszahlung, bargeldabhebung, barabhebung, barauszahlung,
        auszahlung bar, bar auszahlung,
        reintegro cajero, reintegro en cajero, cajero, cajero automatico, retirada efectivo,
        retirada de efectivo, disposicion efectivo, disposicion de efectivo,
        prelievo, prelevamento, geldopname, geldautomaat, geldmaat, sularaha, sularahaautomaat,
        cash withdrawal, atm withdrawal, atm withdraw, withdrawal atm, atm cash, cash atm, cash at,
        cash machine, cashpoint
    """,
}
_CASH_BY_THE_BANK: Mapping[Category, str] = {Category.CASH: "retrait"}

_PAID: Mapping[Category, str] = {
    Category.HOUSING: """
        loyer, loyers, charges locatives, charges copropriete, charges de copropriete,
        charges copro, copropriete, appel de fonds, appel de charges, pret immobilier, pret immo,
        credit immobilier,
        miete, kaltmiete, warmmiete, mietzahlung, wohnungsmiete, nebenkosten, hausgeld, hypothek,
        alquiler, comunidad de propietarios, comunidad propietarios, hipoteca, cuota hipoteca,
        prestamo hipotecario,
        affitto, canone locazione, canone di locazione, spese condominiali, condominio, mutuo,
        rata mutuo, huur, hypotheek, korteri uur, uurimakse, kodulaen, kodulaenu, eluasemelaen,
        rent, rental payment, mortgage
    """,
    Category.INSURANCE: """
        mutuelle, mutuelles, harmonie mutuelle, mgen, mgefi, lmde, heyme, malakoff humanis, ag2r,
        apicil, mma iard, krankenkasse
    """,
    Category.EDUCATION: """
        pret etudiant, student loan, student loans, student ln
    """,
}

# Ces mots disent la même chose dans les deux sens : payé, ou rendu.
_BOTH_WAYS: Mapping[Category, str] = {
    Category.TAXES: """
        impot, impots, hotel des impots, taxe fonciere, taxe d habitation, taxe habitation,
        contribution audiovisuelle, amende, amendes, antai, timbre fiscal,
        timbres fiscaux, forfait post stationnement,
        finanzamt, steuer, steuern, kfz steuer, grundsteuer, hauptzollamt, rundfunkbeitrag,
        rundfunk ard, beitragsservice, impuesto, impuestos, f24, imposta di bollo, imposta bollo,
        bollo auto, belasting, gemeentebelasting, gemeentebelastingen, waterschapsbelasting,
        spf finances, fod financien, precompte immobilier, onroerende voorheffing,
        maksu ja tolliamet, emta, maamaks,
        council tax, national insurance, dvla,
        usataxpymt, franchise tax board, property tax, income tax, tax refund, tax ref
    """,
    Category.HEALTH: """
        cpam, c p a m, caisse primaire, assurance maladie
    """,
}

_SERVICES: Mapping[Category, str] = {
    # Ces administrations versent aussi des salaires et des aides.
    Category.TAXES: """
        dgfip, finances publiques, urssaf, agencia tributaria, aeat, agenzia entrate,
        agenzia delle entrate, belastingdienst, hmrc, irs
    """,
    Category.HOUSING: """
        edf, electricite de france, engie, direct energie, totalenergies electricite,
        totalenergies electricite et gaz, ekwateur, ilek, planete oui, mint energie, ohm energie,
        octopus energy, enercoop, eni plenitude, eni gas, gaz de bordeaux,
        gaz electricite de grenoble, gaz et electricite de grenoble, es energies strasbourg, veolia,
        suez eau, saur, lyonnaise des eaux, eau de paris, service des eaux, regie des eaux,
        compagnie des eaux, agence immobiliere, foncia, nexity, citya, studapart,
        residence etudiante, residence universitaire,
        stadtwerke, strom, stromabschlag, eon, e on, enbw, rwe, vattenfall, lichtblick, yello strom,
        eprimo, mainova, rheinenergie, naturstrom, tibber, vonovia, deutsche wohnen, hausverwaltung,
        iberdrola, endesa, naturgy, holaluz, repsol comercializadora, curenergia, energia xxi,
        canal de isabel ii, aguas de barcelona, aguas de valencia, aqualia, emasesa, recibo luz,
        recibo agua, recibo gas,
        enel, servizio elettrico nazionale, sorgenia, a2a energia, acea, hera comm, edison energia,
        iren mercato, bolletta luce, bolletta gas, bolletta acqua, acquedotto,
        eneco, essent, greenchoice, budget energie, energiedirect, oxxio, vitens, waternet, evides,
        brabant water, dunea, electrabel, luminus, bolt energie, fluvius, de watergroep, vivaqua,
        farys, sibelga,
        eesti energia, enefit, elektrum, eesti gaas, tallinna vesi, tartu veevark, utilitas,
        korteriuhistu,
        british gas, scottish power, scottishpower, ovo energy, sse energy, shell energy,
        utility warehouse, thames water, severn trent, united utilities, anglian water,
        yorkshire water, southern water,
        con edison, coned, pg&e, pacific gas and electric, duke energy, dominion energy,
        southern california edison, national grid, xcel energy, florida power light, georgia power,
        comed, dte energy, consumers energy, socalgas, reliant energy, txu energy
    """,
    Category.HEALTH: """
        pharmacie, pharmacies, phie, parapharmacie, docteur, medecin, dentiste, cabinet dentaire,
        centre dentaire, cabinet medical, centre medical, maison medicale, maison de sante,
        centre de sante, laboratoire d analyses, laboratoire analyses, laboratoire de biologie,
        analyses medicales, biogroup, cerballiance, synlab, radiologie, imagerie medicale,
        centre hospitalier, infirmier, infirmiere, kinesitherapeute, kine, osteopathe,
        orthodontiste, orthophoniste, psychologue, psychiatre, dermatologue, ophtalmologue,
        gynecologue, podologue, sage femme, opticien, opticiens, optique, doctolib,
        apotheke, apotheken, arzt, zahnarzt, zahnarztpraxis, arztpraxis, hausarzt, krankenhaus,
        klinikum, physiotherapie, optiker, augenarzt, frauenarzt,
        farmacia, farmacias, parafarmacia, dentista, clinica dental, optica, fisioterapia,
        studio dentistico, studio medico, ottica, poliambulatorio, ospedale,
        apotheek, huisarts, huisartsenpraktijk, tandarts, tandartspraktijk, ziekenhuis,
        fysiotherapie,
        apteek, hambaravi, hambakliinik, haigla, perearst, perearstikeskus, optika, fusioteraapia,
        pharmacy, chemist, chemists, dentist, dental, optician, opticians, physiotherapy,
        urgent care, medical center, medical centre
    """,
    Category.EDUCATION: """
        scolarite, frais scolaires, droits universitaires, inscription universitaire, cvec,
        cantine scolaire, restauration scolaire, restaurant scolaire, periscolaire, creche,
        garderie, cned, auto ecole, autoecole, openclassrooms, udemy, coursera,
        studiengebuhren, studiengebuehren, semesterbeitrag, semestergebuhr, semestergebuehr,
        kitabeitrag, matricula universitaria, matricula universidad, tasas universitarias,
        tasse universitarie, retta scolastica, collegegeld, schoolgeld, kinderopvang, oppemaks,
        lasteaed, tuition, tuition fee, tuition fees, school fees
    """,
    Category.INSURANCE: """
        assurance, assurances, maif, macif, matmut, maaf, gmf, axa, allianz, groupama, generali,
        swisslife, swiss life, aviva, leocare, luko, lovys,
        versicherung, versicherungen, haftpflichtversicherung, krankenversicherung,
        kfz versicherung, huk coburg, huk24, devk, signal iduna, debeka, aok, barmer,
        dak gesundheit, cosmosdirekt,
        seguro, seguros, mapfre, linea directa, mutua madrilena, sanitas, adeslas,
        assicurazione, assicurazioni, polizza, unipol, unipolsai, genertel,
        verzekering, verzekeringen, zorgverzekering, ethias, centraal beheer, interpolis,
        nationale nederlanden, zilveren kruis, ohra, ditzo, menzis,
        kindlustus, liikluskindlustus, kodukindlustus, kaskokindlustus,
        insurance, direct line, hastings direct, bupa, geico, state farm, allstate, progressive ins,
        liberty mutual
    """,
    # Les dons : aucune autre catégorie ne leur va.
    Category.OTHER: """
        croix rouge, unicef, restos du coeur, action contre la faim, medecins sans frontieres,
        medecins du monde, telethon, greenpeace, wwf, amnesty international, secours populaire,
        secours catholique, rotes kreuz, cruz roja, croce rossa, punane rist, red cross,
        la poste, mondial relay, relais colis, colis prive, chronopost, colissimo, dhl, inpost,
        poste italiane, postnl, bpost, omniva, royal mail, evri, usps, fedex
    """,
}

_PLACES: Mapping[Category, str] = {
    Category.GROCERIES: """
        boulangerie, boulangeries, artisan boulanger, maitre boulanger, boulanger patissier,
        patisserie, boucherie, charcuterie, fromagerie, poissonnerie, primeur, primeurs, epicerie,
        supermarche, supermarches, hypermarche, superette, alimentation generale, alimentation,
        fournil, boulang, patissier, chocolatier, chocolaterie, caviste, epicier, fromager,
        mini market, minimarket, mini marche,
        supermarkt, backerei, baeckerei, metzgerei, fleischerei, getrankemarkt, getraenkemarkt,
        supermercado, supermercados, panaderia, fruteria, carniceria, pescaderia,
        supermercato, supermercati, ipermercato, panetteria, panificio, macelleria, salumeria,
        alimentari, bakkerij, slagerij, toidupood, toidukaubad, pagariari,
        supermarket, grocery, groceries, bakery, butcher, butchers
    """,
    Category.OUTINGS: """
        restaurant, restaurants, resto, restauration rapide, brasserie, brasseries, bistro, bistrot,
        pizzeria, pizza, creperie, kebab, doner, tacos, burgers, sushi, snack, salon de the, bar,
        pub, cafe, cafeteria, taverne, coffee, tavern, restau, resto u, burger, bagel, bagels, wok,
        ramen, udon, noodles, bento, sushis, tapas, gelato, tandoori, sandwicherie, saladerie,
        croissanterie, food truck, foodtruck, bubble tea, artisan glacier, cantine, izly, karaoke,
        billard, patinoire, piscine, spectacles,
        gasthaus, gaststatte, gaststaette, biergarten, imbiss, eiscafe, eisdiele,
        restaurante, restaurantes, cerveceria, heladeria, ristorante, trattoria, osteria, gelateria,
        taverna, eetcafe, frituur, friterie, restoran, kohvik, pubi,
        escape game, laser game, karting, stade de france, accor arena, groupama stadium,
        allianz riviera, allianz arena, allianz stadium, matmut atlantique, matmut stadium,
        aviva stadium, emirates stadium, o2 arena, the o2
    """,
    Category.TRANSPORT: """
        carburant, carburants, station service, station essence, dac, station carrefour,
        carrefour station, station auchan, auchan station, station intermarche,
        intermarche station, station leclerc, leclerc station, station u, station super u,
        super u station, hyper u station, peage, peages, telepeage, autoroute, autoroutes, parking,
        parkings, parcmetre, horodateur, stationnement, taxi, taxis, controle technique,
        lavage auto, tramway, autocar, autocars,
        tankstelle, parkhaus, parkschein,
        gasolinera, estacion de servicio, peaje, autopista, autopistas, aparcamiento,
        carburante, benzina, stazione di servizio, pedaggio, autostrada, autostrade, parcheggio,
        tankstation, parkeren, parkeergarage, tankla, parkimine,
        petrol, petrol station, gas station, fuel, car park, car wash, toll road
    """,
    Category.TRAVEL: """
        hotel, hotels, hostel, auberge de jeunesse, camping, campings, chambre d hotes,
        chambres d hotes, gite, gites, voyages, agence de voyage, agence de voyages,
        location voiture, location de voiture, location de voitures,
        jugendherberge, ferienwohnung, reiseburo, reisebuero, autovermietung, mietwagen,
        hostal, alquiler coches, alquiler de coches, alquiler vehiculos, alquiler de vehiculos,
        albergo, agriturismo, autonoleggio, noleggio auto, vakantiepark, autoverhuur, hotell,
        autorent, rent a car, rentacar, car rental
    """,
    Category.SHOPPING: """
        librairie, papeterie, fleuriste, bijouterie, quincaillerie, parfumerie, jardinerie,
        friperie, maroquinerie, mercerie, animalerie, disquaire, brocante, pret a porter,
        cigarette electronique,
        buchhandlung, baumarkt, gartencenter, libreria, ferreteria, papeleria, jugueteria,
        zapateria, ferramenta, profumeria, boekhandel, raamatupood, bookshop, bookstore, florist,
        hardware store, vape shop
    """,
    # Coiffeur, tabac, pressing : des dépenses courantes, sans catégorie à elles.
    Category.OTHER: """
        coiffeur, coiffeuse, coiffeurs, coiffure, barbier, barber, barbershop, onglerie,
        institut de beaute, pressing, laverie, lavomatic, lavomatique, cordonnerie, cordonnier,
        tabac, tabac presse, maison de la presse, photomaton, veterinaire, clinique veterinaire,
        friseur, friseursalon, waschsalon, tierarzt,
        peluqueria, barberia, tintoreria, lavanderia, estanco, veterinario, clinica veterinaria,
        parrucchiere, barbiere, tabaccheria, tabacchi, tintoria,
        kapper, kapsalon, stomerij, wasserette, dierenarts,
        juuksur, juuksurisalong,
        hairdresser, hairdressers, hairdressing, hair salon, nail salon, dry cleaning, dry cleaners,
        launderette, laundrette, laundromat, post office, veterinary
    """,
}

_OPENING: Mapping[Category, str] = {
    # Ailleurs dans le libellé, ce sont aussi des francs suisses.
    Category.SUBSCRIPTIONS: "sfr",
    Category.HEALTH: "hopital, clinique, klinik, clinica, hospital",
    Category.EDUCATION: "universite, lycee, ecole",
    Category.OTHER: "ups, dpd, gls",
    Category.TRANSPORT: "garage",
    Category.OUTINGS: """
        cinema, cinemas, cine, kino, theatre, theater, teatro, musee, museum, museo, concert,
        festival, bowling, aquarium, zoo, discotheque
    """,
}
_OPENING_BY_CARD: Mapping[Category, str] = {
    Category.GROCERIES: "leclerc, picard, cora, penny, norma, jumbo, prisma",
    Category.SHOPPING: "action, boulanger, but, courir, cultura, mango, saturn, target",
    Category.TRANSPORT: """
        total, total energies, totalenergies, eni, repsol, alexela, midas, lime, dott,
        tier mobility, voi technology, transports
    """,
    Category.HEALTH: "boots",
    # Payé par carte, un repas. Prélevé, c'est le loyer d'une chambre.
    Category.OUTINGS: "crous, quick, selecta",
    Category.OTHER: "relay",
}
_OPENING_BY_DEBIT: Mapping[Category, str] = {
    Category.SUBSCRIPTIONS: "free, orange",
    Category.HOUSING: "total, total energies, totalenergies, eni, repsol, alexela",
    Category.INSURANCE: "pacifica",
    # Une aide versée en trop, que l'organisme reprend.
    Category.OTHER: "caf, caisse d allocations familiales, france travail, pole emploi",
}
# Payer un club de sport tous les mois, c'est un abonnement. Par carte, ce peut être un magasin.
_BY_DEBIT: Mapping[Category, str] = {
    Category.SUBSCRIPTIONS: """
        fitness, gym, crossfit, musculation, yoga, pilates, fitnessstudio, gimnasio, palestra,
        sportschool, jousaal, spordiklubi
    """,
}

_SHOPS: Mapping[Category, str] = {
    Category.GROCERIES: """
        carrefour, auchan, intermarche, inter marche, monoprix, monop, franprix, super u, hyper u,
        u express, marche u, lidl, aldi, netto, leader price, grand frais, biocoop, naturalia,
        la vie claire, bio c bon, satoriz, picard surgeles, e leclerc, leclerc drive,
        centre leclerc, geant casino, petit casino, casino shop, vival, proxi, g20, colruyt,
        chronodrive, courses u, houra, toupargel, spar, hellofresh, hello fresh, quitoque,
        too good to go, toogoodtogo, amazon fresh, coccinelle express, coccimarket, cocci market,
        huit a 8, 8 a huit, thiriet, marie blachere, feuillette, eric kayser, maison kayser,
        boulangerie ange, jeff de bruges, leonidas, supermarche match, casino supermarche,
        supermarche casino, casino supermarches, simply market, supeco, monoprix monop, day by day,
        rewe, edeka, kaufland, penny markt, tegut, denns, alnatura, marktkauf, nahkauf, trinkgut,
        flink, getir,
        mercadona, alcampo, eroski, consum, bonpreu, ahorramas, froiz, gadis, hiperdino, supercor,
        hipercor, condis, caprabo,
        esselunga, conad, pam panorama, eurospin, penny market, despar, tigros, ipercoop, naturasi,
        todis, famila,
        delhaize, albert heijn, ah to go, plus supermarkt, dirk van den broek, vomar, hoogvliet,
        nettorama, ekoplaza,
        biedronka, lewiatan, minipreco, bodega aurrera, save a lot, pick n pay,
        rimi, maxima, prisma peremarket, selver, coop, barbora, a1000 market, bolt market,
        tesco, sainsburys, sainsbury s, asda, morrisons, waitrose, m&s simply food, co op,
        iceland foods, ocado, farmfoods, budgens, londis, costcutter,
        walmart, wal mart, kroger, publix, safeway, albertsons, whole foods, wholefds, trader joe s,
        trader joes, costco, sam s club, sams club, wegmans, food lion, giant eagle, stop shop,
        shoprite, harris teeter, sprouts farmers, winn dixie, winco foods, instacart
    """,
    Category.TRANSPORT: """
        sncf, sncf voyages, sncf voyageurs, voyages sncf, ouigo, trainline, ratp, navigo,
        comutitres, ile de france mobilites, tisseo, ilevia, keolis, transdev, semitag, blablacar,
        flixbus, flixtrain, eurostar, thalys, uber, uber trip, bolt, heetch, free now, freenow,
        lyft, cabify, velib, getaround,
        deutsche bahn, db vertrieb, db fernverkehr, db regio, deutschlandticket, bvg,
        mvg automaten, mvg handyticket, mvg munchen, mvg muenchen, hvv, vbb, rmv,
        renfe, alsa, trenitalia, italotreno, atm milano, atac roma,
        sncb, nmbs, stib, mivb, de lijn, ns groep, ns reizigers, ns international, gvb,
        ov chipkaart, ovpay, arriva, connexxion,
        elron, tallinna linnatransport, lux express, luxexpress, tpilet,
        tfl, transport for london, national rail, lner, gwr, avanti west coast, scotrail,
        thameslink, national express, megabus, stagecoach,
        nyct, metrocard, amtrak, greyhound, caltrain, wmata,
        total access, relais total, station total, esso, shell, avia, agip, q8, texaco, lukoil,
        cepsa, galp, petronor, tamoil, aral, omv, neste, circle k, olerex, bp connect, bp express,
        chevron, exxon, exxonmobil, sunoco, quiktrip, sheetz, racetrac,
        ionity, fastned, izivia, freshmile, chargepoint, enbw mobility, tesla supercharger,
        vinci autoroutes, aprr, sanef, cofiroute, escota, ulys, bip go, bipandgo, indigo park,
        parkindigo, effia, q park, qpark, saemes, onepark, paybyphone, pay by phone, easypark,
        parkster, flowbird, apcoa, europark, telepass, telpark, ringgo, ncp limited, justpark,
        e zpass, ezpass, fastrak, parkmobile,
        norauto, feu vert, euromaster, oscaro, carglass, kwik fit, jiffy lube, quick lube, autozone
    """,
    Category.OUTINGS: """
        mcdonalds, mcdonald s, mc donalds, mc donald s, mcdo, burger king, kfc, five guys, subway,
        starbucks, dominos, domino s, pret a manger, buffalo grill, hippopotamus, flunch,
        courtepaille, o tacos, otacos, pokawa, bchef, big fernand, pitaya, class croute,
        cojean, columbus cafe, brioche doree, la mie caline, bistro regent,
        bistrot regent, leon de bruxelles, 3 brasseurs, memphis coffee, del arte, sushi shop,
        planet sushi, eat salad, fresh burritos, chamas tacos, la pataterie, vapiano,
        nandos, nando s, greggs, caffe nero, wagamama, wetherspoon,
        chipotle, taco bell, wendys, wendy s, dunkin, chick fil a, panera bread, popeyes,
        cinnabon, auntie anne s,
        shake shack, tim hortons, telepizza, autogrill, hesburger, exki,
        deliveroo, uber eats, ubereats, just eat, justeat, takeaway com, thuisbezorgd, lieferando,
        wolt, glovo, bolt food, foodora, foodpanda, doordash, grubhub,
        ugc, pathe, gaumont, mk2, kinepolis, megarama, cinemaxx, uci kinowelt, cinestar, cinesa,
        yelmo, apollo kino, cineworld, odeon cinemas, vue cinemas, amc theatres, regal cinemas,
        ticketmaster, fnac spectacles, carrefour spectacles, france billet, billetreduc, weezevent,
        eventbrite, see tickets, seetickets, eventim, piletilevi, disneyland, parc asterix,
        futuroscope, puy du fou, europa park, efteling
    """,
    Category.TRAVEL: """
        booking com, bookingcom, airbnb, abritel, expedia, agoda, hostelworld, ibis, novotel,
        kyriad, campanile, accor, marriott, hilton, hyatt, holiday inn, best western, premier inn,
        travelodge, center parcs, centerparcs, pierre et vacances, belambra, club med, tui, opodo,
        edreams, lastminute, gotogate, mytrip, kiwi com, skyscanner, promovacances, voyage prive,
        hotels com, trip com, omio, rentalcars, getyourguide, air canada, air transat, air
        caraibes, french bee, norwegian air, aegean airlines, air france, airfrance,
        easyjet, ryanair, transavia, vueling, volotea, lufthansa, eurowings,
        klm, iberia, air europa, british airways, wizz air, wizzair, air baltic, airbaltic, finnair,
        ita airways, brussels airlines, tap air portugal, turkish airlines, emirates,
        qatar airways, delta air, united airlines, american airlines, southwest airlines, jetblue,
        alaska air, hertz, europcar, sixt, avis location, avis budget, enterprise rent,
        tallink, viking line, eckero line, corsica ferries, brittany ferries, dfds, p&o ferries
    """,
    Category.SHOPPING: """
        amazon, amzn, fnac, darty, cdiscount, rueducommerce, ldlc, rakuten, back market, backmarket,
        leboncoin, vinted, ebay, etsy, aliexpress, shein, temu, zalando, asos, veepee,
        showroomprive, la redoute, zara, bershka, stradivarius, pull bear, massimo dutti, h&m, c&a,
        primark, lefties, calzedonia, intimissimi, tezenis, snipes, vertbaudet,
        okaidi, petit bateau, jacadi, chaussea, nature decouvertes,
        nature et decouvertes, micromania, king jouet, la grande recre, joueclub, furet du nord,
        bureau vallee, electro depot, maxi zoo, alimentation animale, animalis, nespresso,
        rituals, kiko milano,
        the body shop, l occitane, aroma zone, muji, sostrene grene, levi s, lacoste,
        uniqlo, kiabi, celio, gemo, etam, undiz, promod, jennyfer, pimkie, decathlon, go sport,
        intersport, sport 2000, foot locker, jd sports, nike, adidas, sephora, marionnaud, nocibe,
        yves rocher, ikea, leroy merlin, castorama, brico depot, bricomarche, bricorama,
        mr bricolage, weldom, truffaut, jardiland, gamm vert, conforama, maisons du monde,
        foir fouille, gifi, centrakor, stokomani, flying tiger, gibert joseph, decitre,
        galeries lafayette, bhv, apple store, steam games, steamgames,
        mediamarkt, media markt, dm drogerie, dm drogeriemarkt, dm fil, rossmann, obi, hornbach,
        bauhaus, toom, hagebau, tedi, kik, takko, deichmann, galeria kaufhof, karstadt,
        thalia bucher, thalia buecher, hugendubel, tchibo, about you, aboutyou, woolworth, jysk,
        el corte ingles, corte ingles, pccomponentes, bricomart, primor, druni, casa del libro,
        wallapop, unieuro, mediaworld, euronics, trony, ovs, tigota, feltrinelli, bricocenter,
        bol com, coolblue, hema, kruidvat, etos, trekpleister, blokker, wehkamp, bijenkorf,
        vanden borre, krefel, brico, marktplaats,
        kaubamaja, stockmann, kaup 24, photopoint, hansapost, on24, rahva raamat, sportland,
        ehituse abc, bauhof, k rauta, pepco,
        argos, john lewis, currys, b&q, b&m, screwfix, wickes, homebase, dunelm, matalan,
        next retail, tk maxx, waterstones, whsmith, sports direct, halfords, selfridges,
        best buy, bestbuy, home depot, homedepot, lowe s, lowes, macys, macy s, nordstrom, kohls,
        kohl s, marshalls, ross stores, old navy, barnes noble, office depot, hobby lobby,
        dollar tree, dollar general, five below, ulta beauty, gamestop, wayfair, petco, petsmart
    """,
    Category.HEALTH: """
        optic 2000, krys, afflelou, grandoptical, general d optique, optical center, audika,
        amplifon, fielmann, apollo optik, pearle, hans anders, specsavers, vision express,
        walgreens, cvs, rite aid, labcorp, quest diagnostics
    """,
    Category.SUBSCRIPTIONS: """
        netflix, spotify, deezer, qobuz, disney plus, disneyplus, canal plus, canalplus,
        amazon prime, amzn prime, prime video, primevideo, amazon music, audible, apple com bill,
        apple music, itunes, icloud, google one, google storage, google youtube, youtube premium,
        youtubepremium, hbo max, hbomax, paramount plus, hulu, crunchyroll, dazn, prisma media,
        mediapart, nytimes, new york times, the economist, financial times,
        adobe, microsoft 365, office 365, msft, dropbox, openai, chatgpt, claude ai, anthropic,
        midjourney, github, notion labs, canva, figma, perplexity, discord, elevenlabs, hostinger,
        squarespace, babbel, kindle unltd, kindle unlimited, cafeyn, nordvpn, expressvpn,
        surfshark, protonmail,
        dashlane, grammarly, deepl, linkedin, duolingo, strava, tinder, patreon, twitch, ovh,
        ovhcloud, ionos, xbox game pass, playstation plus, nintendo switch online,
        basic fit, basicfit, fitness park, neoness, keep cool, keepcool, l orange bleue,
        orange bleue, on air fitness, gigafit, salle de sport, mcfit, fitx, clever fit,
        fitness first, urban sports club, puregym, pure gym, the gym group, anytime fitness,
        planet fitness, la fitness, 24 hour fitness, total fitness, david lloyd, myfitness,
        free mobile, free telecom, free hautdebit, free haut debit, freebox, orange sa,
        orange mobile, orange internet, orange france, orange belgium, orange espagne, sosh,
        red by sfr, bouygues telecom, bouyguestelecom, la poste mobile, nrj mobile, prixtel, lebara,
        lycamobile, syma mobile, youprice, auchan telecom, carrefour mobile, fibre optique,
        telekom, vodafone, telefonica, o2 online, o2 fibra, o2 uk, congstar, 1 1 telecom, 1und1,
        1 und 1, freenet, winsim, drillisch, aldi talk, klarmobil, netcologne,
        movistar, yoigo, masmovil, pepephone, digi spain, digi mobil, lowi, jazztel, euskaltel,
        telecom italia, wind tre, windtre, iliad, fastweb, ho mobile, postemobile, sky italia,
        proximus, telenet, kpn, ziggo, odido, t mobile, tele 2, simyo, youfone, budget thuis,
        telia, elisa eesti, elisa teleteenused,
        british telecom, bt group, sky digital, sky uk, sky mobile, virgin media, ee limited,
        giffgaff, three co uk, hutchison 3g, h3g, talktalk, tesco mobile, voxi, plusnet, now tv,
        tv licence, tv licensing, verizon, at&t, tmobile, comcast, xfinity, mint mobile,
        cricket wireless, google fi, directv, siriusxm, sirius xm
    """,
}

# Après les enseignes : un abonnement de train est du transport.
_OTHERWISE: Mapping[Category, str] = {
    Category.SUBSCRIPTIONS: """
        abonnement, abonnements, abo, subscription, subscriptions, membership, suscripcion,
        abbonamento
    """,
}

# En tête du nom seulement : ailleurs, « hôtel de ville » dit où est le commerce.
_NOT_HOTELS: Mapping[Category, str] = {
    Category.OTHER: "hotel de ville, hotel de police, hotel du departement, hotel de region",
    Category.HEALTH: "hotel dieu",
    Category.SHOPPING: "hotel des ventes",
    Category.BANK_FEES: "coop pank",
}

_HIDING: Mapping[Category, str] = {
    Category.TO_SORT: """
        hotel de ville, hotel de police, hotel dieu, hotel du departement, hotel de region,
        hotel des ventes, du carrefour, le carrefour, francois truffaut, pocket money,
        rue du docteur, avenue du docteur, av du docteur, boulevard du docteur, bd du docteur,
        place du docteur, caisse d epargne, caisse epargne, savings bank, axa banque, axa bank,
        carrefour banque, orange bank, coop pank, co op bank, assurance vie, trop paye, trop percu,
        point retrait, retrait colis, retrait magasin, bourse du travail, bourse aux vetements,
        bar tabac, tabac bar, cafe tabac, tabac cafe, bar a ongles, nail bar, brow bar, bar le duc,
        bar sur aube, bar sur seine, clinique du telephone, camping gaz, bowling green,
        orange county, penny lane, total wine,
        rent the runway, bauhaus museum, pago seguro, comision europea, transferencia pel,
        agios nikolaos, agios georgios, agios ioannis, agios dimitrios, help uber com, amzn com bill
    """,
}

# Étage par étage : le premier où un mot compte donne la catégorie. Quand un étage en donne deux,
# Iris ne tranche pas.
_FLOORS: tuple[tuple[tuple[_When, Mapping[Category, str]], ...], ...] = (
    ((_When.RECEIVED, _RECEIVED),),
    ((_When.ALWAYS, _BANK_FEES), (_When.BY_THE_BANK, _TAKEN_BY_THE_BANK)),
    (
        (_When.ALWAYS, _OWN_ACCOUNTS),
        (_When.BY_TRANSFER, _OWN_ACCOUNTS_BY_TRANSFER),
        (_When.CREDITED, _CARD_PAID),
    ),
    ((_When.SPENT, _CASH), (_When.BY_THE_BANK, _CASH_BY_THE_BANK)),
    ((_When.PAID, _PAID),),
    ((_When.ALWAYS, _BOTH_WAYS), (_When.SPENT, _SERVICES), (_When.SPENT_ON_SITE, _PLACES)),
    (
        (_When.OPENING, _OPENING),
        (_When.OPENING_BY_CARD, _OPENING_BY_CARD),
        (_When.OPENING_BY_DEBIT, _OPENING_BY_DEBIT),
    ),
    ((_When.SPENT_ON_SITE, _SHOPS),),
    (
        (_When.SPENT_ON_SITE, _OTHERWISE),
        (_When.OPENING, _NOT_HOTELS),
        (_When.BY_DEBIT, _BY_DEBIT),
    ),
    ((_When.NEVER, _HIDING),),
)
_RULES = Phrases(
    ((floor, when, category), words)
    for floor, tables in enumerate(_FLOORS)
    for when, table in tables
    for category, words in table.items()
)
# Vrai pour l'argent reçu par la carte, faux pour celui qui sort du compte.
_CARD_PAYMENTS = Phrases(((False, _CARD_BILLS), (True, _CARD_PAID[Category.INTERNAL])))
# Le compte d'où part ce paiement, lui, ne remercie personne.
_THANKS = frozenset("bedankt dank danke dankend gracias grazie merci thank thanks".split())


def recognise(label: Label, amount: Decimal) -> Category | None:
    """Catégorie que disent les mots d'un libellé.

    Args:
        label: Le libellé, lu.
        amount: Montant de l'opération, négatif quand l'argent sort.

    Returns:
        `TO_SORT` si ses mots en disent plusieurs, `None` s'ils n'en disent aucune.
    """
    said: defaultdict[int, set[Category]] = defaultdict(set)
    for start, _, meanings in _RULES.find(label.words):
        is_opening = _opens(label, start)
        for floor, when, category in meanings:
            if _counts(when, label.means, amount, is_opening):
                said[floor].add(category)
    if not said:
        return None
    first = said[min(said)]
    return first.pop() if len(first) == 1 else Category.TO_SORT


def pays_a_card(label: Label, amount: Decimal) -> bool:
    """Vrai si ces mots disent que l'on paie sa carte de crédit, vus du compte ou de la carte.

    Args:
        label: Le libellé, lu.
        amount: Montant de l'opération, négatif quand l'argent sort.
    """
    found = _CARD_PAYMENTS.find(label.words)
    is_told = any((amount > 0) in meanings for _start, _end, meanings in found)
    return is_told and Means.PURCHASE not in label.means


def thanks_for_a_payment(label: Label) -> bool:
    """Vrai si ces mots sont ceux d'une carte de crédit, qui remercie d'avoir été payée.

    Args:
        label: Le libellé, lu.
    """
    return any(
        True in meanings and _opens(label, start) and not _THANKS.isdisjoint(label.words[start:end])
        for start, end, meanings in _CARD_PAYMENTS.find(label.words)
    )


def _opens(label: Label, start: int) -> bool:
    """Vrai si ces mots commencent le libellé, ou le nom qu'il contient."""
    return not start or label.places[:1] == (start,)


def _counts(when: _When, means: frozenset[Means], amount: Decimal, is_opening: bool) -> bool:
    is_given_back = amount > 0 and Means.REFUND in means
    is_on_site = Means.TRANSFER not in means or is_given_back
    is_spent = amount < 0 or is_given_back or Means.CARD in means or Means.DEBIT in means
    match when:
        case _When.ALWAYS:
            return True
        case _When.RECEIVED:
            return amount > 0 and Means.CARD not in means and Means.DEBIT not in means
        case _When.PAID:
            is_told = Means.TRANSFER in means or Means.DEBIT in means or is_opening
            return is_spent and Means.CARD not in means and is_told
        case _When.BY_TRANSFER:
            return Means.TRANSFER in means
        case _When.CREDITED:
            return amount > 0 and is_opening
        case _When.BY_THE_BANK:
            return amount < 0 and not means
        case _When.SPENT:
            return is_spent
        case _When.SPENT_ON_SITE:
            return is_spent and is_on_site
        case _When.OPENING:
            return is_spent and is_on_site and is_opening
        case _When.OPENING_BY_CARD:
            return Means.CARD in means and is_on_site and is_opening
        case _When.OPENING_BY_DEBIT:
            return Means.DEBIT in means and is_opening
        case _When.BY_DEBIT:
            return Means.DEBIT in means and Means.PURCHASE not in means
        case _When.NEVER:
            return False
