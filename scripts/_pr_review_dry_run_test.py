"""Fichier jetable : vérifie que l'agent de revue de PR (Gemini) se déclenche bien.

Contient volontairement des violations faciles à repérer (print() au lieu de
logging, pas de type hints) pour confirmer que la revue automatique les
détecte. À supprimer après ce test — ne doit jamais être mergé sur master.
"""


def greet(name):
    print("Bonjour " + name)
