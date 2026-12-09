"""Shared test helpers for importing scripts and optionally stubbing geo dependencies."""

from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
CONFIG_PATH = REPO_ROOT / "config" / "regions.json"
STYLES_DIR = REPO_ROOT / "styles"


def ensure_scripts_on_path() -> None:
    scripts_str = str(SCRIPTS_DIR)
    if scripts_str not in sys.path:
        sys.path.insert(0, scripts_str)


def has_real_geo_deps() -> bool:
    try:
        import pyproj
        import shapely
        return not (getattr(pyproj, "_is_test_stub", False) or getattr(shapely, "_is_test_stub", False))
    except ImportError:
        return False


def import_with_geo_stubs(module_name: str):
    """Import a script module, installing minimal pyproj/shapely stubs if absent."""
    ensure_scripts_on_path()
    if has_real_geo_deps():
        return importlib.import_module(module_name)

    installed_stubs: dict[str, types.ModuleType] = {}

    if "pyproj" not in sys.modules:
        pyproj_mod = types.ModuleType("pyproj")
        pyproj_mod._is_test_stub = True
        pyproj_mod.CRS = type("CRS", (), {"from_proj4": staticmethod(lambda s: s)})
        pyproj_mod.Transformer = type(
            "Transformer",
            (),
            {"from_crs": staticmethod(lambda *a, **kw: types.SimpleNamespace(transform=lambda x, y: (x, y)))},
        )
        installed_stubs["pyproj"] = pyproj_mod

    if "shapely" not in sys.modules:
        shapely_mod = types.ModuleType("shapely")
        shapely_mod._is_test_stub = True
        geom_mod = types.ModuleType("shapely.geometry")
        ops_mod = types.ModuleType("shapely.ops")

        class _StubGeom:
            def __init__(self, *args, **kwargs):
                self.args = args
                self.kwargs = kwargs

        geom_mod.Polygon = _StubGeom
        geom_mod.MultiPolygon = _StubGeom
        ops_mod.transform = lambda fn, geom: geom
        ops_mod.unary_union = lambda geoms: geoms[0] if geoms else _StubGeom()
        shapely_mod.geometry = geom_mod
        shapely_mod.ops = ops_mod

        installed_stubs["shapely"] = shapely_mod
        installed_stubs["shapely.geometry"] = geom_mod
        installed_stubs["shapely.ops"] = ops_mod

    sys.modules.update(installed_stubs)
    if module_name in sys.modules:
        return importlib.reload(sys.modules[module_name])
    return importlib.import_module(module_name)
