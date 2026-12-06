"""Make this repository's ``pyrolyze_tools`` modules importable from any working directory.

Core ``pyrolyze`` ships its own ``pyrolyze_tools`` package. When the suite runs from the core
checkout, that package wins the import and this repository's DearPyGui tools are not found. The
DearPyGui modules use distinct file names, so this repository's directory is added to the package
search path instead of replacing core's.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_REPO_TOOLS: Path = _REPO_ROOT / "pyrolyze_tools"


def _expose_repo_tools() -> None:
    try:
        import pyrolyze_tools
    except ModuleNotFoundError:
        sys.path.insert(0, str(_REPO_ROOT))
        return
    search_path: list[str] = list(pyrolyze_tools.__path__)
    if str(_REPO_TOOLS) not in search_path:
        pyrolyze_tools.__path__.append(str(_REPO_TOOLS))


_expose_repo_tools()
