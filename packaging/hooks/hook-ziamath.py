"""Recette PyInstaller : les polices et la table de symboles qui dessinent les formules.

`ziamath`, `ziafont` et `latex2mathml` les lisent à côté de leur code. Sans elles, une
formule fait échouer l'affichage dans l'Iris installé, alors que tout marche ici.
"""

from PyInstaller.utils.hooks import collect_data_files

datas = [
    file
    for package in ("ziamath", "ziafont", "latex2mathml")
    for file in collect_data_files(package)
]
