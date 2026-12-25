"""Correcteur LanguageTool, lancé sur cet ordinateur : aucun texte ne sort de la machine.

Le programme et son Java viennent de `scripts/build_language_tool.py`, et l'installeur
Windows les embarque (`packaging/iris_agent.spec`).
"""

from __future__ import annotations

import http
import http.client
import json
import logging
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

from modules.writing_coach.text_language import Language
from shared.app_paths import app_data_dir

logger = logging.getLogger(__name__)

LANGUAGE_TOOL_DIR_NAME = "language_tool"
JAVA_DIR_NAME = "java"
SERVER_DIR_NAME = "server"
_CONFIG_FILE_NAME = "iris.properties"
# `pipeline…` : sans ça, les règles sont rechargées à chaque demande (2 à 4 s).
# `cache…` : seules les phrases modifiées sont relues (0,2 s au lieu de 6 sur un long mail).
_CONFIG = (
    "pipelineCaching=true\nmaxPipelinePoolSize=2\npipelineExpireTimeInSeconds=86400\n"
    "cacheSize=2000\ncacheTTLSeconds=3600\n"
)
# Environ 400 Mo en tout, 550 une fois l'anglais chargé. Avec les deux langues, 400 au lieu
# de 512 ici le font saturer sur les noms propres : 25 s pour relire un cours de biologie.
_JAVA_OPTIONS = ("-Xmx512m", "-XX:+UseSerialGC", "-XX:TieredStopAtLevel=1")

_HOST = "127.0.0.1"
# Large : le premier texte en anglais attend que ses règles soient chargées (10 s ou plus).
_CHECK_TIMEOUT_S = 60
# Large : ouvert avec Windows ou sur un PC chargé, il peut mettre plusieurs minutes.
_START_TIMEOUT_S = 600
_WARM_UP_TIMEOUT_S = 90
_STOP_TIMEOUT_S = 5
_RETRY_DELAY_S = 0.3
# Premier calcul lent : fait au démarrage, avec de quoi charger toutes les règles.
_WARM_UP_TEXT = "Bonjour Mme Kowalczyk, je vous envoi le raport. Les enfant joue, dites moi si ya."


def language_tool_dir() -> Path:
    """Dossier du correcteur : celui de l'Iris installé, ou celui du développeur.

    Le second est hors du dépôt, donc commun à toutes les copies de travail.
    """
    # PyInstaller pose cet attribut : le dossier des fichiers livrés avec l'exécutable.
    packed = getattr(sys, "_MEIPASS", None)
    return (Path(packed) if packed else app_data_dir()) / LANGUAGE_TOOL_DIR_NAME


