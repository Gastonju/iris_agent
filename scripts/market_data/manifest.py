"""Prépare une édition complète des données : fichiers vérifiés, puis le manifeste qui les cite.

Le manifeste est la seule porte d'entrée de l'application. Chaque fichier y est cité avec son
empreinte, et porte un nom qui change avec son contenu : deux éditions ne se mélangent jamais. Un
fichier manquant ou refusé garde sa version précédente, qui reste en ligne.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
from collections.abc import Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scripts.market_data.datasets import Family, InvalidDataset, check_dataset, family_of
from scripts.market_data.run_report import SourceReport, Status, overall_status
from scripts.market_data.sources import SOURCES, Source

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
MANIFEST_FILE = "manifest.json"
QUALITY_FILE = "quality.json"
NOTICE_FILE = "NOTICE.txt"
_GENERATION = "%Y%m%dT%H%M%SZ"
_HASH_IN_NAME = 12
_PUBLISHED_NAME = re.compile(r"([\w-]+)\.([0-9a-f]{12})\.(csv\.gz|json\.gz|json|txt)")
# Un fichier qui perd d'un coup un cinquième de ses lignes trahit une lecture ratée.
_SMALLEST_SHARE = 0.8


class ManifestError(Exception):
    """Le manifeste ou un fichier qu'il cite n'est pas celui attendu."""


def generation_name(moment: datetime) -> str:
    """Nom d'une édition : l'heure de sa préparation, dont l'ordre alphabétique est le temps."""
    return moment.astimezone(UTC).strftime(_GENERATION)


def original_name(file_name: str) -> str | None:
    """Nom d'un fichier publié sans l'empreinte de son contenu, `None` s'il n'en porte pas."""
    found = _PUBLISHED_NAME.fullmatch(file_name)
    return f"{found[1]}.{found[3]}" if found else None


