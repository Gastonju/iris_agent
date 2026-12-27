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
from collections.abc import Collection, Mapping
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from scripts.market_data.datasets import Family, InvalidDataset, check_dataset, family_of
from scripts.market_data.run_report import SourceReport, Status, overall_status
from scripts.market_data.sources import LICENCE_MAX_AGE_DAYS, SOURCES, Licence, Source

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
MANIFEST_FILE = "manifest.json"
QUALITY_FILE = "quality.json"
NOTICE_FILE = "NOTICE.txt"
_GENERATION = "%Y%m%dT%H%M%SZ"
_HASH_IN_NAME = 12
_PUBLISHED_NAME = re.compile(r"([\w-]+)\.([0-9a-f]{12})\.(csv\.gz|json\.gz|json|txt)")
_DATA_FORMATS = {"csv.gz", "json.gz"}
_DOCUMENT_FORMATS = {"json", "txt"}
_SHA256 = re.compile(r"[0-9a-f]{64}")
_VALID = "valid"
# Un fichier qui perd un cinquième de ses lignes trahit une lecture ratée, même en plusieurs nuits.
_SMALLEST_SHARE = 0.8
_RECENT_VERSIONS = 7


class ManifestError(Exception):
    """Le manifeste ou un fichier qu'il cite n'est pas celui attendu."""


def generation_name(moment: datetime) -> str:
    """Nom d'une édition : l'heure de sa préparation, dont l'ordre alphabétique est le temps."""
    return moment.astimezone(UTC).strftime(_GENERATION)


def is_generation_name(text: str) -> bool:
    """Vrai pour un nom d'édition bien écrit, dont la date existe."""
    try:
        return datetime.strptime(text, _GENERATION).strftime(_GENERATION) == text
    except ValueError:
        return False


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
    licence_max_age: int = LICENCE_MAX_AGE_DAYS,
) -> dict[str, Any]:
    """Vérifie les fichiers de cette nuit et met de côté ceux qui ont changé.

    Une licence à relire bloque les nouveaux fichiers de sa source ; les précédents restent. Une
    licence incertaine retire en plus ces derniers de l'édition : rien n'autorise à les redonner.

    Args:
        directory: Fichiers préparés cette nuit, avec ceux des nuits passées qu'ils complètent.
        staged: Dossier à remplir, avec les seuls fichiers nouveaux.
        generation: Nom de l'édition.
        reports: Compte rendu de chaque source ; un fichier refusé y est noté.
        previous: Manifeste en ligne, ou `None` la première fois.
        licence_max_age: Âge en jours au-delà duquel une licence est à relire.

    Returns:
        La liste des fichiers de l'édition, prête pour `write_manifest`.
    """
    staged.mkdir(parents=True, exist_ok=True)
    today = datetime.strptime(generation, _GENERATION).date()
    uncertain = {source.name for source in SOURCES if source.licence is Licence.UNCERTAIN}
    known: Mapping[str, Any] = {
        name: entry
        for name, entry in (previous["datasets"] if previous else {}).items()
        if entry["source"] not in uncertain
    }
    datasets = dict(known)
    for path in sorted(directory.iterdir()):
        family = family_of(path.name)
        if family is None:
            continue
        name = path.name.partition(".")[0]
        try:
            if refusal := family.source.refusal(today, licence_max_age):
                raise InvalidDataset(refusal)
            datasets[name] = _dataset(path, family, generation, today, known.get(name))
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
    """Lit un manifeste et le vérifie en entier, avant de rien télécharger ni effacer d'après lui.

    Args:
        path: Fichier à lire.

    Raises:
        ManifestError: Fichier illisible, incohérent, ou écrit pour une autre version de ce
            programme.
    """
    try:
        manifest: Any = json.loads(path.read_bytes())
    except (OSError, ValueError, RecursionError) as error:
        raise ManifestError(f"{path.name} illisible ({type(error).__name__})") from error
    try:
        _check_manifest(manifest)
    except ValueError as error:
        raise ManifestError(f"{path.name} refusé : {error}") from error
    except (KeyError, TypeError, AttributeError) as error:
        raise ManifestError(f"{path.name} illisible ({type(error).__name__})") from error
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


