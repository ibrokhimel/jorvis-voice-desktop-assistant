"""Tests for window control and installed-app lookup (real Win32 for the notepad test)."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import time
import uuid

import pytest

from jorvis.errors import ToolError
from jorvis.paths import PathGuard
from jorvis.tools import ToolContext
from jorvis.tools import windows as w

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


class FakeGate:
    def __init__(self, yolo: bool = False):
        self.yolo = yolo
        self.calls: list[dict] = []

    def request(self, *, task_id, question, details, action):
        self.calls.append({"task_id": task_id, "question": question, "details": details, "action": action})
        return {"ok": True, "status": "needs_confirmation"}


def make_ctx(tmp_path, gate) -> ToolContext:
    async def noop(_t: str) -> None:
        pass

    return ToolContext(task_id="t", guard=PathGuard({"samples": tmp_path}), confirm=gate, progress=noop)


# ------------------------------------------------------------------ pure logic
def test_half_rect():
    work = (0, 0, 1920, 1040)
    assert w.half_rect(work, "left") == (0, 0, 960, 1040)
    assert w.half_rect(work, "right") == (960, 0, 1920, 1040)
    # second monitor with an offset and a taskbar at the top
    assert w.half_rect((1920, 40, 3840, 1080), "right") == (2880, 40, 3840, 1080)
    with pytest.raises(ValueError):
        w.half_rect(work, "top")


NAMES = ["Google Chrome", "Chrome Remote Desktop", "Notepad", "Notepad++", "Spotify", "Microsoft Word",
         "Visual Studio Code", "Calculator"]


def test_rank_exact_beats_prefix_beats_contains():
    assert w.rank_matches("notepad", NAMES)[0] == "Notepad"
    r = w.rank_matches("chrome", NAMES)
    assert r[0] == "Chrome Remote Desktop"  # startswith beats contains
    assert "Google Chrome" in r
    assert w.rank_matches("code", NAMES) == ["Visual Studio Code"]


def test_rank_fuzzy_and_miss():
    assert w.rank_matches("spotfy", NAMES)[0] == "Spotify"
    assert w.rank_matches("calculater", NAMES)[0] == "Calculator"
    assert w.rank_matches("zzzqqq", NAMES) == []
    assert w.rank_matches("", NAMES) == []


def test_closest_names():
    c = w.closest_names("microsft wrd", NAMES)
    assert len(c) <= 3 and "Microsoft Word" in c


async def test_launch_unknown_app_suggests(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "_index", [("Spotify", "lnk", "x"), ("Calculator", "store", "y")])
    with pytest.raises(ToolError) as ei:
        await w.launch_installed_app(make_ctx(tmp_path, FakeGate()), name="zzzqqq")
    assert ei.value.code == "not_found"


async def test_list_installed_apps(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "_index", [(n, "lnk", "x") for n in NAMES])
    res = await w.list_installed_apps(make_ctx(tmp_path, FakeGate()), query="notepad")
    assert res["apps"][0] == "Notepad" and "Notepad++" in res["apps"]


async def test_window_not_found(tmp_path):
    with pytest.raises(ToolError) as ei:
        await w.window_action(make_ctx(tmp_path, FakeGate()), title="no-such-window-" + uuid.uuid4().hex,
                              action="minimize")
    assert ei.value.code == "not_found"


# ------------------------------------------------------------------ real notepad
@pytest.fixture
def notepad(tmp_path):
    name = f"jorvistest{uuid.uuid4().hex[:8]}.txt"
    f = tmp_path / name
    f.write_text("hi")
    proc = subprocess.Popen(["notepad.exe", str(f)])
    hwnd = pid = None
    try:
        deadline = time.time() + 15
        while time.time() < deadline and hwnd is None:
            found = w._find_windows(name)
            if found:
                hwnd = found[0][0]
            else:
                time.sleep(0.3)
        assert hwnd, "notepad window did not appear"
        import win32process

        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        yield name, hwnd
    finally:
        import psutil

        for p in {proc.pid, pid} - {None}:
            try:
                psutil.Process(p).kill()
            except Exception:
                pass


async def test_notepad_window_actions(tmp_path, notepad):
    import win32api
    import win32con
    import win32gui

    name, hwnd = notepad
    ctx = make_ctx(tmp_path, FakeGate())

    res = await w.window_action(ctx, title=name, action="minimize")
    assert res["ok"] and win32gui.IsIconic(hwnd)
    res = await w.window_action(ctx, title=name, action="restore")
    assert res["ok"] and not win32gui.IsIconic(hwnd)

    for side in ("left", "right"):
        res = await w.window_action(ctx, title=name, action=f"snap_{side}")
        assert res["ok"]
        await asyncio.sleep(0.3)
        mon = win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST)
        want = w.half_rect(tuple(win32api.GetMonitorInfo(mon)["Work"]), side)
        got = win32gui.GetWindowRect(hwnd)
        assert all(abs(a - b) <= 16 for a, b in zip(got, want)), (got, want)


async def test_close_window_needs_confirmation_and_does_not_close(tmp_path, notepad):
    import win32gui

    name, hwnd = notepad
    gate = FakeGate()
    res = await w.close_window(make_ctx(tmp_path, gate), title=name)
    assert res["status"] == "needs_confirmation"
    assert len(gate.calls) == 1 and "Close" in gate.calls[0]["question"]
    await asyncio.sleep(0.5)
    assert win32gui.IsWindow(hwnd) and win32gui.IsWindowVisible(hwnd)
