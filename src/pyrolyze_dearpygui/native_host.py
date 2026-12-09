"""Native DearPyGui host for ``UIElement`` trees (``DearPyGuiUiLibrary`` specs)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import logging
from queue import Empty, SimpleQueue
import threading
from typing import Any, Sequence

from pyrolyze.api import ComponentMetadata, UIElement
from pyrolyze.backends.mountable_engine import MountedMountableNode
from pyrolyze.runtime import AppContextStore, DirectRenderContext, RenderContext, dirtyof, is_direct_mode
from pyrolyze_dearpygui.engine import DpgMountableEngine
from pyrolyze_dearpygui.generated_library import DearPyGuiUiLibrary
from pyrolyze_dearpygui.host import DpgRuntimeHost
from pyrolyze_dearpygui.live_host import LiveDpgHost


_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class NativeDearPyGuiHost:
    """Holds a live DearPyGui context, staging host, and mountable engine."""

    dpg_host: DpgRuntimeHost
    engine: DpgMountableEngine
    root_node: MountedMountableNode | None = None
    frame_callbacks: list[Callable[[], None]] = field(default_factory=list)
    closed: bool = False

    def run(self) -> None:
        """Run the DearPyGui frame loop until the viewport exits or the host closes.

        Before each frame it runs ``frame_callbacks``; a :class:`DpgRoot`
        registers its :meth:`DpgRoot.drain` there to apply updates posted from
        other threads. Closing the host inside the loop (a root closed from a
        handler, or retired by a native fault) ends the loop: no DearPyGui call
        is made after the context is destroyed.
        """

        import dearpygui.dearpygui as dpg

        while not self.closed and dpg.is_dearpygui_running():
            self.run_frame_callbacks()
            if self.closed:
                break
            dpg.render_dearpygui_frame()

    def run_frame_callbacks(self) -> None:
        """Run every registered frame callback once, on the render thread."""

        for callback in list(self.frame_callbacks):
            callback()

    def close(self) -> None:
        """Clear mount bookkeeping and destroy the DearPyGui context."""

        self.closed = True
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
    _render_thread_id: int = field(default_factory=threading.get_ident, init=False, repr=False)
    _pending: SimpleQueue[Callable[[], None]] = field(default_factory=SimpleQueue, init=False, repr=False)
    _mounting: bool = field(default=False, init=False, repr=False)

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
        """Run ``flush`` on the render thread.

        On the render thread (the thread that mounted the root) it runs at
        once. From any other thread it is queued and runs on the next
        :meth:`drain`, which the host's frame loop calls before each frame.
        While the root is being mounted it is queued too, and ``mount_root``
        drains it once the root is published, so an update requested during
        mount (by a mount effect, say) follows the normal update rules instead
        of failing the mount. A flush posted while another flush is running
        is queued as well, so flushes never nest: a chain of updates that
        keep failing runs one flush per drain step instead of growing the
        stack.
        """
        if self.closed:
            return
        if (
            self._mounting
            or self._flush_depth > 0
            or threading.get_ident() != self._render_thread_id
        ):
            self._pending.put(flush)
            return
        self._run_flush(flush)

    def drain(self) -> None:
        """Run the flushes queued from other threads, in posting order.

        Call it on the render thread; ``NativeDearPyGuiHost.run`` does so
        before each frame. A flush that raises is logged and the drain
        continues, so one failing update neither stops the frame loop nor
        holds back the updates queued after it.
        """
        while not self.closed:
            try:
                flush = self._pending.get_nowait()
            except Empty:
                return
            try:
                self._run_flush(flush)
            except Exception:
                _LOGGER.exception("DearPyGui flush %r raised; dropping it", flush)

    def _run_flush(self, flush: Callable[[], None]) -> None:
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
        if self.drain in self.host.frame_callbacks:
            self.host.frame_callbacks.remove(self.drain)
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
    """Mount ``component(*args)`` as a root in a DearPyGui host.

    Updates posted from other threads (store notifications, worker setters)
    are queued and applied on the render thread by :meth:`DpgRoot.drain`.
    ``host.run()`` calls it before every frame. An application that drives its
    own frame loop instead of ``host.run()`` must call
    ``host.run_frame_callbacks()`` once per frame; with
    ``dearpygui.start_dearpygui()`` queued updates are never applied.
    """
    meta = getattr(component, "_pyrolyze_meta", None)
    if not isinstance(meta, ComponentMetadata) or meta._func is None:
        raise RuntimeError(
            f"component {getattr(component, '__name__', repr(component))} "
            "was not compiled by PyRolyze"
        )
    # Resolve (and validate) the runtime mode before allocating a host.
    direct = is_direct_mode()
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
    if direct:
        def on_root_replaced(replaced: MountedMountableNode) -> None:
            target_host.root_node = replaced

        context = DirectRenderContext(
            engine=target_host.engine,
            app_context_store=store,
            on_root_replaced=on_root_replaced,
        )
        root = DpgRoot(host=target_host, context=context)
        context.set_flush_poster(root.post_flush)
        # A native fault retires the context; close the root with it.
        context.set_on_retired(root.close)
        target_host.frame_callbacks.append(root.drain)
        root._mounting = True
        try:
            target_host.root_node = context.mount(component, *args)
        except BaseException:
            root.close()
            raise
        finally:
            root._mounting = False
        root.drain()
        return root

    context_tx = RenderContext(app_context_store=store)
    root = DpgRoot(host=target_host, context=context_tx)
    context_tx.set_flush_poster(root.post_flush)
    target_host.frame_callbacks.append(root.drain)
    root._mounting = True
    try:
        # The root's arguments never change after mounting. Mark them clean so a
        # re-render skips children whose inputs come only from those arguments;
        # an empty dirty state would treat every argument as changed.
        root_dirty_state = dirtyof(**{name: False for name in meta.param_names})
        context_tx.mount(lambda: meta._func(context_tx, root_dirty_state, *args))
        root.reconcile()
    except BaseException:
        root.close()
        raise
    finally:
        root._mounting = False
    root.drain()
    return root


__all__ = [
    "DpgRoot",
    "NativeDearPyGuiHost",
    "create_host",
    "mount_root",
    "reconcile_window_content",
]
