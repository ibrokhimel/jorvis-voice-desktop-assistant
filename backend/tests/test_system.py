import asyncio
import time
from datetime import datetime

import pytest

from jorvis.errors import ToolError
from jorvis.paths import PathGuard
from jorvis.timers import TimerService
from jorvis.tools import ToolContext
from jorvis.tools import system as S


class FakeGate:
    yolo = False

    def __init__(self):
        self.requests = []

    def request(self, *, task_id, question, details, action):
        self.requests.append((question, details))
        return {"ok": True, "status": "needs_confirmation"}


@pytest.fixture
def gate():
    return FakeGate()


@pytest.fixture
def ctx(tmp_path, gate):
    async def progress(_t: str) -> None:
        pass

    return ToolContext(task_id="t", guard=PathGuard({"home": tmp_path}), confirm=gate, progress=progress)


NOW = datetime(2026, 11, 25, 12, 0, 0)


@pytest.mark.parametrize("text,h,m,day", [
    ("14:35", 14, 35, 25), ("2:35 pm", 14, 35, 25), ("9 am", 9, 0, 26),
    ("11:00", 11, 0, 26), ("12 am", 0, 0, 26), ("12 pm", 12, 0, 26), ("12:30 pm", 12, 30, 25),
])
def test_parse_clock(text, h, m, day):
    d = S.parse_clock(text, NOW)
    assert (d.hour, d.minute, d.day) == (h, m, day)


@pytest.mark.parametrize("bad", ["", "soon", "25:00", "13 pm", "9:75", "0 am"])
def test_parse_clock_invalid(bad):
    with pytest.raises(ToolError):
        S.parse_clock(bad, NOW)


async def test_timer_fires_and_lists():
    svc = TimerService()
    fired = []

    async def on_due(t):
        fired.append(t)

    svc.on_due = on_due
    t = svc.add("tea", time.time() + 0.2, "timer")
    assert t["id"] == "t1"
    assert 0 < svc.list()[0]["remaining"] <= 0.2
    await asyncio.sleep(0.4)
    assert [f["label"] for f in fired] == ["tea"]
    assert svc.list() == []


async def test_timer_cancel():
    svc = TimerService()
    fired = []

    async def on_due(t):
        fired.append(t)

    svc.on_due = on_due
    svc.add("x", time.time() + 0.2, "timer")
    assert svc.cancel("X")["label"] == "x"
    assert svc.cancel("nope") is None
    await asyncio.sleep(0.4)
    assert fired == []


async def test_timer_tools(ctx):
    r = await S.set_timer(ctx, minutes=5, label="pasta")
    assert r["ok"] and r["due"].startswith("in 5 minutes")
    assert any(t["label"] == "pasta" for t in (await S.list_timers(ctx))["timers"])
    assert (await S.cancel_timer(ctx, "pasta"))["ok"]
    with pytest.raises(ToolError):
        await S.set_timer(ctx, seconds=0)
    with pytest.raises(ToolError):
        await S.set_timer(ctx, minutes=25 * 60)
    with pytest.raises(ToolError):
        await S.cancel_timer(ctx, "pasta")
    r = await S.set_reminder(ctx, "call mom", in_minutes=1)
    assert r["ok"]
    S.SERVICE.cancel(r["id"])


async def test_volume_roundtrip(ctx):
    try:
        orig = await asyncio.to_thread(S.read_volume)
    except Exception:
        pytest.skip("no audio endpoint")
    try:
        new = 30 if orig["percent"] != 30 else 40
        r = await S.set_volume(ctx, percent=new, mute=False)
        assert r["percent"] == new and r["muted"] is False
        r = await S.set_volume(ctx, change=-10)
        assert r["percent"] == new - 10
        assert (await S.get_volume(ctx))["percent"] == new - 10
    finally:
        await asyncio.to_thread(S.write_volume, orig["percent"], orig["muted"])
    assert await asyncio.to_thread(S.read_volume) == orig


async def test_volume_validation(ctx):
    for kw in ({}, {"percent": 150}, {"change": 200}):
        with pytest.raises(ToolError):
            await S.set_volume(ctx, **kw)


def test_media_vk_and_theme_value():
    assert S.media_vk("play_pause") == 0xB3 and S.media_vk("Next") == 0xB0
    with pytest.raises(ToolError):
        S.media_vk("rewind")
    assert S.theme_value("dark") == 0 and S.theme_value("light") == 1
    with pytest.raises(ToolError):
        S.theme_value("blue")


def test_parse_wlan():
    out = "    Name : Wi-Fi\n    SSID                   : Home\n    BSSID : aa:bb\n    Signal                 : 87%\n"
    assert S.parse_wlan(out) == {"connected": True, "ssid": "Home", "signal_percent": 87}
    assert S.parse_wlan("    State : disconnected\n") == {"connected": False}


async def test_system_status(ctx):
    r = await S.system_status(ctx)
    assert r["ok"]
    for k in ("battery", "wifi", "time", "cpu_percent", "ram_used_percent"):
        assert k in r


async def test_lock_screen_needs_confirmation(ctx, gate, monkeypatch):
    import ctypes

    def boom():
        raise AssertionError("must not lock")

    monkeypatch.setattr(ctypes.windll.user32, "LockWorkStation", boom, raising=False)
    r = await S.lock_screen(ctx)
    assert r["status"] == "needs_confirmation"
    assert gate.requests[0][0] == "Lock the computer now?"
