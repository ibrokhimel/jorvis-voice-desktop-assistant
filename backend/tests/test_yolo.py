"""YOLO mode: sensitive actions run without the confirmation card, everything else unchanged."""

from __future__ import annotations

from jorvis.confirm import ConfirmGate
from jorvis.paths import PathGuard
from jorvis.tools import ToolContext


async def _noop(_t: str) -> None:
    return None


def _ctx(tmp_path, gate: ConfirmGate) -> ToolContext:
    return ToolContext(task_id="t", guard=PathGuard({"samples": tmp_path}), confirm=gate, progress=_noop)


async def test_confirmation_parks_action_when_yolo_off(tmp_path):
    events: list[dict] = []

    async def emit(e: dict) -> None:
        events.append(e)

    gate = ConfirmGate(emit)
    ran = []

    async def action() -> dict:
        ran.append(1)
        return {"ok": True}

    res = await _ctx(tmp_path, gate).ask_confirmation("Do it?", ["x"], action)
    assert res["status"] == "needs_confirmation" and not ran
    assert gate.pending_ids


async def test_yolo_runs_action_immediately(tmp_path):
    async def emit(_e: dict) -> None:
        return None

    gate = ConfirmGate(emit)
    gate.yolo = True
    ran = []

    async def action() -> dict:
        ran.append(1)
        return {"ok": True, "deleted": 2}

    res = await _ctx(tmp_path, gate).ask_confirmation("Delete 2 files?", ["a", "b"], action)
    assert ran == [1]
    assert res["ok"] and res["deleted"] == 2 and "auto_approved" in res
    assert not gate.pending_ids


async def test_yolo_delete_goes_to_recycle_bin_without_card(tmp_path):
    from jorvis.tools import files

    async def emit(_e: dict) -> None:
        return None

    gate = ConfirmGate(emit)
    gate.yolo = True
    f = tmp_path / "old-draft.txt"
    f.write_text("x", encoding="utf-8")
    res = await files.delete_files(_ctx(tmp_path, gate), files=[str(f)])
    assert res["ok"] and not f.exists()
