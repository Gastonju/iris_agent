"""Prépare les voix d'Iris (lecture, podcast) dans le dossier de données d'Iris (Windows).

Télécharge Pocket TTS (Kyutai, programme MIT, modèles CC BY 4.0) et vérifie chaque
empreinte : environ 450 Mo pour le français et l'anglais. La voix française
(`packaging/voice/french_speaker.safetensors`) est dans le dépôt : la refaire demande
d'accepter les conditions de Kyutai, voir `packaging/voice/CREDITS.txt`.

Hors du dépôt, donc commun à toutes les copies de travail. L'installeur Windows
l'embarque (`packaging/iris_agent.spec`) : l'utilisateur n'a rien à installer.

Usage :
    python scripts/build_voice.py
    python scripts/build_voice.py --downloads C:/chemin/des/fichiers
"""

from __future__ import annotations

import argparse
import logging
import re
import shutil
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.downloads import Download, fetch  # noqa: E402
from shared.voice.voice import (  # noqa: E402
    CONFIG_FILE,
    MODEL_FILE,
    PROGRAM_NAME,
    SECOND_SPEAKER_FILE,
    SPEAKER_FILE,
    TOKENIZER_FILE,
    voice_dir,
)

logger = logging.getLogger(__name__)

_CREDITS = PROJECT_ROOT / "packaging" / "voice"
_FRENCH_SPEAKER = _CREDITS / "french_speaker.safetensors"
_PROGRAM = Download(
    "pocket-tts-3.3.0-x86_64-pc-windows-msvc.zip",
    "https://github.com/kyutai-labs/pocket-tts/releases/download/v4.0.1/"
    "pocket-tts-3.3.0-x86_64-pc-windows-msvc.zip",
    "98753041f2e65744b989776f87bccb93f1f574a08afe1890c5427ec94cd6309c",
)
_PROGRAM_FILES = (PROGRAM_NAME, "LICENSE")
_MODELS_URL = (
    "https://huggingface.co/kyutai/pocket-tts-without-voice-cloning/resolve/"
    "0fc18535ef60b43603130f82832a2b6dbbe6b04b/languages"
)
_CONFIG_URL = "https://raw.githubusercontent.com/kyutai-labs/pocket-tts/v4.0.1/pocket_tts/config"
# `hf://…/french/model.safetensors@révision` : le programme irait le télécharger.
_REMOTE_FILE_RE = re.compile(r"hf://\S+/([\w.]+)@\w+")


@dataclass(frozen=True)
class _Language:
    code: str
    name: str
    model_sha256: str
    tokenizer_sha256: str
    config_sha256: str


_FRENCH = _Language(
    "fr",
    "french",
    "56366cfed6c25bfcd3bf4c61e66e06efaf52e78a5d06e1dcade1c588495bc699",
    "6211acffe9cb95172f71f0051f18e26ea305b2b32ea00b331ee976551c70887f",
    "d7c7ed10ebeb43151dd129bdbf4a90fb64d151e38acc11a4254fe785ad9aaf7d",
)
_ENGLISH = _Language(
    "en",
    "english",
    "4c56cbd171c63e8a26ea61f5d48b8a0cd8f3c51f4652c0ab9a19bfcced8c931d",
    "f498428e1eafee50492f7be13dc9bfafcfc12e508cd0eb1b01c92ecd5d8c6687",
    "8d0995b68708db77558b1a385df1fca7fd2f3d240da7619f864a9d37a7154af6",
)
_ENGLISH_SPEAKER = Download(
    "english/michael.safetensors",
    f"{_MODELS_URL}/english/embeddings/michael.safetensors",
    "9f6538650ed3b664ab847d05244f51f04db22ce7ea00e2b285f51d91d6308ce0",
)
# L'autre voix du podcast. En anglais, le même accent américain que la première.
_FRENCH_SECOND = Download(
    "french/estelle.safetensors",
    f"{_MODELS_URL}/french/embeddings/estelle.safetensors",
    "d9efd55657f74ba9483caec23f9fd1d155e121b058feef86af3760d54ea8aa15",
)
_ENGLISH_SECOND = Download(
    "english/eve.safetensors",
    f"{_MODELS_URL}/english/embeddings/eve.safetensors",
    "4444e6c2671a068ce385bba95fa6dd079e6432e51979ad1bfccd48d618363412",
)


def _install_program(downloads: Path, output: Path) -> None:
    with zipfile.ZipFile(fetch(_PROGRAM, downloads)) as archive:
        for item in archive.infolist():
            name = Path(item.filename).name
            if name in _PROGRAM_FILES:
                (output / name).write_bytes(archive.read(item))


def _install_language(
    language: _Language, speaker: Path, second: Download, downloads: Path, output: Path
) -> None:
    folder = output / language.code
    folder.mkdir()
    remote = f"{_MODELS_URL}/{language.name}"
    for name, url, sha256 in (
        (MODEL_FILE, f"{remote}/{MODEL_FILE}", language.model_sha256),
        (TOKENIZER_FILE, f"{remote}/{TOKENIZER_FILE}", language.tokenizer_sha256),
        (CONFIG_FILE, f"{_CONFIG_URL}/{language.name}.yaml", language.config_sha256),
    ):
        shutil.copyfile(
            fetch(Download(f"{language.name}/{name}", url, sha256), downloads), folder / name
        )
    config = folder / CONFIG_FILE
    text = _REMOTE_FILE_RE.sub(rf"{language.code}/\1", config.read_text(encoding="utf-8"))
    config.write_text(text, encoding="utf-8")
    shutil.copyfile(speaker, folder / SPEAKER_FILE)
    shutil.copyfile(fetch(second, downloads), folder / SECOND_SPEAKER_FILE)


def main() -> None:
    """Télécharge et vérifie les fichiers, puis remplace le dossier précédent."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--downloads", type=Path, help="Dossier où garder les fichiers.")
    args = parser.parse_args()

    output = voice_dir()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        downloads = args.downloads or Path(temporary)
        ready = Path(temporary) / "ready"
        ready.mkdir()
        _install_program(downloads, ready)
        _install_language(_FRENCH, _FRENCH_SPEAKER, _FRENCH_SECOND, downloads, ready)
        english = fetch(_ENGLISH_SPEAKER, downloads)
        _install_language(_ENGLISH, english, _ENGLISH_SECOND, downloads, ready)
        shutil.copyfile(_CREDITS / "CREDITS.txt", ready / "CREDITS.txt")
        shutil.rmtree(output, ignore_errors=True)
        shutil.copytree(ready, output)
    size = sum(file.stat().st_size for file in output.rglob("*") if file.is_file())
    logger.info("Voix prête dans %s (%d Mo).", output, size >> 20)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
