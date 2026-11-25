"""Local WebSocket bridge between the Electron island and the Gemini Live session.

Binary frames: mic PCM16 16 kHz (UI -> backend), speech PCM16 24 kHz (backend -> UI).
Text frames: JSON events (see docs/PLAN.md section 8).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path

import websockets
from websockets.asyncio.server import ServerConnection, serve

from .config import Settings, settings
from .confirm import ConfirmGate
from .live import LiveSession
from .paths import PathGuard
from .tasks import TaskManager
from .tools import load_all

log = logging.getLogger("jorvis.server")


class EventLog:
    """JSONL log of every UI event (audio excluded) — used as test evidence."""

    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / f"session-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
        self._fh = self.path.open("a", encoding="utf-8")

    def write(self, direction: str, event: dict) -> None:
        self._fh.write(json.dumps({"t": round(time.time(), 3), "dir": direction, **event}) + "\n")
        self._fh.flush()


def foreground_app() -> str:
    """Process name of the window in front (e.g. 'chrome'), for the panel's suggestion. '' when unknown."""
    try:
        import psutil
        import win32gui
        import win32process

        _, pid = win32process.GetWindowThreadProcessId(win32gui.GetForegroundWindow())
        return psutil.Process(pid).name().lower().removesuffix(".exe")
    except Exception:  # noqa: BLE001
        return ""


_prev_foreground = 0


def remember_foreground() -> None:
    """The window that has the keyboard now, so the panel can hand it back when it closes."""
    global _prev_foreground
    try:
        import win32gui

        _prev_foreground = win32gui.GetForegroundWindow()
        log.info("panel opened over window %s %r", _prev_foreground, win32gui.GetWindowText(_prev_foreground)[:40])
    except Exception:  # noqa: BLE001
        _prev_foreground = 0


def restore_foreground() -> None:
    global _prev_foreground
    h, _prev_foreground = _prev_foreground, 0
    if not h:
        return
    try:
        import win32api
        import win32con
        import win32gui

        if win32gui.IsWindow(h):
            # a tap on Alt lets this process move the foreground (otherwise Windows only flashes the taskbar button)
            win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
            win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32gui.SetForegroundWindow(h)
            now = win32gui.GetForegroundWindow()
            log.info("panel closed: keyboard handed back to %s (%s)", h, "ok" if now == h else f"foreground is now {now}")
    except Exception:  # noqa: BLE001
        log.warning("could not restore the previous foreground window", exc_info=True)


