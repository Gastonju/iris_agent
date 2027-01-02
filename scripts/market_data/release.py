"""Dépôt des éditions sur GitHub : nouveaux fichiers d'abord, manifeste en dernier.

Usage :
    python -m scripts.market_data.release fetch dossier --since 2026-12-16
    python -m scripts.market_data.release publish dossier
    python -m scripts.market_data.release rollback 20261226T041755Z [--with-its-ideas]

Tant que le nouveau manifeste n'est pas en place, l'application lit l'édition précédente, dont
aucun fichier n'est touché. Une coupure à n'importe quel moment ne casse donc rien. Les accès à
GitHub viennent de `GH_TOKEN` et `GH_REPO`, que l'outil `gh` lit lui-même.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import shutil
import subprocess
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from scripts.market_data import legacy
from scripts.market_data.datasets import IDEAS, TAIWAN_SALES, family_of
from scripts.market_data.manifest import (
    MANIFEST_FILE,
    ManifestError,
    check_file,
    files_of,
    generation_name,
    original_name,
    read_manifest,
)

logger = logging.getLogger(__name__)

_TAG = "market-data"
_TITLE = "Market data"
_NOTES = "Fichiers du module Portfolio, refaits chaque nuit. À lire à partir de manifest.json."
_TIMEOUT_S = 900
_KEPT_GENERATIONS = 7
# GitHub en accepte mille par version.
_MAX_ASSETS = 1_000
_IDEAS = IDEAS.file_name().partition(".")[0]
_TAIWAN_SALES = TAIWAN_SALES.file_name().partition(".")[0]
_ARCHIVED_MANIFEST = re.compile(r"manifest-(\d{8}T\d{6}Z)\.json")
_UPLOADS_AT_ONCE = 50


class ReleaseError(Exception):
    """GitHub n'a pas répondu comme attendu, ou l'édition n'est pas publiable."""


@dataclass(frozen=True)
class _Asset:
    """Fichier en ligne. `complete` est faux si son envoi a été coupé."""

    number: int
    name: str
    size: int
    complete: bool


def fetch(directory: Path, since: date) -> None:
    """Rapporte l'édition en ligne : son manifeste, et les fichiers que cette nuit complète.

    Args:
        directory: Dossier à remplir ; les fichiers y reprennent leur nom d'origine.
        since: Premier jour relu cette nuit. Les mois d'avant ne changeront pas : ils ne sont
            rapportés que si la préparation des idées les relit.

    Raises:
        ReleaseError: GitHub ne répond pas.
        ManifestError: Un fichier reçu n'est pas celui que le manifeste cite.
    """
    directory.mkdir(parents=True, exist_ok=True)
    release = _find_release()
    assets = _list_assets(release) if release is not None else {}
    current = _current_manifest(assets, directory)
    if current is None:
        old = [name for name in assets if legacy.is_legacy(name)]
        _download(old, directory)
        legacy.convert(directory)
        logger.info("Aucun manifeste en ligne, %d anciens fichiers repris", len(old))
        return
    wanted = {}
    for entry in current["datasets"].values():
        name = original_name(entry["file"]) or ""
        family = family_of(name)
        if family and family.completed:
            period = family.part_of(name)
            if not period or period >= (since - family.history).strftime("%Y-%m"):
                wanted[name] = entry
    _download([entry["file"] for entry in wanted.values()], directory)
    for name, entry in wanted.items():
        path = directory / entry["file"]
        check_file(path, entry)
        path.replace(directory / name)
    logger.info("Édition %s reprise, %d fichiers", current["generation"], len(wanted))


def publish(staged: Path) -> None:
    """Met une édition en ligne.

    Args:
        staged: Dossier préparé, avec son manifeste et ses fichiers nouveaux.

    Raises:
        ReleaseError: GitHub ne répond pas, ou une autre édition est passée entre-temps.
        ManifestError: Un fichier manque ou a changé depuis sa vérification.
    """
    manifest = read_manifest(staged / MANIFEST_FILE)
    release = _find_release()
    if release is None:
        _gh("release", "create", _TAG, "--latest=false", "--title", _TITLE, "--notes", _NOTES)
        release = _find_release()
        if release is None:
            raise ReleaseError("version introuvable après sa création")
    assets = _list_assets(release)
    _check_still_next(manifest, assets)
    fresh = []
    for name, entry in files_of(manifest).items():
        asset = assets.get(name)
        if asset and asset.complete and asset.size == entry["bytes"]:
            continue
        if asset:  # Reste d'un envoi coupé, que rien ne cite encore.
            _delete(asset)
        check_file(staged / name, entry)
        fresh.append(staged / name)
    if len(assets) + len(fresh) + 2 > _MAX_ASSETS:
        raise ReleaseError(f"trop de fichiers en ligne ({len(assets)})")
    for index in range(0, len(fresh), _UPLOADS_AT_ONCE):
        _gh("release", "upload", _TAG, *map(str, fresh[index:][:_UPLOADS_AT_ONCE]))
    # L'envoi a pu durer : une autre édition est peut-être passée, et son ménage aussi.
    assets = _list_assets(release)
    _check_still_next(manifest, assets)
    _check_online(manifest, assets)
    _point_to(staged / MANIFEST_FILE, manifest["generation"], assets)
    logger.info("Édition %s en ligne, %d fichiers envoyés", manifest["generation"], len(fresh))
    _forget_old_generations(release)


