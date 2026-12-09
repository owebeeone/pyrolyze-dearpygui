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
