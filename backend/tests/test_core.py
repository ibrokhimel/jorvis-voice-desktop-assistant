"""Unit tests for the parts of Jorvis that do not need the Gemini API."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from jorvis.confirm import ConfirmGate
from jorvis.errors import ToolError
from jorvis.paths import PathGuard
from jorvis.tasks import TaskManager
from jorvis.tools import ToolContext, load_all
from jorvis.tools import files as ft
from jorvis.tools.docs import read_document, save_markdown

load_all()


@pytest.fixture
def roots(tmp_path: Path) -> dict[str, Path]:
    r = {name: tmp_path / name for name in ("samples", "downloads", "documents", "desktop")}
    for p in r.values():
        p.mkdir()
    return r


@pytest.fixture
def events() -> list[dict]:
    return []


@pytest.fixture
def gate(events: list[dict]) -> ConfirmGate:
    async def emit(e: dict) -> None:
        events.append(e)

    return ConfirmGate(emit)


@pytest.fixture
def ctx(roots, gate) -> ToolContext:
    async def progress(_text: str) -> None:
        pass

    return ToolContext(task_id="t1", guard=PathGuard(roots), confirm=gate, progress=progress)


# ------------------------------------------------------------------ PathGuard
def test_alias_resolution(roots):
    g = PathGuard(roots)
    assert g.resolve("Downloads/a.pdf") == (roots["downloads"] / "a.pdf").resolve()
    assert g.resolve("sample files") == roots["samples"].resolve()
    assert g.resolve("notes.txt") == (roots["samples"] / "notes.txt").resolve()  # relative -> sandbox


@pytest.mark.parametrize("bad", ["C:/Windows/System32", "downloads/../../etc", "samples/../../secret.txt"])
def test_escape_blocked(roots, bad):
    with pytest.raises(ToolError) as e:
        PathGuard(roots).resolve(bad)
    assert e.value.code == "outside_allowed_folders"


def test_pretty(roots):
    g = PathGuard(roots)
    assert g.pretty(roots["downloads"] / "x.pdf") == "Downloads/x.pdf"
    assert g.pretty(roots["samples"]) == "Sample files"


# ------------------------------------------------------------------ file tools
async def test_find_most_recent_pdf(ctx, roots):
    import os
    import time

    d = roots["downloads"]
    for i, name in enumerate(["old.pdf", "new.pdf", "notes.txt"]):
        (d / name).write_text("x")
        os.utime(d / name, (time.time() - 100 + i * 10,) * 2)
    res = await ft.find_files(ctx, path="downloads", pattern="*.pdf")
    assert res["total"] == 2
    assert res["items"][0]["name"] == "new.pdf"


async def test_find_missing_folder_is_friendly(ctx):
    with pytest.raises(ToolError) as e:
        await ft.find_files(ctx, path="downloads/nope")
    assert e.value.code == "not_found"


def test_unique_path_never_overwrites(tmp_path):
    p = tmp_path / "report.md"
    p.write_text("a")
    assert ft.unique_path(p).name == "report (2).md"


async def test_save_markdown_never_overwrites(ctx, roots):
    r1 = await save_markdown(ctx, title="Summary", content="hello", open_after=False)
    r2 = await save_markdown(ctx, title="Summary", content="again", open_after=False)
    assert r1["saved"] == "Documents/Summary.md"
    assert r2["saved"] == "Documents/Summary (2).md" and r2["renamed_to_avoid_overwrite"]
    assert (roots["documents"] / "Summary.md").read_text(encoding="utf-8").startswith("# Summary\n\nhello")


async def test_read_document_txt(ctx, roots):
    (roots["samples"] / "a.txt").write_text("Line one\n\n\n\nLine two")
    res = await read_document(ctx, path="samples/a.txt")
    assert res["text"] == "Line one\n\nLine two"


async def test_read_unsupported(ctx, roots):
    (roots["samples"] / "a.xyz").write_text("x")
    with pytest.raises(ToolError) as e:
        await read_document(ctx, path="samples/a.xyz")
    assert e.value.code == "unsupported_type"


# ------------------------------------------------------------------ confirmation gate
async def test_organize_requires_confirmation_then_runs(ctx, roots, gate):
    s = roots["samples"]
    for n in ["a.pdf", "b.png", "c.csv"]:
        (s / n).write_text("x")
    res = await ft.organize_folder(ctx, path="samples", into="Sorted")
    assert res["status"] == "needs_confirmation"
    assert (s / "a.pdf").exists(), "nothing may move before the user agrees"

    cid = res["confirmation_id"]
    assert not gate.user_spoke_since(cid)  # the model cannot approve on its own
    gate.note_user_turn()
    assert gate.user_spoke_since(cid)

    out = await gate.resolve(cid, True, source="voice")
    assert out["approved"] and out["moved"] == 3
    assert (s / "Sorted" / "Documents" / "a.pdf").exists()
    assert (s / "Sorted" / "Images" / "b.png").exists()


async def test_declined_does_nothing(ctx, roots, gate):
    (roots["samples"] / "x.txt").write_text("x")
    res = await ft.delete_files(ctx, files=["samples/x.txt"])
    out = await gate.resolve(res["confirmation_id"], False, source="button")
    assert out["approved"] is False
    assert (roots["samples"] / "x.txt").exists()


async def test_single_move_needs_no_confirmation(ctx, roots):
    (roots["samples"] / "one.txt").write_text("x")
    res = await ft.move_files(ctx, files=["samples/one.txt"], destination="documents/Moved")
    assert res["moved"] == 1
    assert (roots["documents"] / "Moved" / "one.txt").exists()


async def test_cannot_delete_root(ctx):
    with pytest.raises(ToolError) as e:
        await ft.delete_files(ctx, files=["downloads"])
    assert e.value.code == "protected"


# ------------------------------------------------------------------ task manager
async def test_cancel_stops_bulk_move_midway(roots, gate, events):
    async def emit(e: dict) -> None:
        events.append(e)

    tm = TaskManager(emit, PathGuard(roots), gate, step_delay=0.05)
    s = roots["samples"]
    for i in range(10):
        (s / f"f{i}.txt").write_text("x")

    results: list[dict] = []

    async def done(r: dict) -> None:
        results.append(r)

    tm.start("organize_folder", {"path": "samples"}, "call1", done)
    await asyncio.sleep(0.05)
    cid = results[0]["confirmation_id"]
    gate.note_user_turn()
    tm.start("confirm_action", {"confirmation_id": cid, "approved": True}, "call2", done)
    await asyncio.sleep(0.18)  # a few files moved
    cancelled = tm.cancel("all")
    assert cancelled
    await asyncio.sleep(0.05)
    assert results[-1]["error_code"] == "cancelled"
    moved = len(list((s / "Documents").glob("*.txt")))
    assert 0 < moved < 10, f"expected a partial move, got {moved}"


async def test_unknown_tool_and_bad_args(roots, gate):
    async def emit(_e: dict) -> None:
        pass

    tm = TaskManager(emit, PathGuard(roots), gate)
    results: list[dict] = []

    async def done(r: dict) -> None:
        results.append(r)

    tm.start("nope", {}, "a", done)
    tm.start("find_files", {"wrong": 1}, "b", done)
    await asyncio.sleep(0.05)
    codes = sorted(r["error_code"] for r in results)
    assert codes == ["bad_args", "unknown_tool"]


# ------------------------------------------------------------------ voice stop fast path
@pytest.mark.parametrize("text,stop", [
    ("Stop! Cancel that.", True), ("Actually stop. Just tell me", True), ("never mind", True),
    ("Wait,", True), ("okay cancel it", True), ("Open the stop sign file", False), ("Summarize it", False),
])
def test_stop_words(text, stop):
    from jorvis.live import STOP_WORDS

    assert bool(STOP_WORDS.match(text)) is stop
