"""Sorte d'une tâche, partagée par le module Planner et la fenêtre d'Iris."""

from __future__ import annotations

from enum import StrEnum


class TaskKind(StrEnum):
    """Les valeurs sont enregistrées dans la base : ne pas les changer."""

    TASK = "task"
    HOMEWORK = "homework"
    EXAM = "exam"
