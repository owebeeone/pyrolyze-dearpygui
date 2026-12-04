# Pyrolyze dearpygui backend

Install the `pyrolyze-dearpygui` distribution with a compatible Pyrolyze core. Use `get_unified_native_library(backend="dpg")` or import the native catalog from `pyrolyze_dearpygui.generated_library`.

The examples directory contains native applications demonstrating the backend.

The unpublished candidate is pinned to core `0.0.0+backends.split`. Run the
backend tests from this repository with its candidate wheel, matching core,
and pytest installed.

```sh
python -m pytest -q
```

The offline generator entry point is
`python -m pyrolyze_tools.generate_dearpygui_library --help`. Generated definitions live
under `src/pyrolyze_dearpygui`.