class JorvisServer:
    def __init__(self, cfg: Settings):
        self.cfg = cfg
        self.client: ServerConnection | None = None
        self.driver: ServerConnection | None = None
        self.events = EventLog(cfg.log_dir)
        load_all()
        self.guard = PathGuard(cfg.roots)
        self.confirm = ConfirmGate(self.emit)
        self.tasks = TaskManager(self.emit, self.guard, self.confirm, step_delay=cfg.step_delay)
        self.live = LiveSession(cfg, self.guard, self.tasks, self.confirm, self.emit, self.emit_audio)
        self.last_connection: dict = {"type": "connection", "status": "connecting"}

    # --- outbound ---------------------------------------------------------
    async def emit(self, event: dict) -> None:
        if event.get("type") == "connection":
            self.last_connection = event
        self.events.write("out", event)
        for ws in (self.client, self.driver):
            if ws:
                try:
                    await ws.send(json.dumps(event))
                except websockets.ConnectionClosed:
                    pass

    async def emit_audio(self, pcm: bytes) -> None:
        for ws in (self.client, self.driver):  # the dev driver records it for the demo soundtrack
            if ws:
                try:
                    await ws.send(pcm)
                except websockets.ConnectionClosed:
                    pass

    # --- inbound ----------------------------------------------------------
    async def handler(self, ws: ServerConnection) -> None:
        if ws.request is not None and ws.request.path == "/driver":
            await self.driver_handler(ws)
            return
        if self.client:
            await self.client.close(code=4000, reason="replaced by a new window")
        self.client = ws
        log.info("island connected")
        await ws.send(json.dumps({"type": "hello", "voice": self.cfg.voice, "model": self.cfg.model,
                                  "roots": {k: str(v) for k, v in self.guard.roots.items()}}))
        await ws.send(json.dumps(self.last_connection))
        await self._timers_changed()
        try:
            async for frame in ws:
                if isinstance(frame, bytes):
                    await self.live.audio(frame)
                else:
                    await self.on_message(json.loads(frame))
        except websockets.ConnectionClosed:
            pass
        finally:
            if self.client is ws:
                self.client = None
                await self.live.ptt_up()

    async def driver_handler(self, ws: ServerConnection) -> None:
        """Dev-only: a scripted client (scripts/e2e_voice.py --driver) speaks into the session while the
        island stays connected and shows everything. Used to record the automated demo video.
        Disabled unless JORVIS_DEV_DRIVER=1, and only reachable on 127.0.0.1."""
        if os.getenv("JORVIS_DEV_DRIVER") != "1":
            await ws.close(code=4003, reason="driver disabled")
            return
        self.driver = ws
        log.info("dev driver connected")
        await ws.send(json.dumps(self.last_connection))
        try:
            async for frame in ws:
                if isinstance(frame, bytes):
                    await self.live.audio(frame)
                else:
                    await self.on_message(json.loads(frame))
        except websockets.ConnectionClosed:
            pass
        finally:
            if self.driver is ws:
                self.driver = None

    async def on_message(self, msg: dict) -> None:
        kind = msg.get("type")
        self.events.write("in", msg)
        if kind == "ptt_down":
            await self.live.ptt_down()
        elif kind == "ptt_up":
            await self.live.ptt_up()
        elif kind == "cancel":
            cancelled = self.tasks.cancel(msg.get("task_id") or "all")
            if cancelled:
                await self.live.notify("[System note: the user pressed Stop on screen. "
                                       "All running actions were cancelled. Acknowledge in two words.]")
        elif kind == "confirm":
            await self.on_confirm_button(msg["id"], bool(msg.get("approved")))
        elif kind == "yolo":
            on = bool(msg.get("on"))
            if on != self.confirm.yolo:
                log.info("YOLO mode %s", "on" if on else "off")
            self.confirm.yolo = on
        elif kind == "text":
            await self.live.send_text(str(msg.get("text", "")), msg.get("display") or None)
        elif kind == "new_session":
            log.info("new session requested")
            self.live.new_session()
            await self.emit({"type": "session_reset"})
        elif kind == "cancel_timer":
            from .timers import SERVICE

            SERVICE.cancel(str(msg.get("id", "")))
        elif kind == "open_file":
            await self.open_file(str(msg.get("path", "")))
        elif kind == "focus_remember":
            await asyncio.get_running_loop().run_in_executor(None, remember_foreground)
        elif kind == "focus_restore":
            await asyncio.get_running_loop().run_in_executor(None, restore_foreground)
        elif kind == "context":
            await self.emit({"type": "context", "app": await asyncio.get_running_loop().run_in_executor(None, foreground_app)})
        elif kind == "ping":
            await self.emit({"type": "pong"})

    async def open_file(self, raw: str) -> None:
        """Open a file shown in the panel's activity cards (only inside the allowed folders)."""
        try:
            path = self.guard.resolve(raw)
        except Exception:  # noqa: BLE001 - not allowed or not found
            await self.emit({"type": "error", "message": "I can't open that file."})
            return
        if path.exists():
            os.startfile(path)  # noqa: S606 - the user's own file, chosen from the panel

    async def _timers_changed(self) -> None:
        from .timers import SERVICE

        await self.emit({"type": "timers", "items": [
            {"id": t["id"], "label": t["label"], "due": t["due"], "kind": t["kind"]} for t in SERVICE.list()]})

    async def on_confirm_button(self, cid: str, approved: bool) -> None:
        pending = self.confirm.get(cid)
        if not pending:
            return
        question = pending.question

        async def report(result: dict) -> None:
            await self.live.notify(
                f"[System note: the user tapped {'Yes' if approved else 'No'} on screen for: {question} "
                f"Result: {json.dumps(result)[:1500]}. Tell the user the outcome in one short sentence.]"
            )

        self.tasks.start_coro(question, lambda: self.confirm.resolve(cid, approved, source="button"), report)

    async def _parent_watchdog(self) -> None:
        """Exit when the Electron app that spawned us is gone, so no orphan keeps the port."""
        import psutil

        pid = int(os.getenv("JORVIS_PARENT_PID", "0"))
        if not pid:
            return
        while True:
            await asyncio.sleep(2)
            if not psutil.pid_exists(pid):
                log.info("parent app %s exited; shutting down backend", pid)
                os._exit(0)

    async def _timer_due(self, timer: dict) -> None:
        """A timer/reminder fired: show it on the island and have Jorvis say it."""
        what = "Reminder" if timer.get("kind") == "reminder" else "Timer"
        label = timer.get("label") or what.lower()
        await self.emit({"type": "timer_due", "id": timer.get("id"), "kind": timer.get("kind"), "label": label})
        await self.live.notify(f"[System note: the {what.lower()} '{label}' is due now. "
                               f"Tell the user in one short sentence.]")

    async def run(self) -> None:
        asyncio.get_running_loop().create_task(self._parent_watchdog())
        from .timers import SERVICE
        from .tools.windows import _get_index

        SERVICE.on_due = self._timer_due
        SERVICE.on_change = self._timers_changed
        asyncio.get_running_loop().run_in_executor(None, _get_index)  # warm the installed-apps index
        async with serve(self.handler, self.cfg.host, self.cfg.port, max_size=2**22):
            log.info("listening on ws://%s:%s", self.cfg.host, self.cfg.port)
            await self.live.run_forever()
            await asyncio.Future()  # keep serving even if Live gave up (UI shows the error)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        asyncio.run(JorvisServer(settings).run())
    except KeyboardInterrupt:
        pass
