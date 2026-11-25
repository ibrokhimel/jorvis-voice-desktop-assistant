"""Back end of the pull-down panel: typed turns, new session, timer list changes, file cards."""

from __future__ import annotations

import asyncio
import time

from jorvis.config import Settings
from jorvis.confirm import ConfirmGate
from jorvis.live import LiveSession
from jorvis.paths import PathGuard
from jorvis.tasks import TaskManager
from jorvis.timers import TimerService


class FakeSession:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send_client_content(self, turns, turn_complete) -> None:  # noqa: ANN001
        self.sent.append(turns.parts[0].text)
        assert turn_complete is True


def _live(tmp_path):
    events: list[dict] = []

    async def emit(e: dict) -> None:
        events.append(e)

    async def emit_audio(_b: bytes) -> None:
        return None

    cfg = Settings()
    guard = PathGuard({"samples": tmp_path})
    confirm = ConfirmGate(emit)
    tasks = TaskManager(emit, guard, confirm, step_delay=0)
    live = LiveSession(cfg, guard, tasks, confirm, emit, emit_audio)
    return live, events


async def test_typed_turn_goes_to_gemini_and_is_echoed(tmp_path):
    live, events = _live(tmp_path)
    live.session = FakeSession()
    await live.send_text("  what is two plus two?  ")
    assert live.session.sent == ["what is two plus two?"]
    kinds = [(e["type"], e.get("state") or e.get("who")) for e in events]
    assert ("state", "thinking") in kinds and ("caption", "user") in kinds
    assert live.turn == 1
    live._watchdog.cancel()


async def test_typed_turn_can_show_different_text_than_it_sends(tmp_path):
    live, events = _live(tmp_path)
    live.session = FakeSession()
    await live.send_text('[The user attached the file "C:/x/report.pdf"] Tell me about it.', "report.pdf")
    caption = next(e for e in events if e["type"] == "caption")
    assert caption["delta"] == "report.pdf"
    assert "C:/x/report.pdf" in live.session.sent[0]
    live._watchdog.cancel()


async def test_empty_or_offline_typed_turn(tmp_path):
    live, events = _live(tmp_path)
    await live.send_text("   ")
    assert events == []
    await live.send_text("hello")  # no session yet
    assert events[-1]["type"] == "error"


async def test_new_session_drops_the_resume_handle(tmp_path):
    live, _ = _live(tmp_path)
    live.resume_handle = "old"
    live.new_session()
    assert live.resume_handle is None and live._reconnect.is_set()


async def test_timer_service_reports_changes():
    svc = TimerService()
    changes: list[int] = []

    async def changed() -> None:
        changes.append(len(svc.list()))

    svc.on_change = changed
    t = svc.add("tea", time.time() + 60)
    await asyncio.sleep(0.05)
    svc.cancel(t["id"])
    await asyncio.sleep(0.05)
    assert changes == [1, 0]


async def test_file_card_after_save(tmp_path):
    events: list[dict] = []

    async def emit(e: dict) -> None:
        events.append(e)

    async def on_done(_r: dict) -> None:
        return None

    import jorvis.tools  # noqa: F401  (registers the tools)
    from jorvis.tools import REGISTRY, tool

    @tool("fake_save_for_test", "x", {}, [], title="Fake save")
    async def fake_save(ctx) -> dict:  # noqa: ANN001
        return {"ok": True, "saved": "samples/reports/summary.md"}

    try:
        tasks = TaskManager(emit, PathGuard({"samples": tmp_path}), ConfirmGate(emit), step_delay=0)
        tasks.start("fake_save_for_test", {}, "call1", on_done)
        await asyncio.sleep(0.2)
    finally:
        REGISTRY.pop("fake_save_for_test", None)
    card = [e for e in events if e["type"] == "file"]
    assert card and card[0]["name"] == "summary.md" and card[0]["action"] == "Saved"
