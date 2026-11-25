"""FreeCAD tool tests that need no FreeCAD (error paths + registration)."""

import pytest

from jorvis.errors import ToolError
from jorvis.tools import REGISTRY, load_all
from jorvis.tools import freecad as fc


def test_tools_registered():
    load_all()
    for name in ("freecad_status", "freecad_list_objects", "freecad_call"):
        assert name in REGISTRY
    assert "create_plate" in REGISTRY["freecad_call"].description


async def test_not_running_fails_fast(monkeypatch):
    async def down():
        return False
    monkeypatch.setattr(fc, "_bridge_reachable", down)
    with pytest.raises(ToolError) as e:
        await fc.freecad_status(None)
    assert e.value.code == "freecad_not_running"
    assert "open FreeCAD" in e.value.suggestion


async def test_missing_server_folder(monkeypatch, tmp_path):
    async def up():
        return True
    monkeypatch.setattr(fc, "_bridge_reachable", up)
    monkeypatch.setattr(fc, "SERVER_DIR", tmp_path / "nope")
    monkeypatch.setattr(fc, "_client", fc._Client())
    with pytest.raises(ToolError) as e:
        await fc.freecad_list_objects(None)
    assert e.value.code == "freecad_mcp_unavailable"


async def test_unknown_tool_rejected():
    with pytest.raises(ToolError) as e:
        await fc.freecad_call(None, tool="rm_rf")
    assert e.value.code == "freecad_unknown_tool"
