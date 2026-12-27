"""Fausse IA qui regarde les schémas d'un PDF ou d'une page web."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from shared import figure_explainer
from shared.ai_models import MAX_PICTURES
from shared.ask_ai import AiError


class FigureAi:
    """Explique chaque page demandée, après avoir échoué autant de fois que prévu."""

    def __init__(self, *failures: AiError) -> None:
        self.asked: list[list[int]] = []
        self.refused = 0
        self.kinds: dict[int, str] = {}
        self._failures = list(failures)

    def __call__(
        self,
        rules: str,
        text: str,
        schema: dict[str, Any],
        *,
        max_tokens: int,
        pictures: Sequence[bytes],
    ) -> dict[str, Any]:
        del rules, schema, max_tokens
        assert 0 < len(pictures) <= MAX_PICTURES
        if self._failures:
            self.refused += 1
            raise self._failures.pop(0)
        pages = [int(line.split()[1]) for line in text.splitlines()[1:]]
        self.asked.append(pages)
        return {
            "figures": [
                {
                    "page": page,
                    "kind": self.kinds.get(page, "schema"),
                    "sentences": [f"La courbe  {page}\nmonte", "puis redescend."],
                }
                for page in pages
            ]
        }


def use_figure_ai(monkeypatch: pytest.MonkeyPatch, *failures: AiError) -> FigureAi:
    """Remplace l'IA des schémas par une fausse."""
    ai = FigureAi(*failures)
    monkeypatch.setattr(figure_explainer, "ask_ai", ai)
    return ai
