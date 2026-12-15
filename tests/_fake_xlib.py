"""Faux Xlib minimal pour tester window_watcher.py/window_actions.py sans X11 reel.

python-xlib n'est pas installe sur cette machine de dev (marque
`sys_platform == "linux"` dans requirements.txt, cette machine est
Windows) : on injecte un paquet Xlib factice dans sys.modules avant que le
code sous test ne fasse `import Xlib.display` (import differe, voir
window_watcher.py/window_actions.py). Couvre uniquement la surface
EWMH/ICCCM reellement utilisee par le projet - pas un faux serveur X11
complet. Nom prefixe `_` (pas test_*) : ce n'est pas un module de tests,
pytest ne doit pas essayer de le collecter. Ne contient que les classes
factices : la fixture `fake_xlib` elle-meme vit dans conftest.py (sinon
l'importer dans chaque fichier de test declenche un faux positif
"redefinition" de ruff sur chaque parametre de test qui s'appelle pareil).
"""

from __future__ import annotations

import types
from typing import Any


class FakeClientMessage:
    """Remplace `Xlib.protocol.event.ClientMessage` — capture les arguments reçus."""

    def __init__(self, window: Any, client_type: str, data: tuple[int, list[int]]) -> None:
        self.window = window
        self.client_type = client_type
        self.data = data


class FakeProperty:
    """Remplace la valeur retournée par `Window.get_full_property`."""

    def __init__(self, value: Any) -> None:
        self.value = value


class FakeWindow:
    """Remplace une ressource `Xlib.xobject.drawable.Window` — un id + des propriétés EWMH."""

    def __init__(
        self, window_id: int, properties: dict[str, Any] | None = None, wm_name: str = ""
    ) -> None:
        self.id = window_id
        self._properties = properties or {}
        self._wm_name = wm_name
        self.sent_events: list[FakeClientMessage] = []

    def get_full_property(self, atom: str, _prop_type: int) -> FakeProperty | None:
        if atom not in self._properties:
            return None
        return FakeProperty(self._properties[atom])

    def get_wm_name(self) -> str:
        return self._wm_name

    def send_event(self, event: FakeClientMessage, event_mask: int) -> None:
        del event_mask
        self.sent_events.append(event)


class FakeDisplay:
    """Remplace `Xlib.display.Display()` — un faux écran X11 en mémoire."""

    def __init__(
        self, root: FakeWindow, windows_by_id: dict[int, FakeWindow] | None = None
    ) -> None:
        self.root = root
        self._windows_by_id = windows_by_id or {}
        self.flush_count = 0

    def screen(self) -> Any:
        return types.SimpleNamespace(root=self.root)

    def intern_atom(self, name: str) -> str:
        return name

    def create_resource_object(self, kind: str, window_id: int) -> FakeWindow:
        assert kind == "window"
        return self._windows_by_id[window_id]

    def flush(self) -> None:
        self.flush_count += 1


class FakeXlibState:
    """Point d'entrée du fixture `fake_xlib` : branche le faux écran retourné par `Display()`."""

    def __init__(self) -> None:
        self._display: FakeDisplay | None = None

    def set_display(self, display: FakeDisplay) -> None:
        self._display = display

    def display_factory(self) -> FakeDisplay:
        assert self._display is not None, "fake_xlib.set_display() doit être appelé avant"
        return self._display


def build_fake_xlib_modules(state: FakeXlibState) -> dict[str, types.ModuleType]:
    """Construit les faux modules `Xlib.*` à injecter dans `sys.modules` (voir `conftest.py`)."""
    xlib_pkg = types.ModuleType("Xlib")
    display_mod = types.ModuleType("Xlib.display")
    x_mod = types.ModuleType("Xlib.X")
    xutil_mod = types.ModuleType("Xlib.Xutil")
    protocol_mod = types.ModuleType("Xlib.protocol")
    protocol_event_mod = types.ModuleType("Xlib.protocol.event")
    xobject_mod = types.ModuleType("Xlib.xobject")
    xobject_drawable_mod = types.ModuleType("Xlib.xobject.drawable")

    display_mod.Display = state.display_factory  # type: ignore[attr-defined]
    x_mod.AnyPropertyType = 0  # type: ignore[attr-defined]
    x_mod.CurrentTime = 0  # type: ignore[attr-defined]
    x_mod.SubstructureRedirectMask = 1  # type: ignore[attr-defined]
    x_mod.SubstructureNotifyMask = 2  # type: ignore[attr-defined]
    xutil_mod.IconicState = 3  # type: ignore[attr-defined]
    protocol_event_mod.ClientMessage = FakeClientMessage  # type: ignore[attr-defined]
    xobject_drawable_mod.Window = FakeWindow  # type: ignore[attr-defined]

    # `import Xlib.display` doit pouvoir résoudre `Xlib.display` comme un
    # attribut du paquet `Xlib` : fixé nous-mêmes, sans dépendre d'une
    # nuance de la machinerie d'import pour un module déjà dans sys.modules.
    xlib_pkg.display = display_mod  # type: ignore[attr-defined]
    xlib_pkg.X = x_mod  # type: ignore[attr-defined]
    xlib_pkg.Xutil = xutil_mod  # type: ignore[attr-defined]
    xlib_pkg.protocol = protocol_mod  # type: ignore[attr-defined]
    xlib_pkg.xobject = xobject_mod  # type: ignore[attr-defined]
    protocol_mod.event = protocol_event_mod  # type: ignore[attr-defined]
    xobject_mod.drawable = xobject_drawable_mod  # type: ignore[attr-defined]

    return {
        "Xlib": xlib_pkg,
        "Xlib.display": display_mod,
        "Xlib.X": x_mod,
        "Xlib.Xutil": xutil_mod,
        "Xlib.protocol": protocol_mod,
        "Xlib.protocol.event": protocol_event_mod,
        "Xlib.xobject": xobject_mod,
        "Xlib.xobject.drawable": xobject_drawable_mod,
    }
