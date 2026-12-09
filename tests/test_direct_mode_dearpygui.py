"""Direct Mode integration tests for pyrolyze-dearpygui (isolated subprocesses)."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest


def _run_direct(script: str) -> None:
    env = dict(os.environ)
    env["PYROLYZE_RUNTIME_MODE"] = "direct"
    proc = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(script)],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"Direct Mode DearPyGui subprocess failed (rc={proc.returncode})\n"
            f"--- STDOUT ---\n{proc.stdout}\n--- STDERR ---\n{proc.stderr}"
        )


def test_dearpygui_direct_recording_host_events_tag_stability_and_teardown() -> None:
    _run_direct(
        """
        from pyrolyze.compiler import load_transformed_namespace
        from pyrolyze.runtime import DirectRenderContext
        from pyrolyze_dearpygui.engine import DpgMountableEngine
        from pyrolyze_dearpygui.generated_library import DearPyGuiUiLibrary
        from pyrolyze_dearpygui.host import RecordingDpgHost
        from pyrolyze_dearpygui.native_host import NativeDearPyGuiHost, mount_root

        SOURCE = '''
        #@pyrolyze
        from pyrolyze.api import keyed, pyrolyze, use_state
        from pyrolyze_dearpygui.pyrolyze_library import DearPyGuiPyrolyzeUiLibrary as Dpg

        @pyrolyze
        def counter_window(ctrl) -> None:
            count, set_count = use_state(0)
            items, set_items = use_state(["a", "b"])
            ctrl["set_items"] = set_items
            with Dpg.CDpgWindow(label=f"Win {count}", width=400, height=300):
                Dpg.CDpgText(default_value=f"Count: {count}")
                Dpg.CDpgButton(label="Inc", on_press=lambda: set_count(lambda c: c + 1))
                with Dpg.CDpgGroup():
                    for key in keyed(items, lambda x: x):
                        Dpg.CDpgText(default_value=f"Row:{key}")
        '''

        ns = load_transformed_namespace(
            SOURCE,
            module_name="tests.dpg_direct_recording",
            filename="/virtual/tests/dpg_direct_recording.py",
        )
        dpg_host = RecordingDpgHost()
        engine = DpgMountableEngine(DearPyGuiUiLibrary.WIDGET_SPECS, dpg_host)
        native_host = NativeDearPyGuiHost(dpg_host=dpg_host, engine=engine)
        ctrl = {}
        root = mount_root(ns["counter_window"], ctrl, host=native_host)
        try:
            assert isinstance(root.context, DirectRenderContext)
            win_node = root.host.root_node
            assert win_node is not None
            win_tag = win_node.mountable.tag
            text_node, btn_node, grp_node = win_node.child_nodes
            text_tag = text_node.mountable.tag
            btn_tag = btn_node.mountable.tag
            assert dpg_host.get_config_value(win_tag, "label") == "Win 0"
            assert dpg_host.get_config_value(text_tag, "default_value") == "Count: 0"
            assert [dpg_host.get_config_value(n.mountable.tag, "default_value") for n in grp_node.child_nodes] == [
                "Row:a",
                "Row:b",
            ]

            # Dispatch button callback wired via configure_item(..., callback=...)
            cb = dpg_host.get_config_value(btn_tag, "callback")
            assert callable(cb)
            cb()

            # Tags stay identical in place; props updated directly.
            assert root.host.root_node.mountable.tag == win_tag
            assert text_node.mountable.tag == text_tag
            assert btn_node.mountable.tag == btn_tag
            assert dpg_host.get_config_value(win_tag, "label") == "Win 1"
            assert dpg_host.get_config_value(text_tag, "default_value") == "Count: 1"

            # Keyed reorder preserves tags and updates parent children_order.
            tag_a, tag_b = grp_node.child_nodes[0].mountable.tag, grp_node.child_nodes[1].mountable.tag
            ctrl["set_items"](["b", "a"])
            assert [n.mountable.tag for n in grp_node.child_nodes] == [tag_b, tag_a]
            assert list(dpg_host.children_order[grp_node.mountable.tag]) == [tag_b, tag_a]
        finally:
            root.close()

        assert root.closed
        assert root.host.root_node is None
        assert any(op == "delete_item" and rec["item"] == win_tag for op, rec in dpg_host.operations)
        """
    )


def test_dearpygui_direct_live_host_and_grid_example() -> None:
    pytest.importorskip("dearpygui")
    _run_direct(
        """
        from pathlib import Path
        import dearpygui.dearpygui as dpg
        from pyrolyze.compiler import load_transformed_namespace
        from pyrolyze.runtime import DirectRenderContext
        from pyrolyze_dearpygui.native_host import mount_root

        grid_path = Path("pyrolyze-dearpygui/examples/grid_app_dearpygui.py")
        if not grid_path.exists():
            grid_path = Path("examples/grid_app_dearpygui.py")
        ns = load_transformed_namespace(
            grid_path.read_text(encoding="utf-8"),
            module_name="examples.grid_app_dearpygui",
            filename=str(grid_path),
        )
        root = mount_root(
            ns["grid_app_dearpygui"],
            title="Direct Grid Test",
            width=320,
            height=240,
            show_viewport=False,
        )
        try:
            assert isinstance(root.context, DirectRenderContext)
            assert root.root_item is not None
            tag = int(root.root_item.tag)
            assert dpg.does_item_exist(tag)
            assert root.host.dpg_host.get_config_value(tag, "label") == "Native DearPyGui Grid"
        finally:
            root.close()
        assert root.closed
        assert root.host.root_node is None
        """
    )


def _run_mode(script: str, mode: str) -> None:
    env = dict(os.environ)
    env["PYROLYZE_RUNTIME_MODE"] = mode
    proc = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(script)],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"DearPyGui {mode} subprocess failed (rc={proc.returncode})\n"
            f"--- STDOUT ---\n{proc.stdout}\n--- STDERR ---\n{proc.stderr}"
        )


_RECORDING_COUNTER = """
import threading