def stage(
    directory: Path,
    staged: Path,
    generation: str,
    reports: Mapping[str, SourceReport],
    previous: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Vérifie les fichiers de cette nuit et met de côté ceux qui ont changé.

    Args:
        directory: Fichiers préparés cette nuit, avec ceux des nuits passées qu'ils complètent.
        staged: Dossier à remplir, avec les seuls fichiers nouveaux.
        generation: Nom de l'édition.
        reports: Compte rendu de chaque source ; un fichier refusé y est noté.
        previous: Manifeste en ligne, ou `None` la première fois.

    Returns:
        La liste des fichiers de l'édition, prête pour `write_manifest`.
    """
    staged.mkdir(parents=True, exist_ok=True)
    known: Mapping[str, Any] = previous["datasets"] if previous else {}
    datasets = dict(known)
    for path in sorted(directory.iterdir()):
        family = family_of(path.name)
        if family is None:
            continue
        name = path.name.partition(".")[0]
        try:
            datasets[name] = _dataset(path, family, generation, known.get(name))
        except InvalidDataset as error:
            logger.error("%s refusé : %s", path.name, error)
            reports[family.source.name].miss(f"{path.name} refusé : {error}")
            continue
        _set_aside(path, staged, datasets[name], known.get(name))
    return datasets


def write_manifest(
    staged: Path,
    generation: str,
    datasets: Mapping[str, Any],
    reports: Mapping[str, SourceReport],
    previous: Mapping[str, Any] | None,
    extra: Mapping[str, Path],
) -> Path:
    """Écrit le manifeste, en dernier : tout ce qu'il cite est déjà prêt.

    Args:
        staged: Dossier de l'édition.
        generation: Son nom.
        datasets: Fichiers de données, voir `stage`.
        reports: Compte rendu de chaque source.
        previous: Manifeste en ligne, ou `None`.
        extra: Fichiers d'accompagnement, par nom : mentions légales, rapport de qualité.
    """
    known: Mapping[str, Any] = previous["documents"] if previous else {}
    documents = {}
    for name, path in extra.items():
        documents[name] = _file(path, generation, known.get(name))
        _set_aside(path, staged, documents[name], known.get(name))
    before: Mapping[str, Any] = previous["sources"] if previous else {}
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "generation": generation,
        "previous_generation": previous["generation"] if previous else None,
        "quality": overall_status(reports),
        "sources": {
            source.name: _source(source, generation, reports, before.get(source.name))
            for source in SOURCES
        },
        "documents": documents,
        "datasets": dict(sorted(datasets.items())),
    }
    path = staged / MANIFEST_FILE
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def read_manifest(path: Path) -> dict[str, Any]:
    """Lit un manifeste et vérifie sa forme.

    Args:
        path: Fichier à lire.

    Raises:
        ManifestError: Fichier illisible, ou écrit pour une autre version de ce programme.
    """
    try:
        manifest: Any = json.loads(path.read_bytes())
        version = manifest["schema_version"]
        entries = [*manifest["datasets"].values(), *manifest["documents"].values()]
        names = [entry["file"] for entry in entries if entry["sha256"] and entry["bytes"]]
        str(manifest["generation"]), dict(manifest["sources"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise ManifestError(f"{path.name} illisible ({type(error).__name__})") from error
    if version != SCHEMA_VERSION:
        raise ManifestError(f"{path.name} : version {version} inconnue")
    # Un nom vient d'un fichier téléchargé : il ne doit pas pouvoir désigner un autre dossier.
    if len(names) != len(entries) or not all(map(original_name, names)):
        raise ManifestError(f"{path.name} : nom de fichier inattendu")
    return dict(manifest)


def files_of(manifest: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Tous les fichiers cités par un manifeste, par nom publié."""
    entries = [*manifest["datasets"].values(), *manifest["documents"].values()]
    return {entry["file"]: entry for entry in entries}


def check_file(path: Path, entry: Mapping[str, Any]) -> None:
    """Vérifie qu'un fichier est bien celui que le manifeste cite.

    Raises:
        ManifestError: Il est absent, coupé ou modifié.
    """
    if not path.is_file():
        raise ManifestError(f"{path.name} absent")
    if path.stat().st_size != entry["bytes"] or _sha256(path) != entry["sha256"]:
        raise ManifestError(f"{path.name} abîmé")


def _dataset(
    path: Path, family: Family, generation: str, known: Mapping[str, Any] | None
) -> dict[str, Any]:
    """Décrit un fichier de données vérifié.

    Raises:
        InvalidDataset: Fichier abîmé ou bien plus court que la veille, ou licence non vérifiée.
    """
    if family.source.terms_checked is None:
        raise InvalidDataset("conditions de la source non vérifiées")
    content = check_dataset(path, family)
    if known and content.records < _SMALLEST_SHARE * known["records"]:
        raise InvalidDataset(f"{content.records} lignes au lieu de {known['records']}")
    details = {"source": family.source.name, **asdict(content), "validation": "valid"}
    return _file(path, generation, known) | details


def _file(path: Path, generation: str, known: Mapping[str, Any] | None) -> dict[str, Any]:
    """Nom publié, empreinte et taille d'un fichier, et l'édition où il a changé."""
    digest = _sha256(path)
    stem, _, suffix = path.name.partition(".")
    unchanged = known is not None and known["sha256"] == digest
    return {
        "file": f"{stem}.{digest[:_HASH_IN_NAME]}.{suffix}",
        "sha256": digest,
        "bytes": path.stat().st_size,
        "generation": known["generation"] if known and unchanged else generation,
    }


def _source(
    source: Source,
    generation: str,
    reports: Mapping[str, SourceReport],
    before: Mapping[str, Any] | None,
) -> dict[str, Any]:
    report = reports[source.name]
    updated = report.status in (Status.SUCCESS, Status.PARTIAL)
    return {
        **report.summary(),
        "last_update": generation if updated else (before or {}).get("last_update"),
        "provider": source.provider,
        "page": source.page,
        "terms": source.terms,
        "attribution": source.notice(year=generation[:4]),
        "free_use_only": source.free_use_only,
        "price_kind": source.price_kind,
    }


def _set_aside(
    path: Path, staged: Path, entry: Mapping[str, Any], known: Mapping[str, Any] | None
) -> None:
    if known is None or known["file"] != entry["file"]:
        shutil.copyfile(path, staged / entry["file"])


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
