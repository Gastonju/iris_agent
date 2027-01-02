"""Borne la mémoire et la durée du programme qui l'appelle.

C'est le système qui compte et qui arrête : un calcul pris dans une bibliothèque, d'où Python ne
reprend jamais la main, est arrêté lui aussi.
"""

from __future__ import annotations

import sys


def limit_this_process(memory: int, seconds: int) -> None:
    """Le système arrêtera ce programme s'il dépasse l'une des bornes, sans fenêtre d'erreur.

    Args:
        memory: Mémoire réservée au plus, en octets. Sans effet sur un Mac, qui ne sait pas la
            borner.
        seconds: Temps de calcul au plus, tous fils réunis. Attendre ne compte pas.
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
