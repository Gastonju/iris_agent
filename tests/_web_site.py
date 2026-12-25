"""Faux sites web : aucun test ne sort sur Internet."""

from __future__ import annotations

from collections.abc import Mapping

import httpx
import pytest
from PySide6.QtCore import QBuffer, QIODevice, QRandomGenerator, Qt
from PySide6.QtGui import QImage, QPainter

from shared import web_file


def use_web_site(
    monkeypatch: pytest.MonkeyPatch, files: Mapping[str, bytes | httpx.Response]
) -> list[httpx.Request]:
    """Sert `files` par adresse, et refuse le reste. Renvoie les demandes reçues."""
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        file = files.get(str(request.url), httpx.Response(403))
        return file if isinstance(file, httpx.Response) else httpx.Response(200, content=file)

    def connect() -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(answer))

    monkeypatch.setattr(web_file, "_client", connect)
    return requests


def diagram_png(width: int = 400, height: int = 300) -> bytes:
    """Schéma : des traits sur un fond uni."""
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    painter.drawEllipse(40, 40, width // 3, height // 3)
    painter.drawLine(0, height // 2, width, height // 2)
    painter.end()
    return _png(image)


def photo_png(width: int = 400, height: int = 300) -> bytes:
    """Photo : aucune couleur ne domine."""
    points = QRandomGenerator(7)
    gray = bytes(points.bounded(256) for _ in range(width * height))
    return _png(QImage(gray, width, height, width, QImage.Format.Format_Grayscale8))


def _png(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data().data())