from pyrolyze.compiler import load_transformed_namespace
from pyrolyze_dearpygui.engine import DpgMountableEngine
from pyrolyze_dearpygui.generated_library import DearPyGuiUiLibrary
from pyrolyze_dearpygui.host import RecordingDpgHost
from pyrolyze_dearpygui.native_host import NativeDearPyGuiHost, mount_root

SOURCE = '''
#@pyrolyze
from pyrolyze.api import pyrolyze, use_state
from pyrolyze_dearpygui.pyrolyze_library import DearPyGuiPyrolyzeUiLibrary as Dpg

@pyrolyze
def win(ctrl) -> None:
    count, set_count = use_state(0)
    ctrl["set_count"] = set_count
    with Dpg.CDpgWindow(label=f"Win {count}", width=400, height=300):
        Dpg.CDpgText(default_value=f"Count: {count}")
'''

ns = load_transformed_namespace(
    SOURCE, module_name="tests.dpg_recording_counter", filename="/virtual/tests/dpg_recording_counter.py"
)
dpg_host = RecordingDpgHost()
engine = DpgMountableEngine(DearPyGuiUiLibrary.WIDGET_SPECS, dpg_host)
native_host = NativeDearPyGuiHost(dpg_host=dpg_host, engine=engine)
ctrl = {}
root = mount_root(ns["win"], ctrl, host=native_host)


def window_label():
    return dpg_host.get_config_value(root.host.root_node.mountable.tag, "label")
"""

_OFF_THREAD_SETTER = (
    _RECORDING_COUNTER
    + """
try:
    result = {}

    def worker():
        try:
            ctrl["set_count"](1)
            result["ok"] = True
        except BaseException as exc:
            result["err"] = f"{type(exc).__name__}: {str(exc)[:80]}"

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()
    assert result == {"ok": True}, result
    # Nothing renders off the render thread; the frame loop's drain applies it.
    assert window_label() == "Win 0"
    native_host.run_frame_callbacks()
    assert window_label() == "Win 1"
    # On the render thread the update applies at once.
    ctrl["set_count"](2)
    assert window_label() == "Win 2"
