"""Native DearPyGui host for ``UIElement`` trees (``DearPyGuiUiLibrary`` specs)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Sequence

from pyrolyze.api import ComponentMetadata, UIElement
from pyrolyze.backends.mountable_engine import MountedMountableNode
from pyrolyze.runtime import AppContextStore, DirectRenderContext, RenderContext, dirtyof, is_direct_mode
from pyrolyze_dearpygui.engine import DpgMountableEngine
from pyrolyze_dearpygui.generated_library import DearPyGuiUiLibrary
from pyrolyze_dearpygui.host import DpgRuntimeHost
from pyrolyze_dearpygui.live_host import LiveDpgHost


@dataclass(slots=True)
class NativeDearPyGuiHost:
    """Holds a live DearPyGui context, staging host, and mountable engine."""

    dpg_host: DpgRuntimeHost
    engine: DpgMountableEngine
    root_node: MountedMountableNode | None = None

    def run(self) -> None:
        """Block with ``dearpygui.start_dearpygui()`` until the viewport exits."""

        import dearpygui.dearpygui as dpg

        dpg.start_dearpygui()

    def close(self) -> None:
        """Clear mount bookkeeping and destroy the DearPyGui context."""

        root_node = self.root_node
        self.root_node = None
        try:
            if root_node is not None:
                self.engine.unmount(root_node)
        finally:
            stop = getattr(self.dpg_host, "stop", None)
            if callable(stop):
                stop()


def create_host(
    *,
    title: str = "PyRolyze",
    width: int = 800,
    height: int = 600,
    show_viewport: bool = True,
    vsync: bool = False,
) -> NativeDearPyGuiHost:
    """Create a started :class:`~pyrolyze_dearpygui.live_host.LiveDpgHost` and engine."""

    dpg_host = LiveDpgHost(
        title=title,
        width=width,
        height=height,
        show_viewport=show_viewport,
        vsync=vsync,
    )
    dpg_host.start()
    engine = DpgMountableEngine(DearPyGuiUiLibrary.WIDGET_SPECS, dpg_host)
    return NativeDearPyGuiHost(dpg_host=dpg_host, engine=engine, root_node=None)


def reconcile_window_content(
    host: NativeDearPyGuiHost,
    elements: Sequence[UIElement],
) -> MountedMountableNode:
    """Mount or update the single root ``UIElement`` (same contract as Qt/Tk native hosts)."""

    if len(elements) != 1:
        msg = (
            "pyrolyze_native_dearpygui requires exactly one root UIElement; "
            f"received {len(elements)}"
        )
        raise ValueError(msg)
    (element,) = elements
    if host.root_node is None:
        host.root_node = host.engine.mount(
            element,
            slot_id=element.slot_id,
            call_site_id=element.call_site_id,
        )
    else:
        host.root_node = host.engine.update(
            host.root_node,
            element,
            slot_id=element.slot_id,
            call_site_id=element.call_site_id,
        )
    return host.root_node


@dataclass(slots=True, eq=False)
class DpgRoot:
    """One mounted root component: its DearPyGui host, render context, and flushes."""

    host: NativeDearPyGuiHost
    context: RenderContext | DirectRenderContext
    closed: bool = False
    _flush_depth: int = field(default=0, init=False, repr=False)

    @property
    def _is_direct(self) -> bool:
        return isinstance(self.context, DirectRenderContext)

    @property
    def root_item(self) -> Any | None:
        return None if self.host.root_node is None else self.host.root_node.mountable

    def reconcile(self) -> None:
        if self._is_direct:
            return
        assert isinstance(self.context, RenderContext)
        reconcile_window_content(self.host, self.context.committed_ui())

    def post_flush(self, flush: Callable[[], None]) -> None:
        if self.closed:
            return
        self._flush_depth += 1
        try:
            flush()
        finally:
            self._flush_depth -= 1
            if self.closed and self._flush_depth == 0:
                self._retire()
        if not self.closed and not self._is_direct:
            self.reconcile()

    def close(self) -> None:
        """Retire the mounted tree, close app contexts, and stop the DearPyGui host."""
        if self.closed:
            return
        self.closed = True
        if self._flush_depth:
            return
        self._retire()

    def _retire(self) -> None:
        try:
            self.context.unmount()
        finally:
            if self._is_direct:
                # DirectRenderContext.unmount() owns native teardown; clear
                # host.root_node so host.close() only stops the DPG context.
                self.host.root_node = None
            try:
                self.context.close_app_contexts()
            finally:
                self.host.close()


def mount_root(
    component: Any,
    *args: Any,
    title: str = "PyRolyze",
    width: int = 800,
    height: int = 600,
    show_viewport: bool = True,
    vsync: bool = False,
    configure_store: Callable[[AppContextStore], None] | None = None,
    host: NativeDearPyGuiHost | None = None,
) -> DpgRoot:
    """Mount ``component(*args)`` as a root in a DearPyGui host."""
    meta = getattr(component, "_pyrolyze_meta", None)
    if not isinstance(meta, ComponentMetadata) or meta._func is None:
        raise RuntimeError(
            f"component {getattr(component, '__name__', repr(component))} "
            "was not compiled by PyRolyze"
        )
    target_host = host if host is not None else create_host(
        title=title,
        width=width,
        height=height,
        show_viewport=show_viewport,
        vsync=vsync,
    )
    store = AppContextStore(host_app=target_host.dpg_host)
    if configure_store is not None:
        configure_store(store)
    if is_direct_mode():
        def on_root_replaced(replaced: MountedMountableNode) -> None:
            target_host.root_node = replaced

        context = DirectRenderContext(
            engine=target_host.engine,
            app_context_store=store,
            on_root_replaced=on_root_replaced,
        )
        root = DpgRoot(host=target_host, context=context)
        context.set_flush_poster(root.post_flush)
        try:
            target_host.root_node = context.mount(component, *args)
        except BaseException:
            root.close()
            raise
        return root

    context_tx = RenderContext(app_context_store=store)
    root = DpgRoot(host=target_host, context=context_tx)
    context_tx.set_flush_poster(root.post_flush)
    try:
        context_tx.mount(lambda: meta._func(context_tx, dirtyof(), *args))
        root.reconcile()
    except BaseException:
        root.close()
        raise
    return root


__all__ = [
    "DpgRoot",
    "NativeDearPyGuiHost",
    "create_host",
    "mount_root",
    "reconcile_window_content",
]
