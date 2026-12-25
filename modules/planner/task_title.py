"""Titre d'une tâche dans un autre agenda, où rien d'autre ne dit que c'est un examen."""

from __future__ import annotations

from modules.planner.task_list import Task
from shared.i18n import tr
from shared.task_kind import TaskKind

# Textes sources en français.
_KIND_PREFIXES = {TaskKind.HOMEWORK: "Devoir", TaskKind.EXAM: "Examen"}


def title_elsewhere(task: Task) -> str:
    """Titre précédé de « Devoir » ou « Examen », sauf s'il le dit déjà."""
    prefix = tr(_KIND_PREFIXES[task.kind]) if task.kind in _KIND_PREFIXES else ""
    if prefix.casefold() in task.title.casefold():
        return task.title
    return f"{prefix} : {task.title}"
