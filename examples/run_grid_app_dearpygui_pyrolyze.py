"""Run the native ``@pyrolyze`` DearPyGui grid example (``CDpg*`` + ``pyrolyze_native_dearpygui``).

``uv run python examples/run_grid_app_dearpygui_pyrolyze.py``
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pyrolyze.compiler import load_transformed_namespace
from pyrolyze_dearpygui.native_host import create_host, reconcile_window_content
from pyrolyze.runtime import (
    AppContextKey,
    AppContextStore,
    DirectRenderContext,
    RenderContext,
    dirtyof,
    is_direct_mode,
)


SOURCE_PATH = Path(__file__).with_name("grid_app_dearpygui.py")


def _load_component() -> Any:
    source = SOURCE_PATH.read_text(encoding="utf-8")
    namespace = load_transformed_namespace(
        source,
        module_name="examples.grid_app_dearpygui",
        filename=str(SOURCE_PATH),
    )
    return namespace["grid_app_dearpygui"]


def build_app_host() -> tuple[Any, RenderContext | DirectRenderContext]:
    component = _load_component()
    host = create_host(title="Native DearPyGui Grid", width=960, height=640)
    if is_direct_mode():
        store = AppContextStore(host_app=host.dpg_host)

        def on_root_replaced(replaced: Any) -> None:
            host.root_node = replaced

        ctx_direct = DirectRenderContext(
            engine=host.engine,
            app_context_store=store,
            on_root_replaced=on_root_replaced,
        )

        def cleanup_direct() -> None:
            try:
                ctx_direct.unmount()
            finally:
                host.root_node = None

        cleanup_key = AppContextKey(
            "Native DearPyGui Grid Direct Cleanup",
            lambda _host: cleanup_direct,
            close=lambda finish: finish(),
        )
        store.get(cleanup_key)
        ctx_direct.set_flush_poster(lambda callback: callback())
        host.root_node = ctx_direct.mount(component)
        return host, ctx_direct

    ctx = RenderContext()

    def reconcile_host() -> None:
        reconcile_window_content(host, ctx.committed_ui())

    def render_root() -> None:
        component._pyrolyze_meta._func(ctx, dirtyof())

    def post_flush(callback: Any) -> None:
        callback()
        reconcile_host()

    ctx.set_flush_poster(post_flush)
    ctx.mount(render_root)
    reconcile_host()
    return host, ctx


def main() -> int:
    host, ctx = build_app_host()
    try:
        host.run()
        return 0
    finally:
        ctx.close_app_contexts()
        host.close()


if __name__ == "__main__":
    raise SystemExit(main())
