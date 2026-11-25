from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

from jorvis.errors import ToolError
from jorvis.paths import PathGuard
from jorvis.tools import ToolContext
from jorvis.tools import input as inp

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


class FakeGate:
    def __init__(self, yolo: bool = False):
        self.yolo = yolo
        self.requests: list[dict] = []

    def request(self, *, task_id, question, details, action):
        self.requests.append({"question": question, "details": details})
        return {"ok": True, "status": "needs_confirmation"}


def make_ctx(tmp_path: Path, gate: FakeGate | None = None) -> ToolContext:
    async def noop(_t: str) -> None:
        pass

    roots = {n: tmp_path / n for n in ("samples", "downloads", "documents", "desktop")}
    for p in roots.values():
        p.mkdir(exist_ok=True)
    return ToolContext(task_id="t", guard=PathGuard(roots), confirm=gate or FakeGate(), progress=noop)


# ------------------------------------------------------------------ parser / classifier

def test_parse_valid():
    assert inp.parse_keys("ctrl+s") == [0x11, 0x53]
    assert inp.parse_keys("Ctrl+Shift+T") == [0x11, 0x10, 0x54]
    assert inp.parse_keys("alt+tab") == [0x12, 0x09]
    assert inp.parse_keys("win+d") == [0x5B, 0x44]
    assert inp.parse_keys("f5") == [0x74]
    assert inp.parse_keys("f24") == [0x87]
    assert inp.parse_keys("enter") == [0x0D]
    assert inp.parse_keys("esc") == [0x1B]
    assert inp.parse_keys("ctrl+1") == [0x11, 0x31]
    assert inp.parse_keys("pagedown") == [0x22]
    assert inp.parse_keys("alt+left") == [0x12, 0x25]


@pytest.mark.parametrize("bad", ["", "ctrl+", "ctrl+banana", "f25", "a+b", "ctrl+é"])
def test_parse_unknown(bad):
    with pytest.raises(ToolError) as e:
        inp.parse_keys(bad)
    assert e.value.code == "bad_keys"


def test_classify():
    for k in ("alt+f4", "ctrl+w", "ctrl+shift+w", "win+l", "Alt + F4"):
        assert inp.classify_keys(k)[0] == "confirm", k
    assert inp.classify_keys("ctrl+alt+delete")[0] == "refuse"
    assert inp.classify_keys("ctrl+alt+del")[0] == "refuse"
    for k in ("ctrl+s", "alt+tab", "ctrl+shift+t", "f5"):
        assert inp.classify_keys(k)[0] == "ok", k


def test_text_events_unicode_and_newline():
    ev = inp._text_events("a✓\n")
    assert len(ev) == 6
    assert ev[0].u.ki.dwFlags == inp.KEYEVENTF_UNICODE and ev[0].u.ki.wScan == ord("a")
    assert ev[4].u.ki.wVk == inp.VK_RETURN
    assert len(inp._text_events("😀")) == 4  # surrogate pair = 2 units


# ------------------------------------------------------------------ tools

async def test_press_keys_risky_needs_confirmation(tmp_path, monkeypatch):
    sent: list = []
    monkeypatch.setattr(inp, "_send", lambda ev: sent.append(ev))
    gate = FakeGate()
    res = await inp.press_keys(make_ctx(tmp_path, gate), keys="alt+f4")
    assert res["status"] == "needs_confirmation"
    assert len(gate.requests) == 1
    assert sent == []


async def test_press_keys_ctrl_alt_delete_refused(tmp_path):
    with pytest.raises(ToolError) as e:
        await inp.press_keys(make_ctx(tmp_path), keys="ctrl+alt+delete")
    assert e.value.code == "not_allowed"


async def test_press_keys_bad(tmp_path):
    with pytest.raises(ToolError) as e:
        await inp.press_keys(make_ctx(tmp_path), keys="ctrl+nope")
    assert e.value.code == "bad_keys"


async def test_type_text_limits(tmp_path):
    ctx = make_ctx(tmp_path)
    with pytest.raises(ToolError):
        await inp.type_text(ctx, text="x" * 5001)
    with pytest.raises(ToolError):
        await inp.type_text(ctx, text="")


async def test_clipboard_roundtrip(tmp_path):
    ctx = make_ctx(tmp_path)
    orig = await inp.read_clipboard(ctx)
    try:
        assert (await inp.write_clipboard(ctx, text="jorvis-test-✓"))["ok"]
        got = await inp.read_clipboard(ctx)
        assert got["text"] == "jorvis-test-✓"
    finally:
        if orig.get("text"):
            await inp.write_clipboard(ctx, text=orig["text"])


def _notepad_running() -> bool:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq notepad.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return "notepad.exe" in out.lower()


def _notepad_text(hwnd: int) -> str:
    import uiautomation as auto

    root = auto.ControlFromHandle(hwnd)
    for ctype in (auto.DocumentControl, auto.EditControl):
        ctl = ctype(searchFromControl=root, searchDepth=12)
        if ctl.Exists(2, 0.2):
            try:
                return ctl.GetValuePattern().Value
            except Exception:
                try:
                    return ctl.GetTextPattern().DocumentRange.GetText(-1)
                except Exception:
                    pass
    return ""


async def test_real_typing_in_notepad(tmp_path):
    import win32gui
    import win32process

    if _notepad_running():
        pytest.skip("notepad.exe already running; not touching it")
    proc = subprocess.Popen(["notepad.exe"])
    hwnd = 0
    try:
        deadline = time.time() + 15
        while time.time() < deadline and not hwnd:
            for h, t, prog in inp._visible_windows():
                if "notepad" in t.lower():
                    hwnd = h
                    break
            time.sleep(0.3)
        if not hwnd:
            pytest.skip("notepad window never appeared")
        time.sleep(1.0)
        res = await inp.type_text(make_ctx(tmp_path), text="Hello Jorvis ✓\nline 2", window="Notepad")
        assert res["ok"] and "notepad" in res["window"].lower()
        time.sleep(0.5)
        text = _notepad_text(hwnd)
        assert "Hello Jorvis ✓" in text
        assert "line 2" in text
    finally:
        pids = {proc.pid}
        if hwnd:
            try:
                pids.add(win32process.GetWindowThreadProcessId(hwnd)[1])
            except Exception:
                pass
        for pid in pids:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)
