"""Recette PyInstaller : n'embarque que les modules QML dont Iris se sert.

Celle fournie par PyInstaller les prend tous, avec un navigateur web, la 3D et
des cartes. Un nouvel `import` dans un fichier `.qml` s'ajoute ici (vérifié par
`tests/test_packaging.py`).
"""

from pathlib import Path, PurePath

from PyInstaller.utils.hooks.qt import add_qt6_dependencies, pyside6_library_info

USED_QML = (
    "QtQml",
    "QtQml/Models",
    "QtQml/WorkerScript",
    "QtQuick",
    "QtQuick/Effects",
    "QtQuick/Layouts",
    "QtQuick/Shapes",
    "QtQuick/Window",
)

hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
_source = Path(pyside6_library_info.location["QmlImportsPath"])
_target = PurePath(pyside6_library_info.qt_rel_dir, "qml")
_LIBRARIES = {".dll", ".so", ".dylib"}
for _name in USED_QML:
    for _file in (_source / _name).iterdir():
        if _file.is_file():
            _kept = binaries if _file.suffix in _LIBRARIES else datas
            _kept.append((str(_file), str(_target / _name)))