def _check_manifest(manifest: Mapping[str, Any]) -> None:
    """Vérifie chaque valeur dont dépend la publication.

    Raises:
        ValueError: Une valeur est impossible.
    """
    version = manifest["schema_version"]
    _require(type(version) is int and version == SCHEMA_VERSION, f"version {version} inconnue")
    generation, before = manifest["generation"], manifest["previous_generation"]
    _require(is_generation_name(generation), "nom d'édition impossible")
    _require(
        before is None or (is_generation_name(before) and before < generation),
        "édition précédente impossible",
    )
    Status(manifest["quality"])
    known = {source.name for source in SOURCES}
    _require(set(manifest["sources"]) <= known, "source inconnue")
    for source in manifest["sources"].values():
        Status(source["status"])
    for name, entry in manifest["datasets"].items():
        _check_entry(entry, generation, _DATA_FORMATS)
        _require(entry["file"].partition(".")[0] == name, f"{name} : fichier d'un autre nom")
        _require(entry["source"] in known, f"{name} : source inconnue")
        _require(_is_whole(entry["records"], least=0), f"{name} : nombre de lignes impossible")
        _require(
            all(_is_whole(number, least=0) for number in entry.get("recent_records", [])),
            f"{name} : anciens nombres de lignes impossibles",
        )
        _require(entry["validation"] == _VALID, f"{name} : fichier non vérifié")
        for day in filter(None, (entry["first_day"], entry["last_day"])):
            date.fromisoformat(day)
    for entry in manifest["documents"].values():
        _check_entry(entry, generation, _DOCUMENT_FORMATS)
    entries = [*manifest["datasets"].values(), *manifest["documents"].values()]
    # Windows ne distingue pas les majuscules : deux noms trop proches s'écraseraient.
    names = {entry["file"].casefold() for entry in entries}
    _require(len(names) == len(entries), "deux fichiers du même nom")


def _check_entry(entry: Mapping[str, Any], generation: str, formats: Collection[str]) -> None:
    """Vérifie le nom, l'empreinte et la taille d'un fichier cité.

    Raises:
        ValueError: Une valeur est impossible.
    """
    # Un nom vient d'un fichier téléchargé : il ne doit pas pouvoir désigner un autre dossier.
    name = _PUBLISHED_NAME.fullmatch(entry["file"])
    if name is None or name[3] not in formats:
        raise ValueError("nom de fichier inattendu")
    _require(bool(_SHA256.fullmatch(entry["sha256"])), f"{name[1]} : empreinte impossible")
    _require(entry["sha256"].startswith(name[2]), f"{name[1]} : empreinte d'un autre fichier")
    _require(_is_whole(entry["bytes"], least=1), f"{name[1]} : taille impossible")
    _require(
        is_generation_name(entry["generation"]) and entry["generation"] <= generation,
        f"{name[1]} : édition impossible",
    )


def _is_whole(value: Any, *, least: int) -> bool:
    return type(value) is int and value >= least


def _require(correct: bool, problem: str) -> None:
    if not correct:
        raise ValueError(problem)


def _dataset(
    path: Path, family: Family, generation: str, today: date, known: Mapping[str, Any] | None
) -> dict[str, Any]:
    """Décrit un fichier de données vérifié.

    Raises:
        InvalidDataset: Fichier abîmé, faux, ou bien plus court que ces dernières nuits.
    """
    content = check_dataset(path, family, today)
    # Une édition d'avant ce programme ne donne que son propre nombre de lignes.
    recent = known.get("recent_records", [known["records"]]) if known else []
    most = max(recent, default=0)
    if content.records < _SMALLEST_SHARE * most and not family.may_shrink:
        raise InvalidDataset(f"{content.records} lignes au lieu de {most}")
    described = _file(path, generation, known)
    if described["generation"] == generation:
        recent = [content.records, *recent][:_RECENT_VERSIONS]
    details = {"source": family.source.name, **asdict(content), "recent_records": recent}
    return described | details | {"validation": _VALID}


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
        "licence": source.licence,
        "licence_evidence": source.evidence,
        "licence_checked": source.checked.isoformat(),
        "attribution": source.notice(year=generation[:4]),
        "free_use_only": source.free_use_only,
        "price_kind": source.price_kind,
        "caveat": source.caveat,
    }


def _set_aside(
    path: Path, staged: Path, entry: Mapping[str, Any], known: Mapping[str, Any] | None
) -> None:
    if known is None or known["file"] != entry["file"]:
        shutil.copyfile(path, staged / entry["file"])


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
