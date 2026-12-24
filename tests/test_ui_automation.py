"""Tests de `shared/ui_automation` : les modules se connectent chacun leur tour."""

from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import ModuleType, SimpleNamespace

import pytest

from shared import ui_automation


def test_modules_starting_together_connect_one_after_the_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ensemble, ils abîment pour de bon le fichier que comtypes écrit au premier lancement."""
    events: list[str] = []

    def get_module(_name: str) -> SimpleNamespace:
        events.append("début")
        time.sleep(0.02)
        return SimpleNamespace(IUIAutomation2=object())

    def create_object(_class_id: str, *, interface: object) -> SimpleNamespace:
        del interface
        return SimpleNamespace(GetRootElement=lambda: events.append("fin"))

    package, client = ModuleType("comtypes"), ModuleType("comtypes.client")
    vars(package).update(CoInitialize=lambda: None, client=client)
    vars(client).update(GetModule=get_module, CreateObject=create_object)
    monkeypatch.setitem(sys.modules, "comtypes", package)
    monkeypatch.setitem(sys.modules, "comtypes.client", client)
    together = Barrier(3)

    def connect(timeout_ms: int) -> int:
        together.wait()
        automation, _api = ui_automation.connect(transaction_timeout_ms=timeout_ms)
        return int(automation.TransactionTimeout)

    with ThreadPoolExecutor(3) as pool:
        assert list(pool.map(connect, (100, 200, 300))) == [100, 200, 300]
    assert events == ["début", "fin"] * 3