class LanguageTool:
    """Démarre le correcteur, l'interroge, et garantit qu'il s'arrête avec Iris."""

    def __init__(self, directory: Path | None = None) -> None:
        """Prépare le correcteur, arrêté jusqu'à `start`.

        Args:
            directory: Dossier du correcteur (`language_tool_dir()` par défaut).
        """
        self._directory = directory if directory is not None else language_tool_dir()
        self._process: subprocess.Popen[bytes] | None = None
        self._port = 0
        self._job: object = None
        self._stopping = threading.Event()

    def start(self) -> bool:
        """Lance le correcteur et attend qu'il réponde. Long (10 à 30 s) : jamais sur le fil Qt.

        Returns:
            `False` s'il n'est pas installé, ne démarre pas, ou si `stop` a été appelé.
        """
        java = self._directory / JAVA_DIR_NAME / "bin" / _java_name()
        server = self._directory / SERVER_DIR_NAME
        if not java.is_file() or not server.is_dir():
            logger.warning("Correcteur absent : lancer scripts/build_language_tool.py.")
            return False
        (server / _CONFIG_FILE_NAME).write_text(_CONFIG, encoding="ascii")
        self._port = _free_port()
        started_at = time.monotonic()
        self._process = subprocess.Popen(
            [
                str(java),
                *_JAVA_OPTIONS,
                "-cp",
                "languagetool-server.jar",
                "org.languagetool.server.HTTPServer",
                "--config",
                # Relatif à `cwd` : Java lit mal certains noms d'utilisateur.
                _CONFIG_FILE_NAME,
                "--port",
                str(self._port),
            ],
            cwd=server,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self._job = _end_with_iris(self._process)
        if not self._wait_until_ready(started_at + _START_TIMEOUT_S):
            self.stop()
            return False
        # Le français seulement : l'anglais prend 150 Mo de plus, que tout le monde paierait.
        self._request(_WARM_UP_TEXT, Language.FRENCH, _WARM_UP_TIMEOUT_S)
        if self._stopping.is_set():
            return False
        logger.info("Correcteur prêt en %.0f s.", time.monotonic() - started_at)
        return True

    def is_alive(self) -> bool:
        """`False` si le correcteur s'est arrêté tout seul."""
        process = self._process
        return process is not None and process.poll() is None

    def ask(self, text: str, language: Language) -> object:
        """Fait relire `text`. Utilisable depuis plusieurs fils.

        Returns:
            La réponse JSON du correcteur, ou `None` s'il n'a pas répondu.
        """
        return self._request(text, language, _CHECK_TIMEOUT_S)

    def stop(self) -> None:
        """Arrête le correcteur."""
        self._stopping.set()
        process = self._process
        if process is None:
            return
        process.kill()
        try:
            process.wait(timeout=_STOP_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            logger.warning("Le correcteur met du temps à s'arrêter.")
        self._process = None

    def _wait_until_ready(self, deadline: float) -> bool:
        while not self._stopping.is_set() and time.monotonic() < deadline:
            process = self._process
            if process is None or process.poll() is not None:
                logger.warning("Le correcteur s'est arrêté au démarrage.")
                return False
            try:
                with socket.create_connection((_HOST, self._port), timeout=1):
                    return True
            except OSError:
                self._stopping.wait(_RETRY_DELAY_S)
        if not self._stopping.is_set():
            logger.warning("Le correcteur n'a pas répondu à temps.")
        return False

    def _request(self, text: str, language: Language, timeout_s: float) -> object:
        # `http.client` et pas `urllib` : jamais de proxy, la demande reste locale.
        connection = http.client.HTTPConnection(_HOST, self._port, timeout=timeout_s)
        try:
            connection.request(
                "POST",
                "/v2/check",
                urlencode({"language": language, "text": text}),
                {"Content-Type": "application/x-www-form-urlencoded"},
            )
            answer = connection.getresponse()
            body = answer.read()
            if answer.status != http.HTTPStatus.OK:
                logger.warning("Le correcteur a répondu %d.", answer.status)
                return None
            return json.loads(body)
        except (OSError, http.client.HTTPException, ValueError) as error:
            if not self._stopping.is_set():
                logger.warning("Correcteur injoignable : %s.", type(error).__name__)
            return None
        finally:
            connection.close()


def _java_name() -> str:
    return "java.exe" if sys.platform == "win32" else "java"


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind((_HOST, 0))
        return int(probe.getsockname()[1])


def _end_with_iris(process: subprocess.Popen[bytes]) -> object:
    """Lie le correcteur à Iris : même après un plantage, il ne reste pas en mémoire.

    Returns:
        L'objet Windows à garder en vie aussi longtemps que le correcteur.
    """
    if sys.platform != "win32":
        return None

    import pywintypes
    import win32api
    import win32con
    import win32job

    try:
        job = win32job.CreateJobObject(None, "")
        limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
        limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
        access = win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE
        handle = win32api.OpenProcess(access, False, process.pid)
        win32job.AssignProcessToJobObject(job, handle)
    except pywintypes.error:
        logger.warning("Le correcteur pourrait rester ouvert si Iris s'arrête brutalement.")
        return None
    return job
