"""Borne la mémoire et la durée du programme qui l'appelle, et le lie à celui qui l'a lancé.

Tout s'arrête de l'extérieur : un calcul pris dans une bibliothèque, d'où Python ne reprend jamais
la main, est arrêté lui aussi.
"""

from __future__ import annotations

import sys

# Entre deux regards du gardien (voir `_watch_from_outside`).
_GLANCE_S = 0.2


def limit_this_process(memory: int, seconds: int, launcher: int) -> None:
    """Ce programme sera arrêté s'il dépasse l'une des bornes, sans fenêtre d'erreur.

    Hors de Windows, il le sera aussi quand le programme qui l'a lancé se ferme, même de force ;
    sous Windows, c'est à celui-ci d'appeler `tie_to_this_process`. À appeler avant de créer un fil.

    Args:
        memory: Mémoire au plus, en octets.
        seconds: Temps de calcul au plus, tous fils réunis. Attendre ne compte pas.
        launcher: Numéro du programme qui l'a lancé, donné par lui : il est peut-être déjà fermé.
    """
    if sys.platform == "win32":
        import win32api
        import win32job

        job = win32job.CreateJobObject(None, "")
        limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
        limits["ProcessMemoryLimit"] = memory
        # En centaines de nanosecondes.
        limits["BasicLimitInformation"]["PerProcessUserTimeLimit"] = seconds * 10_000_000
        limits["BasicLimitInformation"]["LimitFlags"] = (
            win32job.JOB_OBJECT_LIMIT_PROCESS_MEMORY
            | win32job.JOB_OBJECT_LIMIT_PROCESS_TIME
            | win32job.JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
        )
        win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
        win32job.AssignProcessToJobObject(job, win32api.GetCurrentProcess())
    else:
        import resource

        wanted = [(resource.RLIMIT_CPU, seconds), (resource.RLIMIT_CORE, 0)]
        if sys.platform == "linux":
            # Pas `RLIMIT_AS` : il compte aussi la place retenue d'avance, jamais remplie.
            wanted.append((resource.RLIMIT_DATA, memory))
        for kind, most in wanted:
            allowed = resource.getrlimit(kind)[1]
            least = most if allowed == resource.RLIM_INFINITY else min(most, allowed)
            resource.setrlimit(kind, (least, least))
        _watch_from_outside(memory, launcher)


def tie_to_this_process(pid: int) -> object:
    """Windows arrêtera le programme `pid` dès que celui-ci se ferme, même de force.

    Returns:
        Ce qui les lie, à garder tant que `pid` travaille : le jeter l'arrête. `None` ailleurs que
        sous Windows, ou si `pid` est déjà arrêté.
    """
    if sys.platform != "win32":
        return None
    import pywintypes
    import win32api
    import win32con
    import win32job

    # Un par programme : Windows refuse de réunir après coup deux programmes déjà bornés.
    job = win32job.CreateJobObject(None, "")
    limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    limits["BasicLimitInformation"]["LimitFlags"] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
    try:
        rights = win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE
        win32job.AssignProcessToJobObject(job, win32api.OpenProcess(rights, False, pid))
    except pywintypes.error:
        return None
    return job


if sys.platform != "win32":

    def _watch_from_outside(memory: int, launcher: int) -> None:
        """Lance un gardien, qui arrête ce programme si sa mémoire déborde ou si Iris n'est plus là.

        Un Mac ne sait pas borner la mémoire, et un fil de ce programme serait bloqué avec lui.
        """
        import os
        import signal
        import time

        import psutil

        watched = psutil.Process()
        if os.fork():
            return
        try:
            # Iris attend que la sortie de ce programme se ferme : le gardien n'en garde rien.
            for stream in range(3):
                os.close(stream)
            while os.getppid() == watched.pid:
                if watched.ppid() != launcher or watched.memory_info().rss > memory:
                    os.kill(watched.pid, signal.SIGKILL)
                time.sleep(_GLANCE_S)
        finally:
            os._exit(0)
