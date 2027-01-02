"""Traductions anglaises de l'écran du Finance Tracker."""

from __future__ import annotations

FINANCE_TEXTS: dict[str, str] = {
    # Onglets et états de l'écran.
    "Opérations": "Transactions",
    "Budget": "Budget",
    "Échéances": "Due dates",
    "Comptes": "Accounts",
    "Devise montrée": "Currency shown",
    "Finance Tracker est en pause": "Finance Tracker is paused",
    "Active-le pour voir tes comptes. Tes données sont toujours là.": (
        "Enable it to see your accounts. Your data is still there."
    ),
    "Iris ouvre tes comptes…": "Iris is opening your accounts…",
    "Iris n'arrive pas à ouvrir tes comptes": "Iris can't open your accounts",
    "Rien n'est effacé. Soit ton PC ne donne pas la clé qui ouvre tes comptes, soit leur fichier "
    "est abîmé, soit il vient d'un Iris plus récent. Redémarre ton PC, puis rouvre Iris. Si rien "
    "ne change, mets Iris à jour. En dernier recours, tu peux repartir de zéro.": (
        "Nothing is erased. Either your PC won't give the key that opens your accounts, or their "
        "file is damaged, or it comes from a newer Iris. Restart your PC, then open Iris again. If "
        "nothing changes, update Iris. As a last resort, you can start from scratch."
    ),
    "Repartir de zéro": "Start from scratch",
    "Repartir de zéro ?": "Start from scratch?",
    "L'ancien fichier sera mis de côté, pas effacé. Mais Iris ne saura sans doute plus le lire : "
    "il faudra importer tes relevés à nouveau.": (
        "The old file will be set aside, not erased. But Iris probably won't be able to read it "
        "any more: you'll have to import your statements again."
    ),
    "Si une banque était connectée, retire aussi ton accord sur son site.": (
        "If a bank was connected, withdraw your consent on its website too."
    ),
    "Vois où part ton argent": "See where your money goes",
    "Iris range tes dépenses par catégorie, suit ton budget, et t'annonce ce qui est à payer "
    "bientôt. Il lui faut seulement le relevé de ton compte.": (
        "Iris sorts your spending by category, tracks your budget, and tells you what is due "
        "soon. All it needs is your bank statement."
    ),
    "Sur le site de ta banque, ouvre ton compte et cherche « Télécharger » ou « Exporter ». Prends "
    "un fichier tableau (Excel ou CSV) si elle en propose un, sinon un PDF.": (
        "On your bank's website, open your account and look for “Download” or “Export”. Take a "
        "spreadsheet file (Excel or CSV) if there is one, otherwise a PDF."
    ),
    "Tout reste sur ton PC, dans un fichier que seul Iris peut lire. Iris ne te demande jamais "
    "l'accès à ta banque.": (
        "Everything stays on your PC, in a file only Iris can read. Iris never asks for access to "
        "your bank."
    ),
    "Ce qu'Iris garde reste sur ce PC, dans un fichier que lui seul peut lire, et n'est envoyé à "
    "personne.": (
        "What Iris keeps stays on this PC, in a file only Iris can read, and isn't sent to anyone."
    ),
    "Aucune opération pour l'instant": "No transactions yet",
    "Importe un relevé de ta banque pour voir où part ton argent.": (
        "Import a statement from your bank to see where your money goes."
    ),
    # Accueil d'Iris.
    "budget dépassé": "budget exceeded",
    "budgets dépassés": "budgets exceeded",
    "opération à classer": "transaction to sort",
    "opérations à classer": "transactions to sort",
    "{n} paiement à venir": "{n} payment coming up",
    "{n} paiements à venir": "{n} payments coming up",
    # Catégories.
    "Logement": "Housing",
    "Sorties et restaurants": "Going out and restaurants",
    "Shopping": "Shopping",
    "Abonnements": "Subscriptions",
    "Études": "Education",
    "Voyages": "Travel",
    "Assurances": "Insurance",
    "Impôts": "Taxes",
    "Frais bancaires": "Bank fees",
    "Retraits d'espèces": "Cash withdrawals",
    "Virements à quelqu'un": "Transfers to someone",
    "Divers": "Miscellaneous",
    "Revenus": "Income",
    "Entre tes comptes": "Between your accounts",
    "À classer": "To sort",
    "Catégorie": "Category",
    "Catégorie de {label}": "Category of {label}",
    # Devises.
    "Zloty": "Zloty",
    "Couronne tchèque": "Czech koruna",
    "Forint": "Forint",
    "Leu roumain": "Romanian leu",
    "Livre turque": "Turkish lira",
    "Dirham marocain": "Moroccan dirham",
    "Dinar algérien": "Algerian dinar",
    "Dinar tunisien": "Tunisian dinar",
    "Franc CFA d'Afrique de l'Ouest": "West African CFA franc",
    "Franc CFA d'Afrique centrale": "Central African CFA franc",
    # Vue d'ensemble.
    "Dépensé": "Spent",
    "Reçu": "Received",
    "Reste du mois": "Left over",
    "Les remboursements sont déduits. L'argent que tu déplaces entre tes propres comptes ne compte "
    "pas. S'il change de devise, vérifie-le : Iris n'en est pas toujours sûr. Pareil quand tu "
    "paies une carte de crédit qu'Iris suit aussi : ses achats sont déjà comptés.": (
        "Refunds are deducted. Money you move between your own accounts doesn't count. If it "
        "changes currency, check it: Iris isn't always sure. The same goes for paying a credit "
        "card that Iris also tracks: its purchases are already counted."
    ),
    "L'argent que tu déplaces entre tes propres comptes ne compte pas. S'il change de devise, "
    "vérifie-le : Iris n'en est pas toujours sûr.": (
        "Money you move between your own accounts doesn't count. If it changes currency, check it: "
        "Iris isn't always sure."
    ),
    "Ce que tu as reçu, moins ce que tu as dépensé.": "What you received, minus what you spent.",
    "{what}, mois après mois": "{what}, month after month",
    "comme en {month}": "same as in {month}",
    "{amount} de plus qu'en {month}": "{amount} more than in {month}",
    "{amount} de moins qu'en {month}": "{amount} less than in {month}",
    "Chiffres jusqu'au {day}": "Figures up to {day}",
    "Chiffres à partir du {day}": "Figures from {day}",
    "Chiffres du {first} au {last}": "Figures from {first} to {last}",
    "Il manque sans doute un relevé de ce mois pour : {names}. Ces chiffres sont donc "
    "incomplets.": (
        "A statement for this month is probably missing for: {names}. So these figures are "
        "incomplete."
    ),
    "Tes chiffres s'arrêtent en {month}. Importe le relevé suivant pour être à jour.": (
        "Your figures stop in {month}. Import the next statement to be up to date."
    ),
    "En pointillés : mois incomplet.": "Dotted: incomplete month.",
    "Un tiret : il manque un relevé.": "A dash: a statement is missing.",
    "mois incomplet": "incomplete month",
    "En rouge : budget dépassé.": "Red: budget exceeded.",
    "Où part ton argent": "Where your money goes",
    "Aucune dépense connue pour ce mois.": "No known spending for this month.",
    "Plus remboursé que payé, donc absent du dessin : {names}.": (
        "More refunded than paid, so not in the chart: {names}."
    ),
    "{n} budget dépassé": "{n} budget exceeded",
    "{n} budgets dépassés": "{n} budgets exceeded",
    "{spent} sur {budget}": "{spent} out of {budget}",
    "dépassé de {amount}": "over by {amount}",
    "Voir le budget": "See the budget",
    "Mois par mois, en {currency}": "Month by month, in {currency}",
    "Reçu et dépensé": "Received and spent",
    "À suivre mois par mois": "To follow month by month",
    "Au-dessus de chaque mois, ce qu'il en reste.": "Above each month, what is left of it.",
    "Clique sur un mois pour l'ouvrir.": "Click a month to open it.",
    "{n} M": "{n}m",
    "À payer bientôt": "Due soon",
    "Aucun paiement attendu dans les 60 jours.": "No payment expected in the next 60 days.",
    "Iris a besoin de trois mois de relevés pour repérer tes prélèvements.": (
        "Iris needs three months of statements to spot your direct debits."
    ),
    "Il manque les prélèvements de {account} : Iris ne connaît ce compte que jusqu'au {day}.": (
        "Direct debits from {account} are missing: Iris only knows this account up to {day}."
    ),
    "Il manque à Iris un relevé récent pour repérer tes prélèvements.": (
        "Iris lacks a recent statement to spot your direct debits."
    ),
    "{n} commerce classé par Iris": "{n} shop sorted by Iris",
    "{n} commerces classés par Iris": "{n} shops sorted by Iris",
    "Tous mois confondus, et déjà comptés. Iris se trompe environ une fois sur dix : corrige ce "
    "qui est faux, puis accepte le reste d'un clic.": (
        "All months together, and already counted. Iris is wrong about one time in ten: correct "
        "what is wrong, then accept the rest in one click."
    ),
    "{n} proposition d'Iris": "{n} suggestion from Iris",
    "{n} propositions d'Iris": "{n} suggestions from Iris",
    "Tous mois confondus. À vérifier : Iris se trompe sur un commerce sur trois, et ne sait pas si "
    "un virement va vers un autre compte à toi. Corrige ce qui est faux, puis accepte le reste "
    "d'un clic. En attendant, ces montants restent dans « À classer ».": (
        "All months together. Please check: Iris is wrong on one shop in three, and cannot tell "
        "whether a transfer goes to another account of yours. Correct what is wrong, then accept "
        "the rest in one click. Until then, these amounts stay under “To sort”."
    ),
    "Tout accepter": "Accept all",
    "Catégorie devinée par Iris": "Category guessed by Iris",
    "Iris propose : {category}": "Iris suggests: {category}",
    "Tous mois confondus. Ton choix vaut pour toutes les opérations du marchand, et pour les "
    "suivantes. « Revenus » ne vaut que pour l'argent reçu.": (
        "All months together. Your choice applies to all the merchant's transactions, and to the "
        "next ones. “Income” only applies to money received."
    ),
    "{n} opération ajoutée": "{n} transaction added",
    "{n} opérations ajoutées": "{n} transactions added",
    "Tu peux encore la retirer.": "You can still remove it.",
    "Tu peux encore les retirer.": "You can still remove them.",
    "Retirer ces opérations ?": "Remove these transactions?",
    "Iris retirera tout ce que ton dernier relevé a ajouté. Ce que tu avais avant ne change pas.": (
        "Iris will remove everything your last statement added. What you had before doesn't change."
    ),
    # Opérations.
    "{n} opération": "{n} transaction",
    "{n} opérations": "{n} transactions",
    "{operations} · Argent entré moins argent sorti : {amount}": (
        "{operations} · Money in minus money out: {amount}"
    ),
    "Voir plus ({n})": "Show more ({n})",
    "Chercher une opération": "Search transactions",
    "Tous les mois": "All months",
    "Toutes les catégories": "All categories",
    "Tous les comptes": "All accounts",
    "Aucune opération ne correspond.": "No transaction matches.",
    "Ranger dans « {category} » :": "File under “{category}”:",
    "Les {n} opérations de ce marchand, et les suivantes": (
        "This merchant's {n} transactions, and the next ones"
    ),
    "Les {n} entrées d'argent de ce marchand, et les suivantes": (
        "The {n} amounts received from this merchant, and the next ones"
    ),
    "Celle-ci et les suivantes": "This one and the next ones",
    "Seulement celle-ci": "Only this one",
    "Effacer {name}": "Erase {name}",
    "Effacer cette opération ?": "Erase this transaction?",
    "{label}, {amount}. Iris ne la montrera plus, et ne la reprendra pas d'un prochain relevé. "
    "Pour la reconnaître, il la garde sur ce PC, dans un fichier que lui seul peut lire. Rien ne "
    "change dans ta banque.": (
        "{label}, {amount}. Iris won't show it any more, and won't take it from a future "
        "statement. To recognise it, Iris keeps it on this PC, in a file only Iris can read. "
        "Nothing changes at your bank."
    ),
    # Budget.
    "Budget de chaque mois": "Monthly budget",
    "Écris ce que tu veux dépenser au plus. Vide une case pour ne plus en avoir.": (
        "Write the most you want to spend. Empty a box to stop having one."
    ),
    "Ton budget n'a pas changé.": "Your budget hasn't changed.",
    "Budget : {name}": "Budget: {name}",
    "Reste du budget": "Left in the budget",
    "Dépassement": "Overspent",
    "Dépensé sur ces budgets": "Spent from these budgets",
    "Dans les catégories qui en ont un.": "In the categories that have one.",
    "Total des budgets": "Total budget",
    "Toutes catégories confondues.": "All categories together.",
    "reste {amount}": "{amount} left",
    "{n} opération de ce mois ne compte dans aucun budget, tant que tu ne l'as pas classée.": (
        "{n} transaction this month doesn't count towards any budget until you sort it."
    ),
    "{n} opérations de ce mois ne comptent dans aucun budget, tant que tu ne les as pas "
    "classées.": (
        "{n} transactions this month don't count towards any budget until you sort them."
    ),
    "Les classer": "Sort them",
    # Échéances.
    "Ajouter une échéance": "Add a due date",
    "Modifier une échéance": "Edit a due date",
    "Tes échéances": "Your due dates",
    "À payer d'ici un mois": "To pay within a month",
    "Les prochains paiements": "The next payments",
    "Iris repère les prélèvements qui reviennent dans tes opérations, et ajoute les échéances que "
    "tu entres toi-même. Il montre la prochaine date de chaque paiement, 60 jours à l'avance au "
    "plus, et ne paie rien à ta place.": (
        "Iris spots the direct debits that come back in your transactions, and adds the due dates "
        "you enter yourself. It shows the next date of each payment, at most 60 days ahead, and "
        "never pays anything for you."
    ),
    "attendu depuis hier": "expected since yesterday",
    "attendu depuis {n} jours": "expected {n} days ago",
    "{n} paiement": "{n} payment",
    "{n} paiements": "{n} payments",
    "{n} paiement dont le montant n'est pas connu": "{n} payment of an unknown amount",
    "{n} paiements dont le montant n'est pas connu": "{n} payments of an unknown amount",
    "plus {n} dont le montant n'est pas connu": "plus {n} of an unknown amount",
    "montant variable": "variable amount",
    "montant non précisé": "amount not given",
    "payé {n} fois de suite": "paid {n} times in a row",
    "Ne plus me prévenir": "Stop reminding me",
    "Ne plus te prévenir ?": "Stop reminding you?",
    "« {name} » : Iris ne te préviendra plus de ce prélèvement. Il continue quand même : pour "
    "l'arrêter, demande-le à ta banque ou au marchand.": (
        "“{name}”: Iris will no longer remind you of this direct debit. It still goes on: to stop "
        "it, ask your bank or the merchant."
    ),
    "Retirer cette échéance ?": "Remove this due date?",
    "« {name} » disparaîtra de tes échéances. Rien ne change dans ta banque.": (
        "“{name}” will disappear from your due dates. Nothing changes at your bank."
    ),
    "Nom": "Name",
    "Date": "Date",
    "Se répète": "Repeats",
    "Montant, si tu le connais": "Amount, if you know it",
    "Impôt sur le revenu": "Income tax",
    "Une seule fois": "Only once",
    "Chaque mois": "Every month",
    "Tous les 3 mois": "Every 3 months",
    "Chaque année": "Every year",
    "Donne-lui un nom, comme « Impôt sur le revenu ».": "Give it a name, such as “Income tax”.",
    "Écris un montant au-dessus de zéro, comme 250 ou 49,90.": (
        "Write an amount above zero, such as 250 or 49.90."
    ),
    "Écris deux chiffres au plus après la virgule : « 1,234 » peut se lire 1 234, ou un peu plus "
    "de 1.": (
        "Write at most two digits after the decimal point: “1,234” can mean over a thousand, or a "
        "little over 1."
    ),
    "Ou laisse la case vide.": "Or leave the box empty.",
    "Choisis la devise.": "Choose the currency.",
    "Cette date est déjà passée : choisis-en une à venir.": (
        "This date has already passed: choose one to come."
    ),
    "Prélèvements dont Iris ne te prévient plus": "Direct debits Iris no longer reminds you of",
    "vers le 1er du mois": "around the 1st of the month",
    "vers le {n} du mois": "around day {n} of the month",
    "Me prévenir à nouveau": "Remind me again",
    # Comptes.
    "Tes comptes": "Your accounts",
    "Solde total": "Total balance",
    "La somme du dernier solde connu de chaque compte.": (
        "The sum of the latest known balance of each account."
    ),
    "La somme du dernier solde connu de tes comptes dans cette devise.": (
        "The sum of the latest known balance of your accounts in this currency."
    ),
    "Sans {names} : son solde est inconnu.": "Without {names}: its balance is unknown.",
    "Sans {names} : leurs soldes sont inconnus.": "Without {names}: their balances are unknown.",
    "Solde inconnu : {names}": "Unknown balance: {names}",
    "solde inconnu": "unknown balance",
    "solde du {day}": "balance on {day}",
    "au {day}": "on {day}",
    "Ces soldes ne sont pas tous du même jour.": "These balances are not all from the same day.",
    "Renommer": "Rename",
    "Renommer un compte": "Rename an account",
    "Nom du compte": "Account name",
    "Donne un nom à ce compte.": "Give this account a name.",
    "Effacer ce compte ?": "Erase this account?",
    "Iris effacera « {name} » et toutes ses opérations.": (
        "Iris will erase “{name}” and all its transactions."
    ),
    "Si tu as viré de l'argent entre ce compte et un autre, l'autre moitié du virement pourra "
    "compter comme une dépense ou une rentrée d'argent.": (
        "If you moved money between this account and another one, the other half of the transfer "
        "may then count as spending or as money received."
    ),
    "Il ne le lira plus dans ta banque, sauf si tu connectes à nouveau cette banque.": (
        "It won't read it from your bank any more, unless you connect this bank again."
    ),
    "Rien ne change dans ta banque.": "Nothing changes at your bank.",
    "Tout effacer": "Erase everything",
    "Tout effacer ?": "Erase everything?",
    "Iris effacera pour de bon tes comptes, tes opérations, ton budget et tes échéances. Tu ne "
    "pourras pas revenir en arrière. Rien ne change dans ta banque.": (
        "Iris will erase your accounts, transactions, budget and due dates for good. You won't be "
        "able to undo it. Nothing changes at your bank."
    ),
    "Tes banques seront aussi déconnectées.": "Your banks will also be disconnected.",
    # Connexion directe à une banque.
    "Connexion à ta banque": "Connection to your bank",
    "Iris peut lire tes comptes sans relevé à importer. Il passe par Enable Banking, un service "
    "européen : tu donnes ton accord sur la page de ta banque, et ton mot de passe ne passe jamais "
    "par Iris. Enable Banking reçoit ton pays, le nom de ta banque et ta langue, et voit passer "
    "tes opérations. Iris relit tes comptes deux fois par jour. Il peut lire tes soldes et tes "
    "opérations, jamais payer. Il les garde sur ce PC, dans un fichier que seul Iris peut lire.": (
        "Iris can read your accounts without a statement to import. It goes through Enable "
        "Banking, a European service: you give your consent on your bank's page, and your password "
        "never goes through Iris. Enable Banking receives your country, your bank's name and your "
        "language, and sees your transactions go through. Iris reads your accounts again twice a "
        "day. It can read your balances and transactions, never pay. It keeps them on this PC, in "
        "a file only Iris can read."
    ),
    "Si tu retires ton accord, tes banques sont déconnectées.": (
        "If you withdraw your consent, your banks are disconnected."
    ),
    "J'accepte": "I accept",
    "Tu peux changer d'avis quand tu veux, dans « Consentements ».": (
        "You can change your mind whenever you want, in “Consents”."
    ),
    "Iris relit tes comptes deux fois par jour, tant qu'il est ouvert.": (
        "Iris reads your accounts again twice a day, as long as it is open."
    ),
    "Connecter une autre banque": "Connect another bank",
    "Pays de ta banque": "Your bank's country",
    "Nom de ta banque": "Your bank's name",
    "Et {n} autre : tape son nom.": "And {n} more: type its name.",
    "Et {n} autres : tape leur nom.": "And {n} more: type their name.",
    "Aucune banque de ce nom dans ce pays.": "No bank of that name in this country.",
    "Un instant…": "One moment…",
    "Iris lit tes comptes…": "Iris is reading your accounts…",
    "Donne ton accord sur la page de ta banque, qui vient de s'ouvrir dans ton navigateur. À la "
    "fin, il arrive sur une page qui ne s'affiche pas : c'est normal. Copie son adresse, tout en "
    "haut du navigateur, et colle-la ici.": (
        "Give your consent on your bank's page, which has just opened in your browser. At the end, "
        "it reaches a page that doesn't load: that's normal. Copy its address, at the very top of "
        "the browser, and paste it here."
    ),
    "Adresse de la dernière page": "Address of the last page",
    "Continuer": "Continue",
    "Mettre à jour": "Update",
    "Vérifier": "Check",
    "Renouveler": "Renew",
    "Déconnecter": "Disconnect",
    "Déconnecter cette banque ?": "Disconnect this bank?",
    "Iris ne lira plus tes comptes chez {name}. Ceux qui sont déjà dans Iris y restent.": (
        "Iris will no longer read your accounts at {name}. Those already in Iris stay there."
    ),
    "Iris peut lire jusqu'au {day}": "Iris can read until {day}",
    "Iris pouvait lire jusqu'au {day}": "Iris could read until {day}",
    "Iris ne peut plus lire": "Iris can no longer read",
    "dernière lecture : {when}": "last read: {when}",
    "jamais lue": "never read",
    "Prochaine lecture possible : {when}": "Next reading possible: {when}",
    "{day} à {time}": "{day} at {time}",
    "Renouvelle ton accord pour qu'Iris continue à lire tes comptes.": (
        "Renew your consent so that Iris can keep reading your accounts."
    ),
    "{n} nouveau compte à ajouter": "{n} new account to add",
    "{n} nouveaux comptes à ajouter": "{n} new accounts to add",
    "Fais-le avant de fermer Iris : ta banque ne redonnera peut-être pas les opérations les plus "
    "anciennes.": (
        "Do it before you close Iris: your bank may not give the oldest transactions again."
    ),
    "{n} opération à vérifier": "{n} transaction to check",
    "{n} opérations à vérifier": "{n} transactions to check",
    "Iris a besoin de toi pour ta banque": "Iris needs you for your bank",
    "Impossible de joindre le service. Vérifie ta connexion à Internet, puis réessaie.": (
        "The service can't be reached. Check your Internet connection, then try again."
    ),
    "Le service qui lit tes comptes n'a pas bien répondu. Réessaie un peu plus tard.": (
        "The service that reads your accounts didn't answer properly. Try again a little later."
    ),
    "Ta banque ne répond pas pour l'instant. Réessaie dans quelques heures.": (
        "Your bank isn't answering for now. Try again in a few hours."
    ),
    "Un de tes comptes n'a pas bien répondu cette fois-ci. Iris réessaiera.": (
        "One of your accounts didn't answer properly this time. Iris will try again."
    ),
    "Ta banque n'a pas donné tous tes comptes cette fois-ci. Iris réessaiera.": (
        "Your bank didn't give all your accounts this time. Iris will try again."
    ),
    "L'accord donné à ta banque est terminé.": "The consent given to your bank has ended.",
    "Ta banque a reçu trop de demandes. Réessaie dans quelques heures.": (
        "Your bank has received too many requests. Try again in a few hours."
    ),
    "Ton application Enable Banking n'est pas activée, ou ce compte n'y est pas relié. Vérifie sur "
    "leur site.": (
        "Your Enable Banking application isn't activated, or this account isn't linked to it. "
        "Check on their website."
    ),
    "La clé de ce PC n'est plus acceptée. Enregistre la nouvelle, puis redémarre Iris.": (
        "This PC's key is no longer accepted. Save the new one, then restart Iris."
    ),
    "Ton application Enable Banking n'a pas d'adresse de retour en « https:// ». Ajoutes-en une "
    "sur leur site.": (
        "Your Enable Banking application has no “https://” return address. Add one on their "
        "website."
    ),
    "Ta banque ne donne plus les jours les plus anciens. S'il manque des opérations, importe un "
    "relevé de cette période.": (
        "Your bank no longer gives the oldest days. If transactions are missing, import a "
        "statement for that period."
    ),
    "Tu as refusé l'accès, ou ta banque l'a annulé. Rien n'est connecté.": (
        "You refused access, or your bank cancelled it. Nothing is connected."
    ),
    "Ce n'est pas la bonne adresse. Copie celle de la page qui ne s'affiche pas, en entier.": (
        "This isn't the right address. Copy the one of the page that doesn't load, in full."
    ),
    "Ta banque n'a pas confirmé l'accord, ou il a expiré. Recommence la connexion.": (
        "Your bank didn't confirm your consent, or it has expired. Start the connection again."
    ),
    "Iris n'a pas ton accord pour passer par ce service.": (
        "Iris doesn't have your consent to go through this service."
    ),
    "Ton PC n'a pas réussi à enregistrer. Réessaie dans un instant.": (
        "Your PC couldn't save. Try again in a moment."
    ),
    "Iris n'a pas pu finir la déconnexion : il réessaiera tout seul. Pour ne pas attendre, retire "
    "aussi ton accord sur le site de ta banque.": (
        "Iris couldn't finish disconnecting: it will try again by itself. If you'd rather not "
        "wait, withdraw your consent on your bank's website too."
    ),
    "Iris n'a plus la clé qu'il faut pour déconnecter tes banques. Retire aussi ton accord sur "
    "leur site.": (
        "Iris no longer has the key it needs to disconnect your banks. Withdraw your consent on "
        "their websites too."
    ),
    "La réponse s'est perdue en route. L'accès à la banque que tu connectais est peut-être "
    "ouvert quand même : pour le couper, retire ton accord sur son site.": (
        "The answer got lost on the way. Access to the bank you were connecting may be open all "
        "the same: to cut it off, withdraw your consent on its website."
    ),
    "Iris n'a pas compris la réponse. Réessaie plus tard, ou importe un relevé.": (
        "Iris didn't understand the answer. Try again later, or import a statement."
    ),
    # Opérations données par la banque, à vérifier.
    "Solde": "Balance",
    "Solde au {day}": "Balance on {day}",
    "Deux comptes de ta banque iraient dans « {name} ». Choisis un compte différent pour chacun.": (
        "Two accounts of your bank would go into “{name}”. Choose a different account for each."
    ),
    "Ta banque a donné ces opérations, et Iris ne les range pas sans toi.": (
        "Your bank gave these transactions, and Iris won't file them without you."
    ),
    "Compte donné par ta banque : {name}": "Account given by your bank: {name}",
    "Compare avec le site de ta banque, et active-la si elle est juste.": (
        "Compare with your bank's website, and turn it on if it's right."
    ),
    "Compare avec le site de ta banque, et active celles qui sont justes.": (
        "Compare with your bank's website, and turn on the ones that are right."
    ),
    "{n} ligne à vérifier est sans réponse : Iris ne te la montrera plus.": (
        "{n} line to check has no answer: Iris won't show it to you again."
    ),
    "{n} lignes à vérifier sont sans réponse : Iris ne te les montrera plus.": (
        "{n} lines to check have no answer: Iris won't show them to you again."
    ),
    "Ne pas garder ce compte": "Don't keep this account",
    "Terminer": "Finish",
    # Relevé qui ne donne rien.
    "Choisir un autre fichier": "Choose another file",
    "Ce fichier est trop long pour être lu en entier, et une opération oubliée fausserait tout. "
    "Télécharge moins de mois à la fois.": (
        "This file is too long to be read in full, and one missed transaction would make "
        "everything wrong. Download fewer months at a time."
    ),
    "Ce fichier est protégé par un mot de passe. Ouvre-le, choisis « Imprimer », puis "
    "« Enregistrer au format PDF » : ce nouveau fichier n'en aura plus.": (
        "This file is protected by a password. Open it, choose “Print”, then “Save as PDF”: the "
        "new file won't have one."
    ),
    "Iris n'a trouvé aucune opération dans ce fichier. Sur le site de ta banque, ouvre ton compte, "
    "cherche « Télécharger » ou « Exporter », et prends un fichier tableau (Excel ou CSV).": (
        "Iris found no transactions in this file. On your bank's website, open your account, look "
        "for “Download” or “Export”, and take a spreadsheet file (Excel or CSV)."
    ),
    # Relevé à vérifier : comprendre ses colonnes.
    "Iris n'est pas sûr des colonnes : vérifie-les": (
        "Iris isn't sure about the columns: check them"
    ),
    "Rien n'est encore enregistré.": "Nothing is saved yet.",
    "La page {pages} de ce fichier est une image : Iris ne l'a pas lue.": (
        "Page {pages} of this file is a picture: Iris didn't read it."
    ),
    "Les pages {pages} de ce fichier sont des images : Iris ne les a pas lues.": (
        "Pages {pages} of this file are pictures: Iris didn't read them."
    ),
    "S'il y a des opérations dessus, elles manquent ici.": (
        "If there are transactions on it, they are missing here."
    ),
    "S'il y a des opérations sur ces pages, elles manquent ici.": (
        "If there are transactions on these pages, they are missing here."
    ),
    "Dans ce cas, prends plutôt un fichier tableau (Excel ou CSV) sur le site de ta banque : "
    "cherche « Télécharger » ou « Exporter ».": (
        "In that case, take a spreadsheet file (Excel or CSV) from your bank's website instead: "
        "look for “Download” or “Export”."
    ),
    "03/04, c'est le 3 avril ou le 4 mars ?": "Is 03/04 the 3rd of April or the 4th of March?",
    "Ton relevé ne le dit pas. Voici des dates qui y sont écrites : {dates}": (
        "Your statement doesn't say. Here are some dates written in it: {dates}"
    ),
    "Le 3 avril": "3 April",
    "Les montants positifs de ce relevé : de l'argent reçu, ou des achats ?": (
        "The positive amounts on this statement: money received, or purchases?"
    ),
    "Sur certains relevés de carte, un achat est écrit sans signe moins. Voici des lignes du tien "
    ": {lines}": (
        "On some card statements, a purchase is written without a minus sign. Here are some lines "
        "from yours: {lines}"
    ),
    "De l'argent reçu": "Money received",
    "Des achats": "Purchases",
    "Ce fichier a {total} comptes : Iris ne montre que les {shown} premiers.": (
        "This file has {total} accounts: Iris only shows the first {shown}."
    ),
    "{n} compte ne sera donc pas enregistré. Importe plutôt un relevé par compte.": (
        "So {n} account won't be saved. Import one statement per account instead."
    ),
    "{n} comptes ne seront donc pas enregistrés. Importe plutôt un relevé par compte.": (
        "So {n} accounts won't be saved. Import one statement per account instead."
    ),
    "{n} autre colonne n'est pas montrée ici : Iris ne s'en sert pas.": (
        "{n} other column isn't shown here: Iris doesn't use it."
    ),
    "{n} autres colonnes ne sont pas montrées ici : Iris ne s'en sert pas.": (
        "{n} other columns aren't shown here: Iris doesn't use them."
    ),
    "Montants positifs de ce relevé": "Positive amounts on this statement",
    "Sur ce relevé, 03/04, c'est :": "On this statement, 03/04 is:",
    "Le 4 mars": "4 March",
    "À quoi sert chaque colonne ?": "What is each column for?",
    "Dis à Iris où sont la date, la description et le montant. Il lira ton relevé à nouveau, sans "
    "rien enregistrer.": (
        "Tell Iris where the date, the description and the amount are. It will read your statement "
        "again, without saving anything."
    ),
    "Colonne {n}": "Column {n}",
    "Rôle de la colonne : {name}": "Role of the column: {name}",
    "Lire avec ces colonnes": "Read with these columns",
    "Iris a mal lu ?": "Did Iris misread it?",
    "Description": "Description",
    "Suite de la description": "Rest of the description",
    "Montant": "Amount",
    "Argent sorti (débit)": "Money out (debit)",
    "Argent entré (crédit)": "Money in (credit)",
    "Sens : débit ou crédit": "Direction: debit or credit",
    "Frais en plus du montant": "Fees on top of the amount",
    "État : fait, en attente, annulé": "Status: done, pending, cancelled",
    "Solde du compte": "Account balance",
    "Nom ou numéro du compte": "Account name or number",
    "Référence de la banque": "Bank reference",
    "Autre date : achat ou débit": "Other date: purchase or posting",
    "Ne sert pas": "Not used",
    "Choisis au moins la colonne de la date, et celle du montant.": (
        "Choose at least the date column and the amount column."
    ),
    "Deux colonnes ont le même rôle : « {role} ». Garde la bonne, et choisis « Ne sert pas » pour "
    "l'autre.": (
        "Two columns have the same role: “{role}”. Keep the right one, and choose “Not used” for "
        "the other."
    ),
    # Relevé à vérifier : où l'enregistrer, et ses totaux.
    "Où enregistrer ces opérations ?": "Where should these transactions go?",
    "Compte écrit dans le relevé : {name}": "Account named in the statement: {name}",
    "Nouveau compte": "New account",
    "Nom du nouveau compte": "Name of the new account",
    "Compte courant": "Current account",
    "Livret A": "Savings account",
    "Choisis le compte où ranger ces opérations.": (
        "Choose the account where these transactions belong."
    ),
    "Choisis la devise de ce compte.": "Choose this account's currency.",
    "du {first} au {last}": "from {first} to {last}",
    "Argent entré": "Money in",
    "Argent sorti": "Money out",
    "Le compte est bon ?": "Does it add up?",
    "Impossible à dire": "Can't tell",
    "Il manque": "Missing",
    "Réponds pour les lignes à vérifier : Iris pourra alors dire si le compte est bon.": (
        "Answer for the lines to check: Iris can then tell whether it adds up."
    ),
    "Solde final : {amount}": "Final balance: {amount}",
    "Solde au {day} : {amount}": "Balance on {day}: {amount}",
    "Le solde de départ et ces opérations donnent le solde d'arrivée, au centime près.": (
        "The opening balance and these transactions give the closing balance, to the cent."
    ),
    "C'est l'écart avec le solde écrit par ta banque : une ligne manque, ou se lit mal. Compare "
    "avec ton relevé.": (
        "This is the gap with the balance your bank wrote: a line is missing, or misread. Compare "
        "with your statement."
    ),
    "Ce relevé ne donne pas à la fois son solde de départ et son solde d'arrivée. Compare toi-même "
    "ces totaux avec ceux de ta banque.": (
        "This statement doesn't give both its opening and its closing balance. Compare these "
        "totals with the ones your bank gives."
    ),
    "{n} ligne n'est pas comptée ici : c'est peut-être un solde.": (
        "{n} line isn't counted here: it may be a balance."
    ),
    "{n} lignes ne sont pas comptées ici : ce sont peut-être des soldes.": (
        "{n} lines aren't counted here: they may be balances."
    ),
    "{n} ligne n'est pas comptée ici : le relevé ne dit pas si l'argent entre ou sort.": (
        "{n} line isn't counted here: the statement doesn't say whether the money comes in or goes "
        "out."
    ),
    "{n} lignes ne sont pas comptées ici : le relevé ne dit pas si l'argent entre ou sort.": (
        "{n} lines aren't counted here: the statement doesn't say whether the money comes in or "
        "goes out."
    ),
    "{n} ligne n'est pas comptée ici : elle a deux montants possibles.": (
        "{n} line isn't counted here: it has two possible amounts."
    ),
    "{n} lignes ne sont pas comptées ici : elles ont deux montants possibles.": (
        "{n} lines aren't counted here: they have two possible amounts."
    ),
    "{n} montant illisible n'est pas compté dans ces totaux.": (
        "{n} unreadable amount isn't counted in these totals."
    ),
    "{n} montants illisibles ne sont pas comptés dans ces totaux.": (
        "{n} unreadable amounts aren't counted in these totals."
    ),
    "{n} opération déjà enregistrée, laissée de côté.": "{n} transaction already saved, left out.",
    "{n} opérations déjà enregistrées, laissées de côté.": (
        "{n} transactions already saved, left out."
    ),
    "{n} opération en attente ou annulée, laissée de côté.": (
        "{n} pending or cancelled transaction, left out."
    ),
    "{n} opérations en attente ou annulées, laissées de côté.": (
        "{n} pending or cancelled transactions, left out."
    ),
    # Relevé à vérifier : ses lignes.
    "{n} ligne à vérifier": "{n} line to check",
    "{n} lignes à vérifier": "{n} lines to check",
    "{n} ligne vérifiée": "{n} line checked",
    "{n} lignes vérifiées": "{n} lines checked",
    "{n} ligne illisible": "{n} unreadable line",
    "{n} lignes illisibles": "{n} unreadable lines",
    "{n} ligne déjà écartée": "{n} line already left out",
    "{n} lignes déjà écartées": "{n} lines already left out",
    "Choisis le bon montant.": "Choose the right amount.",
    "Dis si cet argent entre ou sort.": "Say whether this money comes in or goes out.",
    "Compare avec ton relevé, et active-la si elle est juste.": (
        "Compare with your statement, and turn it on if it's right."
    ),
    "Compare avec ton relevé, et active celles qui sont justes.": (
        "Compare with your statement, and turn on the ones that are right."
    ),
    "Tout cet argent sort": "All this money goes out",
    "Tout cet argent entre": "All this money comes in",
    "Garder ces {n} lignes": "Keep these {n} lines",
    "Reprendre ces {n} lignes": "Take these {n} lines back",
    "Iris a compris le sens de cet argent d'après les mots, sans solde pour le prouver.": (
        "Iris worked out from the words if this money comes in or goes out: no balance proves it."
    ),
    "{n} d'entre elles n'attendent que ton oui.": "{n} of them only wait for your yes.",
    "Tout est lu, et le compte est bon.": "Everything was read, and the account adds up.",
    "L'argent sort": "Money goes out",
    "L'argent entre": "Money comes in",
    "Iris n'arrive pas à lire ce fichier : il est abîmé, ou c'est la photo d'un relevé en papier. "
    "Sur le site de ta banque, cherche « Télécharger » ou « Exporter », et prends un fichier "
    "tableau (Excel ou CSV).": (
        "Iris can't read this file: it's damaged, or it's a photo of a paper statement. On your "
        "bank's website, look for “Download” or “Export”, and take a spreadsheet file (Excel or "
        "CSV)."
    ),
    "Sans libellé": "No description",
    "date illisible": "unreadable date",
    "montant illisible": "unreadable amount",
    "Iris n'arrive pas à lire sa date : cette ligne ne peut pas être enregistrée.": (
        "Iris can't read its date: this line can't be saved."
    ),
    "Iris n'arrive pas à lire son montant : cette ligne ne peut pas être enregistrée.": (
        "Iris can't read its amount: this line can't be saved."
    ),
    "C'est peut-être un solde ou un total, et pas une opération. Compare avec ton relevé.": (
        "This may be a balance or a total, not a transaction. Check it against your statement."
    ),
    "Iris ne connaît pas l'état que ta banque a écrit : vérifie que cette opération a bien eu "
    "lieu.": (
        "Iris doesn't know the status your bank wrote: check that this transaction really happened."
    ),
    "Cette ligne a plus de cases que les autres : son montant est peut-être mal lu. Compare avec "
    "ton relevé.": (
        "This line has more cells than the others: its amount may be misread. Compare with your "
        "statement."
    ),
    "Ce montant se lit de deux façons : « 1,234 » vaut 1 234 dans un pays, et un peu plus de 1 "
    "dans un autre. Compare avec ton relevé.": (
        "This amount can be read in two ways: “1,234” is over a thousand in one country, and a "
        "little over 1 in another. Compare with your statement."
    ),
    "Des frais sont écrits à part pour cette ligne. Ils sont peut-être déjà comptés dans son "
    "montant : compare avec ton relevé.": (
        "Fees are written separately for this line. They may already be included in its amount: "
        "compare with your statement."
    ),
    "Le relevé ne dit pas clairement si cet argent entre ou sort.": (
        "The statement doesn't clearly say whether this money comes in or goes out."
    ),
    "Ta banque ne dit pas dans quelle devise est ce montant. Active cette ligne seulement s'il est "
    "dans celle du compte.": (
        "Your bank doesn't say which currency this amount is in. Turn this line on only if it is "
        "in the account's currency."
    ),
    "Sa date n'est pas encore arrivée : vérifie-la.": "Its date hasn't come yet: check it.",
    "Ta banque donne cette opération deux fois. Active celle-ci seulement s'il y en a vraiment eu "
    "deux.": (
        "Your bank gives this transaction twice. Turn this one on only if there really were two."
    ),
    "Ta banque ne donne plus cette opération : elle l'a sans doute annulée ou corrigée.": (
        "Your bank no longer gives this transaction: it probably cancelled or corrected it."
    ),
    "Désactive-la pour l'effacer d'Iris. Sinon elle reste, et Iris ne t'en reparlera plus.": (
        "Turn it off to erase it from Iris. Otherwise it stays, and Iris won't mention it again."
    ),
    "Une opération du même montant, à une date proche, est déjà enregistrée. Active celle-ci "
    "seulement si c'en est une autre.": (
        "A transaction of the same amount, on a nearby date, is already saved. Turn this one on "
        "only if it is a different one."
    ),
    "Cette opération est peut-être déjà enregistrée, avec un autre montant. Si tu actives "
    "celle-ci, elle s'ajoute, et l'ancienne reste. Si ta banque a seulement corrigé le montant, "
    "efface ensuite l'ancienne dans « Opérations ».": (
        "This transaction may already be saved, with another amount. If you turn this one on, it "
        "is added and the old one stays. If your bank only corrected the amount, then erase the "
        "old one in “Transactions”."
    ),
    "Tu as déjà écarté cette opération. Active-la si tu veux la garder cette fois.": (
        "You already left this transaction out. Turn it on if you want to keep it this time."
    ),
    "Tu as déjà écarté une opération pareille. Active celle-ci si elle manque dans tes "
    "opérations.": (
        "You already left out a transaction just like this one. Turn this one on if it is missing "
        "from your transactions."
    ),
    "{n} ligne bien lue": "{n} line read correctly",
    "{n} lignes bien lues": "{n} lines read correctly",
    "Elle sera enregistrée. Désactive-la si tu n'en veux pas.": (
        "It will be saved. Turn it off if you don't want it."
    ),
    "Elles seront enregistrées. Désactive celles dont tu ne veux pas.": (
        "They will be saved. Turn off the ones you don't want."
    ),
    "{n} ligne à vérifier est sans réponse : elle ne sera pas enregistrée.": (
        "{n} line to check has no answer: it won't be saved."
    ),
    "{n} lignes à vérifier sont sans réponse : elles ne seront pas enregistrées.": (
        "{n} lines to check have no answer: they won't be saved."
    ),
    "{n} opération sera effacée d'Iris.": "{n} transaction will be erased from Iris.",
    "{n} opérations seront effacées d'Iris.": "{n} transactions will be erased from Iris.",
    "{n} ligne illisible ne sera pas enregistrée.": "{n} unreadable line won't be saved.",
    "{n} lignes illisibles ne seront pas enregistrées.": "{n} unreadable lines won't be saved.",
    "Réponds d'abord à la question sur les dates.": "Answer the question about dates first.",
    "Réponds d'abord à la question sur les montants positifs.": (
        "Answer the question about positive amounts first."
    ),
    "Aucune opération à enregistrer.": "No transaction to save.",
    "Tu as déjà tout ce relevé : rien à ajouter.": (
        "You already have this whole statement: nothing to add."
    ),
    "Rien de nouveau dans ce relevé.": "Nothing new in this statement.",
    "Iris retient les lignes que tu ne gardes pas, pour ne plus te les proposer.": (
        "Iris remembers the lines you don't keep, so that it doesn't offer them again."
    ),
    "Enregistrer {n} opération": "Save {n} transaction",
    "Enregistrer {n} opérations": "Save {n} transactions",
    "Enregistrer le solde": "Save the balance",
}
