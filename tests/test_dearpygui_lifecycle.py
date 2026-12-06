"""``on_mount`` / ``on_unmount`` through ``DpgMountableEngine`` (recording host)."""

from __future__ import annotations

from dataclasses import dataclass, field

from pyrolyze.api import UIElement
from pyrolyze_dearpygui.engine import DpgMountableEngine
from pyrolyze_dearpygui.host import RecordingDpgHost
from pyrolyze_dearpygui.items import DpgButtonItem
from pyrolyze_dearpygui.specs import FIXTURE_WIDGET_SPECS

_MOUNTED = "mounted"
_UNMOUNTED = "unmounted"


@dataclass(frozen=True, slots=True)
class _LifecycleCall:
    phase: str
    mountable: object
    item_deleted: bool


@dataclass(slots=True)
class _LifecycleRecorder:
    host: RecordingDpgHost
    calls: list[_LifecycleCall] = field(default_factory=list)

    def _record(self, phase: str, mountable: object) -> None:
        tag = getattr(mountable, "tag")
        deleted = any(
            op[0] == "delete_item" and op[1]["item"] == tag for op in self.host.operations
        )
        self.calls.append(_LifecycleCall(phase=phase, mountable=mountable, item_deleted=deleted))

    def on_mount(self, mountable: object) -> None:
        self._record(_MOUNTED, mountable)

    def on_unmount(self, mountable: object) -> None:
        self._record(_UNMOUNTED, mountable)


def _window(*children: UIElement) -> UIElement:
    return UIElement(kind="DpgWindow", props={"label": "App"}, slot_id="win", children=children)


def _button(recorder: _LifecycleRecorder, label: str) -> UIElement:
    return UIElement(
        kind="DpgButton",
        props={"label": label, "on_mount": recorder.on_mount, "on_unmount": recorder.on_unmount},
        slot_id="btn",
    )


def test_button_lifecycle_mount_update_remove() -> None:
    host = RecordingDpgHost()
    engine = DpgMountableEngine(FIXTURE_WIDGET_SPECS, host)
    recorder = _LifecycleRecorder(host=host)

    root = engine.mount(_window(_button(recorder, "One")))
    button = root.child_nodes[0].mountable
    assert isinstance(button, DpgButtonItem)
    assert host.config_shadow[int(button.tag)]["label"] == "One"

    root = engine.update(root, _window(_button(recorder, "Two")))
    assert root.child_nodes[0].mountable is button
    assert host.config_shadow[int(button.tag)]["label"] == "Two"

    engine.update(root, _window())

    assert recorder.calls == [
        _LifecycleCall(phase=_MOUNTED, mountable=button, item_deleted=False),
        _LifecycleCall(phase=_UNMOUNTED, mountable=button, item_deleted=False),
    ]
    assert any(op[0] == "delete_item" and op[1]["item"] == button.tag for op in host.operations)
