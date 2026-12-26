"""Recette PyInstaller : ce qui prépare le son pour l'oreille d'Iris, et la version d'onnx-asr.

onnx-asr les lit à côté de ses propres fichiers. Sans cette recette, les notes de cours du Tutor ne
marcheraient que depuis les sources.
"""

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

datas = collect_data_files("onnx_asr") + copy_metadata("onnx-asr")
