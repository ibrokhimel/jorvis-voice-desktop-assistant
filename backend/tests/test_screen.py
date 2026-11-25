"""Screen tools: screenshot capture in memory and window text via UI Automation."""

from __future__ import annotations

import io
import subprocess
import time
import uuid

import psutil
import pytest
from PIL import Image

from jorvis.paths import PathGuard
from jorvis.tools import ToolContext
from jorvis.tools import screen


async def _noop(_t: str) -> None:
    return None


def _ctx(tmp_path, tid="t-screen") -> ToolContext:
    return ToolContext(task_id=tid, guard=PathGuard({"samples": tmp_path}), confirm=None, progress=_noop)


def test_capture_whole_screen_is_downscaled_jpeg():
    jpeg, label, size = screen._capture("screen")
    img = Image.open(io.BytesIO(jpeg))
    assert img.format == "JPEG"
    assert max(img.size) <= screen.MAX_SIDE
    assert label == "the whole screen" and size == img.size


async def test_look_at_screen_parks_image_for_the_session(tmp_path):
    res = await screen.look_at_screen(_ctx(tmp_path, "t-look"), target="screen", question="what is open?")
    assert res["ok"] and "attached" in res["image"]
    img = screen.take_image("t-look")
    assert img and img[:2] == b"\xff\xd8"  # JPEG magic
    assert screen.take_image("t-look") is None  # handed over exactly once


async def test_read_window_text_reads_notepad(tmp_path):
    marker = f"jorvis-screen-{uuid.uuid4().hex[:6]}"
    f = tmp_path / f"{marker}.txt"
    f.write_text(f"Error 42: {marker} could not be saved.", encoding="utf-8")
    before = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "notepad.exe"}
    subprocess.Popen(["notepad.exe", str(f)])
    try:
        res = None
        for _ in range(40):
            time.sleep(0.25)
            try:
                res = await screen.read_window_text(_ctx(tmp_path), title=marker)
                if marker in res["text"] and "Error 42" in res["text"]:
                    break
            except Exception:  # noqa: BLE001 - window not there yet
                res = None
        if res is None:
            pytest.skip("Notepad window did not appear")
        assert "Error 42" in res["text"]
    finally:
        for p in psutil.process_iter(["name"]):
            if (p.info["name"] or "").lower() == "notepad.exe" and p.pid not in before:
                p.kill()
