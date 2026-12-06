"""Generator checks for ``pyrolyze_tools.dearpygui_emit_library`` that need no API dump."""

from __future__ import annotations

from typing import Any

from frozendict import frozendict

from pyrolyze.backends.model import (
    ChildPolicy,
    TypeRef,
    UiLifecycleSpec,
    UiParamSpec,
    UiWidgetSpec,
)
from pyrolyze_dearpygui.discovery import (
    DpgCanonicalMountable,
    DpgDumpFunctionRecord,
    DpgDumpParameter,
)

from pyrolyze_tools.dearpygui_emit_library import build_widget_spec, render_generated_library_py


def _button_mountable() -> DpgCanonicalMountable:
    label = DpgDumpParameter(
        name="label",
        kind="KEYWORD_ONLY",
        annotation="str",
        default_repr="None",
    )
    record = DpgDumpFunctionRecord(
        name="add_button",
        module="dearpygui.dearpygui",
        signature="(*, label: str = None)",
        signature_error=None,
        doc_summary="Adds a button.",
        classification="mountable_factory",
        reason="test fixture",
        alias_of=None,
        returns_item_handle=True,
        parameters=(label,),
        parameter_names=("label",),
        event_params=(),
        source_params=(),
        has_tag_param=False,
        has_parent_param=False,
        has_before_param=False,
        has_source_param=False,
        parent_default_repr=None,
        before_default_repr=None,
        source_default_repr=None,
    )
    return DpgCanonicalMountable(
        factory_name="add_button",
        kind_name="Button",
        record=record,
        context_alias_names=(),
    )


def test_build_widget_spec_accepts_lifecycle_handlers() -> None:
    spec = build_widget_spec(_button_mountable(), ui_kind="DpgButton")

    assert spec.lifecycle == UiLifecycleSpec()


def test_rendered_library_keeps_lifecycle_spec() -> None:
    spec = UiWidgetSpec(
        kind="DpgTestItem",
        mounted_type_name="pyrolyze_dearpygui.generated_library.M_add_test_item",
        constructor_params=frozendict(
            {"label": UiParamSpec(name="label", annotation=TypeRef("str"), default_repr="None")}
        ),
        props=frozendict(),
        methods=frozendict(),
        child_policy=ChildPolicy.NONE,
        lifecycle=UiLifecycleSpec(),
    )

    source = render_generated_library_py({"DpgTestItem": spec})
    namespace: dict[str, Any] = {}
    exec(compile(source, "<generated_library>", "exec"), namespace)

    rendered = namespace["DearPyGuiUiLibrary"].WIDGET_SPECS["DpgTestItem"]
    assert rendered.lifecycle == UiLifecycleSpec()


def test_rendered_library_omits_lifecycle_when_spec_has_none() -> None:
    spec = UiWidgetSpec(
        kind="DpgTestItem",
        mounted_type_name="pyrolyze_dearpygui.generated_library.M_add_test_item",
        constructor_params=frozendict(),
        props=frozendict(),
        methods=frozendict(),
        child_policy=ChildPolicy.NONE,
    )

    source = render_generated_library_py({"DpgTestItem": spec})
    namespace: dict[str, Any] = {}
    exec(compile(source, "<generated_library>", "exec"), namespace)

    assert namespace["DearPyGuiUiLibrary"].WIDGET_SPECS["DpgTestItem"].lifecycle is None