finally:
    root.close()
assert root.drain not in native_host.frame_callbacks
"""
)


def test_dearpygui_off_thread_setter_is_applied_on_the_render_thread_direct() -> None:
    _run_mode(_OFF_THREAD_SETTER, "direct")


def test_dearpygui_off_thread_setter_is_applied_on_the_render_thread_transactional() -> None:
    _run_mode(_OFF_THREAD_SETTER, "transactional")


def test_dearpygui_direct_native_fault_closes_the_root() -> None:
    _run_mode(
        _RECORDING_COUNTER
        + """
store = root.context.app_context_store
original_patch = engine.direct_patch_props
fault = {"on": False}


def faulty_patch(node, kind, props):
    if fault["on"]:
        raise RuntimeError("forced native fault")
    return original_patch(node, kind, props)


engine.direct_patch_props = faulty_patch
try:
    fault["on"] = True
    try:
        ctrl["set_count"](1)
    except RuntimeError as exc:
        assert "forced native fault" in str(exc)
    else:
        raise AssertionError("expected the native fault to be raised")
    assert root.context.retired_on_fault
    assert root.closed
    assert store._closed
    assert root.host.root_node is None
finally:
    root.close()
""",
        "direct",
    )


def test_dearpygui_direct_failing_queued_flush_does_not_stop_the_drain() -> None:
    _run_mode(
        _RECORDING_COUNTER.replace(
            "    count, set_count = use_state(0)\n",
            "    count, set_count = use_state(0)\n"
            "    if count == 1:\n"
            "        raise RuntimeError('transient body error')\n",
        )
        + """
try:
    for value in (1, 2):
        thread = threading.Thread(target=lambda v=value: ctrl["set_count"](v))
        thread.start()
        thread.join()
    native_host.run_frame_callbacks()
    assert window_label() == "Win 2"
    assert not root.closed
finally:
    root.close()
""",
        "direct",
    )


_CHAIN = (
    _RECORDING_COUNTER.replace(
        "    ctrl[\"set_count\"] = set_count\n",
        "    ctrl[\"set_count\"] = set_count\n"
        "    use_effect(lambda: (set_count(count + 1) if 0 < count < 400 else None), deps=(count,))\n",
    ).replace("import pyrolyze, use_state", "import pyrolyze, use_effect, use_state")
    + """
try:
    ctrl["set_count"](1)
    assert window_label() == "Win 400", window_label()
    assert not root.closed
finally:
    root.close()
"""
)


_RAISING_CHAIN = (
    _RECORDING_COUNTER.replace(
        "    ctrl[\"set_count\"] = set_count\n",
        "    ctrl[\"set_count\"] = set_count\n"
        "    use_effect(lambda: ctrl.get(\"step\", lambda *_: None)(count, set_count), deps=(count,))\n",
    ).replace("import pyrolyze, use_state", "import pyrolyze, use_effect, use_state")
    + """
depth = {"max": 0}


def step(count, set_count):
    depth["max"] = max(depth["max"], root._flush_depth)
    if 0 < count < 400:
        set_count(count + 1)
        raise RuntimeError(f"effect error at {count}")


ctrl["step"] = step
try:
    # Every step re-arms the next one and raises. Each raising flush hands its
    # leftover work back to the poster; while a flush is running that must
    # queue for the next drain, not run nested inside it.
    try:
        ctrl["set_count"](1)
    except Exception:
        pass
    root.drain()
    assert window_label() == "Win 400", window_label()
    assert not root.closed
    assert depth["max"] <= 1, depth["max"]
finally:
    root.close()
