"""Lance l'essai dans chaque application, puis affiche ce qui marche et ce qui ne marche pas.

Usage :
    python -m scripts.check_writing_coach                    (toutes les applications)
    python -m scripts.check_writing_coach word firefox

Environ une minute. Tout se passe sur des bureaux Windows invisibles : rien ne s'affiche,
le clavier et la souris restent libres. Word et PowerPoint doivent être fermés, sinon ils
sont laissés tranquilles. Aucun document n'est enregistré.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import os
import subprocess
import sys
import tempfile
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil
import win32con
import win32event
import win32job
import win32process
import win32service

from scripts.check_writing_coach.stage import FAILED, OK, SKIPPED

_ROOT = Path(__file__).resolve().parent.parent.parent
_OFFICE = {"word": "winword.exe", "powerpoint": "powerpnt.exe"}
_BROWSERS = ("chrome", "edge", "firefox")
_TIMEOUT_MS = 90_000
_PER_MONITOR = 2
_NAME_WIDTH, _PLACE_WIDTH, _STATUS_WIDTH = 11, 40, 11

Result = tuple[str, str, str]


def _play_here(name: str, folder: Path, results: Path) -> None:
    """Dans l'essai lui-même, déjà sur son bureau invisible : joue les cas de `name`."""
    # Comme Iris : les positions sont en vrais pixels, même si l'affichage est agrandi.
    if sys.platform == "win32":
        ctypes.windll.shcore.SetProcessDpiAwareness(_PER_MONITOR)
    with results.open("w", encoding="utf-8", buffering=1) as output:
        with contextlib.redirect_stdout(output):
            try:
                if name == "word":
                    from scripts.check_writing_coach import word_cases

                    word_cases.main()
                elif name == "powerpoint":
                    from scripts.check_writing_coach import powerpoint_cases

                    powerpoint_cases.main()
                else:
                    from scripts.check_writing_coach import browser_cases

                    browser_cases.main(name, folder)
            except Exception:  # l'essai s'arrête là, sa cause va dans le tableau
                reason = traceback.format_exc().strip().splitlines()
                output.write(f"{FAILED}\tessai interrompu\t{reason[-1]}\n")
    # Sans attendre les fils d'Office ni ceux du navigateur.
    os._exit(0)


def _play(name: str) -> list[Result]:
    """Joue les cas d'une application sur un bureau invisible."""
    if name in _OFFICE and _is_running(_OFFICE[name]):
        return [(SKIPPED, "tout", "déjà ouvert : ferme-le, puis relance l'essai")]
    # Un navigateur met un instant à lâcher ses fichiers.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        results = Path(folder) / "resultats.txt"
        command = [sys.executable, "-X", "utf8", "-m", "scripts.check_writing_coach"]
        is_late = _run_hidden([*command, "--play", folder, name], name)
        lines = results.read_text(encoding="utf-8").splitlines() if results.exists() else []
    found = [(status, place, detail) for status, place, detail in map(_split, lines)]
    if is_late:
        found.append((FAILED, "durée", "essai trop long, abandonné"))
    return found or [(FAILED, "démarrage", "aucun résultat")]


def _split(line: str) -> Result:
    status, _, rest = line.partition("\t")
    place, _, detail = rest.partition("\t")
    return status, place, detail


def _is_running(program: str) -> bool:
    names = (process.info["name"] for process in psutil.process_iter(["name"]))
    return any((name or "").lower() == program for name in names)


def _run_hidden(command: list[str], name: str) -> bool:
    """Exécute `command` sur un bureau invisible. Dit si le temps prévu est dépassé."""
    startup = win32process.STARTUPINFO()
    startup.lpDesktop = f"IrisEssai-{name}"
    # À garder jusqu'au bout : Windows supprime un bureau que plus personne ne tient.
    desktop = win32service.CreateDesktop(startup.lpDesktop, 0, win32con.GENERIC_ALL, None)
    process, thread, _, _ = win32process.CreateProcess(
        None,
        subprocess.list2cmdline(command),
        None,
        None,
        False,
        win32con.CREATE_NO_WINDOW | win32con.CREATE_SUSPENDED,
        None,
        str(_ROOT),
        startup,
    )
    # Un navigateur d'essai s'arrête avec l'essai. Office se ferme seul : l'arrêter de force
    # lui ferait croire à un plantage.
    job = _job() if name in _BROWSERS else None
    if job is not None:
        win32job.AssignProcessToJobObject(job, process)
    win32process.ResumeThread(thread)
    waited = win32event.WaitForSingleObject(process, _TIMEOUT_MS)
    if job is not None:
        job.Close()
    desktop.CloseDesktop()
    return bool(waited == win32event.WAIT_TIMEOUT)


def _job() -> win32job.PyHANDLE:
    """Groupe de programmes, tous arrêtés quand on le ferme."""
    job = win32job.CreateJobObject(None, "")
    kind = win32job.JobObjectExtendedLimitInformation
    limits = win32job.QueryInformationJobObject(job, kind)
    limits["BasicLimitInformation"]["LimitFlags"] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, kind, limits)
    return job


def main() -> int:
    """Rend 0 si tous les cas joués marchent."""
    names = (*_OFFICE, *_BROWSERS)
    parser = argparse.ArgumentParser(description="Essaie le Writing Coach en vrai.")
    parser.add_argument("applications", nargs="*", metavar="application", help=", ".join(names))
    parser.add_argument("--play", metavar="DOSSIER", help=argparse.SUPPRESS)
    options = parser.parse_args()
    unknown = set(options.applications) - set(names)
    if unknown:
        parser.error(f"inconnu : {', '.join(sorted(unknown))}. Au choix : {', '.join(names)}")
    if options.play:
        folder = Path(options.play)
        _play_here(options.applications[0], folder, folder / "resultats.txt")
    chosen = options.applications or names
    with ThreadPoolExecutor(len(chosen)) as pool:
        everything = dict(zip(chosen, pool.map(_play, chosen), strict=True))
    for name, results in everything.items():
        for status, place, detail in results:
            row = f"{name:{_NAME_WIDTH}}{place:{_PLACE_WIDTH}}{status:{_STATUS_WIDTH}}{detail}"
            sys.stdout.write(f"{row}\n")
    statuses = [status for results in everything.values() for status, _, _ in results]
    sys.stdout.write(f"\n{statuses.count(OK)} réussis, {statuses.count(FAILED)} en échec\n")
    return 1 if FAILED in statuses else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(main())