def rollback(generation: str, moment: datetime, with_its_ideas: bool = False) -> None:
    """Remet en service une édition précédente, dont les fichiers sont encore en ligne.

    Son contenu devient une édition nouvelle, mise en place comme celle d'une nuit : une coupure
    laisse l'ancienne ou la nouvelle, jamais rien, et la nuit suivante repart de la bonne. Les
    ventes de Taïwan restent celles en service : un mois perdu ne se redemande pas.

    Args:
        generation: Son nom, comme `20261226T041755Z`.
        moment: Heure du retour, qui donne son nom à l'édition nouvelle.
        with_its_ideas: Reprendre aussi les idées de cette édition. Celles publiées depuis
            disparaissent alors du bilan public : à garder pour un fichier d'idées faux.

    Raises:
        ReleaseError: Cette édition n'est plus en ligne, ou plus entière.
    """
    release = _find_release()
    assets = _list_assets(release) if release is not None else {}
    archived = _archived(assets)
    name, current = f"manifest-{generation}.json", generation_name(moment)
    if name not in archived:
        raise ReleaseError(f"édition {generation} introuvable")
    if f"manifest-{current}.json" <= archived[0]:
        raise ReleaseError(f"l'heure du retour, {current}, précède la dernière édition")
    with TemporaryDirectory() as folder:
        _download([name], Path(folder))
        manifest = _read_archived(Path(folder) / name)
        latest = _latest_readable(assets, Path(folder))
        stays = (_TAIWAN_SALES,) if with_its_ideas else (_TAIWAN_SALES, _IDEAS)
        if kept := {name: latest["datasets"][name] for name in stays if name in latest["datasets"]}:
            manifest["datasets"] |= kept
            # L'édition reprise ne connaît pas forcément leurs sources : sans elles, l'application
            # refuserait les idées.
            manifest["sources"] = latest["sources"] | manifest["sources"]
        manifest |= {"generation": current, "previous_generation": latest["generation"]}
        path = Path(folder) / MANIFEST_FILE
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        _check_online(read_manifest(path), assets)
        _point_to(path, current, assets)
    logger.info("Édition %s remise en service, sous le nom %s", generation, current)


def _latest_readable(assets: dict[str, _Asset], directory: Path) -> dict[str, Any]:
    """Manifeste en service ou, s'il est abîmé, le plus récent de ceux qui se lisent."""
    try:
        if current := _current_manifest(assets, directory):
            return current
    except ManifestError as error:
        logger.warning("Manifeste en service illisible : %s", error)
    for name in _archived(assets):
        _download([name], directory)
        try:
            return _read_archived(directory / name)
        except ManifestError as error:
            logger.warning("%s laissé de côté : %s", name, error)
    raise ReleaseError("aucune édition lisible")


def _current_manifest(assets: dict[str, _Asset], directory: Path) -> dict[str, Any] | None:
    """Manifeste en service, écrit aussi dans ce dossier. `None` si rien n'a été publié."""
    name = MANIFEST_FILE
    if name not in assets or not assets[name].complete:
        # Coupure pendant le remplacement : la dernière édition archivée est la bonne.
        name = next(iter(_archived(assets)), "")
    if not name:
        return None
    _download([name], directory)
    path = (directory / name).replace(directory / MANIFEST_FILE)
    return read_manifest(path)


def _archived(assets: dict[str, _Asset]) -> list[str]:
    """Manifestes gardés, du plus récent au plus ancien, sans le reste d'un envoi coupé."""
    whole = (name for name, asset in assets.items() if asset.complete)
    return sorted(filter(_ARCHIVED_MANIFEST.fullmatch, whole), reverse=True)


def _read_archived(path: Path) -> dict[str, Any]:
    """Lit le manifeste d'une édition gardée.

    Raises:
        ManifestError: Il est abîmé, ou c'est celui d'une autre édition.
    """
    manifest = read_manifest(path)
    if path.name != f"manifest-{manifest['generation']}.json":
        raise ManifestError(f"{path.name} : manifeste d'une autre édition")
    return manifest


def _check_still_next(manifest: dict[str, Any], assets: dict[str, _Asset]) -> None:
    """Vérifie que l'édition en service est bien celle que ce manifeste complète.

    Raises:
        ReleaseError: Une autre a été publiée entre-temps.
    """
    with TemporaryDirectory() as folder:
        online = _current_manifest(assets, Path(folder))
    if (online["generation"] if online else None) != manifest["previous_generation"]:
        raise ReleaseError("une autre édition a été publiée entre-temps : la bascule est annulée")


