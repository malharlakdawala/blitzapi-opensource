"""Every Python module in the backend must be importable.

This exists because pytest only collects `tests/`, so a module elsewhere in the
tree can keep importing something that has been deleted and no test will ever
notice. That is exactly what happened during the agency-logic strip: after
`app/icp.py` and `app/llm.py` were removed, `scripts/smoke.py` still imported
them and would have raised ModuleNotFoundError on execution, while the suite
stayed green.

Importing a module is a weak assertion, but it is the assertion that catches
this whole class of bug: dead imports, renamed modules, config fields removed
from under a caller, and packages missing an __init__.py.
"""
from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]

# Directories scanned for importable modules, relative to backend/.
SCANNED_DIRS = ("app", "scripts")

# Substring matches against the path relative to backend/. Keep this list short
# and justify every entry — each one is a file nothing is checking.
SKIP: tuple[str, ...] = (
    "__pycache__",
    ".venv",
)


def _module_paths() -> list[Path]:
    found: list[Path] = []
    for d in SCANNED_DIRS:
        root = BACKEND / d
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.py")):
            rel = path.relative_to(BACKEND).as_posix()
            if any(s in rel for s in SKIP):
                continue
            found.append(path)
    return found


MODULE_PATHS = _module_paths()


def test_scan_found_modules():
    """Guard against the scan silently matching nothing and vacuously passing."""
    assert len(MODULE_PATHS) > 5, (
        f"expected to find backend modules under {SCANNED_DIRS}, "
        f"found {len(MODULE_PATHS)} — has the layout changed?"
    )


@pytest.mark.parametrize(
    "path", MODULE_PATHS, ids=[p.relative_to(BACKEND).as_posix() for p in MODULE_PATHS]
)
def test_module_imports(path: Path):
    rel = path.relative_to(BACKEND)

    if rel.parts[0] == "app":
        # Import as a package member so relative imports resolve.
        parts = list(rel.with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        importlib.import_module(".".join(parts))
        return

    # Standalone scripts: load by file path. These usually have side effects at
    # import time guarded behind __main__, which is why loading is safe.
    spec = importlib.util.spec_from_file_location(f"_smoke_{path.stem}", path)
    assert spec is not None and spec.loader is not None, f"cannot build a spec for {rel}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
