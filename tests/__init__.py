"""Suite de tests d'Iris (pytest), voir CLAUDE.md § Conventions de code.

Les données de la personne sont mises à l'abri ici, avant le premier import d'Iris : plusieurs
chemins (`IRIS_MEMORY_DB_PATH`, `ACTIVITY_DB_PATH`) sont calculés au chargement, et un test qui
changeait la langue l'écrivait dans les vrais réglages de ce PC.
"""

import atexit
import os
import shutil
import tempfile

_DATA_DIR = tempfile.mkdtemp(prefix="iris-tests-")
os.environ["APPDATA"] = _DATA_DIR
# Une base encore ouverte à la fin ne se supprime pas sous Windows : le dossier reste, sans gravité.
atexit.register(shutil.rmtree, _DATA_DIR, ignore_errors=True)