"""
)


def test_dearpygui_raising_effect_chain_does_not_nest_flushes_direct() -> None:
    _run_mode(_RAISING_CHAIN, "direct")


def test_dearpygui_raising_effect_chain_does_not_nest_flushes_transactional() -> None:
    _run_mode(_RAISING_CHAIN, "transactional")


def test_dearpygui_effect_state_chain_completes_without_nesting_direct() -> None:
    _run_mode(_CHAIN, "direct")


def test_dearpygui_effect_state_chain_completes_without_nesting_transactional() -> None:
    _run_mode(_CHAIN, "transactional")


_MOUNT_TIME_UPDATE_FAILS = (
    _RECORDING_COUNTER.replace(
        "    ctrl[\"set_count\"] = set_count\n",
        "    ctrl[\"set_count\"] = set_count\n"
        "    use_effect(lambda: set_count(1), deps=())\n"
        "    if count == 1 and ctrl.get('fail'):\n"
        "        raise RuntimeError('body error on the first update')\n",
    )
    .replace("import pyrolyze, use_state", "import pyrolyze, use_effect, use_state")
    .replace("ctrl = {}\n", "ctrl = {'fail': True}\n")
    + """
try:
    # mount_root returned a live root; the failed update kept the old UI.
    assert not root.closed
    assert window_label() == "Win 0"
    ctrl["fail"] = False
    ctrl["set_count"](2)
    assert window_label() == "Win 2"
finally:
    root.close()
"""
)


def test_dearpygui_mount_time_update_error_keeps_the_root_direct() -> None:
    _run_mode(_MOUNT_TIME_UPDATE_FAILS, "direct")


def test_dearpygui_mount_time_update_error_keeps_the_root_transactional() -> None:
    _run_mode(_MOUNT_TIME_UPDATE_FAILS, "transactional")


_RUN_LOOP_PRELUDE = """
import dearpygui.dearpygui as dpg

stopped = {"value": False}
dpg_host.stop = lambda: stopped.__setitem__("value", True)
frames = {"n": 0}


def is_running():
    assert not stopped["value"], "is_dearpygui_running called after the host stopped"
    return frames["n"] < 50


def render_frame():
    assert not stopped["value"], "render_dearpygui_frame called after the host stopped"
    frames["n"] += 1


dpg.is_dearpygui_running = is_running
dpg.render_dearpygui_frame = render_frame
"""


def test_dearpygui_run_loop_ends_after_a_native_fault_in_a_queued_flush() -> None:
    _run_mode(
        _RECORDING_COUNTER
        + _RUN_LOOP_PRELUDE
        + """
original_patch = engine.direct_patch_props


def faulty_patch(node, kind, props):
    raise RuntimeError("forced native fault")


engine.direct_patch_props = faulty_patch
thread = threading.Thread(target=lambda: ctrl["set_count"](1))
thread.start()
thread.join()
native_host.run()
assert root.closed and root.context.retired_on_fault
assert stopped["value"]
assert frames["n"] == 0, frames
""",
        "direct",
    )


def test_dearpygui_run_loop_ends_when_the_root_closes_inside_a_frame() -> None:
    for mode in ("direct", "transactional"):
        _run_mode(
            _RECORDING_COUNTER
            + _RUN_LOOP_PRELUDE
            + """
def close_on_third_frame():
    if frames["n"] == 3:
        root.close()


native_host.frame_callbacks.append(close_on_third_frame)
native_host.run()
assert root.closed and stopped["value"]
assert frames["n"] == 3, frames
""",
            mode,
        )


def test_dearpygui_invalid_runtime_mode_allocates_no_host() -> None:
    _run_mode(
        """
from pyrolyze.compiler import load_transformed_namespace
import pyrolyze_dearpygui.native_host as native_host

SOURCE = '''
#@pyrolyze
from pyrolyze.api import pyrolyze
from pyrolyze_dearpygui.pyrolyze_library import DearPyGuiPyrolyzeUiLibrary as Dpg

@pyrolyze
def win() -> None:
    Dpg.CDpgText(default_value="x")
'''
ns = load_transformed_namespace(SOURCE, module_name="tests.dpg_bad_mode", filename="/virtual/tests/dpg_bad_mode.py")
created = []
native_host.create_host = lambda **kwargs: created.append(kwargs)
try:
    native_host.mount_root(ns["win"])
except ValueError as exc:
    assert "PYROLYZE_RUNTIME_MODE" in str(exc)
else:
    raise AssertionError("expected ValueError")
assert created == []
""",
        "bogus",
    )