def _check_online(manifest: dict[str, Any], assets: dict[str, _Asset]) -> None:
    """Vérifie que tout ce que cite un manifeste est en ligne et entier.

    Raises:
        ReleaseError: Il manque un fichier.
    """
    for name, entry in files_of(manifest).items():
        asset = assets.get(name)
        if asset is None or not asset.complete or asset.size != entry["bytes"]:
            raise ReleaseError(f"{name} absent ou incomplet en ligne")


def _point_to(manifest: Path, generation: str, assets: Collection[str]) -> None:
    """Archive le manifeste sous son nom d'édition, puis le met en service."""
    archived = f"manifest-{generation}.json"
    with TemporaryDirectory() as folder:
        copy = Path(folder) / archived
        shutil.copyfile(manifest, copy)
        _gh("release", "upload", _TAG, str(copy), *(["--clobber"] if archived in assets else []))
    _gh("release", "upload", _TAG, str(manifest), "--clobber")


def _forget_old_generations(release: int) -> None:
    """Efface les fichiers que plus aucune édition gardée ne cite.

    Seuls les fichiers d'anciennes éditions sont concernés, jamais ceux d'un autre nom. Un échec
    ici ne compte pas : l'édition est déjà en ligne, et le ménage se refera demain.
    """
    try:
        assets = _list_assets(release)
        kept = _archived(assets)[:_KEPT_GENERATIONS]
        old = filter(_ARCHIVED_MANIFEST.fullmatch, assets.keys() - kept)
        used: set[str] = set()
        with TemporaryDirectory() as folder:
            _download([*kept, MANIFEST_FILE], Path(folder))
            manifests_read = [_read_archived(Path(folder) / name) for name in kept]
            for manifest in (*manifests_read, read_manifest(Path(folder) / MANIFEST_FILE)):
                used |= files_of(manifest).keys()
        unused = [name for name in assets if original_name(name) and name not in used]
        for name in (*old, *unused):
            _delete(assets[name])
    except (ReleaseError, ManifestError) as error:
        logger.warning("Anciennes éditions pas effacées : %s", error)


def _find_release() -> int | None:
    """Numéro de la version GitHub, ou `None` si elle n'existe pas encore."""
    try:
        return int(_gh("api", f"repos/{{owner}}/{{repo}}/releases/tags/{_TAG}", "--jq", ".id"))
    except ReleaseError as error:
        if "HTTP 404" in str(error):
            return None
        raise


def _list_assets(release: int) -> dict[str, _Asset]:
    lines = _gh(
        "api",
        "--paginate",
        f"repos/{{owner}}/{{repo}}/releases/{release}/assets?per_page=100",
        "--jq",
        ".[] | {id, name, size, state}",
    ).splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    return {
        row["name"]: _Asset(row["id"], row["name"], row["size"], row["state"] == "uploaded")
        for row in rows
    }


def _download(names: Collection[str], directory: Path) -> None:
    if names:
        patterns = [part for name in names for part in ("--pattern", name)]
        _gh("release", "download", _TAG, "--dir", str(directory), "--clobber", *patterns)


def _delete(asset: _Asset) -> None:
    _gh("api", "--method", "DELETE", f"repos/{{owner}}/{{repo}}/releases/assets/{asset.number}")


def _gh(*arguments: str) -> str:
    """Lance l'outil officiel de GitHub.

    Raises:
        ReleaseError: Il a échoué ; son message ne contient jamais le jeton.
    """
    try:
        done = subprocess.run(
            ["gh", *arguments],
            capture_output=True,
            timeout=_TIMEOUT_S,
            check=False,
            encoding="utf-8",
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ReleaseError(f"outil gh indisponible ({type(error).__name__})") from error
    if done.returncode:
        raise ReleaseError(done.stderr.strip() or f"gh a échoué ({done.returncode})")
    return done.stdout


def main() -> int:
    """Lance une des trois opérations.

    Returns:
        0 si elle a réussi, 1 sinon : l'édition en ligne est alors restée la même.
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    fetching = actions.add_parser("fetch")
    fetching.add_argument("directory", type=Path)
    fetching.add_argument("--since", type=date.fromisoformat, required=True)
    actions.add_parser("publish").add_argument("directory", type=Path)
    going_back = actions.add_parser("rollback")
    going_back.add_argument("generation")
    going_back.add_argument("--with-its-ideas", action="store_true")
    options = parser.parse_args()
    try:
        match options.action:
            case "fetch":
                fetch(options.directory, options.since)
            case "publish":
                publish(options.directory)
            case _:
                rollback(options.generation, datetime.now(UTC), options.with_its_ideas)
    except (ReleaseError, ManifestError, ValueError) as error:
        logger.error("%s : %s", options.action, error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
