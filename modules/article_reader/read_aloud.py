"""Écoute d'un résumé ou d'une explication."""

from __future__ import annotations

from modules.article_reader.reading import Reading
from shared.voice.listening import Listening
from shared.voice.spoken_text import spoken
from shared.voice.voice import Line, Voice


def spoken_lines(reading: Reading) -> tuple[Line, ...]:
    """Idée principale puis chaque point, dans l'ordre affiché."""
    texts = (reading.headline, *(point.text for point in reading.points))
    said = (spoken(text, reading.language) for text in texts)
    return tuple(Line(text) for text in said if text)


def listening_to(reading: Reading) -> Listening | None:
    """Prépare l'écoute d'une lecture. `None` si la voix de sa langue n'est pas installée."""
    voice, lines = Voice(), spoken_lines(reading)
    if not lines or not voice.speaks(reading.language):
        return None
    return Listening(lines, reading.language, voice)
